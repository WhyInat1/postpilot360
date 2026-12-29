"""Optional captions: faster-whisper transcription to SRT, and optional burn-in with ffmpeg.

Needs the `captions` extra. The first run downloads the chosen Whisper model from Hugging Face
unless local_files_only=True and the model is already on disk.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
import textwrap
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from postpilot import _ffmpeg
from postpilot.media.paths import MediaError, safe_input, safe_output, tool

DEFAULT_STYLE = (
    "FontName=Sans,FontSize=14,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
    "BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=40"
)


@dataclass
class Segment:
    start: float
    end: float
    text: str


def load_model(
    model_size: str = "small",
    *,
    device: str = "auto",
    compute_type: str = "int8",
    local_files_only: bool = False,
) -> Any:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise MediaError("captions need the extra: pip install 'postpilot360[captions]'") from None
    return WhisperModel(
        model_size, device=device, compute_type=compute_type, local_files_only=local_files_only
    )


def transcribe(
    video_path: Path | str,
    *,
    model: Any = None,
    model_size: str = "small",
    language: str | None = None,
    local_files_only: bool = False,
    allowed_dirs: Sequence[Path | str] | None = None,
) -> list[Segment]:
    """Transcribe speech locally. language=None lets Whisper detect it (works for Hindi and English)."""
    real = safe_input(video_path, allowed_dirs)
    model = model or load_model(model_size, local_files_only=local_files_only)
    segments, _info = model.transcribe(str(real), language=language, vad_filter=True)
    out = []
    for seg in segments:
        text = " ".join(str(seg.text).split())
        if text:
            out.append(Segment(float(seg.start), float(seg.end), text))
    return out


def _timestamp(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(segments: Iterable[Segment], *, max_line_chars: int = 42) -> str:
    blocks = []
    for i, seg in enumerate(segments, start=1):
        lines = textwrap.wrap(seg.text, width=max_line_chars)[:2] or [seg.text]
        end = seg.end if seg.end > seg.start else seg.start + 0.5
        blocks.append(f"{i}\n{_timestamp(seg.start)} --> {_timestamp(end)}\n" + "\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def write_srt(
    segments: Iterable[Segment], out_path: Path | str, *, allowed_dirs: Sequence[Path | str] | None = None
) -> Path:
    out = safe_output(out_path, allowed_dirs)
    out.write_text(to_srt(segments), encoding="utf-8")
    return out


def burn_in(
    video_path: Path | str,
    srt_path: Path | str,
    out_path: Path | str,
    *,
    style: str = DEFAULT_STYLE,
    speed: str = "slow",
    crf: int = 18,
    allowed_dirs: Sequence[Path | str] | None = None,
    timeout: float | None = None,
) -> Path:
    """Render subtitles into the picture. Runs ffmpeg in a temp folder so no path enters the filtergraph."""
    real = safe_input(video_path, allowed_dirs)
    srt = safe_input(srt_path, allowed_dirs)
    out = safe_output(out_path, allowed_dirs)
    if any(ch in style for ch in "'\\[];"):
        raise MediaError("subtitle style contains characters that are not allowed")
    with tempfile.TemporaryDirectory(prefix="postpilot_subs_") as tmp:
        shutil.copyfile(srt, os.path.join(tmp, "captions.srt"))
        partial = out.with_name(f".{out.stem}.partial{out.suffix}")
        cmd = [
            tool("ffmpeg"),
            "-hide_banner",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            "-i",
            f"file:{real}",
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-vf",
            f"subtitles=captions.srt:force_style='{style}'",
            "-c:v",
            "libx264",
            "-preset",
            speed,
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            f"file:{partial}",
        ]
        try:
            try:
                res = _ffmpeg.run(cmd, timeout, check=False, cwd=tmp)
            except MediaError:
                raise MediaError("caption burn-in timed out") from None
            if res.returncode != 0:
                lines = res.stderr.strip().splitlines()
                raise MediaError(f"caption burn-in failed: {lines[-1] if lines else 'unknown error'}")
            os.replace(partial, out)
        finally:
            with contextlib.suppress(FileNotFoundError):
                partial.unlink()
    return out


def captions_for(
    video_path: Path | str,
    *,
    burn: bool = False,
    out_dir: Path | str | None = None,
    model: Any = None,
    language: str | None = None,
    allowed_dirs: Sequence[Path | str] | None = None,
) -> dict[str, Path]:
    """Transcribe, write an SRT next to the video (or into out_dir) and optionally burn it in."""
    real = safe_input(video_path, allowed_dirs)
    folder = Path(out_dir) if out_dir is not None else real.parent
    segments = transcribe(real, model=model, language=language, allowed_dirs=allowed_dirs)
    result = {"srt": write_srt(segments, folder / f"{real.stem}.srt", allowed_dirs=allowed_dirs)}
    if burn:
        result["video"] = burn_in(
            real, result["srt"], folder / f"{real.stem}.captioned.mp4", allowed_dirs=allowed_dirs
        )
    return result
