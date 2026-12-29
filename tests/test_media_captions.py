import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from postpilot.media import captions, probe
from postpilot.media.paths import MediaError

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def make_clip(path: Path) -> Path:
    subprocess.run(  # noqa: S603
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=30:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
    )
    return path


class FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, path, language=None, vad_filter=True):
        self.calls.append((path, language))
        segs = [
            SimpleNamespace(start=0.0, end=0.9, text="  Namaste, welcome to the   studio. "),
            SimpleNamespace(
                start=1.0,
                end=1.0,
                text="This kinetic wall has four hundred moving tiles and it "
                "reacts to every visitor who walks past it.",
            ),
            SimpleNamespace(start=1.5, end=1.9, text="   "),
        ]
        return iter(segs), SimpleNamespace(language="en")


def test_to_srt_format():
    srt = captions.to_srt(
        [
            captions.Segment(0.0, 1.5, "Hello there"),
            captions.Segment(3661.25, 3662.0, "Later line"),
        ]
    )
    assert srt == (
        "1\n00:00:00,000 --> 00:00:01,500\nHello there\n\n2\n01:01:01,250 --> 01:01:02,000\nLater line\n"
    )
    assert captions.to_srt([]) == ""


@needs_ffmpeg
def test_transcribe_with_mocked_model_and_write_srt(tmp_path):
    clip = make_clip(tmp_path / "talk.mp4")
    model = FakeModel()
    segments = captions.transcribe(clip, model=model, language="hi", allowed_dirs=[tmp_path])
    assert model.calls == [(str(clip.resolve()), "hi")]
    assert [s.text for s in segments][0] == "Namaste, welcome to the studio."
    assert len(segments) == 2
    srt_path = captions.write_srt(segments, tmp_path / "talk.srt", allowed_dirs=[tmp_path])
    text = srt_path.read_text(encoding="utf-8")
    assert "00:00:01,000 --> 00:00:01,500" in text
    second_block = text.split("\n\n")[1].splitlines()
    assert all(len(line) <= 42 for line in second_block[2:])


@needs_ffmpeg
def test_captions_for_with_burn_in(tmp_path):
    clip = make_clip(tmp_path / "talk.mp4")
    result = captions.captions_for(clip, burn=True, model=FakeModel(), allowed_dirs=[tmp_path])
    assert result["srt"].name == "talk.srt"
    info = probe.probe(result["video"], allowed_dirs=[tmp_path])
    assert (info.width, info.height) == (640, 360)
    assert info.audio_codec == "aac"


@needs_ffmpeg
def test_burn_in_rejects_unsafe_style(tmp_path):
    clip = make_clip(tmp_path / "talk.mp4")
    srt = tmp_path / "a.srt"
    srt.write_text(captions.to_srt([captions.Segment(0, 1, "hi")]))
    with pytest.raises(MediaError, match="not allowed"):
        captions.burn_in(clip, srt, tmp_path / "o.mp4", style="FontName=x'[out]", allowed_dirs=[tmp_path])


def test_load_model_without_extra(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_whisper(name, *args, **kwargs):
        if name == "faster_whisper":
            raise ImportError
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_whisper)
    with pytest.raises(MediaError, match="captions"):
        captions.load_model()
