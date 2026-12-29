from collections import Counter
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import postpilot.config as config
from postpilot.growth.calendar import CalendarItem, ContentCalendar, load_calendar, plan_week, to_ics
from postpilot.models import Platform, TopicIdea

IST = ZoneInfo("Asia/Kolkata")
START = date(2027, 1, 4)


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings())


def test_plan_week_respects_cadence_and_window():
    cal = plan_week(
        ["Kinetic wall", "LED tunnel", "Auto Expo"],
        start=START,
        cadence={Platform.YOUTUBE: 2, Platform.LINKEDIN: 3, Platform.X: 0},
    )
    counts = Counter(i.platform for i in cal.items)
    assert counts[Platform.YOUTUBE] == 2 and counts[Platform.LINKEDIN] == 3 and Platform.X not in counts
    begin = datetime(2027, 1, 4, tzinfo=IST)
    assert all(begin <= i.start < begin + timedelta(days=7) for i in cal.items)
    assert cal.items == sorted(cal.items, key=lambda i: (i.start, i.platform.value))
    for p in counts:
        times = [i.start for i in cal.items if i.platform == p]
        assert all(b - a >= timedelta(hours=20) for a, b in zip(times, times[1:], strict=False))
    assert {i.title for i in cal.items} == {"Kinetic wall", "LED tunnel", "Auto Expo"}


def test_formats_rotate_and_topic_ideas():
    idea = TopicIdea(
        topic="E Ink car wrap", angle="Colour change in 2s", why_now="Bharat Mobility next month"
    )
    cal = plan_week([idea], start=START, platforms=[Platform.INSTAGRAM], cadence={Platform.INSTAGRAM: 3})
    assert [i.format for i in cal.items] == ["reel", "carousel", "story"]
    assert cal.items[0].angle == "Colour change in 2s" and "Bharat Mobility" in cal.items[0].notes
    with pytest.raises(ValueError):
        plan_week([], start=START)


def test_json_roundtrip(tmp_path):
    cal = plan_week(["A"], start=START, platforms=[Platform.YOUTUBE])
    path = cal.write(tmp_path / "plan.json")
    again = load_calendar(path)
    assert again.items == cal.items
    with pytest.raises(ValueError):
        cal.write(tmp_path / "plan.txt")


def test_ics_is_rfc5545_shaped(tmp_path):
    long_title = (
        "Behind the build; kinetic wall, part 2 - "
        + "very long words " * 8
        + "\u0928\u092e\u0938\u094d\u0924\u0947"
    )
    cal = ContentCalendar(
        items=[
            CalendarItem(
                start=datetime(2027, 1, 5, 9, 0, tzinfo=IST),
                platform=Platform.LINKEDIN,
                format="document_carousel",
                title=long_title,
                notes="Line one\nLine two",
                ai_assisted=True,
            ),
            CalendarItem(
                start=datetime(2027, 1, 6, 19, 0, tzinfo=IST),
                platform=Platform.X,
                format="thread",
                title="Thread",
                status="approved",
            ),
        ]
    )
    ics = to_ics(cal, now=datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    lines = ics.split("\r\n")[:-1]
    assert all(len(line.encode("utf-8")) <= 75 for line in lines)
    assert ics.count("BEGIN:VEVENT") == 2 and ics.count("END:VEVENT") == 2
    assert "DTSTART:20270105T033000Z" in ics and "DTSTAMP:20270101T000000Z" in ics
    unfolded = ics.replace("\r\n ", "")
    assert "Behind the build\\; kinetic wall\\, part 2" in unfolded
    assert "Line one\\nLine two" in unfolded and "AI-assisted" in unfolded
    assert "\u0928\u092e\u0938\u094d\u0924\u0947" in unfolded
    assert "STATUS:TENTATIVE" in ics and "STATUS:CONFIRMED" in ics
    path = cal.write(tmp_path / "plan.ics")
    assert b"\r\n" in path.read_bytes()
