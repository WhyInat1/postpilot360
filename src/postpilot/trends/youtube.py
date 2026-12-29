"""YouTube trending videos (videos.list chart=mostPopular) as TrendItems."""

from __future__ import annotations

import math
from typing import Any

from postpilot.models import TrendItem
from postpilot.trends import _common
from postpilot.trends._common import TrendError, TrendSourceUnavailable, rank_score

SOURCE = "youtube"
SECRET_SERVICES = ("youtube_trends", "youtube")


def _api_key() -> str | None:
    for service in SECRET_SERVICES:
        key = _common.get_secret(service, "api_key")
        if key:
            return key
    return None


def _oauth_service() -> Any:
    """Reuse the connected YouTube account (youtube.readonly scope) when no API key is stored."""
    try:
        from postpilot.platforms.youtube import YouTubePublisher

        publisher = YouTubePublisher()
        if publisher.is_connected():
            return publisher.service()
    except Exception:  # nosec B110 - any problem here just means OAuth is not usable for trends
        return None
    return None


def build_service(api_key: str | None = None, credentials: Any = None) -> Any:
    """Build a YouTube Data API v3 client from an API key, OAuth credentials or the connected account."""
    from googleapiclient.discovery import build

    if credentials is not None:
        return build("youtube", "v3", credentials=credentials, cache_discovery=False)
    key = api_key or _api_key()
    if key:
        return build("youtube", "v3", developerKey=key, cache_discovery=False)
    service = _oauth_service()
    if service is not None:
        return service
    raise TrendSourceUnavailable(
        "YouTube trends need an API key or a connected YouTube account: run `postpilot connect youtube` "
        "or store a key under service 'youtube_trends', key 'api_key'."
    )


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def fetch_trending(
    region: str = "IN",
    max_results: int = 25,
    category_id: str | None = None,
    *,
    service: Any = None,
    api_key: str | None = None,
    credentials: Any = None,
) -> list[TrendItem]:
    """Return the most popular videos for a region, scored by rank (70%) and view count (30%)."""
    if service is None:
        service = build_service(api_key=api_key, credentials=credentials)
    params: dict[str, Any] = {
        "part": "snippet,statistics,contentDetails",
        "chart": "mostPopular",
        "regionCode": region,
        "maxResults": max(1, min(int(max_results), 50)),
    }
    if category_id:
        params["videoCategoryId"] = category_id
    try:
        response = service.videos().list(**params).execute()
    except Exception as exc:
        status = getattr(getattr(exc, "resp", None), "status", None)
        detail = f"HTTP {status}" if status else type(exc).__name__
        raise TrendError(f"YouTube trending request failed ({detail})") from None

    videos = response.get("items", []) or []
    views = [_to_int(v.get("statistics", {}).get("viewCount")) for v in videos]
    max_log = max((math.log10(v + 1) for v in views), default=0.0) or 1.0
    items: list[TrendItem] = []
    for i, video in enumerate(videos):
        snippet = video.get("snippet", {}) or {}
        stats = video.get("statistics", {}) or {}
        vid = video.get("id")
        title = (snippet.get("title") or "").strip()
        if not title or not vid:
            continue
        view_score = math.log10(views[i] + 1) / max_log
        score = round(0.7 * rank_score(i, len(videos)) + 0.3 * view_score, 4)
        items.append(
            TrendItem(
                source=SOURCE,
                title=title,
                url=f"https://www.youtube.com/watch?v={vid}",
                score=min(1.0, score),
                region=region,
                category=snippet.get("categoryId"),
                meta={
                    "video_id": vid,
                    "rank": i + 1,
                    "channel": snippet.get("channelTitle"),
                    "published_at": snippet.get("publishedAt"),
                    "views": views[i],
                    "likes": _to_int(stats.get("likeCount")),
                    "comments": _to_int(stats.get("commentCount")),
                    "tags": list(snippet.get("tags") or [])[:20],
                    "description": (snippet.get("description") or "")[:500],
                    "duration": (video.get("contentDetails") or {}).get("duration"),
                },
            )
        )
    return items
