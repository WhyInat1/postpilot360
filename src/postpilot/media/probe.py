"""ffprobe wrapper returning MediaInfo, plus a loudness measurement helper."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from postpilot import _ffmpeg
from postpilot.media.paths import MediaError, safe_input, tool
from postpilot.models import MediaInfo


def _fps(rate: str | None) -> float:
    if not rate or rate in ("0/0", "0"):
        return 0.0
    if "/" in rate:
        num, den = rate.split("/", 1)
        try:
            return round(float(num) / float(den), 3) if float(den) else 0.0
        except ValueError:
            return 0.0
    try:
        return float(rate)
    except ValueError:
        return 0.0


def _rotation(stream: dict[str, Any]) -> int:
    for side in stream.get("side_data_list", []) or []:
        if "rotation" in side:
            try:
                return int(float(side["rotation"])) % 360
            except (TypeError, ValueError):
                return 0
    try:
        return int(stream.get("tags", {}).get("rotate", 0)) % 360
    except (TypeError, ValueError):
        return 0


def probe_raw(path: Path, *, timeout: float = 120.0) -> dict[str, Any]:
    cmd = [
        tool("ffprobe"),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        f"file:{path}",
    ]
    try:
        res = _ffmpeg.run(cmd, timeout, check=False)
    except MediaError:
        raise MediaError(f"ffprobe timed out on {path.name}") from None
    if res.returncode != 0:
        msg = res.stderr.strip().splitlines()[-1:] or ["unknown error"]
        raise MediaError(f"ffprobe could not read {path.name}: {msg[0]}")
    return json.loads(res.stdout or b"{}")


def parse_probe(data: dict[str, Any], path: Path) -> MediaInfo:
    streams = data.get("streams", []) or []
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if video is None:
        raise MediaError(f"{path.name} has no video stream")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {}) or {}
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if _rotation(video) in (90, 270):
        width, height = height, width
    duration = float(fmt.get("duration") or video.get("duration") or 0.0)
    size = int(fmt.get("size") or (path.stat().st_size if path.exists() else 0))
    bitrate = fmt.get("bit_rate")
    return MediaInfo(
        path=path,
        width=width,
        height=height,
        duration_s=round(duration, 3),
        fps=_fps(video.get("avg_frame_rate")) or _fps(video.get("r_frame_rate")),
        video_codec=str(video.get("codec_name") or "unknown"),
        audio_codec=str(audio.get("codec_name")) if audio else None,
        size_bytes=size,
        bitrate_kbps=int(int(bitrate) / 1000) if bitrate and str(bitrate).isdigit() else None,
    )


def probe(
    path: Path | str, *, allowed_dirs: Sequence[Path | str] | None = None, timeout: float = 120.0
) -> MediaInfo:
    """Probe a media file inside the allowed directories."""
    real = safe_input(path, allowed_dirs)
    return parse_probe(probe_raw(real, timeout=timeout), real)


def stream_details(path: Path | str, *, allowed_dirs: Sequence[Path | str] | None = None) -> dict[str, Any]:
    """Pixel format, profile and audio sample rate of the first streams (used to decide on stream copy)."""
    real = safe_input(path, allowed_dirs)
    data = probe_raw(real)
    streams = data.get("streams", []) or []
    video: dict[str, Any] = next((s for s in streams if s.get("codec_type") == "video"), {}) or {}
    audio: dict[str, Any] = next((s for s in streams if s.get("codec_type") == "audio"), {}) or {}
    return {
        "pix_fmt": video.get("pix_fmt"),
        "profile": video.get("profile"),
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "sample_rate": int(audio["sample_rate"]) if audio.get("sample_rate") else None,
        "format_name": (data.get("format") or {}).get("format_name", ""),
    }


_JSON_BLOCK = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)


def measure_loudness(
    path: Path | str,
    *,
    allowed_dirs: Sequence[Path | str] | None = None,
    target_i: float = -14.0,
    target_tp: float = -1.5,
    target_lra: float = 11.0,
    timeout: float | None = None,
) -> dict[str, float]:
    """First loudnorm pass: returns measured input_i, input_tp, input_lra, input_thresh, target_offset."""
    real = safe_input(path, allowed_dirs)
    cmd = [
        tool("ffmpeg"),
        "-hide_banner",
        "-nostats",
        "-i",
        f"file:{real}",
        "-vn",
        "-af",
        f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json",
        "-f",
        "null",
        "-",
    ]
    try:
        res = _ffmpeg.run(cmd, timeout, check=False)
    except MediaError:
        raise MediaError(f"loudness analysis timed out for {real.name}") from None
    if res.returncode != 0:
        raise MediaError(f"loudness analysis failed for {real.name}")
    match = _JSON_BLOCK.search(res.stderr)
    if not match:
        raise MediaError(f"no loudness data for {real.name} (does it have audio?)")
    raw = json.loads(match.group(0))
    result = {}
    for key in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset"):
        try:
            result[key] = float(raw[key])
        except (KeyError, ValueError):
            result[key] = float("-inf") if key != "target_offset" else 0.0
    return result
