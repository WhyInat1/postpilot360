# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import keyring.core
import pytest
from _core_helpers import FakePublisher, install_fake_registry, make_home, media_file
from pp_fakes import MemoryKeyring
from typer.testing import CliRunner

from postpilot import cli, config, queue, secrets
from postpilot.analytics import report360 as r360
from postpilot.models import Platform
from postpilot.vfx import effects

runner = CliRunner()


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(keyring.core, "_keyring_backend", MemoryKeyring())
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    secrets._forget_all()
    yield h
    config.get_settings.cache_clear()


def run(*args, input=None):
    return runner.invoke(cli.app, list(args), input=input)


class ConnectRecorder(FakePublisher):
    def __init__(self, platform):
        super().__init__(platform)
        self.kwargs = None

    def connect(self, client_secrets_file=None, *, enable_playlists=False, organization_urn=None):
        self.kwargs = {"file": client_secrets_file, "playlists": enable_playlists, "org": organization_urn}


@pytest.fixture
def recorders(monkeypatch):
    p = {plat: ConnectRecorder(plat) for plat in Platform}
    install_fake_registry(monkeypatch, p)
    return p


def test_connect_youtube_scopes_flags(home, recorders):
    assert run("connect", "youtube", "--enable-playlists").exit_code == 0
    assert recorders[Platform.YOUTUBE].kwargs["playlists"] is True
    assert run("connect", "youtube", "--enable-comments").exit_code == 0
    assert recorders[Platform.YOUTUBE].kwargs["playlists"] is True
    res = run("connect", "x", "--enable-playlists")
    assert res.exit_code == 1 and "YouTube" in res.output


def test_connect_linkedin_organization(home, recorders):
    res = run("connect", "linkedin", "--organization", "urn:li:organization:12345")
    assert res.exit_code == 0, res.output
    assert recorders[Platform.LINKEDIN].kwargs["org"] == "urn:li:organization:12345"
    assert run("connect", "linkedin", "--organization", "acme").exit_code == 1
    assert run("connect", "youtube", "--organization", "urn:li:organization:1").exit_code == 1


@pytest.mark.parametrize(
    "name,service,keys",
    [
        ("youtube-trends", "youtube_trends", ["api_key"]),
        ("anthropic", "anthropic", ["api_key"]),
        ("elevenlabs", "elevenlabs", ["api_key"]),
        ("reddit", "reddit", ["client_id", "client_secret"]),
    ],
)
def test_connect_key_stores(home, monkeypatch, name, service, keys):
    prompts = []
    values = iter(["value-one-123", "value-two-456"])

    def fake_getpass(prompt):
        prompts.append(prompt)
        return next(values)

    monkeypatch.setattr(cli.getpass, "getpass", fake_getpass)
    res = run("connect", name)
    assert res.exit_code == 0, res.output
    assert all("hidden" in p for p in prompts) and len(prompts) == len(keys)
    stored = [secrets.get_secret(service, key) for key in keys]
    assert stored == ["value-one-123", "value-two-456"][: len(keys)]
    assert "value-one-123" not in res.output


def test_connect_key_store_rejects_empty(home, monkeypatch):
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "  ")
    res = run("connect", "anthropic")
    assert res.exit_code == 1 and secrets.get_secret("anthropic", "api_key") is None
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "has space")
    assert run("connect", "anthropic").exit_code == 1


def test_design_commands(home, monkeypatch):
    from postpilot.design import carousel, poster

    calls = {}

    def fake(name):
        def fn(*args, **kwargs):
            calls[name] = (args, kwargs)
            return args[1] if name != "quote" else args[2]

        return fn

    monkeypatch.setattr(poster, "make_poster", fake("poster"))
    monkeypatch.setattr(poster, "make_quote_card", fake("quote"))
    monkeypatch.setattr(poster, "make_thumbnail", fake("thumb"))
    monkeypatch.setattr(poster, "make_story_frame", fake("story"))
    out = home / "media" / "p.png"
    assert run("design", "poster", "Kinetic wall", "--out", str(out), "--cta", "Book a demo").exit_code == 0
    assert calls["poster"][1]["cta"] == "Book a demo"
    assert run("design", "quote", "Make it move", "--author", "Ravi", "--out", str(out)).exit_code == 0
    assert run("design", "thumbnail", "BIG WALL", "--out", str(out)).exit_code == 0
    assert run("design", "story", "Swipe up", "--out", str(out), "--platform", "facebook").exit_code == 0
    assert calls["story"][1]["platform"] is Platform.FACEBOOK
    outside = run("design", "poster", "x", "--out", str(home.parent / "elsewhere" / "p.png"))
    assert outside.exit_code == 1 and "outside" in outside.output

    seen = {}
    monkeypatch.setattr(
        carousel, "render_carousel", lambda slides, target, **kw: seen.update(s=slides, t=target) or [target]
    )
    res = run("design", "carousel", "-s", "Hook|Body", "-s", "End|Bye", "--out", str(home / "media" / "car"))
    assert res.exit_code == 0, res.output
    assert [s.title for s in seen["s"]] == ["Hook", "End"]
    assert run("design", "carousel", "-s", "a", "--out", str(out), "--platform", "tiktok").exit_code == 1


def test_design_error_is_friendly(home, monkeypatch):
    from postpilot.design import poster

    def boom(*a, **k):
        raise ValueError("Headline is placeholder text")

    monkeypatch.setattr(poster, "make_poster", boom)
    res = run("design", "poster", "Lorem", "--out", str(home / "media" / "p.png"))
    assert res.exit_code == 1 and "placeholder" in res.output


def test_voice_and_vfx_and_meme(home, monkeypatch):
    from postpilot.memes import meme
    from postpilot.vfx import blender
    from postpilot.voice import tts

    video, wav = media_file(home, "v.mp4"), media_file(home, "a.wav")
    monkeypatch.setattr(tts, "synthesize", lambda text, voice, out, backend="auto", **kw: out)
    monkeypatch.setattr(tts, "get_backend", lambda name="auto": tts.KokoroBackend())
    monkeypatch.setattr(tts, "mix_voiceover", lambda v, a, o, **kw: o)
    res = run("voice", "say", "Hello", "--voice", "af_heart", "--out", str(home / "media" / "vo.wav"))
    assert res.exit_code == 0 and "ai_usage" in res.output
    assert run("voice", "mix", str(video), str(wav), "--out", str(home / "media" / "m.mp4")).exit_code == 0

    applied = {}
    monkeypatch.setattr(effects, "apply_effects", lambda s, d, fx, crf=18: applied.update(fx=fx) or d)
    res = run(
        "vfx",
        "apply",
        str(video),
        "--out",
        str(home / "media" / "fx.mp4"),
        "-e",
        "zoom_punch:at=1.5,strength=1.2",
        "-e",
        "film_grain",
    )
    assert res.exit_code == 0, res.output
    assert [e.name for e in applied["fx"]] == ["zoom_punch", "film_grain"]
    bad = run("vfx", "apply", str(video), "--out", str(home / "media" / "fx.mp4"), "-e", "explode")
    assert bad.exit_code == 1 and "Unknown effect" in bad.output
    monkeypatch.setattr(effects, "speed_ramp", lambda s, d, a, b, f: d)
    assert (
        run(
            "vfx", "speed", str(video), "--out", str(home / "media" / "s.mp4"), "--start", "1", "--end", "2"
        ).exit_code
        == 0
    )
    model = media_file(home, "m.glb")
    monkeypatch.setattr(blender, "turntable", lambda m, o, **kw: o / "turntable.mp4")
    assert run("vfx", "turntable", str(model), "--out-dir", str(home / "media" / "tt")).exit_code == 0

    monkeypatch.setattr(meme, "caption_image", lambda out, **kw: out)
    monkeypatch.setattr(meme, "caption_video", lambda src, out, **kw: out)
    assert (
        run(
            "meme", "image", "--out", str(home / "media" / "m.png"), "--template", "drake", "--top", "a"
        ).exit_code
        == 0
    )
    assert (
        run("meme", "video", str(video), "--out", str(home / "media" / "m2.mp4"), "--top", "a").exit_code == 0
    )


def test_report360_command(home, monkeypatch):
    def fake_build(days=7, platforms=None):
        return r360.build_report([], days=days)

    monkeypatch.setattr(r360, "build_360", fake_build)
    res = run("report360", "--days", "7")
    assert res.exit_code == 0, res.output
    assert (home / "reports" / "report360.md").is_file() and (home / "reports" / "report360.html").is_file()
    assert run("report360", "--json").exit_code == 0
    assert run("report360", "--out", str(home.parent / "nowhere")).exit_code == 1


def test_growth_commands(home, monkeypatch):
    monkeypatch.setattr(
        r360, "collect_post_metrics", lambda days, platforms: ([], {"youtube": "Not connected."})
    )
    res = run("growth", "times", "-p", "youtube", "--n", "3")
    assert res.exit_code == 0 and "default" in res.output
    assert run("growth", "times", "-p", "x", "--no-history", "--json").exit_code == 0

    assert run("growth", "experiment", "new", "--name", "T", "-p", "youtube", "-v", "A").exit_code == 1
    res = run("growth", "experiment", "new", "--name", "Title test", "-p", "youtube", "-v", "A", "-v", "B")
    assert res.exit_code == 0
    exp_id = res.output.split()[1]
    assert (
        run(
            "growth", "experiment", "record", exp_id, "A", "--impressions", "1000", "--conversions", "50"
        ).exit_code
        == 0
    )
    assert (
        run(
            "growth", "experiment", "record", exp_id, "B", "--impressions", "1000", "--conversions", "80"
        ).exit_code
        == 0
    )
    res = run("growth", "experiment", "analyze", exp_id)
    assert res.exit_code == 0 and "p=" in res.output
    assert exp_id in run("growth", "experiment", "ls").output

    ics = home / "media" / "plan.ics"
    res = run(
        "growth",
        "calendar",
        "-t",
        "Kinetic wall",
        "-t",
        "LED floor",
        "--start",
        "2027-01-04",
        "-p",
        "youtube",
        "-p",
        "linkedin",
        "--out",
        str(ics),
    )
    assert res.exit_code == 0, res.output
    assert ics.read_text().startswith("BEGIN:VCALENDAR")
    assert run("growth", "calendar", "-t", "x", "--start", "soon").exit_code == 1


def test_brief_rights_comments(home, monkeypatch):
    res = run("brief", "new", "--objective", "20 enquiries", "-p", "linkedin", "--deadline", "2027-01-10")
    assert res.exit_code == 0
    bid = res.output.split()[-1]
    assert "20 enquiries" in run("brief", "show", bid).output
    assert bid in run("brief", "ls").output
    assert run("brief", "show", "../x").exit_code == 1

    res = run("rights", "add", "--asset", "track.mp3", "--licence", "own", "--kind", "music")
    rid = res.output.split()[-1]
    assert run("rights", "check", rid, "-p", "youtube").exit_code == 0
    assert rid in run("rights", "ls").output
    assert run("rights", "revoke", rid).exit_code == 0
    assert run("rights", "check", rid).exit_code == 1

    res = run(
        "comments",
        "reply",
        "-p",
        "youtube",
        "--comment",
        "c1",
        "--comment-text",
        "Price?",
        "--text",
        "Please message us your dates.",
    )
    assert res.exit_code == 0, res.output
    item = queue.list_items(item_type="reply")[0]
    assert item.status is queue.Status.PENDING and item.draft.extra["reply_to_id"] == "c1"
    assert "reply" in run("queue", "show", str(item.id)).output


def test_effect_parser():
    e = effects.parse_effect_spec("kinetic_text:text=Hello,start=0.5,end=3")
    assert e.name == "kinetic_text"
    with pytest.raises(effects.VfxError, match="does not take"):
        effects.parse_effect_spec("film_grain:fontfile=/etc/passwd")
    with pytest.raises(effects.VfxError, match="key=value"):
        effects.parse_effect_spec("zoom_punch:1.5")
    assert effects.make_effect("light_leak", colors="#FF0000|#00FF00").params["colors"] == [
        "#FF0000",
        "#00FF00",
    ]
    assert effects._coerce("true") is True and effects._coerce("none") is None and effects._coerce("3") == 3
