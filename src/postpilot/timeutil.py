"""Date and time helpers shared by the queue, the scheduler, the CLI and the MCP server.

Two rules apply everywhere:

* ISO 8601 text is parsed by :func:`parse_dt`, which accepts a trailing ``Z`` on every
  supported Python (``datetime.fromisoformat`` only learned that in 3.11).
* A time without a UTC offset means wall-clock time in the user's ``timezone`` setting
  (``config.toml``), never UTC. :func:`to_aware` applies that rule once, so "18:30" in the
  queue, the scheduler and the MCP server always means the same moment.
"""

from __future__ import annotations

from datetime import datetime, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from postpilot.errors import PostPilotError


class TimeParseError(PostPilotError, ValueError):
    """Raised for text that is not an ISO 8601 date and time, or an unknown time zone."""


def zone(name: str) -> tzinfo:
    """``ZoneInfo`` for an IANA name such as ``Asia/Kolkata``; ``UTC`` is always available."""
    if name.upper() == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise TimeParseError(f"Unknown time zone {name!r}; use an IANA name such as Asia/Kolkata.") from exc


def configured_zone() -> tzinfo:
    """The user's ``timezone`` setting, or UTC when the config cannot be read."""
    try:
        from postpilot.config import get_settings

        return zone(get_settings().timezone)
    except Exception:  # noqa: BLE001 - a broken config must not stop a date from parsing
        return timezone.utc


def to_aware(value: datetime, tz: tzinfo | str | None = None) -> datetime:
    """Attach ``tz`` (default: the configured time zone) to a naive datetime; keep aware ones."""
    if value.tzinfo is not None and value.tzinfo.utcoffset(value) is not None:
        return value
    target = zone(tz) if isinstance(tz, str) else (tz or configured_zone())
    return value.replace(tzinfo=target)


def parse_dt(value: str | datetime, tz: tzinfo | str | None = None) -> datetime:
    """Parse ISO 8601 text (``Z`` suffix allowed) into an aware datetime.

    Text without an offset is read as wall-clock time in ``tz`` (default: the configured
    time zone). Raises :class:`TimeParseError` with a readable message otherwise.
    """
    if isinstance(value, datetime):
        return to_aware(value, tz)
    text = str(value).strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise TimeParseError(
            f"{str(value)[:40]!r} is not an ISO 8601 date and time, e.g. 2027-01-05T18:30:00+05:30"
        ) from exc
    return to_aware(parsed, tz)


__all__ = ["TimeParseError", "configured_zone", "parse_dt", "to_aware", "zone"]
