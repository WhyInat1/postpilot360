"""Path safety for media: only files inside the configured allowed directories are touched.

This is a thin wrapper over :func:`postpilot.config.check_inside`, the one allowed-folder
rule in the package, that turns its errors into :class:`MediaError` for the media modules.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from postpilot.errors import PostPilotError


class MediaError(PostPilotError, RuntimeError):
    """A media operation failed or was refused."""


def _configured_dirs() -> list[Path]:
    from postpilot.config import allowed_roots as config_roots

    return config_roots()


def allowed_roots(allowed_dirs: Sequence[Path | str] | None = None) -> list[Path]:
    dirs = [Path(d) for d in allowed_dirs] if allowed_dirs is not None else _configured_dirs()
    roots = [d.expanduser().resolve() for d in dirs]
    if not roots:
        raise MediaError(
            "no allowed media directories are configured; add folders to allowed_media_dirs in the config"
        )
    return roots


def _check(path: Path | str, allowed_dirs: Sequence[Path | str] | None, must_exist: bool) -> Path:
    from postpilot.config import PathNotAllowedError, check_inside

    try:
        return check_inside(path, allowed_roots(allowed_dirs), must_exist=must_exist)
    except PathNotAllowedError as exc:
        raise MediaError(str(exc)) from None
    except FileNotFoundError as exc:
        raise MediaError(str(exc)) from None


def safe_input(path: Path | str, allowed_dirs: Sequence[Path | str] | None = None) -> Path:
    """Resolve symlinks and return the real path if it is an existing file inside an allowed directory."""
    return _check(path, allowed_dirs, must_exist=True)


def safe_output(path: Path | str, allowed_dirs: Sequence[Path | str] | None = None) -> Path:
    """Return the resolved output path, creating its folder, if it lies inside an allowed directory."""
    resolved = _check(path, allowed_dirs, must_exist=False)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def tool(name: str) -> str:
    """Absolute path of ffmpeg/ffprobe, or a clear error if it is not installed."""
    from postpilot import _ffmpeg

    return _ffmpeg.bin(name)
