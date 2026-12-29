# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import config
from postpilot.listening import scan as ls
from postpilot.listening.scan import Mention, crisis_check, sentiment, to_markdown
from postpilot.media.srt import Cue, SRTError, format_srt, parse_srt, timestamp
from postpilot.seo import keywords as kw
from postpilot.trends.reddit import RedditClient

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
POPULAR = ["Kinetic LED wall at Auto Expo 2026", "LED floor dance", "Cricket highlights IND vs AUS"]
TRENDS = ["auto expo 2026", "Bharat Mobility expo"]
NICHE = ["kinetic installation", "LED", "expo"]


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def _srt(n=40, step=7):
    out = []
    for i in range(n):
        out.append(
            f"{i + 1}\n{timestamp(i * step)} --> {timestamp(i * step + 5)}\nLine {i} about the wall.\n"
        )
    return "\n".join(out)


# ---------------------------------------------------------------- srt


def test_srt_roundtrip_and_errors():
    text = (
        "\ufeff1\r\n00:00:01,500 --> 00:00:03,000\r\nHello\r\nthere\r\n\r\n"
        "2\r\n00:00:04,000 --> 00:00:05,250\r\nBye\r\n"
    )
    cues = parse_srt(text)
    assert [(c.start, c.end, c.text) for c in cues] == [(1.5, 3.0, "Hello\nthere"), (4.0, 5.25, "Bye")]
    assert parse_srt(format_srt(cues))[1].end == 5.25
    assert timestamp(3723.004) == "01:02:03,004"
    with pytest.raises(SRTError):
        parse_srt("not subtitles")
    with pytest.raises(SRTError):
        parse_srt("1\n00:00:05,000 --> 00:00:01,000\nx\n")


# ---------------------------------------------------------------- seo


def test_candidates_and_scores():
    c = kw.candidates("kinetic led wall", NICHE, POPULAR, TRENDS)
    assert c[0] == "kinetic led wall" and "auto expo" in c and "bharat mobility expo" in c
    assert not any(w in kw.STOPWORDS for phrase in c for w in phrase.split())
    ranked = kw.score_keywords(c, NICHE, POPULAR, TRENDS, seed="kinetic led wall")
    assert ranked[0].keyword == "kinetic led wall"
    auto = next(r for r in ranked if r.keyword == "auto expo")
    assert auto.trend_overlap and auto.popular_hits == 1 and "google_trends" in auto.sources
    single = next(r for r in ranked if r.keyword == "led")
    assert single.score < ranked[0].score


def test_competition_lowers_score():
    base = kw.score_keywords(["led wall"], NICHE, POPULAR, TRENDS, seed="led wall")[0].score
    crowded = kw.score_keywords(
        ["led wall"], NICHE, POPULAR, TRENDS, {"led wall": 5_000_000}, seed="led wall"
    )[0]
    assert crowded.score < base and crowded.search_results == 5_000_000


def test_research_with_fake_sources():
    calls = []

    class Svc:
        def search(self):
            def lst(**k):
                calls.append(k)
                return SimpleNamespace(execute=lambda num_retries=0: {"pageInfo": {"totalResults": 1200}})

            return SimpleNamespace(list=lst)

    rows, errors = kw.research(
        "kinetic led wall",
        niche=NICHE,
        lookups=3,
        region="IN",
        service=Svc(),
        popular=lambda: POPULAR,
        trending=lambda: (_ for _ in ()).throw(RuntimeError("feed down")),
    )
    assert errors == {"google_trends": "feed down"}
    assert len(calls) == 3 and calls[0]["regionCode"] == "IN" and calls[0]["type"] == "video"
    assert sum(r.search_results is not None for r in rows) == 3
    with pytest.raises(ValueError):
        kw.research("  ")


def test_check_copy():
    good = kw.check_copy(
        "Kinetic LED wall for Auto Expo",
        "Kinetic LED wall we built for Auto Expo 2026. It moves 400 panels in sync with the music, and "
        "visitors can trigger patterns from a tablet at the front of the stall. Here is how we built it."
        "\n0:00 Intro\n1:10 Build",
        ["kinetic led wall", "auto expo", "bharat mobility"],
    )
    assert good.in_title and good.title_front and good.in_description_head
    assert good.keywords_missing == ["bharat mobility"] and good.tips == []
    bad = kw.check_copy(
        "A very long title about our studio that finally mentions the kinetic led wall",
        "x",
        ["kinetic led wall"],
    )
    assert not bad.title_front and any("first 40" in t for t in bad.tips)
    assert any("description" in t for t in bad.tips)
    with pytest.raises(ValueError):
        kw.check_copy("t", "d", [])


def test_chapters_follow_youtube_rules():
    chapters = kw.chapters_from_srt(_srt())
    assert chapters[0].start == 0 and chapters[0].stamp == "0:00"
    assert len(chapters) >= kw.MIN_CHAPTERS
    starts = [c.start for c in chapters]
    assert all(b - a >= kw.MIN_CHAPTER_S for a, b in zip(starts, starts[1:], strict=False))
    text = kw.format_chapters(chapters)
    assert text.splitlines()[0].startswith("0:00 ")
    with pytest.raises(ValueError, match="too short"):
        kw.chapters_from_srt(_srt(n=3, step=2))


def test_chapters_split_at_pauses_and_use_titler():
    cues = [
        Cue(i + 1, float(t), float(t) + 4, f"Part text {i}")
        for i, t in enumerate([0, 5, 10, 60, 65, 70, 140, 145, 150, 170, 190])
    ]
    chapters = kw.chapters_from_cues(
        cues, max_chapters=3, titler=lambda texts: [f"T{i}" for i in range(len(texts))]
    )
    assert [c.start for c in chapters] == [0.0, 60.0, 140.0]
    assert [c.title for c in chapters] == ["T0", "T1", "T2"]
    assert kw.Chapter(start=3725, title="x").stamp == "1:02:05"


def test_parse_transcript():
    cues = kw.parse_transcript("0:00 Intro\n[01:30] The build\nnoise line\n1:02:03 - Wrap up")
    assert [c.start for c in cues] == [0, 90, 3723] and cues[0].end == 90
    with pytest.raises(ValueError):
        kw.parse_transcript("no stamps here")


def test_llm_titler_none_without_key():
    assert kw.llm_titler() is None


# ---------------------------------------------------------------- listening


def test_sentiment_lexicon():
    assert sentiment("Amazing work, love it")[1] == "positive"
    assert sentiment("Worst scam ever, refund please")[1] == "negative"
    assert sentiment("This is not bad at all")[1] == "positive"
    assert sentiment("They installed a wall")[1] == "neutral"


def _m(label, hours_ago, term="Craftech 360", competitor=False):
    return Mention(
        source="youtube",
        term=term,
        title=label,
        label=label,
        competitor=competitor,
        published_at=NOW - timedelta(hours=hours_ago),
    )


def test_crisis_flag_on_negative_spike():
    calm = [_m("negative", h) for h in (30, 60, 90, 120)] + [_m("negative", 2)]
    assert crisis_check(calm, 7, NOW) == (False, "")
    spike = calm + [_m("negative", h) for h in (1, 3, 4, 5, 6)]
    flag, reason = crisis_check(spike, 7, NOW)
    assert flag and "6 negative mentions" in reason
    competitor_noise = [_m("negative", 1, term="rivalco", competitor=True) for _ in range(10)]
    assert crisis_check(competitor_noise, 7, NOW)[0] is False


def test_scan_merges_dedupes_and_reports():
    def yt(terms, days):
        assert terms == ["Craftech 360", "RivalCo"]
        return [
            Mention(
                source="youtube",
                term="Craftech 360",
                title="Craftech 360 kinetic wall is amazing",
                url="https://y/1",
                published_at=NOW - timedelta(days=1),
            ),
            Mention(source="youtube", term="Craftech 360", title="dup", url="https://y/1", published_at=NOW),
            Mention(
                source="youtube",
                term="RivalCo",
                title="RivalCo stall was a disaster",
                url="https://y/2",
                published_at=NOW - timedelta(days=2),
            ),
            Mention(
                source="youtube",
                term="Craftech 360",
                title="old",
                url="https://y/3",
                published_at=NOW - timedelta(days=20),
            ),
        ]

    def reddit(terms, days):
        raise RuntimeError("401 Bearer abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKL")

    report = ls.scan(
        terms=["Craftech 360"],
        competitors=["RivalCo"],
        days=7,
        sources=["youtube", "reddit"],
        fetchers={"youtube": yt, "reddit": reddit},
        now=NOW,
    )
    assert len(report.mentions) == 2
    assert report.by_label == {"positive": 1}
    assert report.share_of_voice == {"Craftech 360": 1, "RivalCo": 1}
    assert "abcdefghijklmnop" not in report.errors["reddit"]
    md = to_markdown(report)
    assert "Share of voice" in md and "Positive mentions" in md and "only reads public data" in md


def test_scan_defaults_from_settings(monkeypatch):
    settings = config.Settings(brand_name="Craftech 360", brand_kit={"competitors": ["@rivalco"]})
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    seen = {}
    report = ls.scan(
        sources=["youtube"], fetchers={"youtube": lambda t, d: seen.setdefault("t", t) and []}, now=NOW
    )
    assert seen["t"] == ["Craftech 360", "rivalco"] and report.competitors == ["rivalco"]
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings())
    with pytest.raises(ValueError, match="Nothing to listen"):
        ls.scan(sources=["youtube"], fetchers={"youtube": lambda t, d: []})


def test_listening_feeds_must_be_http():
    with pytest.raises(ValueError):
        config.Settings(listening_feeds=["file:///etc/passwd"])
    assert config.Settings(listening_feeds=["https://www.google.com/alerts/feeds/1/2"]).listening_feeds


@respx.mock
def test_rss_mentions():
    feed = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Alert</title>
    <entry><title>Craftech 360 builds &lt;b&gt;kinetic&lt;/b&gt; wall</title><link href="https://news.example/a"/>
    <updated>2026-12-29T10:00:00Z</updated><summary>Great install</summary></entry></feed>"""
    respx.get("https://alerts.example/feed").mock(return_value=httpx.Response(200, text=feed))
    out = ls.rss_mentions(["https://alerts.example/feed", "file:///etc/passwd"], ["Craftech 360"])
    assert len(out) == 1 and out[0].term == "Craftech 360" and "<b>" not in out[0].title
    assert out[0].url == "https://news.example/a" and out[0].published_at.year == 2026


def test_youtube_mentions_query():
    calls = []

    class Svc:
        def search(self):
            def lst(**k):
                calls.append(k)
                item = {
                    "id": {"videoId": "v9"},
                    "snippet": {
                        "title": "Craftech 360 at IEW",
                        "channelTitle": "Ch",
                        "publishedAt": "2026-12-29T10:00:00Z",
                    },
                }
                return SimpleNamespace(execute=lambda num_retries=0: {"items": [item]})

            return SimpleNamespace(list=lst)

    out = ls.youtube_mentions(["Craftech 360"], 7, service=Svc())
    assert out[0].url.endswith("v9") and calls[0]["order"] == "date" and "publishedAfter" in calls[0]


@respx.mock
def test_reddit_search_and_mentions():
    respx.post("https://www.reddit.com/api/v1/access_token").mock(
        return_value=httpx.Response(200, json={"access_token": "tok-123456789"})
    )
    route = respx.get("https://oauth.reddit.com/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": {
                    "children": [
                        {
                            "data": {
                                "title": "Saw Craftech 360 at the expo",
                                "permalink": "/r/india/1",
                                "subreddit": "india",
                                "created_utc": 1798000000,
                            }
                        },
                        {"data": {"title": "nsfw", "over_18": True}},
                    ]
                }
            },
        )
    )
    client = RedditClient("cid", "csecret")
    out = ls.reddit_mentions(["Craftech 360"], 7, client=client)
    assert len(out) == 1 and out[0].url == "https://www.reddit.com/r/india/1"
    params = route.calls[0].request.url.params
    assert params["q"] == '"Craftech 360"' and params["sort"] == "new" and params["t"] == "week"
    from postpilot.trends._common import TrendError

    with pytest.raises(TrendError):
        client.search("x", time_filter="forever")
