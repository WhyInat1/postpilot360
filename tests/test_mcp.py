from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

import pytest
from _core_helpers import FakePublisher, fake_module, install_fake_registry, make_home, media_file

from postpilot import config, mcp_server, queue
from postpilot.mcp_server import ToolFailure
from postpilot.models import Platform, PostDraft, TrendItem

BRIEF_TOOLS = {
    "trends_scan", "trends_ideas", "video_draft", "video_variants", "queue_list", "queue_submit",
    "queue_approve", "queue_publish", "analytics_summary", "platform_status",
}


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    yield h
    config.get_settings.cache_clear()


@pytest.fixture
def pubs(monkeypatch):
    p = {plat: FakePublisher(plat) for plat in Platform}
    install_fake_registry(monkeypatch, p)
    return p


@pytest.fixture
def ring(monkeypatch):
    import keyring.core
    from pp_fakes import MemoryKeyring

    r = MemoryKeyring()
    monkeypatch.setattr(keyring.core, "_keyring_backend", r)
    return r


def _set_config(home, text):
    (home / "config.toml").write_text(text)
    config.get_settings.cache_clear()


def test_server_registers_all_tools():
    server = mcp_server.build_server()
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert BRIEF_TOOLS <= set(tools)
    approve = tools["queue_approve"]
    assert "HUMAN APPROVAL" in approve.description
    assert "approver" in approve.input_schema["required"]
    ann = approve.annotations
    destructive = getattr(ann, "destructive_hint", None)
    if destructive is None:
        destructive = getattr(ann, "destructiveHint", None)
    assert destructive is True
    assert "approved" in tools["queue_publish"].description.lower()


def test_call_through_server(home):
    queue.submit(PostDraft(platform=Platform.X, text="hello from mcp"))
    server = mcp_server.build_server()
    result = asyncio.run(server.call_tool("queue_list", {}))
    content = result.content if hasattr(result, "content") else result[0]
    text = content[0].text
    assert "hello from mcp" in text
    assert json.loads(text)


def test_submit_approve_publish(home, pubs, ring):
    video = media_file(home)
    item = mcp_server.queue_submit("youtube", "Description", media_path=str(video), title="Kinetic wall",
                                   tags=["led"], schedule_at="2027-01-05T18:30:00+05:30")
    assert item["status"] == "pending"
    assert item["privacy"] == "private"
    assert item["submitted_by"] == "mcp"
    with pytest.raises(ToolFailure, match="Only approved"):
        mcp_server.queue_publish(item["id"])
    with pytest.raises(ToolFailure, match="turned off"):
        mcp_server.queue_approve(item["id"], "Asha")
    _set_config(home, "mcp_can_approve = true\n")
    with pytest.raises(ToolFailure):
        mcp_server.queue_approve(item["id"], "")
    with pytest.raises(ToolFailure, match="code"):
        mcp_server.queue_approve(item["id"], "Asha")
    from postpilot import approval

    code = approval.approval_code(item["id"], queue.get(item["id"]).fingerprint)
    approved = mcp_server.queue_approve(item["id"], "Asha", code=code)
    assert approved["approved_by"] == "mcp (claimed: Asha)"
    done = mcp_server.queue_publish(item["id"])
    assert done["status"] == "published"
    assert done["url"]
    with pytest.raises(ToolFailure):
        mcp_server.queue_publish(item["id"])
    log = queue.audit_log(item["id"])
    approve_rec = next(r for r in log if r["action"] == "approve")
    assert approve_rec["detail"]["channel"] == "mcp"


def test_publish_refuses_pending_even_with_auto_approve_toggle(home, pubs):
    item = mcp_server.queue_submit("x", "hello")
    _set_config(home, "[auto_approve]\nx = true\n")
    with pytest.raises(ToolFailure, match="Only approved"):
        mcp_server.queue_publish(item["id"])
    assert pubs[Platform.X].published == []


def test_auto_approve_submit_then_publish(home, pubs):
    _set_config(home, "[auto_approve]\nlinkedin = true\n")
    item = mcp_server.queue_submit("linkedin", "hello")
    assert item["status"] == "approved"
    assert mcp_server.queue_publish(item["id"])["status"] == "published"


def test_mcp_approval_can_be_disabled(home):
    _set_config(home, "mcp_can_approve = false\n")
    item = mcp_server.queue_submit("x", "hello")
    with pytest.raises(ToolFailure, match="turned off"):
        mcp_server.queue_approve(item["id"], "Asha")
    assert queue.get(item["id"]).status is queue.Status.PENDING


def test_submit_validation(home, tmp_path):
    with pytest.raises(ToolFailure, match="Unknown platform"):
        mcp_server.queue_submit("tiktok", "hi")
    with pytest.raises(ToolFailure, match="privacy"):
        mcp_server.queue_submit("x", "hi", privacy="secret")
    with pytest.raises(ToolFailure, match="ISO 8601"):
        mcp_server.queue_submit("x", "hi", schedule_at="tomorrow")
    outside = tmp_path / "o.mp4"
    outside.write_bytes(b"x")
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.queue_submit("x", "hi", media_path=str(outside))


def test_queue_list_and_reject(home):
    item = mcp_server.queue_submit("facebook", "hello")
    assert mcp_server.queue_list(status="pending")[0]["id"] == item["id"]
    with pytest.raises(ToolFailure):
        mcp_server.queue_list(status="nope")
    rejected = mcp_server.queue_reject(item["id"], "Ravi", "not now")
    assert rejected["status"] == "rejected"


def test_platform_status(home, pubs):
    pubs[Platform.X].connected = False
    st = mcp_server.platform_status()
    assert st["platforms"]["youtube"]["connected"] is True
    assert st["platforms"]["x"]["connected"] is False
    assert st["platforms"]["youtube"]["approval"] == "human"
    assert st["region"] == "US"
    assert st["mcp_can_approve"] is False
    assert st["scheduler_paused"] is False


def test_trends_and_ideas(home, monkeypatch):
    @dataclass
    class R:
        items: list
        errors: dict = field(default_factory=dict)

    def scan(sources=("youtube",), *, niche=None, region=None, limit=30, niche_only=False):
        return R([TrendItem(source="google_trends", title="EV charging expo", score=0.7)])

    def ideas_from_trends(trends, niche=None, brand_notes="", *, max_ideas=5, niche_only=False):
        from postpilot.models import TopicIdea

        return [TopicIdea(topic=t.title, angle="a", why_now="b") for t in trends][:max_ideas]

    fake_module(monkeypatch, "postpilot.trends.radar", scan=scan, ideas_from_trends=ideas_from_trends)
    out = mcp_server.trends_scan(limit=5)
    assert out["items"][0]["title"] == "EV charging expo"
    ideas = mcp_server.trends_ideas(max_ideas=1)
    assert ideas[0]["topic"] == "EV charging expo"


def test_draft_from_video_submit(home, monkeypatch):
    video = media_file(home)

    def drafts_from_video(video_path, notes="", platforms=None, *, title=None, allowed_dirs=None):
        return {p: PostDraft(platform=p, text=f"post {p.value}") for p in platforms}

    fake_module(monkeypatch, "postpilot.content.writer", drafts_from_video=drafts_from_video)
    out = mcp_server.video_draft(str(video), platforms=["instagram"], submit=True)
    assert out["drafts"][0]["platform"] == "instagram"
    assert out["queued"][0]["status"] == "pending"
    again = mcp_server.video_draft(str(video), platforms=["instagram"], submit=True)
    assert again["errors"] and "already queued" in again["errors"][0]


def test_make_variants_and_analytics(home, monkeypatch):
    video = media_file(home)

    def make_variants(path, targets=("youtube_master",), *, out_dir=None, allowed_dirs=None):
        return {t: out_dir / f"{t}.mp4" for t in targets}

    fake_module(monkeypatch, "postpilot.media.transcode", make_variants=make_variants)
    assert mcp_server.video_variants(str(video))["youtube_master"].endswith("youtube_master.mp4")
    assert set(mcp_server.video_variants(str(video), presets=["square"])) == {"square"}

    def collect_summary(days=28, platforms=None):
        raise RuntimeError("401 Bearer abcdefghijklmnop")

    fake_module(monkeypatch, "postpilot.analytics.summary", collect_summary=collect_summary)
    with pytest.raises(ToolFailure) as exc:
        mcp_server.analytics_summary()
    assert "abcdefghijklmnop" not in str(exc.value)


def test_missing_modules_are_tool_failures(home, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "postpilot.media.transcode", None)
    with pytest.raises(ToolFailure, match="not available"):
        mcp_server.video_variants(str(media_file(home)))
