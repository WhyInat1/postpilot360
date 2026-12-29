# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import http.client
import threading

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot.platforms import _http, _oauth
from postpilot.platforms.base import PlatformError


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


@respx.mock
def test_retries_on_503_then_succeeds(env):
    route = respx.get("https://api.example.com/x").mock(
        side_effect=[httpx.Response(503), httpx.Response(502), httpx.Response(200, json={"ok": True})]
    )
    assert _http.Http().json("GET", "https://api.example.com/x") == {"ok": True}
    assert route.call_count == 3
    assert len(env.sleeps) == 2


@respx.mock
def test_respects_retry_after(env):
    respx.get("https://api.example.com/x").mock(
        side_effect=[httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json={})]
    )
    _http.Http().request("GET", "https://api.example.com/x")
    assert env.sleeps == [7.0]


@respx.mock
def test_long_retry_after_gives_up_with_clear_message(env):
    respx.get("https://api.example.com/x").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "900"})
    )
    with pytest.raises(_http.HttpError) as err:
        _http.Http().request("GET", "https://api.example.com/x")
    assert "900 seconds" in str(err.value)
    assert env.sleeps == []


@respx.mock
def test_client_errors_are_not_retried_and_are_redacted(env):
    route = respx.post("https://api.example.com/x").mock(
        return_value=httpx.Response(400, json={"error": {"message": "bad token tok-SECRET-123456"}})
    )
    client = _http.Http(secrets=["tok-SECRET-123456"])
    with pytest.raises(_http.HttpError) as err:
        client.request("POST", "https://api.example.com/x?access_token=tok-SECRET-123456")
    assert route.call_count == 1
    assert "tok-SECRET-123456" not in str(err.value)
    assert err.value.status_code == 400
    assert "access_token" not in str(err.value)  # query string dropped


@respx.mock
def test_transport_errors_retry_then_fail(env):
    respx.get("https://api.example.com/x").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(PlatformError) as err:
        _http.Http(max_retries=2).request("GET", "https://api.example.com/x")
    assert "3 attempts" in str(err.value)
    assert len(env.sleeps) == 2


@respx.mock
def test_content_factory_rebuilds_stream_each_attempt(env):
    path = env.video(size=50_000)
    bodies: list[bytes] = []

    def handler(request):
        bodies.append(request.read())
        return httpx.Response(500) if len(bodies) == 1 else httpx.Response(200)

    respx.post("https://up.example.com/").mock(side_effect=handler)
    _http.Http().request(
        "POST",
        "https://up.example.com/",
        content_factory=lambda: _http.iter_file(path, 0, 8192),
        headers={"Content-Length": "50000"},
    )
    assert len(bodies) == 2 and bodies[0] == bodies[1] == path.read_bytes()


def test_read_range_and_iter_file(env):
    path = env.video(size=10_000)
    data = path.read_bytes()
    assert _http.read_range(path, 100, 50) == data[100:150]
    assert b"".join(_http.iter_file(path, 9_000, 300)) == data[9_000:]
    assert list(_http.chunk_ranges(10, 4)) == [(0, 4), (4, 4), (8, 2)]


def test_media_path_inside_allowed_dir(env):
    path = env.video()
    assert _http.media_path(path) == path.resolve()


def test_media_path_rejects_outside_and_symlink_escape(env, tmp_path):
    outside = tmp_path / "secret.mp4"
    outside.write_bytes(b"x")
    with pytest.raises(PlatformError):
        _http.media_path(outside)
    link = env.media_dir / "link.mp4"
    link.symlink_to(outside)
    with pytest.raises(PlatformError):
        _http.media_path(link)
    with pytest.raises(PlatformError):
        _http.media_path(None)


def test_setting_falls_back(monkeypatch):
    assert _http.setting("graph_api_version", "v1") == "v26.0"
    assert _http.setting("does_not_exist", "dflt") == "dflt"


def test_poll_times_out(env):
    with pytest.raises(PlatformError, match="Timed out"):
        _http.poll(lambda: {"s": 1}, lambda r: False, interval=10, timeout=25, what="thing")


def test_wrap_error_redacts():
    err = _http.wrap_error(ValueError("token abcdefghijk"), "ctx", ["abcdefghijk"])
    assert "abcdefghijk" not in str(err) and "ctx" in str(err)


def test_pkce_pair_is_s256():
    import base64
    import hashlib

    verifier, challenge = _oauth.pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected


def _hit(url: str) -> None:
    parsed = httpx.URL(url)
    conn = http.client.HTTPConnection(parsed.host, parsed.port, timeout=5)
    conn.request("GET", parsed.raw_path.decode())
    conn.getresponse().read()
    conn.close()


def test_browser_flow_returns_code_and_checks_state():
    def fake_browser(url: str) -> None:
        q = httpx.URL(url).params
        threading.Thread(target=_hit, args=(f"{q['redirect_uri']}?code=abc&state={q['state']}",)).start()

    code, redirect = _oauth.run_browser_flow(
        lambda redirect_uri, state: f"https://auth.example.com/?redirect_uri={redirect_uri}&state={state}",
        port=0,
        open_browser=fake_browser,
        timeout=10,
    )
    assert code == "abc"
    assert redirect.startswith("http://127.0.0.1:")


def test_browser_flow_ignores_wrong_state_and_keeps_waiting():
    def fake_browser(url: str) -> None:
        q = httpx.URL(url).params

        def both() -> None:
            _hit(f"{q['redirect_uri']}?code=forged&state=forged")
            _hit(f"{q['redirect_uri']}?code=real&state={q['state']}")

        threading.Thread(target=both).start()

    code, _uri = _oauth.run_browser_flow(
        lambda redirect_uri, state: f"https://a.example/?redirect_uri={redirect_uri}&state={state}",
        port=0,
        open_browser=fake_browser,
        timeout=10,
    )
    assert code == "real"


def test_browser_flow_reports_denied_consent():
    def fake_browser(url: str) -> None:
        q = httpx.URL(url).params
        threading.Thread(
            target=_hit, args=(f"{q['redirect_uri']}?error=access_denied&state={q['state']}",)
        ).start()

    with pytest.raises(PlatformError, match="access_denied"):
        _oauth.run_browser_flow(
            lambda redirect_uri, state: f"https://a.example/?redirect_uri={redirect_uri}&state={state}",
            port=0,
            open_browser=fake_browser,
            timeout=10,
        )


def test_ask_requires_value():
    assert _oauth.ask(lambda label, secret: "  v  ", "Thing") == "v"
    assert _oauth.ask(lambda label, secret: "", "Thing", value="given") == "given"
    with pytest.raises(PlatformError):
        _oauth.ask(lambda label, secret: "", "Thing")
