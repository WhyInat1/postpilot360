"""YouTube numbers: channel totals (Analytics API v2) and per-video metrics (Data + Analytics APIs)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from postpilot.analytics.base import PlatformMetrics, as_int, date_range
from postpilot.analytics.report360 import PostMetric
from postpilot.models import Platform
from postpilot.platforms._http import wrap_error

METRICS = ["views", "estimatedMinutesWatched", "likes", "comments", "subscribersGained", "shares"]


def fetch_youtube_metrics(
    days: int = 28, publisher: Any = None, today: date | None = None
) -> PlatformMetrics:
    """Views, watch time, likes and comments for the connected channel."""
    from postpilot.platforms.youtube import YouTubePublisher

    start, end = date_range(days, today)
    pub = publisher or YouTubePublisher()
    try:
        service = pub.service("youtubeAnalytics", "v2")
        report = (
            service.reports()
            .query(
                ids="channel==MINE",
                startDate=start.isoformat(),
                endDate=end.isoformat(),
                metrics=",".join(METRICS),
            )
            .execute(num_retries=3)
        )
    except Exception as exc:
        raise wrap_error(exc, "YouTube analytics failed", getattr(pub, "_secrets", ())) from None

    headers = [h.get("name") for h in report.get("columnHeaders", [])]
    rows = report.get("rows") or []
    values: dict[str, Any] = dict(zip(headers, rows[0], strict=False)) if rows else {}
    minutes = values.get("estimatedMinutesWatched")
    return PlatformMetrics(
        platform=Platform.YOUTUBE,
        days=days,
        start=start,
        end=end,
        views=as_int(values.get("views", 0)),
        watch_time_minutes=float(minutes) if minutes is not None else 0.0,
        likes=as_int(values.get("likes", 0)),
        comments=as_int(values.get("comments", 0)),
        extra={
            "subscribers_gained": as_int(values.get("subscribersGained", 0)),
            "shares": as_int(values.get("shares", 0)),
        },
    )


POST_METRICS = ["views", "estimatedMinutesWatched", "likes", "comments", "shares", "subscribersGained"]
MAX_POST_VIDEOS = 200


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _recent_upload_ids(service: Any, max_videos: int) -> tuple[list[str], int | None]:
    """Video ids from the channel's uploads playlist (newest first) and the subscriber count."""
    channel = service.channels().list(part="contentDetails,statistics", mine=True).execute(num_retries=3)
    items = channel.get("items") or []
    if not items:
        return [], None
    subs = as_int((items[0].get("statistics") or {}).get("subscriberCount"))
    uploads = ((items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
    ids: list[str] = []
    token: str | None = None
    while uploads and len(ids) < max_videos:
        kwargs: dict[str, Any] = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if token:
            kwargs["pageToken"] = token
        page = service.playlistItems().list(**kwargs).execute(num_retries=3)
        for it in page.get("items", []):
            vid = (it.get("contentDetails") or {}).get("videoId")
            if vid:
                ids.append(vid)
        token = page.get("nextPageToken")
        if not token:
            break
    return ids[:max_videos], subs


def fetch_youtube_post_metrics(
    days: int = 28,
    video_ids: list[str] | None = None,
    publisher: Any = None,
    max_videos: int = 50,
    now: datetime | None = None,
) -> list[PostMetric]:
    """Per-video numbers for your own videos published in the last ``days`` days.

    Views, likes and comments come from the Data API (``videos.list`` statistics, lifetime
    totals). Watch time, shares and subscribers gained come from the Analytics API
    (``reports.query`` with ``dimensions=video``) from each video's publish date to today.
    If the Analytics call fails, the Data API numbers are still returned.
    """
    from postpilot.platforms.youtube import YouTubePublisher

    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    pub = publisher or YouTubePublisher()
    cap = max(1, min(max_videos, MAX_POST_VIDEOS))
    try:
        service = pub.service("youtube", "v3")
        subs: int | None = None
        if video_ids is None:
            ids, subs = _recent_upload_ids(service, cap)
        else:
            ids = [v for v in video_ids if v][:cap]
        videos: list[dict[str, Any]] = []
        for i in range(0, len(ids), 50):
            batch = ids[i : i + 50]
            res = service.videos().list(part="snippet,statistics", id=",".join(batch)).execute(num_retries=3)
            videos.extend(res.get("items", []))
    except Exception as exc:
        raise wrap_error(exc, "YouTube per-video stats failed", getattr(pub, "_secrets", ())) from None

    rows: dict[str, PostMetric] = {}
    for v in videos:
        sn, st = v.get("snippet") or {}, v.get("statistics") or {}
        published = _parse_time(sn.get("publishedAt"))
        if published is None or (video_ids is None and published < cutoff):
            continue
        vid = str(v.get("id"))
        rows[vid] = PostMetric(
            platform=Platform.YOUTUBE,
            post_id=vid,
            published_at=published,
            captured_at=now,
            title=str(sn.get("title", "")),
            url=f"https://www.youtube.com/watch?v={vid}",
            views=as_int(st.get("viewCount")) or 0,
            likes=as_int(st.get("likeCount")) or 0,
            comments=as_int(st.get("commentCount")) or 0,
            followers_total=subs,
        )
    if not rows:
        return []

    start = min(m.published_at for m in rows.values()).date()
    try:
        report = (
            pub.service("youtubeAnalytics", "v2")
            .reports()
            .query(
                ids="channel==MINE",
                startDate=start.isoformat(),
                endDate=now.date().isoformat(),
                metrics=",".join(POST_METRICS),
                dimensions="video",
                filters="video==" + ",".join(rows),
                sort="-views",
                maxResults=200,
            )
            .execute(num_retries=3)
        )
    except Exception:  # noqa: BLE001 - per-video stats are still useful without watch time
        return list(rows.values())
    headers = [h.get("name") for h in report.get("columnHeaders", [])]
    for raw in report.get("rows") or []:
        values = dict(zip(headers, raw, strict=False))
        m = rows.get(str(values.get("video")))
        if m is None:
            continue
        minutes = values.get("estimatedMinutesWatched")
        m.watch_time_s = float(minutes) * 60 if minutes is not None else 0.0
        m.shares = as_int(values.get("shares")) or 0
        m.followers_gained = as_int(values.get("subscribersGained")) or 0
    return list(rows.values())
