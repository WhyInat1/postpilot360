"""Content calendar: plan a week across platforms and export JSON or ICS (RFC 5545).

``plan_week`` spreads topics over each platform's best slots (from
:mod:`postpilot.growth.timing`), never stacks two posts on one platform within
``min_gap_hours``, and rotates formats per platform. The plan is a schedule of drafts to
write and approve; nothing here publishes - every post still goes through the queue.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from postpilot.analytics.report360 import PostMetric
from postpilot.growth.timing import next_slots
from postpilot.models import Platform, TopicIdea

Status = Literal["idea", "drafting", "in_review", "approved", "scheduled", "published", "skipped"]

DEFAULT_FORMATS: dict[Platform, list[str]] = {
    Platform.YOUTUBE: ["long_video", "short"],
    Platform.INSTAGRAM: ["reel", "carousel", "story"],
    Platform.FACEBOOK: ["video", "image_post"],
    Platform.LINKEDIN: ["document_carousel", "video", "text_post"],
    Platform.X: ["thread", "video", "image_post"],
}

DEFAULT_CADENCE: dict[Platform, int] = {
    Platform.YOUTUBE: 2,
    Platform.INSTAGRAM: 4,
    Platform.FACEBOOK: 3,
    Platform.LINKEDIN: 3,
    Platform.X: 5,
}


class CalendarItem(BaseModel):
    uid: str = Field(default_factory=lambda: uuid.uuid4().hex)
    start: datetime
    duration_min: int = 30
    platform: Platform
    format: str
    title: str
    angle: str = ""
    notes: str = ""
    status: Status = "idea"
    ai_assisted: bool = False  # disclose if the copy or media is AI-generated


class ContentCalendar(BaseModel):
    name: str = "PostPilot 360 content plan"
    timezone: str = "Asia/Kolkata"
    items: list[CalendarItem] = Field(default_factory=list)

    def sorted_items(self) -> list[CalendarItem]:
        return sorted(self.items, key=lambda i: (i.start, i.platform.value))

    def to_json(self) -> str:
        return self.model_dump_json(indent=2)

    @classmethod
    def from_json(cls, text: str) -> ContentCalendar:
        return cls.model_validate_json(text)

    def to_ics(self, now: datetime | None = None) -> str:
        return to_ics(self, now)

    def write(self, path: Path | str) -> Path:
        """Write ``.json`` or ``.ics`` depending on the suffix."""
        p = Path(path).expanduser().resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix.lower() == ".ics":
            p.write_bytes(self.to_ics().encode("utf-8"))
        elif p.suffix.lower() == ".json":
            p.write_text(self.to_json(), encoding="utf-8")
        else:
            raise ValueError("Use a .json or .ics file name")
        return p


def _tz_name() -> str:
    try:
        from postpilot.config import get_settings

        return get_settings().timezone
    except Exception:  # noqa: BLE001
        return "Asia/Kolkata"


def _topic(t: str | TopicIdea) -> tuple[str, str, str]:
    if isinstance(t, TopicIdea):
        return t.topic, t.angle, t.why_now
    return str(t), "", ""


def plan_week(
    topics: list[str | TopicIdea],
    start: date | datetime | None = None,
    platforms: list[Platform] | None = None,
    cadence: dict[Platform, int] | None = None,
    history: list[PostMetric] | None = None,
    formats: dict[Platform, list[str]] | None = None,
    tz_name: str | None = None,
    min_gap_hours: int = 20,
) -> ContentCalendar:
    """Build a one-week plan starting at ``start`` (default: tomorrow 00:00 local)."""
    if not topics:
        raise ValueError("Give at least one topic")
    tz_name = tz_name or _tz_name()
    tz = ZoneInfo(tz_name)
    if start is None:
        start_dt = datetime.combine(datetime.now(tz).date() + timedelta(days=1), time(0), tz)
    elif isinstance(start, datetime):
        start_dt = start.astimezone(tz) if start.tzinfo else start.replace(tzinfo=tz)
    else:
        start_dt = datetime.combine(start, time(0), tz)
    end_dt = start_dt + timedelta(days=7)
    platforms = platforms or list(Platform)
    cadence = {**DEFAULT_CADENCE, **(cadence or {})}
    formats = {**DEFAULT_FORMATS, **(formats or {})}

    cal = ContentCalendar(timezone=tz_name)
    topic_i = 0
    for platform in platforms:
        count = max(0, min(cadence.get(platform, 0), 14))
        if not count:
            continue
        slots = next_slots(
            platform,
            count,
            after=start_dt - timedelta(seconds=1),
            history=history,
            min_gap_hours=min_gap_hours,
            tz=tz,
        )
        slots = [s for s in slots if s < end_dt]
        fmts = formats.get(platform) or ["post"]
        for j, slot in enumerate(slots):
            title, angle, why = _topic(topics[topic_i % len(topics)])
            topic_i += 1
            cal.items.append(
                CalendarItem(
                    start=slot,
                    platform=platform,
                    format=fmts[j % len(fmts)],
                    title=title,
                    angle=angle,
                    notes=f"Why now: {why}" if why else "",
                )
            )
    cal.items = cal.sorted_items()
    return cal


# ---------------------------------------------------------------- ICS


def _ics_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _fold(line: str) -> list[str]:
    """Fold to 75 octets per RFC 5545 section 3.1 without splitting UTF-8 sequences."""
    out, cur, size = [], "", 0
    limit = 75
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > limit:
            out.append(cur)
            cur, size, limit = " ", 1, 75
        cur += ch
        size += n
    out.append(cur)
    return out


def _utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def to_ics(cal: ContentCalendar, now: datetime | None = None) -> str:
    stamp = _utc(now or datetime.now(timezone.utc))
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//PostPilot 360//Content Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(cal.name)}",
        f"X-WR-TIMEZONE:{_ics_escape(cal.timezone)}",
    ]
    for item in cal.sorted_items():
        platform = "X" if item.platform == Platform.X else item.platform.value.capitalize()
        desc = [f"Platform: {platform}", f"Format: {item.format}", f"Status: {item.status}"]
        if item.angle:
            desc.append(f"Angle: {item.angle}")
        if item.notes:
            desc.append(item.notes)
        if item.ai_assisted:
            desc.append("AI-assisted: disclose on publish")
        desc.append("Publishes only after approval in PostPilot 360.")
        lines += [
            "BEGIN:VEVENT",
            f"UID:{item.uid}@postpilot360",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_utc(item.start)}",
            f"DTEND:{_utc(item.start + timedelta(minutes=item.duration_min))}",
            f"SUMMARY:{_ics_escape(f'[{platform} {item.format}] {item.title}')}",
            f"DESCRIPTION:{_ics_escape(chr(10).join(desc))}",
            f"CATEGORIES:{_ics_escape(platform)}",
            "STATUS:TENTATIVE" if item.status in {"idea", "drafting", "in_review"} else "STATUS:CONFIRMED",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(folded for line in lines for folded in _fold(line)) + "\r\n"


def load_calendar(path: Path | str) -> ContentCalendar:
    return ContentCalendar.from_json(Path(path).read_text(encoding="utf-8"))


__all__ = ["CalendarItem", "ContentCalendar", "load_calendar", "plan_week", "to_ics"]
