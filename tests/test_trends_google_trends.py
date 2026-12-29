import httpx
import pytest
import respx

from postpilot.trends import _common, google_trends
from postpilot.trends._common import TrendError

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:atom="http://www.w3.org/2005/Atom" xmlns:ht="https://trends.google.com/trending/rss" version="2.0">
  <channel>
    <title>Daily Search Trends</title>
    <description>Recent searches</description>
    <link>https://trends.google.com/trending/rss?geo=IN</link>
    <item>
      <title>ind vs aus</title>
      <ht:approx_traffic>500,000+</ht:approx_traffic>
      <description></description>
      <link>https://trends.google.com/trending/rss?geo=IN</link>
      <pubDate>Tue, 29 Dec 2026 02:40:00 -0800</pubDate>
      <ht:picture>https://example.com/p1.jpg</ht:picture>
      <ht:news_item>
        <ht:news_item_title>India beat Australia &amp; level the series</ht:news_item_title>
        <ht:news_item_url>https://news.example.com/a</ht:news_item_url>
        <ht:news_item_source>Example News</ht:news_item_source>
      </ht:news_item>
      <ht:news_item>
        <ht:news_item_title><![CDATA[Match report: day 5]]></ht:news_item_title>
        <ht:news_item_url>https://news.example.com/b</ht:news_item_url>
        <ht:news_item_source>Other News</ht:news_item_source>
      </ht:news_item>
    </item>
    <item>
      <title>bharat mobility expo</title>
      <ht:approx_traffic>20K+</ht:approx_traffic>
      <pubDate>Tue, 29 Dec 2026 01:00:00 -0800</pubDate>
    </item>
    <item>
      <title>new year 2027</title>
      <ht:approx_traffic>2000+</ht:approx_traffic>
      <pubDate>Mon, 28 Dec 2026 23:00:00 -0800</pubDate>
    </item>
  </channel>
</rss>
"""


def test_parse_traffic():
    assert google_trends.parse_traffic("500,000+") == 500_000
    assert google_trends.parse_traffic("20K+") == 20_000
    assert google_trends.parse_traffic("1M+") == 1_000_000
    assert google_trends.parse_traffic("") == 0
    assert google_trends.parse_traffic("lots") == 0


def test_parse_rss_items_news_and_scores():
    items = google_trends.parse_rss(RSS, geo="IN")
    assert [i.title for i in items] == ["ind vs aus", "bharat mobility expo", "new year 2027"]
    first = items[0]
    assert first.source == "google_trends"
    assert first.score == 1.0
    assert first.meta["approx_traffic"] == 500_000
    assert first.meta["news"][0] == {
        "title": "India beat Australia & level the series",
        "url": "https://news.example.com/a",
        "source": "Example News",
    }
    assert first.meta["news"][1]["title"] == "Match report: day 5"
    assert first.url == "https://news.example.com/a"
    assert isinstance(first.meta["published_at"], int)
    assert items[1].meta["news"] == []
    assert items[1].url.startswith("https://trends.google.com/trends/explore?geo=IN&q=bharat+mobility+expo")
    assert items[0].score > items[1].score > items[2].score


@respx.mock
def test_fetch_daily_requests_official_feed():
    route = respx.get(google_trends.RSS_URL).mock(return_value=httpx.Response(200, text=RSS))
    items = google_trends.fetch_daily("IN")
    assert route.called
    assert route.calls.last.request.url.params["geo"] == "IN"
    assert len(items) == 3


@respx.mock
def test_fetch_daily_retries_on_503_with_retry_after(monkeypatch):
    sleeps = []
    monkeypatch.setattr(_common.time, "sleep", sleeps.append)
    respx.get(google_trends.RSS_URL).mock(
        side_effect=[
            httpx.Response(503, headers={"Retry-After": "2"}),
            httpx.Response(429),
            httpx.Response(200, text=RSS),
        ]
    )
    items = google_trends.fetch_daily("IN")
    assert len(items) == 3
    assert sleeps == [2.0, 2.0]


@respx.mock
def test_fetch_daily_gives_up_after_retries(monkeypatch):
    monkeypatch.setattr(_common.time, "sleep", lambda s: None)
    respx.get(google_trends.RSS_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(TrendError, match="HTTP 500"):
        google_trends.fetch_daily("IN", max_retries=2)


@respx.mock
def test_fetch_daily_rejects_non_rss():
    respx.get(google_trends.RSS_URL).mock(return_value=httpx.Response(200, text="<html>blocked</html>"))
    with pytest.raises(TrendError, match="not an RSS feed"):
        google_trends.fetch_daily("IN")


def test_retry_after_is_capped():
    resp = httpx.Response(429, headers={"Retry-After": "3600"})
    assert _common._retry_after_seconds(resp, 1.0) == _common.MAX_RETRY_AFTER_S
