"""Local rights ledger: one record per licensed asset (music, meme template, footage, font...).

Drafts list the records they rely on in ``PostDraft.rights_ids``. The queue checks them
before publishing and refuses when an id is unknown, revoked, expired, not cleared for
the target platform or not cleared for commercial use.

The ledger is a JSON file at ``POSTPILOT_HOME/rights.json`` (mode 0600). It stores
licence facts only; licence documents stay wherever you keep them and are referenced
by path or URL.
"""

from __future__ import annotations

import builtins
import json
import os
import re
import secrets as _secrets
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from postpilot.errors import RightsError
from postpilot.models import Platform

Kind = Literal["music", "meme", "footage", "image", "font", "voice", "template", "other"]


class RightsRecord(BaseModel):
    id: str
    asset: str  # file path or a short description of the asset
    kind: Kind = "other"
    licence: str  # e.g. "own", "CC0", "Artlist subscription", "client permission"
    source_url: str | None = None
    platforms: list[Platform] = Field(default_factory=list)  # empty = every platform
    commercial_use: bool = True
    expires: date | None = None
    consent_doc: str | None = None  # path or URL of the licence / release
    notes: str = ""
    revoked: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("asset", "licence")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value.strip()

    @field_validator("source_url")
    @classmethod
    def _http_only(cls, value: str | None) -> str | None:
        if value and not re.match(r"(?i)^https?://", value):
            raise ValueError("source_url must start with http:// or https://")
        return value

    def problems(self, platform: Platform | str | None = None, on: date | None = None) -> list[str]:
        today = on or date.today()
        out: list[str] = []
        if self.revoked:
            out.append(f"rights record {self.id} ({self.asset}) was revoked")
        if self.expires is not None and self.expires < today:
            out.append(f"rights record {self.id} ({self.asset}) expired on {self.expires.isoformat()}")
        if not self.commercial_use:
            out.append(f"rights record {self.id} ({self.asset}) does not cover commercial use")
        if platform is not None and self.platforms and Platform(platform) not in self.platforms:
            names = ", ".join(p.value for p in self.platforms)
            out.append(
                f"rights record {self.id} ({self.asset}) covers {names}, not {Platform(platform).value}"
            )
        return out


def _default_path() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home() / "rights.json"


class RightsLedger:
    """JSON-file ledger. Writes are atomic (temp file + rename)."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else _default_path()

    def _load(self) -> dict[str, RightsRecord]:
        if not self.path.is_file():
            return {}
        raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        return {k: RightsRecord.model_validate(v) for k, v in raw.items()}

    def _save(self, data: dict[str, RightsRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({k: v.model_dump(mode="json") for k, v in data.items()}, indent=2)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".rights-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def record(
        self,
        asset: str,
        licence: str,
        kind: Kind = "other",
        source_url: str | None = None,
        platforms: list[Platform | str] | None = None,
        commercial_use: bool = True,
        expires: date | None = None,
        consent_doc: str | None = None,
        notes: str = "",
    ) -> RightsRecord:
        data = self._load()
        rid = f"r-{_secrets.token_hex(4)}"
        while rid in data:
            rid = f"r-{_secrets.token_hex(4)}"
        rec = RightsRecord(
            id=rid,
            asset=asset,
            kind=kind,
            licence=licence,
            source_url=source_url,
            platforms=[Platform(p) for p in platforms or []],
            commercial_use=commercial_use,
            expires=expires,
            consent_doc=consent_doc,
            notes=notes,
        )
        data[rid] = rec
        self._save(data)
        return rec

    def get(self, rights_id: str) -> RightsRecord:
        rec = self._load().get(rights_id)
        if rec is None:
            raise RightsError(f"No rights record {rights_id!r}.")
        return rec

    def records(self) -> list[RightsRecord]:
        """Every record, oldest first."""
        return sorted(self._load().values(), key=lambda r: r.created_at)


    def revoke(self, rights_id: str, notes: str = "") -> RightsRecord:
        data = self._load()
        rec = data.get(rights_id)
        if rec is None:
            raise RightsError(f"No rights record {rights_id!r}.")
        rec.revoked = True
        if notes:
            rec.notes = (rec.notes + "\n" + notes).strip()
        self._save(data)
        return rec

    def check(
        self, rights_ids: list[str], platform: Platform | str | None = None, on: date | None = None
    ) -> list[str]:
        """Problems with the given ids for ``platform`` (empty list = all clear)."""
        if not rights_ids:
            return []
        data = self._load()
        out: list[str] = []
        for rid in dict.fromkeys(rights_ids):
            rec = data.get(rid)
            if rec is None:
                out.append(f"rights record {rid!r} is not in the ledger")
                continue
            out.extend(rec.problems(platform, on))
        return out

    def audit(self, within_days: int = 30, on: date | None = None) -> dict[str, list[RightsRecord]]:
        """Records that are expired, revoked, or expire within ``within_days``."""
        today = on or date.today()
        soon = today + timedelta(days=within_days)
        report: dict[str, list[RightsRecord]] = {"expired": [], "expiring": [], "revoked": []}
        for rec in self.records():
            if rec.revoked:
                report["revoked"].append(rec)
            elif rec.expires is not None and rec.expires < today:
                report["expired"].append(rec)
            elif rec.expires is not None and rec.expires <= soon:
                report["expiring"].append(rec)
        return report


    def list(self) -> builtins.list[RightsRecord]:  # noqa: A003 - kept for callers written before 0.1.1
        """Old name of :meth:`records`."""
        return self.records()

def check_rights(
    rights_ids: list[str], platform: Platform | str | None = None, on: date | None = None
) -> list[str]:
    """Problems with ``rights_ids`` in the default ledger."""
    return RightsLedger().check(rights_ids, platform, on)


def record(asset: str, licence: str, **kwargs) -> RightsRecord:
    """Add a record to the default ledger."""
    return RightsLedger().record(asset, licence, **kwargs)
