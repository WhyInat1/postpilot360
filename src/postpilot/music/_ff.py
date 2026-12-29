"""ffmpeg plumbing shared by the music modules: run with an argument list and capture output."""

from __future__ import annotations

from collections.abc import Sequence

from postpilot import _ffmpeg
from postpilot.errors import PostPilotError

DEFAULT_TIMEOUT_S = 1800


class MusicError(PostPilotError, RuntimeError):
    """Raised when analysis, matching, scoring or mixing fails."""


def capture(args: Sequence[str], timeout: float | None = DEFAULT_TIMEOUT_S) -> tuple[bytes, str]:
    """Run an ffmpeg/ffprobe argv and return (stdout bytes, stderr text)."""
    res = _ffmpeg.run(args, timeout, label="ffmpeg", error=MusicError)
    return res.stdout, res.stderr


def merge_regions(regions: Sequence[tuple[float, float]], gap: float = 0.0) -> list[tuple[float, float]]:
    """Sort and merge intervals that overlap or sit closer than ``gap`` seconds."""
    out: list[tuple[float, float]] = []
    for start, end in sorted((float(a), float(b)) for a, b in regions if b > a):
        if out and start - out[-1][1] <= gap:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out
