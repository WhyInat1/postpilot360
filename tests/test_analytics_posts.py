# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.analytics import report360
from postpilot.analytics.instagram import fetch_instagram_post_metrics
from postpilot.analytics.report360 import PostMetric, build_360, collect_post_metrics
from postpilot.analytics.youtube import fetch_youtube_post_metrics
from postpilot.models import Platform
from postpilot.platforms.base import PlatformError

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
GRAPH = "https://graph.facebook.com/v26.0"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


class FakeYT:
    def __init__(self, analytics_fails=False):
        self.calls: list[tuple[str, dict]] = []
        self.analytics_fails = analytics_fails
        self._secrets: list[str] = []

    def _call(self, name, result, fail=False):
        def fn(**kw):
            self.calls.append((name, kw))

            def execute(num_retries=0):
                if fail:
                    raise RuntimeError("403 insufficient scope")
                return result

            return SimpleNamespace(execute=execute)

        return fn

    def service(self, api, version):
        yt = self
        if api == "youtubeAnalytics":
            names = [
                "video",
                "views",
                "estimatedMinutesWatched",
                "likes",
                "comments",
                "shares",
                "subscribersGained",
            ]
            report = {
                "columnHeaders": [{"name": n} for n in names],
                "rows": [["v1", 900, 120.5, 40, 5, 7, 3]],
            }
            return SimpleNamespace(
                reports=lambda: SimpleNamespace(
                    query=yt._call("reports.query", report, fail=yt.analytics_fails)
                )
            )
        channels = {
            "items": [
                {
                    "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}},
                    "statistics": {"subscriberCount": "1500"},
                }
            ]
        }
        playlist = {"items": [{"contentDetails": {"videoId": "v1"}}, {"contentDetails": {"videoId": "v2"}}]}
        videos = {
            "items": [
                {
                    "id": "v1",
                    "snippet": {"title": "Kinetic wall", "publishedAt": "2026-12-20T09:00:00Z"},
                    "statistics": {"viewCount": "1000", "likeCount": "50", "commentCount": "6"},
                },
                {
                    "id": "v2",
                    "snippet": {"title": "Old video", "publishedAt": "2025-01-01T09:00:00Z"},
                    "statistics": {"viewCount": "5"},
                },
            ]
        }
        return SimpleNamespace(
            channels=lambda: SimpleNamespace(list=yt._call("channels.list", channels)),
            playlistItems=lambda: SimpleNamespace(list=yt._call("playlistItems.list", playlist)),
            videos=lambda: SimpleNamespace(list=yt._call("videos.list", videos)),
        )


def test_youtube_post_metrics_maps_to_postmetric():
    yt = FakeYT()
    out = fetch_youtube_post_metrics(days=28, publisher=yt, now=NOW)
    assert [m.post_id for m in out] == ["v1"]  # v2 is older than the window
    m = out[0]
    assert m.platform is Platform.YOUTUBE and m.title == "Kinetic wall"
    assert m.views == 1000 and m.likes == 50 and m.comments == 6
    assert m.watch_time_s == pytest.approx(120.5 * 60) and m.shares == 7 and m.followers_gained == 3
    assert m.followers_total == 1500 and m.url.endswith("v=v1") and m.captured_at == NOW
    query = dict(yt.calls)["reports.query"]
    assert query["dimensions"] == "video" and query["filters"] == "video==v1"
    assert query["ids"] == "channel==MINE" and query["startDate"] == "2026-12-20"


def test_youtube_post_metrics_survive_analytics_failure():
    out = fetch_youtube_post_metrics(days=28, publisher=FakeYT(analytics_fails=True), now=NOW)
    assert out[0].views == 1000 and out[0].watch_time_s == 0


def test_youtube_explicit_ids_skip_window():
    yt = FakeYT()
    out = fetch_youtube_post_metrics(video_ids=["v1", "v2"], publisher=yt, now=NOW)
    assert {m.post_id for m in out} == {"v1", "v2"}
    assert "channels.list" not in dict(yt.calls)


def _ig_connected():
    secrets.set_secret(
        "instagram",
        {"ig_user_id": "1784", "page_token": "FAKEpagetoken1234567890", "app_secret": "appsecret-abc"},
    )


@respx.mock
def test_instagram_post_metrics():
    _ig_connected()
    respx.get(f"{GRAPH}/1784").mock(return_value=httpx.Response(200, json={"followers_count": 820}))
    media = [
        {
            "id": "m1",
            "caption": "Reel one\nmore",
            "media_product_type": "REELS",
            "timestamp": "2026-12-28T10:00:00+0000",
            "permalink": "https://instagram.com/p/m1",
            "like_count": 1,
            "comments_count": 1,
        },
        {
            "id": "m2",
            "caption": "Carousel",
            "media_product_type": "FEED",
            "timestamp": "2026-12-27T10:00:00+0000",
            "like_count": 9,
            "comments_count": 2,
        },
        {"id": "m3", "media_product_type": "STORY", "timestamp": "2026-12-29T10:00:00+0000"},
        {"id": "m4", "media_product_type": "FEED", "timestamp": "2025-01-01T10:00:00+0000"},
    ]
    respx.get(f"{GRAPH}/1784/media").mock(return_value=httpx.Response(200, json={"data": media}))
    insights = [
        {"name": "reach", "values": [{"value": 500}]},
        {"name": "views", "total_value": {"value": 800}},
        {"name": "likes", "values": [{"value": 60}]},
        {"name": "comments", "values": [{"value": 4}]},
        {"name": "shares", "values": [{"value": 3}]},
        {"name": "saved", "values": [{"value": 11}]},
        {"name": "ig_reels_video_view_total_time", "values": [{"value": 90000}]},
    ]
    reel = respx.get(f"{GRAPH}/m1/insights").mock(return_value=httpx.Response(200, json={"data": insights}))
    respx.get(f"{GRAPH}/m2/insights").mock(
        return_value=httpx.Response(400, json={"error": {"message": "bad"}})
    )
    out = fetch_instagram_post_metrics(days=28, now=NOW)
    by_id = {m.post_id: m for m in out}
    assert set(by_id) == {"m1", "m2"}
    r = by_id["m1"]
    assert (r.reach, r.views, r.likes, r.comments, r.shares, r.saves) == (500, 800, 60, 4, 3, 11)
    assert r.watch_time_s == 90 and r.title == "Reel one" and r.followers_total == 820
    assert "ig_reels_video_view_total_time" in reel.calls[0].request.url.params["metric"]
    assert "appsecret_proof" in reel.calls[0].request.url.params
    fallback = by_id["m2"]
    assert fallback.likes == 9 and fallback.comments == 2 and fallback.views == 0


def test_instagram_post_metrics_need_connection():
    with pytest.raises(PlatformError, match="not connected"):
        fetch_instagram_post_metrics()


def _metric(platform, post_id, days_ago, views=1000, likes=50):
    return PostMetric(
        platform=platform,
        post_id=post_id,
        published_at=NOW - timedelta(days=days_ago),
        views=views,
        likes=likes,
    )


def test_collect_post_metrics_errors_do_not_hide_others():
    def bad(days):
        raise RuntimeError("401 Bearer abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMN")

    fetchers = {Platform.YOUTUBE: lambda d: [_metric(Platform.YOUTUBE, "v1", 2)], Platform.INSTAGRAM: bad}
    metrics, errors = collect_post_metrics(
        28, [Platform.YOUTUBE, Platform.INSTAGRAM, Platform.X], fetchers=fetchers, is_connected=lambda p: True
    )
    assert [m.post_id for m in metrics] == ["v1"]
    assert "abcdefghijklmnop" not in errors["instagram"]
    assert "not available" in errors["x"]
    _, errors = collect_post_metrics(28, [Platform.YOUTUBE], fetchers=fetchers, is_connected=lambda p: False)
    assert "Not connected" in errors["youtube"]


def test_build_360_uses_live_fetchers():
    seen = []

    def yt(days):
        seen.append(days)
        return [_metric(Platform.YOUTUBE, "v1", 2), _metric(Platform.YOUTUBE, "v0", 9, views=500)]

    report = build_360(
        days=7,
        platforms=[Platform.YOUTUBE, Platform.LINKEDIN],
        now=NOW,
        fetchers={Platform.YOUTUBE: yt},
        is_connected=lambda p: True,
        tz_name="Asia/Kolkata",
    )
    assert seen == [97]  # 7-day period plus a full 90-day baseline window
    assert report.overall.current.posts == 1 and report.overall.previous.posts == 1
    assert report.top_posts[0].post_id == "v1"
    assert any(n.startswith("linkedin:") for n in report.notes)
    assert report360.POST_FETCHERS.keys() == set(Platform)
