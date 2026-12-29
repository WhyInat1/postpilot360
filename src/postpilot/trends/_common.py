"""Shared helpers for trend sources: secret lookup, settings lookup and HTTP with retries."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from postpilot import _net
from postpilot.errors import PostPilotError

DEFAULT_TIMEOUT = httpx.Timeout(15.0, connect=10.0)
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_RETRY_AFTER_S = 60.0
MAX_BODY_BYTES = 5 * 1024 * 1024


class TrendError(PostPilotError, RuntimeError):
    """A trend source failed. Messages never contain keys or tokens."""


class TrendSourceUnavailable(TrendError):
    """The source is not configured (for example, no API key in the keychain)."""


def get_secret(service: str, key: str) -> str | None:
    """Read a secret from the OS keychain through postpilot.secrets, or None if unavailable."""
    try:
        from postpilot import secrets
    except ImportError:
        return None
    getter = getattr(secrets, "get", None) or getattr(secrets, "get_secret", None)
    if getter is None:
        return None
    try:
        value = getter(service, key)
    except RuntimeError:
        return None
    if isinstance(value, dict):
        value = value.get(key)
    return value if isinstance(value, str) and value else None


def get_settings_or_none() -> Any:
    """Return the loaded Settings object, or None when the config module is not available."""
    try:
        from postpilot.config import get_settings
    except ImportError:
        return None
    return get_settings()


def setting(name: str, default: Any = None) -> Any:
    settings = get_settings_or_none()
    if settings is None:
        return default
    value = getattr(settings, name, None)
    return default if value is None else value


def mask(text: str, secrets: Iterable[str | None]) -> str:
    for s in secrets:
        if s and len(s) >= 4:
            text = text.replace(s, "****")
    return text


def _retry_after_seconds(resp: httpx.Response, fallback: float) -> float:
    raw = resp.headers.get("Retry-After")
    if not raw:
        return fallback
    raw = raw.strip()
    if re.fullmatch(r"\d+(\.\d+)?", raw):
        return min(float(raw), MAX_RETRY_AFTER_S)
    try:
        when = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return fallback
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    delta = (when - datetime.now(timezone.utc)).total_seconds()
    return max(0.0, min(delta, MAX_RETRY_AFTER_S))


def request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_retries: int = 3,
    backoff_s: float = 1.0,
    sleep: Callable[[float], None] | None = None,
    secrets: Iterable[str | None] = (),
    **kwargs: Any,
) -> httpx.Response:
    """Send a request, retrying 429/5xx and transport errors with exponential backoff.

    Retry-After is honoured (capped at 60 s). Error messages show the URL without its
    query string so keys passed as parameters never leak.
    """
    secrets = list(secrets)
    pause = sleep or time.sleep
    safe_url = url.split("?", 1)[0]
    resp = _net.send_with_retry(
        lambda: client.request(method, url, **kwargs),
        retries=max_retries,
        sleep=pause,
        base_delay=backoff_s,
        max_delay=MAX_RETRY_AFTER_S,
        max_wait=MAX_RETRY_AFTER_S,
        jitter=False,
        on_transport_error=lambda exc, _n: TrendError(
            mask(f"network error calling {safe_url}: {type(exc).__name__}", secrets)
        ),
    )
    if resp.status_code >= 400:
        raise TrendError(mask(f"{safe_url} returned HTTP {resp.status_code}", secrets))
    declared = resp.headers.get("content-length", "")
    if (declared.isdigit() and int(declared) > MAX_BODY_BYTES) or len(resp.content) > MAX_BODY_BYTES:
        raise TrendError(f"{safe_url} returned an unexpectedly large response")
    return resp


def to_datetime(value: Any) -> datetime | None:
    """Parse ISO-8601 strings, RFC-2822 strings, unix timestamps or datetimes into aware UTC datetimes."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                dt = parsedate_to_datetime(text)
            except (TypeError, ValueError):
                return None
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return None


def rank_score(index: int, total: int) -> float:
    """1.0 for the first item, falling linearly towards 0 for the last."""
    if total <= 1:
        return 1.0
    return round(1.0 - index / total, 4)
