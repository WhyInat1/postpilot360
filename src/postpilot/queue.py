"""Approval queue and publish gate.

Every post goes through this module:

    submit -> pending -> approve (a named human) -> approved -> publish -> published | failed
                      -> reject -> rejected                              -> needs_check

``needs_check`` means the platform may or may not have created the post (a timeout, a
dropped connection or a 5xx on the final "create" call, or a publish that was cut off).
Nothing re-publishes it until a person has looked at the account and confirms, in a
terminal, that the post is not live.

``publish`` re-hashes the draft and its media before uploading. If anything changed
since submission it refuses, so the content that goes live is exactly the content a
person approved. Each item can be published once. Every state change is written to an
append-only audit table (protected by triggers) and mirrored to ``audit.jsonl``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from postpilot.config import PathNotAllowedError, assert_allowed, get_settings, postpilot_home
from postpilot.errors import PostPilotError
from postpilot.models import MediaInfo, Platform, PostDraft, PublishResult
from postpilot.timeutil import to_aware


class QueueError(PostPilotError, RuntimeError):
    """Raised when a queue operation is refused."""


class QABlockedError(QueueError):
    """Approval refused because the QA check found blocking issues. ``report`` has the details."""

    def __init__(self, message: str, report: Any) -> None:
        super().__init__(message)
        self.report = report


class Status(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    FAILED = "failed"
    NEEDS_CHECK = "needs_check"


class QueueItem(BaseModel):
    id: int
    platform: Platform
    status: Status
    draft: PostDraft
    fingerprint: str
    created_at: datetime
    updated_at: datetime
    submitted_by: str
    approved_by: str | None = None
    approved_at: datetime | None = None
    rejected_by: str | None = None
    rejected_at: datetime | None = None
    reason: str | None = None
    remote_id: str | None = None
    url: str | None = None
    result_message: str | None = None
    published_at: datetime | None = None
    held: bool = False

    @property
    def item_type(self) -> str:
        return self.draft.item_type

    def summary(self) -> str:
        text_lines = self.draft.text.strip().splitlines()
        label = self.draft.title or (text_lines[0] if text_lines else "")
        return f"#{self.id} [{self.platform.value}] {self.status.value}: {label[:70]}"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    status TEXT NOT NULL,
    draft_json TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    submitted_by TEXT NOT NULL,
    approved_by TEXT,
    approved_at TEXT,
    rejected_by TEXT,
    rejected_at TEXT,
    reason TEXT,
    remote_id TEXT,
    url TEXT,
    result_message TEXT,
    published_at TEXT
);
CREATE INDEX IF NOT EXISTS items_status ON items(status);
CREATE INDEX IF NOT EXISTS items_fp ON items(platform, fingerprint);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    item_id INTEGER,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail_json TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
"""

_ACTIVE = (
    Status.PENDING.value,
    Status.APPROVED.value,
    Status.PUBLISHING.value,
    Status.PUBLISHED.value,
    Status.NEEDS_CHECK.value,
)
STALE_PUBLISHING = timedelta(minutes=15)
CONFIRM_NOT_LIVE = "confirmed not live"

_SECRET_PATTERNS = [
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]+"), r"\1 ***"),
    (
        # Only known secret key names: ordinary key=value text (effect specs, URLs) stays readable.
        re.compile(
            r"(?i)\b(access_token|refresh_token|id_token|client_secret|api_key|apikey|"
            r"password|secret|token|authorization|app_secret|page_token|bearer_token)(\"?\s*[:=]\s*\"?)[^\s&\"',;]+"
        ),
        r"\1\2***",
    ),
    (re.compile(r"\b(EAA|ya29\.|AIza)[A-Za-z0-9._-]{10,}"), "***"),
    (re.compile(r"\b[A-Za-z0-9_\-]{48,}\b"), "***"),
]


def scrub(text: str | None, limit: int = 2000) -> str:
    """Mask known secrets (via postpilot.secrets) and anything token-shaped, then cap the length."""
    if not text:
        return ""
    out = str(text)
    try:
        from postpilot.secrets import redact
    except ImportError:
        pass
    else:
        out = redact(out)
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out[:limit]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def db_path() -> Path:
    return postpilot_home() / "queue.db"


def audit_jsonl_path() -> Path:
    return postpilot_home() / "audit.jsonl"


def _ensure_home() -> Path:
    home = postpilot_home()
    home.mkdir(parents=True, exist_ok=True)
    try:
        home.chmod(0o700)
    except OSError:  # pragma: no cover
        pass
    return home


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    _ensure_home()
    path = db_path()
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
        os.close(fd)
    conn = sqlite3.connect(path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(_SCHEMA)
        _migrate(conn)
        yield conn
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced after 0.1.0 to an existing queue database."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(items)")}
    if "held" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN held INTEGER NOT NULL DEFAULT 0")


@contextmanager
def _tx(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def _clean_name(name: str, what: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned:
        raise QueueError(f"{what} name is required.")
    if len(cleaned) > 100 or any(ord(c) < 32 for c in cleaned):
        raise QueueError(f"{what} name must be under 100 printable characters.")
    return cleaned


def _audit(conn: sqlite3.Connection, item_id: int | None, action: str, actor: str, **detail: Any) -> None:
    """Append one audit record. Callers pass only non-secret fields; free text is scrubbed."""
    ts = _now().isoformat()
    safe = {k: (scrub(v) if isinstance(v, str) and k in {"message", "reason", "error"} else v)
            for k, v in detail.items()}
    payload = json.dumps(safe, default=str, sort_keys=True)
    conn.execute(
        "INSERT INTO audit_log (ts, item_id, action, actor, detail_json) VALUES (?, ?, ?, ?, ?)",
        (ts, item_id, action, actor, payload),
    )
    line = json.dumps(
        {"ts": ts, "item_id": item_id, "action": action, "actor": actor, "detail": safe},
        default=str,
        sort_keys=True,
    )
    path = audit_jsonl_path()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _row_to_item(row: sqlite3.Row) -> QueueItem:
    data = dict(row)
    data["draft"] = PostDraft.model_validate_json(data.pop("draft_json"))
    data["held"] = bool(data.get("held") or 0)
    return QueueItem.model_validate(data)


def _fetch(conn: sqlite3.Connection, item_id: int) -> QueueItem:
    row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise QueueError(f"No queue item with id {item_id}.")
    return _row_to_item(row)


def _check_paths(draft: PostDraft) -> PostDraft:
    """Resolve media and thumbnail paths and make sure they are inside allowed folders."""
    settings = get_settings()
    updates: dict[str, Path] = {}
    for field in ("media_path", "thumbnail_path"):
        value = getattr(draft, field)
        if value is not None:
            try:
                updates[field] = assert_allowed(value, settings)
            except (PathNotAllowedError, FileNotFoundError) as exc:
                raise QueueError(str(exc)) from exc
    return draft.model_copy(update=updates) if updates else draft


def submit(draft: PostDraft, submitted_by: str = "cli", allow_duplicate: bool = False) -> QueueItem:
    """Store a draft as ``pending`` with its fingerprint.

    When ``auto_approve`` is on for the platform the item is approved straight away and
    the audit log records that no human looked at it.
    """
    actor = _clean_name(submitted_by, "Submitter")
    draft = _check_paths(draft)
    fp = draft.fingerprint()
    now = _now().isoformat()
    auto = get_settings().is_auto_approve(draft.platform) and draft.item_type != "reply"
    with _connect() as conn, _tx(conn):
        if not allow_duplicate:
            dup = conn.execute(
                "SELECT id, status FROM items WHERE platform = ? AND fingerprint = ? "
                "AND status IN (?, ?, ?, ?, ?)",
                (draft.platform.value, fp, *_ACTIVE),
            ).fetchone()
            if dup is not None:
                raise QueueError(
                    f"The same content is already queued for {draft.platform.value} as #{dup['id']} "
                    f"({dup['status']}). Pass allow_duplicate to queue it again."
                )
        status = Status.APPROVED if auto else Status.PENDING
        cur = conn.execute(
            "INSERT INTO items (platform, status, draft_json, fingerprint, created_at, updated_at, "
            "submitted_by, approved_by, approved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                draft.platform.value,
                status.value,
                draft.model_dump_json(),
                fp,
                now,
                now,
                actor,
                "auto_approve (config)" if auto else None,
                now if auto else None,
            ),
        )
        item_id = int(cur.lastrowid or 0)
        _audit(conn, item_id, "submit", actor, platform=draft.platform.value, fingerprint=fp)
        if auto:
            _audit(conn, item_id, "auto_approve", "config", platform=draft.platform.value, fingerprint=fp)
        return _fetch(conn, item_id)


def run_qa(draft: PostDraft) -> Any:
    """QA report for a draft (see ``postpilot.qa.checklist``)."""
    from postpilot.qa.checklist import qa_check

    return qa_check(draft, get_settings())


def _global_bad_codes(conn: sqlite3.Connection, window: timedelta = timedelta(hours=24)) -> int:
    """Wrong MCP approval codes for any item in the last 24 h, since the last terminal unlock."""
    since = (_now() - window).isoformat()
    last = conn.execute(
        "SELECT COALESCE(MAX(id), 0) FROM audit_log WHERE action = 'approval_codes_unlocked'"
    ).fetchone()[0]
    rows = conn.execute(
        "SELECT detail_json FROM audit_log WHERE action = 'approve_refused' AND ts >= ? AND id > ?",
        (since, last),
    ).fetchall()
    return sum(1 for r in rows if json.loads(r["detail_json"]).get("reason") == "bad approval code")


def unlock_approval_codes(actor: str) -> None:
    """Called by ``postpilot queue code`` (a person at a terminal): resets the global wrong-code lock."""
    who = _clean_name(actor, "Actor")
    with _connect() as conn, _tx(conn):
        _audit(conn, None, "approval_codes_unlocked", who)


def _bad_codes(conn: sqlite3.Connection, item_id: int, fingerprint: str) -> int:
    rows = conn.execute(
        "SELECT detail_json FROM audit_log WHERE item_id = ? AND action = 'approve_refused'",
        (item_id,),
    ).fetchall()
    count = 0
    for r in rows:
        detail = json.loads(r["detail_json"])
        if detail.get("reason") == "bad approval code" and detail.get("fingerprint") == fingerprint:
            count += 1
    return count


def approve(
    item_id: int,
    approver: str,
    channel: str = "cli",
    override_reason: str | None = None,
    *,
    code: str | None = None,
    confirmed_not_live: bool = False,
) -> QueueItem:
    """Mark a pending, failed or needs-check item approved by a named person.

    The QA check runs first. Blocking issues refuse the approval unless ``override_reason``
    is given; the override, the reason and the issues it skipped go to the audit log.

    ``channel="mcp"`` needs ``mcp_can_approve = true`` and the 6-digit ``code`` that
    ``postpilot queue code <id>`` prints in a terminal; the approver is recorded as
    ``mcp (claimed: <name>)`` because nothing proves who typed the name. Five wrong codes
    lock MCP approval for that item. An item in ``needs_check`` can only be re-approved from
    the CLI with ``confirmed_not_live`` (a person checked the account and the post is not there).
    """
    from postpilot import approval

    who = _clean_name(approver, "Approver")
    if channel == "mcp":
        who = _clean_name(f"mcp (claimed: {who})"[:100], "Approver")
    reason = (override_reason or "").strip()
    if override_reason is not None and not reason:
        raise QueueError("An override needs a reason.")
    if len(reason) > 500:
        raise QueueError("Keep the override reason under 500 characters.")
    if channel == "mcp" and reason:
        raise QueueError("QA overrides are only possible in a terminal.")
    current_item = get(item_id)
    report = run_qa(current_item.draft)
    blocking = [scrub(i.message, 300) for i in report.blocking]
    refusal: tuple[str, dict[str, Any], QueueError] | None = None
    with _connect() as conn, _tx(conn):
        item = _fetch(conn, item_id)
        allowed = (Status.PENDING, Status.FAILED, Status.NEEDS_CHECK)
        if item.status in (Status.PUBLISHED, Status.PUBLISHING):
            raise QueueError(f"Item #{item_id} is already {item.status.value}; there is nothing to approve.")
        if item.status not in allowed:
            raise QueueError(
                f"Item #{item_id} is {item.status.value}; only pending, failed or needs_check items can be "
                "approved."
            )
        if channel == "mcp":
            if not get_settings().mcp_can_approve:
                refusal = (
                    "mcp approval disabled",
                    {},
                    QueueError(
                        "Approval over MCP is turned off (mcp_can_approve = false). Approve in a terminal "
                        f"with: postpilot queue approve {item_id}"
                    ),
                )
            elif _global_bad_codes(conn) >= approval.MAX_BAD_CODES_GLOBAL:
                refusal = (
                    "approval codes locked",
                    {},
                    QueueError(
                        "MCP approval is locked after too many wrong approval codes in 24 hours. The user "
                        "must run 'postpilot queue code <id>' in their own terminal to unlock it, or approve "
                        f"there with: postpilot queue approve {item_id}"
                    ),
                )
            elif _bad_codes(conn, item_id, item.fingerprint) >= approval.MAX_BAD_CODES:
                refusal = (
                    "approval code locked",
                    {},
                    QueueError(
                        f"Too many wrong approval codes for #{item_id}. Approve it in a terminal with: "
                        f"postpilot queue approve {item_id}"
                    ),
                )
            elif not approval.code_matches(item_id, item.fingerprint, code):
                refusal = (
                    "bad approval code",
                    {"fingerprint": item.fingerprint},
                    QueueError(
                        f"Approving #{item_id} over MCP needs the 6-digit code from 'postpilot queue code "
                        f"{item_id}', which the user runs in their own terminal. The code given is missing "
                        "or wrong."
                    ),
                )
        if refusal is None and item.status is Status.NEEDS_CHECK and (
            channel != "cli" or not confirmed_not_live
        ):
            refusal = (
                "needs_check not confirmed",
                {},
                QueueError(
                    f"Item #{item_id} may already be live on {item.platform.value}. Check the account, then "
                    f"re-approve it in a terminal (postpilot queue approve {item_id}) and type "
                    f"'{CONFIRM_NOT_LIVE}'."
                ),
            )
        if refusal is not None:
            pass
        elif item.draft.fingerprint() != item.fingerprint:
            refusal = (
                "content changed since submission",
                {},
                QueueError(
                    f"Item #{item_id} changed since it was submitted (media or text differ). Submit it again."
                ),
            )
        elif blocking and not reason:
            refusal = (
                "QA blocked",
                {"qa_blocking": blocking},
                QABlockedError(
                    f"Item #{item_id} has {len(blocking)} blocking QA issue(s): " + "; ".join(blocking)
                    + ". Fix the draft and submit it again, or approve with an override reason.",
                    report,
                ),
            )
        else:
            if item.status is Status.NEEDS_CHECK:
                _audit(conn, item_id, "needs_check_cleared", who, channel=channel,
                       reason=CONFIRM_NOT_LIVE)
            if blocking:
                _audit(
                    conn, item_id, "qa_override", who, channel=channel, reason=reason, qa_blocking=blocking
                )
            now = _now().isoformat()
            conn.execute(
                "UPDATE items SET status = ?, approved_by = ?, approved_at = ?, updated_at = ?, "
                "reason = NULL WHERE id = ?",
                (Status.APPROVED.value, who, now, now, item_id),
            )
            _audit(conn, item_id, "approve", who, channel=channel, fingerprint=item.fingerprint,
                   qa="override" if blocking else ("pass" if report.ok else "blocked"),
                   qa_warnings=len(report.warnings))
            return _fetch(conn, item_id)
        # Written in the same BEGIN IMMEDIATE transaction as the checks above, so the wrong-code
        # counters cannot be raced by parallel calls.
        why, extra, error = refusal
        _audit(conn, item_id, "approve_refused", who, channel=channel, reason=why, **extra)
    raise error


def set_hold(item_id: int, actor: str, held: bool = True, reason: str = "") -> QueueItem:
    """Put an item on hold (nothing publishes it, the scheduler skips it) or release it."""
    who = _clean_name(actor, "Actor")
    with _connect() as conn, _tx(conn):
        item = _fetch(conn, item_id)
        if item.status in (Status.PUBLISHED, Status.REJECTED, Status.PUBLISHING):
            raise QueueError(f"Item #{item_id} is {item.status.value}; there is nothing to hold.")
        conn.execute(
            "UPDATE items SET held = ?, updated_at = ? WHERE id = ?",
            (1 if held else 0, _now().isoformat(), item_id),
        )
        _audit(conn, item_id, "hold" if held else "unhold", who, reason=reason)
        return _fetch(conn, item_id)


def recover(item_id: int, actor: str, older_than: timedelta = STALE_PUBLISHING) -> QueueItem:
    """Move an item stuck in ``publishing`` (a crash or a killed process) to ``needs_check``.

    Only items whose last update is older than ``older_than`` (15 minutes) are moved, so a
    publish that is still uploading is left alone. The platform may or may not have the post;
    a person checks before anything re-publishes it.
    """
    who = _clean_name(actor, "Actor")
    with _connect() as conn, _tx(conn):
        item = _fetch(conn, item_id)
        if item.status is not Status.PUBLISHING:
            raise QueueError(f"Item #{item_id} is {item.status.value}, not publishing; nothing to recover.")
        updated = item.updated_at if item.updated_at.tzinfo else item.updated_at.replace(tzinfo=timezone.utc)
        age = _now() - updated
        if age < older_than:
            minutes = int(older_than.total_seconds() // 60)
            raise QueueError(
                f"Item #{item_id} started publishing {int(age.total_seconds() // 60)} min ago; wait until it "
                f"is {minutes} min old in case the upload is still running."
            )
        message = (
            "Publishing was interrupted. The post may or may not be live: check the account before "
            "re-approving."
        )
        conn.execute(
            "UPDATE items SET status = ?, result_message = ?, updated_at = ? WHERE id = ? AND status = ?",
            (Status.NEEDS_CHECK.value, message, _now().isoformat(), item_id, Status.PUBLISHING.value),
        )
        _audit(conn, item_id, "publish_interrupted", who, reason="recovered stale publishing state",
               age_min=round(age.total_seconds() / 60, 1))
        return _fetch(conn, item_id)


def reject(item_id: int, rejected_by: str, reason: str = "", channel: str = "cli") -> QueueItem:
    """Reject an item that has not been published."""
    who = _clean_name(rejected_by, "Reviewer")
    with _connect() as conn, _tx(conn):
        item = _fetch(conn, item_id)
        if item.status in (Status.PUBLISHED, Status.PUBLISHING, Status.REJECTED):
            raise QueueError(f"Item #{item_id} is {item.status.value} and cannot be rejected.")
        if item.status is Status.NEEDS_CHECK:
            _audit(conn, item_id, "needs_check_rejected", who, channel=channel,
                   reason="rejected while the post may be live; check the account")
        now = _now().isoformat()
        conn.execute(
            "UPDATE items SET status = ?, rejected_by = ?, rejected_at = ?, reason = ?, updated_at = ? "
            "WHERE id = ?",
            (Status.REJECTED.value, who, now, scrub(reason, 500), now, item_id),
        )
        _audit(conn, item_id, "reject", who, channel=channel, reason=reason)
        return _fetch(conn, item_id)


def list_items(
    status: Status | str | None = None,
    platform: Platform | str | None = None,
    limit: int = 100,
    item_type: str | None = None,
) -> list[QueueItem]:
    """Newest first, optionally filtered by status, platform and item type (post or reply)."""
    status_value = Status(status).value if status is not None else None
    platform_value = Platform(platform).value if platform is not None else None
    capped = max(1, min(int(limit), 1000))
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM items WHERE (? IS NULL OR status = ?) AND (? IS NULL OR platform = ?) "
            "ORDER BY id DESC LIMIT ?",
            (status_value, status_value, platform_value, platform_value, capped),
        ).fetchall()
    items = [_row_to_item(r) for r in rows]
    if item_type is not None:
        items = [i for i in items if i.item_type == item_type]
    return items


def get(item_id: int) -> QueueItem:
    with _connect() as conn:
        return _fetch(conn, item_id)


def audit_log(item_id: int | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """Audit records, oldest first."""
    with _connect() as conn:
        if item_id is None:
            rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM audit_log WHERE item_id = ? ORDER BY id DESC LIMIT ?", (item_id, limit)
            ).fetchall()
    out = []
    for r in reversed(rows):
        rec = dict(r)
        rec["detail"] = json.loads(rec.pop("detail_json"))
        out.append(rec)
    return out


def _probe(draft: PostDraft) -> MediaInfo | None:
    if draft.media_path is None:
        return None
    from postpilot.media.probe import probe

    media = Path(draft.media_path)
    return probe(media, allowed_dirs=[media.parent])


def _get_publisher(platform: Platform) -> Any:
    from postpilot.platforms.registry import get_publisher

    return get_publisher(platform)


def _get_reply_publisher(platform: Platform) -> Any:
    from postpilot.community.comments import ReplyPublisher

    return ReplyPublisher(platform)


def _rights_problems(draft: PostDraft) -> list[str]:
    if not draft.rights_ids:
        return []
    from postpilot.rights.ledger import check_rights

    return check_rights(draft.rights_ids, draft.platform)


def _finish(conn: sqlite3.Connection, item_id: int, actor: str, result: PublishResult) -> None:
    now = _now().isoformat()
    if result.ok:
        status = Status.PUBLISHED
    elif result.ambiguous:
        status = Status.NEEDS_CHECK
    else:
        status = Status.FAILED
    conn.execute(
        "UPDATE items SET status = ?, remote_id = ?, url = ?, result_message = ?, published_at = ?, "
        "updated_at = ? WHERE id = ?",
        (
            status.value,
            result.remote_id,
            result.url,
            scrub(result.message, 1000),
            result.published_at.isoformat() if result.ok else None,
            now,
            item_id,
        ),
    )
    _audit(
        conn,
        item_id,
        "published" if result.ok else ("needs_check" if result.ambiguous else "publish_failed"),
        actor,
        platform=result.platform.value,
        remote_id=result.remote_id,
        url=result.url,
        message=result.message,
    )


def _fail(item_id: int, actor: str, platform: Platform, message: str) -> None:
    result = PublishResult(platform=platform, ok=False, message=scrub(message, 1000))
    with _connect() as conn, _tx(conn):
        _finish(conn, item_id, actor, result)


def qa_overridden(item_id: int) -> bool:
    """True when the item's latest approval skipped blocking QA issues with a recorded reason."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT action FROM audit_log WHERE item_id = ? AND action IN ('approve', 'qa_override') "
            "ORDER BY id DESC LIMIT 2",
            (item_id,),
        ).fetchall()
    actions = [r["action"] for r in rows]
    return len(actions) == 2 and actions == ["approve", "qa_override"]


def _record_media(item: QueueItem, draft: PostDraft, result: PublishResult) -> None:
    """Remember the published file's hashes for later duplicate checks (best effort)."""
    if not result.ok or draft.media_path is None or item.item_type == "reply":
        return
    try:
        from postpilot.qa.media_check import record_published

        record_published(item.id, item.platform, Path(draft.media_path), result.remote_id)
    except Exception as exc:  # noqa: BLE001 - the post is live; a hash failure must not undo that
        with _connect() as conn, _tx(conn):
            _audit(conn, item.id, "media_hash_failed", "system", error=f"{type(exc).__name__}: {exc}")


# Platforms whose APIs cannot schedule: postpilot.scheduler publishes them at schedule_at.
SCHEDULED_BY_POSTPILOT = frozenset({Platform.INSTAGRAM, Platform.LINKEDIN, Platform.X})


def publish(
    item_id: int,
    actor: str = "cli",
    require_approved: bool = False,
    recheck_qa: bool = False,
    allow_early: bool = False,
) -> QueueItem:
    """Publish one item through its platform's Publisher.

    Refuses when the item is not approved (unless auto_approve is on for its platform
    and ``require_approved`` is false), when it was already published or is being
    published, or when its fingerprint no longer matches.

    ``recheck_qa`` runs the QA checklist again right before publishing (the scheduler uses
    it, because time passes between approval and the slot: a duplicate may have gone live
    or a rights record may have expired). Blocking issues refuse the publish unless the
    approval was a recorded QA override.

    Instagram, LinkedIn and X items with a future ``schedule_at`` are refused (the
    scheduler publishes them at their slot) unless ``allow_early`` is set.
    """
    who = _clean_name(actor, "Actor")
    settings = get_settings()

    def refuse(why: str, message: str) -> QueueError:
        with _connect() as conn2, _tx(conn2):
            _audit(conn2, item_id, "publish_refused", who, reason=why)
        return QueueError(message)

    pre = get(item_id)
    when = pre.draft.schedule_at
    if when is not None and pre.platform in SCHEDULED_BY_POSTPILOT and not allow_early:
        aware = to_aware(when)
        if aware > _now():
            raise refuse(
                "before its scheduled time",
                f"Item #{item_id} is scheduled for {aware.isoformat()}. 'postpilot scheduler run' publishes "
                "it then; publish it early only on purpose (CLI: --now).",
            )
    if recheck_qa:
        if pre.status is Status.APPROVED:
            report = run_qa(pre.draft)
            if report.blocking and not qa_overridden(item_id):
                issues = "; ".join(scrub(i.message, 200) for i in report.blocking)
                raise refuse("QA blocked at publish", f"Item #{item_id} was not published: {issues}")

    with _connect() as conn, _tx(conn):
        item = _fetch(conn, item_id)
        refusal: tuple[str, str] | None = None
        if item.status in (Status.PUBLISHED, Status.PUBLISHING):
            refusal = (
                f"already {item.status.value}",
                f"Item #{item_id} is already {item.status.value}; it will not be published twice.",
            )
        allowed = {Status.APPROVED}
        auto = (
            settings.is_auto_approve(item.platform) and not require_approved and item.item_type != "reply"
        )
        if auto:
            allowed.add(Status.PENDING)
        if refusal is None and item.status is Status.NEEDS_CHECK:
            refusal = (
                "needs_check",
                f"Item #{item_id} may already be live on {item.platform.value}. Check the account; if it is "
                f"not there, re-approve it in a terminal (postpilot queue approve {item_id}).",
            )
        if refusal is None and item.status not in allowed:
            refusal = (
                f"status {item.status.value}",
                f"Item #{item_id} is {item.status.value}. It must be approved by a person before publishing.",
            )
        if refusal is None and item.held:
            refusal = (
                "on hold",
                f"Item #{item_id} is on hold. Release it with: postpilot queue unhold {item_id}",
            )
        if refusal is None:
            cur = conn.execute(
                "UPDATE items SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
                (Status.PUBLISHING.value, _now().isoformat(), item_id, item.status.value),
            )
            if cur.rowcount != 1:
                raise QueueError(f"Item #{item_id} changed state while publishing started; try again.")
            if item.status is Status.PENDING:
                _audit(conn, item_id, "auto_approve", "config", platform=item.platform.value)
            _audit(
                conn, item_id, "publish_start", who,
                platform=item.platform.value, fingerprint=item.fingerprint,
            )
    if refusal is not None:
        raise refuse(*refusal)

    draft = item.draft
    try:
        draft = _check_paths(draft)
    except QueueError as exc:
        _fail(item_id, who, item.platform, f"Refused: {exc}")
        raise
    try:
        staged, staged_files = _stage(item_id, draft)
    except QueueError as exc:
        _fail(item_id, who, item.platform, f"Refused: {exc}")
        raise
    try:
        return _publish_staged(item, who, staged, staged_files)
    finally:
        _unstage(item_id)


def publishing_root() -> Path:
    """Private folder holding the copies of media that are being uploaded."""
    return postpilot_home() / "publishing"


def _copy_private(src: Path, dest: Path) -> None:
    """Copy ``src`` to ``dest`` without following a symlink at either end; dest is 0600."""
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    in_fd = os.open(src, os.O_RDONLY | nofollow | getattr(os, "O_BINARY", 0))
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow | getattr(os, "O_BINARY", 0)
        out_fd = os.open(dest, flags, 0o600)
        with os.fdopen(in_fd, "rb", closefd=False) as fin, os.fdopen(out_fd, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1 << 20)
    finally:
        os.close(in_fd)


def _stage(item_id: int, draft: PostDraft) -> tuple[PostDraft, tuple[Path | None, Path | None]]:
    """Copy media and thumbnail into ``POSTPILOT_HOME/publishing/<id>/`` and point a draft at them.

    The upload reads only these private copies, and the fingerprint is checked against the
    copies, so a file swapped in the media folder after the check cannot reach the platform.
    """
    files: list[Path | None] = [None, None]
    if draft.media_path is None and draft.thumbnail_path is None:
        return draft, (None, None)
    root = publishing_root()
    _ensure_home()
    _private_dir(root, create=True)
    target = root / str(int(item_id))
    if target.exists() or target.is_symlink():
        _unstage(item_id)
    _private_dir(target, create=True)
    updates: dict[str, Path] = {}
    for index, (field, sub) in enumerate((("media_path", "media"), ("thumbnail_path", "thumb"))):
        value = getattr(draft, field)
        if value is None:
            continue
        src = Path(value)
        folder = target / sub
        _private_dir(folder, create=True)
        dest = folder / src.name
        try:
            _copy_private(src, dest)
        except OSError as exc:
            raise QueueError(f"Could not copy {src.name} for upload: {exc.strerror or exc}") from None
        files[index] = dest
        updates[field] = dest
    return draft.model_copy(update=updates), (files[0], files[1])


def _private_dir(path: Path, create: bool = False) -> None:
    """Require ``path`` to be a real directory owned by this user (never a symlink); create it 0700.

    Checked with lstat and opened with O_DIRECTORY|O_NOFOLLOW, so a symlink planted in
    POSTPILOT_HOME cannot redirect the private upload copies somewhere else.
    """
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        if not create:
            raise QueueError(f"{path} does not exist.") from None
        os.mkdir(path, 0o700)
        info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode):
        raise QueueError(f"Refusing to use {path}: it is a symbolic link.")
    if not stat.S_ISDIR(info.st_mode):
        raise QueueError(f"Refusing to use {path}: it is not a folder.")
    getuid = getattr(os, "getuid", None)
    if getuid is not None and info.st_uid != getuid():
        raise QueueError(f"Refusing to use {path}: it belongs to another user.")
    flags = getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | os.O_RDONLY
    if getattr(os, "O_DIRECTORY", 0):
        fd = os.open(path, flags)
        try:
            os.fchmod(fd, 0o700)
        finally:
            os.close(fd)


def _unstage(item_id: int) -> None:
    target = publishing_root() / str(int(item_id))
    if target.is_symlink():
        target.unlink()
    elif target.exists():
        shutil.rmtree(target, ignore_errors=True)


def _publish_staged(
    item: QueueItem, who: str, draft: PostDraft, files: tuple[Path | None, Path | None]
) -> QueueItem:
    item_id = item.id
    original = item.draft
    if original.fingerprint(files=files) != item.fingerprint:
        _fail(item_id, who, item.platform, "Refused: content changed after approval (fingerprint mismatch).")
        raise QueueError(f"Item #{item_id} changed after approval. Nothing was published. Submit it again.")

    rights = _rights_problems(draft)
    if rights:
        joined = "; ".join(rights)
        _fail(item_id, who, item.platform, f"Refused: rights check failed: {joined}")
        raise QueueError(f"Item #{item_id} was not published: {scrub(joined, 500)}")

    try:
        if item.item_type == "reply":
            publisher = _get_reply_publisher(item.platform)
        else:
            publisher = _get_publisher(item.platform)
    except ImportError as exc:
        _fail(item_id, who, item.platform, f"No publisher available: {exc}")
        raise QueueError(f"No publisher is installed for {item.platform.value}.") from exc

    try:
        problems = publisher.validate(draft, _probe(draft))
    except Exception as exc:
        _fail(item_id, who, item.platform, f"Validation error: {exc}")
        raise QueueError(f"Validation failed for #{item_id}: {scrub(str(exc), 300)}") from exc
    if problems:
        joined = "; ".join(problems)
        _fail(item_id, who, item.platform, f"Validation: {joined}")
        raise QueueError(f"Item #{item_id} did not pass {item.platform.value} checks: {scrub(joined, 500)}")

    try:
        result = publisher.publish(draft)
    except Exception as exc:
        # Publishers return a PublishResult for every failure they understand. Anything that
        # escapes happened mid-publish, so the post may or may not exist: a person checks.
        result = PublishResult(
            platform=item.platform, ok=False, ambiguous=True, message=f"{type(exc).__name__}: {exc}"
        )
    except BaseException:
        _interrupted(item_id, who, item.platform)
        raise

    with _connect() as conn, _tx(conn):
        _finish(conn, item_id, who, result)
        done = _fetch(conn, item_id)
    _record_media(item, draft, result)
    return done


def _interrupted(item_id: int, actor: str, platform: Platform) -> None:
    """Record a publish cut off by Ctrl-C or shutdown; the post may or may not be live."""
    message = "Publishing was interrupted. The post may or may not be live: check the account."
    with _connect() as conn, _tx(conn):
        conn.execute(
            "UPDATE items SET status = ?, result_message = ?, updated_at = ? WHERE id = ? AND status = ?",
            (Status.NEEDS_CHECK.value, message, _now().isoformat(), item_id, Status.PUBLISHING.value),
        )
        _audit(conn, item_id, "publish_interrupted", actor, platform=platform.value, reason=message)
