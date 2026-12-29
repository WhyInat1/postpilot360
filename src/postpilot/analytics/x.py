"""X post numbers from API v2 (your own posts only).

* ``GET /2/users/me`` gives your user id and follower count (``users.read``).
* ``GET /2/users/{id}/tweets`` lists your recent posts with ``public_metrics``
  (impressions, likes, replies, reposts, quotes, bookmarks) and, for posts under 30 days
  old, ``non_public_metrics`` (link clicks). Video views come from the attached media.

Reading posts depends on your X API plan. When the plan does not include it, the error
says so instead of failing silently.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from postpilot.analytics.base import as_int
from postpilot.analytics.report360 import PostMetric
from postpilot.models import Platform
from postpilot.platforms._http import Http, HttpError, wrap_error
from postpilot.platforms.base import PlatformError

API = "https://api.x.com"
NON_PUBLIC_DAYS = 30
BASE_FIELDS = "created_at,public_metrics,text,attachments"


def _parse_ts(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def _plan_error(exc: HttpError, what: str) -> PlatformError:
    return PlatformError(
        f"X refused to {what} (HTTP {exc.status_code}). Reading posts needs an X API plan that "
        "includes user timeline reads and the tweet.read and users.read scopes; check your plan "
        "in the X developer portal."
    )


def fetch_x_post_metrics(
    days: int = 28,
    http: Http | None = None,
    limit: int = 100,
    now: datetime | None = None,
    notes: list[str] | None = None,
    publisher: Any = None,
) -> list[PostMetric]:
    """Per-post numbers for your own X posts over the last ``days`` days (replies and reposts skipped)."""
    from postpilot.platforms.x import XPublisher

    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    client = http or Http()
    pub = publisher or XPublisher(http=client)
    creds = pub._creds()  # refreshes the two-hour token when needed
    headers = {"Authorization": f"Bearer {creds['access_token']}"}
    try:
        me = client.json(
            "GET", f"{API}/2/users/me", headers=headers, params={"user.fields": "public_metrics"}
        ).get("data") or {}
    except HttpError as exc:
        if exc.status_code in (401, 403):
            raise _plan_error(exc, "read your account") from None
        raise wrap_error(exc, "X account lookup failed", client.secrets) from None
    user_id = me.get("id")
    if not user_id:
        raise PlatformError("X did not return your user id.")
    followers = as_int((me.get("public_metrics") or {}).get("followers_count"))

    fields = BASE_FIELDS + (",non_public_metrics" if days <= NON_PUBLIC_DAYS else "")
    params = {
        "max_results": str(max(5, min(limit, 100))),
        "start_time": cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "exclude": "retweets,replies",
        "tweet.fields": fields,
        "expansions": "attachments.media_keys",
        "media.fields": "public_metrics,type",
    }
    url = f"{API}/2/users/{user_id}/tweets"
    try:
        page = client.json("GET", url, headers=headers, params=params)
    except HttpError as exc:
        if exc.status_code == 400 and "non_public_metrics" in fields:
            params["tweet.fields"] = BASE_FIELDS
            if notes is not None:
                notes.append("X did not return private metrics (link clicks); public numbers only.")
            try:
                page = client.json("GET", url, headers=headers, params=params)
            except HttpError as exc2:
                raise wrap_error(exc2, "X post list failed", client.secrets) from None
        elif exc.status_code in (401, 403):
            raise _plan_error(exc, "list your posts") from None
        else:
            raise wrap_error(exc, "X post list failed", client.secrets) from None

    media_views = {
        str(m.get("media_key")): as_int((m.get("public_metrics") or {}).get("view_count")) or 0
        for m in (page.get("includes") or {}).get("media", [])
    }
    out: list[PostMetric] = []
    for tweet in page.get("data", []) or []:
        published = _parse_ts(tweet.get("created_at"))
        if published is None or published < cutoff:
            continue
        pm = tweet.get("public_metrics") or {}
        npm = tweet.get("non_public_metrics") or {}
        keys = (tweet.get("attachments") or {}).get("media_keys") or []
        text = str(tweet.get("text") or "").strip().splitlines()
        out.append(
            PostMetric(
                platform=Platform.X,
                post_id=str(tweet["id"]),
                published_at=published,
                captured_at=now,
                title=(text[0] if text else "")[:120],
                url=f"https://x.com/i/web/status/{tweet['id']}",
                impressions=as_int(npm.get("impression_count") or pm.get("impression_count")) or 0,
                views=sum(media_views.get(str(k), 0) for k in keys),
                likes=as_int(pm.get("like_count")) or 0,
                comments=as_int(pm.get("reply_count")) or 0,
                shares=(as_int(pm.get("retweet_count")) or 0) + (as_int(pm.get("quote_count")) or 0),
                saves=as_int(pm.get("bookmark_count")) or 0,
                clicks=as_int(npm.get("url_link_clicks")) or 0,
                followers_total=followers,
            )
        )
    return out
