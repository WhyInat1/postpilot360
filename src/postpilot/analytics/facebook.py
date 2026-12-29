"""Facebook Page video numbers from the Graph API.

``GET /{page-id}/videos`` lists the Page's videos, then ``GET /{video-id}/video_insights``
reads lifetime numbers for each. Video insights need the ``read_insights`` (or
``pages_read_engagement``) permission on the Page token. Without it the public like and
comment counts on the video object are used and a note explains what is missing.

Meta has retired several impression metrics in favour of "views"; whichever of the two
the API returns is used.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from postpilot import secrets
from postpilot.analytics.base import as_int
from postpilot.analytics.report360 import PostMetric
from postpilot.models import Platform
from postpilot.platforms import _meta
from postpilot.platforms._http import Http, HttpError, wrap_error
from postpilot.platforms.base import PlatformError

MAX_VIDEOS = 100
VIDEO_FIELDS = (
    "id,title,description,created_time,permalink_url,"
    "likes.summary(true).limit(0),comments.summary(true).limit(0)"
)
PERMISSION_CODES = {10, 200, 190}  # missing permission, permission error, token problem


def _parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00").replace("+0000", "+00:00"))
    except ValueError:
        return None


def _permalink(value: Any) -> str | None:
    """Graph returns video permalinks as paths ("/page/videos/123/"); make them full URLs."""
    if not value:
        return None
    text = str(value)
    return f"https://www.facebook.com{text}" if text.startswith("/") else text


def _summary_count(item: dict[str, Any], edge: str) -> int:
    return as_int(((item.get(edge) or {}).get("summary") or {}).get("total_count")) or 0


def _insight_values(data: list[dict[str, Any]]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for entry in data:
        raw = entry.get("values") or []
        values[str(entry.get("name"))] = raw[0].get("value") if raw else None
    return values


def _map_insights(values: dict[str, Any]) -> dict[str, int | float]:
    actions = values.get("total_video_stories_by_action_type") or {}
    reactions = values.get("total_video_reactions_by_type_total") or {}
    out: dict[str, int | float] = {}
    views = values.get("total_video_views")
    if views is None:
        views = values.get("post_video_views")
    if views is not None:
        out["views"] = as_int(views) or 0
    impressions = values.get("total_video_impressions")
    if impressions is None:
        impressions = values.get("total_video_views")
    if impressions is not None:
        out["impressions"] = as_int(impressions) or 0
    reach = values.get("total_video_impressions_unique")
    if reach is None:
        reach = values.get("total_video_views_unique")
    if reach is not None:
        out["reach"] = as_int(reach) or 0
    watch_ms = values.get("total_video_view_total_time")
    if watch_ms is not None:
        out["watch_time_s"] = (as_int(watch_ms) or 0) / 1000
    if isinstance(reactions, dict) and reactions:
        out["likes"] = sum(as_int(v) or 0 for v in reactions.values())
    if isinstance(actions, dict):
        if "share" in actions:
            out["shares"] = as_int(actions.get("share")) or 0
        if "comment" in actions:
            out["comments"] = as_int(actions.get("comment")) or 0
        if "likes" not in out and "like" in actions:
            out["likes"] = as_int(actions.get("like")) or 0
    return out


def fetch_facebook_post_metrics(
    days: int = 28,
    http: Http | None = None,
    limit: int = 50,
    now: datetime | None = None,
    notes: list[str] | None = None,
) -> list[PostMetric]:
    """Per-video numbers for the connected Facebook Page over the last ``days`` days."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    creds = secrets.get_secret(Platform.FACEBOOK.value)
    if not creds or not creds.get("page_id") or not creds.get("page_token"):
        raise PlatformError("Facebook is not connected. Run 'postpilot connect facebook'.")
    client = http or Http()
    client.add_secret(creds.get("page_token"), creds.get("app_secret"), creds.get("user_token"))
    headers, params = _meta.auth(creds["page_token"], creds.get("app_secret"))
    page = creds["page_id"]
    try:
        videos = client.json(
            "GET",
            _meta.graph_url(f"{page}/videos"),
            headers=headers,
            params={
                **params,
                "fields": VIDEO_FIELDS,
                "since": str(int(cutoff.timestamp())),
                "limit": str(max(1, min(limit, MAX_VIDEOS))),
            },
        ).get("data", [])
    except Exception as exc:
        raise wrap_error(exc, "Facebook per-video stats failed", client.secrets) from None
    followers: int | None = None
    try:
        info = client.json(
            "GET", _meta.graph_url(page), headers=headers, params={**params, "fields": "followers_count"}
        )
        followers = as_int(info.get("followers_count"))
    except Exception:  # noqa: BLE001 - follower count is a nice-to-have
        followers = None

    out: list[PostMetric] = []
    insights_denied = False
    for item in videos:
        published = _parse_ts(item.get("created_time"))
        if published is None or published < cutoff:
            continue
        mapped: dict[str, int | float] = {}
        if not insights_denied:
            try:
                data = client.json(
                    "GET",
                    _meta.graph_url(f"{item['id']}/video_insights"),
                    headers=headers,
                    params={**params, "period": "lifetime"},
                ).get("data", [])
                mapped = _map_insights(_insight_values(data))
            except HttpError as exc:
                if _meta.graph_error_code(exc.payload) in PERMISSION_CODES or exc.status_code == 403:
                    insights_denied = True
            except Exception:  # noqa: BLE001 - one video failing keeps the public counts
                mapped = {}
        title = (item.get("title") or (item.get("description") or "").strip().split("\n")[0])[:120]
        out.append(
            PostMetric(
                platform=Platform.FACEBOOK,
                post_id=str(item["id"]),
                published_at=published,
                captured_at=now,
                title=title,
                url=_permalink(item.get("permalink_url")),
                impressions=int(mapped.get("impressions", 0)),
                views=int(mapped.get("views", 0)),
                reach=int(mapped.get("reach", 0)),
                likes=int(mapped.get("likes", _summary_count(item, "likes"))),
                comments=int(mapped.get("comments", _summary_count(item, "comments"))),
                shares=int(mapped.get("shares", 0)),
                watch_time_s=float(mapped.get("watch_time_s", 0.0)),
                followers_total=followers,
            )
        )
    if insights_denied and notes is not None:
        notes.append(
            "Facebook video insights need the read_insights permission on the Page token; "
            "showing public like and comment counts only."
        )
    return out
