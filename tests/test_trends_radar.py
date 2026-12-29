import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from postpilot.models import TopicIdea, TrendItem
from postpilot.trends import radar
from postpilot.trends._common import TrendError, TrendSourceUnavailable

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)


def yt(title, score, published="2026-12-30T06:00:00Z", **meta):
    return TrendItem(
        source="youtube",
        title=title,
        score=score,
        url=f"https://yt/{title[:5]}",
        meta={"published_at": published, **meta},
    )


def gt(title, score, traffic=10000):
    return TrendItem(
        source="google_trends",
        title=title,
        score=score,
        url=f"https://gt/{title[:5]}",
        meta={"approx_traffic": traffic, "published_at": int(NOW.timestamp()) - 3600},
    )


def rd(title, score, ups=500):
    return TrendItem(
        source="reddit",
        title=title,
        score=score,
        url=f"https://rd/{title[:5]}",
        meta={"ups": ups, "created_utc": NOW.timestamp() - 7200},
    )


def test_parse_keywords():
    assert radar.parse_keywords("kinetic installation, LED; expo\nLED") == [
        "kinetic installation",
        "LED",
        "expo",
    ]
    assert radar.parse_keywords(["Event Tech", " event tech "]) == ["Event Tech"]
    assert radar.parse_keywords(None) == []


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("IND vs AUS", "ind vs aus", True),
        ("ind vs aus", "IND vs AUS 3rd Test Highlights | Day 5", True),
        ("Bharat Mobility Expo 2027", "Bharat Mobility Expo 2027!", True),
        ("Apple event", "Bharat Mobility Expo", False),
        ("budget", "budget phones under 20000", False),
    ],
)
def test_similar(a, b, expected):
    assert radar.similar(a, b) is expected


def test_merge_dedupes_across_sources_and_boosts_cross_source():
    items = radar.merge(
        [yt("IND vs AUS 3rd Test Highlights", 0.9), yt("Lofi beats to study", 0.95)],
        [gt("ind vs aus", 1.0, traffic=500000)],
        [rd("IND vs AUS test discussion thread", 0.5)],
        now=NOW,
    )
    titles = [i.title for i in items]
    assert len(items) == 2
    top = items[0]
    assert top.score == 1.0
    assert set(top.meta["sources"]) == {"youtube", "google_trends", "reddit"}
    assert len(top.meta["urls"]) == 3
    assert "Lofi beats to study" in titles


def test_niche_keywords_boost_ranking():
    plain = yt("Celebrity wedding photos", 1.0)
    niche = yt("Kinetic LED installation steals the show at expo", 0.6)
    items = radar.merge([plain, niche], niche="kinetic installation, LED, expo", now=NOW)
    assert items[0].title.startswith("Kinetic LED")
    assert set(items[0].meta["niche_hits"]) == {"LED", "expo"}
    assert items[1].meta["niche_hits"] == []


def test_niche_matches_tags_and_news():
    tagged = yt("Behind the scenes vlog", 0.5, tags=["event tech", "automotive"])
    items = radar.merge([tagged], niche="automotive", now=NOW)
    assert items[0].meta["niche_hits"] == ["automotive"]


def test_niche_only_include_and_exclude_filters():
    batch = [yt("LED wall build", 0.5), yt("Cricket final", 0.9), yt("LED scam exposed", 0.7)]
    assert [i.title for i in radar.merge(batch, niche="LED", niche_only=True, now=NOW)] == [
        "LED scam exposed",
        "LED wall build",
    ]
    assert [i.title for i in radar.merge(batch, exclude="scam", niche="LED", niche_only=True, now=NOW)] == [
        "LED wall build"
    ]
    assert [i.title for i in radar.merge(batch, include="cricket", now=NOW)] == ["Cricket final"]


def test_recency_prefers_fresh_items():
    fresh = yt("Fresh topic", 0.5, published="2026-12-30T11:00:00Z")
    stale = yt("Stale topic", 0.5, published="2026-12-20T11:00:00Z")
    items = radar.merge([stale, fresh], now=NOW)
    assert items[0].title == "Fresh topic"
    assert items[1].meta["radar"]["recency"] < 0.01


def test_limit():
    words = ["cricket", "budget", "monsoon", "election", "startup", "metro", "festival", "rocket"]
    batch = [yt(f"{w} news", 0.5) for w in words]
    assert len(radar.merge(batch, limit=3, now=NOW)) == 3


def test_scan_collects_errors_and_keeps_going():
    def broken(region):
        raise TrendSourceUnavailable("Reddit is optional and not connected")

    def failing(region):
        raise TrendError("youtube returned HTTP 403")

    result = radar.scan(
        ["youtube", "google_trends", "reddit", "tiktok"],
        niche="expo",
        region="IN",
        fetchers={
            "youtube": failing,
            "google_trends": lambda r: [gt("auto expo 2027", 1.0)],
            "reddit": broken,
        },
        now=NOW,
    )
    assert [i.title for i in result.items] == ["auto expo 2027"]
    assert set(result.errors) == {"youtube", "reddit", "tiktok"}
    assert "403" in result.errors["youtube"]


def test_ideas_rule_based():
    trends = radar.merge(
        [yt("Kinetic sculpture at Auto Expo goes viral", 0.7, views=120000), gt("new year 2027", 1.0)],
        niche="kinetic installation, expo",
        now=NOW,
    )
    ideas = radar.ideas_from_trends(
        trends, "kinetic installation, expo", "We build kinetic displays.", use_llm=False
    )
    assert all(isinstance(i, TopicIdea) for i in ideas)
    first = ideas[0]
    assert first.topic == "Kinetic sculpture at Auto Expo goes viral"
    assert "expo" in first.angle
    assert "We build kinetic displays." in first.angle
    assert "YouTube trending" in first.why_now and "120,000 views" in first.why_now
    assert first.formats == ["youtube_long", "short"]
    assert first.sources
    assert ideas[1].formats == ["reel", "short", "x_post"]
    assert "searches" in ideas[1].why_now


class FakeClient:
    def __init__(self, text=None, exc=None):
        self.text, self.exc, self.calls = text, exc, []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.text)])


def test_ideas_with_llm_client():
    reply = (
        "Here you go:\n```json\n"
        + json.dumps(
            [
                {
                    "topic": "Auto Expo kinetic wall",
                    "angle": "Show how we leverage motion to elevate a car reveal.",
                    "why_now": "Expo season",
                    "sources": ["https://gt/auto"],
                    "formats": ["reel", "tiktok"],
                }
            ]
        )
        + "\n```"
    )
    client = FakeClient(reply)
    ideas = radar.ideas_from_trends([gt("auto expo 2027", 1.0)], "expo", "Craft notes", client=client)
    assert len(ideas) == 1
    assert ideas[0].formats == ["reel"]
    assert "leverage" not in ideas[0].angle and "elevate" not in ideas[0].angle
    call = client.calls[0]
    assert "auto expo 2027" in call["messages"][0]["content"]
    assert "Craft notes" in call["messages"][0]["content"]
    assert call["model"]


def test_ideas_llm_failure_falls_back_to_rules():
    client = FakeClient(exc=RuntimeError("boom"))
    ideas = radar.ideas_from_trends([gt("auto expo 2027", 1.0)], "expo", "", client=client)
    assert ideas[0].topic == "auto expo 2027"
    assert ideas[0].formats


def test_ideas_llm_required_raises():
    client = FakeClient(text="not json at all")
    with pytest.raises(ValueError):
        radar.ideas_from_trends([gt("auto expo 2027", 1.0)], "expo", "", client=client, use_llm=True)
