import json
import sys
import types

import httpx
import pytest
import respx
import typer
from music_helpers import make_clicks, make_cut_video, needs_ffmpeg, use_media
from typer.testing import CliRunner

import postpilot
from postpilot.music import mcp_tools
from postpilot.music.cli import music_app, register
from postpilot.music.sources import MusicLibrary

pytest.importorskip("numpy")
runner = CliRunner()


@pytest.fixture
def media(tmp_path, monkeypatch):
    mod = types.ModuleType("postpilot.secrets")
    mod.get_secret = lambda ns, key, default=None: None
    monkeypatch.setitem(sys.modules, "postpilot.secrets", mod)
    monkeypatch.setattr(postpilot, "secrets", mod, raising=False)
    return use_media(tmp_path, monkeypatch)


def test_register_adds_music_group():
    app = typer.Typer()

    @app.command()
    def other() -> None:
        """Placeholder so the app has two commands."""

    register(app)
    result = runner.invoke(app, ["music", "--help"])
    assert result.exit_code == 0
    for cmd in ("search", "fetch", "import", "register", "match", "score", "mix", "montage", "credit"):
        assert cmd in result.output


def test_cli_library_import_and_credit(media):
    lib = media / "lib"
    lib.mkdir()
    (lib / "a.mp3").write_bytes(b"audio a")
    (lib / "a.licence.toml").write_text(
        'title = "Alpha"\nsource = "pixabay"\nlicence = "Pixabay Content License"\ncommercial_use = true\n'
        'attribution_required = true\nattribution = "Alpha by Someone (Pixabay)"\n', encoding="utf-8")
    assert "empty" in runner.invoke(music_app, ["library"]).output
    result = runner.invoke(music_app, ["import", str(lib)])
    assert result.exit_code == 0 and "Imported Alpha" in result.output
    track = MusicLibrary().tracks()[0]
    credit = runner.invoke(music_app, ["credit", track.id, "--platform", "x"])
    data = json.loads(credit.output)
    assert data["rights_id"] == track.rights_id and data["credit_required"]
    assert data["credit_line"].startswith('Music: "Alpha"')
    assert runner.invoke(music_app, ["import", "/etc"]).exit_code == 1
    empty = media / "empty"
    empty.mkdir()
    assert "template" in runner.invoke(music_app, ["import", str(empty)]).output


@respx.mock
def test_cli_search_and_fetch(media):
    respx.get("https://api.openverse.org/v1/audio/").mock(return_value=httpx.Response(200, json={"results": [
        {"id": "aa", "title": "Pulse", "creator": "Bee", "license": "by", "license_version": "4.0",
         "license_url": "https://creativecommons.org/licenses/by/4.0/", "url": "https://cdn.example.org/aa.mp3",
         "foreign_landing_url": "https://freesound.org/s/aa/", "attribution": "Pulse by Bee, CC BY 4.0",
         "duration": 30000, "tags": [{"name": "tech"}], "genres": [], "source": "freesound"},
        {"id": "bb", "title": "NC tune", "creator": "C", "license": "by-nc", "url": "https://cdn.example.org/bb.mp3"},
    ]}))
    respx.get("https://cdn.example.org/aa.mp3").mock(return_value=httpx.Response(200, content=b"ID3data"))
    result = runner.invoke(music_app, ["search", "tech, uplifting", "--json"])
    assert result.exit_code == 0
    found = json.loads(result.output)
    assert [t["id"] for t in found["openverse"]] == ["ov-aa"]
    fetched = runner.invoke(music_app, ["fetch", "ov-aa"])
    assert fetched.exit_code == 0 and "Rights record: r-" in fetched.output
    assert "Credit line" in fetched.output
    assert MusicLibrary().get("ov-aa").local_path.is_file()
    assert runner.invoke(music_app, ["fetch", "ov-zz"]).exit_code == 1


@needs_ffmpeg
def test_cli_analyze_score_and_mix(media, tmp_path_factory):
    video = make_cut_video(media / "v.mp4")
    res = runner.invoke(music_app, ["analyze-video", str(video), "--json"])
    assert res.exit_code == 0 and json.loads(res.output)["cuts"][0] == pytest.approx(2.0, abs=0.1)
    res = runner.invoke(music_app, ["score", "--video", str(video), "-o", str(media / "s.wav"),
                                    "--brief", "premium, tech"])
    assert res.exit_code == 0 and "rights record r-" in res.output
    track = next(t for t in MusicLibrary().tracks() if t.origin == "score")
    res = runner.invoke(music_app, ["mix", str(video), "-o", str(media / "out.mp4"), "--track", track.id])
    assert res.exit_code == 0, res.output
    assert "Ducking: regions" in res.output and (media / "out.mp4").is_file()
    assert runner.invoke(music_app, ["score", "-o", str(media / "x.wav")]).exit_code == 1
    outside = tmp_path_factory.mktemp("outside") / "s.wav"
    assert runner.invoke(music_app, ["score", "--duration", "5", "-o", str(outside)]).exit_code == 1


class FakeServer:
    def __init__(self):
        self.tools = {}

    def tool(self, name, description, annotations=None):
        def deco(fn):
            self.tools[name] = (fn, description, annotations)
            return fn
        return deco


def test_mcp_register_and_annotations():
    server = FakeServer()
    mcp_tools.register(server)
    assert set(server.tools) == {fn.__name__ for fn in mcp_tools.TOOLS}
    assert len(server.tools) == 11
    fn, desc, ann = server.tools["music_search"]
    assert "CC0" in desc and "NC and ND are refused" in desc
    if ann is not None:
        hints = ann.model_dump(by_alias=True)
        assert hints["readOnlyHint"] and hints["openWorldHint"] and not hints["destructiveHint"]
        assert not server.tools["music_mix"][2].model_dump(by_alias=True)["readOnlyHint"]


@needs_ffmpeg
def test_mcp_tools_end_to_end(media):
    video = make_cut_video(media / "v.mp4")
    make_clicks(media / "m.wav", 120, seconds=20.0)
    audio = mcp_tools.music_analyze_audio(str(media / "m.wav"))
    assert abs(audio["tempo"] - 120) <= 2 and "onset_curve" not in audio
    vid = mcp_tools.music_analyze_video(str(video))
    assert vid["pacing"] == "brisk" and len(vid["cuts"]) == 4
    sc = mcp_tools.music_score(duration_s=8, brief="calm", climax=4.0, out_path=str(media / "s.wav"))
    assert sc["rights_id"].startswith("r-") and 4.0 in [round(d, 3) for d in sc["downbeats"]]
    mixed = mcp_tools.music_mix(str(video), music_path=str(media / "m.wav"), out_path=str(media / "o.mp4"))
    assert mixed["alignment"]["error_frames"] <= 1.0 and mixed["duck_mode"] == "regions"
    match = mcp_tools.music_match(str(video), "cinematic")
    assert match["best"] is None and match["use_original_score"]
    assert "original score" in match["explanation"]
    with pytest.raises(mcp_tools.ToolFailure):
        mcp_tools.music_analyze_video("/etc/passwd")
    with pytest.raises(mcp_tools.ToolFailure):
        mcp_tools.music_score(out_path=str(media / "z.wav"))
    with pytest.raises(mcp_tools.ToolFailure):
        mcp_tools.music_credit("lib-missing")
