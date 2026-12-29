from __future__ import annotations

import json
import sys
import types
from types import SimpleNamespace

import pytest
from _core_helpers import make_home
from PIL import Image
from typer.testing import CliRunner

from postpilot import cli, config, mcp_server, queue
from postpilot.design import retouch as rt
from postpilot.growth import ads_plan as ap
from postpilot.localize import translate as tr
from postpilot.mcp_server import ToolFailure
from postpilot.media.srt import parse_srt, timestamp

runner = CliRunner()
SRT = (
    f"1\n{timestamp(0.5)} --> {timestamp(2)}\nVisit https://c360.in/x now\n\n"
    f"2\n{timestamp(2.5)} --> {timestamp(4.25)}\nFollow @craftech360\nfor more\n"
)


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    yield h
    config.get_settings.cache_clear()


class FakeLLM:
    """Echoes placeholders back inside a fake translation, like a well-behaved model."""

    def __init__(self, mode="ok"):
        self.mode = mode
        self.prompts = []
        self.messages = self

    def create(self, **kw):
        self.prompts.append(kw)
        user = kw["messages"][0]["content"]
        if self.mode == "drop":
            reply = "अनुवाद"
        elif self.mode == "srt":
            lines = [ln.split("\t", 1)[1] for ln in user.splitlines()]
            reply = json.dumps([f"हिंदी {ln}" for ln in lines], ensure_ascii=False)
        elif self.mode == "short":
            reply = json.dumps(["one"])
        else:
            reply = f"हिंदी: {user}"
        return SimpleNamespace(content=[SimpleNamespace(text=reply)])


# ---------------------------------------------------------------- localize


def test_protect_and_restore():
    masked, table = tr.protect("See https://a.in/x and @c360 #KineticWall by Craftech 360", ["Craftech 360"])
    assert "https://" not in masked and "@c360" not in masked and "Craftech 360" not in masked
    assert tr.restore(masked, table) == "See https://a.in/x and @c360 #KineticWall by Craftech 360"
    with pytest.raises(tr.LocalizeError, match="dropped"):
        tr.restore("nothing", table)


def test_translate_text_keeps_protected_items(home):
    llm = FakeLLM()
    out = tr.translate_text(
        "Our new wall https://c360.in/w #KineticWall", "hi", client=llm, brand_name="Craftech 360"
    )
    assert out.startswith("हिंदी") and "https://c360.in/w" in out and "#KineticWall" in out
    assert "Hindi" in llm.prompts[0]["system"]
    with pytest.raises(tr.LocalizeError, match="dropped"):
        tr.translate_text("Visit https://c360.in", "kn", client=FakeLLM("drop"))
    with pytest.raises(tr.LocalizeError, match="Unsupported"):
        tr.translate_text("x", "fr", client=llm)


def test_translate_refuses_without_llm(home):
    with pytest.raises(tr.LocalizeError, match="needs Claude"):
        tr.translate_text("hello", "ta")


def test_translate_text_platform_limit(home):
    out = tr.translate_text("x" * 300, "te", client=FakeLLM(), platform="x")
    assert len(out) <= 280


def test_translate_srt_keeps_timing(home):
    out = tr.translate_srt(SRT, "ar", client=FakeLLM("srt"), brand_name="")
    a, b = parse_srt(SRT), parse_srt(out)
    assert [(c.start, c.end) for c in a] == [(c.start, c.end) for c in b]
    assert "https://c360.in/x" in b[0].text and b[0].text.startswith("هندي") is False
    assert b[1].text == "हिंदी Follow @craftech360\nfor more"
    with pytest.raises(tr.LocalizeError, match="nothing was changed"):
        tr.translate_srt(SRT, "hi", client=FakeLLM("short"))
    with pytest.raises(tr.LocalizeError, match="valid SRT"):
        tr.translate_srt("garbage", "hi", client=FakeLLM("srt"))


def test_translate_srt_file_paths(home, monkeypatch, tmp_path):
    src = home / "media" / "talk.srt"
    src.write_text(SRT, encoding="utf-8")
    out = tr.translate_srt_file(src, "hi", client=FakeLLM("srt"))
    assert out.name == "talk.hi.srt" and out.is_file()
    outside = tmp_path / "x.srt"
    outside.write_text(SRT)
    with pytest.raises(config.PathNotAllowedError):
        tr.translate_srt_file(outside, "hi", client=FakeLLM("srt"))


def test_localize_cli_and_mcp_without_key(home):
    res = runner.invoke(cli.app, ["localize", "text", "hello", "--lang", "hi"])
    assert res.exit_code == 1 and "needs Claude" in res.output
    with pytest.raises(ToolFailure, match="needs Claude"):
        mcp_server.localize_text("hello", ["kn"])
    src = home / "media" / "s.srt"
    src.write_text(SRT)
    with pytest.raises(ToolFailure, match="needs Claude"):
        mcp_server.localize_subtitles(str(src), ["ta"])


def test_localize_cli_with_fake_client(home, monkeypatch):
    from postpilot.content import llm

    monkeypatch.setattr(llm, "get_client", lambda: FakeLLM("srt"))
    src = home / "media" / "s.srt"
    src.write_text(SRT)
    res = runner.invoke(cli.app, ["localize", "srt", str(src), "-l", "hi", "-l", "kn"])
    assert res.exit_code == 0, res.output
    assert (home / "media" / "s.hi.srt").is_file() and (home / "media" / "s.kn.srt").is_file()


# ---------------------------------------------------------------- retouch


def _photo(path, color=(120, 90, 60), size=(400, 300), exif=True):
    img = Image.new("RGB", size, color)
    for x in range(0, size[0], 40):
        img.paste((200, 180, 150), (x, 0, x + 10, size[1]))
    kwargs = {}
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "SecretCam"  # Make
        kwargs["exif"] = ex
    img.save(path, **kwargs)
    return path


def test_filters():
    img = Image.new("RGB", (50, 50), (100, 100, 100))
    img.paste((140, 140, 140), (0, 0, 25, 50))
    assert rt.auto_levels(img).getextrema()[0][1] > 140
    warm = Image.new("RGB", (10, 10), (200, 120, 80))
    r, g, b = rt.white_balance(warm).getpixel((0, 0))
    assert abs(r - b) < abs(200 - 80)
    assert rt.sharpen(img, 0) is img
    assert rt.crop_to(img, (30, 20)).size == (30, 20)
    assert rt.crop_to(Image.new("RGB", (2000, 1000)), "instagram_portrait").size == (1080, 1350)
    with pytest.raises(rt.RetouchError):
        rt.crop_to(img, "billboard")


def test_retouch_end_to_end_strips_exif(home, tmp_path):
    src = _photo(home / "media" / "in.jpg")
    assert Image.open(src).getexif()
    out = rt.retouch(src, home / "media" / "out.jpg", size="instagram_square", strip="all")
    img = Image.open(out)
    assert img.size == (1080, 1080) and not img.getexif()
    with pytest.raises(rt.RetouchError, match="differ"):
        rt.retouch(src, src)
    with pytest.raises(config.PathNotAllowedError):
        rt.retouch(src, tmp_path / "x.jpg")
    with pytest.raises(rt.RetouchError, match="Save as"):
        rt.retouch(_photo(home / "media" / "a.png"), home / "media" / "o.gif")


def _gps_photo(path):
    img = Image.new("RGB", (300, 200), (90, 120, 150))
    ex = Image.Exif()
    ex[0x010F] = "Canon"
    ex[0x0110] = "EOS R6"
    ex[0x0112] = 6  # rotated: the output must be upright with no orientation tag
    ex.get_ifd(0x8769)[0x9003] = "2026:12:01 10:00:00"
    gps = ex.get_ifd(0x8825)
    gps[1], gps[2] = "N", (12.0, 58.0, 0.0)
    img.save(path, exif=ex.tobytes())
    return path


def test_retouch_default_drops_gps_keeps_camera(home):
    src = _gps_photo(home / "media" / "geo.jpg")
    out = rt.retouch(src, home / "media" / "geo_out.jpg")
    ex = Image.open(out).getexif()
    assert ex[0x010F] == "Canon" and ex[0x0110] == "EOS R6"
    assert ex.get_ifd(0x8769)[0x9003] == "2026:12:01 10:00:00"
    assert 0x8825 not in ex and not ex.get_ifd(0x8825)
    assert 0x0112 not in ex
    assert Image.open(out).size == (200, 300)  # turned upright from orientation 6


def test_retouch_strip_modes(home):
    src = _gps_photo(home / "media" / "geo2.jpg")
    keep = Image.open(rt.retouch(src, home / "media" / "keep.png", strip="none")).getexif()
    assert keep.get_ifd(0x8825)[1] == "N" and keep[0x010F] == "Canon"
    assert not Image.open(rt.retouch(src, home / "media" / "none.png", strip="all")).getexif()
    with pytest.raises(rt.RetouchError, match="strip must be"):
        rt.retouch(src, home / "media" / "bad.jpg", strip="location")
    assert rt.exif_for_output(Image.new("RGB", (4, 4))) is None


def test_background_removal_model_allowlist(home, monkeypatch):
    with pytest.raises(rt.RetouchError, match="not allowed"):
        rt.remove_background(Image.new("RGB", (4, 4)), "bria-rmbg")
    monkeypatch.setitem(sys.modules, "rembg", None)
    with pytest.raises(rt.RetouchError, match="retouch extra"):
        rt.remove_background(Image.new("RGB", (4, 4)), "u2net")
    fake = types.ModuleType("rembg")
    fake.new_session = lambda name: name
    fake.remove = lambda img, session: img.convert("RGBA")
    monkeypatch.setitem(sys.modules, "rembg", fake)
    src = _photo(home / "media" / "p.png", exif=False)
    out = rt.retouch(src, home / "media" / "cut.png", remove_bg=True)
    assert Image.open(out).mode == "RGBA"
    with pytest.raises(rt.RetouchError, match="transparency"):
        rt.retouch(src, home / "media" / "cut.jpg", remove_bg=True)


def test_alt_text_draft_and_llm(home):
    src = _photo(home / "media" / "w.jpg", color=(20, 20, 20))
    draft = rt.alt_text(src, "Kinetic LED wall at Auto Expo", use_llm=False)
    assert draft.startswith("Kinetic LED wall at Auto Expo.") and "landscape" in draft

    class Vision:
        def __init__(self):
            self.messages = self
            self.kw = None

        def create(self, **kw):
            self.kw = kw
            return SimpleNamespace(
                content=[SimpleNamespace(text="A dark kinetic wall of 400 moving panels.")]
            )

    v = Vision()
    assert rt.alt_text(src, client=v) == "A dark kinetic wall of 400 moving panels."
    assert v.kw["messages"][0]["content"][0]["type"] == "image"


def test_retouch_cli_and_mcp(home):
    src = _photo(home / "media" / "r.jpg")
    res = runner.invoke(
        cli.app,
        [
            "retouch",
            str(src),
            "--out",
            str(home / "media" / "r2.jpg"),
            "--size",
            "youtube_thumbnail",
            "--alt",
            "--context",
            "Stall",
        ],
    )
    assert res.exit_code == 0, res.output
    assert "Alt text" in res.output and Image.open(home / "media" / "r2.jpg").size == (1280, 720)
    out = mcp_server.photo_retouch(
        str(src), alt_text=True, context="Stall", out_path=str(home / "media" / "r3.png")
    )
    assert out["path"].endswith("r3.png") and out["alt_text"] and out["strip"] == "gps"
    stripped = mcp_server.photo_retouch(str(src), strip="all", out_path=str(home / "media" / "r4.jpg"))
    assert not Image.open(stripped["path"]).getexif()
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.photo_retouch(str(src), out_path="/etc/x.png")


# ---------------------------------------------------------------- ads plan


def test_utm_helper():
    url = ap.utm("https://c360.in/p?ref=a&utm_source=old#top", "Instagram", "paid social", "Q1 Launch!", "v1")
    assert url == (
        "https://c360.in/p?ref=a&utm_source=instagram&utm_medium=paid_social&utm_campaign=q1_launch"
        "&utm_content=v1#top"
    )
    with pytest.raises(ap.AdsPlanError):
        ap.utm("javascript:alert(1)", "a", "b", "c")
    with pytest.raises(ap.AdsPlanError):
        ap.utm("https://x.in", "", "b", "c")


def test_draft_plan():
    plan = ap.draft_plan(
        "leads",
        100_000,
        30,
        "https://c360.in/k",
        ["Your stall can move.", "A wall that dances."],
        brand_name="Craftech 360",
        audience=ap.Audience(job_titles=["Brand Manager"]),
    )
    assert plan.status == "draft"
    assert abs(sum(b.total for b in plan.budgets) - 100_000) < 1
    assert plan.budgets[0].platform.value == "linkedin"
    assert len(plan.variants) == 2 * len(plan.budgets)
    ids = [v.id for v in plan.variants]
    assert len(set(ids)) == len(ids)
    assert all(f"utm_content={v.id}" in v.landing_url for v in plan.variants)
    md = ap.to_markdown(plan)
    assert "No ads were created and no money was spent" in md and "Brand Manager" in md


def test_draft_plan_validation_and_warnings():
    small = ap.draft_plan(
        "awareness", 3000, 30, "https://c360.in", ["Hook"], platforms=["instagram", "youtube"]
    )
    assert {b.platform.value for b in small.budgets} == {"instagram", "youtube"}
    assert small.warnings
    with pytest.raises(ap.AdsPlanError):
        ap.draft_plan("awareness", 0, 30, "https://c360.in", ["h"])
    with pytest.raises(ap.AdsPlanError):
        ap.draft_plan("awareness", 10, 30, "https://c360.in", [" "])
    with pytest.raises(ap.AdsPlanError):
        ap.draft_plan("sales", 10, 30, "https://c360.in", ["h"])


def test_ads_module_never_touches_the_network():
    import inspect

    source = inspect.getsource(ap)
    assert "httpx" not in source and "requests" not in source and "googleapiclient" not in source


def test_ads_plan_cli_and_mcp(home):
    res = runner.invoke(
        cli.app,
        [
            "ads-plan",
            "--objective",
            "traffic",
            "--budget",
            "50000",
            "--days",
            "14",
            "--url",
            "https://c360.in",
            "--hook",
            "See it move",
        ],
    )
    assert res.exit_code == 0, res.output
    assert list((home / "ads").glob("*.json")) and "Nothing was sent" in res.output
    out = mcp_server.ads_plan_draft("video_views", 20000, 10, "https://c360.in", ["Watch this wall"])
    assert out["plan"]["status"] == "draft" and out["paths"][0].endswith(".json")
    with pytest.raises(ToolFailure):
        mcp_server.ads_plan_draft("sales", 1, 1, "https://c360.in", ["x"])


def test_new_tools_registered():
    import asyncio

    names = {t.name for t in asyncio.run(mcp_server.build_server().list_tools())}
    assert {
        "seo_keywords",
        "listening_scan",
        "localize_text",
        "localize_subtitles",
        "photo_retouch",
        "ads_plan_draft",
    } <= names
