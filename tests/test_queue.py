from __future__ import annotations

import json
import os
import sqlite3
import stat

import pytest
from _core_helpers import FakePublisher, install_fake_registry, make_home, media_file

from postpilot import config, queue
from postpilot.models import Platform, PostDraft


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    yield h
    config.get_settings.cache_clear()


@pytest.fixture
def fake(monkeypatch):
    pubs = {p: FakePublisher(p) for p in Platform}
    install_fake_registry(monkeypatch, pubs)
    return pubs


def _draft(home, platform=Platform.YOUTUBE, **kw) -> PostDraft:
    path = kw.pop("media_path", None) or media_file(home)
    return PostDraft(platform=platform, media_path=path, title="Kinetic wall", text="Hello", **kw)


def test_submit_creates_pending(home):
    item = queue.submit(_draft(home), submitted_by="tester")
    assert item.status is queue.Status.PENDING
    assert item.fingerprint == item.draft.fingerprint()
    assert item.submitted_by == "tester"
    assert queue.get(item.id).id == item.id
    if os.name == "posix":
        assert stat.S_IMODE(queue.db_path().stat().st_mode) == 0o600


def test_submit_rejects_outside_media(home, tmp_path):
    outside = tmp_path / "elsewhere.mp4"
    outside.write_bytes(b"x")
    with pytest.raises(queue.QueueError, match="outside"):
        queue.submit(PostDraft(platform=Platform.X, media_path=outside, text="hi"))


def test_submit_rejects_duplicate(home):
    d = _draft(home)
    queue.submit(d)
    with pytest.raises(queue.QueueError, match="already queued"):
        queue.submit(d)
    assert queue.submit(d, allow_duplicate=True).id == 2


def test_publish_requires_approval(home, fake):
    item = queue.submit(_draft(home))
    with pytest.raises(queue.QueueError, match="must be approved"):
        queue.publish(item.id)
    assert fake[Platform.YOUTUBE].published == []
    assert queue.get(item.id).status is queue.Status.PENDING


def test_full_flow(home, fake):
    item = queue.submit(_draft(home))
    approved = queue.approve(item.id, "Asha")
    assert approved.status is queue.Status.APPROVED
    assert approved.approved_by == "Asha"
    assert approved.approved_at is not None
    done = queue.publish(item.id, actor="Asha")
    assert done.status is queue.Status.PUBLISHED
    assert done.remote_id == "abc123"
    assert done.url.startswith("https://")
    assert len(fake[Platform.YOUTUBE].published) == 1
    actions = [r["action"] for r in queue.audit_log(item.id)]
    assert actions == ["submit", "approve", "publish_start", "published"]


def test_no_second_publish(home, fake):
    item = queue.submit(_draft(home))
    queue.approve(item.id, "Asha")
    queue.publish(item.id)
    with pytest.raises(queue.QueueError, match="published twice"):
        queue.publish(item.id)
    assert len(fake[Platform.YOUTUBE].published) == 1
    with pytest.raises(queue.QueueError):
        queue.approve(item.id, "Asha")


def test_fingerprint_change_after_approval_refuses(home, fake):
    item = queue.submit(_draft(home))
    queue.approve(item.id, "Asha")
    item.draft.media_path.write_bytes(b"swapped content")
    with pytest.raises(queue.QueueError, match="changed after approval"):
        queue.publish(item.id)
    assert fake[Platform.YOUTUBE].published == []
    after = queue.get(item.id)
    assert after.status is queue.Status.FAILED
    assert "fingerprint" in after.result_message


def test_fingerprint_change_before_approval_refuses(home):
    item = queue.submit(_draft(home))
    item.draft.media_path.write_bytes(b"swapped")
    with pytest.raises(queue.QueueError, match="changed since it was submitted"):
        queue.approve(item.id, "Asha")
    assert queue.get(item.id).status is queue.Status.PENDING


def test_tampered_db_draft_refused(home, fake):
    item = queue.submit(_draft(home))
    queue.approve(item.id, "Asha")
    tampered = item.draft.model_copy(update={"text": "something else"})
    with sqlite3.connect(queue.db_path()) as conn:
        conn.execute("UPDATE items SET draft_json = ? WHERE id = ?", (tampered.model_dump_json(), item.id))
    with pytest.raises(queue.QueueError, match="changed after approval"):
        queue.publish(item.id)
    assert fake[Platform.YOUTUBE].published == []


def test_media_moved_outside_allowed_dirs(home, fake, tmp_path, monkeypatch):
    item = queue.submit(_draft(home))
    queue.approve(item.id, "Asha")
    narrowed = config.Settings(allowed_media_dirs=[tmp_path / "other"])
    monkeypatch.setattr(queue, "get_settings", lambda: narrowed)
    with pytest.raises(queue.QueueError, match="outside"):
        queue.publish(item.id)
    assert fake[Platform.YOUTUBE].published == []
    assert queue.get(item.id).status is queue.Status.FAILED


def test_validation_problems_block(home, monkeypatch):
    pubs = {p: FakePublisher(p, problems=["title too long"]) for p in Platform}
    install_fake_registry(monkeypatch, pubs)
    item = queue.submit(_draft(home))
    # QA already runs the connector's validate(); a recorded override lets the publish-time check run.
    with pytest.raises(queue.QABlockedError, match="title too long"):
        queue.approve(item.id, "Asha")
    queue.approve(item.id, "Asha", override_reason="checking the publish-time validation")
    with pytest.raises(queue.QueueError, match="title too long"):
        queue.publish(item.id)
    assert pubs[Platform.YOUTUBE].published == []
    assert queue.get(item.id).status is queue.Status.FAILED


def test_publisher_failure_marks_failed_and_can_be_reapproved(home, monkeypatch):
    pubs = {p: FakePublisher(p, ok=False) for p in Platform}
    install_fake_registry(monkeypatch, pubs)
    item = queue.submit(_draft(home))
    queue.approve(item.id, "Asha")
    res = queue.publish(item.id)
    assert res.status is queue.Status.FAILED
    with pytest.raises(queue.QueueError, match="must be approved"):
        queue.publish(item.id)
    pubs[Platform.YOUTUBE].ok = True
    queue.approve(item.id, "Asha")
    assert queue.publish(item.id).status is queue.Status.PUBLISHED


def test_publisher_exception_secret_masked(home, monkeypatch):
    secret = "FAKE-not-a-real-token-value-1234567890-test"  # noqa: S105
    pubs = {p: FakePublisher(p, raises=RuntimeError(f"boom access_token={secret}")) for p in Platform}
    install_fake_registry(monkeypatch, pubs)
    item = queue.submit(_draft(home))
    queue.approve(item.id, "Asha")
    res = queue.publish(item.id)
    # An exception escaping the publisher leaves the post in an unknown state: a person checks.
    assert res.status is queue.Status.NEEDS_CHECK
    assert secret not in (res.result_message or "")
    assert secret not in queue.audit_jsonl_path().read_text()
    with sqlite3.connect(queue.db_path()) as conn:
        dump = "\n".join(conn.iterdump())
    assert secret not in dump


def test_missing_publisher_module(home, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "postpilot.platforms.registry", None)
    item = queue.submit(_draft(home))
    queue.approve(item.id, "Asha")
    with pytest.raises(queue.QueueError, match="No publisher"):
        queue.publish(item.id)
    assert queue.get(item.id).status is queue.Status.FAILED


def test_auto_approve(home, fake, monkeypatch):
    (home / "config.toml").write_text("[auto_approve]\nlinkedin = true\n")
    config.get_settings.cache_clear()
    item = queue.submit(_draft(home, Platform.LINKEDIN))
    assert item.status is queue.Status.APPROVED
    assert item.approved_by == "auto_approve (config)"
    assert queue.publish(item.id).status is queue.Status.PUBLISHED
    yt = queue.submit(_draft(home, Platform.YOUTUBE, media_path=media_file(home, "b.mp4", b"other")))
    assert yt.status is queue.Status.PENDING


def test_auto_approve_pending_item_and_require_approved(home, fake):
    item = queue.submit(_draft(home, Platform.X))
    (home / "config.toml").write_text("[auto_approve]\nx = true\n")
    config.get_settings.cache_clear()
    with pytest.raises(queue.QueueError):
        queue.publish(item.id, require_approved=True)
    assert queue.publish(item.id).status is queue.Status.PUBLISHED
    actions = [r["action"] for r in queue.audit_log(item.id)]
    assert "auto_approve" in actions


def test_reject(home, fake):
    item = queue.submit(_draft(home))
    r = queue.reject(item.id, "Ravi", "wrong logo")
    assert r.status is queue.Status.REJECTED
    assert r.reason == "wrong logo"
    with pytest.raises(queue.QueueError):
        queue.publish(item.id)
    with pytest.raises(queue.QueueError):
        queue.approve(item.id, "Ravi")
    with pytest.raises(queue.QueueError):
        queue.reject(item.id, "Ravi")


@pytest.mark.parametrize("name", ["", "   ", "a" * 101, "bad\nname"])
def test_approver_name_required(home, name):
    item = queue.submit(_draft(home))
    with pytest.raises(queue.QueueError):
        queue.approve(item.id, name)


def test_unknown_id(home):
    with pytest.raises(queue.QueueError, match="No queue item"):
        queue.get(999)


def test_list_filters(home):
    a = queue.submit(_draft(home, Platform.YOUTUBE))
    b = queue.submit(_draft(home, Platform.X, media_path=media_file(home, "x.mp4", b"xx")))
    queue.approve(b.id, "Asha")
    assert [i.id for i in queue.list_items()] == [b.id, a.id]
    assert [i.id for i in queue.list_items(status="approved")] == [b.id]
    assert [i.id for i in queue.list_items(platform=Platform.YOUTUBE)] == [a.id]
    assert queue.list_items(limit=1)[0].id == b.id


def test_audit_log_is_append_only(home):
    item = queue.submit(_draft(home))
    with sqlite3.connect(queue.db_path()) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE audit_log SET actor = 'x'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM audit_log")
    lines = queue.audit_jsonl_path().read_text().splitlines()
    rec = json.loads(lines[0])
    assert rec["action"] == "submit" and rec["item_id"] == item.id
    if os.name == "posix":
        assert stat.S_IMODE(queue.audit_jsonl_path().stat().st_mode) == 0o600


def test_scrub():
    assert "abc" not in queue.scrub("Authorization: Bearer abcdefghijkl")
    assert queue.scrub("refresh_token=XYZ123&x=1").startswith("refresh_token=***")
    meta_like = "EA" + "AB" + "FAKEFAKEFAKE1234567890"  # built at runtime: no token-shaped literal
    assert meta_like not in queue.scrub(f"token {meta_like}")
    assert queue.scrub("") == ""
    assert len(queue.scrub("a " * 5000)) == 2000


def test_summary(home):
    item = queue.submit(_draft(home))
    assert "Kinetic wall" in item.summary()
    item2 = queue.submit(PostDraft(platform=Platform.X, text="line one\nline two"))
    assert "line one" in item2.summary()
