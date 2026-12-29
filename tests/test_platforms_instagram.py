# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy
from postpilot.platforms import _meta
from postpilot.platforms.base import PlatformError
from postpilot.platforms.instagram import InstagramPublisher, count_hashtags

G = "https://graph.facebook.com/v26.0"
TOKEN = "PAGE-TOKEN-abcdef123456"
APP_SECRET = "app-secret-xyz987654"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def connected():
    secrets.set_secret(
        "instagram",
        {"page_token": TOKEN, "app_secret": APP_SECRET, "ig_user_id": "1784", "page_id": "99", "app_id": "1"},
    )


def info(path, **kw):
    base = dict(
        path=path,
        width=1080,
        height=1920,
        duration_s=30,
        fps=30,
        video_codec="h264",
        audio_codec="aac",
        size_bytes=1000,
    )
    base.update(kw)
    return MediaInfo(**base)


def test_validate_happy_and_limits(env):
    path = env.video("reel.mp4")
    pub = InstagramPublisher()
    ok = PostDraft(platform=Platform.INSTAGRAM, media_path=path, text="hello #one #two")
    assert pub.validate(ok, info(path)) == []

    bad = PostDraft(
        platform=Platform.INSTAGRAM,
        media_path=path,
        text="x" * 2201 + " " + " ".join(f"#t{i}" for i in range(31)),
        privacy=Privacy.PRIVATE,
    )
    problems = pub.validate(
        bad, info(path, duration_s=2, width=2160, height=1080, fps=120, video_codec="vp9")
    )
    text = " ".join(problems)
    for needle in ["2200", "hashtags", "public", "3 s to 15 min", "wide", "fps", "codec"]:
        assert needle in text


def test_validate_rejects_outside_media(env, tmp_path):
    outside = tmp_path / "x.mp4"
    outside.write_bytes(b"1")
    problems = InstagramPublisher().validate(PostDraft(platform=Platform.INSTAGRAM, media_path=outside), None)
    assert any("outside" in p for p in problems)


def test_count_hashtags_ignores_html_entities():
    assert count_hashtags("a #b c&#39;d #e_f") == 2


@respx.mock
def test_connect_exchanges_token_and_stores_page_credentials(env):
    respx.get(f"{G}/oauth/access_token").mock(
        return_value=httpx.Response(200, json={"access_token": "LONG-USER-tok"})
    )
    accounts = respx.get(f"{G}/me/accounts").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "99",
                        "name": "Craft",
                        "access_token": TOKEN,
                        "instagram_business_account": {"id": "1784"},
                    }
                ]
            },
        )
    )
    pub = InstagramPublisher(prompt=lambda label, secret: "")
    pub.connect(app_id="1", app_secret=APP_SECRET, user_token="short-user-token")
    stored = secrets.get_secret("instagram")
    assert stored["ig_user_id"] == "1784" and stored["page_token"] == TOKEN
    req = accounts.calls.last.request
    assert req.headers["Authorization"] == "OAuth LONG-USER-tok"
    assert req.url.params["appsecret_proof"] == _meta.appsecret_proof("LONG-USER-tok", APP_SECRET)
    assert "access_token" not in req.url.params
    assert pub.is_connected()


@respx.mock
def test_connect_without_instagram_account_fails_cleanly(env):
    respx.get(f"{G}/oauth/access_token").mock(
        return_value=httpx.Response(200, json={"access_token": "LONG-USER-tok"})
    )
    respx.get(f"{G}/me/accounts").mock(
        return_value=httpx.Response(
            200, json={"data": [{"id": "99", "name": "Craft", "access_token": TOKEN}]}
        )
    )
    with pytest.raises(PlatformError) as err:
        InstagramPublisher().connect(app_id="1", app_secret=APP_SECRET, user_token="short-user-token")
    assert "Instagram professional account" in str(err.value)
    assert TOKEN not in str(err.value)


@respx.mock
def test_publish_full_flow(env):
    connected()
    path = env.video("reel.mp4", size=40_000)
    create = respx.post(f"{G}/1784/media").mock(
        return_value=httpx.Response(
            200, json={"id": "C1", "uri": "https://rupload.facebook.com/ig-api-upload/v26.0/C1"}
        )
    )
    uploaded: list[bytes] = []

    def upload(request):
        assert request.headers["offset"] == "0"
        assert request.headers["file_size"] == "40000"
        assert request.headers["Authorization"] == f"OAuth {TOKEN}"
        uploaded.append(request.read())
        return httpx.Response(200, json={"success": True})

    respx.post("https://rupload.facebook.com/ig-api-upload/v26.0/C1").mock(side_effect=upload)
    respx.get(f"{G}/C1").mock(
        side_effect=[
            httpx.Response(200, json={"status_code": "IN_PROGRESS"}),
            httpx.Response(200, json={"status_code": "FINISHED"}),
        ]
    )
    respx.post(f"{G}/1784/media_publish").mock(return_value=httpx.Response(200, json={"id": "M9"}))
    respx.get(f"{G}/M9").mock(
        return_value=httpx.Response(200, json={"permalink": "https://instagram.com/reel/abc"})
    )

    draft = PostDraft(
        platform=Platform.INSTAGRAM, media_path=path, text="Kinetic wall #led", extra={"share_to_feed": True}
    )
    result = InstagramPublisher(poll_interval=1).publish(draft)
    assert result.ok, result.message
    assert result.remote_id == "M9" and result.url == "https://instagram.com/reel/abc"
    assert uploaded == [path.read_bytes()]
    form = create.calls.last.request.content.decode()
    assert "media_type=REELS" in form and "upload_type=resumable" in form and "share_to_feed=true" in form


@respx.mock
def test_upload_resumes_from_bytes_transferred(env):
    connected()
    path = env.video("reel.mp4", size=30_000)
    respx.post(f"{G}/1784/media").mock(return_value=httpx.Response(200, json={"id": "C2"}))
    offsets: list[str] = []
    bodies: list[bytes] = []

    def upload(request):
        offsets.append(request.headers["offset"])
        bodies.append(request.read())
        if len(offsets) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"success": True})

    respx.post("https://rupload.facebook.com/ig-api-upload/v26.0/C2").mock(side_effect=upload)
    status_route = respx.get(f"{G}/C2").mock(
        side_effect=[
            httpx.Response(200, json={"video_status": {"uploading_phase": {"bytes_transferred": 12000}}}),
            httpx.Response(200, json={"status_code": "FINISHED"}),
        ]
    )
    respx.post(f"{G}/1784/media_publish").mock(return_value=httpx.Response(200, json={"id": "M1"}))
    respx.get(f"{G}/M1").mock(return_value=httpx.Response(500))

    result = InstagramPublisher(poll_interval=1).publish(
        PostDraft(platform=Platform.INSTAGRAM, media_path=path, text="hi")
    )
    assert result.ok, result.message
    assert offsets == ["0", "12000"]
    assert bodies[1] == path.read_bytes()[12000:]
    assert status_route.call_count == 2
    assert result.url is None


@respx.mock
def test_processing_error_reports_failure_without_token(env):
    connected()
    path = env.video("reel.mp4", size=1000)
    respx.post(f"{G}/1784/media").mock(return_value=httpx.Response(200, json={"id": "C3"}))
    respx.post("https://rupload.facebook.com/ig-api-upload/v26.0/C3").mock(
        return_value=httpx.Response(200, json={"success": True})
    )
    respx.get(f"{G}/C3").mock(
        return_value=httpx.Response(200, json={"status_code": "ERROR", "status": "bad codec"})
    )
    result = InstagramPublisher().publish(PostDraft(platform=Platform.INSTAGRAM, media_path=path))
    assert not result.ok
    assert "bad codec" in result.message
    assert TOKEN not in result.message


@respx.mock
def test_graph_error_body_with_token_is_redacted(env):
    connected()
    path = env.video("reel.mp4", size=1000)
    respx.post(f"{G}/1784/media").mock(
        return_value=httpx.Response(400, json={"error": {"message": f"Invalid token {TOKEN}", "code": 190}})
    )
    result = InstagramPublisher().publish(PostDraft(platform=Platform.INSTAGRAM, media_path=path))
    assert not result.ok
    assert TOKEN not in result.message and APP_SECRET not in result.message
    assert "HTTP 400" in result.message


def test_publish_when_not_connected(env):
    path = env.video("reel.mp4")
    result = InstagramPublisher().publish(PostDraft(platform=Platform.INSTAGRAM, media_path=path))
    assert not result.ok and "connect instagram" in result.message
