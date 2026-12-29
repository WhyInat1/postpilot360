"""Cross-platform 360 report: KPIs, week-over-week change, a 90-day median baseline with
outlier flags, top/bottom posts, best hours and growth.

Two comparisons sit side by side:

* **Week over week**: totals for this period against the period before it.
* **90-day baseline**: the median post from the 90 days before this period, per platform.
  Medians ignore one viral post or one dud, so they show what a normal post does. Each post
  in this period whose exposure or engagement is at least 2x the baseline median is flagged
  ``above``; at most half of it is flagged ``below``.

Input is a list of :class:`PostMetric`, one snapshot per post (the platform fetchers in
``postpilot.analytics`` produce these from each platform's official insights API). Only
the user's own accounts are measured; nothing here scrapes or touches other accounts.

``PostMetric`` fields
---------------------
platform        Platform enum (youtube, instagram, facebook, linkedin, x)
post_id         The platform's id for the post/video
published_at    When the post went live (timezone-aware; naive is treated as UTC)
captured_at     When these numbers were read (latest snapshot per post wins)
title, url      For display
impressions     Times shown (YouTube: impressions; IG/FB: impressions or views; X: impressions)
views           Plays / video views (0 if not a video)
reach           Unique accounts reached, if the platform reports it
likes, comments, shares, saves, clicks
watch_time_s    Total watch time in seconds (video platforms)
followers_gained  Net followers/subscribers gained attributed to the post, if known
followers_total   Account follower count at capture time, if known (used for growth deltas)

Engagement = likes + comments + shares + saves. Engagement rate = engagement / exposure,
where exposure = impressions, else views, else reach.
"""

from __future__ import annotations

import html
import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from inspect import signature
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator

from postpilot.models import Platform

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
BASELINE_DAYS = 90
BASELINE_MIN_POSTS = 3
OUTLIER_FACTOR = 2.0
BASELINE_METRICS = ("exposure", "engagement", "engagement_rate", "views")
OUTLIER_METRICS = ("exposure", "engagement")


class PostMetric(BaseModel):
    platform: Platform
    post_id: str
    published_at: datetime
    captured_at: datetime | None = None
    title: str = ""
    url: str | None = None
    impressions: int = Field(0, ge=0)
    views: int = Field(0, ge=0)
    reach: int = Field(0, ge=0)
    likes: int = Field(0, ge=0)
    comments: int = Field(0, ge=0)
    shares: int = Field(0, ge=0)
    saves: int = Field(0, ge=0)
    clicks: int = Field(0, ge=0)
    watch_time_s: float = Field(0.0, ge=0)
    followers_gained: int = 0
    followers_total: int | None = None

    @field_validator("published_at", "captured_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    @property
    def engagement(self) -> int:
        return self.likes + self.comments + self.shares + self.saves

    @property
    def exposure(self) -> int:
        return self.impressions or self.views or self.reach

    @property
    def engagement_rate(self) -> float:
        return self.engagement / self.exposure if self.exposure else 0.0


class KPIs(BaseModel):
    posts: int = 0
    impressions: int = 0
    views: int = 0
    reach: int = 0
    engagement: int = 0
    clicks: int = 0
    watch_time_h: float = 0.0
    followers_gained: int = 0
    engagement_rate: float = 0.0  # pooled: total engagement / total exposure


class Change(BaseModel):
    current: float
    previous: float
    pct: float | None  # None when previous is 0


class Baseline(BaseModel):
    """Median post over the baseline window (the ``days`` before the report period)."""

    window_days: int
    start: datetime
    end: datetime
    posts: int
    medians: dict[str, float]  # exposure, engagement, engagement_rate, views


class PlatformSection(BaseModel):
    platform: Platform | None  # None = all platforms combined
    current: KPIs
    previous: KPIs
    wow: dict[str, Change]
    followers_latest: int | None = None
    followers_delta: int | None = None
    baseline: Baseline | None = None
    current_medians: dict[str, float] = Field(default_factory=dict)
    vs_baseline: dict[str, Change] = Field(default_factory=dict)


class Outlier(BaseModel):
    platform: Platform
    post_id: str
    title: str
    url: str | None
    metric: str  # exposure or engagement
    value: float
    baseline: float
    ratio: float | None  # value / baseline; None when the baseline median is 0
    direction: str  # "above" or "below"


class PostRow(BaseModel):
    platform: Platform
    post_id: str
    title: str
    url: str | None
    published_at: datetime
    exposure: int
    engagement: int
    engagement_rate: float


class Report360(BaseModel):
    generated_at: datetime
    period_start: datetime
    period_end: datetime
    timezone: str
    overall: PlatformSection | None = None
    platforms: list[PlatformSection]
    top_posts: list[PostRow]
    bottom_posts: list[PostRow]
    heatmap: list[list[float | None]]  # [weekday 0=Mon][hour 0..23] mean engagement rate
    heatmap_counts: list[list[int]]
    best_slots: list[tuple[str, int, float, int]]  # (weekday, hour, mean rate, posts)
    notes: list[str] = Field(default_factory=list)
    baseline_days: int = BASELINE_DAYS
    outliers: list[Outlier] = Field(default_factory=list)


def _tz_name() -> str:
    try:
        from postpilot.config import get_settings

        return get_settings().timezone
    except Exception:  # noqa: BLE001 - config optional for pure reporting
        return "Asia/Kolkata"


def latest_snapshots(metrics: list[PostMetric]) -> list[PostMetric]:
    """Keep the newest snapshot per (platform, post_id)."""
    best: dict[tuple[Platform, str], PostMetric] = {}
    floor = datetime.min.replace(tzinfo=timezone.utc)
    for m in metrics:
        key = (m.platform, m.post_id)
        cur = best.get(key)
        if cur is None or (m.captured_at or floor) >= (cur.captured_at or floor):
            best[key] = m
    return list(best.values())


def kpis(posts: list[PostMetric]) -> KPIs:
    exposure = sum(p.exposure for p in posts)
    engagement = sum(p.engagement for p in posts)
    return KPIs(
        posts=len(posts),
        impressions=sum(p.impressions for p in posts),
        views=sum(p.views for p in posts),
        reach=sum(p.reach for p in posts),
        engagement=engagement,
        clicks=sum(p.clicks for p in posts),
        watch_time_h=round(sum(p.watch_time_s for p in posts) / 3600, 2),
        followers_gained=sum(p.followers_gained for p in posts),
        engagement_rate=engagement / exposure if exposure else 0.0,
    )


def _change(cur: float, prev: float) -> Change:
    return Change(current=cur, previous=prev, pct=((cur - prev) / prev * 100) if prev else None)


def wow(current: KPIs, previous: KPIs) -> dict[str, Change]:
    fields = [
        "posts",
        "impressions",
        "views",
        "reach",
        "engagement",
        "clicks",
        "watch_time_h",
        "followers_gained",
        "engagement_rate",
    ]
    return {f: _change(float(getattr(current, f)), float(getattr(previous, f))) for f in fields}


def _metric(m: PostMetric, name: str) -> float:
    return float(m.engagement_rate if name == "engagement_rate" else getattr(m, name))


def medians(posts: list[PostMetric]) -> dict[str, float]:
    """Median exposure, engagement, engagement rate and views per post."""
    if not posts:
        return {}
    return {name: float(median(_metric(p, name) for p in posts)) for name in BASELINE_METRICS}


def baseline(
    posts: list[PostMetric], start: datetime, end: datetime, window_days: int = BASELINE_DAYS
) -> Baseline | None:
    """Median post for posts published in ``[start, end)``; ``None`` with too few posts."""
    window = [p for p in posts if start <= p.published_at < end]
    if len(window) < BASELINE_MIN_POSTS:
        return None
    return Baseline(window_days=window_days, start=start, end=end, posts=len(window), medians=medians(window))


def outliers(posts: list[PostMetric], base: Baseline, factor: float = OUTLIER_FACTOR) -> list[Outlier]:
    """Posts whose exposure or engagement is >= ``factor`` x or <= 1/``factor`` x the baseline median."""
    found: list[Outlier] = []
    for p in posts:
        for name in OUTLIER_METRICS:
            ref = base.medians.get(name, 0.0)
            value = _metric(p, name)
            if ref <= 0:
                if value > 0:
                    found.append(_outlier(p, name, value, ref, None, "above"))
                continue
            ratio = value / ref
            if ratio >= factor:
                found.append(_outlier(p, name, value, ref, ratio, "above"))
            elif ratio <= 1 / factor:
                found.append(_outlier(p, name, value, ref, ratio, "below"))
    return found


def _outlier(p: PostMetric, name: str, value: float, ref: float, ratio: float | None, way: str) -> Outlier:
    return Outlier(
        platform=p.platform,
        post_id=p.post_id,
        title=p.title or p.post_id,
        url=p.url,
        metric=name,
        value=value,
        baseline=ref,
        ratio=round(ratio, 2) if ratio is not None else None,
        direction=way,
    )


def _row(m: PostMetric) -> PostRow:
    return PostRow(
        platform=m.platform,
        post_id=m.post_id,
        title=m.title or m.post_id,
        url=m.url,
        published_at=m.published_at,
        exposure=m.exposure,
        engagement=m.engagement,
        engagement_rate=round(m.engagement_rate, 5),
    )


def heatmap(posts: list[PostMetric], tz: ZoneInfo) -> tuple[list[list[float | None]], list[list[int]]]:
    """Mean engagement rate by local weekday x hour of publishing."""
    buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
    for p in posts:
        if p.exposure:
            local = p.published_at.astimezone(tz)
            buckets[(local.weekday(), local.hour)].append(p.engagement_rate)
    grid: list[list[float | None]] = [[None] * 24 for _ in range(7)]
    counts = [[0] * 24 for _ in range(7)]
    for (d, h), rates in buckets.items():
        grid[d][h] = round(mean(rates), 5)
        counts[d][h] = len(rates)
    return grid, counts


def _followers(posts: list[PostMetric]) -> tuple[int | None, int | None]:
    snaps = sorted(
        (p for p in posts if p.followers_total is not None), key=lambda p: p.captured_at or p.published_at
    )
    if not snaps:
        return None, None
    latest = snaps[-1].followers_total
    first = snaps[0].followers_total
    if latest is None or first is None:  # pragma: no cover - filtered above
        return latest, None
    return latest, (latest - first) if len(snaps) > 1 else None


def build_report(
    metrics: list[PostMetric],
    now: datetime | None = None,
    days: int = 7,
    top_n: int = 5,
    min_exposure: int = 100,
    tz_name: str | None = None,
    baseline_days: int = BASELINE_DAYS,
) -> Report360:
    """Build the report for the ``days``-long period ending at ``now``.

    Compares it with the period before it (week over week) and with the median post of the
    ``baseline_days`` before the period (per platform), and flags outlier posts.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    tz_name = tz_name or _tz_name()
    tz = ZoneInfo(tz_name)
    start, prev_start = now - timedelta(days=days), now - timedelta(days=2 * days)
    base_start = start - timedelta(days=baseline_days)
    snaps = latest_snapshots(metrics)
    cur = [m for m in snaps if start <= m.published_at < now]
    prev = [m for m in snaps if prev_start <= m.published_at < start]
    notes: list[str] = []
    flagged: list[Outlier] = []

    sections = []
    for platform in Platform:
        c = [m for m in cur if m.platform == platform]
        p = [m for m in prev if m.platform == platform]
        history = [m for m in snaps if m.platform == platform and base_start <= m.published_at < start]
        if not c and not p and not history:
            continue
        latest, delta = _followers([m for m in snaps if m.platform == platform])
        ck, pk = kpis(c), kpis(p)
        base = baseline(history, base_start, start, baseline_days)
        cur_medians = medians(c)
        vs: dict[str, Change] = {}
        if base is not None:
            if cur_medians:
                vs = {k: _change(cur_medians[k], base.medians.get(k, 0.0)) for k in BASELINE_METRICS}
            flagged.extend(outliers(c, base))
        elif c:
            notes.append(
                f"{_label(platform)}: fewer than {BASELINE_MIN_POSTS} posts in the {baseline_days} days "
                "before this period, so there is no baseline yet."
            )
        sections.append(
            PlatformSection(
                platform=platform,
                current=ck,
                previous=pk,
                wow=wow(ck, pk),
                followers_latest=latest,
                followers_delta=delta,
                baseline=base,
                current_medians=cur_medians,
                vs_baseline=vs,
            )
        )
    overall = None
    if cur or prev:
        ck, pk = kpis(cur), kpis(prev)
        overall = PlatformSection(platform=None, current=ck, previous=pk, wow=wow(ck, pk))

    ranked = sorted(
        (m for m in cur if m.exposure >= min_exposure), key=lambda m: m.engagement_rate, reverse=True
    )
    if cur and not ranked:
        notes.append(f"No post this period reached {min_exposure} impressions, so none were ranked.")
    top = [_row(m) for m in ranked[:top_n]]
    bottom = [_row(m) for m in reversed(ranked[-top_n:])] if len(ranked) > top_n else []

    grid, counts = heatmap(snaps, tz)
    slots: list[tuple[str, int, float, int]] = sorted(
        (
            (WEEKDAYS[d], h, float(rate), counts[d][h])
            for d in range(7)
            for h in range(24)
            if (rate := grid[d][h]) is not None and counts[d][h] >= 2
        ),
        key=lambda s: s[2],
        reverse=True,
    )[:5]
    if not slots:
        notes.append("Not enough history for best-hour advice yet (need 2+ posts in a slot).")
    return Report360(
        generated_at=now,
        period_start=start,
        period_end=now,
        timezone=tz_name,
        overall=overall,
        platforms=sections,
        top_posts=top,
        bottom_posts=bottom,
        heatmap=grid,
        heatmap_counts=counts,
        best_slots=slots,
        notes=notes,
        baseline_days=baseline_days,
        outliers=sorted(flagged, key=lambda o: (o.direction != "above", -(o.ratio or 0.0))),
    )


DISPLAY_NAMES = {
    Platform.YOUTUBE: "YouTube",
    Platform.INSTAGRAM: "Instagram",
    Platform.FACEBOOK: "Facebook",
    Platform.LINKEDIN: "LinkedIn",
    Platform.X: "X",
}


def _label(platform: Platform) -> str:
    return DISPLAY_NAMES.get(Platform(platform), str(platform))


def _md_text(text: str, limit: int = 70) -> str:
    """Post titles are third-party text: no hidden characters, no Markdown/HTML that changes the page."""
    from postpilot.textsafe import strip_hidden

    clean = " ".join(strip_hidden(text or "").split())[:limit]
    clean = clean.replace("\\", "\\\\")
    for ch in "|[]()<>`*_#!":
        clean = clean.replace(ch, "\\" + ch)
    return clean


def _http_url(url: str | None) -> str | None:
    """Only well-formed http(s) URLs without spaces, quotes or brackets are linked."""
    if not url or not re.match(r"(?i)^https?://[^\s<>\"'()\[\]`]+$", url):
        return None
    return url


# ---------------------------------------------------------------- output


def _fmt_pct(change: Change) -> str:
    if change.pct is None:
        return "new" if change.current else "-"
    sign = "+" if change.pct >= 0 else ""
    return f"{sign}{change.pct:.1f}%"


def _fmt_num(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if abs(value) >= 10_000:
        return f"{value / 1000:.1f}K"
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"


KPI_ROWS = [
    ("posts", "Posts"),
    ("impressions", "Impressions"),
    ("views", "Views"),
    ("engagement", "Engagement"),
    ("engagement_rate", "Engagement rate"),
    ("clicks", "Clicks"),
    ("watch_time_h", "Watch time (h)"),
    ("followers_gained", "Followers gained"),
]


BASELINE_ROWS = [
    ("exposure", "Exposure"),
    ("engagement", "Engagement"),
    ("engagement_rate", "Engagement rate"),
    ("views", "Views"),
]


def _kpi_value(key: str, value: float) -> str:
    return f"{value * 100:.2f}%" if key == "engagement_rate" else _fmt_num(value)


def to_markdown(report: Report360) -> str:
    tzinfo = ZoneInfo(report.timezone)
    fmt = "%d %b %Y"
    out = [
        "# 360 social report",
        "",
        f"Period: {report.period_start.astimezone(tzinfo).strftime(fmt)} to "
        f"{report.period_end.astimezone(tzinfo).strftime(fmt)} ({report.timezone}), "
        f"compared with the week before and with your {report.baseline_days}-day median post.",
        "",
    ]
    sections = ([("All platforms", report.overall)] if report.overall else []) + [
        (_label(s.platform), s) for s in report.platforms if s.platform is not None
    ]
    for name, s in sections:
        out += [f"## {name}", "", "| Metric | This week | Last week | Change |", "|---|---:|---:|---:|"]
        for key, label in KPI_ROWS:
            ch = s.wow[key]
            out.append(
                f"| {label} | {_kpi_value(key, ch.current)} | "
                f"{_kpi_value(key, ch.previous)} | {_fmt_pct(ch)} |"
            )
        if s.followers_latest is not None:
            delta = f" ({s.followers_delta:+,})" if s.followers_delta is not None else ""
            out.append(f"\nFollowers now: {s.followers_latest:,}{delta}")
        if s.baseline is not None and s.vs_baseline:
            out += [
                "",
                f"Median post against the {s.baseline.window_days}-day baseline "
                f"({s.baseline.posts} posts):",
                "",
                "| Metric (per post) | This period | 90-day median | Change |",
                "|---|---:|---:|---:|",
            ]
            for key, label in BASELINE_ROWS:
                ch = s.vs_baseline[key]
                out.append(
                    f"| {label} | {_kpi_value(key, ch.current)} | {_kpi_value(key, ch.previous)} | "
                    f"{_fmt_pct(ch)} |"
                )
        out.append("")
    if report.outliers:
        out += [
            f"## Outliers against the {report.baseline_days}-day baseline",
            "",
            "Posts at 2x or more, or half or less, of the platform's median post.",
            "",
            "| Platform | Post | Metric | Value | Baseline | Ratio | |",
            "|---|---|---|---:|---:|---:|---|",
        ]
        for o in report.outliers:
            label = _md_text(o.title)
            url = _http_url(o.url)
            link = f"[{label}]({url})" if url else label
            ratio = f"{o.ratio:.1f}x" if o.ratio is not None else "new"
            out.append(
                f"| {_label(o.platform)} | {link} | {o.metric} | {_fmt_num(o.value)} | "
                f"{_fmt_num(o.baseline)} | {ratio} | {o.direction} |"
            )
        out.append("")
    for title, rows in (("Top performers", report.top_posts), ("Lowest performers", report.bottom_posts)):
        if not rows:
            continue
        out += [
            f"## {title}",
            "",
            "| Platform | Post | Exposure | Engagement | Rate |",
            "|---|---|---:|---:|---:|",
        ]
        for r in rows:
            label = _md_text(r.title)
            url = _http_url(r.url)
            link = f"[{label}]({url})" if url else label
            out.append(
                f"| {_label(r.platform)} | {link} | {_fmt_num(r.exposure)} | {_fmt_num(r.engagement)} | "
                f"{r.engagement_rate * 100:.2f}% |"
            )
        out.append("")
    if report.best_slots:
        out += ["## Best posting slots (from your history)", ""]
        out += [
            f"- {d} {h:02d}:00 - {rate * 100:.2f}% avg engagement over {n} posts"
            for d, h, rate, n in report.best_slots
        ]
        out.append("")
    if report.notes:
        out += ["## Notes", ""] + [f"- {n}" for n in report.notes] + [""]
    return "\n".join(out)


def _heat_color(value: float | None, vmax: float) -> str:
    if value is None or vmax <= 0:
        return "#F2F2F2"
    t = max(0.0, min(1.0, value / vmax))
    r, g, b = int(255 - t * (255 - 228)), int(244 - t * (244 - 87)), int(232 - t * (232 - 46))
    return f"#{r:02X}{g:02X}{b:02X}"


def to_html(report: Report360) -> str:
    """Self-contained HTML (inline CSS, no scripts, no external assets)."""
    e = html.escape
    tzinfo = ZoneInfo(report.timezone)
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<meta http-equiv='Content-Security-Policy' "
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        "<title>360 social report</title><style>",
        "body{font-family:Inter,-apple-system,Segoe UI,Roboto,sans-serif;color:#141414;background:#FAFAF7;"
        "margin:0;padding:40px;line-height:1.45}main{max-width:1080px;margin:0 auto}"
        "h1{font-size:32px;margin:0 0 4px}h2{font-size:20px;margin:36px 0 12px}p.sub{color:#555;margin:0}"
        "table{border-collapse:collapse;width:100%;font-size:14px;background:#fff}"
        "th,td{padding:8px 10px;border-bottom:1px solid #E6E6E1;text-align:right}"
        "th:first-child,td:first-child{text-align:left}th{font-weight:600;color:#444;background:#F4F3EE}"
        ".up{color:#11703A}.down{color:#B3261E}"
        ".heat td{padding:0;width:3.6%;height:22px;border:1px solid #fff;"
        "font-size:10px;text-align:center}.heat th{font-size:11px;padding:2px}"
        "a{color:#14457A}.notes li{color:#555}"
        ".scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}"
        "@media (max-width:600px){body{padding:16px}h1{font-size:24px}h2{font-size:17px}"
        "table{font-size:12px;display:block;overflow-x:auto;white-space:nowrap}th,td{padding:6px}}",
        "</style></head><body><main>",
        "<h1>360 social report</h1>",
        f"<p class='sub'>{e(report.period_start.astimezone(tzinfo).strftime('%d %b %Y'))} to "
        f"{e(report.period_end.astimezone(tzinfo).strftime('%d %b %Y'))} ({e(report.timezone)}), "
        f"compared with the week before and with your {report.baseline_days}-day median post.</p>",
    ]
    sections = ([("All platforms", report.overall)] if report.overall else []) + [
        (_label(s.platform), s) for s in report.platforms if s.platform is not None
    ]
    for name, s in sections:
        parts.append(
            f"<h2>{e(name)}</h2><table><tr><th>Metric</th><th>This week</th><th>Last week</th>"
            "<th>Change</th></tr>"
        )
        for key, label in KPI_ROWS:
            ch = s.wow[key]
            cls = "" if ch.pct is None else ("up" if ch.pct >= 0 else "down")
            parts.append(
                f"<tr><td>{e(label)}</td><td>{e(_kpi_value(key, ch.current))}</td>"
                f"<td>{e(_kpi_value(key, ch.previous))}</td><td class='{cls}'>{e(_fmt_pct(ch))}</td></tr>"
            )
        parts.append("</table>")
        if s.followers_latest is not None:
            delta = f" ({s.followers_delta:+,})" if s.followers_delta is not None else ""
            parts.append(f"<p>Followers now: {s.followers_latest:,}{e(delta)}</p>")
        if s.baseline is not None and s.vs_baseline:
            parts.append(
                f"<p class='sub'>Median post against the {s.baseline.window_days}-day baseline "
                f"({s.baseline.posts} posts)</p><table><tr><th>Metric (per post)</th><th>This period</th>"
                "<th>90-day median</th><th>Change</th></tr>"
            )
            for key, label in BASELINE_ROWS:
                ch = s.vs_baseline[key]
                cls = "" if ch.pct is None else ("up" if ch.pct >= 0 else "down")
                parts.append(
                    f"<tr><td>{e(label)}</td><td>{e(_kpi_value(key, ch.current))}</td>"
                    f"<td>{e(_kpi_value(key, ch.previous))}</td><td class='{cls}'>{e(_fmt_pct(ch))}</td></tr>"
                )
            parts.append("</table>")
    if report.outliers:
        parts.append(
            f"<h2>Outliers against the {report.baseline_days}-day baseline</h2><table><tr><th>Post</th>"
            "<th>Platform</th><th>Metric</th><th>Value</th><th>Baseline</th><th>Ratio</th></tr>"
        )
        for o in report.outliers:
            safe = _http_url(o.url)
            label = e(o.title[:90])
            cell = f"<a href='{e(safe, quote=True)}' rel='noopener noreferrer'>{label}</a>" if safe else label
            ratio = f"{o.ratio:.1f}x" if o.ratio is not None else "new"
            cls = "up" if o.direction == "above" else "down"
            parts.append(
                f"<tr><td>{cell}</td><td>{e(_label(o.platform))}</td><td>{e(o.metric)}</td>"
                f"<td>{e(_fmt_num(o.value))}</td><td>{e(_fmt_num(o.baseline))}</td>"
                f"<td class='{cls}'>{e(ratio)} {e(o.direction)}</td></tr>"
            )
        parts.append("</table>")
    for title, rows in (("Top performers", report.top_posts), ("Lowest performers", report.bottom_posts)):
        if not rows:
            continue
        parts.append(
            f"<h2>{e(title)}</h2><table><tr><th>Post</th><th>Platform</th><th>Exposure</th>"
            "<th>Engagement</th><th>Rate</th></tr>"
        )
        for r in rows:
            label = e(r.title[:90])
            safe_url = _http_url(r.url)
            cell = (
                f"<a href='{e(safe_url, quote=True)}' rel='noopener noreferrer'>{label}</a>"
                if safe_url
                else label
            )
            parts.append(
                f"<tr><td>{cell}</td><td>{e(_label(r.platform))}</td><td>{e(_fmt_num(r.exposure))}</td>"
                f"<td>{e(_fmt_num(r.engagement))}</td><td>{r.engagement_rate * 100:.2f}%</td></tr>"
            )
        parts.append("</table>")
    vmax = max((v for row in report.heatmap for v in row if v is not None), default=0.0)
    parts.append(
        "<h2>When your posts perform (engagement rate by publish hour)</h2><table class='heat'><tr><th></th>"
    )
    parts += [f"<th>{h:02d}</th>" for h in range(24)] + ["</tr>"]
    for d, row in enumerate(report.heatmap):
        parts.append(f"<tr><th>{WEEKDAYS[d]}</th>")
        for h, v in enumerate(row):
            n = report.heatmap_counts[d][h]
            tip = f"{WEEKDAYS[d]} {h:02d}:00 - {v * 100:.2f}% over {n} posts" if v is not None else "no posts"
            label = f"{v * 100:.1f}" if v is not None else ""
            parts.append(
                f"<td title='{e(tip, quote=True)}' style='background:{_heat_color(v, vmax)}'>{label}</td>"
            )
        parts.append("</tr>")
    parts.append("</table>")
    if report.best_slots:
        parts.append("<h2>Best posting slots</h2><ul>")
        parts += [
            f"<li>{e(d)} {h:02d}:00 - {rate * 100:.2f}% avg over {n} posts</li>"
            for d, h, rate, n in report.best_slots
        ]
        parts.append("</ul>")
    if report.notes:
        parts.append(
            "<h2>Notes</h2><ul class='notes'>" + "".join(f"<li>{e(n)}</li>" for n in report.notes) + "</ul>"
        )
    parts.append("</main></body></html>")
    return "".join(parts)


def write_report(report: Report360, out_dir: Path | str, stem: str = "report360") -> tuple[Path, Path]:
    """Write ``<stem>.md`` and ``<stem>.html`` into ``out_dir``; returns both paths."""
    out = Path(out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    md, page = out / f"{stem}.md", out / f"{stem}.html"
    md.write_text(to_markdown(report), encoding="utf-8")
    page.write_text(to_html(report), encoding="utf-8")
    return md, page


# ---------------------------------------------------------------- live data

PostFetcher = Callable[[int], list[PostMetric]]


def _yt_posts(days: int) -> list[PostMetric]:
    from postpilot.analytics.youtube import fetch_youtube_post_metrics

    return fetch_youtube_post_metrics(days)


def _ig_posts(days: int) -> list[PostMetric]:
    from postpilot.analytics.instagram import fetch_instagram_post_metrics

    return fetch_instagram_post_metrics(days)


def _fb_posts(days: int, notes: list[str] | None = None) -> list[PostMetric]:
    from postpilot.analytics.facebook import fetch_facebook_post_metrics

    return fetch_facebook_post_metrics(days, notes=notes)


def _li_posts(days: int, notes: list[str] | None = None) -> list[PostMetric]:
    from postpilot.analytics.linkedin import fetch_linkedin_post_metrics

    return fetch_linkedin_post_metrics(days, notes=notes)


def _x_posts(days: int, notes: list[str] | None = None) -> list[PostMetric]:
    from postpilot.analytics.x import fetch_x_post_metrics

    return fetch_x_post_metrics(days, notes=notes)


POST_FETCHERS: dict[Platform, PostFetcher] = {
    Platform.YOUTUBE: _yt_posts,
    Platform.INSTAGRAM: _ig_posts,
    Platform.FACEBOOK: _fb_posts,
    Platform.LINKEDIN: _li_posts,
    Platform.X: _x_posts,
}


def _takes_notes(fetch: PostFetcher) -> bool:
    try:
        return "notes" in signature(fetch).parameters
    except (TypeError, ValueError):
        return False


def _is_connected(platform: Platform) -> bool:
    try:
        from postpilot.platforms.registry import get_publisher

        return bool(get_publisher(platform).is_connected())
    except Exception:  # noqa: BLE001 - no keychain means not connected
        return False


def collect_post_metrics(
    days: int = 28,
    platforms: Iterable[Platform | str] | None = None,
    fetchers: dict[Platform, PostFetcher] | None = None,
    is_connected: Callable[[Platform], bool] | None = None,
) -> tuple[list[PostMetric], dict[str, str]]:
    """Per-post metrics from every connected platform that supports them.

    Returns ``(metrics, errors)``; one platform failing never hides the others.
    """
    from postpilot.secrets import redact

    fetchers = fetchers if fetchers is not None else POST_FETCHERS
    is_connected = is_connected or _is_connected
    wanted = [Platform(p) for p in platforms] if platforms else list(Platform)
    metrics: list[PostMetric] = []
    errors: dict[str, str] = {}
    for platform in wanted:
        fetch = fetchers.get(platform)
        if fetch is None:
            errors[platform.value] = "Per-post analytics for this platform is not available yet."
            continue
        if not is_connected(platform):
            errors[platform.value] = f"Not connected. Run 'postpilot connect {platform.value}'."
            continue
        notes: list[str] = []
        try:
            metrics.extend(fetch(days, notes=notes) if _takes_notes(fetch) else fetch(days))  # type: ignore[call-arg]
        except Exception as exc:  # noqa: BLE001
            errors[platform.value] = redact(str(exc))[:300]
            continue
        if notes:
            errors[platform.value] = redact(" ".join(notes))[:400]
    return metrics, errors


def build_360(
    days: int = 7,
    platforms: Iterable[Platform | str] | None = None,
    now: datetime | None = None,
    fetchers: dict[Platform, PostFetcher] | None = None,
    is_connected: Callable[[Platform], bool] | None = None,
    history_days: int = BASELINE_DAYS,
    tz_name: str | None = None,
) -> Report360:
    """Fetch live per-post metrics and build the 360 report.

    Posts from the last ``days + history_days`` days are fetched (at least ``2 * days``), so
    the report has the previous period for week-over-week change, a full ``history_days``
    window for the median baseline, and enough history for best hours.
    """
    lookback = max(days + history_days, 2 * days)
    metrics, errors = collect_post_metrics(lookback, platforms, fetchers, is_connected)
    report = build_report(metrics, now=now, days=days, tz_name=tz_name, baseline_days=history_days)
    report.notes.extend(f"{name}: {msg}" for name, msg in sorted(errors.items()))
    return report
