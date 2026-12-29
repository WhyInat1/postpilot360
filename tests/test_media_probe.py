import shutil
import subprocess
from pathlib import Path

import pytest

from postpilot.media import paths, presets, probe
from postpilot.media.paths import MediaError
from postpilot.models import MediaInfo

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def make_clip(path: Path, size="1280x720", seconds=2, audio=True, pix_fmt="yuv420p") -> Path:
    cmd = [
        FFMPEG,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size={size}:rate=30:duration={seconds}",
    ]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", pix_fmt]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)  # noqa: S603
    return path


def test_probe_reads_synthetic_clip(tmp_path):
    clip = make_clip(tmp_path / "clip.mp4")
    info = probe.probe(clip, allowed_dirs=[tmp_path])
    assert (info.width, info.height) == (1280, 720)
    assert info.duration_s == pytest.approx(2.0, abs=0.1)
    assert info.fps == pytest.approx(30.0)
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.size_bytes == clip.stat().st_size
    assert info.bitrate_kbps and info.bitrate_kbps > 0
    assert not info.is_vertical


def test_probe_without_audio(tmp_path):
    clip = make_clip(tmp_path / "silent.mp4", size="720x1280", audio=False)
    info = probe.probe(clip, allowed_dirs=[tmp_path])
    assert info.audio_codec is None
    assert info.is_vertical


def test_probe_refuses_paths_outside_allowed_dirs(tmp_path):
    inside = tmp_path / "inside"
    outside = tmp_path / "outside"
    inside.mkdir()
    outside.mkdir()
    clip = make_clip(outside / "clip.mp4")
    with pytest.raises(MediaError, match="outside the allowed"):
        probe.probe(clip, allowed_dirs=[inside])
    with pytest.raises(MediaError, match="outside the allowed"):
        probe.probe(inside / ".." / "outside" / "clip.mp4", allowed_dirs=[inside])


def test_probe_refuses_symlink_escape(tmp_path):
    inside = tmp_path / "inside"
    outside = tmp_path / "outside"
    inside.mkdir()
    outside.mkdir()
    clip = make_clip(outside / "clip.mp4")
    link = inside / "link.mp4"
    link.symlink_to(clip)
    with pytest.raises(MediaError, match="outside the allowed"):
        probe.probe(link, allowed_dirs=[inside])


def test_no_allowed_dirs_configured_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "_configured_dirs", lambda: [])
    with pytest.raises(MediaError, match="no allowed media directories"):
        paths.safe_input(tmp_path / "x.mp4")


def test_missing_file_and_non_video(tmp_path):
    with pytest.raises(MediaError, match="File not found"):
        probe.probe(tmp_path / "missing.mp4", allowed_dirs=[tmp_path])
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"not a video")
    with pytest.raises(MediaError, match="ffprobe could not read"):
        probe.probe(junk, allowed_dirs=[tmp_path])


def test_parse_probe_handles_rotation_and_rates(tmp_path):
    data = {
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "30000/1001",
                "side_data_list": [{"rotation": -90}],
            },
            {"codec_type": "audio", "codec_name": "aac"},
        ],
        "format": {"duration": "12.5", "size": "1000", "bit_rate": "640000"},
    }
    info = probe.parse_probe(data, tmp_path / "phone.mov")
    assert (info.width, info.height) == (1080, 1920)
    assert info.fps == pytest.approx(29.97, abs=0.01)
    assert info.bitrate_kbps == 640


def test_measure_loudness(tmp_path):
    clip = make_clip(tmp_path / "clip.mp4")
    measured = probe.measure_loudness(clip, allowed_dirs=[tmp_path])
    assert -40 < measured["input_i"] < -5


def _info(**kw):
    base = dict(
        path=Path("/x.mp4"),
        width=1080,
        height=1920,
        duration_s=30,
        fps=30,
        video_codec="h264",
        audio_codec="aac",
        size_bytes=10_000_000,
    )
    base.update(kw)
    return MediaInfo(**base)


def test_presets_lookup_and_checks():
    assert presets.get_preset("vertical").width == 1080
    with pytest.raises(KeyError):
        presets.get_preset("nope")
    assert {p.name for p in presets.presets_for("youtube")} >= {
        "youtube_master",
        "youtube_4k",
        "youtube_short",
    }
    assert presets.check_media(_info(), "instagram_reel") == []
    problems = presets.check_media(
        _info(duration_s=1000, size_bytes=400 * presets.MB, fps=120), "instagram_reel"
    )
    assert any("limit is 900" in p for p in problems)
    assert any("300 MB" in p for p in problems)
    assert any("frame rate" in p for p in problems)
    assert presets.check_media(_info(width=1920, height=1080), "x_video") == [
        "frame 1920x1080 is larger than 1280x720"
    ]
    assert presets.check_media(_info(video_codec="vp9", audio_codec="opus"), "youtube_master") == [
        "video codec vp9 should be H.264",
        "audio codec opus should be AAC",
    ]


def test_within_size_orientation_and_upscale():
    fb = presets.get_preset("facebook_feed")
    assert presets.within_size(fb, 3840, 2160) == (1920, 1080)
    assert presets.within_size(fb, 2160, 3840) == (1080, 1920)
    assert presets.within_size(fb, 1280, 720) == (1280, 720)
    assert presets.within_size(presets.get_preset("youtube_4k"), 1920, 1080) == (3840, 2160)
