# ruff: noqa: S603, S607 - tests run ffmpeg with fixed argv
from __future__ import annotations

import shutil
import subprocess

import pytest
from _core_helpers import FakePublisher, install_fake_registry, make_home
from PIL import Image, ImageDraw

from postpilot import config, mcp_server, queue
from postpilot.models import Platform, PostDraft
from postpilot.qa import media_check as mc
from postpilot.qa.checklist import qa_check

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")

EBUR_LOG = """
[Parsed_blackdetect_0 @ 0x1] black_start:0 black_end:1.04 black_duration:1.04
[freezedetect @ 0x2] lavfi.freezedetect.freeze_start: 3.2
[freezedetect @ 0x2] lavfi.freezedetect.freeze_duration: 2.5
[freezedetect @ 0x2] lavfi.freezedetect.freeze_end: 5.7
[Parsed_ebur128_0 @ 0x3] Summary:

  Integrated loudness:
    I:         -23.4 LUFS
    Threshold: -33.6 LUFS

  True peak:
    Peak:       -0.4 dBFS
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    yield h
    config.get_settings.cache_clear()


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def _pattern(path, size=(1080, 1350), seed=0, shift=0):
    img = Image.new("RGB", size, (20 + seed * 40 % 200, 40, 90))
    d = ImageDraw.Draw(img)
    for i in range(0, size[0], 60):
        d.rectangle((i + shift, 0, i + 25 + shift, size[1]), fill=(230, 200 - seed * 30 % 200, 60))
    for j in range(0, size[1], 90):
        d.ellipse((size[0] // 3, j, size[0] // 3 + 120, j + 50), fill=(250, 250, 250))
    img.save(path)
    return path


# ---------------------------------------------------------------- parsing and rules


def test_parse_filter_log():
    parsed = mc.parse_filter_log(EBUR_LOG)
    assert parsed["loudness"] == -23.4 and parsed["peak"] == -0.4
    assert parsed["black"] == [(0.0, 1.04)] and parsed["freezes"] == [(3.2, 2.5)]


def _a(**kw):
    base = dict(width=1080, height=1920, fps=30, duration_s=20, video_duration_s=20, audio_duration_s=20)
    base.update(has_audio=True, loudness_lufs=-14.2, true_peak_dbtp=-1.5, bitrate_kbps=12000)
    base.update(kw)
    return mc.VideoAnalysis(**base)


def test_clean_reel_has_no_issues():
    assert mc.video_issues(_a(), Platform.INSTAGRAM) == []


def test_loudness_peak_black_freeze_and_sync():
    issues = mc.video_issues(
        _a(
            loudness_lufs=-23.4,
            true_peak_dbtp=-0.4,
            black=[(0.0, 1.0), (8.0, 3.0)],
            freezes=[(12.0, 2.5)],
            audio_duration_s=19.0,
        ),
        Platform.INSTAGRAM,
    )
    text = " | ".join(i.message for i in issues)
    assert "-23.4 LUFS" in text and "quieter" in text
    assert "True peak" in text and "opens on 1.0 s of black" in text and "3.0 s of black" in text
    assert "freezes for 2.5 s" in text and "differ by 1.0 s" in text
    assert all(i.level == "warn" for i in issues)


def test_blocking_video_problems():
    black = mc.video_issues(_a(black=[(0.0, 20.0)]), Platform.X)
    assert any(i.level == "block" and "black from start" in i.message for i in black)
    desync = mc.video_issues(_a(audio_duration_s=9.0), Platform.X)
    assert any(i.level == "block" and "re-export" in i.message for i in desync)
    silent = mc.video_issues(_a(has_audio=False), Platform.X)
    assert silent[0].message == "The video has no audio track."


def test_aspect_and_resolution_per_platform():
    wide = mc.video_issues(_a(width=1920, height=1080), Platform.INSTAGRAM)
    assert any("9:16" in i.message for i in wide)
    small = mc.video_issues(_a(width=640, height=360), Platform.LINKEDIN)
    assert any("under 720p" in i.message for i in small)
    assert mc.video_issues(_a(width=1920, height=1080), Platform.LINKEDIN) == []


def test_youtube_hd_floor_warns_or_blocks_with_hd_only():
    sd = _a(width=1280, height=720, bitrate_kbps=5000)
    warn = mc.video_issues(sd, Platform.YOUTUBE)
    assert [i.level for i in warn if "1080p" in i.message] == ["warn"]
    block = mc.video_issues(sd, Platform.YOUTUBE, hd_only=True)
    assert [i.level for i in block if "1080p" in i.message] == ["block"]
    starved = mc.video_issues(_a(width=1920, height=1080, bitrate_kbps=2500, fps=60), Platform.YOUTUBE)
    assert any("recommends about 12 Mbps" in i.message for i in starved)
    assert mc.video_issues(_a(width=3840, height=2160, bitrate_kbps=40000), Platform.YOUTUBE) == []


def test_image_rules_and_contrast(tmp_path):
    ok = _pattern(tmp_path / "ok.png")
    assert mc.image_issues(ok, Platform.INSTAGRAM) == []
    wide = _pattern(tmp_path / "wide.png", size=(1200, 400))
    assert any("outside" in i.message for i in mc.image_issues(wide, Platform.INSTAGRAM))
    tiny = _pattern(tmp_path / "tiny.png", size=(300, 200))
    assert any(i.level == "block" for i in mc.image_issues(tiny, Platform.YOUTUBE))
    low = mc.image_issues(ok, Platform.INSTAGRAM, "#777777", "#888888")
    assert any("WCAG AA needs 4.5:1" in i.message for i in low)
    assert mc.image_issues(ok, Platform.INSTAGRAM, "#FFFFFF", "#111111") == []
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not an image")
    assert mc.image_issues(broken, Platform.X)[0].level == "block"


def test_image_file_size_limit(tmp_path, monkeypatch):
    img = _pattern(tmp_path / "big.png", size=(1080, 1080))
    monkeypatch.setitem(mc.IMAGE_RULES, Platform.X, (1 / 3, 3.0, 200, 1000))
    assert any("allows" in i.message and i.level == "block" for i in mc.image_issues(img, Platform.X))


# ---------------------------------------------------------------- hashes and duplicates


def test_dhash_similarity(tmp_path):
    a = Image.open(_pattern(tmp_path / "a.png"))
    b = Image.open(_pattern(tmp_path / "b.png", shift=4))  # small edit
    c = Image.open(_pattern(tmp_path / "c.png", seed=3)).transpose(Image.Transpose.ROTATE_90)
    assert mc.hamming(mc.dhash(a), mc.dhash(a)) == 0
    assert mc.hamming(mc.dhash(a), mc.dhash(b)) <= mc.NEAR_DUPLICATE_BITS
    assert mc.hamming(mc.dhash(a), mc.dhash(c)) > mc.NEAR_DUPLICATE_BITS


def test_duplicates_against_published_media(home):
    media = home / "media"
    first = _pattern(media / "post.png")
    mc.record_published(7, Platform.INSTAGRAM, first, "remote1")
    exact = mc.duplicate_issues(first, Platform.INSTAGRAM)
    assert exact[0].level == "block" and "#7" in exact[0].message and exact[0].check == "duplicate"
    near = mc.duplicate_issues(_pattern(media / "post_v2.png", shift=4), Platform.INSTAGRAM)
    assert near[0].level == "warn" and "near duplicate" in near[0].message
    other = _pattern(media / "fresh.png", seed=3, size=(1350, 1080))
    assert mc.duplicate_issues(other, Platform.INSTAGRAM) == []
    assert mc.duplicate_issues(first, Platform.LINKEDIN) == []  # repurposing across platforms is fine
    assert mc.duplicate_issues(first, Platform.INSTAGRAM, exclude_item=7) == []


@needs_ffmpeg
def test_video_keyframes_catch_a_repost(home):
    media = home / "media"
    src = media / "clip.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src))
    sha, hashes = mc.media_hashes(src)
    assert len(hashes) == len(mc.KEYFRAME_POINTS) and len(sha) == 64
    mc.record_published(3, Platform.YOUTUBE, src)
    recut = media / "recut.mp4"
    ff("-i", str(src), "-c:v", "libx264", "-crf", "30", "-pix_fmt", "yuv420p", str(recut))
    issues = mc.duplicate_issues(recut, Platform.YOUTUBE)
    assert issues and issues[0].level == "warn"


# ---------------------------------------------------------------- real analysis and qa_check


@needs_ffmpeg
def test_analyse_real_clip_finds_black_opening_and_quiet_audio(home):
    media = home / "media"
    clip = media / "reel.mp4"
    ff(
        "-f", "lavfi", "-i", "color=c=black:s=360x640:r=25:d=1",
        "-f", "lavfi", "-i", "testsrc2=s=360x640:r=25:d=3",
        "-f", "lavfi", "-i", "sine=f=440:d=4,volume=0.05",
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
        "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-shortest", str(clip),
    )  # fmt: skip
    a = mc.analyse_video(clip)
    assert a.has_audio and a.loudness_lufs is not None and a.loudness_lufs < -20
    assert a.black and a.black[0][0] == 0 and a.black[0][1] >= 0.8
    text = " ".join(i.message for i in mc.video_issues(a, Platform.INSTAGRAM))
    assert "quieter" in text and "opens on" in text and "under 720p" in text


@needs_ffmpeg
def test_qa_check_runs_media_checks_and_can_be_switched_off(home):
    media = home / "media"
    clip = media / "short.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
       str(clip))
    draft = PostDraft(platform=Platform.YOUTUBE, title="Build", text="Teardown", media_path=clip)
    report = qa_check(draft)
    assert "media" in report.checks and "duplicate" in report.checks
    assert report.status("media") == "warn"
    assert any("no audio" in i.message for i in report.issues)
    cfg = home / "config.toml"
    assert "hd_only = false" in cfg.read_text()  # init writes every setting
    cfg.write_text(cfg.read_text().replace("hd_only = false", "hd_only = true"))
    config.reload_settings()
    assert any("1080p" in i.message for i in qa_check(draft).blocking)
    cfg.write_text(cfg.read_text().replace("media_qa = true", "media_qa = false"))
    config.reload_settings()
    assert "media" not in qa_check(draft).checks


def test_unreadable_video_is_a_warning_not_a_crash(home):
    bad = home / "media" / "bad.mp4"
    bad.write_bytes(b"\x00" * 2048)
    issues = mc.media_qa(PostDraft(platform=Platform.X, media_path=bad))
    assert any(i.level == "warn" and "skipped" in i.message for i in issues)
    missing = mc.media_qa(PostDraft(platform=Platform.X, media_path=home / "media" / "gone.mp4"))
    assert missing[0].level == "block"


def test_publish_records_hashes_and_blocks_exact_repost(home, monkeypatch):
    pubs = {p: FakePublisher(p) for p in Platform}
    install_fake_registry(monkeypatch, pubs)
    img = _pattern(home / "media" / "card.png")
    first = queue.submit(PostDraft(platform=Platform.INSTAGRAM, text="Kinetic wall", media_path=img), "t")
    queue.approve(first.id, "Asha")
    assert queue.publish(first.id, "t").status.value == "published"
    assert mc.published_hashes(Platform.INSTAGRAM)[0]["item_id"] == first.id
    again = queue.submit(
        PostDraft(platform=Platform.INSTAGRAM, text="Kinetic wall, again", media_path=img), "t"
    )
    with pytest.raises(queue.QABlockedError, match="already published"):
        queue.approve(again.id, "Asha")
    item = queue.approve(again.id, "Asha", override_reason="Anniversary repost, intended")
    assert item.status.value == "approved" and queue.qa_overridden(again.id)


def test_recheck_qa_at_publish_refuses_new_duplicates(home, monkeypatch):
    pubs = {p: FakePublisher(p) for p in Platform}
    install_fake_registry(monkeypatch, pubs)
    img = _pattern(home / "media" / "card2.png")
    a = queue.submit(PostDraft(platform=Platform.X, text="One", media_path=img), "t")
    b = queue.submit(PostDraft(platform=Platform.X, text="Two", media_path=img), "t")
    queue.approve(a.id, "Asha")
    queue.approve(b.id, "Asha")  # both approved before either went live
    queue.publish(a.id, "t", recheck_qa=True)
    with pytest.raises(queue.QueueError, match="already published"):
        queue.publish(b.id, "scheduler", recheck_qa=True)
    assert queue.get(b.id).status.value == "approved"
    assert queue.audit_log(b.id)[-1]["action"] == "publish_refused"


def test_media_qa_mcp_tool(home):
    img = _pattern(home / "media" / "tool.png")
    out = mcp_server.media_qa(str(img), "instagram", text_color="#777777", background_color="#888888")
    assert out["ok"] and any("WCAG" in i["message"] for i in out["issues"])
    with pytest.raises(mcp_server.ToolFailure, match="outside"):
        mcp_server.media_qa("/etc/passwd", "x")
