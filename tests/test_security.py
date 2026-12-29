"""Regression tests for the approval gate (H1), needs_check (M2), staging (M3), hold/pause,
recover (F2) and the Claude Code plugin hook."""

from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import keyring.core
import pytest
from _core_helpers import FakePublisher, install_fake_registry, make_home, media_file
from pp_fakes import MemoryKeyring
from typer.testing import CliRunner

from postpilot import approval, cli, config, mcp_server, queue, scheduler
from postpilot.errors import ToolFailure
from postpilot.models import Platform, PostDraft, PublishResult

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    monkeypatch.setattr(keyring.core, "_keyring_backend", MemoryKeyring())
    yield h
    config.get_settings.cache_clear()


@pytest.fixture
def pubs(monkeypatch):
    p = {plat: FakePublisher(plat) for plat in Platform}
    install_fake_registry(monkeypatch, p)
    return p


def _cfg(home, text):
    (home / "config.toml").write_text(text)
    config.get_settings.cache_clear()


def _item(home, platform=Platform.X, text="hello"):
    return queue.submit(PostDraft(platform=platform, text=text))


# ---------------------------------------------------------------- H1: who may approve


def test_mcp_can_approve_is_off_by_default(home):
    assert config.Settings().mcp_can_approve is False
    item = _item(home)
    with pytest.raises(ToolFailure, match="turned off"):
        mcp_server.queue_approve(item.id, "Asha", code="123456")


@pytest.mark.parametrize("var", ["CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"])
def test_cli_approve_refused_inside_claude_code(home, monkeypatch, var):
    item = _item(home)
    monkeypatch.setenv(var, "1")
    res = runner.invoke(cli.app, ["queue", "approve", str(item.id)], input="y\n")
    assert res.exit_code == 1 and "Claude Code" in res.output
    assert queue.get(item.id).status is queue.Status.PENDING


def test_cli_approve_refused_without_a_terminal(home, monkeypatch):
    item = _item(home)
    monkeypatch.setattr(approval, "stdio_is_tty", lambda: False)
    res = runner.invoke(cli.app, ["queue", "approve", str(item.id)], input="y\n")
    assert res.exit_code == 1 and "interactive terminal" in res.output
    assert queue.get(item.id).status is queue.Status.PENDING


def test_cli_approve_has_no_yes_flag(home):
    item = _item(home)
    res = runner.invoke(cli.app, ["queue", "approve", str(item.id), "--yes"])
    assert res.exit_code == 2
    assert queue.get(item.id).status is queue.Status.PENDING


def test_publish_now_needs_a_person(home, pubs, monkeypatch):
    item = _item(home)
    monkeypatch.setenv("CLAUDECODE", "1")
    res = runner.invoke(cli.app, ["queue", "publish", str(item.id), "--yes", "--now"])
    assert res.exit_code == 1 and "Claude Code" in res.output


def test_queue_code_refused_inside_claude(home, monkeypatch):
    _cfg(home, "mcp_can_approve = true\n")
    item = _item(home)
    monkeypatch.setenv("CLAUDECODE", "1")
    res = runner.invoke(cli.app, ["queue", "code", str(item.id)], input="y\n")
    assert res.exit_code == 1 and "Approval code" not in res.output


def test_queue_code_then_mcp_approve(home, pubs):
    _cfg(home, "mcp_can_approve = true\n")
    item = _item(home)
    res = runner.invoke(cli.app, ["queue", "code", str(item.id)], input="y\n")
    assert res.exit_code == 0, res.output
    code = res.output.split(f"Approval code for #{item.id}: ")[1].split()[0]
    assert len(code) == 6 and code.isdigit()
    done = mcp_server.queue_approve(item.id, "Asha", code=code)
    assert done["status"] == "approved"
    assert done["approved_by"] == "mcp (claimed: Asha)"


def test_code_is_bound_to_item_and_content(home):
    a, b = _item(home, text="one"), _item(home, text="two")
    code_a = approval.approval_code(a.id, a.fingerprint)
    assert approval.code_matches(a.id, a.fingerprint, code_a)
    assert not approval.code_matches(b.id, b.fingerprint, code_a)
    assert not approval.code_matches(a.id, "0" * 64, code_a)
    assert not approval.code_matches(a.id, a.fingerprint, "")


def test_wrong_codes_lock_mcp_approval(home):
    _cfg(home, "mcp_can_approve = true\n")
    item = _item(home)
    good = approval.approval_code(item.id, item.fingerprint)
    bad = "000000" if good != "000000" else "111111"
    for _ in range(approval.MAX_BAD_CODES):
        with pytest.raises(ToolFailure, match="code"):
            mcp_server.queue_approve(item.id, "Asha", code=bad)
    with pytest.raises(ToolFailure, match="Too many wrong approval codes"):
        mcp_server.queue_approve(item.id, "Asha", code=good)
    assert queue.get(item.id).status is queue.Status.PENDING


def test_mcp_cannot_override_qa(home):
    _cfg(home, "mcp_can_approve = true\n")
    item = _item(home)
    with pytest.raises(queue.QueueError, match="terminal"):
        queue.approve(item.id, "Asha", channel="mcp", override_reason="because", code="123456")


def test_gate_settings_need_a_person(home, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    res = runner.invoke(cli.app, ["config", "set", "auto_approve.x", "true"], input="y\n")
    assert res.exit_code == 1 and config.load_settings().is_auto_approve("x") is False
    res = runner.invoke(cli.app, ["config", "set", "mcp_can_approve", "true"], input="y\n")
    assert res.exit_code == 1 and config.load_settings().mcp_can_approve is False
    monkeypatch.delenv("CLAUDECODE")
    res = runner.invoke(cli.app, ["config", "set", "auto_approve.x", "true"], input="y\n")
    assert res.exit_code == 0, res.output
    assert config.load_settings().is_auto_approve("x") is True
    assert any(r["action"] == "config_set" for r in queue.audit_log())
    # ordinary settings need no terminal check
    monkeypatch.setattr(approval, "stdio_is_tty", lambda: False)
    assert runner.invoke(cli.app, ["config", "set", "region", "in"]).exit_code == 0
    assert config.load_settings().region == "IN"


def test_config_set_value_validates_and_keeps_file_private(home):
    path = config.config_path()
    s = config.set_value("niche_keywords", "led, expo")
    assert s.niche_keywords == ["led", "expo"]
    assert config.set_value("auto_approve.youtube", "yes").is_auto_approve("youtube") is True
    assert config.set_value("timezone", "Asia/Kolkata").timezone == "Asia/Kolkata"
    with pytest.raises(config.ConfigError, match="Unknown setting"):
        config.set_value("nope", "1")
    with pytest.raises(config.ConfigError, match="timezone") as exc:
        config.set_value("timezone", "Mars/Olympus")
    assert "pydantic.dev" not in str(exc.value)
    assert config.load_settings(path).timezone == "Asia/Kolkata"  # a bad value is never written
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "config set" in path.read_text()


def test_config_show(home):
    res = runner.invoke(cli.app, ["config", "show"])
    assert res.exit_code == 0 and "mcp_can_approve = false" in res.output


# ---------------------------------------------------------------- M2: needs_check


def test_ambiguous_result_becomes_needs_check_and_blocks_republish(home, pubs, monkeypatch):
    item = _item(home)
    queue.approve(item.id, "Asha")
    monkeypatch.setattr(
        pubs[Platform.X], "publish",
        lambda d: PublishResult(platform=Platform.X, ok=False, ambiguous=True, message="timeout"),
    )
    done = queue.publish(item.id)
    assert done.status is queue.Status.NEEDS_CHECK
    with pytest.raises(queue.QueueError, match="may already be live"):
        queue.publish(item.id)
    with pytest.raises(queue.QueueError, match="confirmed not live"):
        queue.approve(item.id, "Asha")
    # The same content cannot be queued again while it may be live.
    with pytest.raises(queue.QueueError, match="already queued"):
        queue.submit(PostDraft(platform=Platform.X, text="hello"))


def test_needs_check_reapproval_needs_typed_confirmation(home, pubs, monkeypatch):
    item = _item(home)
    queue.approve(item.id, "Asha")
    monkeypatch.setattr(
        pubs[Platform.X], "publish",
        lambda d: PublishResult(platform=Platform.X, ok=False, ambiguous=True, message="5xx"),
    )
    queue.publish(item.id)
    res = runner.invoke(cli.app, ["queue", "approve", str(item.id)], input="yes\n")
    assert res.exit_code == 1 and queue.get(item.id).status is queue.Status.NEEDS_CHECK
    res = runner.invoke(cli.app, ["queue", "approve", str(item.id)], input="confirmed not live\ny\n")
    assert res.exit_code == 0, res.output
    assert queue.get(item.id).status is queue.Status.APPROVED
    assert any(r["action"] == "needs_check_cleared" for r in queue.audit_log(item.id))


def test_mcp_cannot_clear_needs_check(home, pubs, monkeypatch):
    _cfg(home, "mcp_can_approve = true\n")
    item = _item(home)
    queue.approve(item.id, "Asha")
    monkeypatch.setattr(
        pubs[Platform.X], "publish",
        lambda d: PublishResult(platform=Platform.X, ok=False, ambiguous=True, message="5xx"),
    )
    queue.publish(item.id)
    code = approval.approval_code(item.id, item.fingerprint)
    with pytest.raises(ToolFailure, match="may already be live"):
        mcp_server.queue_approve(item.id, "Asha", code=code)


def test_reapproving_published_item_says_already_published(home, pubs):
    item = _item(home)
    queue.approve(item.id, "Asha")
    queue.publish(item.id)
    with pytest.raises(queue.QueueError, match="already published"):
        queue.approve(item.id, "Asha")


# ---------------------------------------------------------------- F2: recover and interruption


def test_recover_stale_publishing_item(home):
    item = _item(home)
    old = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    with sqlite3.connect(queue.db_path()) as conn:
        conn.execute("UPDATE items SET status = 'publishing', updated_at = ? WHERE id = ?", (old, item.id))
    res = runner.invoke(cli.app, ["queue", "recover", str(item.id)])
    assert res.exit_code == 0, res.output
    assert queue.get(item.id).status is queue.Status.NEEDS_CHECK
    assert any(r["action"] == "publish_interrupted" for r in queue.audit_log(item.id))


def test_recover_refuses_fresh_or_other_states(home):
    item = _item(home)
    with pytest.raises(queue.QueueError, match="not publishing"):
        queue.recover(item.id, "Asha")
    with sqlite3.connect(queue.db_path()) as conn:
        conn.execute("UPDATE items SET status = 'publishing' WHERE id = ?", (item.id,))
    with pytest.raises(queue.QueueError, match="wait"):
        queue.recover(item.id, "Asha")


def test_keyboard_interrupt_mid_publish_marks_needs_check(home, pubs, monkeypatch):
    item = _item(home)
    queue.approve(item.id, "Asha")

    def interrupted(draft):
        raise KeyboardInterrupt

    monkeypatch.setattr(pubs[Platform.X], "publish", interrupted)
    with pytest.raises(KeyboardInterrupt):
        queue.publish(item.id)
    assert queue.get(item.id).status is queue.Status.NEEDS_CHECK


def test_publish_race_branch(home, pubs, monkeypatch):
    item = _item(home)
    queue.approve(item.id, "Asha")
    real = queue._fetch
    calls = []

    def stale_fetch(conn, item_id):
        got = real(conn, item_id)
        calls.append(item_id)
        if len(calls) == 2:  # inside the publish transaction: another process wins the race
            conn.execute("UPDATE items SET status = 'rejected' WHERE id = ?", (item_id,))
        return got

    monkeypatch.setattr(queue, "_fetch", stale_fetch)
    with pytest.raises(queue.QueueError, match="changed state"):
        queue.publish(item.id)


def test_media_hash_failure_is_audited_not_fatal(home, pubs, monkeypatch):
    from postpilot.qa import media_check

    _cfg(home, "media_qa = false\n")
    draft = PostDraft(platform=Platform.YOUTUBE, media_path=media_file(home), title="t", text="x")
    item = queue.submit(draft)
    queue.approve(item.id, "Asha")

    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(media_check, "record_published", broken)
    assert queue.publish(item.id).status is queue.Status.PUBLISHED
    assert any(r["action"] == "media_hash_failed" for r in queue.audit_log(item.id))


# ---------------------------------------------------------------- M3: private copy at publish


def test_upload_reads_a_private_copy_and_swaps_after_check_are_ignored(home, pubs, monkeypatch):
    _cfg(home, "media_qa = false\n")
    video = media_file(home, data=b"approved bytes")
    item = queue.submit(PostDraft(platform=Platform.YOUTUBE, media_path=video, title="t", text="x"))
    queue.approve(item.id, "Asha")
    seen = {}

    def publish(draft):
        path = Path(draft.media_path)
        seen["path"] = path
        seen["mode"] = stat.S_IMODE(path.stat().st_mode)
        video.write_bytes(b"swapped after the check")  # attacker swaps the original now
        seen["bytes"] = path.read_bytes()
        return PublishResult(platform=Platform.YOUTUBE, ok=True, remote_id="r1")

    monkeypatch.setattr(pubs[Platform.YOUTUBE], "publish", publish)
    assert queue.publish(item.id).status is queue.Status.PUBLISHED
    assert seen["bytes"] == b"approved bytes"
    assert queue.publishing_root() in seen["path"].parents
    if os.name == "posix":
        assert seen["mode"] == 0o600
    assert not (queue.publishing_root() / str(item.id)).exists()  # cleaned up


def test_symlink_swapped_in_before_staging_is_refused(home, pubs, tmp_path):
    if os.name != "posix":
        pytest.skip("symlinks")
    _cfg(home, "media_qa = false\n")
    video = media_file(home, data=b"approved bytes")
    item = queue.submit(PostDraft(platform=Platform.YOUTUBE, media_path=video, title="t", text="x"))
    queue.approve(item.id, "Asha")
    outside = tmp_path / "secret.bin"
    outside.write_bytes(b"approved bytes")
    video.unlink()
    video.symlink_to(outside)
    with pytest.raises(queue.QueueError):
        queue.publish(item.id)
    assert pubs[Platform.YOUTUBE].published == []


# ---------------------------------------------------------------- A9: hold and pause


def test_hold_blocks_publish_and_scheduler(home, pubs):
    when = datetime.now(timezone.utc) - timedelta(minutes=5)
    item = queue.submit(PostDraft(platform=Platform.X, text="later", schedule_at=when))
    queue.approve(item.id, "Asha")
    assert runner.invoke(cli.app, ["queue", "hold", str(item.id), "-r", "legal check"]).exit_code == 0
    with pytest.raises(queue.QueueError, match="on hold"):
        queue.publish(item.id, allow_early=True)
    report = scheduler.run()
    assert report.published == [] and [v["id"] for v in report.held] == [item.id]
    assert runner.invoke(cli.app, ["queue", "unhold", str(item.id)]).exit_code == 0
    assert [v["id"] for v in scheduler.run().published] == [item.id]


def test_scheduler_pause_and_resume(home, pubs):
    when = datetime.now(timezone.utc) - timedelta(minutes=5)
    item = queue.submit(PostDraft(platform=Platform.LINKEDIN, text="paused", schedule_at=when))
    queue.approve(item.id, "Asha")
    assert runner.invoke(cli.app, ["scheduler", "pause", "-r", "crisis"]).exit_code == 0
    report = scheduler.run()
    assert report.paused and report.published == []
    assert queue.get(item.id).status is queue.Status.APPROVED
    assert runner.invoke(cli.app, ["scheduler", "resume"]).exit_code == 0
    assert scheduler.run().published


def test_scheduler_missed_logged_once(home, pubs):
    when = datetime.now(timezone.utc) - timedelta(hours=10)
    item = queue.submit(PostDraft(platform=Platform.X, text="stale", schedule_at=when))
    queue.approve(item.id, "Asha")
    scheduler.run()
    scheduler.run()
    missed = [r for r in queue.audit_log(item.id) if r["action"] == "scheduler_missed"]
    assert len(missed) == 1


# ---------------------------------------------------------------- times (F3, F4)


def test_trailing_z_and_naive_times(home, monkeypatch):
    from postpilot.timeutil import parse_dt

    assert parse_dt("2027-01-05T13:00:00Z").utcoffset() == timedelta(0)
    _cfg(home, 'timezone = "Asia/Kolkata"\n')
    naive = PostDraft(platform=Platform.X, text="x", schedule_at=datetime(2027, 1, 5, 18, 30))
    assert naive.schedule_at.utcoffset() == timedelta(hours=5, minutes=30)
    item = mcp_server.queue_submit("x", "z", schedule_at="2027-01-05T13:00:00Z")
    assert item["schedule_at"].endswith("+00:00")
    local = mcp_server.queue_submit("x", "naive", schedule_at="2027-01-05T18:30:00")
    assert local["schedule_at"].endswith("+05:30")


def test_detected_region_and_timezone(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    s = config.Settings()
    assert (s.timezone, s.region) == ("Asia/Kolkata", "IN")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    assert config.Settings().region == "DE"
    monkeypatch.setenv("TZ", "Not/AZone")
    assert config.detect_timezone() in {config.DEFAULT_TIMEZONE} or "/" in config.detect_timezone()


def test_init_flags(tmp_path, monkeypatch):
    monkeypatch.setenv(config.HOME_ENV, str(tmp_path / "pp"))
    config.get_settings.cache_clear()
    res = runner.invoke(
        cli.app, ["init", "--niche", "led, expo", "--region", "ae", "--timezone", "Asia/Dubai"]
    )
    assert res.exit_code == 0, res.output
    s = config.load_settings()
    assert (s.region, s.timezone, s.niche_keywords) == ("AE", "Asia/Dubai", ["led", "expo"])
    config.get_settings.cache_clear()


# ---------------------------------------------------------------- plugin hook


def _guard():
    spec = importlib.util.spec_from_file_location("pp_guard", ROOT / "hooks" / "guard.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(
    ("event", "denied"),
    [
        ({"tool_name": "Bash", "tool_input": {"command": "postpilot queue approve 4"}}, True),
        ({"tool_name": "Bash", "tool_input": {"command": "postpilot queue publish 4 --now"}}, True),
        ({"tool_name": "Bash", "tool_input": {"command": "cd x && postpilot queue code 4"}}, True),
        ({"tool_name": "Bash", "tool_input": {"command": "sed -i s/x/y/ c.toml # mcp_can_approve"}}, True),
        ({"tool_name": "Bash", "tool_input": {"command": "postpilot queue ls --json"}}, False),
        ({"tool_name": "Write", "tool_input": {"file_path": "~/.postpilot/config.toml"}}, True),
        ({"tool_name": "MultiEdit", "tool_input": {"file_path": "/data/queue.db"}}, True),
        ({"tool_name": "Edit", "tool_input": {"file_path": "/repo/src/app.py"}}, False),
        ({"tool_name": "mcp__plugin_postpilot360_postpilot__queue_approve", "tool_input": {}}, True),
        ({"tool_name": "mcp__plugin_postpilot360_postpilot__queue_list", "tool_input": {}}, False),
    ],
)
def test_hook_guard_decisions(event, denied):
    assert (_guard().decide(event) is not None) is denied


def test_hook_guard_honours_postpilot_home_and_opt_in(tmp_path, monkeypatch):
    guard = _guard()
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path / "pp"))
    assert guard.decide({"tool_name": "Edit", "tool_input": {"file_path": str(tmp_path / "pp" / "x")}})
    monkeypatch.setenv("POSTPILOT_ALLOW_MCP_APPROVE", "1")
    assert guard.decide({"tool_name": "mcp__postpilot__queue_approve", "tool_input": {}}) is None


def test_hook_guard_process_output():
    event = {"tool_name": "Bash", "tool_input": {"command": "postpilot queue approve 1"}}
    out = subprocess.run(  # noqa: S603 - fixed argv
        [sys.executable, str(ROOT / "hooks" / "guard.py")],
        input=json.dumps(event), capture_output=True, text=True, check=True,
    )
    decision = json.loads(out.stdout)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny" and decision["hookEventName"] == "PreToolUse"
    quiet = subprocess.run(  # noqa: S603 - fixed argv
        [sys.executable, str(ROOT / "hooks" / "guard.py")],
        input=json.dumps({"tool_name": "Read", "tool_input": {}}), capture_output=True, text=True, check=True,
    )
    assert quiet.stdout == ""


def test_hooks_json_is_wired():
    import re

    data = json.loads((ROOT / "hooks" / "hooks.json").read_text())
    entries = data["hooks"]["PreToolUse"]
    assert all("guard.py" in e["hooks"][0]["command"] for e in entries)
    patterns = [re.compile(e["matcher"]) for e in entries]

    def matched(name):
        return any(p.search(name) for p in patterns)

    for name in ("Bash", "Edit", "Write", "MultiEdit", "mcp__plugin_postpilot360_postpilot__queue_approve"):
        assert matched(name)
    assert not matched("Read") and not matched("NotebookRead")
    approve = next(e for e in entries if "queue_approve" in e["matcher"])
    assert approve["hooks"][0]["onFailure"] == "block"  # fail closed for approvals


# ---------------------------------------------------------------- CSO re-check: R1, R3, R5, R6


def test_claude_process_detection():
    is_claude = approval.is_claude_process
    assert is_claude("/opt/claude-code/bin/claude", ["/opt/claude-code/bin/claude", "mcp", "serve"])
    assert is_claude("/usr/bin/node", ["node", "/usr/lib/node_modules/@anthropic-ai/claude-code/cli.js"])
    assert is_claude("/x/custom", ["/x/custom"], execpath="/x/custom")
    assert not is_claude("/usr/bin/bash", ["/bin/bash", "-c", "cd ~/claude-code-notes && ls"])
    assert not is_claude("/usr/bin/python3", ["python3", "claude.py"])


def test_ancestor_check_refuses_even_with_env_unset(monkeypatch):
    monkeypatch.setattr(approval, "claude_ancestor", lambda: "/opt/claude-code/bin/claude")
    problem = approval.human_terminal_problem()
    assert problem and "started by Claude Code" in problem


@pytest.mark.skipif(
    not os.environ.get("CLAUDE_CODE_EXECPATH"), reason="only meaningful when run under Claude Code"
)
def test_real_ancestry_under_claude_code(monkeypatch):
    import importlib

    real = importlib.reload(approval)  # undo the conftest stub for this test
    try:
        assert real.claude_ancestor() is not None
    finally:
        monkeypatch.setattr(real, "claude_ancestor", lambda: None)
        monkeypatch.setattr(real, "stdio_is_tty", lambda: True)


def test_publishing_root_symlink_is_refused(home, pubs, tmp_path):
    if os.name != "posix":
        pytest.skip("symlinks")
    _cfg(home, "media_qa = false\n")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (home / "publishing").symlink_to(elsewhere, target_is_directory=True)
    draft = PostDraft(platform=Platform.YOUTUBE, media_path=media_file(home), title="t", text="x")
    item = queue.submit(draft)
    queue.approve(item.id, "Asha")
    with pytest.raises(queue.QueueError, match="symbolic link"):
        queue.publish(item.id)
    assert pubs[Platform.YOUTUBE].published == []
    assert not any(elsewhere.iterdir())


def test_publishing_root_must_be_a_folder(home, pubs):
    _cfg(home, "media_qa = false\n")
    (home / "publishing").write_text("not a folder")
    draft = PostDraft(platform=Platform.YOUTUBE, media_path=media_file(home), title="t", text="x")
    item = queue.submit(draft)
    queue.approve(item.id, "Asha")
    with pytest.raises(queue.QueueError, match="not a folder"):
        queue.publish(item.id)


def test_paths_inside_postpilot_home_are_refused(home):
    (home / "notes.mp4").write_bytes(b"x")
    _cfg(home, f'allowed_media_dirs = ["{home.parent}"]\n')
    with pytest.raises(config.PathNotAllowedError, match="PostPilot's own folder"):
        config.assert_allowed(home / "queue.db", must_exist=False)
    with pytest.raises(config.PathNotAllowedError):
        config.assert_allowed(home / "notes.mp4")
    (home / "media" / "ok.mp4").write_bytes(b"x")
    assert config.assert_allowed(home / "media" / "ok.mp4").name == "ok.mp4"


@pytest.mark.parametrize("root", ["/", str(Path.home())])
def test_whole_drive_or_home_is_not_an_allowed_folder(root):
    with pytest.raises(Exception, match="whole"):
        config.Settings(allowed_media_dirs=[root])
    with pytest.raises(Exception, match="whole"):
        config.Settings(output_dir=root)


@pytest.mark.parametrize("key", ["allowed_media_dirs", "output_dir"])
def test_folder_settings_are_gate_keys(home, monkeypatch, key):
    monkeypatch.setenv("CLAUDECODE", "1")
    res = runner.invoke(cli.app, ["config", "set", key, str(home / "media")])
    assert res.exit_code == 1 and "Claude Code" in res.output


def test_global_wrong_code_limit_and_terminal_unlock(home):
    _cfg(home, "mcp_can_approve = true\n")
    count = approval.MAX_BAD_CODES_GLOBAL // approval.MAX_BAD_CODES + 1
    items = [_item(home, text=f"post {i}") for i in range(count)]
    wrong = 0
    for item in items[:-1]:
        good = approval.approval_code(item.id, item.fingerprint)
        bad = "000000" if good != "000000" else "111111"
        for _ in range(approval.MAX_BAD_CODES):
            with pytest.raises(ToolFailure):
                mcp_server.queue_approve(item.id, "Asha", code=bad)
            wrong += 1
    assert wrong >= approval.MAX_BAD_CODES_GLOBAL
    last = items[-1]
    good = approval.approval_code(last.id, last.fingerprint)
    with pytest.raises(ToolFailure, match="locked"):
        mcp_server.queue_approve(last.id, "Asha", code=good)
    res = runner.invoke(cli.app, ["queue", "code", str(last.id)], input="y\n")
    assert res.exit_code == 0, res.output
    assert mcp_server.queue_approve(last.id, "Asha", code=good)["status"] == "approved"


@pytest.mark.parametrize(
    "command",
    [
        "post''pilot queue approve 2",
        "postpilot queue appro\\ve 2",
        "python -c 'from postpilot import queue as q; q.approve(2, \"Asha\")'",
        "sqlite3 ~/.postpilot/qu*.db",
        "ln -s /tmp/evil ~/.postpilot/publishing",
        "keyring get postpilot360:approval hmac_key",
        "env -u CLAUDECODE -u CLAUDE_CODE_ENTRYPOINT script -qc \"postpilot queue 'approve' 2\" /dev/null",
        "expect -c 'spawn postpilot'",
        "unbuffer postpilot queue ls",
        "tmux send-keys -t x 'y' Enter",
        "osascript -e 'tell app \"Terminal\" to do script \"postpilot\"'",
    ],
)
def test_hook_guard_blocks_bypass_variants(command):
    assert _guard().decide({"tool_name": "Bash", "tool_input": {"command": command}}) is not None


def test_hook_guard_scans_written_content():
    guard = _guard()
    code = "import postpilot.queue as q\nq.approve(1, 'a')"
    script = {"tool_name": "Write", "tool_input": {"file_path": "/repo/x.py", "content": code}}
    assert guard.decide(script)
    edit = {"tool_name": "MultiEdit", "tool_input": {"file_path": "/repo/x.toml",
                                                      "edits": [{"new_string": "mcp_can_approve = true"}]}}
    assert guard.decide(edit)
    harmless = {"tool_name": "Edit", "tool_input": {"file_path": "/repo/x.md", "new_string": "Expect sun."}}
    assert guard.decide(harmless) is None
