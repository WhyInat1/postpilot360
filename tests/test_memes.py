# ruff: noqa: S603, S607  - tests run ffmpeg with fixed argv and use a fake key
import shutil
import subprocess

import pytest
from PIL import Image

import postpilot.config as config
from postpilot.memes import meme
from postpilot.vfx.effects import probe_clip

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@pytest.fixture
def media(tmp_path, monkeypatch):
    settings = config.Settings(allowed_media_dirs=[tmp_path])
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path / "home"))
    return tmp_path


def img(path, size=(640, 480)):
    Image.new("RGB", size, (40, 90, 140)).save(path)
    return path


def test_known_template_detection():
    assert meme.matches_known_template("Distracted-Boyfriend_final.jpg") == "distracted boyfriend"
    assert meme.matches_known_template("drake_hotline_bling") in {"drake", "hotline bling"}
    assert meme.matches_known_template("our_kinetic_wall_photo") is None
    assert meme.matches_known_template("drakensberg trip") is None


@pytest.mark.parametrize("rights", ["own", "cc0", "public_domain", "licensed"])
def test_declared_rights_pass(rights):
    meme.check_rights("team_photo", rights)


def test_unknown_rights_need_confirmation():
    with pytest.raises(meme.RightsError):
        meme.check_rights("random_download", "unknown")
    meme.check_rights("random_download", "unknown", confirm_rights=True)


def test_known_template_refused_even_when_claimed():
    with pytest.raises(meme.RightsError, match="this is fine"):
        meme.check_rights("this_is_fine_dog", "own")
    meme.check_rights("this_is_fine_dog", "licensed", confirm_rights=True)


@pytest.mark.parametrize("name", sorted(meme.BUNDLED))
def test_bundled_templates_generate(name):
    im = meme.bundled_template(name, (400, 300))
    assert im.size == (400, 300) and im.convert("L").getextrema()[0] != im.convert("L").getextrema()[1]


def test_unknown_bundled_template():
    with pytest.raises(meme.MemeError):
        meme.bundled_template("drake")


def test_caption_bundled_classic(media):
    out = meme.caption_image(
        media / "m.png", "When the client says", "one more LED wall by tomorrow", template="spotlight"
    )
    im = Image.open(out)
    assert im.size == (1080, 1080)
    top = im.convert("L").crop((0, 0, 1080, 200))
    assert top.getextrema() == (0, 255)  # white text with black stroke drawn


def test_caption_modern_adds_band(media):
    src = img(media / "own.png")
    out = meme.caption_image(
        media / "m.jpg", "Us explaining that kinetic means it moves", source=src, style="modern", rights="own"
    )
    im = Image.open(out)
    assert im.width == 640 and im.height > 480
    assert im.convert("L").getpixel((5, 5)) > 240


def test_caption_image_refusals(media, tmp_path_factory):
    src = img(media / "downloaded.png")
    with pytest.raises(meme.RightsError):
        meme.caption_image(media / "x.png", "hi", source=src)
    with pytest.raises(meme.MemeError):
        meme.caption_image(media / "x.png", " ", " ", template="versus")
    with pytest.raises(meme.MemeError):
        meme.caption_image(media / "x.png", "hi", source=src, template="versus", rights="own")
    with pytest.raises(meme.MemeError):
        meme.caption_image(media / "x.png", "hi", template="versus", style="comic")  # type: ignore[arg-type]
    outside = img(tmp_path_factory.mktemp("o") / "own.png")
    with pytest.raises(PermissionError):
        meme.caption_image(media / "x.png", "hi", source=outside, rights="own")


def test_video_args_use_textfiles(tmp_path, monkeypatch):
    monkeypatch.setattr(meme, "ffmpeg_bin", lambda: "ffmpeg")
    args = meme.build_video_args(
        tmp_path / "i.mp4", tmp_path / "o.mp4", 320, 180, tmp_path, "Top: 50%, now", "Bottom", "classic", True
    )
    vf = args[args.index("-vf") + 1]
    assert "Top" not in vf and vf.count("textfile=") == 2 and "expansion=none" in vf
    assert (tmp_path / "top.txt").read_text() == "TOP: 50%, NOW"
    modern = meme.build_video_args(
        tmp_path / "i.mp4", tmp_path / "o.mp4", 320, 180, tmp_path, "cap", "", "modern", False
    )
    assert "pad=iw:ih+" in modern[modern.index("-vf") + 1] and "0:a:0" not in modern


@pytest.fixture
def clip(media):
    out = media / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=320x180:r=25:d=1",
            "-f",
            "lavfi",
            "-i",
            "sine=d=1",
            "-shortest",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(out),
        ],
        check=True,
    )
    return out


@needs_ffmpeg
def test_caption_video_classic_and_modern(clip, media):
    a = probe_clip(meme.caption_video(clip, media / "a.mp4", "top: it's 100%", "bottom, ok", rights="own"))
    assert (a.width, a.height) == (320, 180) and a.has_audio
    b = probe_clip(
        meme.caption_video(
            clip, media / "b.mp4", "a modern caption that wraps onto lines", style="modern", rights="own"
        )
    )
    assert b.width == 320 and b.height > 180 and b.height % 2 == 0


@needs_ffmpeg
def test_caption_video_rights(clip, media):
    with pytest.raises(meme.RightsError):
        meme.caption_video(clip, media / "a.mp4", "hi")
    bad = media / "notes.txt"
    bad.write_text("x")
    with pytest.raises(meme.MemeError):
        meme.caption_video(bad, media / "a.mp4", "hi", rights="own")
