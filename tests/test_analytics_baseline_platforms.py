# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.analytics.facebook import fetch_facebook_post_metrics
from postpilot.analytics.linkedin import fetch_linkedin_post_metrics
from postpilot.analytics.report360 import (
    PostMetric,
    baseline,
    build_report,
    collect_post_metrics,
    medians,
    outliers,
    to_html,
    to_markdown,
)
from postpilot.analytics.x import fetch_x_post_metrics
from postpilot.models import Platform
from postpilot.platforms.base import PlatformError

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
GRAPH = "https://graph.facebook.com/v26.0"
LI = "https://api.linkedin.com/rest"
XAPI = "https://api.x.com/2"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def pm(pid, days_ago, impressions=1000, likes=50, platform=Platform.INSTAGRAM, **kw):
    return PostMetric(
        platform=platform,
        post_id=pid,
        published_at=NOW - timedelta(days=days_ago),
        impressions=impressions,
        likes=likes,
        **kw,
    )


# ---------------------------------------------------------------- baseline and outliers


def test_medians_resist_one_viral_post():
    posts = [pm("a", 20, 1000), pm("b", 30, 1200), pm("c", 40, 900), pm("viral", 50, 90_000)]
    med = medians(posts)
    assert med["exposure"] == 1100  # the viral post does not drag the median up
    assert set(med) == {"exposure", "engagement", "engagement_rate", "views"}


def test_baseline_needs_three_posts():
    start, end = NOW - timedelta(days=97), NOW - timedelta(days=7)
    assert baseline([pm("a", 20), pm("b", 30)], start, end) is None
    base = baseline([pm("a", 20), pm("b", 30), pm("c", 40), pm("now", 1)], start, end)
    assert base.posts == 3 and base.window_days == 90


def test_outlier_flags_two_x_above_and_below():
    start, end = NOW - timedelta(days=97), NOW - timedelta(days=7)
    base = baseline([pm("a", 20, 1000), pm("b", 30, 1000), pm("c", 40, 1000)], start, end)
    flags = outliers([pm("hit", 1, 2000), pm("flop", 2, 500, likes=10), pm("ok", 3, 1500)], base)
    by = {(f.post_id, f.metric): f for f in flags}
    assert by[("hit", "exposure")].direction == "above" and by[("hit", "exposure")].ratio == 2.0
    assert by[("flop", "exposure")].direction == "below" and by[("flop", "exposure")].ratio == 0.5
    assert by[("flop", "engagement")].direction == "below"
    assert not any(f.post_id == "ok" for f in flags)


def test_build_report_baseline_and_wow_side_by_side():
    history = [pm(f"h{i}", 10 + i * 8, 1000, likes=40) for i in range(8)]  # 10..66 days ago
    current = [pm("hit", 1, 5000, likes=400), pm("flop", 2, 300, likes=5), pm("norm", 3, 1000, likes=40)]
    report = build_report(history + current, now=NOW, days=7, tz_name="Asia/Kolkata")
    ig = report.platforms[0]
    assert ig.baseline is not None and ig.baseline.posts == 8
    assert ig.baseline.medians["exposure"] == 1000
    assert ig.current_medians["exposure"] == 1000 and ig.vs_baseline["exposure"].pct == 0.0
    assert ig.wow["posts"].current == 3  # week over week still there
    ids = {(o.post_id, o.direction) for o in report.outliers}
    assert ("hit", "above") in ids and ("flop", "below") in ids
    assert report.outliers[0].direction == "above"
    md = to_markdown(report)
    assert "90-day baseline" in md and "Outliers against the 90-day baseline" in md and "| above |" in md
    page = to_html(report)
    assert "90-day median" in page and "Outliers" in page


def test_report_notes_missing_baseline():
    report = build_report([pm("only", 1)], now=NOW, days=7, tz_name="Asia/Kolkata")
    assert report.platforms[0].baseline is None and not report.outliers
    assert any("no baseline yet" in n for n in report.notes)


def test_baseline_window_excludes_older_posts():
    old = [pm(f"o{i}", 120 + i, 50_000) for i in range(5)]  # older than 7 + 90 days
    recent = [pm(f"r{i}", 20 + i, 1000) for i in range(3)]
    report = build_report([*old, *recent, pm("now", 1, 1000)], now=NOW, days=7, tz_name="UTC")
    assert report.platforms[0].baseline.medians["exposure"] == 1000


def test_collect_passes_notes_to_fetchers_that_take_them():
    def li(days, notes=None):
        notes.append("needs r_organization_admin")
        return [pm("p", 1, platform=Platform.LINKEDIN)]

    metrics, errors = collect_post_metrics(
        30, [Platform.LINKEDIN], fetchers={Platform.LINKEDIN: li}, is_connected=lambda p: True
    )
    assert len(metrics) == 1 and "r_organization_admin" in errors["linkedin"]


# ---------------------------------------------------------------- Facebook


def _fb_connected():
    creds = {"page_id": "55", "page_token": "FAKEpagetoken99887766", "app_secret": "s3"}
    secrets.set_secret("facebook", creds)


@respx.mock
def test_facebook_video_metrics_from_insights():
    _fb_connected()
    respx.get(f"{GRAPH}/55").mock(return_value=httpx.Response(200, json={"followers_count": 4100}))
    videos = [
        {
            "id": "v1",
            "title": "Kinetic wall teardown",
            "created_time": "2026-12-28T10:00:00+0000",
            "permalink_url": "/craftech/videos/v1/",
            "likes": {"summary": {"total_count": 9}},
            "comments": {"summary": {"total_count": 2}},
        },
        {"id": "old", "created_time": "2026-09-01T10:00:00+0000"},
    ]
    listing = respx.get(f"{GRAPH}/55/videos").mock(return_value=httpx.Response(200, json={"data": videos}))
    insights = [
        {"name": "total_video_views", "values": [{"value": 3000}]},
        {"name": "total_video_impressions", "values": [{"value": 5200}]},
        {"name": "total_video_impressions_unique", "values": [{"value": 4000}]},
        {"name": "total_video_view_total_time", "values": [{"value": 600_000}]},
        {"name": "total_video_reactions_by_type_total", "values": [{"value": {"like": 40, "love": 5}}]},
        {"name": "total_video_stories_by_action_type", "values": [{"value": {"share": 7, "comment": 6}}]},
    ]
    respx.get(f"{GRAPH}/v1/video_insights").mock(return_value=httpx.Response(200, json={"data": insights}))
    notes: list[str] = []
    [m] = fetch_facebook_post_metrics(28, now=NOW, notes=notes)
    assert m.platform == Platform.FACEBOOK and m.url == "https://www.facebook.com/craftech/videos/v1/"
    assert (m.views, m.impressions, m.reach, m.likes, m.shares, m.comments) == (3000, 5200, 4000, 45, 7, 6)
    assert m.watch_time_s == 600 and m.followers_total == 4100 and not notes
    req = listing.calls[0].request
    assert "FAKEpagetoken" not in str(req.url) and req.headers["authorization"].startswith("OAuth ")


@respx.mock
def test_facebook_degrades_without_read_insights():
    _fb_connected()
    respx.get(f"{GRAPH}/55").mock(return_value=httpx.Response(200, json={}))
    videos = [
        {
            "id": f"v{i}",
            "created_time": "2026-12-28T10:00:00+0000",
            "description": "Line one\nline two",
            "likes": {"summary": {"total_count": 9}},
            "comments": {"summary": {"total_count": 2}},
        }
        for i in range(3)
    ]
    respx.get(f"{GRAPH}/55/videos").mock(return_value=httpx.Response(200, json={"data": videos}))
    denied = respx.get(url__regex=rf"{GRAPH}/v\d/video_insights").mock(
        return_value=httpx.Response(400, json={"error": {"code": 10, "message": "needs read_insights"}})
    )
    notes: list[str] = []
    out = fetch_facebook_post_metrics(28, now=NOW, notes=notes)
    assert len(out) == 3 and out[0].likes == 9 and out[0].comments == 2 and out[0].title == "Line one"
    assert denied.call_count == 1  # stops asking once the permission is known to be missing
    assert "read_insights" in notes[0]


def test_facebook_needs_connection():
    with pytest.raises(PlatformError, match="connect facebook"):
        fetch_facebook_post_metrics(28, now=NOW)


# ---------------------------------------------------------------- LinkedIn


def _li_connected(org=True):
    creds = {
        "access_token": "AQVlinkedintoken123456",
        "person_urn": "urn:li:person:abc",
        "expires_at": int(time.time()) + 86_400,
    }
    if org:
        creds["organization_urn"] = "urn:li:organization:777"
    secrets.set_secret("linkedin", creds)


def _ms(days_ago):
    return int((NOW - timedelta(days=days_ago)).timestamp() * 1000)


@respx.mock
def test_linkedin_org_post_metrics():
    _li_connected()
    posts = {
        "elements": [
            {
                "id": "urn:li:share:1",
                "commentary": "Teardown day\nmore",
                "publishedAt": _ms(2),
                "lifecycleState": "PUBLISHED",
            },
            {
                "id": "urn:li:ugcPost:2",
                "commentary": "Video",
                "publishedAt": _ms(3),
                "lifecycleState": "PUBLISHED",
                "content": {"media": {"id": "urn:li:video:9"}},
            },
            {"id": "urn:li:share:old", "publishedAt": _ms(200), "lifecycleState": "PUBLISHED"},
        ]
    }
    listing = respx.get(url__startswith=f"{LI}/posts").mock(return_value=httpx.Response(200, json=posts))
    stats = {
        "elements": [
            {
                "share": "urn:li:share:1",
                "totalShareStatistics": {
                    "impressionCount": 2000,
                    "uniqueImpressionsCount": 1500,
                    "clickCount": 40,
                    "likeCount": 30,
                    "commentCount": 4,
                    "shareCount": 3,
                },
            },
            {"ugcPost": "urn:li:ugcPost:2", "totalShareStatistics": {"impressionCount": 800, "likeCount": 9}},
        ]
    }
    st = respx.get(url__startswith=f"{LI}/organizationalEntityShareStatistics").mock(
        return_value=httpx.Response(200, json=stats)
    )
    respx.get(url__startswith=f"{LI}/networkSizes/").mock(
        return_value=httpx.Response(200, json={"firstDegreeSize": 12_000})
    )
    respx.get(url__startswith=f"{LI}/videoAnalytics").mock(
        return_value=httpx.Response(200, json={"elements": [{"value": 640}]})
    )
    out = {m.post_id: m for m in fetch_linkedin_post_metrics(28, now=NOW)}
    assert set(out) == {"urn:li:share:1", "urn:li:ugcPost:2"}
    a = out["urn:li:share:1"]
    assert (a.impressions, a.reach, a.clicks, a.likes, a.comments, a.shares) == (2000, 1500, 40, 30, 4, 3)
    assert a.followers_total == 12_000 and a.title == "Teardown day"
    assert out["urn:li:ugcPost:2"].views == 640
    url = str(st.calls[0].request.url)
    assert "shares=List(urn%3Ali%3Ashare%3A1)" in url and "ugcPosts=List(urn%3Ali%3AugcPost%3A2)" in url
    req = listing.calls[0].request
    assert req.headers["LinkedIn-Version"] and req.headers["X-RestLi-Method"] == "FINDER"


@respx.mock
def test_linkedin_without_admin_scope_lists_posts_with_note():
    _li_connected()
    posts = {"elements": [{"id": "urn:li:share:1", "publishedAt": _ms(2), "lifecycleState": "PUBLISHED"}]}
    respx.get(url__startswith=f"{LI}/posts").mock(return_value=httpx.Response(200, json=posts))
    respx.get(url__startswith=f"{LI}/organizationalEntityShareStatistics").mock(
        return_value=httpx.Response(403, json={"message": "Not enough permissions"})
    )
    respx.get(url__startswith=f"{LI}/networkSizes/").mock(return_value=httpx.Response(403))
    notes: list[str] = []
    [m] = fetch_linkedin_post_metrics(28, now=NOW, notes=notes)
    assert m.impressions == 0 and m.followers_total is None
    assert "r_organization_admin" in notes[0]


@respx.mock
def test_linkedin_member_only_and_missing_social_scope():
    _li_connected(org=False)
    notes: list[str] = []
    assert fetch_linkedin_post_metrics(28, now=NOW, notes=notes) == []
    assert "organization" in notes[0]
    _li_connected()
    respx.get(url__startswith=f"{LI}/posts").mock(return_value=httpx.Response(403))
    with pytest.raises(PlatformError, match="r_organization_social"):
        fetch_linkedin_post_metrics(28, now=NOW)


# ---------------------------------------------------------------- X


def _x_connected():
    secrets.set_secret(
        "x",
        {"access_token": "xaccesstoken123456789", "client_id": "cid", "expires_at": int(time.time()) + 3600},
    )


@respx.mock
def test_x_post_metrics_with_private_counts():
    _x_connected()
    respx.get(f"{XAPI}/users/me").mock(
        return_value=httpx.Response(
            200, json={"data": {"id": "42", "public_metrics": {"followers_count": 3300}}}
        )
    )
    tweets = {
        "data": [
            {
                "id": "t1",
                "text": "Build log\nline",
                "created_at": "2026-12-29T08:00:00.000Z",
                "public_metrics": {
                    "impression_count": 900,
                    "like_count": 20,
                    "reply_count": 3,
                    "retweet_count": 4,
                    "quote_count": 1,
                    "bookmark_count": 6,
                },
                "non_public_metrics": {"impression_count": 950, "url_link_clicks": 12},
                "attachments": {"media_keys": ["7_1"]},
            }
        ],
        "includes": {"media": [{"media_key": "7_1", "public_metrics": {"view_count": 700}}]},
    }
    route = respx.get(f"{XAPI}/users/42/tweets").mock(return_value=httpx.Response(200, json=tweets))
    [m] = fetch_x_post_metrics(7, now=NOW)
    assert (m.impressions, m.likes, m.comments, m.shares, m.saves, m.clicks, m.views) == (
        950,
        20,
        3,
        5,
        6,
        12,
        700,
    )
    assert m.followers_total == 3300 and m.url.endswith("/t1")
    params = route.calls[0].request.url.params
    assert "non_public_metrics" in params["tweet.fields"] and params["exclude"] == "retweets,replies"
    assert route.calls[0].request.headers["authorization"] == "Bearer xaccesstoken123456789"


@respx.mock
def test_x_falls_back_to_public_metrics_and_explains_plan_errors():
    _x_connected()
    respx.get(f"{XAPI}/users/me").mock(return_value=httpx.Response(200, json={"data": {"id": "42"}}))
    route = respx.get(f"{XAPI}/users/42/tweets").mock(
        side_effect=[httpx.Response(400, json={"title": "Invalid"}), httpx.Response(200, json={"data": []})]
    )
    notes: list[str] = []
    assert fetch_x_post_metrics(7, now=NOW, notes=notes) == []
    assert "non_public_metrics" not in route.calls[1].request.url.params["tweet.fields"]
    assert "public numbers only" in notes[0]
    respx.get(f"{XAPI}/users/42/tweets").mock(
        return_value=httpx.Response(403, json={"title": "client-not-enrolled"})
    )
    with pytest.raises(PlatformError, match="X API plan"):
        fetch_x_post_metrics(7, now=NOW)


@respx.mock
def test_x_long_windows_skip_private_metrics():
    _x_connected()
    respx.get(f"{XAPI}/users/me").mock(return_value=httpx.Response(200, json={"data": {"id": "42"}}))
    route = respx.get(f"{XAPI}/users/42/tweets").mock(return_value=httpx.Response(200, json={}))
    assert fetch_x_post_metrics(97, now=NOW) == []
    assert "non_public_metrics" not in route.calls[0].request.url.params["tweet.fields"]


def test_summary_totals_for_post_only_platforms(monkeypatch):
    from postpilot.analytics import report360, summary

    def li(days, notes=None):
        notes.append("needs admin")
        return [
            pm("a", 1, 2000, likes=30, platform=Platform.LINKEDIN, comments=4, clicks=9),
            pm("b", 2, 1000, likes=10, platform=Platform.LINKEDIN, views=500, watch_time_s=120),
        ]

    monkeypatch.setitem(report360.POST_FETCHERS, Platform.LINKEDIN, li)
    [m] = summary.collect_summary(7, [Platform.LINKEDIN], is_connected=lambda p: True)
    assert (m.likes, m.comments, m.views, m.watch_time_minutes) == (40, 4, 500, 2.0)
    assert m.extra["impressions"] == 3000 and m.extra["clicks"] == 9 and m.extra["note"] == "needs admin"
    assert set(summary.FETCHERS) == set(Platform)
