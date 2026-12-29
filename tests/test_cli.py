from __future__ import annotations

import sys
from dataclasses import dataclass, field

import pytest
from _core_helpers import FakePublisher, fake_module, install_fake_registry, make_home, media_file
from typer.testing import CliRunner

from postpilot import cli, config, queue
from postpilot.models import Platform, PostDraft, TopicIdea, TrendItem

runner = CliRunner()


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    yield h
    config.get_settings.cache_clear()


@pytest.fixture
def pubs(monkeypatch):
    p = {plat: FakePublisher(plat) for plat in Platform}
    install_fake_registry(monkeypatch, p)
    return p


def run(*args, input=None):
    return runner.invoke(cli.app, list(args), input=input)


@dataclass
class _Radar:
    items: list
    errors: dict = field(default_factory=dict)


def _fake_radar(monkeypatch):
    calls = {}

    def scan(sources=("youtube",), *, niche=None, region=None, limit=30, niche_only=False):
        calls["scan"] = {"sources": sources, "niche": niche, "region": region, "limit": limit}
        return _Radar(
            items=[TrendItem(source="youtube", title="LED tunnel at auto expo", score=0.9)],
            errors={"reddit": "not configured access_token=SECRETVALUE123"},
        )

    def ideas_from_trends(trends, niche=None, brand_notes="", *, max_ideas=5):
        calls["ideas"] = {"n": len(trends), "max": max_ideas}
        return [TopicIdea(topic="LED tunnels", angle="How it works", why_now="Expo week", formats=["reel"])]

    fake_module(monkeypatch, "postpilot.trends.radar", scan=scan, ideas_from_trends=ideas_from_trends)
    return calls


def test_version():
    res = run("--version")
    assert res.exit_code == 0
    assert "postpilot" in res.output


def test_init(tmp_path, monkeypatch):
    monkeypatch.setenv(config.HOME_ENV, str(tmp_path / "h"))
    config.get_settings.cache_clear()
    media = tmp_path / "vids"
    media.mkdir()
    res = run("init", "--media-dir", str(media), "--niche", "LED, expo")
    assert res.exit_code == 0, res.output
    assert "human approval" in res.output
    s = config.reload_settings()
    assert s.allowed_media_dirs == [media.resolve()]
    assert s.niche_keywords == ["LED", "expo"]
    again = run("init")
    assert "already exists" in again.output
    config.get_settings.cache_clear()


def test_status(home, pubs):
    pubs[Platform.X].connected = False
    res = run("status")
    assert res.exit_code == 0, res.output
    assert "youtube" in res.output and "yes" in res.output and "no" in res.output
    assert "human" in res.output
    assert "Queue: empty" in res.output


def test_status_without_platform_modules(home, monkeypatch):
    monkeypatch.setitem(sys.modules, "postpilot.platforms.registry", None)
    res = run("status")
    assert res.exit_code == 0, res.output
    assert "n/a" in res.output


def test_status_shows_auto_approve_warning(home, pubs):
    (home / "config.toml").write_text("[auto_approve]\nx = true\n")
    config.get_settings.cache_clear()
    res = run("status")
    assert "AUTO" in res.output


def test_bad_config_is_friendly(home):
    (home / "config.toml").write_text("not_a_field = 1\n")
    config.get_settings.cache_clear()
    res = run("status")
    assert res.exit_code == 1
    assert "Invalid settings" in res.output


def test_queue_flow(home, pubs):
    draft = PostDraft(platform=Platform.YOUTUBE, media_path=media_file(home), title="Wall", text="Hi")
    item = queue.submit(draft)
    res = run("queue", "ls")
    assert res.exit_code == 0 and "Wall" in res.output and "pending" in res.output
    res = run("queue", "publish", str(item.id), "--yes")
    assert res.exit_code == 1 and "approved by a person" in res.output
    res = run("queue", "show", str(item.id))
    assert "Fingerprint" in res.output
    res = run("queue", "approve", str(item.id), "--by", "Asha", input="y\n")
    assert res.exit_code == 0, res.output
    assert queue.get(item.id).approved_by == "Asha"
    res = run("queue", "publish", str(item.id), "--yes")
    assert res.exit_code == 0, res.output
    assert "Published" in res.output
    res = run("queue", "publish", str(item.id), "--yes")
    assert res.exit_code == 1 and "twice" in res.output
    res = run("queue", "log", str(item.id))
    assert "approve" in res.output and "published" in res.output
    res = run("queue", "ls", "--status", "published", "--json")
    assert '"status": "published"' in res.output


def test_queue_approve_prompt_declined(home):
    item = queue.submit(PostDraft(platform=Platform.X, text="hello"))
    res = run("queue", "approve", str(item.id), "--by", "Asha", input="n\n")
    assert res.exit_code == 1
    assert queue.get(item.id).status is queue.Status.PENDING


def test_queue_approve_prompt_accepted(home):
    item = queue.submit(PostDraft(platform=Platform.X, text="hello"))
    res = run("queue", "approve", str(item.id), "--by", "Asha", input="y\n")
    assert res.exit_code == 0, res.output
    assert queue.get(item.id).status is queue.Status.APPROVED


def test_queue_reject_and_errors(home):
    item = queue.submit(PostDraft(platform=Platform.X, text="hello"))
    res = run("queue", "reject", str(item.id), "--reason", "off brand", "--by", "Ravi")
    assert res.exit_code == 0
    assert queue.get(item.id).status is queue.Status.REJECTED
    assert run("queue", "show", "999").exit_code == 1
    assert run("queue", "ls", "--status", "bogus").exit_code == 1


def test_publish_failure_reported(home, monkeypatch):
    p = {plat: FakePublisher(plat, ok=False) for plat in Platform}
    install_fake_registry(monkeypatch, p)
    item = queue.submit(PostDraft(platform=Platform.X, text="hello"))
    queue.approve(item.id, "Asha")
    res = run("queue", "publish", str(item.id), "--yes")
    assert res.exit_code == 1
    assert "failed" in res.output


def test_connect(home, pubs):
    pubs[Platform.LINKEDIN].connected = False
    res = run("connect", "linkedin")
    assert res.exit_code == 0, res.output
    assert pubs[Platform.LINKEDIN].connected
    assert run("connect", "myspace").exit_code == 1


def test_connect_client_secret(home, tmp_path, monkeypatch):
    seen = {}

    class YT(FakePublisher):
        def connect(self, client_secret_path=None):
            seen["path"] = client_secret_path

    install_fake_registry(monkeypatch, {Platform.YOUTUBE: YT(Platform.YOUTUBE)})
    secret = tmp_path / "client_secret.json"
    secret.write_text("{}")
    res = run("connect", "youtube", "--client-secret", str(secret))
    assert res.exit_code == 0, res.output
    assert seen["path"] == secret.resolve()
    res = run("connect", "youtube", "--client-secret", str(tmp_path / "missing.json"))
    assert res.exit_code == 1


def test_connect_client_secret_not_supported(home, pubs, tmp_path):
    secret = tmp_path / "s.json"
    secret.write_text("{}")
    res = run("connect", "x", "--client-secret", str(secret))
    assert res.exit_code == 1
    assert "does not use" in res.output


def test_connect_error_is_scrubbed(home, monkeypatch):
    class Bad(FakePublisher):
        def connect(self):
            raise RuntimeError("denied refresh_token=abcdef123456")

    install_fake_registry(monkeypatch, {Platform.X: Bad(Platform.X)})
    res = run("connect", "x")
    assert res.exit_code == 1
    assert "abcdef123456" not in res.output


def test_trends_and_ideas(home, monkeypatch):
    calls = _fake_radar(monkeypatch)
    res = run("trends", "--limit", "5")
    assert res.exit_code == 0, res.output
    assert "LED tunnel" in res.output
    assert "SECRETVALUE123" not in res.output
    assert calls["scan"]["region"] == "US"  # TZ=UTC in tests: no country hint, so the US default
    assert calls["scan"]["limit"] == 5
    res = run("trends", "--source", "youtube", "--json")
    assert '"title": "LED tunnel at auto expo"' in res.output
    res = run("ideas", "--max", "3")
    assert res.exit_code == 0, res.output
    assert "LED tunnels" in res.output
    assert calls["ideas"]["max"] == 3


def test_missing_feature_is_friendly(home, monkeypatch):
    monkeypatch.setitem(sys.modules, "postpilot.trends.radar", None)
    res = run("trends")
    assert res.exit_code == 1
    assert "not available" in res.output


def test_draft_and_submit(home, monkeypatch):
    video = media_file(home)

    def drafts_from_video(video_path, notes="", platforms=None, *, title=None, allowed_dirs=None, **kw):
        return {p: PostDraft(platform=p, title=title or "T", text=f"{notes} for {p.value}")
                for p in platforms}

    fake_module(monkeypatch, "postpilot.content.writer", drafts_from_video=drafts_from_video)
    res = run("draft", str(video), "-p", "youtube,x", "--notes", "Kinetic wall", "--submit")
    assert res.exit_code == 0, res.output
    assert "Kinetic wall for youtube" in res.output
    items = queue.list_items()
    assert {i.platform for i in items} == {Platform.YOUTUBE, Platform.X}
    assert all(i.status is queue.Status.PENDING for i in items)
    assert all(i.draft.media_path == video.resolve() for i in items)
    yt = next(i for i in items if i.platform is Platform.YOUTUBE)
    assert yt.draft.privacy.value == "private"


def test_draft_rejects_outside_path(home, tmp_path, monkeypatch):
    outside = tmp_path / "other.mp4"
    outside.write_bytes(b"x")
    res = run("draft", str(outside))
    assert res.exit_code == 1
    assert "outside the allowed" in res.output


def test_variants(home, monkeypatch, tmp_path):
    video = media_file(home)
    seen = {}

    def make_variants(path, targets=("youtube_master",), *, out_dir=None, allowed_dirs=None):
        seen.update(path=path, out_dir=out_dir, targets=list(targets), allowed=allowed_dirs)
        return {"reels": out_dir / "clip_reels.mp4"}

    fake_module(monkeypatch, "postpilot.media.transcode", make_variants=make_variants)
    res = run("variants", str(video), "--preset", "instagram_reel")
    assert res.exit_code == 0, res.output
    assert "clip_reels.mp4" in res.output
    assert seen["targets"] == ["instagram_reel"]
    assert seen["out_dir"].is_dir()
    assert seen["allowed"] == config.get_settings().allowed_media_dirs
    res = run("variants", str(video), "--out", str(tmp_path / "elsewhere"))
    assert res.exit_code == 1


def test_variants_failure_is_friendly(home, monkeypatch):
    def make_variants(path, targets=(), *, out_dir=None, allowed_dirs=None):
        raise KeyError("unknown preset 'tiktok'")

    fake_module(monkeypatch, "postpilot.media.transcode", make_variants=make_variants)
    res = run("variants", str(media_file(home)), "--preset", "tiktok")
    assert res.exit_code == 1
    assert "Could not make variants" in res.output


def test_analytics(home, monkeypatch):
    seen = {}

    def collect_summary(days=28, platforms=None):
        seen.update(days=days, platforms=platforms)
        return [{"platform": "youtube", "views": 10}]

    def format_summary(metrics):
        return "Platform Views\nyoutube 10"

    fake_module(monkeypatch, "postpilot.analytics.summary", collect_summary=collect_summary,
                format_summary=format_summary)
    res = run("analytics", "--days", "7", "-p", "youtube")
    assert res.exit_code == 0, res.output
    assert "youtube 10" in res.output
    assert seen == {"days": 7, "platforms": [Platform.YOUTUBE]}
    res = run("analytics", "--json")
    assert '"views": 10' in res.output
    fake_module(monkeypatch, "postpilot.analytics.summary")
    res = run("analytics")
    assert res.exit_code == 1
    assert "not available" in res.output


def test_helpers():
    assert cli.to_jsonable({"a": [Platform.X]}) == {"a": ["x"]}

    assert cli.load_feature("json", "dumps") is __import__("json").dumps
    with pytest.raises(cli.FeatureUnavailable, match="does not provide"):
        cli.load_feature("json", "nope")
    with pytest.raises(cli.FeatureUnavailable, match="not available"):
        cli.load_feature("postpilot_missing_module_xyz", "x")
