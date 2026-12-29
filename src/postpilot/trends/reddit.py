"""Reddit hot posts through the official OAuth API (application-only, optional)."""

from __future__ import annotations

import math
from collections.abc import Sequence

import httpx

from postpilot import __version__
from postpilot.models import TrendItem
from postpilot.trends import _common
from postpilot.trends._common import (
    DEFAULT_TIMEOUT,
    TrendError,
    TrendSourceUnavailable,
    rank_score,
    request_with_retry,
)

SOURCE = "reddit"
TOKEN_URL = "https://www.reddit.com/api/v1/access_token"  # noqa: S105 - endpoint URL  # nosec B105
API_BASE = "https://oauth.reddit.com"
USER_AGENT = f"python:postpilot360:{__version__}"
DEFAULT_SUBREDDITS = ("india", "technology")


class RedditClient:
    """Minimal app-only Reddit client. The access token lives in memory only."""

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        *,
        http: httpx.Client | None = None,
        user_agent: str = USER_AGENT,
        max_retries: int = 3,
    ) -> None:
        self._client_id = client_id or _common.get_secret("reddit", "client_id")
        self._client_secret = client_secret or _common.get_secret("reddit", "client_secret")
        if not self._client_id or not self._client_secret:
            raise TrendSourceUnavailable(
                "Reddit is optional and not connected: store 'client_id' and 'client_secret' "
                "under service 'reddit' to enable it."
            )
        self._own_http = http is None
        self._http = http or httpx.Client(timeout=DEFAULT_TIMEOUT)
        self._user_agent = user_agent
        self._max_retries = max_retries
        self._token: str | None = None

    def __repr__(self) -> str:
        return "RedditClient(connected=True)"

    def close(self) -> None:
        if self._own_http:
            self._http.close()

    def __enter__(self) -> RedditClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def _secrets(self) -> list[str | None]:
        return [self._client_id, self._client_secret, self._token]

    def _authenticate(self) -> str:
        resp = request_with_retry(
            self._http,
            "POST",
            TOKEN_URL,
            data={"grant_type": "client_credentials"},
            auth=(self._client_id or "", self._client_secret or ""),
            headers={"User-Agent": self._user_agent},
            max_retries=self._max_retries,
            secrets=self._secrets,
        )
        token = resp.json().get("access_token")
        if not token:
            raise TrendError("Reddit did not return an access token; check the app credentials")
        self._token = token
        return token

    def hot(self, subreddit: str, limit: int = 25) -> list[dict]:
        token = self._token or self._authenticate()
        name = subreddit.strip().removeprefix("r/").strip("/")
        if not name.replace("_", "").isalnum():
            raise TrendError(f"invalid subreddit name: {subreddit!r}")
        resp = request_with_retry(
            self._http,
            "GET",
            f"{API_BASE}/r/{name}/hot",
            params={"limit": max(1, min(int(limit), 100)), "raw_json": 1},
            headers={"Authorization": f"Bearer {token}", "User-Agent": self._user_agent},
            max_retries=self._max_retries,
            secrets=self._secrets,
        )
        children = resp.json().get("data", {}).get("children", [])
        return [c.get("data", {}) for c in children if isinstance(c, dict)]

    def search(self, query: str, limit: int = 25, time_filter: str = "week") -> list[dict]:
        """Public posts matching ``query`` across Reddit, newest first (used by social listening)."""
        if not query.strip() or len(query) > 256:
            raise TrendError("Reddit search needs a query of 1 to 256 characters")
        if time_filter not in {"hour", "day", "week", "month", "year", "all"}:
            raise TrendError("time_filter must be hour, day, week, month, year or all")
        token = self._token or self._authenticate()
        resp = request_with_retry(
            self._http,
            "GET",
            f"{API_BASE}/search",
            params={"q": query, "sort": "new", "t": time_filter, "limit": max(1, min(int(limit), 100)),
                    "raw_json": 1, "type": "link"},
            headers={"Authorization": f"Bearer {token}", "User-Agent": self._user_agent},
            max_retries=self._max_retries,
            secrets=self._secrets,
        )
        children = resp.json().get("data", {}).get("children", [])
        return [c.get("data", {}) for c in children if isinstance(c, dict)]


def fetch_hot(
    subreddits: Sequence[str] | None = None,
    limit: int = 25,
    *,
    client: RedditClient | None = None,
    region: str = "IN",
) -> list[TrendItem]:
    """Hot posts across subreddits, skipping stickied and NSFW posts, scored by rank and engagement."""
    subs = list(subreddits or _common.setting("reddit_subreddits", DEFAULT_SUBREDDITS))
    own = client is None
    client = client or RedditClient()
    items: list[TrendItem] = []
    try:
        for sub in subs:
            posts = [p for p in client.hot(sub, limit) if not p.get("stickied") and not p.get("over_18")]
            engagement = [
                math.log10(int(p.get("ups") or 0) + int(p.get("num_comments") or 0) + 1) for p in posts
            ]
            max_eng = max(engagement, default=0.0) or 1.0
            for i, post in enumerate(posts):
                title = (post.get("title") or "").strip()
                if not title:
                    continue
                score = 0.5 * rank_score(i, len(posts)) + 0.5 * engagement[i] / max_eng
                permalink = post.get("permalink") or ""
                items.append(
                    TrendItem(
                        source=SOURCE,
                        title=title,
                        url=f"https://www.reddit.com{permalink}" if permalink else post.get("url"),
                        score=round(min(1.0, score), 4),
                        region=region,
                        category=f"r/{post.get('subreddit') or sub}",
                        meta={
                            "rank": i + 1,
                            "subreddit": post.get("subreddit") or sub,
                            "ups": int(post.get("ups") or 0),
                            "num_comments": int(post.get("num_comments") or 0),
                            "created_utc": post.get("created_utc"),
                            "flair": post.get("link_flair_text"),
                        },
                    )
                )
    finally:
        if own:
            client.close()
    return items
