"""The one place PostPilot starts ffmpeg, ffprobe and other media tools.

Every call is an argument list handed to ``subprocess.run`` without a shell, with a
timeout. Failures raise :class:`postpilot.media.paths.MediaError` (or the error class the
caller passes, so each module keeps its own error type) with the last lines of stderr.
"""

from __future__ import annotations

import json
import shutil
import subprocess  # noqa: S404 - argument lists only, never shell=True  # nosec B404
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NamedTuple

DEFAULT_TIMEOUT_S = 1800.0
PROBE_TIMEOUT_S = 120.0

_HINTS = {
    "ffmpeg": "install ffmpeg 6 or newer",
    "ffprobe": "it ships with ffmpeg",
}


class Result(NamedTuple):
    returncode: int
    stdout: bytes
    stderr: str


def _media_error() -> type[Exception]:
    from postpilot.media.paths import MediaError

    return MediaError


def bin(name: str, error: type[Exception] | None = None) -> str:  # noqa: A001 - public name by design
    """Absolute path of ``name`` on PATH, or a clear error if it is not installed."""
    found = shutil.which(name)
    if not found:
        hint = _HINTS.get(name, "install it and make sure it is on PATH")
        raise (error or _media_error())(f"{name} was not found on PATH; {hint}")
    return found


def run(
    argv: Sequence[str],
    timeout: float | None = DEFAULT_TIMEOUT_S,
    *,
    check: bool = True,
    cwd: Path | str | None = None,
    stdin: bytes | None = None,
    label: str | None = None,
    error: type[Exception] | None = None,
) -> Result:
    """Run a fixed argument list. ``argv[0]`` must be an absolute executable path.

    With ``check`` (the default) a non-zero exit raises ``error`` (default MediaError) with
    the last 12 lines of stderr. A timeout always raises.
    """
    err = error or _media_error()
    what = label or Path(str(argv[0])).name
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell  # nosec B603
            [str(a) for a in argv],
            capture_output=True,
            timeout=timeout,
            check=False,
            cwd=cwd,
            input=stdin,
        )
    except subprocess.TimeoutExpired:
        raise err(f"{what} timed out after {timeout}s") from None
    except OSError as exc:
        raise err(f"{what} could not start: {exc}") from None
    stderr = proc.stderr.decode("utf-8", errors="replace")
    if check and proc.returncode != 0:
        tail = "\n".join(stderr.strip().splitlines()[-12:]) or "unknown error"
        raise err(f"{what} failed (exit {proc.returncode}):\n{tail}")
    return Result(proc.returncode, proc.stdout, stderr)


def probe(
    path: Path | str, timeout: float = PROBE_TIMEOUT_S, error: type[Exception] | None = None
) -> dict[str, Any]:
    """ffprobe JSON (format and streams) for one file."""
    p = Path(path)
    argv = [bin("ffprobe", error), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
            f"file:{p}"]
    err = error or _media_error()
    try:
        res = run(argv, timeout, label="ffprobe", error=error)
    except Exception as exc:  # noqa: BLE001 - re-raised with the file name
        if isinstance(exc, err):
            last = str(exc).strip().splitlines()[-1:] or ["unknown error"]
            raise err(f"ffprobe could not read {p.name}: {last[0]}") from None
        raise
    try:
        return json.loads(res.stdout or b"{}")
    except ValueError:
        raise err(f"ffprobe returned unreadable output for {p.name}") from None


__all__ = ["DEFAULT_TIMEOUT_S", "Result", "bin", "probe", "run"]
