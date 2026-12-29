"""One call that gathers whatever analytics each connected platform supports."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
from typing import Any

from postpilot.analytics.base import PlatformMetrics, date_range
from postpilot.models import Platform
from postpilot.secrets import redact

Fetcher = Callable[[int], PlatformMetrics]


def _youtube(days: int) -> PlatformMetrics:
    from postpilot.analytics.youtube import fetch_youtube_metrics

    return fetch_youtube_metrics(days)


def _instagram(days: int) -> PlatformMetrics:
    from postpilot.analytics.instagram import fetch_instagram_metrics

    return fetch_instagram_metrics(days)


def totals_from_posts(platform: Platform, days: int, posts: list[Any], notes: list[str]) -> PlatformMetrics:
    """Account totals for platforms without an account-level insights call: the sum of
    per-post numbers for posts published in the window."""
    start, end = date_range(days)
    extra: dict[str, Any] = {
        "posts": len(posts),
        "impressions": sum(p.impressions for p in posts),
        "shares": sum(p.shares for p in posts),
        "clicks": sum(p.clicks for p in posts),
        "source": "sum of per-post numbers",
    }
    if notes:
        extra["note"] = " ".join(notes)
    watch = sum(p.watch_time_s for p in posts)
    return PlatformMetrics(
        platform=platform,
        days=days,
        start=start,
        end=end,
        views=sum(p.views for p in posts),
        watch_time_minutes=round(watch / 60, 1) if watch else None,
        likes=sum(p.likes for p in posts),
        comments=sum(p.comments for p in posts),
        reach=sum(p.reach for p in posts) or None,
        extra=extra,
    )


def _from_posts(platform: Platform) -> Fetcher:
    def fetch(days: int) -> PlatformMetrics:
        from postpilot.analytics.report360 import POST_FETCHERS

        notes: list[str] = []
        posts = POST_FETCHERS[platform](days, notes=notes)  # type: ignore[call-arg]
        return totals_from_posts(platform, days, posts, notes)

    return fetch


FETCHERS: dict[Platform, Fetcher] = {
    Platform.YOUTUBE: _youtube,
    Platform.INSTAGRAM: _instagram,
    Platform.FACEBOOK: _from_posts(Platform.FACEBOOK),
    Platform.LINKEDIN: _from_posts(Platform.LINKEDIN),
    Platform.X: _from_posts(Platform.X),
}


def _connected(platform: Platform) -> bool:
    from postpilot.platforms.registry import get_publisher

    try:
        return get_publisher(platform).is_connected()
    except Exception:  # no keychain means not connected
        return False


def collect_summary(
    days: int = 28,
    platforms: Iterable[Platform | str] | None = None,
    fetchers: dict[Platform, Fetcher] | None = None,
    is_connected: Callable[[Platform], bool] | None = None,
    today: date | None = None,
) -> list[PlatformMetrics]:
    """Metrics for each requested platform. Failures become ``error`` text, never exceptions."""
    fetchers = fetchers if fetchers is not None else FETCHERS
    is_connected = is_connected or _connected
    wanted = [Platform(p) for p in platforms] if platforms else list(Platform)
    start, end = date_range(days, today)
    results: list[PlatformMetrics] = []
    for platform in wanted:
        base: dict[str, Any] = {"platform": platform, "days": days, "start": start, "end": end}
        fetch = fetchers.get(platform)
        if fetch is None:
            results.append(
                PlatformMetrics(**base, error="Analytics for this platform is not in version 1 yet.")
            )
            continue
        if not is_connected(platform):
            results.append(
                PlatformMetrics(**base, error=f"Not connected. Run 'postpilot connect {platform.value}'.")
            )
            continue
        try:
            results.append(fetch(days))
        except Exception as exc:  # one platform failing must not hide the others
            results.append(PlatformMetrics(**base, error=redact(str(exc))))
    return results


def summary_dict(metrics: list[PlatformMetrics]) -> list[dict[str, Any]]:
    """JSON-friendly list for the MCP server."""
    return [m.model_dump(mode="json") for m in metrics]


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:,.0f}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def format_summary(metrics: list[PlatformMetrics]) -> str:
    """Plain-text table: platform, views, watch time (min), likes, comments, reach."""
    header = f"{'Platform':<10} {'Views':>10} {'Watch min':>10} {'Likes':>8} {'Comments':>9} {'Reach':>10}"
    lines = [header, "-" * len(header)]
    for m in metrics:
        if m.error:
            lines.append(f"{m.platform.value:<10} {m.error}")
            continue
        lines.append(
            f"{m.platform.value:<10} {_fmt(m.views):>10} {_fmt(m.watch_time_minutes):>10} "
            f"{_fmt(m.likes):>8} {_fmt(m.comments):>9} {_fmt(m.reach):>10}"
        )
    return "\n".join(lines)
