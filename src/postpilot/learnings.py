"""Learnings: what worked and what did not, with dates and evidence, in POSTPILOT_HOME/learnings.yaml.

The analytics lead (and the head of social, on Fridays) adds rules backed by numbers; the
content strategist and every other agent read the rules that apply to them before they
start work. A rule without evidence is refused.

Each entry::

    - id: L-2027-01-03
      rule: Kinetic reveal in the first second beats a logo-first intro on Reels
      outcome: worked            # worked | did_not_work | mixed
      status: keep               # keep | test | drop
      evidence: avg watch time 6.1 s vs 3.4 s, n=8 vs 7, weeks 1-2
      evidence_links: [https://www.instagram.com/reel/...]
      applies_to: [shortform-lead, video-editor, copy-chief]
      platforms: [instagram]
      added_on: 2027-01-03
      added_by: analytics-lead
      review_on: 2027-02-01

The file stays hand-editable YAML; it is written atomically with mode 0600.
"""

from __future__ import annotations

import os
import re
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from postpilot.errors import PostPilotError

Outcome = Literal["worked", "did_not_work", "mixed"]
Status = Literal["keep", "test", "drop"]

CREW = frozenset(
    {
        "head-of-social",
        "content-strategist",
        "trend-research-analyst",
        "youtube-lead",
        "shortform-lead",
        "linkedin-x-lead",
        "creative-director",
        "copy-chief",
        "visual-designer",
        "video-editor",
        "vfx-3d-artist",
        "meme-producer",
        "voice-producer",
        "producer",
        "publishing-manager",
        "community-manager",
        "analytics-lead",
        "growth-lead",
        "brand-guardian",
        "qa-editor",
        "search-seo-specialist",
        "paid-social-planner",
        "partnerships-manager",
        "social-listening-analyst",
        "localization-editor",
        "executive-voice-writer",
        "event-coverage-producer",
        "photo-editor",
    }
)
PLATFORMS = frozenset({"youtube", "instagram", "facebook", "linkedin", "x"})
DEFAULT_REVIEW_DAYS = 28
_LINK = re.compile(r"^https?://\S+$", re.IGNORECASE)


class LearningsError(PostPilotError, ValueError):
    """Raised for invalid entries or an unreadable learnings file."""


class Learning(BaseModel):
    id: str
    rule: str = Field(min_length=5, max_length=300)
    outcome: Outcome
    status: Status = "keep"
    evidence: str = Field(min_length=10, max_length=1000)
    evidence_links: list[str] = Field(default_factory=list)
    applies_to: list[str] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=list)
    added_on: date
    added_by: str = Field(min_length=1, max_length=100)
    review_on: date | None = None

    @model_validator(mode="before")
    @classmethod
    def _older_entries(cls, data: Any) -> Any:
        """Accept entries written in the earlier crew format (no outcome, added_on or added_by)."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if "outcome" not in data:
            data["outcome"] = {"keep": "worked", "drop": "did_not_work"}.get(str(data.get("status")), "mixed")
        if "added_on" not in data:
            m = re.match(r"L-(\d{4}-\d{2}-\d{2})", str(data.get("id", "")))
            data["added_on"] = m.group(1) if m else date.today().isoformat()
        data.setdefault("added_by", "unknown")
        return data

    @field_validator("evidence_links")
    @classmethod
    def _links(cls, value: list[str]) -> list[str]:
        for link in value:
            if not _LINK.match(link.strip()):
                raise ValueError(f"evidence links must be http(s) URLs, not {link[:60]!r}")
        return [v.strip() for v in value]

    @field_validator("applies_to")
    @classmethod
    def _crew(cls, value: list[str]) -> list[str]:
        cleaned = [v.strip().lower() for v in value if v.strip()]
        unknown = sorted(set(cleaned) - CREW)
        if unknown:
            raise ValueError(f"unknown crew ids: {', '.join(unknown)}")
        return cleaned

    @field_validator("platforms")
    @classmethod
    def _platforms(cls, value: list[str]) -> list[str]:
        cleaned = [v.strip().lower() for v in value if v.strip()]
        unknown = sorted(set(cleaned) - PLATFORMS)
        if unknown:
            raise ValueError(f"unknown platforms: {', '.join(unknown)}")
        return cleaned

    @property
    def due_for_review(self) -> bool:
        return self.review_on is not None and self.review_on <= date.today()


def learnings_path() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home() / "learnings.yaml"


def load(path: Path | None = None) -> list[Learning]:
    """Every entry in the file (an empty list when there is no file yet)."""
    import yaml

    path = path or learnings_path()
    if not path.is_file():
        return []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError) as exc:
        raise LearningsError(f"Could not read {path.name}: {exc}") from None
    if isinstance(raw, dict):
        raw = raw.get("learnings") or []
    if not isinstance(raw, list):
        raise LearningsError(f"{path.name} must hold a list of learnings.")
    out: list[Learning] = []
    for n, entry in enumerate(raw, start=1):
        try:
            out.append(Learning.model_validate(entry))
        except ValidationError as exc:
            raise LearningsError(f"{path.name}, entry {n}: {_first_error(exc)}") from None
    return out


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    where = ".".join(str(p) for p in err.get("loc", ()))
    return f"{where}: {err.get('msg', 'invalid')}" if where else str(err.get("msg", "invalid"))


def _save(entries: list[Learning], path: Path) -> None:
    import yaml

    path.parent.mkdir(parents=True, exist_ok=True)
    data = [e.model_dump(mode="json", exclude_none=True) for e in entries]
    header = (
        "# PostPilot 360 learnings: what worked and what did not, with evidence.\n"
        "# Written by the analytics lead; read by every agent before it starts work.\n"
    )
    text = header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)
    fd, tmp = tempfile.mkstemp(prefix=".learnings-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _new_id(entries: list[Learning], on: date) -> str:
    base = f"L-{on.isoformat()}"
    taken = {e.id for e in entries}
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


MAX_RULE_CHARS = 300
MAX_EVIDENCE_CHARS = 1000


def _sanitise(text: str, limit: int) -> str:
    """Strip hidden characters and markup-like tags, collapse spaces and cap the length."""
    import re

    from postpilot.textsafe import strip_hidden

    cleaned = re.sub(r"<[^>]{0,200}>", "", strip_hidden(text or ""))
    cleaned = cleaned.replace("<", "(").replace(">", ")")
    return " ".join(cleaned.split())[:limit]


def add(
    rule: str,
    outcome: str,
    evidence: str,
    added_by: str,
    evidence_links: list[str] | None = None,
    applies_to: list[str] | None = None,
    platforms: list[str] | None = None,
    status: str = "keep",
    review_on: date | str | None = None,
    on: date | None = None,
    path: Path | None = None,
) -> Learning:
    """Add one learning. Refuses entries without evidence, unknown crew ids or bad links."""
    path = path or learnings_path()
    entries = load(path)
    today = on or date.today()
    # Learnings are read back by every agent before it plans, so they are cleaned like any other
    # text that may have come from outside: no hidden characters, no tags, bounded length.
    rule = _sanitise(rule, MAX_RULE_CHARS)
    evidence = _sanitise(evidence, MAX_EVIDENCE_CHARS)
    added_by = _sanitise(added_by, 60)
    applies_to = [_sanitise(a, 40) for a in (applies_to or [])]
    review = date.fromisoformat(review_on) if isinstance(review_on, str) else review_on
    if review is None and status != "drop":
        review = today + timedelta(days=DEFAULT_REVIEW_DAYS)
    key = " ".join(rule.lower().split())
    for e in entries:
        if " ".join(e.rule.lower().split()) == key and e.status != "drop":
            raise LearningsError(f"This rule is already recorded as {e.id}; update that entry instead.")
    try:
        entry = Learning(
            id=_new_id(entries, today),
            rule=" ".join(rule.split()),
            outcome=outcome,  # type: ignore[arg-type]
            status=status,  # type: ignore[arg-type]
            evidence=evidence.strip(),
            evidence_links=evidence_links or [],
            applies_to=applies_to or [],
            platforms=platforms or [],
            added_on=today,
            added_by=added_by.strip(),
            review_on=review,
        )
    except ValidationError as exc:
        raise LearningsError(_first_error(exc)) from None
    _save([*entries, entry], path)
    return entry


def list_learnings(
    applies_to: str | None = None,
    status: str | None = None,
    outcome: str | None = None,
    platform: str | None = None,
    include_dropped: bool = False,
    path: Path | None = None,
) -> list[Learning]:
    """Entries filtered for one agent, status, outcome or platform. Dropped rules are hidden by default.

    A rule with an empty ``applies_to`` applies to everyone; one with empty ``platforms``
    applies to every platform.
    """
    out = []
    for e in load(path):
        if e.status == "drop" and not include_dropped and status != "drop":
            continue
        if applies_to and e.applies_to and applies_to.lower() not in e.applies_to:
            continue
        if status and e.status != status:
            continue
        if outcome and e.outcome != outcome:
            continue
        if platform and e.platforms and platform.lower() not in e.platforms:
            continue
        out.append(e)
    return out


def to_dicts(entries: list[Learning]) -> list[dict[str, Any]]:
    return [{**e.model_dump(mode="json"), "due_for_review": e.due_for_review} for e in entries]
