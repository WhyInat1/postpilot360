"""Hashtag helpers: CamelCase conversion, dedupe, extraction and per-platform caps."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from postpilot.models import Platform

# Hard maximum the platform accepts (Instagram: 5 per post since 2025; YouTube ignores all
# hashtags past 15) or a sensible ceiling beyond which reach drops.
CAPS: dict[Platform, int] = {
    Platform.INSTAGRAM: 5,
    Platform.YOUTUBE: 15,
    Platform.FACEBOOK: 5,
    Platform.LINKEDIN: 3,
    Platform.X: 2,
}
MAX_TAG_CHARS = 50

_HASHTAG_RE = re.compile(r"(?<![\w&#])#([^\s#!$%^&*()+=\[\]{};:'\",.<>/?\\|`~@\-]+)")


def _is_tag_char(ch: str) -> bool:
    cat = unicodedata.category(ch)
    return ch == "_" or cat[0] in ("L", "M", "N")


def to_hashtag(text: str) -> str | None:
    """'kinetic installation' -> '#KineticInstallation'; 'LED wall' -> '#LEDWall'.

    Words already containing capitals keep them; Indic and other scripts pass through.
    Returns None if nothing usable is left or the tag would be digits only.
    """
    text = unicodedata.normalize("NFC", text.strip().lstrip("#"))
    words = re.split(r"[\s\-_/.,:;&+]+", text)
    out = []
    for word in words:
        cleaned = "".join(ch for ch in word if _is_tag_char(ch))
        if not cleaned:
            continue
        if cleaned.islower():
            cleaned = cleaned[0].upper() + cleaned[1:]
        out.append(cleaned)
    tag = "".join(out)[:MAX_TAG_CHARS]
    if not tag or tag.isdigit():
        return None
    return f"#{tag}"


def normalize(tags: Iterable[str]) -> list[str]:
    """Convert to hashtags and drop case-insensitive duplicates, keeping first-seen order."""
    seen: set[str] = set()
    out: list[str] = []
    for raw in tags:
        tag = to_hashtag(raw)
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return out


def cap_for(platform: Platform | str) -> int:
    return CAPS[Platform(platform)]


def hashtags_for(platform: Platform | str, *groups: Iterable[str], limit: int | None = None) -> list[str]:
    """Merge keyword groups into deduped CamelCase hashtags, capped for the platform."""
    cap = cap_for(platform)
    if limit is not None:
        cap = min(cap, max(0, limit))
    merged = normalize(t for group in groups for t in group)
    return merged[:cap]


def extract(text: str) -> list[str]:
    return [f"#{m}" for m in _HASHTAG_RE.findall(text)]


def remove(text: str) -> str:
    """Remove hashtags from text and tidy the whitespace left behind."""
    text = _HASHTAG_RE.sub("", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def limit_in_text(text: str, max_tags: int) -> str:
    """Keep the first max_tags hashtags in text and remove the rest (and duplicates)."""
    seen: set[str] = set()
    kept = 0

    def repl(m: re.Match[str]) -> str:
        nonlocal kept
        key = m.group(1).lower()
        if key in seen or kept >= max_tags:
            return ""
        seen.add(key)
        kept += 1
        return m.group(0)

    out = _HASHTAG_RE.sub(repl, text)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"[ \t]+\n", "\n", out)
    return out.strip()


def format_line(tags: Iterable[str]) -> str:
    return " ".join(tags)
