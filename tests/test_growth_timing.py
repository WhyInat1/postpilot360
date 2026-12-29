from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import postpilot.config as config
from postpilot.analytics.report360 import PostMetric
from postpilot.growth.timing import INDIA_DEFAULTS, default_slots, next_slots, suggest_times
from postpilot.models import Platform

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings())


def post(i, local_dt, rate, platform=Platform.INSTAGRAM):
    return PostMetric(
        platform=platform,
        post_id=str(i),
        published_at=local_dt.astimezone(timezone.utc),
        impressions=1000,
        likes=int(rate * 1000),
    )


def test_defaults_cover_every_platform():
    for p in Platform:
        assert p in INDIA_DEFAULTS
        slots = default_slots(p, 3)
        assert len(slots) == 3 and all(s.source == "default" for s in slots)
        assert slots[0].score >= slots[-1].score


def test_linkedin_defaults_are_weekday_mornings():
    top = default_slots(Platform.LINKEDIN, 3)
    assert all(s.weekday in (1, 2, 3) and 9 <= s.hour <= 10 for s in top)


def test_falls_back_without_history():
    assert suggest_times([], "youtube", n=2)[0].source == "default"


def test_shrinkage_prefers_consistent_slot():
    base = datetime(2027, 1, 4, 0, 0, tzinfo=IST)  # Monday
    history = [post(f"g{i}", base.replace(hour=19) - timedelta(weeks=i), 0.08) for i in range(10)]
    history += [post("lucky", base.replace(hour=7) + timedelta(days=1), 0.12)]
    history += [
        post(f"b{i}", base.replace(hour=14) + timedelta(days=2) - timedelta(weeks=i), 0.01) for i in range(5)
    ]
    slots = suggest_times(history, Platform.INSTAGRAM, n=3, tz=IST)
    assert slots[0].source == "history" and (slots[0].weekday, slots[0].hour) == (0, 19)
    assert slots[0].posts == 10 and slots[0].label == "Mon 19:00"
    assert (slots[-1].weekday, slots[-1].hour) == (2, 14)


def test_pads_with_defaults_when_few_slots():
    base = datetime(2027, 1, 4, 19, 0, tzinfo=IST)
    history = [post(i, base - timedelta(weeks=i), 0.05) for i in range(12)]
    slots = suggest_times(history, Platform.INSTAGRAM, n=4, tz=IST)
    assert slots[0].source == "history" and {s.source for s in slots[1:]} == {"default"}


def test_next_slots_future_spaced_and_aware():
    after = datetime(2027, 1, 4, 10, 0, tzinfo=IST)
    slots = next_slots(Platform.YOUTUBE, 3, after=after, tz=IST)
    assert len(slots) == 3 and all(s > after and s.tzinfo is not None for s in slots)
    assert all((b - a) >= timedelta(hours=20) for a, b in zip(slots, slots[1:], strict=False))
    assert slots[-1] - after < timedelta(days=7)
