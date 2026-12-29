"""Transcreate captions and SRT subtitles into Hindi, Kannada, Tamil, Telugu and Arabic.

Transcreation means the meaning, tone and call to action carry over in natural local
language, not word-for-word. It needs Claude (``pip install 'postpilot360[ai]'`` and
``postpilot connect anthropic``); without a model it refuses with a clear message rather
than producing a poor machine translation.

Safety of the output:

* URLs, @handles, #hashtags and the brand name are swapped for placeholders before the
  text goes to the model and put back afterwards; the result is refused if any is lost.
* SRT timing is never sent to the model: only the text lines are, and they come back into
  the original cues, so every timestamp stays exactly as it was.
* The AI-tell cleaner runs on the result (its phrase list is English, so it mainly limits
  emojis and em dashes in other scripts); platform length limits are applied to captions.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from postpilot.errors import PostPilotError
from postpilot.media.srt import format_srt, parse_srt

LANGUAGES: dict[str, str] = {
    "hi": "Hindi (Devanagari script)",
    "kn": "Kannada (Kannada script)",
    "ta": "Tamil (Tamil script)",
    "te": "Telugu (Telugu script)",
    "ar": "Arabic (Modern Standard Arabic, Gulf-friendly)",
}
MAX_TEXT = 20_000
SRT_BATCH = 40
_PROTECT_RE = re.compile(r"https?://\S+|(?<![\w])[@#][\w.]+")


class LocalizeError(PostPilotError, RuntimeError):
    """Raised when localisation cannot be done safely (no model, lost placeholders, bad SRT)."""


def _lang(code: str) -> str:
    key = (code or "").strip().lower()
    if key not in LANGUAGES:
        raise LocalizeError(f"Unsupported language {code!r}; choose from {', '.join(LANGUAGES)}.")
    return key


def _client(client: Any) -> Any:
    from postpilot.content.llm import LLMUnavailable, resolve_client

    try:
        return resolve_client(client, True)
    except LLMUnavailable as exc:
        raise LocalizeError(
            "Localisation needs Claude: install the AI extra (pip install 'postpilot360[ai]') "
            f"and store a key with 'postpilot connect anthropic'. ({exc})"
        ) from None


def protect(text: str, keep: list[str] | None = None) -> tuple[str, dict[str, str]]:
    """Swap URLs, handles, hashtags and ``keep`` terms for ``[[n]]`` placeholders."""
    table: dict[str, str] = {}

    def sub(value: str) -> str:
        token = f"[[{len(table)}]]"
        table[token] = value
        return token

    out = _PROTECT_RE.sub(lambda m: sub(m.group(0)), text)
    for term in sorted({k for k in keep or [] if k.strip()}, key=len, reverse=True):
        out = re.sub(rf"(?<![\w\[]){re.escape(term)}(?![\w\]])", lambda m: sub(m.group(0)), out)
    return out, table


def restore(text: str, table: dict[str, str]) -> str:
    missing = [t for t in table if t not in text]
    if missing:
        raise LocalizeError(
            "The translation dropped protected items (links, handles, hashtags or brand names): "
            + ", ".join(table[t] for t in missing)
        )
    for token, value in table.items():
        text = text.replace(token, value)
    return text


def _system(lang: str, kind: str, brand: str) -> str:
    return (
        f"You are a native {LANGUAGES[lang]} social media copywriter. Transcreate the {kind} for "
        f"{brand or 'a brand'}'s audience: keep the meaning, facts, tone and call to action, and write "
        "the way people really write online in that language (common English tech words may stay "
        "in English). "
        "Do not add facts, emojis or hashtags. Keep every [[n]] placeholder exactly as it is, once each. "
    )


def _settings_value(name: str, default: Any) -> Any:
    try:
        from postpilot.config import get_settings

        value = getattr(get_settings(), name, None)
    except Exception:  # noqa: BLE001
        return default
    return default if value is None else value


def translate_text(
    text: str,
    lang: str,
    client: Any = None,
    platform: str | None = None,
    brand_name: str | None = None,
    keep: list[str] | None = None,
) -> str:
    """Transcreate a caption or post into ``lang``. Raises LocalizeError without a model."""
    from postpilot.content.cleaner import clean_text, length_fn
    from postpilot.content.cleaner import truncate as cut
    from postpilot.content.llm import complete

    code = _lang(lang)
    if not text.strip():
        raise LocalizeError("Nothing to translate.")
    if len(text) > MAX_TEXT:
        raise LocalizeError(f"Text is longer than {MAX_TEXT} characters; split it.")
    llm = _client(client)
    brand = brand_name if brand_name is not None else _settings_value("brand_name", "")
    masked, table = protect(text, [*(keep or []), *([brand] if brand else [])])
    reply = complete(
        llm, _system(code, "caption", brand) + "Return only the translated text.", masked, max_tokens=4000
    )
    out = clean_text(restore(reply.strip(), table), max_emojis=3)
    if platform:
        from postpilot.content.cleaner import LIMITS
        from postpilot.models import Platform

        plat = Platform(platform)
        limit = LIMITS[plat]["text"]
        if length_fn(plat)(out) > limit:
            out = cut(out, limit, measure=length_fn(plat))
    return out


def translate_srt(srt_text: str, lang: str, client: Any = None, brand_name: str | None = None) -> str:
    """Translate subtitle text into ``lang`` keeping every cue's timing unchanged."""
    from postpilot.content.cleaner import clean_text
    from postpilot.content.llm import complete, parse_json

    code = _lang(lang)
    try:
        cues = parse_srt(srt_text)
    except ValueError as exc:
        raise LocalizeError(f"Not a valid SRT file: {exc}") from None
    llm = _client(client)
    brand = brand_name if brand_name is not None else _settings_value("brand_name", "")
    for start in range(0, len(cues), SRT_BATCH):
        batch = cues[start : start + SRT_BATCH]
        masked = [protect(c.text, [brand] if brand else []) for c in batch]
        payload = "\n".join(f"{i + 1}\t{m[0].replace(chr(10), ' / ')}" for i, m in enumerate(masked))
        reply = complete(
            llm,
            _system(code, "subtitle lines", brand)
            + "Each input line is 'number<TAB>text'; ' / ' marks a line break inside one subtitle. "
            "Keep subtitles short enough to read on screen. Return only a JSON array with exactly one "
            "translated string per input line, in the same order.",
            payload,
            max_tokens=8000,
        )
        try:
            lines = parse_json(reply)
        except ValueError:
            lines = None
        if not isinstance(lines, list) or len(lines) != len(batch):
            raise LocalizeError(
                f"The model returned {len(lines) if isinstance(lines, list) else 'no'} lines for "
                f"{len(batch)} subtitles; nothing was changed. Try again."
            )
        for cue, line, (_masked, table) in zip(batch, lines, masked, strict=True):
            restored = restore(str(line).strip(), table).replace(" / ", "\n")
            cue.text = clean_text(restored, max_emojis=0)
    return format_srt(cues)


def translate_srt_file(src: Path | str, lang: str, out: Path | str | None = None, client: Any = None) -> Path:
    """Translate an SRT file inside an allowed folder. Default output: ``<name>.<lang>.srt`` beside it."""
    from postpilot.vfx.effects import checked_input, checked_output

    source = checked_input(src)
    if source.suffix.lower() != ".srt":
        raise LocalizeError("Give an .srt file.")
    code = _lang(lang)
    target = checked_output(out if out is not None else source.with_name(f"{source.stem}.{code}.srt"))
    if target == source:
        raise LocalizeError("Output must differ from the input file.")
    translated = translate_srt(source.read_text(encoding="utf-8-sig"), code, client)
    target.write_text(translated, encoding="utf-8")
    return target
