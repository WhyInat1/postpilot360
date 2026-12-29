"""Browser-based OAuth helpers: PKCE, state, a one-shot loopback receiver and prompts."""

from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import secrets
import threading
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from postpilot.platforms.base import PlatformError

DEFAULT_PORT = 8765
DEFAULT_PATH = "/callback"

Prompt = Callable[[str, bool], str]

_DONE_PAGE = (
    b"<!doctype html><html><head><meta charset='utf-8'><title>PostPilot 360</title></head>"
    b"<body style='font-family:system-ui;margin:3rem'><h2>PostPilot 360 is connected.</h2>"
    b"<p>You can close this tab and go back to the terminal.</p></body></html>"
)


def default_prompt(label: str, secret: bool) -> str:
    """Ask on the terminal. Secret values are read without echo."""
    value = getpass.getpass(f"{label}: ") if secret else input(f"{label}: ")
    return value.strip()


def ask(prompt: Prompt, label: str, secret: bool = False, value: str | None = None) -> str:
    if value:
        return value.strip()
    answer = prompt(label, secret).strip()
    if not answer:
        raise PlatformError(f"{label} is required.")
    return answer


def pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge) using S256 (RFC 7636)."""
    verifier = secrets.token_urlsafe(64)[:128]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def new_state() -> str:
    return secrets.token_urlsafe(24)


class _Handler(BaseHTTPRequestHandler):
    server_version = "postpilot360"
    sys_version = ""

    def do_GET(self) -> None:  # name fixed by BaseHTTPRequestHandler
        parsed = urlparse(self.path)
        srv: _OneShotServer = self.server  # type: ignore[assignment]
        if parsed.path != srv.expected_path:
            self.send_response(404)
            self.end_headers()
            return
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        expected = srv.expected_state
        if expected is not None and not hmac.compare_digest(params.get("state", ""), expected):
            # Not our sign-in (a stale tab, or another page probing the port): ignore it and
            # keep waiting for the real redirect.
            self.send_response(400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"This sign-in link does not belong to the running PostPilot 360 session.")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(_DONE_PAGE)
        srv.result = params
        srv.got_result.set()

    def log_message(self, format: str, *args: object) -> None:
        return


class _OneShotServer(HTTPServer):
    def __init__(self, host: str, port: int, path: str) -> None:
        super().__init__((host, port), _Handler)
        self.expected_path = path
        self.expected_state: str | None = None
        self.result: dict[str, str] | None = None
        self.got_result = threading.Event()


class LoopbackReceiver:
    """Listens on 127.0.0.1 for exactly one OAuth redirect."""

    def __init__(
        self,
        port: int = DEFAULT_PORT,
        path: str = DEFAULT_PATH,
        host_name: str = "127.0.0.1",
        state: str | None = None,
    ) -> None:
        self._server = _OneShotServer("127.0.0.1", port, path)
        self._server.expected_state = state
        self.port = self._server.server_address[1]
        self.path = path
        self.host_name = host_name
        self._thread = threading.Thread(target=self._serve, daemon=True)

    @property
    def redirect_uri(self) -> str:
        return f"http://{self.host_name}:{self.port}{self.path}"

    def _serve(self) -> None:
        while not self._server.got_result.is_set():
            self._server.handle_request()

    def __enter__(self) -> LoopbackReceiver:
        self._server.timeout = 0.5
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.got_result.set()
        self._thread.join(timeout=2)
        self._server.server_close()

    def wait(self, timeout: float) -> dict[str, str]:
        if not self._server.got_result.wait(timeout) or self._server.result is None:
            raise PlatformError("Timed out waiting for the browser sign-in to finish.")
        return self._server.result


def run_browser_flow(
    build_url: Callable[[str, str], str],
    *,
    port: int = DEFAULT_PORT,
    path: str = DEFAULT_PATH,
    host_name: str = "127.0.0.1",
    open_browser: Callable[[str], object] = webbrowser.open,
    timeout: float = 300.0,
) -> tuple[str, str]:
    """Open the consent page and wait for the redirect.

    ``build_url(redirect_uri, state)`` returns the authorize URL. Returns
    ``(code, redirect_uri)`` after checking ``state`` matches.
    """
    state = new_state()
    with LoopbackReceiver(port, path, host_name, state=state) as receiver:
        url = build_url(receiver.redirect_uri, state)
        print(f"Opening your browser to sign in. If it does not open, visit:\n{url}")
        open_browser(url)
        params = receiver.wait(timeout)
        redirect_uri = receiver.redirect_uri
    if "error" in params:
        from postpilot.textsafe import strip_hidden

        detail = strip_hidden(params.get("error_description") or params["error"])[:300]
        raise PlatformError(f"Sign-in was not completed: {detail}")
    if not hmac.compare_digest(params.get("state", ""), state):
        raise PlatformError("Sign-in response had the wrong state value; aborting for safety.")
    code = params.get("code")
    if not code:
        raise PlatformError("Sign-in response had no authorization code.")
    return code, redirect_uri
