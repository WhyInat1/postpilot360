"""Google Trends daily trending searches from the official RSS feed."""

from __future__ import annotations

import html
import math
import re
from calendar import timegm
from urllib.parse import quote_plus

import feedparser
import httpx

from postpilot.models import TrendItem
from postpilot.trends._common import DEFAULT_TIMEOUT, TrendError, rank_score, request_with_retry

SOURCE = "google_trends"
RSS_URL = "https://trends.google.com/trending/rss"
USER_AGENT = "postpilot360"

_ITEM_RE = re.compile(r"<item\b.*?</item>", re.S)
_NEWS_RE = re.compile(r"<ht:news_item>(.*?)</ht:news_item>", re.S)
_TAG_RE = {
    name: re.compile(rf"<ht:news_item_{name}>(.*?)</ht:news_item_{name}>", re.S)
    for name in ("title", "url", "source")
}


def parse_traffic(value: str | None) -> int:
    """'20,000+' -> 20000, '2K+' -> 2000, '1M+' -> 1000000."""
    if not value:
        return 0
    text = value.strip().upper().replace(",", "").rstrip("+")
    mult = 1
    if text.endswith("K"):
        mult, text = 1_000, text[:-1]
    elif text.endswith("M"):
        mult, text = 1_000_000, text[:-1]
    try:
        return int(float(text) * mult)
    except ValueError:
        return 0


def _strip_cdata(text: str) -> str:
    text = text.strip()
    if text.startswith("<![CDATA[") and text.endswith("]]>"):
        text = text[9:-3]
    return html.unescape(text).strip()


def _news_items(raw_item: str) -> list[dict[str, str]]:
    news = []
    for block in _NEWS_RE.findall(raw_item):
        entry = {}
        for name, pattern in _TAG_RE.items():
            m = pattern.search(block)
            if m:
                entry[name] = _strip_cdata(m.group(1))
        if entry.get("title"):
            news.append(entry)
    return news[:5]


def parse_rss(xml: str, geo: str = "IN") -> list[TrendItem]:
    """Turn the RSS document into TrendItems scored by rank (50%) and log traffic (50%)."""
    feed = feedparser.parse(xml)
    entries = list(feed.entries)
    raw_items = _ITEM_RE.findall(xml)
    traffic = [parse_traffic(e.get("ht_approx_traffic")) for e in entries]
    max_log = max((math.log10(t + 1) for t in traffic), default=0.0) or 1.0
    items: list[TrendItem] = []
    for i, entry in enumerate(entries):
        title = (entry.get("title") or "").strip()
        if not title:
            continue
        news = _news_items(raw_items[i]) if i < len(raw_items) else []
        published = entry.get("published_parsed")
        published_at = timegm(published) if published else None
        score = 0.5 * rank_score(i, len(entries)) + 0.5 * (math.log10(traffic[i] + 1) / max_log)
        url = news[0].get("url") if news else None
        items.append(
            TrendItem(
                source=SOURCE,
                title=title,
                url=url or f"https://trends.google.com/trends/explore?geo={geo}&q={quote_plus(title)}",
                score=round(min(1.0, score), 4),
                region=geo,
                meta={
                    "rank": i + 1,
                    "approx_traffic": traffic[i],
                    "published_at": published_at,
                    "news": news,
                    "picture": entry.get("ht_picture"),
                },
            )
        )
    return items


def fetch_daily(
    geo: str = "IN",
    *,
    client: httpx.Client | None = None,
    max_retries: int = 3,
) -> list[TrendItem]:
    """Download and parse today's trending searches for a country code."""
    own = client is None
    client = client or httpx.Client(timeout=DEFAULT_TIMEOUT, headers={"User-Agent": USER_AGENT})
    try:
        resp = request_with_retry(client, "GET", RSS_URL, params={"geo": geo}, max_retries=max_retries)
    finally:
        if own:
            client.close()
    items = parse_rss(resp.text, geo=geo)
    if not items and "<rss" not in resp.text[:500]:
        raise TrendError("Google Trends returned something that is not an RSS feed")
    return items
