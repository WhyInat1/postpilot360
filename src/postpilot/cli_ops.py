"""CLI groups for operations: the content pipeline, learnings, media QA and the scheduler.

Registered on the main app by ``postpilot.cli``. Nothing here approves anything; the
scheduler publishes only items a person already approved, through the same gate as
``postpilot queue publish``.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.table import Table

from postpilot.cli import _default_user, _fail, _media, _platforms, _print_json, console, err

pipeline_app = typer.Typer(
    help="Content item life cycle: idea, brief, production, QA, approval, schedule, publish, measure.",
    no_args_is_help=True,
)
learnings_app = typer.Typer(help="What worked and what did not, with evidence.", no_args_is_help=True)
scheduler_app = typer.Typer(
    help="Publish approved Instagram, LinkedIn and X posts at their schedule_at time.", no_args_is_help=True
)
qa_app = typer.Typer(help="Checks on drafts and media files.", no_args_is_help=True)


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    from postpilot.cli_studio import _run as studio_run

    return studio_run(fn, *args, **kwargs)


# ---------------------------------------------------------------- pipeline


@pipeline_app.command("new")
def pipeline_new(
    title: str,
    owner: Annotated[str | None, typer.Option(help="Who owns it (default: you).")] = None,
    stage: Annotated[str, typer.Option(help="idea or brief")] = "idea",
    brief_id: Annotated[str | None, typer.Option("--brief")] = None,
    platform: Annotated[list[str] | None, typer.Option("--platform", "-p")] = None,
) -> None:
    """Start tracking a content item."""
    from postpilot import pipeline

    plats = [p.value for p in _platforms(platform)] if platform else []
    item = _run(pipeline.create, title, owner or _default_user(), stage, brief_id, plats)
    console.print(f"Content item #{item.id} at {item.stage.value}. Next: {', '.join(item.next_moves)}")


@pipeline_app.command("move")
def pipeline_move(
    item_id: int,
    to: Annotated[str, typer.Argument(help="Target stage, e.g. brief, in_production, qa.")],
    note: Annotated[str, typer.Option("--note", "-n")] = "",
    by: Annotated[str | None, typer.Option("--by")] = None,
) -> None:
    """Move an item to another stage (only allowed moves; sign-off stages need the queue)."""
    from postpilot import pipeline

    item = _run(pipeline.transition, item_id, to, by or _default_user(), note)
    console.print(f"#{item.id} is now {item.stage.value}. Next: {', '.join(item.next_moves) or 'done'}")


@pipeline_app.command("link")
def pipeline_link(
    item_id: int, queue_id: int, by: Annotated[str | None, typer.Option("--by")] = None
) -> None:
    """Link an approval-queue item (one platform draft) to a content item."""
    from postpilot import pipeline

    item = _run(pipeline.link_queue, item_id, queue_id, by or _default_user())
    console.print(f"#{item.id} now tracks queue items {item.queue_ids}")


@pipeline_app.command("show")
def pipeline_show(item_id: int, as_json: Annotated[bool, typer.Option("--json")] = False) -> None:
    """One item with its full transition history."""
    from postpilot import pipeline

    item = _run(pipeline.get, item_id)
    hist = _run(pipeline.history, item_id)
    if as_json:
        _print_json({"item": item, "history": hist})
        return
    console.print(f"#{item.id} {item.title} [{item.stage.value}] owner {item.owner}", markup=False)
    for t in hist:
        src = t.from_stage.value if t.from_stage else "-"
        line = f"  {t.ts:%Y-%m-%d %H:%M}  {src} -> {t.to_stage.value}  {t.actor}  {t.note}"
        console.print(line, markup=False)


@pipeline_app.command("board")
def pipeline_board(
    sync: Annotated[bool, typer.Option("--sync/--no-sync", help="Update from the queue first.")] = True,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Counts and items per stage."""
    from postpilot import pipeline

    if sync:
        _run(pipeline.sync_from_queue)
    data = _run(pipeline.board)
    if as_json:
        _print_json(data)
        return
    table = Table("Stage", "Items", "Ids")
    for stage, rows in data["stages"].items():
        table.add_row(stage, str(len(rows)), ", ".join(f"#{r['id']}" for r in rows[:12]))
    console.print(table)


# ---------------------------------------------------------------- learnings


@learnings_app.command("add")
def learnings_add(
    rule: str,
    outcome: Annotated[str, typer.Option(help="worked, did_not_work or mixed")],
    evidence: Annotated[str, typer.Option(help="Numbers and sample sizes, e.g. 'watch 6.1 s vs 3.4 s'.")],
    link: Annotated[list[str] | None, typer.Option("--link", "-l", help="Evidence link. Repeat.")] = None,
    applies_to: Annotated[
        list[str] | None, typer.Option("--for", help="Crew id, e.g. shortform-lead.")
    ] = None,
    platform: Annotated[list[str] | None, typer.Option("--platform", "-p")] = None,
    status: Annotated[str, typer.Option(help="keep, test or drop")] = "keep",
    review_on: Annotated[str | None, typer.Option(help="YYYY-MM-DD (default: in 28 days)")] = None,
    by: Annotated[str, typer.Option("--by")] = "analytics-lead",
) -> None:
    """Record a learning backed by evidence."""
    from postpilot import learnings

    plats = [p.value for p in _platforms(platform)] if platform else []
    entry = _run(
        learnings.add,
        rule,
        outcome,
        evidence,
        by,
        evidence_links=link or [],
        applies_to=applies_to or [],
        platforms=plats,
        status=status,
        review_on=review_on,
    )
    console.print(f"Saved {entry.id} to {learnings.learnings_path()}")


@learnings_app.command("ls")
def learnings_ls(
    applies_to: Annotated[str | None, typer.Option("--for", help="Only rules for this crew id.")] = None,
    status: Annotated[str | None, typer.Option(help="keep, test or drop")] = None,
    outcome: Annotated[str | None, typer.Option(help="worked, did_not_work or mixed")] = None,
    platform: Annotated[str | None, typer.Option("--platform", "-p")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List learnings (dropped rules hidden unless --status drop)."""
    from postpilot import learnings

    rows = _run(learnings.list_learnings, applies_to, status, outcome, platform)
    if as_json:
        _print_json(learnings.to_dicts(rows))
        return
    if not rows:
        console.print("No learnings yet.")
        return
    for e in rows:
        due = " (review due)" if e.due_for_review else ""
        console.print(f"{e.id} [{e.status}/{e.outcome}]{due} {e.rule}", markup=False)
        console.print(f"    evidence: {e.evidence}", markup=False)


# ---------------------------------------------------------------- media QA


@qa_app.command("media")
def qa_media(
    file: Path,
    platform: Annotated[str, typer.Option("--platform", "-p")],
    hd_only: Annotated[bool | None, typer.Option("--hd-only/--no-hd-only", help="Override config.")] = None,
    text_color: Annotated[str | None, typer.Option(help="Overlay text colour, e.g. #FFFFFF.")] = None,
    background_color: Annotated[str | None, typer.Option(help="Colour behind the text.")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Loudness, black/frozen frames, A/V sync, size, contrast and duplicate checks for one file."""
    from postpilot.qa.media_check import check_file

    plat = _platforms([platform])[0]
    result = _run(check_file, _media(file), plat, hd_only, text_color, background_color)
    if as_json:
        _print_json(result)
        return
    console.print(f"Media QA for {plat.value}: {'PASS' if result['ok'] else 'BLOCKED'}")
    for i in result["issues"]:
        console.print(f"  [{i['level']:>5}] {i['check']}: {i['message']}", markup=False)
    if not result["ok"]:
        raise typer.Exit(1)


# ---------------------------------------------------------------- scheduler


@scheduler_app.command("due")
def scheduler_due(as_json: Annotated[bool, typer.Option("--json")] = False) -> None:
    """What the next run would publish, what is upcoming and what missed its slot."""
    from postpilot import scheduler

    data = _run(scheduler.due)
    if as_json:
        _print_json(data)
        return
    if scheduler.is_paused():
        console.print(
            "The scheduler is PAUSED: nothing below will publish until 'postpilot scheduler resume'.",
            style="yellow",
        )
    for key in ("due", "missed", "upcoming", "held"):
        console.print(f"{key} ({len(data[key])})", style="bold")
        for v in data[key]:
            console.print(f"  {v['schedule_at']}  {v['summary']}", markup=False)


@scheduler_app.command("run")
def scheduler_run(
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Show what would be published.")] = False,
    max_late_hours: Annotated[
        float, typer.Option(min=0.1, max=72, help="Skip items more than this many hours late.")
    ] = 6.0,
) -> None:
    """Publish approved items whose schedule_at has passed (Instagram, LinkedIn, X)."""
    from postpilot import scheduler

    try:
        report = scheduler.run(max_late=timedelta(hours=max_late_hours), dry_run=dry_run)
    except scheduler.SchedulerError as exc:
        err.print(str(exc))
        raise typer.Exit(0) from None  # another run is busy; not an error for launchd or cron
    except Exception as exc:  # noqa: BLE001
        from postpilot import queue as q

        _fail(q.scrub(f"{type(exc).__name__}: {exc}", 400))
    if report.paused:
        err.print("The scheduler is paused (postpilot scheduler resume); nothing was published.")
        return
    verb = "Would publish" if dry_run else "Published"
    for v in report.published:
        console.print(f"{verb} #{v['id']} [{v['platform']}] {v.get('url') or ''}", markup=False)
    for v in report.failed:
        err.print(f"Not published #{v['id']} [{v['platform']}]: {v['error']}", markup=False)
    for v in report.missed:
        err.print(
            f"Missed slot #{v['id']} [{v['platform']}] by {v['late_by_min']:.0f} min; reschedule it or "
            "publish it by hand.",
            markup=False,
        )
    if not (report.published or report.failed or report.missed):
        console.print(f"Nothing due. {len(report.upcoming)} scheduled for later.")


@scheduler_app.command("pause")
def scheduler_pause(
    reason: Annotated[str, typer.Option("--reason", "-r")] = "",
    by: Annotated[str | None, typer.Option("--by")] = None,
) -> None:
    """Stop all scheduled publishing until 'postpilot scheduler resume'."""
    from postpilot import scheduler

    path = _run(scheduler.pause, by or _default_user(), reason)
    console.print(f"Scheduler paused ({path}). Nothing scheduled will publish until you resume it.")


@scheduler_app.command("resume")
def scheduler_resume(by: Annotated[str | None, typer.Option("--by")] = None) -> None:
    """Lift a scheduler pause."""
    from postpilot import scheduler

    if _run(scheduler.resume, by or _default_user()):
        console.print("Scheduler resumed. Missed slots are not published; check 'postpilot scheduler due'.")
    else:
        console.print("The scheduler was not paused.")


@scheduler_app.command("install")
def scheduler_install(
    yes: Annotated[bool, typer.Option("--yes", help="Write the launchd file (macOS).")] = False,
    interval: Annotated[int, typer.Option(min=1, max=60, help="Minutes between runs.")] = 5,
) -> None:
    """macOS: write a launchd agent to ~/Library/LaunchAgents (with --yes). Linux: print a cron line."""
    from postpilot import scheduler

    result = _run(scheduler.install, yes=yes, interval_min=interval)
    if result.get("cron"):
        console.print(result["cron"], markup=False)
    elif result.get("written"):
        console.print(f"Wrote {result['written']}", markup=False)
    else:
        console.print(f"Would write {result['path']}:", markup=False)
        console.print(result["plist"], markup=False, highlight=False)
    console.print(result["next_step"], markup=False)


@scheduler_app.command("uninstall")
def scheduler_uninstall(yes: Annotated[bool, typer.Option("--yes")] = False) -> None:
    """macOS: remove the launchd agent file."""
    from postpilot import scheduler

    result = _run(scheduler.uninstall, yes=yes)
    if result.get("removed"):
        console.print(f"Removed {result['removed']}", markup=False)
    else:
        console.print(f"Nothing removed ({result['path']}).", markup=False)
    if result.get("next_step"):
        console.print(result["next_step"], markup=False)


def register(app: typer.Typer) -> None:
    app.add_typer(pipeline_app, name="pipeline")
    app.add_typer(learnings_app, name="learnings")
    app.add_typer(scheduler_app, name="scheduler")
    app.add_typer(qa_app, name="qa")
