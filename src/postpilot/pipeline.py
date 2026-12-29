"""Content item life cycle: one idea from first spark to measured results.

States, in order::

    idea -> brief -> in_production -> qa -> pending_approval -> approved -> scheduled
         -> published -> measured

plus ``killed`` for ideas that are dropped. Work can go back for rework (``qa`` or
``pending_approval`` back to ``in_production``; ``scheduled`` back to ``approved``).
Every other move is refused with the list of moves that are allowed.

The pipeline never approves or publishes anything itself. The states that mean a person
signed off (``approved``, ``scheduled``, ``published``) can only be reached when the queue
items linked to the content item really are in that state; :func:`sync_from_queue` moves
items forward from the queue automatically. Every move is stored in an append-only table in
``queue.db`` and written to the audit log.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from postpilot import queue as q
from postpilot.errors import PostPilotError


class Stage(str, Enum):
    IDEA = "idea"
    BRIEF = "brief"
    IN_PRODUCTION = "in_production"
    QA = "qa"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    MEASURED = "measured"
    KILLED = "killed"


ORDER: list[Stage] = [s for s in Stage if s is not Stage.KILLED]

TRANSITIONS: dict[Stage, frozenset[Stage]] = {
    Stage.IDEA: frozenset({Stage.BRIEF, Stage.KILLED}),
    Stage.BRIEF: frozenset({Stage.IN_PRODUCTION, Stage.KILLED}),
    Stage.IN_PRODUCTION: frozenset({Stage.QA, Stage.KILLED}),
    Stage.QA: frozenset({Stage.PENDING_APPROVAL, Stage.IN_PRODUCTION, Stage.KILLED}),
    Stage.PENDING_APPROVAL: frozenset({Stage.APPROVED, Stage.IN_PRODUCTION, Stage.KILLED}),
    Stage.APPROVED: frozenset({Stage.SCHEDULED, Stage.PUBLISHED, Stage.IN_PRODUCTION}),
    Stage.SCHEDULED: frozenset({Stage.PUBLISHED, Stage.APPROVED}),
    Stage.PUBLISHED: frozenset({Stage.MEASURED}),
    Stage.MEASURED: frozenset(),
    Stage.KILLED: frozenset(),
}

# States that need proof from the approval queue.
_QUEUE_GATED = {Stage.APPROVED, Stage.SCHEDULED, Stage.PUBLISHED}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pipeline_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    stage TEXT NOT NULL,
    owner TEXT NOT NULL,
    brief_id TEXT,
    platforms TEXT NOT NULL,
    queue_ids TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pipeline_transitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    from_stage TEXT,
    to_stage TEXT NOT NULL,
    actor TEXT NOT NULL,
    note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS pipeline_items_stage ON pipeline_items(stage);
CREATE TRIGGER IF NOT EXISTS pipeline_tr_no_update BEFORE UPDATE ON pipeline_transitions
BEGIN SELECT RAISE(ABORT, 'pipeline_transitions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS pipeline_tr_no_delete BEFORE DELETE ON pipeline_transitions
BEGIN SELECT RAISE(ABORT, 'pipeline_transitions is append-only'); END;
"""


class PipelineError(PostPilotError, RuntimeError):
    """Raised when a move is not allowed or an item does not exist."""


class Transition(BaseModel):
    ts: datetime
    from_stage: Stage | None
    to_stage: Stage
    actor: str
    note: str = ""


class ContentItem(BaseModel):
    id: int
    title: str
    stage: Stage
    owner: str
    brief_id: str | None = None
    platforms: list[str] = Field(default_factory=list)
    queue_ids: list[int] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    @property
    def next_moves(self) -> list[str]:
        return sorted(s.value for s in TRANSITIONS[self.stage])


def _now() -> datetime:
    return datetime.now(timezone.utc)


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    with q._connect() as conn:
        conn.executescript(_SCHEMA)
        yield conn


def _row(row: sqlite3.Row) -> ContentItem:
    data = dict(row)
    data["platforms"] = json.loads(data["platforms"] or "[]")
    data["queue_ids"] = json.loads(data["queue_ids"] or "[]")
    return ContentItem.model_validate(data)


def _fetch(conn: sqlite3.Connection, item_id: int) -> ContentItem:
    row = conn.execute("SELECT * FROM pipeline_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise PipelineError(f"No content item with id {item_id}.")
    return _row(row)


def _log(
    conn: sqlite3.Connection, item_id: int, src: Stage | None, dst: Stage, actor: str, note: str
) -> None:
    clean = q.scrub(note, 500)
    conn.execute(
        "INSERT INTO pipeline_transitions (item_id, ts, from_stage, to_stage, actor, note) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (item_id, _now().isoformat(), src.value if src else None, dst.value, actor, clean),
    )
    q._audit(
        conn,
        None,
        "pipeline_transition",
        actor,
        content_item=item_id,
        from_stage=src.value if src else None,
        to_stage=dst.value,
        reason=clean,
    )


def create(
    title: str,
    owner: str,
    stage: Stage | str = Stage.IDEA,
    brief_id: str | None = None,
    platforms: list[str] | None = None,
    note: str = "",
) -> ContentItem:
    """Start tracking a content item (at ``idea`` or ``brief``)."""
    who = q._clean_name(owner, "Owner")
    start = Stage(stage)
    if start not in (Stage.IDEA, Stage.BRIEF):
        raise PipelineError("New items start at idea or brief.")
    name = (title or "").strip()
    if not name or len(name) > 200:
        raise PipelineError("Give a title of 1 to 200 characters.")
    plats = [str(p).strip().lower() for p in (platforms or []) if str(p).strip()]
    now = _now().isoformat()
    with _db() as conn, q._tx(conn):
        cur = conn.execute(
            "INSERT INTO pipeline_items (title, stage, owner, brief_id, platforms, queue_ids, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (name, start.value, who, brief_id, json.dumps(plats), "[]", now, now),
        )
        item_id = int(cur.lastrowid or 0)
        _log(conn, item_id, None, start, who, note or "created")
        return _fetch(conn, item_id)


def _queue_states(queue_ids: list[int]) -> list[q.QueueItem]:
    items = []
    for qid in queue_ids:
        try:
            items.append(q.get(qid))
        except q.QueueError:
            continue
    return items


def _queue_allows(item: ContentItem, dst: Stage) -> str | None:
    """Why the queue does not support ``dst`` yet, or None when it does."""
    linked = _queue_states(item.queue_ids)
    if not linked:
        return f"Moving to {dst.value} needs linked queue items; link them with pipeline link."
    live = [i for i in linked if i.status is not q.Status.REJECTED]
    if not live:
        return "Every linked queue item was rejected."
    if dst is Stage.PUBLISHED:
        if not any(i.status is q.Status.PUBLISHED for i in live):
            return "No linked queue item is published yet."
        return None
    ok_states = {q.Status.APPROVED, q.Status.PUBLISHING, q.Status.PUBLISHED}
    waiting = [i for i in live if i.status not in ok_states]
    if waiting:
        ids = ", ".join(f"#{i.id} ({i.status.value})" for i in waiting)
        return f"Not every linked queue item is approved by a person yet: {ids}."
    if dst is Stage.SCHEDULED and not any(i.draft.schedule_at for i in live):
        return "No linked queue item has a schedule_at time."
    return None


def transition(item_id: int, to: Stage | str, actor: str, note: str = "") -> ContentItem:
    """Move an item to ``to`` if the move is allowed (and, for sign-off states, proven by the queue)."""
    who = q._clean_name(actor, "Actor")
    dst = Stage(to)
    current = get(item_id)
    allowed = TRANSITIONS[current.stage]
    if dst not in allowed:
        moves = ", ".join(sorted(s.value for s in allowed)) or "none (final state)"
        raise PipelineError(
            f"Item #{item_id} is {current.stage.value}; it cannot move to {dst.value}. Allowed: {moves}."
        )
    if dst in _QUEUE_GATED:
        why = _queue_allows(current, dst)
        if why:
            raise PipelineError(f"Item #{item_id} cannot move to {dst.value}: {why}")
    with _db() as conn, q._tx(conn):
        fresh = _fetch(conn, item_id)
        if fresh.stage is not current.stage:
            raise PipelineError(f"Item #{item_id} changed while moving; try again.")
        conn.execute(
            "UPDATE pipeline_items SET stage = ?, updated_at = ? WHERE id = ?",
            (dst.value, _now().isoformat(), item_id),
        )
        _log(conn, item_id, current.stage, dst, who, note)
        return _fetch(conn, item_id)


def link_queue(item_id: int, queue_id: int, actor: str) -> ContentItem:
    """Link an approval-queue item (one platform draft) to a content item."""
    who = q._clean_name(actor, "Actor")
    qitem = q.get(queue_id)
    with _db() as conn, q._tx(conn):
        item = _fetch(conn, item_id)
        ids = list(dict.fromkeys([*item.queue_ids, queue_id]))
        plats = list(dict.fromkeys([*item.platforms, qitem.platform.value]))
        conn.execute(
            "UPDATE pipeline_items SET queue_ids = ?, platforms = ?, updated_at = ? WHERE id = ?",
            (json.dumps(ids), json.dumps(plats), _now().isoformat(), item_id),
        )
        q._audit(conn, queue_id, "pipeline_link", who, content_item=item_id)
        return _fetch(conn, item_id)


def get(item_id: int) -> ContentItem:
    with _db() as conn:
        return _fetch(conn, item_id)


def list_items(stage: Stage | str | None = None, limit: int = 200) -> list[ContentItem]:
    value = Stage(stage).value if stage is not None else None
    with _db() as conn:
        rows = conn.execute(
            "SELECT * FROM pipeline_items WHERE (? IS NULL OR stage = ?) ORDER BY id DESC LIMIT ?",
            (value, value, max(1, min(int(limit), 1000))),
        ).fetchall()
    return [_row(r) for r in rows]


def history(item_id: int) -> list[Transition]:
    with _db() as conn:
        _fetch(conn, item_id)
        rows = conn.execute(
            "SELECT ts, from_stage, to_stage, actor, note FROM pipeline_transitions WHERE item_id = ? "
            "ORDER BY id",
            (item_id,),
        ).fetchall()
    return [Transition.model_validate(dict(r)) for r in rows]


def _target_from_queue(item: ContentItem) -> Stage | None:
    """The furthest sign-off stage the linked queue items support, if any."""
    for dst in (Stage.PUBLISHED, Stage.SCHEDULED, Stage.APPROVED):
        if _queue_allows(item, dst) is None:
            return dst
    linked = [i for i in _queue_states(item.queue_ids) if i.status is not q.Status.REJECTED]
    if linked and any(i.status is q.Status.PENDING for i in linked):
        return Stage.PENDING_APPROVAL
    return None


def sync_from_queue(actor: str = "pipeline") -> list[ContentItem]:
    """Move items forward to match their linked queue items (never backwards). Returns moved items."""
    moved: list[ContentItem] = []
    for item in list_items(limit=1000):
        if item.stage in (Stage.KILLED, Stage.MEASURED) or not item.queue_ids:
            continue
        target = _target_from_queue(item)
        if target is None or ORDER.index(target) <= ORDER.index(item.stage):
            continue
        current = item
        path = ORDER[ORDER.index(item.stage) + 1 : ORDER.index(target) + 1]
        for step in path:
            if step is Stage.SCHEDULED and target is Stage.PUBLISHED and _queue_allows(current, step):
                continue  # published without a schedule: approved -> published directly
            if step not in TRANSITIONS[current.stage]:
                break
            try:
                current = transition(current.id, step, actor, "synced from the approval queue")
            except PipelineError:
                break
        if current.stage is not item.stage:
            moved.append(current)
    return moved


def board() -> dict[str, Any]:
    """Counts and items per stage, for the producer's board and the MCP pipeline_status tool."""
    items = list_items(limit=1000)
    by_stage: dict[str, list[dict[str, Any]]] = {s.value: [] for s in Stage}
    for i in items:
        by_stage[i.stage.value].append(
            {
                "id": i.id,
                "title": i.title,
                "owner": i.owner,
                "platforms": i.platforms,
                "queue_ids": i.queue_ids,
                "updated_at": i.updated_at.isoformat(),
                "next": i.next_moves,
            }
        )
    return {"counts": {k: len(v) for k, v in by_stage.items()}, "stages": by_stage}
