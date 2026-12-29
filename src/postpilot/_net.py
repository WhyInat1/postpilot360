"""The one retry loop for HTTP calls (platforms, trends, music sources, voice).

``send_with_retry`` re-sends on transport errors and 429/5xx answers with exponential
backoff, honouring ``Retry-After`` (seconds or an HTTP date) and X's
``x-rate-limit-reset``. It returns the final response, whatever its status, so each caller
keeps its own error type and wording. Callers that create posts pass ``retries=0``.
"""

from __future__ import annotations

import email.utils
import random
import time
from collections.abc import Callable
from datetime import datetime, timezone

import httpx

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_jitter = random.SystemRandom()


def retry_after_seconds(response: httpx.Response) -> float | None:
    """Seconds the server asks us to wait, or None when it does not say."""
    raw = response.headers.get("retry-after")
    if raw:
        raw = raw.strip()
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
        try:
            when = email.utils.parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    reset = response.headers.get("x-rate-limit-reset")
    if response.status_code == 429 and reset and reset.isdigit():
        return max(0.0, float(reset) - time.time())
    return None


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 60.0, jitter: bool = True) -> float:
    """``base * 2**attempt`` capped at ``cap``, plus up to half a second of jitter."""
    delay = min(cap, base * (2**attempt))
    return delay + (_jitter.uniform(0, 0.5) if jitter else 0.0)


def send_with_retry(
    send: Callable[[], httpx.Response],
    *,
    retries: int,
    sleep: Callable[[float], None] = time.sleep,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    max_wait: float | None = None,
    jitter: bool = True,
    on_transport_error: Callable[[httpx.TransportError, int], Exception] | None = None,
    on_long_wait: Callable[[httpx.Response, float], Exception] | None = None,
    retry_if: Callable[[httpx.Response], bool] | None = None,
) -> httpx.Response:
    """Call ``send`` until it gives a non-retryable answer or ``retries`` re-sends are used up.

    * Transport errors are retried; after the last one ``on_transport_error(exc, attempts)``
      gives the exception to raise (default: the original error).
    * 429/5xx answers are retried unless ``retry_if(response)`` says no. A ``Retry-After``
      longer than ``max_wait`` raises ``on_long_wait(response, wait)`` when given, else the
      wait is capped at ``max_wait``.
    """
    attempt = 0
    while True:
        try:
            response = send()
        except httpx.TransportError as exc:
            if attempt >= retries:
                if on_transport_error is not None:
                    raise on_transport_error(exc, attempt + 1) from None
                raise
            sleep(backoff_delay(attempt, base_delay, max_delay, jitter))
            attempt += 1
            continue
        retryable = response.status_code in RETRY_STATUSES and (retry_if is None or retry_if(response))
        if not retryable or attempt >= retries:
            return response
        wait = retry_after_seconds(response)
        if wait is not None and max_wait is not None and wait > max_wait:
            if on_long_wait is not None:
                raise on_long_wait(response, wait)
            wait = max_wait
        sleep(wait if wait is not None else backoff_delay(attempt, base_delay, max_delay, jitter))
        attempt += 1


__all__ = ["RETRY_STATUSES", "backoff_delay", "retry_after_seconds", "send_with_retry"]
