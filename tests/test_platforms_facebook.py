# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy
from postpilot.platforms.facebook import FacebookPublisher

GV = "https://graph-video.facebook.com/v26.0/99/videos"
TOKEN = "PAGE-TOKEN-fb-0987654321"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def connected():
    secrets.set_secret("facebook", {"page_token": TOKEN, "app_secret": "app-secret-123456", "page_id": "99"})


def _form(request) -> dict[str, str]:
    """Parse multipart or urlencoded form fields (text parts only)."""
    ctype = request.headers.get("content-type", "")
    body = request.read()
    if ctype.startswith("application/x-www-form-urlencoded"):
        return dict(httpx.QueryParams(body.decode()))
    boundary = ctype.split("boundary=")[1].encode()
    out: dict[str, str] = {}
    for part in body.split(b"--" + boundary):
        if b'name="' not in part:
            continue
        head, _, value = part.partition(b"\r\n\r\n")
        name = head.split(b'name="')[1].split(b'"')[0].decode()
        out[name] = value[:-2].decode("latin-1") if value.endswith(b"\r\n") else value.decode("latin-1")
    return out


def test_validate(env):
    path = env.video()
    pub = FacebookPublisher()
    ok = PostDraft(platform=Platform.FACEBOOK, media_path=path, title="T", text="D")
    assert pub.validate(ok, None) == []
    late = PostDraft(
        platform=Platform.FACEBOOK,
        media_path=path,
        schedule_at=datetime.now(timezone.utc) + timedelta(days=40),
        title="x" * 300,
    )
    info = MediaInfo(path=path, width=1, height=1, duration_s=99999, fps=30, video_codec="h264", size_bytes=1)
    problems = " ".join(pub.validate(late, info))
    assert "30 days" in problems and "255" in problems and "240 minutes" in problems
    assert "video file" in " ".join(pub.validate(PostDraft(platform=Platform.FACEBOOK), None))


@respx.mock
def test_publish_chunked_start_transfer_finish(env):
    connected()
    path = env.video(size=25_000)
    data = path.read_bytes()
    phases: list[dict[str, str]] = []

    def handler(request):
        form = _form(request)
        phases.append(form)
        assert request.headers["Authorization"] == f"OAuth {TOKEN}"
        if form["upload_phase"] == "start":
            assert form["file_size"] == "25000"
            return httpx.Response(
                200,
                json={
                    "upload_session_id": "S1",
                    "video_id": "V1",
                    "start_offset": "0",
                    "end_offset": "10000",
                },
            )
        if form["upload_phase"] == "transfer":
            start = int(form["start_offset"])
            chunk = form["video_file_chunk"].encode("latin-1")
            assert chunk == data[start : start + len(chunk)]
            nxt = start + len(chunk)
            return httpx.Response(
                200, json={"start_offset": str(nxt), "end_offset": str(min(nxt + 10000, 25000))}
            )
        assert form["upload_phase"] == "finish"
        return httpx.Response(200, json={"success": True})

    respx.post(GV).mock(side_effect=handler)
    result = FacebookPublisher().publish(
        PostDraft(platform=Platform.FACEBOOK, media_path=path, title="Hello", text="Desc")
    )
    assert result.ok, result.message
    assert result.remote_id == "V1"
    assert [p["upload_phase"] for p in phases] == ["start", "transfer", "transfer", "transfer", "finish"]
    assert phases[-1]["title"] == "Hello" and phases[-1]["description"] == "Desc"
    assert "published" not in phases[-1]


@respx.mock
def test_transfer_resumes_from_server_offsets_after_error(env):
    connected()
    path = env.video(size=20_000)
    starts: list[str] = []

    def handler(request):
        form = _form(request)
        if form["upload_phase"] == "start":
            return httpx.Response(
                200,
                json={"upload_session_id": "S", "video_id": "V", "start_offset": "0", "end_offset": "10000"},
            )
        if form["upload_phase"] == "transfer":
            starts.append(form["start_offset"])
            if len(starts) == 1:
                err = {
                    "error": {
                        "code": 6001,
                        "error_data": json.dumps({"start_offset": 5000, "end_offset": 15000}),
                    }
                }
                return httpx.Response(400, json=err)
            s = int(form["start_offset"])
            n = len(form["video_file_chunk"])
            return httpx.Response(
                200, json={"start_offset": str(s + n), "end_offset": str(min(s + n + 10000, 20000))}
            )
        return httpx.Response(200, json={"success": True})

    respx.post(GV).mock(side_effect=handler)
    result = FacebookPublisher().publish(PostDraft(platform=Platform.FACEBOOK, media_path=path))
    assert result.ok, result.message
    assert starts == ["0", "5000", "15000"]


@respx.mock
def test_scheduled_and_private_finish_flags(env):
    connected()
    path = env.video(size=100)
    finishes: list[dict[str, str]] = []

    def handler(request):
        form = _form(request)
        if form["upload_phase"] == "start":
            return httpx.Response(
                200,
                json={"upload_session_id": "S", "video_id": "V", "start_offset": "100", "end_offset": "100"},
            )
        finishes.append(form)
        return httpx.Response(200, json={"success": True})

    respx.post(GV).mock(side_effect=handler)
    when = datetime.now(timezone.utc) + timedelta(days=1)
    pub = FacebookPublisher()
    assert pub.publish(PostDraft(platform=Platform.FACEBOOK, media_path=path, schedule_at=when)).ok
    assert finishes[-1]["published"] == "false"
    assert finishes[-1]["scheduled_publish_time"] == str(int(when.timestamp()))
    r = pub.publish(PostDraft(platform=Platform.FACEBOOK, media_path=path, privacy=Privacy.PRIVATE))
    assert r.ok and "unpublished" in r.message
    assert finishes[-1]["published"] == "false" and "scheduled_publish_time" not in finishes[-1]


@respx.mock
def test_failure_message_is_redacted(env):
    connected()
    path = env.video(size=100)
    respx.post(GV).mock(
        return_value=httpx.Response(403, json={"error": {"message": f"no perms for {TOKEN}"}})
    )
    result = FacebookPublisher().publish(PostDraft(platform=Platform.FACEBOOK, media_path=path))
    assert not result.ok and TOKEN not in result.message and "403" in result.message
