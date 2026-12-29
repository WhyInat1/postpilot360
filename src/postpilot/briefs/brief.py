"""Creative briefs: what a piece of content must achieve, for whom, and by when.

Each brief is a JSON file ``POSTPILOT_HOME/briefs/<id>.json``. Drafts made from a brief
carry its id in ``PostDraft.brief_id`` so the work can be traced back to the ask.
"""

from __future__ import annotations

import json
import os
import re
import secrets as _secrets
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from postpilot.errors import PostPilotError
from postpilot.models import Platform

ID_RE = re.compile(r"^b-[0-9a-f]{8}$")


class BriefError(PostPilotError, RuntimeError):
    """Raised for unknown or invalid brief ids."""


class Brief(BaseModel):
    id: str = Field(default_factory=lambda: f"b-{_secrets.token_hex(4)}")
    objective: str
    audience: str = ""
    platform: Platform | None = None
    format: str = ""  # e.g. "reel", "long_video", "carousel", "poster"
    hook: str = ""
    key_message: str = ""
    cta: str = ""
    deliverables: list[str] = Field(default_factory=list)
    deadline: date | None = None
    references: list[str] = Field(default_factory=list)  # links or file names for inspiration
    notes: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not ID_RE.match(value):
            raise ValueError("brief id must look like b-1a2b3c4d")
        return value

    @field_validator("objective")
    @classmethod
    def _objective(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a brief needs an objective")
        return value.strip()

    def to_markdown(self) -> str:
        rows = [
            ("Objective", self.objective),
            ("Audience", self.audience),
            ("Platform", self.platform.value if self.platform else ""),
            ("Format", self.format),
            ("Hook", self.hook),
            ("Key message", self.key_message),
            ("Call to action", self.cta),
            ("Deadline", self.deadline.isoformat() if self.deadline else ""),
        ]
        lines = [f"# Brief {self.id}", ""]
        lines += [f"- **{k}:** {v}" for k, v in rows if v]
        if self.deliverables:
            lines += ["", "## Deliverables", *[f"- {d}" for d in self.deliverables]]
        if self.references:
            lines += ["", "## References", *[f"- {r}" for r in self.references]]
        if self.notes:
            lines += ["", "## Notes", self.notes]
        return "\n".join(lines) + "\n"


def briefs_dir() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home() / "briefs"


def _path_for(brief_id: str) -> Path:
    if not ID_RE.match(brief_id or ""):
        raise BriefError(f"{brief_id!r} is not a brief id (expected b-1a2b3c4d).")
    return briefs_dir() / f"{brief_id}.json"


def save_brief(brief: Brief) -> Path:
    path = _path_for(brief.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".brief-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(brief.model_dump_json(indent=2))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


def load_brief(brief_id: str) -> Brief:
    path = _path_for(brief_id)
    if not path.is_file():
        raise BriefError(f"No brief {brief_id}.")
    return Brief.model_validate(json.loads(path.read_text(encoding="utf-8")))


def list_briefs() -> list[Brief]:
    folder = briefs_dir()
    if not folder.is_dir():
        return []
    out = []
    for p in folder.glob("b-*.json"):
        try:
            out.append(Brief.model_validate(json.loads(p.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda b: b.created_at)


def create_brief(objective: str, **fields) -> Brief:
    """Build, save and return a new brief."""
    brief = Brief(objective=objective, **fields)
    save_brief(brief)
    return brief
