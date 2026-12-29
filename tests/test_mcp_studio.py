from __future__ import annotations

import asyncio
from importlib import resources

import pytest
from _core_helpers import make_home, media_file

from postpilot import config, mcp_server, queue
from postpilot.analytics import report360 as r360
from postpilot.mcp_server import ToolFailure
from postpilot.vfx import effects

NEW_TOOLS = {
    "design_render",
    "voice_synthesize",
    "vfx_apply",
    "meme_create",
    "report360_build",
    "growth_suggest_times",
    "growth_experiment_analyze",
    "calendar_plan",
    "brief_create",
    "qa_check",
    "comments_fetch",
    "comment_reply_draft",
}


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    yield h
    config.get_settings.cache_clear()


def test_new_tools_registered_with_annotations():
    tools = {t.name: t for t in asyncio.run(mcp_server.build_server().list_tools())}
    assert NEW_TOOLS <= set(tools)
    ann = tools["qa_check"].annotations
    read_only = getattr(ann, "read_only_hint", None)
    if read_only is None:
        read_only = getattr(ann, "readOnlyHint", None)
    assert read_only is True


def test_paths_must_stay_inside_allowed_dirs(home, tmp_path):
    outside = str(tmp_path / "elsewhere" / "x.png")
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.design_render("poster", headline="Hi", out_path=outside)
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.voice_synthesize("hi", "v", out_path=outside)
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.vfx_apply(str(media_file(home)), ["film_grain"], outside)
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.meme_create(template="drake", top="a", out_path=outside)
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.calendar_plan(["x"], out_path=outside)
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.report360_build(out_dir=str(tmp_path / "elsewhere"))
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"x")
    with pytest.raises(ToolFailure, match="outside"):
        mcp_server.design_render(
            "poster", headline="Hi", image_path=str(secret), out_path=str(home / "media" / "p.png")
        )


def test_design_render_dispatch(home, monkeypatch):
    from postpilot.design import carousel, poster

    monkeypatch.setattr(poster, "make_poster", lambda h, out, **kw: out)
    monkeypatch.setattr(poster, "make_quote_card", lambda q, a, out, **kw: out)
    monkeypatch.setattr(poster, "make_thumbnail", lambda h, out, **kw: out)
    monkeypatch.setattr(poster, "make_story_frame", lambda h, out, **kw: out)
    monkeypatch.setattr(carousel, "render_carousel", lambda slides, target, **kw: [target])
    out = str(home / "media" / "d.png")
    for kind in ("poster", "quote", "thumbnail", "story"):
        res = mcp_server.design_render(kind, headline="Hi", author="Ravi", out_path=out)
        assert res["paths"][0].endswith("d.png")
    res = mcp_server.design_render(
        "carousel", slides=[{"title": "a"}, {"title": "b"}], out_path=str(home / "media" / "car")
    )
    assert res["paths"][0].endswith("car")
    with pytest.raises(ToolFailure, match="kind"):
        mcp_server.design_render("billboard", out_path=out)


def test_vfx_voice_meme(home, monkeypatch):
    from postpilot.memes import meme
    from postpilot.voice import tts

    monkeypatch.setattr(effects, "apply_effects", lambda s, d, fx: d)
    res = mcp_server.vfx_apply(str(media_file(home)), ["zoom_punch:at=1"], str(home / "media" / "o.mp4"))
    assert res["effects"] == ["zoom_punch"]
    with pytest.raises(ToolFailure, match="Unknown effect"):
        mcp_server.vfx_apply(str(media_file(home)), ["boom"], str(home / "media" / "o.mp4"))
    monkeypatch.setattr(tts, "synthesize", lambda text, voice, out, backend="auto", **kw: out)
    monkeypatch.setattr(tts, "get_backend", lambda name="auto": tts.KokoroBackend())
    voiced = mcp_server.voice_synthesize("hi", "v", out_path=str(home / "media" / "a.wav"))
    assert "ai_usage" in voiced["note"]
    monkeypatch.setattr(meme, "caption_video", lambda src, out, **kw: out)
    monkeypatch.setattr(meme, "caption_image", lambda out, **kw: out)
    assert mcp_server.meme_create(
        source_path=str(media_file(home)), top="a", out_path=str(home / "media" / "m.mp4")
    )
    assert mcp_server.meme_create(template="drake", top="a", out_path=str(home / "media" / "m.png"))


def test_report_growth_calendar_brief_qa(home, monkeypatch):
    monkeypatch.setattr(r360, "build_360", lambda days=7, platforms=None: r360.build_report([], days=days))
    rep = mcp_server.report360_build()
    assert rep["paths"][0].endswith("report360.md") and "report360" in rep["paths"][1]
    monkeypatch.setattr(r360, "collect_post_metrics", lambda days, platforms: ([], {}))
    slots = mcp_server.growth_suggest_times("instagram", n=3)
    assert len(slots) == 3 and slots[0]["source"] == "default" and slots[0]["label"]
    with pytest.raises(ToolFailure):
        mcp_server.growth_experiment_analyze("nope")

    cal = mcp_server.calendar_plan(
        ["Kinetic wall"],
        start="2027-01-04",
        platforms=["linkedin"],
        out_path=str(home / "media" / "plan.json"),
    )
    assert cal["calendar"]["items"] and cal["path"].endswith("plan.json")
    with pytest.raises(ToolFailure, match="YYYY"):
        mcp_server.calendar_plan(["x"], start="next week")

    brief = mcp_server.brief_create("20 enquiries", platform="linkedin", deadline="2027-01-10")
    assert brief["id"].startswith("b-") and "20 enquiries" in brief["markdown"]

    qa = mcp_server.qa_check(platform="x", text="Let's delve into it")
    assert qa["ok"] is False and qa["checks"]["ai_tells"] == "block"
    item = mcp_server.queue_submit(
        "linkedin", "Kinetic wall, 6 m wide.", ai_usage="assistive", brief_id=brief["id"]
    )
    assert item["ai_usage"] == "assistive" and item["brief_id"] == brief["id"]
    assert mcp_server.qa_check(item_id=item["id"])["ok"] is True
    with pytest.raises(ToolFailure, match="ai_usage"):
        mcp_server.queue_submit("x", "hi", ai_usage="lots")
    with pytest.raises(ToolFailure):
        mcp_server.qa_check()


def test_blender_scripts_are_gpl_and_separate():
    folder = resources.files("postpilot.vfx").joinpath("blender_scripts")
    licence = folder.joinpath("LICENSE").read_text(encoding="utf-8")
    assert "GPL-3.0-or-later" in licence and "GNU GENERAL PUBLIC LICENSE" in licence
    script = folder.joinpath("turntable.py").read_text(encoding="utf-8")
    assert script.startswith("# SPDX-License-Identifier: GPL-3.0-or-later")
    from postpilot.vfx import blender

    assert blender.TURNTABLE_SCRIPT == script
    assert "import bpy" not in resources.files("postpilot.vfx").joinpath("blender.py").read_text(
        encoding="utf-8"
    )
