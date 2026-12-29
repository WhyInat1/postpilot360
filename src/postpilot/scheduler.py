"""Background publisher for platforms whose APIs cannot schedule posts (Instagram, LinkedIn, X).

YouTube (``publishAt``) and Facebook (``scheduled_publish_time``) schedule natively, so their
approved items are uploaded straight away and go live at the set time. For Instagram,
LinkedIn and X, an approved item with ``schedule_at`` waits in the queue until
``postpilot scheduler run`` finds it due and publishes it.

Every run goes through the same publish gate as a person would: approved status, the
fingerprint, the rights ledger, the platform's own validation, and a fresh QA check (a
duplicate may have gone live or a licence may have expired since approval). A lock file
makes sure two runs never overlap, and the queue's conditional status update means an item
can never be published twice even if they did.

Items more than ``max_late`` behind their slot (for example because the computer was
asleep for a day) are not published: a stale "live from the expo today" post does more harm
than good. They are listed so a person can reschedule or publish them by hand.

``install`` writes a macOS launchd agent (``~/Library/LaunchAgents``) that runs the
scheduler every 5 minutes, only after the user confirms; on Linux it prints a cron line.
"""

from __future__ import annotations

import os
import plistlib
import shlex
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from postpilot import queue as q
from postpilot.errors import PostPilotError
from postpilot.models import Platform

SCHEDULER_PLATFORMS = frozenset({Platform.INSTAGRAM, Platform.LINKEDIN, Platform.X})
NATIVE_SCHEDULING = frozenset({Platform.YOUTUBE, Platform.FACEBOOK})
DEFAULT_MAX_LATE = timedelta(hours=6)
LABEL = "com.postpilot360.scheduler"
DEFAULT_INTERVAL_MIN = 5


class SchedulerError(PostPilotError, RuntimeError):
    """Raised when the scheduler cannot run (for example another run holds the lock)."""


class RunReport(BaseModel):
    started_at: datetime
    published: list[dict[str, Any]] = Field(default_factory=list)
    failed: list[dict[str, Any]] = Field(default_factory=list)
    missed: list[dict[str, Any]] = Field(default_factory=list)
    upcoming: list[dict[str, Any]] = Field(default_factory=list)
    held: list[dict[str, Any]] = Field(default_factory=list)
    dry_run: bool = False
    paused: bool = False


def handles(platform: Platform | str) -> bool:
    """True when ``postpilot scheduler run`` publishes this platform's scheduled posts."""
    return Platform(platform) in SCHEDULER_PLATFORMS


def _aware(when: datetime) -> datetime:
    from postpilot.timeutil import to_aware

    return to_aware(when)


def pause_path() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home() / "scheduler.paused"


def is_paused() -> bool:
    """True while ``postpilot scheduler pause`` is in effect (a file in POSTPILOT_HOME)."""
    return pause_path().exists()


def pause(actor: str, reason: str = "") -> Path:
    """Stop every scheduled publish until :func:`resume`. Runs still start, but publish nothing."""
    q._ensure_home()
    path = pause_path()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"paused by {actor} at {datetime.now(timezone.utc).isoformat()}\n{reason[:200]}\n")
    with q._connect() as conn, q._tx(conn):
        q._audit(conn, None, "scheduler_pause", actor, reason=reason)
    return path


def resume(actor: str) -> bool:
    """Lift a pause. Returns False when the scheduler was not paused."""
    path = pause_path()
    if not path.exists():
        return False
    path.unlink()
    with q._connect() as conn, q._tx(conn):
        q._audit(conn, None, "scheduler_resume", actor)
    return True


def _view(item: q.QueueItem, now: datetime) -> dict[str, Any]:
    when = _aware(item.draft.schedule_at) if item.draft.schedule_at else None
    return {
        "id": item.id,
        "platform": item.platform.value,
        "schedule_at": when.isoformat() if when else None,
        "late_by_min": round((now - when).total_seconds() / 60, 1) if when and when <= now else 0,
        "summary": item.summary(),
    }


def scheduled_items() -> list[q.QueueItem]:
    """Approved posts on scheduler platforms that carry a ``schedule_at`` time, soonest first."""
    items = [
        i
        for i in q.list_items(status=q.Status.APPROVED, limit=1000, item_type="post")
        if i.draft.schedule_at is not None and handles(i.platform) and not i.held
    ]
    return sorted(items, key=lambda i: _aware(i.draft.schedule_at))  # type: ignore[arg-type]


def due(
    now: datetime | None = None, max_late: timedelta = DEFAULT_MAX_LATE
) -> dict[str, list[dict[str, Any]]]:
    """What a run would do now: ``due`` (publish), ``missed`` (too late), ``upcoming`` and ``held``."""
    now = _aware(now or datetime.now(timezone.utc))
    out: dict[str, list[dict[str, Any]]] = {"due": [], "missed": [], "upcoming": [], "held": []}
    for item in q.list_items(status=q.Status.APPROVED, limit=1000, item_type="post"):
        if item.held and item.draft.schedule_at is not None and handles(item.platform):
            out["held"].append(_view(item, now))
    for item in scheduled_items():
        when = _aware(item.draft.schedule_at)  # type: ignore[arg-type]
        if when > now:
            out["upcoming"].append(_view(item, now))
        elif now - when > max_late:
            out["missed"].append(_view(item, now))
        else:
            out["due"].append(_view(item, now))
    return out


def lock_path() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home() / "scheduler.lock"


@contextmanager
def run_lock() -> Iterator[None]:
    """Exclusive, non-blocking lock on ``POSTPILOT_HOME/scheduler.lock``.

    The OS releases it if the process dies, so a crash never leaves a stale lock behind.
    """
    q._ensure_home()
    path = lock_path()
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if os.name == "nt":  # pragma: no cover - exercised on Windows only
            import msvcrt

            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
            except OSError:
                raise SchedulerError("Another scheduler run is in progress.") from None
        else:
            import fcntl

            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SchedulerError("Another scheduler run is in progress.") from None
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode())
        yield
    finally:
        os.close(fd)


def run(
    now: datetime | None = None,
    actor: str = "scheduler",
    max_late: timedelta = DEFAULT_MAX_LATE,
    dry_run: bool = False,
) -> RunReport:
    """Publish every due item once. Raises :class:`SchedulerError` if another run holds the lock."""
    now = _aware(now or datetime.now(timezone.utc))
    report = RunReport(started_at=now, dry_run=dry_run)
    with run_lock():
        plan = due(now, max_late)
        report.upcoming = plan["upcoming"]
        report.missed = plan["missed"]
        report.held = plan["held"]
        if is_paused():
            report.paused = True
            report.upcoming = plan["upcoming"] + plan["due"]
            return report
        for view in plan["missed"]:
            if not dry_run and not _already_logged_missed(view["id"]):
                with q._connect() as conn, q._tx(conn):
                    q._audit(
                        conn,
                        view["id"],
                        "scheduler_missed",
                        actor,
                        reason=f"slot missed by {view['late_by_min']} min; reschedule or publish by hand",
                    )
        for view in plan["due"]:
            if dry_run:
                report.published.append({**view, "dry_run": True})
                continue
            try:
                item = q.publish(view["id"], actor=actor, require_approved=True, recheck_qa=True)
            except q.QueueError as exc:
                report.failed.append({**view, "error": q.scrub(str(exc), 400)})
                continue
            entry = {**view, "status": item.status.value, "url": item.url}
            if item.status is q.Status.PUBLISHED:
                report.published.append(entry)
            else:
                report.failed.append({**entry, "error": q.scrub(item.result_message or "", 400)})
    return report


def _already_logged_missed(item_id: int) -> bool:
    """``scheduler_missed`` is written once per item (and again only after a new approval)."""
    with q._connect() as conn:
        rows = conn.execute(
            "SELECT action FROM audit_log WHERE item_id = ? AND action IN ('approve', 'scheduler_missed') "
            "ORDER BY id DESC LIMIT 1",
            (item_id,),
        ).fetchall()
    return bool(rows) and rows[0]["action"] == "scheduler_missed"


# ---------------------------------------------------------------- install


def _command() -> list[str]:
    exe = shutil.which("postpilot")
    if exe:
        return [exe, "scheduler", "run"]
    return [sys.executable, "-m", "postpilot.cli", "scheduler", "run"]


def launchd_plist(interval_min: int = DEFAULT_INTERVAL_MIN) -> bytes:
    from postpilot.config import postpilot_home

    home = postpilot_home()
    logs = home / "logs"
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")}
    if os.environ.get("POSTPILOT_HOME"):
        env["POSTPILOT_HOME"] = str(home)
    data = {
        "Label": LABEL,
        "ProgramArguments": _command(),
        "StartInterval": int(interval_min) * 60,
        "RunAtLoad": False,
        "ProcessType": "Background",
        "LowPriorityIO": True,
        "StandardOutPath": str(logs / "scheduler.log"),
        "StandardErrorPath": str(logs / "scheduler.err.log"),
        "EnvironmentVariables": env,
    }
    return plistlib.dumps(data)


def cron_line(interval_min: int = DEFAULT_INTERVAL_MIN) -> str:
    from postpilot.config import postpilot_home

    home = postpilot_home()
    cmd = " ".join(shlex.quote(c) for c in _command())
    log = shlex.quote(str(home / "logs" / "scheduler.log"))
    env = f"POSTPILOT_HOME={shlex.quote(str(home))} " if os.environ.get("POSTPILOT_HOME") else ""
    return f"*/{int(interval_min)} * * * * {env}{cmd} >> {log} 2>&1"


def plist_path(user_home: Path | None = None) -> Path:
    return (user_home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def install(
    yes: bool = False,
    interval_min: int = DEFAULT_INTERVAL_MIN,
    system: str | None = None,
    user_home: Path | None = None,
) -> dict[str, Any]:
    """Set up the 5-minute background run.

    macOS: writes the launchd agent to ``~/Library/LaunchAgents`` only when ``yes`` is true
    (otherwise shows what would be written). Other systems: returns a cron line to add with
    ``crontab -e``; nothing is written.
    """
    if not 1 <= int(interval_min) <= 60:
        raise SchedulerError("interval must be 1 to 60 minutes")
    system = system or sys.platform
    if system != "darwin":
        return {
            "system": system,
            "written": None,
            "cron": cron_line(interval_min),
            "next_step": "Add this line with 'crontab -e'. PostPilot 360 does not edit your crontab.",
        }
    target = plist_path(user_home)
    content = launchd_plist(interval_min)
    if not yes:
        return {
            "system": system,
            "written": None,
            "path": str(target),
            "plist": content.decode(),
            "next_step": "Run again with --yes to write this file.",
        }
    from postpilot.config import postpilot_home

    (postpilot_home() / "logs").mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(content)
    return {
        "system": system,
        "written": str(target),
        "next_step": f"Load it with: launchctl bootstrap gui/$(id -u) {shlex.quote(str(target))}",
    }


def uninstall(yes: bool = False, user_home: Path | None = None) -> dict[str, Any]:
    """Remove the launchd agent file (macOS). Unload it first with launchctl bootout."""
    target = plist_path(user_home)
    if not target.exists():
        return {"removed": None, "path": str(target)}
    if not yes:
        return {"removed": None, "path": str(target), "next_step": "Run again with --yes to remove it."}
    target.unlink()
    return {
        "removed": str(target),
        "next_step": f"If it was loaded, run: launchctl bootout gui/$(id -u)/{LABEL}",
    }
