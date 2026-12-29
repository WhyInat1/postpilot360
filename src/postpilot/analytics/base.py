"""Shared shape for analytics numbers."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field

from postpilot.models import Platform


class PlatformMetrics(BaseModel):
    """Totals for one platform over a date range. ``None`` means "not reported"."""

    platform: Platform
    days: int
    start: date
    end: date
    views: int | None = None
    watch_time_minutes: float | None = None
    likes: int | None = None
    comments: int | None = None
    reach: int | None = None
    extra: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


def date_range(days: int, today: date | None = None) -> tuple[date, date]:
    """Inclusive (start, end) for the last ``days`` days, ending yesterday (today is incomplete)."""
    if days < 1:
        raise ValueError("days must be at least 1")
    end = (today or date.today()) - timedelta(days=1)
    return end - timedelta(days=days - 1), end


def as_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
