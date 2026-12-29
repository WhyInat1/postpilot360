import re
from datetime import datetime, timedelta, timezone

import pytest

from postpilot.analytics.report360 import (
    PostMetric,
    build_report,
    heatmap,
    kpis,
    latest_snapshots,
    to_html,
    to_markdown,
    write_report,
)
from postpilot.models import Platform

NOW = datetime(2027, 1, 11, 12, 0, tzinfo=timezone.utc)
IST = "Asia/Kolkata"


def m(
    pid,
    platform=Platform.INSTAGRAM,
    days_ago=1.0,
    impressions=1000,
    likes=50,
    comments=5,
    shares=3,
    saves=2,
    **kw,
):
    return PostMetric(
        platform=platform,
        post_id=pid,
        published_at=NOW - timedelta(days=days_ago),
        impressions=impressions,
        likes=likes,
        comments=comments,
        shares=shares,
        saves=saves,
        **kw,
    )


def test_metric_properties():
    x = m("a")
    assert x.engagement == 60 and x.engagement_rate == pytest.approx(0.06)
    assert PostMetric(platform="youtube", post_id="v", published_at=NOW, views=200, likes=10).exposure == 200
    assert PostMetric(platform="x", post_id="t", published_at=NOW).engagement_rate == 0.0
    naive = PostMetric(platform="x", post_id="t", published_at=datetime(2027, 1, 1))
    assert naive.published_at.tzinfo is timezone.utc


def test_latest_snapshot_wins():
    old = m("a", likes=1, captured_at=NOW - timedelta(days=1))
    new = m("a", likes=99, captured_at=NOW)
    other = m("a", platform=Platform.X)
    snaps = latest_snapshots([new, old, other])
    assert len(snaps) == 2 and {s.likes for s in snaps} == {99, 50}


def test_kpis_pooled_rate():
    k = kpis(
        [
            m("a", impressions=1000, likes=100, comments=0, shares=0, saves=0),
            m("b", impressions=9000, likes=0, comments=0, shares=0, saves=0),
        ]
    )
    assert k.posts == 2 and k.engagement_rate == pytest.approx(0.01)


def test_week_over_week_and_rankings():
    data = [m(f"c{i}", days_ago=1 + i * 0.5, likes=10 * (i + 1)) for i in range(8)]
    data += [m(f"p{i}", days_ago=8 + i, likes=20) for i in range(3)]
    data += [m("tiny", days_ago=2, impressions=10, likes=9)]
    r = build_report(data, now=NOW, tz_name=IST, top_n=3)
    ig = next(s for s in r.platforms if s.platform == Platform.INSTAGRAM)
    assert ig.current.posts == 9 and ig.previous.posts == 3
    assert ig.wow["posts"].pct == pytest.approx(200.0)
    assert r.overall is not None and r.overall.platform is None
    assert [p.post_id for p in r.top_posts] == ["c7", "c6", "c5"]
    assert "tiny" not in {p.post_id for p in r.top_posts + r.bottom_posts}
    assert r.bottom_posts[0].post_id == "c0"


def test_new_platform_has_no_pct():
    r = build_report([m("y", platform=Platform.YOUTUBE)], now=NOW, tz_name=IST)
    yt = r.platforms[0]
    assert yt.wow["impressions"].pct is None and yt.wow["impressions"].current == 1000
    assert "new" in to_markdown(r)


def test_heatmap_uses_local_time():
    # 03:30 UTC on a Monday is 09:00 IST Monday
    post = PostMetric(
        platform="linkedin",
        post_id="l",
        published_at=datetime(2027, 1, 4, 3, 30, tzinfo=timezone.utc),
        impressions=100,
        likes=10,
    )
    from zoneinfo import ZoneInfo

    grid, counts = heatmap([post], ZoneInfo(IST))
    assert grid[0][9] == pytest.approx(0.1) and counts[0][9] == 1 and grid[0][3] is None


def test_best_slots_need_two_posts():
    base = datetime(2027, 1, 4, 13, 30, tzinfo=timezone.utc)  # 19:00 IST Monday
    posts = [
        PostMetric(
            platform="instagram",
            post_id=f"s{i}",
            published_at=base - timedelta(weeks=i),
            impressions=1000,
            likes=80,
        )
        for i in range(3)
    ]
    r = build_report(posts, now=NOW, tz_name=IST)
    assert r.best_slots[0][:2] == ("Mon", 19) and r.best_slots[0][3] == 3
    lonely = build_report([m("a")], now=NOW, tz_name=IST)
    assert not lonely.best_slots and any("best-hour" in n for n in lonely.notes)


def test_follower_growth():
    a = m("a", days_ago=5, followers_total=1000, captured_at=NOW - timedelta(days=5))
    b = m("b", days_ago=1, followers_total=1120, captured_at=NOW)
    r = build_report([a, b], now=NOW, tz_name=IST)
    assert r.platforms[0].followers_latest == 1120 and r.platforms[0].followers_delta == 120


def test_markdown_and_html_outputs(tmp_path):
    hostile = m("h", title="<script>alert(1)</script> | pipe", url="javascript:alert(1)")
    good = m("g", title="Wall build", url="https://youtu.be/abc")
    r = build_report([hostile, good], now=NOW, tz_name=IST)
    md = to_markdown(r)
    assert "| Metric | This week | Last week | Change |" in md and "## Top performers" in md
    page = to_html(r)
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert "javascript:" not in page and "href='https://youtu.be/abc'" in page
    assert not re.search(r"https?://", page.split("<main>")[0]), "no external assets in head"
    md_path, html_path = write_report(r, tmp_path / "reports")
    assert md_path.read_text().startswith("# 360 social report") and html_path.suffix == ".html"


def test_empty_report():
    r = build_report([], now=NOW, tz_name=IST)
    assert r.overall is None and r.platforms == [] and to_html(r).endswith("</html>")
