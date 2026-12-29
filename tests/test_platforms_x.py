# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import base64
import http.client
import threading
import time

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.models import MediaInfo, Platform, PostDraft
from postpilot.platforms.x import XPublisher, weighted_length

API = "https://api.x.com"
TOKEN = "x-access-token-abcdef0123"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def connected(**over):
    creds = {
        "client_id": "cid",
        "client_secret": "",
        "access_token": TOKEN,
        "refresh_token": "x-refresh-token-999",
        "expires_at": int(time.time()) + 3600,
    }
    creds.update(over)
    secrets.set_secret("x", creds)


def test_weighted_length_counts_urls_as_23():
    assert weighted_length("hi https://example.com/a/very/long/path/that/goes/on") == 3 + 23


def test_validate(env):
    path = env.video("v.mp4", size=1000)
    pub = XPublisher()
    assert pub.validate(PostDraft(platform=Platform.X, text="hello"), None) == []
    info = MediaInfo(path=path, width=1, height=1, duration_s=200, fps=30, video_codec="h264", size_bytes=1)
    problems = " ".join(pub.validate(PostDraft(platform=Platform.X, text="x" * 281, media_path=path), info))
    assert "281" in problems and "140 s" in problems
    assert (
        pub.validate(PostDraft(platform=Platform.X, text="x" * 281, extra={"max_chars": 25000}), None) == []
    )
    bad = env.video("v.mkv", size=10)
    assert "does not accept" in " ".join(pub.validate(PostDraft(platform=Platform.X, media_path=bad), None))


@respx.mock
def test_text_post(env):
    connected()
    route = respx.post(f"{API}/2/tweets").mock(return_value=httpx.Response(201, json={"data": {"id": "123"}}))
    result = XPublisher().publish(PostDraft(platform=Platform.X, text="hello"))
    assert result.ok and result.url == "https://x.com/i/web/status/123"
    assert route.calls.last.request.headers["Authorization"] == f"Bearer {TOKEN}"


@respx.mock
def test_chunked_media_upload_then_post(env, monkeypatch):
    connected()
    monkeypatch.setattr("postpilot.platforms.x.APPEND_CHUNK", 4000)
    path = env.video("v.mp4", size=10_000)
    init = respx.post(f"{API}/2/media/upload/initialize").mock(
        return_value=httpx.Response(200, json={"data": {"id": "M1"}})
    )
    segments: list[bytes] = []

    def append(request):
        body = request.read()
        assert b'name="segment_index"' in body
        segments.append(body)
        return httpx.Response(204)

    respx.post(f"{API}/2/media/upload/M1/append").mock(side_effect=append)
    respx.post(f"{API}/2/media/upload/M1/finalize").mock(
        return_value=httpx.Response(
            200, json={"data": {"id": "M1", "processing_info": {"state": "pending", "check_after_secs": 2}}}
        )
    )
    respx.get(f"{API}/2/media/upload").mock(
        side_effect=[
            httpx.Response(
                200, json={"data": {"processing_info": {"state": "in_progress", "check_after_secs": 3}}}
            ),
            httpx.Response(200, json={"data": {"processing_info": {"state": "succeeded"}}}),
        ]
    )
    tweet = respx.post(f"{API}/2/tweets").mock(return_value=httpx.Response(201, json={"data": {"id": "T1"}}))
    result = XPublisher().publish(PostDraft(platform=Platform.X, text="clip", media_path=path))
    assert result.ok, result.message
    ibody = httpx.Response(200, content=init.calls.last.request.content).json()
    assert ibody == {"media_type": "video/mp4", "total_bytes": 10_000, "media_category": "tweet_video"}
    assert len(segments) == 3
    tbody = httpx.Response(200, content=tweet.calls.last.request.content).json()
    assert tbody == {"text": "clip", "media": {"media_ids": ["M1"]}}
    assert 3.0 in env.sleeps


@respx.mock
def test_processing_failure(env):
    connected()
    path = env.video("v.mp4", size=100)
    respx.post(f"{API}/2/media/upload/initialize").mock(
        return_value=httpx.Response(200, json={"data": {"id": "M"}})
    )
    respx.post(f"{API}/2/media/upload/M/append").mock(return_value=httpx.Response(204))
    respx.post(f"{API}/2/media/upload/M/finalize").mock(
        return_value=httpx.Response(200, json={"data": {"processing_info": {"state": "in_progress"}}})
    )
    respx.get(f"{API}/2/media/upload").mock(
        return_value=httpx.Response(
            200, json={"data": {"processing_info": {"state": "failed", "error": {"message": "InvalidMedia"}}}}
        )
    )
    result = XPublisher().publish(PostDraft(platform=Platform.X, media_path=path))
    assert not result.ok and "InvalidMedia" in result.message


@respx.mock
def test_refreshes_expired_token_and_rotates_refresh_token(env):
    connected(expires_at=0, client_secret="conf-secret-55555")
    token = respx.post(f"{API}/2/oauth2/token").mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "new-x-access-1111",
                "refresh_token": "new-x-refresh-2222",
                "expires_in": 7200,
            },
        )
    )
    route = respx.post(f"{API}/2/tweets").mock(return_value=httpx.Response(201, json={"data": {"id": "9"}}))
    assert XPublisher().publish(PostDraft(platform=Platform.X, text="x")).ok
    req = token.calls.last.request
    expected = base64.b64encode(b"cid:conf-secret-55555").decode()
    assert req.headers["Authorization"] == f"Basic {expected}"
    assert "grant_type=refresh_token" in req.content.decode()
    assert route.calls.last.request.headers["Authorization"] == "Bearer new-x-access-1111"
    stored = secrets.get_secret("x")
    assert stored["refresh_token"] == "new-x-refresh-2222" and stored["client_secret"] == "conf-secret-55555"


@respx.mock
def test_rate_limit_error_redacted(env):
    connected()
    respx.post(f"{API}/2/tweets").mock(
        return_value=httpx.Response(403, json={"detail": f"You are not permitted {TOKEN}"})
    )
    result = XPublisher().publish(PostDraft(platform=Platform.X, text="x"))
    assert not result.ok and TOKEN not in result.message and "403" in result.message


def _fake_browser(url: str) -> None:
    q = httpx.URL(url).params
    assert q["code_challenge_method"] == "S256"
    assert q["scope"].split() == ["tweet.read", "tweet.write", "users.read", "media.write", "offline.access"]
    target = httpx.URL(f"{q['redirect_uri']}?code=x-code-abcdef&state={q['state']}")

    def go():
        conn = http.client.HTTPConnection("127.0.0.1", target.port, timeout=5)
        conn.request("GET", target.raw_path.decode())
        conn.getresponse().read()

    threading.Thread(target=go).start()


@respx.mock
def test_connect_pkce_public_client(env):
    token = respx.post(f"{API}/2/oauth2/token").mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "conn-access-7777",
                "refresh_token": "conn-refresh-8888",
                "expires_in": 7200,
            },
        )
    )
    pub = XPublisher(open_browser=_fake_browser)
    pub.connect(client_id="cid", client_secret="", port=0)
    form = dict(httpx.QueryParams(token.calls.last.request.content.decode()))
    assert form["client_id"] == "cid" and form["code"] == "x-code-abcdef" and len(form["code_verifier"]) >= 43
    assert "Authorization" not in token.calls.last.request.headers
    assert secrets.get_secret("x")["refresh_token"] == "conn-refresh-8888"
    assert pub.is_connected()
