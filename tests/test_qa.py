from __future__ import annotations

from datetime import date, timedelta

import pytest
from _core_helpers import FakePublisher, install_fake_registry, make_home, media_file
from typer.testing import CliRunner

from postpilot import cli, config, mcp_server, queue
from postpilot.mcp_server import ToolFailure
from postpilot.models import AIUsage, Platform, PostDraft
from postpilot.qa.checklist import CHECKS, qa_check
from postpilot.rights.ledger import RightsLedger

runner = CliRunner()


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


def _cfg(home, text):
    (home / "config.toml").write_text(text)
    return config.reload_settings()


def checks(report):
    return {c: report.status(c) for c in CHECKS}


def test_clean_draft_passes(home):
    report = qa_check(PostDraft(platform=Platform.LINKEDIN, text="We built a 6 m kinetic wall for an expo."))
    assert report.ok and report.issues == []
    assert set(checks(report).values()) == {"pass"}
    assert "PASS" in report.to_text()
    assert report.as_dict()["ok"] is True


def test_ai_tells_block(home):
    report = qa_check(PostDraft(platform=Platform.X, text="Let's delve into this game-changer"))
    assert report.status("ai_tells") == "block"
    assert "delve" in report.blocking[0].message


def test_platform_limits(home):
    long_x = qa_check(PostDraft(platform=Platform.X, text="a" * 300))
    assert long_x.status("platform_limits") == "block"
    no_title = qa_check(PostDraft(platform=Platform.YOUTUBE, text="desc"))
    assert any("title" in i.message for i in no_title.blocking)
    ig = qa_check(PostDraft(platform=Platform.INSTAGRAM, text=" ".join(f"#t{i}" for i in range(31))))
    assert ig.status("platform_limits") == "block"
    stray = qa_check(PostDraft(platform=Platform.LINKEDIN, text="ok", reply_link="https://a.in"))
    assert stray.status("platform_limits") == "warn"


def test_disclosure_checks(home):
    report = qa_check(
        PostDraft(platform=Platform.INSTAGRAM, text="New render", ai_usage=AIUsage.SYNTHETIC_REALISTIC)
    )
    assert report.status("disclosure") == "block"
    asci = qa_check(
        PostDraft(platform=Platform.INSTAGRAM, text="Loved working on this", asci_label="Collaboration")
    )
    assert asci.status("disclosure") == "block"
    flagged = qa_check(PostDraft(platform=Platform.YOUTUBE, title="t", contains_synthetic_media=True))
    assert flagged.status("disclosure") == "warn"


def test_rights_check(home):
    assert (
        qa_check(PostDraft(platform=Platform.X, text="hi", media_path=media_file(home))).status("rights")
        == "warn"
    )
    old = RightsLedger().record("song", "stock", expires=date.today() - timedelta(days=2))
    report = qa_check(PostDraft(platform=Platform.X, text="hi", rights_ids=[old.id]))
    assert report.status("rights") == "block" and "expired" in report.blocking[0].message
    good = RightsLedger().record("song", "own")
    assert (
        qa_check(PostDraft(platform=Platform.X, text="hi", rights_ids=[good.id])).status("rights") == "pass"
    )


def test_brand_voice(home):
    _cfg(
        home,
        'brand_name = "Craftech 360"\n[brand_kit]\nbanned_words = ["cheap"]\ncompetitors = ["@rivalco"]\n'
        'confidential_terms = ["Project Falcon"]\nmax_emojis = 1\n',
    )
    report = qa_check(
        PostDraft(
            platform=Platform.X, text="Craftech made a cheap wall better than rivalco for Project Falcon"
        )
    )
    msgs = " ".join(i.message for i in report.blocking)
    assert "cheap" in msgs and "rivalco" in msgs and "Project Falcon" in msgs
    assert "full brand name" in msgs
    ok = qa_check(PostDraft(platform=Platform.X, text="Craftech 360 built it."))
    assert ok.status("brand_voice") == "pass"
    emojis = qa_check(PostDraft(platform=Platform.X, text="Craftech 360 \U0001f680\U0001f680"))
    assert emojis.status("brand_voice") == "warn"


def test_full_name_rule_can_be_turned_off(home):
    _cfg(home, 'brand_name = "Craftech 360"\n[brand_kit]\nrequire_full_name = false\n')
    assert qa_check(PostDraft(platform=Platform.X, text="Craftech rocks")).status("brand_voice") == "pass"


def test_links(home):
    bad = qa_check(
        PostDraft(platform=Platform.X, text="see ftp://files.example.com/a and javascript:alert(1)")
    )
    assert bad.status("links") == "block" and len([i for i in bad.issues if i.check == "links"]) == 2
    warn = qa_check(PostDraft(platform=Platform.X, text="see http://example.com"))
    assert warn.status("links") == "warn"
    assert qa_check(PostDraft(platform=Platform.X, text="https://example.com/x")).status("links") == "pass"
    reply = qa_check(PostDraft(platform=Platform.X, text="hi", reply_link="data:text/html,x"))
    assert reply.status("links") == "block"


def test_reply_limits(home, monkeypatch):
    class NoProblems:
        def validate(self, draft, media):
            return []

    monkeypatch.setattr(queue, "_get_reply_publisher", lambda platform: NoProblems())
    empty = PostDraft(platform=Platform.YOUTUBE, text="", extra={"item_type": "reply", "reply_to_id": "c1"})
    assert qa_check(empty).status("platform_limits") == "block"
    ok = PostDraft(
        platform=Platform.YOUTUBE, text="Thanks!", extra={"item_type": "reply", "reply_to_id": "c1"}
    )
    assert qa_check(ok).ok


# ---------------------------------------------------------------- queue integration


def test_approve_blocked_then_override_is_audited(home, pubs):
    item = queue.submit(PostDraft(platform=Platform.X, text="Let's delve into it"))
    with pytest.raises(queue.QABlockedError) as exc:
        queue.approve(item.id, "Asha")
    assert exc.value.report.blocking
    assert queue.get(item.id).status is queue.Status.PENDING
    refused = [r for r in queue.audit_log(item.id) if r["action"] == "approve_refused"]
    assert refused and refused[0]["detail"]["qa_blocking"]

    with pytest.raises(queue.QueueError, match="reason"):
        queue.approve(item.id, "Asha", override_reason="   ")
    approved = queue.approve(item.id, "Asha", override_reason="Quoting a client verbatim")
    assert approved.status is queue.Status.APPROVED
    log = queue.audit_log(item.id)
    override = next(r for r in log if r["action"] == "qa_override")
    assert override["actor"] == "Asha"
    assert override["detail"]["reason"] == "Quoting a client verbatim"
    assert next(r for r in log if r["action"] == "approve")["detail"]["qa"] == "override"


def test_cli_approve_shows_qa_and_needs_override(home, pubs):
    item = queue.submit(PostDraft(platform=Platform.X, text="Let's delve into it"))
    res = runner.invoke(cli.app, ["queue", "approve", str(item.id)], input="y\n")
    assert res.exit_code == 1
    assert "BLOCKED" in res.output and "ai_tells" in res.output and "--override" in res.output
    args = ["queue", "approve", str(item.id), "--override", "client quote"]
    res = runner.invoke(cli.app, args, input="y\n")
    assert res.exit_code == 0, res.output
    assert queue.get(item.id).status is queue.Status.APPROVED
    shown = runner.invoke(cli.app, ["queue", "show", str(item.id)])
    assert "ai_tells" in shown.output


def test_cli_approve_clean_item(home, pubs):
    item = queue.submit(PostDraft(platform=Platform.X, text="Kinetic wall, 6 m wide."))
    res = runner.invoke(cli.app, ["queue", "approve", str(item.id), "--by", "Ravi"], input="y\n")
    assert res.exit_code == 0 and "PASS" in res.output


def test_mcp_approve_blocked_points_to_terminal(home, pubs, monkeypatch):
    import keyring.core
    from pp_fakes import MemoryKeyring

    from postpilot import approval

    monkeypatch.setattr(keyring.core, "_keyring_backend", MemoryKeyring())
    (home / "config.toml").write_text("mcp_can_approve = true\n")
    config.get_settings.cache_clear()
    item = mcp_server.queue_submit("x", "Let's delve into it")
    code = approval.approval_code(item["id"], queue.get(item["id"]).fingerprint)
    with pytest.raises(ToolFailure, match="--override"):
        mcp_server.queue_approve(item["id"], "Asha", code=code)
    assert queue.get(item["id"]).status is queue.Status.PENDING
