from __future__ import annotations

import plistlib
import threading
from datetime import date, datetime, timedelta, timezone

import pytest
import yaml
from _core_helpers import FakePublisher, install_fake_registry, make_home
from typer.testing import CliRunner

from postpilot import cli, config, learnings, mcp_server, pipeline, queue, scheduler
from postpilot.models import Platform, PostDraft
from postpilot.pipeline import PipelineError, Stage

runner = CliRunner()
NOW = datetime.now(timezone.utc)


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


def _post(platform=Platform.LINKEDIN, text="Kinetic wall build notes", when=None):
    return PostDraft(platform=platform, text=text, schedule_at=when)


# ---------------------------------------------------------------- pipeline


def test_pipeline_happy_path_and_history(home, pubs):
    item = pipeline.create("Auto Expo teaser", "Asha", platforms=["linkedin"])
    assert item.stage is Stage.IDEA and item.next_moves == ["brief", "killed"]
    for stage in ("brief", "in_production", "qa", "pending_approval"):
        item = pipeline.transition(item.id, stage, "producer")
    qitem = queue.submit(_post(), "publishing-manager")
    item = pipeline.link_queue(item.id, qitem.id, "producer")
    with pytest.raises(PipelineError, match="Not every linked queue item is approved"):
        pipeline.transition(item.id, "approved", "producer")
    queue.approve(qitem.id, "Asha")
    item = pipeline.transition(item.id, "approved", "producer")
    with pytest.raises(PipelineError, match="No linked queue item is published"):
        pipeline.transition(item.id, "published", "producer")
    queue.publish(qitem.id, "t")
    item = pipeline.transition(item.id, "published", "producer")
    item = pipeline.transition(item.id, "measured", "analytics-lead", note="24 h numbers in")
    assert item.next_moves == []
    hist = pipeline.history(item.id)
    assert [t.to_stage.value for t in hist][-3:] == ["approved", "published", "measured"]
    assert hist[0].from_stage is None and hist[-1].note == "24 h numbers in"
    audit = [r for r in queue.audit_log() if r["action"] == "pipeline_transition"]
    assert len(audit) == len(hist)


def test_pipeline_refuses_illegal_moves_with_allowed_list(home):
    item = pipeline.create("Idea", "Asha")
    with pytest.raises(PipelineError, match="Allowed: brief, killed"):
        pipeline.transition(item.id, "published", "x")
    with pytest.raises(PipelineError, match="needs linked queue items"):
        for stage in ("brief", "in_production", "qa", "pending_approval", "approved"):
            pipeline.transition(item.id, stage, "x")
    killed = pipeline.transition(item.id, "killed", "creative-director", note="weak hook")
    with pytest.raises(PipelineError, match="final state"):
        pipeline.transition(killed.id, "brief", "x")
    with pytest.raises(PipelineError):
        pipeline.create("Late start", "Asha", stage="qa")
    with pytest.raises(PipelineError, match="No content item"):
        pipeline.get(999)
    with pytest.raises(queue.QueueError, match="name is required"):
        pipeline.transition(item.id, "brief", " ")


def test_pipeline_rework_loop(home):
    item = pipeline.create("Reel", "Asha", stage="brief")
    for stage in ("in_production", "qa", "in_production", "qa", "pending_approval", "in_production"):
        item = pipeline.transition(item.id, stage, "qa-editor")
    assert item.stage is Stage.IN_PRODUCTION


def test_transitions_table_is_append_only(home):
    item = pipeline.create("Idea", "Asha")
    import sqlite3

    with queue._connect() as conn:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("DELETE FROM pipeline_transitions WHERE item_id = ?", (item.id,))


def test_sync_from_queue_moves_forward_only(home, pubs):
    a = pipeline.create("Scheduled post", "Asha", stage="brief")
    b = pipeline.create("Direct post", "Asha", stage="brief")
    for it in (a, b):
        pipeline.transition(it.id, "in_production", "p")
    qa_ = queue.submit(_post(when=NOW + timedelta(hours=3)), "t")
    qb = queue.submit(_post(platform=Platform.X, text="Straight to X"), "t")
    pipeline.link_queue(a.id, qa_.id, "p")
    pipeline.link_queue(b.id, qb.id, "p")
    moved = {i.id: i.stage for i in pipeline.sync_from_queue()}
    assert moved == {a.id: Stage.PENDING_APPROVAL, b.id: Stage.PENDING_APPROVAL}
    queue.approve(qa_.id, "Asha")
    queue.approve(qb.id, "Asha")
    queue.publish(qb.id, "t")
    moved = {i.id: i.stage for i in pipeline.sync_from_queue()}
    assert moved == {a.id: Stage.SCHEDULED, b.id: Stage.PUBLISHED}
    assert pipeline.sync_from_queue() == []
    board = pipeline.board()
    assert board["counts"]["scheduled"] == 1 and board["counts"]["published"] == 1


# ---------------------------------------------------------------- learnings


def test_learnings_add_and_filter(home):
    e = learnings.add(
        "Kinetic reveal in the first second beats a logo-first intro on Reels",
        "worked",
        "avg watch time 6.1 s vs 3.4 s, n=8 vs 7, weeks 1-2",
        "analytics-lead",
        evidence_links=["https://www.instagram.com/reel/abc/"],
        applies_to=["shortform-lead", "video-editor"],
        platforms=["instagram"],
        on=date(2027, 1, 3),
    )
    assert e.id == "L-2027-01-03" and e.review_on == date(2027, 1, 31)
    second = learnings.add(
        "Text-only LinkedIn posts underperform carousels",
        "did_not_work",
        "median impressions 410 vs 1,250 over 6 weeks, n=9 vs 11",
        "analytics-lead",
        applies_to=["linkedin-x-lead"],
        on=date(2027, 1, 3),
    )
    assert second.id == "L-2027-01-03-2"
    assert [x.id for x in learnings.list_learnings(applies_to="shortform-lead")] == [e.id]
    assert [x.id for x in learnings.list_learnings(outcome="did_not_work")] == [second.id]
    assert [x.id for x in learnings.list_learnings(platform="linkedin")] == [second.id]  # no platform = all
    path = learnings.learnings_path()
    assert path.stat().st_mode & 0o777 == 0o600
    data = yaml.safe_load(path.read_text())
    assert data[0]["evidence_links"] == ["https://www.instagram.com/reel/abc/"]


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"evidence": "good"}, "evidence"),
        ({"outcome": "great"}, "outcome"),
        ({"evidence_links": ["javascript:alert(1)"]}, "http"),
        ({"applies_to": ["chief-vibes-officer"]}, "unknown crew ids"),
        ({"platforms": ["tiktok"]}, "unknown platforms"),
    ],
)
def test_learnings_refuse_bad_entries(home, kwargs, message):
    base = {
        "rule": "Hooks under 5 words win",
        "outcome": "worked",
        "evidence": "3 s hold 72% vs 58%, n=12 vs 10",
        "added_by": "analytics-lead",
    }
    base.update(kwargs)
    with pytest.raises(learnings.LearningsError, match=message):
        learnings.add(**base)


def test_learnings_reads_the_earlier_crew_format(home):
    learnings.learnings_path().write_text(
        "- id: L-2027-01-03\n"
        '  rule: "Kinetic reveal in first 1 s beats logo-first intro on Reels"\n'
        '  evidence: "avg watch time 6.1 s vs 3.4 s, n=8 vs 7, weeks 1-2"\n'
        "  status: keep\n"
        "  applies_to: [shortform-lead, video-editor, copy-chief]\n"
        "  review_on: 2027-02-01\n"
    )
    [e] = learnings.load()
    assert e.outcome == "worked" and e.added_on == date(2027, 1, 3) and e.added_by == "unknown"


def test_learnings_duplicates_and_hand_edited_file(home):
    learnings.add("Post reels at 19:30 IST", "worked", "reach +38% over 4 weeks, n=10", "analytics-lead")
    with pytest.raises(learnings.LearningsError, match="already recorded"):
        learnings.add("post reels  at 19:30 IST", "worked", "again with numbers n=3", "analytics-lead")
    learnings.learnings_path().write_text("- id: x\n  rule: no evidence here\n")
    with pytest.raises(learnings.LearningsError, match="entry 1"):
        learnings.load()


# ---------------------------------------------------------------- scheduler


def test_validate_accepts_schedule_at_for_scheduler_platforms():
    from postpilot.platforms.instagram import InstagramPublisher
    from postpilot.platforms.linkedin import LinkedInPublisher
    from postpilot.platforms.x import XPublisher

    when = NOW + timedelta(hours=2)
    for pub, plat in ((LinkedInPublisher(), Platform.LINKEDIN), (XPublisher(), Platform.X)):
        assert not any("schedul" in p for p in pub.validate(_post(plat, when=when), None))
        # A time without an offset means the configured time zone, so it is never ambiguous.
        naive = _post(plat, when=datetime(2030, 1, 1, 9, 0))
        assert naive.schedule_at is not None and naive.schedule_at.tzinfo is not None
        assert not any("timezone" in p for p in pub.validate(naive, None))
    ig_draft = PostDraft(platform=Platform.INSTAGRAM, text="x", schedule_at=when)
    ig = InstagramPublisher().validate(ig_draft, None)
    assert not any("no scheduling" in p for p in ig)


def test_queue_publish_refuses_before_slot(home, pubs):
    item = queue.submit(_post(when=NOW + timedelta(hours=2)), "t")
    queue.approve(item.id, "Asha")
    with pytest.raises(queue.QueueError, match="scheduler run"):
        queue.publish(item.id, "t")
    assert queue.get(item.id).status is queue.Status.APPROVED
    assert queue.publish(item.id, "t", allow_early=True).status is queue.Status.PUBLISHED
    yt_draft = PostDraft(platform=Platform.YOUTUBE, title="T", text="d", schedule_at=NOW + timedelta(days=1))
    yt = queue.submit(yt_draft, "t")
    queue.approve(yt.id, "Asha", override_reason="test without media")
    assert queue.publish(yt.id, "t").status is queue.Status.PUBLISHED  # YouTube schedules natively


def test_scheduler_due_run_and_missed(home, pubs):
    due_item = queue.submit(_post(text="Due now", when=NOW - timedelta(minutes=3)), "t")
    later = queue.submit(_post(platform=Platform.X, text="Later", when=NOW + timedelta(hours=5)), "t")
    stale = queue.submit(_post(platform=Platform.INSTAGRAM, text="Stale", when=NOW - timedelta(hours=9)), "t")
    pending = queue.submit(_post(text="Not approved", when=NOW - timedelta(minutes=1)), "t")
    yt = queue.submit(PostDraft(platform=Platform.YOUTUBE, title="T", text="d", schedule_at=NOW), "t")
    for i in (due_item, later, stale):
        queue.approve(i.id, "Asha")
    queue.approve(yt.id, "Asha", override_reason="no media in test")
    plan = scheduler.due(NOW)
    assert [v["id"] for v in plan["due"]] == [due_item.id]
    assert [v["id"] for v in plan["upcoming"]] == [later.id]
    assert [v["id"] for v in plan["missed"]] == [stale.id]
    dry = scheduler.run(NOW, dry_run=True)
    assert dry.published[0]["dry_run"] and queue.get(due_item.id).status is queue.Status.APPROVED
    report = scheduler.run(NOW)
    assert [v["id"] for v in report.published] == [due_item.id]
    assert queue.get(due_item.id).status is queue.Status.PUBLISHED
    assert queue.get(pending.id).status is queue.Status.PENDING
    assert queue.get(stale.id).status is queue.Status.APPROVED
    assert any(r["action"] == "scheduler_missed" for r in queue.audit_log(stale.id))
    assert len(pubs[Platform.LINKEDIN].published) == 1
    again = scheduler.run(NOW)
    assert again.published == [] and len(pubs[Platform.LINKEDIN].published) == 1


def test_scheduler_rechecks_qa_and_reports_failures(home, pubs):
    item = queue.submit(_post(text="Due post", when=NOW - timedelta(minutes=2)), "t")
    queue.approve(item.id, "Asha")
    cfg = home / "config.toml"
    cfg.write_text(cfg.read_text() + '\n[brand_kit]\nbanned_words = ["Due"]\n')
    config.reload_settings()
    report = scheduler.run(NOW)
    assert report.published == [] and "Banned word" in report.failed[0]["error"]
    assert queue.get(item.id).status is queue.Status.APPROVED


def test_scheduler_lock_prevents_overlap(home, pubs):
    entered = threading.Event()
    release = threading.Event()

    def hold():
        with scheduler.run_lock():
            entered.set()
            release.wait(5)

    t = threading.Thread(target=hold)
    t.start()
    assert entered.wait(5)
    try:
        import fcntl  # noqa: F401
    except ImportError:  # pragma: no cover
        pytest.skip("POSIX locks only")
    # flock locks are per open file description, so a second open in this process conflicts too
    with pytest.raises(scheduler.SchedulerError, match="in progress"):
        scheduler.run(NOW)
    release.set()
    t.join()
    assert scheduler.run(NOW).published == []


def test_install_writes_plist_only_with_yes(home, tmp_path):
    user = tmp_path / "user"
    preview = scheduler.install(yes=False, system="darwin", user_home=user)
    assert preview["written"] is None and "StartInterval" in preview["plist"]
    assert not (user / "Library").exists()
    done = scheduler.install(yes=True, system="darwin", user_home=user, interval_min=5)
    path = user / "Library" / "LaunchAgents" / "com.postpilot360.scheduler.plist"
    assert done["written"] == str(path) and "launchctl bootstrap" in done["next_step"]
    data = plistlib.loads(path.read_bytes())
    assert data["StartInterval"] == 300 and data["ProgramArguments"][-2:] == ["scheduler", "run"]
    assert data["EnvironmentVariables"]["POSTPILOT_HOME"] == str(home)
    linux = scheduler.install(system="linux")
    assert linux["cron"].startswith("*/5 * * * * ") and "scheduler run" in linux["cron"]
    assert scheduler.uninstall(yes=False, user_home=user)["removed"] is None and path.exists()
    assert scheduler.uninstall(yes=True, user_home=user)["removed"] == str(path) and not path.exists()
    with pytest.raises(scheduler.SchedulerError):
        scheduler.install(interval_min=0)


# ---------------------------------------------------------------- CLI and MCP


def test_cli_ops_commands(home, pubs, tmp_path, monkeypatch):
    res = runner.invoke(cli.app, ["pipeline", "new", "Teaser", "--platform", "linkedin"])
    assert res.exit_code == 0 and "Content item #1 at idea" in res.output
    assert runner.invoke(cli.app, ["pipeline", "move", "1", "brief", "-n", "brief ready"]).exit_code == 0
    res = runner.invoke(cli.app, ["pipeline", "move", "1", "published"])
    assert res.exit_code == 1 and "cannot move" in res.output
    res = runner.invoke(cli.app, ["pipeline", "show", "1"])
    assert "idea -> brief" in res.output and "brief ready" in res.output
    assert "brief" in runner.invoke(cli.app, ["pipeline", "board"]).output
    res = runner.invoke(
        cli.app,
        [
            "learnings", "add", "Carousels beat single images on LinkedIn",
            "--outcome", "worked", "--evidence", "impressions 2.1x, n=6 vs 6",
            "--for", "linkedin-x-lead", "--link", "https://www.linkedin.com/feed/update/urn:li:share:1/",
        ],
    )  # fmt: skip
    assert res.exit_code == 0 and "Saved L-" in res.output
    assert "Carousels beat" in runner.invoke(cli.app, ["learnings", "ls", "--for", "linkedin-x-lead"]).output
    item = queue.submit(_post(when=NOW - timedelta(minutes=1)), "t")
    queue.approve(item.id, "Asha")
    assert f"#{item.id}" in runner.invoke(cli.app, ["scheduler", "due"]).output
    res = runner.invoke(cli.app, ["scheduler", "run"])
    assert res.exit_code == 0 and f"Published #{item.id}" in res.output
    monkeypatch.setattr(scheduler.sys, "platform", "linux")
    assert "*/5" in runner.invoke(cli.app, ["scheduler", "install"]).output
    later = queue.submit(_post(platform=Platform.X, text="Early bird", when=NOW + timedelta(hours=1)), "t")
    queue.approve(later.id, "Asha")
    assert runner.invoke(cli.app, ["queue", "publish", str(later.id), "--yes"]).exit_code == 1
    assert runner.invoke(cli.app, ["queue", "publish", str(later.id), "--yes", "--now"]).exit_code == 0


def test_mcp_ops_tools(home, pubs):
    names = {fn.__name__ for fn in mcp_server.TOOLS}
    assert {"media_qa", "learnings_add", "learnings_list", "pipeline_status", "scheduler_due"} <= names
    assert {"media_qa", "learnings_list", "pipeline_status", "scheduler_due"} <= mcp_server.READ_ONLY
    entry = mcp_server.learnings_add(
        "Behind-the-scenes clips get more saves", "worked", "saves 3.2% vs 1.1%, n=5 vs 9",
        applies_to=["event-coverage-producer"], platforms=["instagram"],
    )  # fmt: skip
    assert entry["id"].startswith("L-") and entry["due_for_review"] is False
    assert mcp_server.learnings_list(applies_to="event-coverage-producer")[0]["rule"].startswith("Behind")
    with pytest.raises(mcp_server.ToolFailure, match="evidence"):
        mcp_server.learnings_add("Something", "worked", "trust me")
    item = pipeline.create("MCP item", "Asha")
    status = mcp_server.pipeline_status()
    assert status["counts"]["idea"] == 1
    one = mcp_server.pipeline_status(item.id)
    assert one["next"] == ["brief", "killed"] and one["history"][0]["to_stage"] == "idea"
    queued = queue.submit(_post(when=NOW + timedelta(hours=1)), "t")
    queue.approve(queued.id, "Asha")
    assert mcp_server.scheduler_due()["upcoming"][0]["id"] == queued.id
    with pytest.raises(mcp_server.ToolFailure, match="scheduler run"):
        mcp_server.queue_publish(queued.id)
