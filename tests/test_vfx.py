# ruff: noqa: S603, S607  - tests run ffmpeg with fixed argv and use a fake key
import json
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

import postpilot.config as config
from postpilot.vfx import blender
from postpilot.vfx import effects as fx

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@pytest.fixture
def media(tmp_path, monkeypatch):
    settings = config.Settings(allowed_media_dirs=[tmp_path])
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path / "home"))
    return tmp_path


@pytest.fixture
def clip(media):
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=160x90:r=25:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=f=440:d=2",
            "-shortest",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(media / "in.mp4"),
        ],
        check=True,
    )
    return media / "in.mp4"


def ctx(tmp_path, duration=2.0):
    return fx.BuildContext(160, 90, duration, 25.0, tmp_path)


# ------------------------------------------------------------------ escaping


@needs_ffmpeg
def test_ff_escape_survives_hostile_path(tmp_path):
    weird = tmp_path / "a b:c,d'e[1];x.txt"
    weird.write_text("Hi 100% %{pts}")
    graph = f"[0:v]drawtext=font=Sans:textfile={fx.ff_escape(str(weird))}:expansion=none[o]"
    r = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=64x36:d=0.1",
            "-filter_complex",
            graph,
            "-map",
            "[o]",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr


def test_ff_color():
    assert fx.ff_color("#e4572e") == "0xE4572E"
    assert fx.ff_color("#fff", 0.5) == "0xFFFFFF@0.500"
    assert fx.ff_color("white") == "white"
    for bad in ["#12", "#GGGGGG", "red:enable=0", "x,y"]:
        with pytest.raises(fx.VfxError):
            fx.ff_color(bad)


def test_kinetic_text_goes_to_file_not_graph(tmp_path):
    hostile = "Sale: 50%, [now]; enable=0 %{localtime}"
    c = ctx(tmp_path)
    seg = fx.kinetic_text(hostile, 0.2, 1.5).build("0:v", "v0", 0, c)
    assert "Sale" not in seg and "expansion=none" in seg
    assert (tmp_path / "text_1.txt").read_text() == hostile


# ------------------------------------------------------------------ presets


@pytest.mark.parametrize(
    "factory,kwargs",
    [
        (fx.zoom_punch, {"at": 1, "strength": 3}),
        (fx.zoom_punch, {"at": 1, "duration": 0}),
        (fx.glitch, {"at": 1, "intensity": 0}),
        (fx.film_grain, {"strength": 0}),
        (fx.vignette, {"angle": 2}),
        (fx.light_leak, {"opacity": 0}),
        (fx.light_leak, {"colors": ["#fff"]}),
        (fx.kinetic_text, {"text": " ", "start": 0, "end": 1}),
        (fx.kinetic_text, {"text": "a", "start": 2, "end": 1}),
        (fx.kinetic_text, {"text": "a", "start": 0, "end": 1, "position": "left"}),
        (fx.progress_bar, {"height_px": 0}),
        (fx.end_card, {"headline": ""}),
    ],
)
def test_preset_validation(factory, kwargs):
    with pytest.raises(fx.VfxError):
        factory(**kwargs)


def test_filtergraph_chains_labels(tmp_path):
    graph, out = fx.build_filtergraph([fx.vignette(), fx.film_grain(), fx.progress_bar()], ctx(tmp_path))
    assert out == "vout"
    assert graph.startswith("[0:v]vignette") and "[v0]noise" in graph and "[v1][pb2]overlay" in graph
    assert graph.endswith("[v2]format=yuv420p[vout]")
    with pytest.raises(fx.VfxError):
        fx.build_filtergraph([], ctx(tmp_path))


def test_effects_args_are_a_list(tmp_path, monkeypatch):
    monkeypatch.setattr(fx, "ffmpeg_bin", lambda: "ffmpeg")
    args = fx.build_effects_args(tmp_path / "i.mp4", tmp_path / "o.mp4", [fx.vignette()], ctx(tmp_path), True)
    assert args[0] == "ffmpeg" and all(isinstance(a, str) for a in args)
    assert ["-map", "0:a:0", "-c:a", "copy"] == args[args.index("0:a:0") - 1 : args.index("0:a:0") + 3]


def test_speed_ramp_graph(tmp_path):
    g = fx.speed_ramp_graph(0.5, 1.5, 2.0, 3.0, True)
    assert "split=3" in g and "setpts=(PTS-STARTPTS)/2" in g and "atempo=2" in g and "concat=n=3:v=1:a=1" in g
    g0 = fx.speed_ramp_graph(0, 1, 0.25, 3.0, False)
    assert "split=2" in g0 and "asplit" not in g0 and "a=0" in g0
    assert fx._atempo_chain(0.25) == "atempo=0.5,atempo=0.5"
    assert fx._atempo_chain(4.0) == "atempo=2.0,atempo=2"
    with pytest.raises(fx.VfxError):
        fx.speed_ramp_graph(0, 1, 8, 3, True)
    with pytest.raises(fx.VfxError):
        fx.speed_ramp_graph(2, 1, 2, 3, True)


@needs_ffmpeg
def test_apply_all_presets(clip, media):
    effects = [
        fx.zoom_punch(0.5),
        fx.glitch(1.0),
        fx.light_leak(),
        fx.film_grain(),
        fx.vignette(),
        fx.kinetic_text("It's 100%: live", 0.2, 1.5),
        fx.progress_bar(),
        fx.end_card("Follow", "craftech360.com", 0.8),
    ]
    out = fx.apply_effects(clip, media / "out" / "all.mp4", effects)
    info = fx.probe_clip(out)
    assert (info.width, info.height) == (160, 90) and info.has_audio
    assert info.duration == pytest.approx(2.0, abs=0.1)


@needs_ffmpeg
def test_speed_ramp_real(clip, media):
    fast = fx.probe_clip(fx.speed_ramp(clip, media / "fast.mp4", 0.5, 1.5, 2.0))
    slow = fx.probe_clip(fx.speed_ramp(clip, media / "slow.mp4", 0, 1, 0.5))
    assert fast.duration == pytest.approx(1.5, abs=0.15)
    assert slow.duration == pytest.approx(3.0, abs=0.15)


@needs_ffmpeg
def test_paths_checked(clip, media, tmp_path_factory):
    with pytest.raises(PermissionError):
        fx.apply_effects(clip, tmp_path_factory.mktemp("o") / "x.mp4", [fx.vignette()])
    with pytest.raises(fx.VfxError):
        fx.apply_effects(clip, clip, [fx.vignette()])
    with pytest.raises(FileNotFoundError):
        fx.apply_effects(media / "missing.mp4", media / "x.mp4", [fx.vignette()])


def test_run_ffmpeg_timeout_and_failure(monkeypatch):
    def boom(*a, **k):
        raise subprocess.TimeoutExpired("ffmpeg", 1)

    from postpilot import _ffmpeg

    monkeypatch.setattr(_ffmpeg.subprocess, "run", boom)
    with pytest.raises(fx.VfxError, match="timed out"):
        fx.run_ffmpeg(["ffmpeg"], timeout=1)
    monkeypatch.setattr(
        _ffmpeg.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, b"", b"bad\nthing")
    )
    with pytest.raises(fx.VfxError, match="thing"):
        fx.run_ffmpeg(["ffmpeg"])


# ------------------------------------------------------------------ blender


@pytest.fixture
def fake_blender(tmp_path):
    exe = tmp_path / "bin" / "blender"
    exe.parent.mkdir()
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return exe


def test_build_command_disables_autoexec():
    cmd = blender.build_command("/b", Path("/s.blend"), Path("/x.py"), ["--k", "v"], ["-a"])
    assert cmd[:3] == ["/b", "-b", "/s.blend"] and "--disable-autoexec" in cmd
    assert cmd.index("--python") < cmd.index("--") and cmd[-2:] == ["--k", "v"]


def test_find_blender(monkeypatch, fake_blender):
    monkeypatch.delenv("POSTPILOT_BLENDER", raising=False)
    monkeypatch.setattr(blender.shutil, "which", lambda name: None)
    assert blender.find_blender(fake_blender) == str(fake_blender.resolve())


def test_find_blender_missing(monkeypatch):
    monkeypatch.delenv("POSTPILOT_BLENDER", raising=False)
    monkeypatch.setattr(blender.shutil, "which", lambda name: None)
    if Path("/Applications/Blender.app/Contents/MacOS/Blender").is_file():
        pytest.skip("Blender installed on this Mac")
    with pytest.raises(blender.BlenderError, match="not found"):
        blender.find_blender()


def test_run_scene(media, fake_blender, monkeypatch):
    blend, script = media / "scene.blend", media / "build.py"
    blend.write_bytes(b"BLENDER")
    script.write_text("print('hi')")
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return subprocess.CompletedProcess(cmd, 0, "Saved frame", "")

    monkeypatch.setattr(blender.subprocess, "run", fake_run)
    res = blender.run_scene(
        media / "renders",
        blend,
        script,
        ["--fps", "30"],
        render_animation=True,
        blender=fake_blender,
        timeout=5,
    )
    cmd = seen["cmd"]
    assert "--disable-autoexec" in cmd and cmd[cmd.index("--") + 1 :][:2] == [
        "--output-dir",
        str(res.output_dir),
    ]
    assert "-a" in cmd and seen["kw"]["timeout"] == 5 and "shell" not in seen["kw"]
    assert set(seen["kw"]["env"]) <= {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT"}


def test_run_scene_rejects(media, fake_blender, tmp_path_factory):
    with pytest.raises(blender.BlenderError):
        blender.run_scene(media / "o", blender=fake_blender)
    bad = media / "scene.txt"
    bad.write_text("x")
    with pytest.raises(blender.BlenderError):
        blender.run_scene(media / "o", blend_file=bad, blender=fake_blender)
    outside = tmp_path_factory.mktemp("o") / "x.py"
    outside.write_text("x")
    with pytest.raises(PermissionError):
        blender.run_scene(media / "o", script=outside, blender=fake_blender)


def test_run_scene_timeout(media, fake_blender, monkeypatch):
    script = media / "s.py"
    script.write_text("x")

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])

    monkeypatch.setattr(blender.subprocess, "run", slow)
    with pytest.raises(blender.BlenderError, match="timed out"):
        blender.run_scene(media / "o", script=script, blender=fake_blender, timeout=1)


def test_turntable_passes_options_as_json(media, fake_blender, monkeypatch):
    model = media / "wall'; import os #.glb"
    model.write_bytes(b"glTF")
    captured = {}

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        captured["script"] = Path(cmd[cmd.index("--python") + 1]).read_text()
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(blender.subprocess, "run", fake_run)
    out = blender.turntable(
        model, media / "tt", frames=24, width=256, height=256, make_video=False, blender=fake_blender
    )
    opts = json.loads(captured["cmd"][-1])
    assert opts["model"] == str(model.resolve()) and opts["frames"] == 24 and out == (media / "tt").resolve()
    assert "import os #" not in captured["script"]


def test_turntable_validation(media, fake_blender):
    bad = media / "m.zip"
    bad.write_bytes(b"x")
    with pytest.raises(blender.BlenderError):
        blender.turntable(bad, media / "o", blender=fake_blender)
    ok = media / "m.stl"
    ok.write_bytes(b"x")
    with pytest.raises(blender.BlenderError):
        blender.turntable(ok, media / "o", engine="OCTANE", blender=fake_blender)
    with pytest.raises(blender.BlenderError):
        blender.turntable(ok, media / "o", frames=2, blender=fake_blender)


def test_no_shell_anywhere():
    root = Path(fx.__file__).parent.parent
    for name in ["vfx/effects.py", "vfx/blender.py", "voice/tts.py", "memes/meme.py", "design/render.py"]:
        assert not re.search(r"shell\s*=\s*True\s*[,)]", (root / name).read_text())
