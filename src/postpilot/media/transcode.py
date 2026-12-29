"""Build platform-ready variants of a video with ffmpeg (argument lists only, no shell)."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from postpilot import _ffmpeg
from postpilot.media import probe as probe_mod
from postpilot.media.paths import MediaError, safe_input, safe_output, tool
from postpilot.media.presets import Preset, check_media, get_preset, within_size
from postpilot.models import MediaInfo

FrameMode = Literal["blur", "crop", "pad"]
DEFAULT_TARGETS = ("youtube_master", "vertical", "square")
LOUDNESS_TARGET = {"I": -14.0, "TP": -1.5, "LRA": 11.0}


@dataclass
class VariantResult:
    name: str
    path: Path
    info: MediaInfo
    copied: bool = False
    warnings: list[str] = field(default_factory=list)


def _even(value: int) -> int:
    return max(2, value // 2 * 2)


def video_filter(preset: Preset, src: MediaInfo, mode: FrameMode = "blur") -> str:
    """Filtergraph taking [0:v] and producing [v]."""
    pre = []
    if preset.fps_max and src.fps > preset.fps_max + 0.01:
        pre.append(f"fps={preset.fps_max:g}")
    head = "[0:v]" + (",".join(pre) + "," if pre else "")
    tail = "setsar=1,format=yuv420p[v]"

    if preset.fit == "keep":
        return f"{head}scale=trunc(iw/2)*2:trunc(ih/2)*2,{tail}"
    if preset.fit == "within":
        w, h = within_size(preset, src.width, src.height)
        return f"{head}scale={w}:{h}:flags=lanczos,{tail}"

    W, H = preset.width or src.width, preset.height or src.height
    same_aspect = src.height and abs(src.width / src.height - W / H) < 0.01
    if same_aspect:
        return f"{head}scale={W}:{H}:flags=lanczos,{tail}"
    if mode == "crop":
        return f"{head}scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},{tail}"
    if mode == "pad":
        return (
            f"{head}scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,{tail}"
        )
    bw, bh = _even(W // 4), _even(H // 4)
    return (
        f"{head}split=2[bg][fg];"
        f"[bg]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
        f"boxblur=10:2,scale={W}:{H}[bgb];"
        f"[fg]scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos[fgs];"
        f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,{tail}"
    )


def loudnorm_filter(measured: dict[str, float] | None = None) -> str:
    base = f"loudnorm=I={LOUDNESS_TARGET['I']}:TP={LOUDNESS_TARGET['TP']}:LRA={LOUDNESS_TARGET['LRA']}"
    if not measured:
        return base
    return (
        f"{base}:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
        f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
        f":offset={measured['target_offset']}:linear=true"
    )


def build_command(
    src: MediaInfo,
    out_path: Path,
    preset: Preset,
    *,
    mode: FrameMode = "blur",
    audio_filter: str | None = None,
    speed: str = "slow",
    duration_s: float | None = None,
    copy: bool = False,
) -> list[str]:
    cmd = [tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", f"file:{src.path}"]
    if duration_s:
        cmd += ["-t", f"{duration_s:.3f}"]
    cmd += ["-map_metadata", "-1"]
    if copy:
        cmd += ["-map", "0:v:0", "-map", "0:a:0?", "-c", "copy"]
    else:
        cmd += ["-filter_complex", video_filter(preset, src, mode), "-map", "[v]", "-map", "0:a:0?"]
        cmd += ["-c:v", "libx264", "-preset", speed, "-crf", str(preset.crf), "-profile:v", "high"]
        if preset.max_bitrate_kbps:
            cmd += ["-maxrate", f"{preset.max_bitrate_kbps}k", "-bufsize", f"{preset.max_bitrate_kbps * 2}k"]
        if src.audio_codec:
            if audio_filter:
                cmd += ["-af", audio_filter]
            cmd += [
                "-c:a",
                "aac",
                "-b:a",
                f"{preset.audio_bitrate_kbps}k",
                "-ar",
                str(preset.audio_rate),
                "-ac",
                "2",
            ]
    cmd += ["-movflags", "+faststart", f"file:{out_path}"]
    return cmd


def _can_copy(src: MediaInfo, preset: Preset, allowed_dirs: Sequence[Path | str] | None) -> bool:
    if preset.fit != "keep" or src.video_codec != "h264" or src.audio_codec not in (None, "aac"):
        return False
    details = probe_mod.stream_details(src.path, allowed_dirs=allowed_dirs)
    container_ok = any(f in (details.get("format_name") or "") for f in ("mp4", "mov"))
    return container_ok and details.get("pix_fmt") == "yuv420p" and src.width % 2 == 0 and src.height % 2 == 0


def _default_out_dir(src: Path) -> Path:
    try:
        from postpilot.config import get_settings
    except ImportError:
        return src.parent / "postpilot-out"
    settings = get_settings()
    out = getattr(settings, "media_output_dir", None) or getattr(settings, "output_dir", None)
    return Path(out) if out else src.parent / "postpilot-out"


def _run(cmd: list[str], timeout: float | None, label: str) -> None:
    try:
        res = _ffmpeg.run(cmd, timeout, check=False)
    except MediaError:
        raise MediaError(f"ffmpeg timed out while making {label}") from None
    if res.returncode != 0:
        lines = res.stderr.strip().splitlines()
        raise MediaError(f"ffmpeg failed while making {label}: {lines[-1] if lines else 'unknown error'}")


def make_variant(
    src_path: Path | str,
    preset: str | Preset = "youtube_master",
    out_path: Path | str | None = None,
    *,
    out_dir: Path | str | None = None,
    mode: FrameMode = "blur",
    upscale: bool = False,
    loudnorm: bool | None = None,
    two_pass_loudnorm: bool = True,
    allow_copy: bool = True,
    trim_to_limit: bool = True,
    speed: str = "slow",
    allowed_dirs: Sequence[Path | str] | None = None,
    timeout: float | None = None,
) -> VariantResult:
    """Encode one variant. upscale=True with the YouTube master switches to the 2160p lanczos preset.

    The YouTube master is stream-copied when the source is already H.264/AAC yuv420p MP4 and no
    loudness change is asked for. Metadata (including any GPS location) is always stripped.
    """
    chosen = get_preset(preset)
    if upscale and chosen.name == "youtube_master":
        chosen = get_preset("youtube_4k")
    real = safe_input(src_path, allowed_dirs)
    src = probe_mod.probe(real, allowed_dirs=allowed_dirs)
    warnings: list[str] = []

    if out_path is None:
        folder = Path(out_dir) if out_dir is not None else _default_out_dir(real)
        out_path = folder / f"{real.stem}.{chosen.name}.mp4"
    out = safe_output(out_path, allowed_dirs)
    if out == real:
        raise MediaError("output path would overwrite the source file")

    duration = None
    if chosen.max_duration_s and src.duration_s > chosen.max_duration_s:
        if trim_to_limit:
            duration = chosen.max_duration_s
            warnings.append(f"trimmed from {src.duration_s:.1f} s to the {chosen.max_duration_s:.0f} s limit")
        else:
            warnings.append(f"longer than the {chosen.max_duration_s:.0f} s limit for {chosen.name}")
    if chosen.name == "youtube_4k" and min(src.width, src.height) >= 2160:
        warnings.append("source is already 2160p or larger; no upscale applied")

    apply_loudnorm = chosen.loudnorm if loudnorm is None else loudnorm
    audio_filter = None
    if apply_loudnorm and src.audio_codec:
        measured = None
        if two_pass_loudnorm:
            measured = probe_mod.measure_loudness(real, allowed_dirs=allowed_dirs)
            if measured["input_i"] == float("-inf") or measured["input_i"] < -70:
                measured, apply_loudnorm = None, False
                warnings.append("audio is silent; loudness normalisation skipped")
        if apply_loudnorm:
            audio_filter = loudnorm_filter(measured)

    copy = (
        allow_copy
        and not apply_loudnorm
        and duration is None
        and chosen.name == "youtube_master"
        and _can_copy(src, chosen, allowed_dirs)
    )
    partial = out.with_name(f".{out.stem}.partial{out.suffix}")
    cmd = build_command(
        src,
        partial,
        chosen,
        mode=mode,
        audio_filter=audio_filter,
        speed=speed,
        duration_s=duration,
        copy=copy,
    )
    try:
        _run(cmd, timeout, chosen.name)
        os.replace(partial, out)
    finally:
        with contextlib.suppress(FileNotFoundError):
            partial.unlink()

    info = probe_mod.probe(out, allowed_dirs=allowed_dirs)
    warnings += [w for w in check_media(info, chosen) if "codec" not in w]
    return VariantResult(name=chosen.name, path=out, info=info, copied=copy, warnings=warnings)


def make_variants(
    src_path: Path | str,
    targets: Sequence[str | Preset] = DEFAULT_TARGETS,
    *,
    out_dir: Path | str | None = None,
    upscale: bool = False,
    mode: FrameMode = "blur",
    speed: str = "slow",
    allowed_dirs: Sequence[Path | str] | None = None,
    timeout: float | None = None,
) -> dict[str, VariantResult]:
    """Make several variants of one source, keyed by preset name."""
    results: dict[str, VariantResult] = {}
    for target in targets:
        result = make_variant(
            src_path,
            target,
            out_dir=out_dir,
            upscale=upscale,
            mode=mode,
            speed=speed,
            allowed_dirs=allowed_dirs,
            timeout=timeout,
        )
        results[result.name] = result
    return results
