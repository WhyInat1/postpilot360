"""LinkedIn organization post numbers from the Community Management API.

* ``GET /rest/posts?q=author`` lists the Page's posts (needs ``r_organization_social``).
* ``GET /rest/organizationalEntityShareStatistics`` returns impressions, unique
  impressions, clicks, likes, comments and shares per post (needs the member to be a Page
  admin and the ``r_organization_admin`` or ``rw_organization_admin`` permission).
* ``GET /rest/networkSizes/{org}`` gives the follower count.
* ``GET /rest/videoAnalytics`` adds video views when the API allows it.

LinkedIn does not offer post analytics for personal profiles to general apps, so only an
organization connected with ``postpilot connect linkedin`` is measured. Missing permissions
never raise: the numbers that could be read are returned with a note.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from postpilot.analytics.base import as_int
from postpilot.analytics.report360 import PostMetric
from postpilot.models import Platform
from postpilot.platforms._http import Http, HttpError, wrap_error
from postpilot.platforms.base import PlatformError

API = "https://api.linkedin.com"
MAX_POSTS = 100
STATS_BATCH = 20


def _enc(urn: str) -> str:
    return quote(urn, safe="")


def _list_param(urns: list[str]) -> str:
    return "List(" + ",".join(_enc(u) for u in urns) + ")"


def _post_text(post: dict[str, Any]) -> str:
    text = str(post.get("commentary") or "").strip().splitlines()
    return (text[0] if text else "")[:120]


def _ms(value: Any) -> datetime | None:
    ms = as_int(value)
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc) if ms else None


def fetch_linkedin_post_metrics(
    days: int = 28,
    http: Http | None = None,
    limit: int = 50,
    now: datetime | None = None,
    notes: list[str] | None = None,
    publisher: Any = None,
) -> list[PostMetric]:
    """Per-post numbers for the connected LinkedIn organization over the last ``days`` days."""
    from postpilot.platforms.linkedin import LinkedInPublisher

    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    client = http or Http()
    pub = publisher or LinkedInPublisher(http=client)
    creds = pub._creds()  # refreshes the token when needed
    org = creds.get("organization_urn")
    if not org:
        if notes is not None:
            notes.append(
                "LinkedIn shares post analytics for organization Pages only. Connect a Page with "
                "'postpilot connect linkedin' to measure it; personal profile numbers stay in the app."
            )
        return []
    headers = pub._headers(creds["access_token"], json_body=False)
    try:
        listing = client.json(
            "GET",
            f"{API}/rest/posts?author={_enc(org)}&q=author&count={max(1, min(limit, MAX_POSTS))}"
            "&sortBy=LAST_MODIFIED",
            headers={**headers, "X-RestLi-Method": "FINDER"},
        )
    except HttpError as exc:
        if exc.status_code == 403:
            raise PlatformError(
                "LinkedIn refused to list the Page's posts: the app needs r_organization_social "
                "(Community Management API) and the member must be a Page admin."
            ) from None
        raise wrap_error(exc, "LinkedIn post list failed", client.secrets) from None
    except Exception as exc:
        raise wrap_error(exc, "LinkedIn post list failed", client.secrets) from None

    posts = []
    for post in listing.get("elements", []):
        published = _ms(post.get("publishedAt") or post.get("createdAt"))
        if published is None or published < cutoff or post.get("lifecycleState") not in (None, "PUBLISHED"):
            continue
        posts.append((post, published))

    stats: dict[str, dict[str, Any]] = {}
    stats_denied = False
    urns = [str(p["id"]) for p, _ in posts if p.get("id")]
    for i in range(0, len(urns), STATS_BATCH):
        batch = urns[i : i + STATS_BATCH]
        shares = [u for u in batch if u.startswith("urn:li:share:")]
        ugc = [u for u in batch if u.startswith("urn:li:ugcPost:")]
        query = f"q=organizationalEntity&organizationalEntity={_enc(org)}"
        if shares:
            query += f"&shares={_list_param(shares)}"
        if ugc:
            query += f"&ugcPosts={_list_param(ugc)}"
        try:
            data = client.json(
                "GET", f"{API}/rest/organizationalEntityShareStatistics?{query}", headers=headers
            )
        except HttpError as exc:
            if exc.status_code in (401, 403):
                stats_denied = True
                break
            raise wrap_error(exc, "LinkedIn post statistics failed", client.secrets) from None
        for el in data.get("elements", []):
            key = el.get("share") or el.get("ugcPost")
            if key:
                stats[str(key)] = el.get("totalShareStatistics") or {}

    followers: int | None = None
    try:
        size = client.json(
            "GET", f"{API}/rest/networkSizes/{_enc(org)}?edgeType=COMPANY_FOLLOWED_BY_MEMBER", headers=headers
        )
        followers = as_int(size.get("firstDegreeSize"))
    except Exception:  # noqa: BLE001 - follower count is optional
        followers = None

    out: list[PostMetric] = []
    for post, published in posts:
        urn = str(post.get("id", ""))
        s = stats.get(urn, {})
        views = 0
        media_id = str(((post.get("content") or {}).get("media") or {}).get("id", ""))
        if media_id.startswith("urn:li:video:") and not stats_denied:
            views = _video_views(client, headers, urn)
        out.append(
            PostMetric(
                platform=Platform.LINKEDIN,
                post_id=urn,
                published_at=published,
                captured_at=now,
                title=_post_text(post),
                url=f"https://www.linkedin.com/feed/update/{urn}/",
                impressions=as_int(s.get("impressionCount")) or 0,
                reach=as_int(s.get("uniqueImpressionsCount")) or 0,
                views=views,
                likes=as_int(s.get("likeCount")) or 0,
                comments=as_int(s.get("commentCount")) or 0,
                shares=as_int(s.get("shareCount")) or 0,
                clicks=as_int(s.get("clickCount")) or 0,
                followers_total=followers,
            )
        )
    if stats_denied and notes is not None:
        notes.append(
            "LinkedIn post statistics need the r_organization_admin permission and a Page admin "
            "login; posts are listed without impressions or engagement."
        )
    return out


def _video_views(client: Http, headers: dict[str, str], urn: str) -> int:
    try:
        data = client.json(
            "GET",
            f"{API}/rest/videoAnalytics?q=entity&entity={_enc(urn)}&type=VIDEO_VIEW&aggregation=ALL",
            headers=headers,
            retries=1,
        )
    except Exception:  # noqa: BLE001 - views are optional
        return 0
    return sum(as_int(el.get("value")) or 0 for el in data.get("elements", []))
