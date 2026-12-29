"""SRT subtitle parsing and writing, shared by chapters (SEO) and subtitle translation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from postpilot.errors import PostPilotError

_TIME = r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
_TIMING_RE = re.compile(rf"^\s*{_TIME}\s*-->\s*{_TIME}")
MAX_SRT_BYTES = 5 * 1024 * 1024


class SRTError(PostPilotError, ValueError):
    """Raised for text that is not valid SRT."""


@dataclass
class Cue:
    index: int
    start: float  # seconds
    end: float
    text: str


def _seconds(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def timestamp(seconds: float) -> str:
    """``HH:MM:SS,mmm`` as SRT writes it."""
    total_ms = max(0, round(seconds * 1000))
    h, rem = divmod(total_ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(text: str) -> list[Cue]:
    """Parse SRT text into cues. Tolerates a BOM, CRLF line ends and missing index lines."""
    if len(text.encode("utf-8", "ignore")) > MAX_SRT_BYTES:
        raise SRTError("Subtitle file is larger than 5 MB.")
    blocks = re.split(r"\n\s*\n", text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip())
    cues: list[Cue] = []
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip() != ""]
        if not lines:
            continue
        if _TIMING_RE.match(lines[0]):
            timing_at = 0
        elif len(lines) > 1 and _TIMING_RE.match(lines[1]):
            timing_at = 1
        else:
            raise SRTError(f"Not an SRT block: {lines[0][:60]!r}")
        m = _TIMING_RE.match(lines[timing_at])
        if m is None:  # pragma: no cover - matched above
            raise SRTError("Bad timing line.")
        start, end = _seconds(*m.groups()[:4]), _seconds(*m.groups()[4:])
        if end < start:
            raise SRTError(f"Cue ends before it starts: {lines[timing_at]!r}")
        cues.append(Cue(len(cues) + 1, start, end, "\n".join(lines[timing_at + 1 :]).strip()))
    if not cues:
        raise SRTError("No subtitles found.")
    return cues


def format_srt(cues: list[Cue]) -> str:
    out = []
    for i, c in enumerate(cues, start=1):
        out.append(f"{i}\n{timestamp(c.start)} --> {timestamp(c.end)}\n{c.text.strip()}\n")
    return "\n".join(out)
