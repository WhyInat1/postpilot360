"""HTTP plumbing shared by the platform connectors.

Explicit timeouts, retries with exponential backoff on 429/5xx and network errors
(honouring Retry-After), chunked file reads, and secret redaction on every error.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import httpx

from postpilot import _net
from postpilot.platforms.base import PlatformError
from postpilot.secrets import redact

DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
UPLOAD_TIMEOUT = httpx.Timeout(600.0, connect=15.0)
RETRY_STATUSES = _net.RETRY_STATUSES
MAX_RETRY_AFTER_S = 300.0
CHUNK_SIZE = 8 * 1024 * 1024
USER_AGENT = "postpilot360"

sleep: Callable[[float], None] = time.sleep


class HttpError(PlatformError):
    """A non-2xx response. ``payload`` is the parsed JSON body when there is one."""

    def __init__(self, message: str, status_code: int, payload: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class TransportFailure(PlatformError):
    """The request never got an HTTP answer (timeout, reset, DNS...). It may have reached the server."""


class AmbiguousPublishError(PlatformError):
    """The final "create" call failed in a way that does not prove the post was NOT created."""


def is_ambiguous(exc: BaseException) -> bool:
    """True when a failed create call may still have created the post on the platform.

    Transport failures (the request may have arrived), 5xx answers and timeouts count;
    a 4xx answer is a clear "no". Works for httpx-based calls and googleapiclient errors.
    """
    if isinstance(exc, AmbiguousPublishError | TransportFailure | httpx.TransportError | TimeoutError):
        return True
    if isinstance(exc, HttpError):
        return exc.status_code >= 500
    status = getattr(getattr(exc, "resp", None), "status", None)
    if isinstance(status, int):
        return status >= 500
    return isinstance(exc, ConnectionError)


def final_create(call: Callable[[], Any], what: str = "the post") -> Any:
    """Run the one request that makes a post or reply go live.

    Callers pass ``retries=0`` inside ``call``: a retried create can post twice. A failure
    that may still have created the post becomes :class:`AmbiguousPublishError`, which the
    publishers report as ``PublishResult(ambiguous=True)`` and the queue as ``needs_check``.
    """
    try:
        return call()
    except AmbiguousPublishError:
        raise
    except Exception as exc:
        if is_ambiguous(exc):
            raise AmbiguousPublishError(
                redact(
                    f"Could not confirm whether {what} was created ({type(exc).__name__}: {exc}). "
                    "Check the account before trying again."
                )
            ) from None
        raise


def failed_result(
    platform: Any, exc: BaseException, context: str, extra_secrets: Iterable[str | None] = ()
) -> Any:
    """PublishResult for a failed publish, marked ambiguous when the post may exist."""
    from postpilot.models import PublishResult

    err = wrap_error(exc, context, extra_secrets)
    ambiguous = isinstance(exc, AmbiguousPublishError)
    return PublishResult(platform=platform, ok=False, message=str(err), ambiguous=ambiguous)


def setting(name: str, default: Any) -> Any:
    """Read one value from ``postpilot.config`` without making it a hard import."""
    try:
        from postpilot.config import get_settings

        return getattr(get_settings(), name, default)
    except Exception:  # a broken config must not stop a fallback value
        return default


def media_path(path: Path | str | None, what: str = "media file") -> Path:
    """Resolve a path and check it sits inside the configured allowed directories."""
    if path is None:
        raise PlatformError(f"No {what} given.")
    from postpilot.config import allowed_roots, check_inside
    from postpilot.queue import publishing_root

    # The queue uploads private copies from POSTPILOT_HOME/publishing/<id>/ (see queue._stage).
    try:
        return check_inside(path, [*allowed_roots(), publishing_root()], home_exceptions=(publishing_root(),))
    except (PermissionError, FileNotFoundError) as exc:
        raise PlatformError(str(exc)) from None


def safe_url(url: str | httpx.URL) -> str:
    """URL without its query string, for error messages."""
    u = httpx.URL(str(url))
    return str(u.copy_with(query=None, fragment=None))


def retry_after_seconds(response: httpx.Response) -> float | None:
    return _net.retry_after_seconds(response)


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 60.0) -> float:
    return _net.backoff_delay(attempt, base, cap)


def _payload(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def error_for(response: httpx.Response, extra_secrets: Iterable[str | None] = ()) -> HttpError:
    body = response.text[:600] if response.content else ""
    req = response.request
    msg = f"{req.method} {safe_url(req.url)} failed with HTTP {response.status_code}"
    if body:
        msg += f": {body}"
    return HttpError(redact(msg, extra_secrets), response.status_code, _payload(response))


class Http:
    """Thin wrapper around ``httpx.Client`` that retries and never leaks secrets."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        max_retries: int = 5,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        secrets: Iterable[str | None] = (),
    ) -> None:
        self.client = client or httpx.Client(
            timeout=DEFAULT_TIMEOUT, headers={"User-Agent": USER_AGENT}, follow_redirects=False
        )
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.secrets: list[str | None] = list(secrets)

    def add_secret(self, *values: str | None) -> None:
        self.secrets.extend(values)

    def close(self) -> None:
        self.client.close()

    def request(
        self,
        method: str,
        url: str,
        *,
        retries: int | None = None,
        content_factory: Callable[[], bytes | Iterable[bytes]] | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """Send a request, retrying on 429/5xx and transport errors.

        ``content_factory`` rebuilds a streaming body for each attempt, so a
        generator over a file can be retried safely.
        """
        attempts = self.max_retries if retries is None else retries

        def send() -> httpx.Response:
            if content_factory is not None:
                kwargs["content"] = content_factory()
            return self.client.request(method, url, **kwargs)

        def transport_error(exc: httpx.TransportError, tries: int) -> Exception:
            return TransportFailure(
                redact(
                    f"{method} {safe_url(url)} failed after {tries} attempts: {type(exc).__name__}: {exc}",
                    self.secrets,
                )
            )

        def long_wait(response: httpx.Response, wait: float) -> Exception:
            return HttpError(
                redact(
                    f"{method} {safe_url(url)} is rate limited; the platform asks to wait "
                    f"{int(wait)} seconds. Try again later.",
                    self.secrets,
                ),
                response.status_code,
                _payload(response),
            )

        response = _net.send_with_retry(
            send,
            retries=attempts,
            sleep=lambda seconds: sleep(seconds),
            base_delay=self.base_delay,
            max_delay=self.max_delay,
            max_wait=MAX_RETRY_AFTER_S,
            on_transport_error=transport_error,
            on_long_wait=long_wait,
        )
        if response.status_code < 400:
            return response
        raise error_for(response, self.secrets)

    def json(self, method: str, url: str, **kwargs: Any) -> Any:
        response = self.request(method, url, **kwargs)
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            raise PlatformError(
                redact(f"{method} {safe_url(url)} returned a non-JSON response.", self.secrets)
            ) from None


def read_range(path: Path, start: int, length: int) -> bytes:
    """Read ``length`` bytes from ``start``. Only this slice is held in memory."""
    with open(path, "rb") as f:
        f.seek(start)
        return f.read(length)


def iter_file(path: Path, start: int = 0, chunk_size: int = CHUNK_SIZE) -> Iterator[bytes]:
    """Yield the file from ``start`` in chunks, never holding the whole file."""
    with open(path, "rb") as f:
        f.seek(start)
        while True:
            block = f.read(chunk_size)
            if not block:
                return
            yield block


def chunk_ranges(total: int, chunk_size: int = CHUNK_SIZE) -> Iterator[tuple[int, int]]:
    """(start, length) pairs covering ``total`` bytes."""
    start = 0
    while start < total:
        length = min(chunk_size, total - start)
        yield start, length
        start += length


def poll(
    fetch: Callable[[], Any],
    done: Callable[[Any], bool],
    *,
    interval: float = 5.0,
    timeout: float = 1800.0,
    what: str = "processing",
    next_interval: Callable[[Any], float | None] | None = None,
) -> Any:
    """Call ``fetch`` until ``done(result)`` is true or the timeout passes."""
    waited = 0.0
    while True:
        result = fetch()
        if done(result):
            return result
        if waited >= timeout:
            raise PlatformError(f"Timed out after {int(waited)}s waiting for {what}.")
        step = interval
        if next_interval is not None:
            suggested = next_interval(result)
            if suggested:
                step = max(1.0, float(suggested))
        sleep(step)
        waited += step


def wrap_error(exc: BaseException, context: str, extra_secrets: Iterable[str | None] = ()) -> PlatformError:
    """Turn any exception into a PlatformError with secrets removed."""
    if isinstance(exc, AmbiguousPublishError):
        return AmbiguousPublishError(redact(f"{context}: {exc}", extra_secrets))
    if isinstance(exc, PlatformError):
        return PlatformError(redact(f"{context}: {exc}", extra_secrets))
    return PlatformError(redact(f"{context}: {type(exc).__name__}: {exc}", extra_secrets))
