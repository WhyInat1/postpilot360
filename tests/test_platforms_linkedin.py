# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import threading
import time

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy
from postpilot.platforms.linkedin import LinkedInPublisher, escape_commentary

API = "https://api.linkedin.com"
TOKEN = "AQV-linkedin-access-token-1234"
PERSON = "urn:li:person:abc123"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def connected(**over):
    creds = {
        "client_id": "cid",
        "client_secret": "li-client-secret-77",
        "access_token": TOKEN,
        "expires_at": int(time.time()) + 3600,
        "person_urn": PERSON,
        "organization_urn": "urn:li:organization:555",
    }
    creds.update(over)
    secrets.set_secret("linkedin", creds)


def test_escape_commentary_keeps_hashtags():
    out = escape_commentary("Kinetic (LED) wall #expo @ booth_7")
    assert out == "Kinetic \\(LED\\) wall {hashtag|\\#|expo} \\@ booth\\_7"


def test_validate(env):
    path = env.video("v.mp4", size=100_000)
    pub = LinkedInPublisher()
    assert pub.validate(PostDraft(platform=Platform.LINKEDIN, text="hi"), None) == []
    assert pub.validate(PostDraft(platform=Platform.LINKEDIN, media_path=path, text="hi"), None) == []
    small = env.video("s.mp4", size=10)
    info = MediaInfo(path=path, width=1, height=1, duration_s=2, fps=30, video_codec="h264", size_bytes=1)
    problems = " ".join(
        pub.validate(
            PostDraft(
                platform=Platform.LINKEDIN,
                media_path=small,
                text="x" * 3001,
                extra={"author": "organization"},
                privacy=Privacy.PRIVATE,
            ),
            info,
        )
    )
    assert "3000" in problems and "75 KB" in problems and "3 s to 30 min" in problems and "public" in problems
    assert pub.validate(PostDraft(platform=Platform.LINKEDIN), None)


@respx.mock
def test_text_post_uses_version_headers(env):
    connected()
    route = respx.post(f"{API}/rest/posts").mock(
        return_value=httpx.Response(201, headers={"x-restli-id": "urn:li:share:1"})
    )
    result = LinkedInPublisher().publish(PostDraft(platform=Platform.LINKEDIN, text="Hello #events"))
    assert result.ok, result.message
    assert result.remote_id == "urn:li:share:1"
    assert result.url == "https://www.linkedin.com/feed/update/urn:li:share:1/"
    req = route.calls.last.request
    assert req.headers["LinkedIn-Version"] == "202605"
    assert req.headers["X-Restli-Protocol-Version"] == "2.0.0"
    body = httpx.Response(200, content=req.content).json()
    assert body["author"] == PERSON and body["visibility"] == "PUBLIC"
    assert body["commentary"] == "Hello {hashtag|\\#|events}"
    assert "content" not in body


@respx.mock
def test_video_post_multipart_flow(env):
    connected()
    path = env.video("v.mp4", size=10_000)
    data = path.read_bytes()
    respx.post(f"{API}/rest/videos", params={"action": "initializeUpload"}).mock(
        return_value=httpx.Response(
            200,
            json={
                "value": {
                    "video": "urn:li:video:V1",
                    "uploadToken": "",
                    "uploadInstructions": [
                        {"uploadUrl": "https://up.linkedin.com/p2", "firstByte": 6000, "lastByte": 9999},
                        {"uploadUrl": "https://up.linkedin.com/p1", "firstByte": 0, "lastByte": 5999},
                    ],
                }
            },
        )
    )
    parts: dict[str, bytes] = {}

    def put(request):
        parts[request.url.path] = request.read()
        return httpx.Response(200, headers={"etag": f"etag-{request.url.path}"})

    respx.put(url__startswith="https://up.linkedin.com/").mock(side_effect=put)
    fin = respx.post(f"{API}/rest/videos", params={"action": "finalizeUpload"}).mock(
        return_value=httpx.Response(200)
    )
    respx.get(f"{API}/rest/videos/urn%3Ali%3Avideo%3AV1").mock(
        side_effect=[
            httpx.Response(200, json={"status": "PROCESSING"}),
            httpx.Response(200, json={"status": "AVAILABLE"}),
        ]
    )
    post = respx.post(f"{API}/rest/posts").mock(
        return_value=httpx.Response(201, headers={"x-restli-id": "urn:li:share:2"})
    )
    result = LinkedInPublisher(poll_interval=1).publish(
        PostDraft(
            platform=Platform.LINKEDIN,
            media_path=path,
            text="Video",
            title="Demo",
            extra={"author": "organization"},
        )
    )
    assert result.ok, result.message
    assert parts["/p1"] == data[:6000] and parts["/p2"] == data[6000:]
    fbody = httpx.Response(200, content=fin.calls.last.request.content).json()
    assert fbody["finalizeUploadRequest"]["uploadedPartIds"] == ["etag-/p1", "etag-/p2"]
    pbody = httpx.Response(200, content=post.calls.last.request.content).json()
    assert pbody["author"] == "urn:li:organization:555"
    assert pbody["content"]["media"] == {"id": "urn:li:video:V1", "title": "Demo"}


@respx.mock
def test_part_upload_retries_on_5xx(env):
    connected()
    path = env.video("v.mp4", size=100)
    respx.post(f"{API}/rest/videos", params={"action": "initializeUpload"}).mock(
        return_value=httpx.Response(
            200,
            json={
                "value": {
                    "video": "urn:li:video:V",
                    "uploadToken": "t",
                    "uploadInstructions": [
                        {"uploadUrl": "https://up.linkedin.com/a", "firstByte": 0, "lastByte": 99}
                    ],
                }
            },
        )
    )
    put = respx.put("https://up.linkedin.com/a").mock(
        side_effect=[httpx.Response(500), httpx.Response(200, headers={"etag": "e1"})]
    )
    respx.post(f"{API}/rest/videos", params={"action": "finalizeUpload"}).mock(
        return_value=httpx.Response(200)
    )
    respx.get(f"{API}/rest/videos/urn%3Ali%3Avideo%3AV").mock(
        return_value=httpx.Response(200, json={"status": "AVAILABLE"})
    )
    respx.post(f"{API}/rest/posts").mock(
        return_value=httpx.Response(201, headers={"x-restli-id": "urn:li:share:3"})
    )
    assert LinkedInPublisher().publish(PostDraft(platform=Platform.LINKEDIN, media_path=path)).ok
    assert put.call_count == 2


def test_expired_token_without_refresh_asks_to_reconnect(env):
    connected(expires_at=int(time.time()) - 10)
    result = LinkedInPublisher().publish(PostDraft(platform=Platform.LINKEDIN, text="x"))
    assert not result.ok and "connect linkedin" in result.message


@respx.mock
def test_expired_token_refreshes(env):
    connected(expires_at=0, refresh_token="refresh-li-token-1", refresh_expires_at=int(time.time()) + 999)
    respx.post("https://www.linkedin.com/oauth/v2/accessToken").mock(
        return_value=httpx.Response(200, json={"access_token": "NEW-li-token-000", "expires_in": 5184000})
    )
    post = respx.post(f"{API}/rest/posts").mock(
        return_value=httpx.Response(201, headers={"x-restli-id": "urn:li:share:9"})
    )
    assert LinkedInPublisher().publish(PostDraft(platform=Platform.LINKEDIN, text="x")).ok
    assert post.calls.last.request.headers["Authorization"] == "Bearer NEW-li-token-000"
    assert secrets.get_secret("linkedin")["access_token"] == "NEW-li-token-000"


@respx.mock
def test_error_does_not_leak_token(env):
    connected()
    respx.post(f"{API}/rest/posts").mock(return_value=httpx.Response(401, text=f"bad token {TOKEN}"))
    result = LinkedInPublisher().publish(PostDraft(platform=Platform.LINKEDIN, text="x"))
    assert not result.ok and TOKEN not in result.message


def _fake_browser(url: str) -> None:
    import http.client

    q = httpx.URL(url).params
    target = httpx.URL(f"{q['redirect_uri']}?code=the-code-123456&state={q['state']}")
    assert q["scope"] == (
        "openid profile w_member_social w_organization_social r_organization_social r_organization_admin"
    )

    def go():
        conn = http.client.HTTPConnection("127.0.0.1", target.port, timeout=5)
        conn.request("GET", target.raw_path.decode())
        conn.getresponse().read()

    threading.Thread(target=go).start()


@respx.mock
def test_connect_oauth_flow(env):
    token = respx.post("https://www.linkedin.com/oauth/v2/accessToken").mock(
        return_value=httpx.Response(200, json={"access_token": "fresh-li-token-42", "expires_in": 5184000})
    )
    respx.get(f"{API}/v2/userinfo").mock(return_value=httpx.Response(200, json={"sub": "xyz", "name": "P"}))
    pub = LinkedInPublisher(open_browser=_fake_browser)
    pub.connect(
        client_id="cid", client_secret="li-secret-abcdef", organization_urn="urn:li:organization:7", port=0
    )
    stored = secrets.get_secret("linkedin")
    assert stored["person_urn"] == "urn:li:person:xyz"
    assert stored["organization_urn"] == "urn:li:organization:7"
    assert stored["access_token"] == "fresh-li-token-42"
    form = dict(httpx.QueryParams(token.calls.last.request.content.decode()))
    assert form["code"] == "the-code-123456" and form["redirect_uri"].startswith("http://localhost:")
    assert pub.is_connected()


def test_connect_rejects_bad_org_urn(env):
    from postpilot.platforms.base import PlatformError

    with pytest.raises(PlatformError):
        LinkedInPublisher().connect(client_id="c", client_secret="s-123456", organization_urn="555")
