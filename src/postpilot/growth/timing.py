"""Posting-time optimiser.

With enough history, slots are ranked by each (weekday, hour)'s engagement rate, shrunk
toward the platform average so a slot with one lucky post does not win (empirical-Bayes
style: ``(n * slot_mean + k * overall_mean) / (n + k)``).

Without history, it falls back to India defaults (IST). These are starting heuristics
drawn from common industry guidance for Indian audiences (commute, lunch and late-evening
phone peaks; LinkedIn on weekday mornings). They are not measurements: replace them with
your own data as soon as you have ~20 posts on a platform.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from postpilot.analytics.report360 import WEEKDAYS, PostMetric
from postpilot.models import Platform

PRIOR_WEIGHT = 3.0
MIN_HISTORY = 12

_WEEKDAYS = range(0, 5)
_ALL = range(0, 7)

# weekday -> list of (hour, relative score 0..1) in local time (IST by default)
INDIA_DEFAULTS: dict[Platform, dict[int, list[tuple[int, float]]]] = {
    Platform.YOUTUBE: {d: [(19, 0.95), (20, 1.0), (21, 0.9), (13, 0.7)] for d in _WEEKDAYS}
    | {5: [(11, 0.85), (18, 0.95), (20, 1.0)], 6: [(11, 0.9), (17, 0.95), (19, 1.0)]},
    Platform.INSTAGRAM: {d: [(9, 0.7), (13, 0.85), (19, 0.95), (21, 1.0)] for d in _WEEKDAYS}
    | {5: [(11, 0.9), (20, 1.0)], 6: [(11, 0.95), (19, 1.0)]},
    Platform.FACEBOOK: {d: [(13, 0.85), (15, 0.75), (20, 1.0)] for d in _WEEKDAYS}
    | {5: [(12, 0.9), (20, 0.95)], 6: [(12, 0.9), (19, 0.9)]},
    Platform.LINKEDIN: {
        0: [(9, 0.8), (12, 0.7)],
        1: [(9, 1.0), (10, 0.95), (12, 0.8)],
        2: [(9, 1.0), (10, 0.95), (17, 0.75)],
        3: [(9, 0.95), (10, 0.9), (12, 0.8)],
        4: [(9, 0.75), (11, 0.7)],
        5: [(10, 0.4)],
        6: [(19, 0.35)],
    },
    Platform.X: {d: [(9, 0.9), (13, 0.8), (18, 1.0), (21, 0.85)] for d in _ALL},
}


class TimeSlot(BaseModel):
    weekday: int  # 0 = Monday
    hour: int
    score: float
    source: str  # "history" or "default"
    posts: int = 0

    @property
    def label(self) -> str:
        return f"{WEEKDAYS[self.weekday]} {self.hour:02d}:00"


def _tz() -> ZoneInfo:
    try:
        from postpilot.config import get_settings

        return ZoneInfo(get_settings().timezone)
    except Exception:  # noqa: BLE001 - settings optional
        return ZoneInfo("Asia/Kolkata")


def default_slots(platform: Platform | str, n: int = 5) -> list[TimeSlot]:
    table = INDIA_DEFAULTS[Platform(platform)]
    slots = [
        TimeSlot(weekday=d, hour=h, score=s, source="default") for d, hours in table.items() for h, s in hours
    ]
    return sorted(slots, key=lambda s: (-s.score, s.weekday, s.hour))[:n]


def suggest_times(
    history: list[PostMetric],
    platform: Platform | str,
    n: int = 5,
    min_history: int = MIN_HISTORY,
    prior_weight: float = PRIOR_WEIGHT,
    tz: ZoneInfo | None = None,
) -> list[TimeSlot]:
    """Best ``n`` (weekday, hour) slots for ``platform``: from history if there is enough, else defaults."""
    platform = Platform(platform)
    tz = tz or _tz()
    posts = [m for m in history if m.platform == platform and m.exposure > 0]
    if len(posts) < min_history:
        return default_slots(platform, n)
    overall = sum(m.engagement for m in posts) / max(sum(m.exposure for m in posts), 1)
    buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
    for m in posts:
        local = m.published_at.astimezone(tz)
        buckets[(local.weekday(), local.hour)].append(m.engagement_rate)
    slots = []
    for (d, h), rates in buckets.items():
        k = len(rates)
        shrunk = (sum(rates) + prior_weight * overall) / (k + prior_weight)
        slots.append(TimeSlot(weekday=d, hour=h, score=round(shrunk, 6), source="history", posts=k))
    slots.sort(key=lambda s: (-s.score, -s.posts))
    if len(slots) < n:
        taken = {(s.weekday, s.hour) for s in slots}
        slots += [s for s in default_slots(platform, n * 2) if (s.weekday, s.hour) not in taken][
            : n - len(slots)
        ]
    return slots[:n]


def next_slots(
    platform: Platform | str,
    count: int,
    after: datetime | None = None,
    history: list[PostMetric] | None = None,
    min_gap_hours: int = 20,
    tz: ZoneInfo | None = None,
) -> list[datetime]:
    """Concrete upcoming datetimes (timezone-aware) for the next ``count`` posts."""
    tz = tz or _tz()
    after = (after or datetime.now(tz)).astimezone(tz)
    ranked = suggest_times(history or [], platform, n=24, tz=tz)
    score = {(s.weekday, s.hour): s.score for s in ranked}
    day0 = after.replace(minute=0, second=0, microsecond=0)
    picked: list[datetime] = []
    for horizon_days in (7, 14, 21, 28):
        candidates = []
        for offset in range(0, horizon_days * 24):
            t = day0 + timedelta(hours=offset)
            s = score.get((t.weekday(), t.hour))
            if t > after and s is not None:
                candidates.append((t, s))
        picked = []
        for t, _s in sorted(candidates, key=lambda c: (-c[1], c[0])):
            if all(abs((t - p).total_seconds()) >= min_gap_hours * 3600 for p in picked):
                picked.append(t)
            if len(picked) >= count:
                return sorted(picked)
    return sorted(picked)
