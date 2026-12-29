# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.analytics.base import PlatformMetrics, date_range
from postpilot.analytics.instagram import fetch_instagram_metrics
from postpilot.analytics.summary import collect_summary, format_summary, summary_dict
from postpilot.analytics.youtube import fetch_youtube_metrics
from postpilot.models import Platform
from postpilot.platforms.base import PlatformError

TODAY = date(2026, 12, 30)


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def test_date_range_ends_yesterday():
    assert date_range(7, TODAY) == (date(2026, 12, 23), date(2026, 12, 29))
    with pytest.raises(ValueError):
        date_range(0, TODAY)


def test_youtube_metrics_parses_report():
    captured = {}

    class Reports:
        def query(self, **kw):
            captured.update(kw)
            return SimpleNamespace(
                execute=lambda num_retries=0: {
                    "columnHeaders": [
                        {"name": n}
                        for n in [
                            "views",
                            "estimatedMinutesWatched",
                            "likes",
                            "comments",
                            "subscribersGained",
                            "shares",
                        ]
                    ],
                    "rows": [[1200, 3456.0, 80, 12, 5, 3]],
                }
            )

    class Pub:
        _secrets: list[str] = []

        def service(self, api, version):
            assert (api, version) == ("youtubeAnalytics", "v2")
            return SimpleNamespace(reports=lambda: Reports())

    m = fetch_youtube_metrics(28, publisher=Pub(), today=TODAY)
    assert (m.views, m.watch_time_minutes, m.likes, m.comments) == (1200, 3456.0, 80, 12)
    assert m.extra["subscribers_gained"] == 5
    assert captured["ids"] == "channel==MINE"
    assert captured["startDate"] == "2026-12-02" and captured["endDate"] == "2026-12-29"


def test_youtube_metrics_empty_rows_and_errors():
    class Pub:
        _secrets = ["1//refresh-zzzzzz"]

        def service(self, api, version):
            return SimpleNamespace(
                reports=lambda: SimpleNamespace(
                    query=lambda **kw: SimpleNamespace(execute=lambda num_retries=0: {"columnHeaders": []})
                )
            )

    m = fetch_youtube_metrics(7, publisher=Pub(), today=TODAY)
    assert m.views == 0 and m.watch_time_minutes == 0.0

    class Broken:
        _secrets = ["1//refresh-zzzzzz"]

        def service(self, api, version):
            raise RuntimeError("bad 1//refresh-zzzzzz")

    with pytest.raises(PlatformError) as err:
        fetch_youtube_metrics(7, publisher=Broken(), today=TODAY)
    assert "1//refresh-zzzzzz" not in str(err.value)


@respx.mock
def test_instagram_metrics_total_values_and_clamp():
    secrets.set_secret(
        "instagram", {"ig_user_id": "1784", "page_token": "PAGE-tok-123456", "app_secret": "s-123456"}
    )
    route = respx.get("https://graph.facebook.com/v26.0/1784/insights").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {"name": "reach", "total_value": {"value": 5000}},
                    {"name": "views", "total_value": {"value": 9000}},
                    {"name": "likes", "total_value": {"value": 300}},
                    {"name": "comments", "total_value": {"value": 40}},
                ]
            },
        )
    )
    m = fetch_instagram_metrics(90, today=TODAY)
    assert (m.reach, m.views, m.likes, m.comments) == (5000, 9000, 300, 40)
    assert m.days == 30 and "30 days" in m.extra["note"]
    params = route.calls.last.request.url.params
    assert params["metric_type"] == "total_value" and params["period"] == "day"
    assert "access_token" not in params


def test_instagram_metrics_requires_connection():
    with pytest.raises(PlatformError, match="connect instagram"):
        fetch_instagram_metrics(7, today=TODAY)


def test_collect_summary_handles_each_case():
    def ok(days):
        start, end = date_range(days, TODAY)
        return PlatformMetrics(
            platform=Platform.YOUTUBE,
            days=days,
            start=start,
            end=end,
            views=10,
            watch_time_minutes=5.5,
            likes=1,
            comments=0,
        )

    def boom(days):
        raise RuntimeError("token abc-secret-token leaked?")

    secrets.remember("abc-secret-token")
    results = collect_summary(
        7,
        fetchers={Platform.YOUTUBE: ok, Platform.INSTAGRAM: boom},
        is_connected=lambda p: p is not Platform.X,
        today=TODAY,
    )
    by = {m.platform: m for m in results}
    assert by[Platform.YOUTUBE].views == 10
    assert "abc-secret-token" not in by[Platform.INSTAGRAM].error
    assert "not in version 1" in by[Platform.LINKEDIN].error
    assert "version 1" in by[Platform.X].error
    table = format_summary(results)
    assert "youtube" in table and "10" in table
    dumped = summary_dict(results)
    assert dumped[0]["platform"] == "youtube" and dumped[0]["start"] == "2026-12-23"


def test_collect_summary_not_connected():
    results = collect_summary(
        7,
        platforms=["youtube"],
        fetchers={Platform.YOUTUBE: lambda d: None},
        is_connected=lambda p: False,
        today=TODAY,
    )
    assert "connect youtube" in results[0].error
