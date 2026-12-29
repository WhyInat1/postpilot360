"""Instagram numbers: account totals and per-post insights from the Graph API."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from postpilot import secrets
from postpilot.analytics.base import PlatformMetrics, as_int, date_range
from postpilot.analytics.report360 import PostMetric
from postpilot.models import Platform
from postpilot.platforms import _meta
from postpilot.platforms._http import Http, wrap_error
from postpilot.platforms.base import PlatformError

METRICS = ["reach", "views", "likes", "comments", "shares", "saves", "total_interactions"]
MAX_DAYS = 30


def _unix(d: date, end_of_day: bool = False) -> int:
    t = time(23, 59, 59) if end_of_day else time(0, 0, 0)
    return int(datetime.combine(d, t, tzinfo=timezone.utc).timestamp())


def fetch_instagram_metrics(
    days: int = 28, http: Http | None = None, today: date | None = None
) -> PlatformMetrics:
    """Reach, views, likes and comments for the connected Instagram account.

    Meta limits one insights query to 30 days, so longer ranges are clamped.
    """
    clamped = min(days, MAX_DAYS)
    start, end = date_range(clamped, today)
    creds = secrets.get_secret(Platform.INSTAGRAM.value)
    if not creds or not creds.get("ig_user_id") or not creds.get("page_token"):
        raise PlatformError("Instagram is not connected. Run 'postpilot connect instagram'.")
    client = http or Http()
    client.add_secret(creds.get("page_token"), creds.get("app_secret"))
    headers, params = _meta.auth(creds["page_token"], creds.get("app_secret"))
    try:
        data = client.json(
            "GET",
            _meta.graph_url(f"{creds['ig_user_id']}/insights"),
            headers=headers,
            params={
                **params,
                "metric": ",".join(METRICS),
                "period": "day",
                "metric_type": "total_value",
                "since": str(_unix(start)),
                "until": str(_unix(end + timedelta(days=1))),
            },
        ).get("data", [])
    except Exception as exc:
        raise wrap_error(exc, "Instagram analytics failed", client.secrets) from None

    values: dict[str, Any] = {}
    for item in data:
        name = item.get("name")
        total = (item.get("total_value") or {}).get("value")
        if total is None and item.get("values"):
            total = sum(as_int(v.get("value")) or 0 for v in item["values"])
        values[name] = total
    extra: dict[str, Any] = {
        "shares": as_int(values.get("shares")),
        "saves": as_int(values.get("saves")),
        "total_interactions": as_int(values.get("total_interactions")),
    }
    if clamped != days:
        extra["note"] = f"Instagram insights cover at most {MAX_DAYS} days; showing the last {MAX_DAYS}."
    return PlatformMetrics(
        platform=Platform.INSTAGRAM,
        days=clamped,
        start=start,
        end=end,
        views=as_int(values.get("views")),
        likes=as_int(values.get("likes")),
        comments=as_int(values.get("comments")),
        reach=as_int(values.get("reach")),
        extra=extra,
    )


FEED_METRICS = ["reach", "views", "likes", "comments", "shares", "saved", "total_interactions"]
REEL_METRICS = [*FEED_METRICS, "ig_reels_video_view_total_time"]
MAX_MEDIA = 100
MEDIA_FIELDS = "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count"


def _parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00").replace("+0000", "+00:00"))
    except ValueError:
        return None


def fetch_instagram_post_metrics(
    days: int = 28, http: Http | None = None, limit: int = 50, now: datetime | None = None
) -> list[PostMetric]:
    """Per-post numbers for your Instagram feed posts and Reels from the last ``days`` days.

    Lists media with ``GET /{ig-user-id}/media``, then reads ``GET /{media-id}/insights``
    for each one. Stories are skipped (their insights expire after 24 hours). When the
    insights call fails for one post, its public like and comment counts are used.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    creds = secrets.get_secret(Platform.INSTAGRAM.value)
    if not creds or not creds.get("ig_user_id") or not creds.get("page_token"):
        raise PlatformError("Instagram is not connected. Run 'postpilot connect instagram'.")
    client = http or Http()
    client.add_secret(creds.get("page_token"), creds.get("app_secret"))
    headers, params = _meta.auth(creds["page_token"], creds.get("app_secret"))
    ig = creds["ig_user_id"]
    try:
        account = client.json(
            "GET", _meta.graph_url(ig), headers=headers, params={**params, "fields": "followers_count"}
        )
        media = client.json(
            "GET",
            _meta.graph_url(f"{ig}/media"),
            headers=headers,
            params={
                **params,
                "fields": MEDIA_FIELDS,
                "limit": str(max(1, min(limit, MAX_MEDIA))),
            },
        ).get("data", [])
    except Exception as exc:
        raise wrap_error(exc, "Instagram per-post stats failed", client.secrets) from None

    followers = as_int(account.get("followers_count"))
    out: list[PostMetric] = []
    for item in media:
        published = _parse_ts(item.get("timestamp"))
        if published is None or published < cutoff or item.get("media_product_type") == "STORY":
            continue
        is_reel = item.get("media_product_type") == "REELS"
        values: dict[str, int] = {}
        try:
            data = client.json(
                "GET",
                _meta.graph_url(f"{item['id']}/insights"),
                headers=headers,
                params={**params, "metric": ",".join(REEL_METRICS if is_reel else FEED_METRICS)},
            ).get("data", [])
            for entry in data:
                raw = (entry.get("total_value") or {}).get("value")
                if raw is None and entry.get("values"):
                    raw = entry["values"][0].get("value")
                values[entry.get("name")] = as_int(raw) or 0
        except Exception:  # noqa: BLE001 - fall back to the public counts on the media object
            values = {}
        caption = (item.get("caption") or "").strip().splitlines()
        out.append(
            PostMetric(
                platform=Platform.INSTAGRAM,
                post_id=str(item["id"]),
                published_at=published,
                captured_at=now,
                title=(caption[0] if caption else "")[:120],
                url=item.get("permalink"),
                views=values.get("views", 0),
                reach=values.get("reach", 0),
                likes=values.get("likes", as_int(item.get("like_count")) or 0),
                comments=values.get("comments", as_int(item.get("comments_count")) or 0),
                shares=values.get("shares", 0),
                saves=values.get("saved", 0),
                watch_time_s=values.get("ig_reels_video_view_total_time", 0) / 1000,
                followers_total=followers,
            )
        )
    return out
