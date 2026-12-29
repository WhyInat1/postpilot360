# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httplib2
import pytest
from googleapiclient.errors import HttpError
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy
from postpilot.platforms.base import PlatformError
from postpilot.platforms.youtube import SCOPE_FORCE_SSL, YouTubePublisher, tags_length

REFRESH = "1//yt-refresh-token-abcdef"
CLIENT_SECRET = "GOCSPX-client-secret-xyz"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def connected(scopes=None):
    secrets.set_secret(
        "youtube",
        {
            "client_id": "cid.apps.googleusercontent.com",
            "client_secret": CLIENT_SECRET,
            "refresh_token": REFRESH,
            "token_uri": "https://oauth2.googleapis.com/token",
            "scopes": scopes or ["https://www.googleapis.com/auth/youtube.upload"],
            "client_config": {"installed": {"client_id": "cid", "client_secret": CLIENT_SECRET}},
        },
    )


def http_error(status: int, body: str = "{}") -> HttpError:
    return HttpError(httplib2.Response({"status": status}), body.encode())


class FakeRequest:
    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = 0

    def next_chunk(self):
        self.calls += 1
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step

    def execute(self, num_retries=0):
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


class FakeYouTube:
    def __init__(self, upload_steps, thumb=None, playlist=None):
        self.upload = FakeRequest(upload_steps)
        self.thumb = FakeRequest([thumb if thumb is not None else {}])
        self.playlist = FakeRequest([playlist if playlist is not None else {}])
        self.insert_kwargs = None
        self.thumb_kwargs = None
        self.playlist_kwargs = None

    def videos(self):
        def insert(**kw):
            self.insert_kwargs = kw
            return self.upload

        return SimpleNamespace(insert=insert)

    def thumbnails(self):
        def set_(**kw):
            self.thumb_kwargs = kw
            return self.thumb

        return SimpleNamespace(set=set_)

    def playlistItems(self):  # noqa: N802 - mirrors the Google client
        def insert(**kw):
            self.playlist_kwargs = kw
            return self.playlist

        return SimpleNamespace(insert=insert)


def make(fake):
    seen = {}

    def factory(api, version, creds):
        seen["args"] = (api, version, creds)
        return fake

    return YouTubePublisher(service_factory=factory), seen


def test_tags_length_rules():
    assert tags_length([]) == 0
    assert tags_length(["ab", "cd"]) == 5
    assert tags_length(["a b"]) == 5


def test_validate_limits(env):
    path = env.video("v.mp4")
    pub = YouTubePublisher()
    good = PostDraft(platform=Platform.YOUTUBE, media_path=path, title="Kinetic", text="desc", tags=["led"])
    assert pub.validate(good, None) == []
    bad = PostDraft(
        platform=Platform.YOUTUBE,
        media_path=path,
        title="x" * 101 + "<",
        text="y" * 5001,
        tags=["t" * 300, "u" * 300],
        category_id="tech",
        schedule_at=datetime.now(timezone.utc) + timedelta(days=1),
        privacy=Privacy.PUBLIC,
        playlist_id="PL1",
    )
    info = MediaInfo(
        path=path, width=1, height=1, duration_s=13 * 3600, fps=30, video_codec="h264", size_bytes=1
    )
    text = " ".join(pub.validate(bad, info))
    for needle in ["100", "5000", "< or >", "500", "category_id", "private", "force-ssl", "12 hours"]:
        assert needle in text, needle
    assert "title" in " ".join(pub.validate(PostDraft(platform=Platform.YOUTUBE, media_path=path), None))


def test_validate_past_schedule_and_naive(env):
    path = env.video("v.mp4")
    pub = YouTubePublisher()
    past = PostDraft(
        platform=Platform.YOUTUBE,
        media_path=path,
        title="t",
        privacy=Privacy.PRIVATE,
        schedule_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )
    assert any("past" in p for p in pub.validate(past, None))
    naive = past.model_copy(update={"schedule_at": datetime(2030, 1, 1)})
    assert any("timezone" in p for p in pub.validate(naive, None))


def test_build_body_scheduled_private(env):
    when = datetime(2030, 1, 2, 9, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    draft = PostDraft(
        platform=Platform.YOUTUBE,
        title="T",
        text="D",
        tags=["a"],
        privacy=Privacy.PRIVATE,
        schedule_at=when,
        contains_synthetic_media=True,
        extra={"default_language": "en"},
    )
    body = YouTubePublisher().build_body(draft)
    assert body["status"] == {
        "privacyStatus": "private",
        "publishAt": "2030-01-02T04:00:00.000Z",
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
    }
    assert body["snippet"]["categoryId"] == "28" and body["snippet"]["defaultLanguage"] == "en"


def test_publish_resumes_after_transient_errors(env):
    connected(scopes=["https://www.googleapis.com/auth/youtube.upload", SCOPE_FORCE_SSL])
    path = env.video("v.mp4", size=2000)
    thumb = env.video("t.jpg", size=500)
    fake = FakeYouTube(
        [
            http_error(503),
            (SimpleNamespace(progress=lambda: 0.5), None),
            ConnectionResetError("reset"),
            (None, {"id": "VID1", "status": {"privacyStatus": "public"}}),
        ]
    )
    pub, seen = make(fake)
    draft = PostDraft(
        platform=Platform.YOUTUBE,
        media_path=path,
        title="T",
        text="D",
        thumbnail_path=thumb,
        playlist_id="PL9",
    )
    result = pub.publish(draft)
    assert result.ok, result.message
    assert result.remote_id == "VID1" and result.url == "https://youtu.be/VID1"
    assert fake.upload.calls == 4
    assert len(env.sleeps) == 2
    assert fake.insert_kwargs["part"] == "snippet,status"
    assert fake.insert_kwargs["media_body"].resumable()
    assert fake.thumb_kwargs["videoId"] == "VID1"
    assert fake.playlist_kwargs["body"]["snippet"]["playlistId"] == "PL9"
    api, version, creds = seen["args"]
    assert (api, version) == ("youtube", "v3") and creds.refresh_token == REFRESH


def test_publish_reports_private_lock(env):
    connected()
    path = env.video("v.mp4", size=100)
    fake = FakeYouTube([(None, {"id": "V2", "status": {"privacyStatus": "private"}})])
    pub, _ = make(fake)
    result = pub.publish(PostDraft(platform=Platform.YOUTUBE, media_path=path, title="T"))
    assert result.ok and "audit" in result.message


def test_thumbnail_failure_does_not_fail_upload(env):
    connected()
    path = env.video("v.mp4", size=100)
    thumb = env.video("t.png", size=100)
    fake = FakeYouTube([(None, {"id": "V3", "status": {}})], thumb=http_error(403, '{"error": "forbidden"}'))
    pub, _ = make(fake)
    result = pub.publish(
        PostDraft(platform=Platform.YOUTUBE, media_path=path, title="T", thumbnail_path=thumb)
    )
    assert result.ok and "Thumbnail not set" in result.message


def test_permanent_error_is_reported_and_redacted(env):
    connected()
    path = env.video("v.mp4", size=100)
    fake = FakeYouTube([http_error(403, json.dumps({"error": f"quota {REFRESH}"}))])
    pub, _ = make(fake)
    result = pub.publish(PostDraft(platform=Platform.YOUTUBE, media_path=path, title="T"))
    assert not result.ok and REFRESH not in result.message
    assert fake.upload.calls == 1


def test_gives_up_after_too_many_failures(env):
    connected()
    path = env.video("v.mp4", size=100)
    fake = FakeYouTube([http_error(500)] * 20)
    pub, _ = make(fake)
    result = pub.publish(PostDraft(platform=Platform.YOUTUBE, media_path=path, title="T"))
    assert not result.ok and "kept failing" in result.message


def test_publish_not_connected(env):
    path = env.video("v.mp4", size=100)
    result = YouTubePublisher().publish(PostDraft(platform=Platform.YOUTUBE, media_path=path, title="T"))
    assert not result.ok and "connect youtube" in result.message


def test_connect_stores_refresh_token_from_client_file(env, tmp_path):
    client_file = tmp_path / "client_secret.json"
    client_file.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": "cid",
                    "client_secret": CLIENT_SECRET,
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        )
    )
    seen = {}

    class Flow:
        def run_local_server(self, **kw):
            seen["kw"] = kw
            return SimpleNamespace(refresh_token=REFRESH, token="fake-short-lived-token")

    def flow_factory(config, scopes):
        seen["scopes"] = scopes
        return Flow()

    pub = YouTubePublisher(flow_factory=flow_factory)
    pub.connect(client_file, enable_playlists=True)
    stored = secrets.get_secret("youtube")
    assert stored["refresh_token"] == REFRESH and stored["client_secret"] == CLIENT_SECRET
    assert SCOPE_FORCE_SSL in seen["scopes"] and seen["kw"]["access_type"] == "offline"
    assert "token" not in stored
    assert pub.is_connected() and pub.has_scope(SCOPE_FORCE_SSL)


def test_connect_without_client_file_errors(env):
    with pytest.raises(PlatformError, match="--client-secret"):
        YouTubePublisher(flow_factory=lambda c, s: None).connect()


def test_connect_rejects_bad_client_json(env, tmp_path):
    bad = tmp_path / "c.json"
    bad.write_text(json.dumps({"installed": {"client_id": "x"}}))
    with pytest.raises(PlatformError, match="Desktop app"):
        YouTubePublisher(flow_factory=lambda c, s: None).connect(bad)
