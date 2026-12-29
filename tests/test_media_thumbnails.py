import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from postpilot.media import probe, thumbnails
from postpilot.media.paths import MediaError

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def make_half_blurred_clip(path: Path) -> Path:
    """First second heavily blurred, second second sharp."""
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
            "testsrc=size=1280x720:rate=30:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=2",
            "-vf",
            "boxblur=luma_radius=20:luma_power=3:enable='lt(t,1)'",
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


def test_laplacian_variance_flat_vs_edges():
    w, h = 16, 16
    flat = bytes([128]) * (w * h)
    edges = bytes((255 if (x // 2 + y // 2) % 2 else 0) for y in range(h) for x in range(w))
    assert thumbnails.laplacian_variance(flat, w, h) == 0
    assert thumbnails.laplacian_variance(edges, w, h) > 1000


def test_laplacian_pure_python_matches_numpy(monkeypatch):
    import builtins

    w, h = 12, 10
    pixels = bytes((x * 37 + y * 91) % 256 for y in range(h) for x in range(w))
    with_numpy = thumbnails.laplacian_variance(pixels, w, h)
    real_import = builtins.__import__

    def no_numpy(name, *args, **kwargs):
        if name == "numpy":
            raise ImportError
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_numpy)
    assert thumbnails.laplacian_variance(pixels, w, h) == pytest.approx(with_numpy)


def test_best_frame_skips_black_frames():
    scores = [
        thumbnails.FrameScore(0.5, 9000.0, 5.0),
        thumbnails.FrameScore(1.0, 300.0, 120.0),
        thumbnails.FrameScore(1.5, 500.0, 130.0),
    ]
    assert thumbnails.best_frame_time(scores) == 1.5


def test_sharpest_frame_is_chosen(tmp_path):
    clip = make_half_blurred_clip(tmp_path / "clip.mp4")
    scores = thumbnails.score_frames(clip, samples=8, allowed_dirs=[tmp_path])
    assert len(scores) == 8
    assert thumbnails.best_frame_time(scores) >= 1.0


def test_make_thumbnail_with_title(tmp_path):
    clip = make_half_blurred_clip(tmp_path / "clip.mp4")
    out = thumbnails.make_thumbnail(
        clip,
        tmp_path / "thumb.jpg",
        title="Kinetic wall: 400 tiles 'live' at Auto Expo",
        samples=6,
        allowed_dirs=[tmp_path],
    )
    assert out.exists()
    assert out.stat().st_size <= thumbnails.MAX_THUMB_BYTES
    info = probe.probe(out, allowed_dirs=[tmp_path])
    assert (info.width, info.height) == (1280, 720)
    assert not list(Path(tempfile.gettempdir()).glob("postpilot_title_*.txt"))


def test_thumbnail_output_must_be_allowed(tmp_path):
    clip = make_half_blurred_clip(tmp_path / "clip.mp4")
    with pytest.raises(MediaError, match="outside the allowed"):
        thumbnails.make_thumbnail(clip, "/etc/thumb.jpg", time_s=1.5, allowed_dirs=[tmp_path])
