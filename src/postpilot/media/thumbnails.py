"""Pick the sharpest frame of a video and save it as a YouTube-ready thumbnail."""

from __future__ import annotations

import contextlib
import os
import re
import tempfile
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from postpilot import _ffmpeg
from postpilot.media import probe as probe_mod
from postpilot.media.paths import MediaError, safe_input, safe_output, tool

SAMPLE_WIDTH = 320
THUMB_SIZE = (1280, 720)
MAX_THUMB_BYTES = 2 * 1024 * 1024


@dataclass
class FrameScore:
    time_s: float
    sharpness: float
    brightness: float


def _grab_gray(path: Path, time_s: float, width: int, height: int, timeout: float) -> bytes:
    cmd = [
        tool("ffmpeg"),
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-ss",
        f"{time_s:.3f}",
        "-i",
        f"file:{path}",
        "-frames:v",
        "1",
        "-vf",
        f"scale={width}:{height},format=gray",
        "-f",
        "rawvideo",
        "-",
    ]
    try:
        return _ffmpeg.run(cmd, timeout).stdout
    except MediaError:
        return b""


def laplacian_variance(pixels: bytes, width: int, height: int) -> float:
    """Variance of the 4-neighbour Laplacian: higher means sharper."""
    if len(pixels) < width * height or width < 3 or height < 3:
        return 0.0
    try:
        import numpy as np
    except ImportError:  # pragma: no cover - numpy is a core dependency
        np = None  # type: ignore[assignment]
    if np is not None:
        img = (
            np.frombuffer(pixels[: width * height], dtype=np.uint8).reshape(height, width).astype(np.float64)
        )
        lap = img[1:-1, :-2] + img[1:-1, 2:] + img[:-2, 1:-1] + img[2:, 1:-1] - 4 * img[1:-1, 1:-1]
        return float(lap.var())
    total = total_sq = 0.0
    n = 0
    for y in range(1, height - 1):
        row, up, down = y * width, (y - 1) * width, (y + 1) * width
        for x in range(1, width - 1):
            v = (
                pixels[row + x - 1]
                + pixels[row + x + 1]
                + pixels[up + x]
                + pixels[down + x]
                - 4 * pixels[row + x]
            )
            total += v
            total_sq += v * v
            n += 1
    mean = total / n
    return total_sq / n - mean * mean


def score_frames(
    path: Path | str,
    *,
    samples: int = 12,
    allowed_dirs: Sequence[Path | str] | None = None,
    timeout: float = 60.0,
) -> list[FrameScore]:
    """Sharpness and brightness at evenly spaced times (skipping the first and last 5%)."""
    real = safe_input(path, allowed_dirs)
    info = probe_mod.probe(real, allowed_dirs=allowed_dirs)
    width = SAMPLE_WIDTH
    height = max(2, int(round(SAMPLE_WIDTH * info.height / info.width / 2)) * 2) if info.width else 180
    duration = max(info.duration_s, 0.1)
    start, end = duration * 0.05, duration * 0.95
    count = max(1, samples)
    times = (
        [start + (end - start) * i / max(1, count - 1) for i in range(count)] if count > 1 else [duration / 2]
    )
    scores = []
    for t in times:
        raw = _grab_gray(real, t, width, height, timeout)
        if len(raw) < width * height:
            continue
        brightness = sum(raw[:: max(1, len(raw) // 4096)]) / len(raw[:: max(1, len(raw) // 4096)])
        scores.append(FrameScore(round(t, 3), laplacian_variance(raw, width, height), brightness))
    if not scores:
        raise MediaError(f"could not read any frames from {real.name}")
    return scores


def best_frame_time(scores: Sequence[FrameScore]) -> float:
    """Sharpest frame, ignoring near-black and blown-out frames when any normal frame exists."""
    usable = [s for s in scores if 25 <= s.brightness <= 235] or list(scores)
    return max(usable, key=lambda s: s.sharpness).time_s


_FONT_NAME = re.compile(r"^[A-Za-z0-9 _-]{1,64}$")


def _escape(value: str) -> str:
    """Filtergraph escaping (option level and graph level), shared with the VFX presets."""
    from postpilot.vfx.effects import ff_escape

    return ff_escape(value)


def _font_option(font: str, fontfile: Path | str | None) -> str:
    if fontfile:
        return f"fontfile={_escape(str(Path(fontfile).resolve()))}"
    if not _FONT_NAME.match(font or ""):
        raise MediaError("font must be 1 to 64 letters, digits, spaces, '-' or '_'")
    return f"font={_escape(font)}"


def make_thumbnail(
    video_path: Path | str,
    out_path: Path | str | None = None,
    *,
    title: str | None = None,
    time_s: float | None = None,
    samples: int = 12,
    font: str = "Sans",
    fontfile: Path | str | None = None,
    allowed_dirs: Sequence[Path | str] | None = None,
    timeout: float = 120.0,
) -> Path:
    """Save a 1280x720 JPEG (under 2 MB) from the sharpest frame, with an optional title overlay.

    The title is passed to ffmpeg through a temporary text file, so no user text is ever
    interpreted as filter syntax.
    """
    real = safe_input(video_path, allowed_dirs)
    if time_s is None:
        time_s = best_frame_time(score_frames(real, samples=samples, allowed_dirs=allowed_dirs))
    out = safe_output(out_path or real.with_name(f"{real.stem}.thumbnail.jpg"), allowed_dirs)
    w, h = THUMB_SIZE
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1"
    text_file = None
    try:
        if title and title.strip():
            wrapped = "\n".join(textwrap.wrap(" ".join(title.split()), width=24)[:3])
            fd, text_file = tempfile.mkstemp(suffix=".txt", prefix="postpilot_title_")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(wrapped)
            font_opt = _font_option(font, fontfile)
            vf += (
                f",drawtext={font_opt}:textfile={_escape(text_file)}:fontcolor=white:fontsize=h/9"
                ":line_spacing=12:borderw=6:bordercolor=black@0.85:x=(w-text_w)/2:y=h-text_h-h/12"
            )
        for quality in (2, 4, 6, 9, 14):
            cmd = [
                tool("ffmpeg"),
                "-hide_banner",
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                f"{time_s:.3f}",
                "-i",
                f"file:{real}",
                "-frames:v",
                "1",
                "-vf",
                vf,
                "-q:v",
                str(quality),
                "-update",
                "1",
                f"file:{out}",
            ]
            res = _ffmpeg.run(cmd, timeout, check=False, label="thumbnail extraction")
            if res.returncode != 0:
                lines = res.stderr.strip().splitlines()
                raise MediaError(f"thumbnail failed: {lines[-1] if lines else 'unknown error'}")
            if out.stat().st_size <= MAX_THUMB_BYTES:
                break
    finally:
        if text_file:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(text_file)
    return out
