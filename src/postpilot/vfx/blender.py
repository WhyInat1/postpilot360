"""Headless Blender hooks: run a user's .blend or scene script, and render turntables.

Safety rules:

* Every input file and the output folder must sit inside the allowed media folders.
* Blender runs with ``--disable-autoexec`` so Python embedded in a .blend (drivers,
  startup scripts) does not run; only the script the user passes explicitly runs.
* Paths and options reach the generated turntable script as JSON after ``--``,
  never by pasting them into Python source.
* Every run has a timeout and no shell.

Licensing: scripts that run inside Blender use its GPL-licensed Python API, so they live
in ``blender_scripts/`` under GPL-3.0-or-later with their own LICENSE file. This module is
MIT: it only launches Blender as a separate process and passes the script path.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess  # noqa: S404 - argument lists only  # nosec B404
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from postpilot.errors import PostPilotError
from postpilot.vfx.effects import checked_input, checked_output, ffmpeg_bin, run_ffmpeg

DEFAULT_TIMEOUT_S = 3600
MODEL_SUFFIXES = {".blend", ".glb", ".gltf", ".obj", ".fbx", ".stl", ".ply"}
ENGINES = {"BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES", "BLENDER_WORKBENCH"}


class BlenderError(PostPilotError, RuntimeError):
    """Raised when Blender is missing, a path is not allowed or a render fails."""


@dataclass(frozen=True)
class BlenderResult:
    returncode: int
    stdout_tail: str
    output_dir: Path


def find_blender(explicit: str | Path | None = None) -> str:
    """Locate the Blender executable: explicit path, ``POSTPILOT_BLENDER``, then PATH."""
    candidates = [explicit, os.environ.get("POSTPILOT_BLENDER"), shutil.which("blender")]
    mac = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    if mac.is_file():
        candidates.append(str(mac))
    for c in candidates:
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return str(Path(c).resolve())
    raise BlenderError(
        "Blender was not found. Install it from blender.org, or set POSTPILOT_BLENDER to its path."
    )


def build_command(
    blender: str,
    blend_file: Path | None = None,
    script: Path | None = None,
    script_args: Sequence[str] = (),
    extra: Sequence[str] = (),
) -> list[str]:
    """Assemble ``blender -b [file] --disable-autoexec -noaudio [extra] --python script -- args``."""
    cmd = [blender, "-b"]
    if blend_file is not None:
        cmd.append(str(blend_file))
    cmd += ["--disable-autoexec", "-noaudio", *extra]
    if script is not None:
        cmd += ["--python", str(script)]
    if script_args:
        cmd += ["--", *script_args]
    return cmd


def _run(cmd: list[str], timeout: float, output_dir: Path) -> BlenderResult:
    env = {
        k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT"}
    }
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell  # nosec B603
            cmd, capture_output=True, text=True, timeout=timeout, check=False, env=env
        )
    except subprocess.TimeoutExpired as exc:
        raise BlenderError(f"Blender timed out after {timeout}s and was stopped") from exc
    tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-20:])
    if proc.returncode != 0:
        raise BlenderError(f"Blender exited with {proc.returncode}:\n{tail}")
    return BlenderResult(proc.returncode, tail, output_dir)


def run_scene(
    output_dir: Path | str,
    blend_file: Path | str | None = None,
    script: Path | str | None = None,
    script_args: Sequence[str] = (),
    render_animation: bool = False,
    timeout: float = DEFAULT_TIMEOUT_S,
    blender: str | Path | None = None,
) -> BlenderResult:
    """Run a user's .blend and/or Python scene script headless.

    The script receives ``--output-dir <dir>`` plus ``script_args`` after ``--``
    (read them from ``sys.argv[sys.argv.index("--") + 1:]``). With
    ``render_animation`` and a .blend, the file's own animation range is rendered
    to ``output_dir``.
    """
    if blend_file is None and script is None:
        raise BlenderError("Give a .blend file, a Python script, or both")
    blend = checked_input(blend_file) if blend_file is not None else None
    if blend is not None and blend.suffix.lower() != ".blend":
        raise BlenderError("blend_file must be a .blend file")
    scr = checked_input(script) if script is not None else None
    if scr is not None and scr.suffix.lower() != ".py":
        raise BlenderError("script must be a .py file")
    out_dir = checked_output(Path(output_dir) / ".keep").parent
    extra: list[str] = []
    if render_animation and blend is not None:
        extra = ["-o", str(out_dir / "frame_####"), "-a"]
    args = ["--output-dir", str(out_dir), *script_args] if scr is not None else []
    cmd = build_command(find_blender(blender), blend, scr, args, extra)
    return _run(cmd, timeout, out_dir)


TURNTABLE_SCRIPT = (
    resources.files("postpilot.vfx").joinpath("blender_scripts", "turntable.py").read_text(encoding="utf-8")
)
"""Blender-side turntable script (GPL-3.0-or-later, see ``blender_scripts/LICENSE``)."""


def turntable(
    model: Path | str,
    output_dir: Path | str,
    frames: int = 120,
    width: int = 1080,
    height: int = 1080,
    fps: int = 30,
    engine: str = "BLENDER_EEVEE_NEXT",
    samples: int = 64,
    elevation_deg: float = 20.0,
    distance: float = 2.8,
    background: str = "#0E0E10",
    make_video: bool = True,
    timeout: float = DEFAULT_TIMEOUT_S,
    blender: str | Path | None = None,
) -> Path:
    """Render a 360-degree turntable of a model; returns the MP4 (or frame folder).

    The camera orbits once around the model's bounding-box centre with three
    area lights. Supported inputs: .blend, .glb/.gltf, .obj, .fbx, .stl, .ply.
    """
    src = checked_input(model)
    if src.suffix.lower() not in MODEL_SUFFIXES:
        raise BlenderError(f"Unsupported model type {src.suffix}; use one of {sorted(MODEL_SUFFIXES)}")
    if engine not in ENGINES:
        raise BlenderError(f"engine must be one of {sorted(ENGINES)}")
    if not (12 <= frames <= 3600 and 64 <= width <= 7680 and 64 <= height <= 4320 and 1 <= fps <= 120):
        raise BlenderError("frames 12..3600, size 64..7680 x 64..4320, fps 1..120")
    out_dir = checked_output(Path(output_dir) / ".keep").parent
    opts = {
        "model": str(src),
        "output_dir": str(out_dir),
        "frames": frames,
        "width": width,
        "height": height,
        "fps": fps,
        "engine": engine,
        "samples": samples,
        "elevation_deg": elevation_deg,
        "distance": distance,
        "background": background if len(background) == 7 and background.startswith("#") else "#0E0E10",
    }
    exe = find_blender(blender)
    with tempfile.TemporaryDirectory(prefix="postpilot-blender-") as tmp:
        script = Path(tmp) / "turntable.py"
        script.write_text(TURNTABLE_SCRIPT, encoding="utf-8")
        cmd = build_command(exe, None, script, [json.dumps(opts)])
        _run(cmd, timeout, out_dir)
    if not make_video:
        return out_dir
    video = out_dir / "turntable.mp4"
    run_ffmpeg(
        [
            ffmpeg_bin(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-framerate",
            str(fps),
            "-start_number",
            "1",
            "-i",
            str(out_dir / "frame_%04d.png"),
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(video),
        ],
        timeout=timeout,
    )
    return video
