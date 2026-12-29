import shutil
import subprocess
from pathlib import Path

import pytest

from postpilot.media import presets, probe, transcode
from postpilot.media.paths import MediaError
from postpilot.models import MediaInfo

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")

FAST = {"speed": "ultrafast"}


def make_clip(path: Path, size="1280x720", seconds=2, pix_fmt="yuv420p", audio=True) -> Path:
    cmd = [
        FFMPEG,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size={size}:rate=30:duration={seconds}",
    ]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", pix_fmt]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)  # noqa: S603
    return path


@pytest.fixture
def clip(tmp_path):
    return make_clip(tmp_path / "source.mp4")


def test_vertical_9_16_is_1080x1920_with_loudnorm(tmp_path, clip):
    before = probe.measure_loudness(clip, allowed_dirs=[tmp_path])["input_i"]
    result = transcode.make_variant(
        clip, "vertical", out_dir=tmp_path / "out", allowed_dirs=[tmp_path], **FAST
    )
    assert (result.info.width, result.info.height) == (1080, 1920)
    assert result.info.video_codec == "h264" and result.info.audio_codec == "aac"
    assert result.path == (tmp_path / "out" / "source.vertical.mp4").resolve()
    after = probe.measure_loudness(result.path, allowed_dirs=[tmp_path])["input_i"]
    assert abs(after - (-14.0)) <= 1.5
    assert abs(before - (-14.0)) > 3
    assert not list((tmp_path / "out").glob(".*partial*"))


@pytest.mark.parametrize("mode", ["crop", "pad"])
def test_vertical_other_modes(tmp_path, clip, mode):
    result = transcode.make_variant(
        clip, "vertical", out_dir=tmp_path, mode=mode, loudnorm=False, allowed_dirs=[tmp_path], **FAST
    )
    assert (result.info.width, result.info.height) == (1080, 1920)


def test_square_is_1080x1080(tmp_path, clip):
    result = transcode.make_variant(clip, "square", out_dir=tmp_path, allowed_dirs=[tmp_path], **FAST)
    assert (result.info.width, result.info.height) == (1080, 1080)


def test_youtube_master_keeps_resolution_and_stream_copies(tmp_path, clip):
    result = transcode.make_variant(clip, "youtube_master", out_dir=tmp_path / "out", allowed_dirs=[tmp_path])
    assert result.copied is True
    assert (result.info.width, result.info.height) == (1280, 720)


def test_youtube_master_reencodes_non_compliant_source(tmp_path):
    src = make_clip(tmp_path / "hi444.mp4", size="640x360", pix_fmt="yuv444p")
    result = transcode.make_variant(
        src, "youtube_master", out_dir=tmp_path / "out", allowed_dirs=[tmp_path], **FAST
    )
    assert result.copied is False
    assert (result.info.width, result.info.height) == (640, 360)
    details = probe.stream_details(result.path, allowed_dirs=[tmp_path])
    assert details["pix_fmt"] == "yuv420p"


def test_upscale_gives_3840x2160(tmp_path):
    src = make_clip(tmp_path / "small.mp4", size="640x360", seconds=1)
    result = transcode.make_variant(
        src, "youtube_master", out_dir=tmp_path / "out", upscale=True, allowed_dirs=[tmp_path], **FAST
    )
    assert result.name == "youtube_4k"
    assert (result.info.width, result.info.height) == (3840, 2160)


def test_trim_to_platform_limit(tmp_path):
    src = make_clip(tmp_path / "long.mp4", size="320x180", seconds=3)
    preset = presets.get_preset("x_video").with_options(name="x_short", max_duration_s=1.0)
    result = transcode.make_variant(src, preset, out_dir=tmp_path, allowed_dirs=[tmp_path], **FAST)
    assert result.info.duration_s <= 1.2
    assert any("trimmed" in w for w in result.warnings)


def test_silent_source_skips_audio(tmp_path):
    src = make_clip(tmp_path / "noaudio.mp4", audio=False)
    result = transcode.make_variant(src, "square", out_dir=tmp_path, allowed_dirs=[tmp_path], **FAST)
    assert result.info.audio_codec is None


def test_make_variants_defaults(tmp_path, clip):
    results = transcode.make_variants(clip, out_dir=tmp_path / "out", allowed_dirs=[tmp_path], **FAST)
    assert set(results) == {"youtube_master", "vertical", "square"}
    sizes = {name: (r.info.width, r.info.height) for name, r in results.items()}
    assert sizes == {"youtube_master": (1280, 720), "vertical": (1080, 1920), "square": (1080, 1080)}


def test_output_outside_allowed_dirs_refused(tmp_path, clip):
    other = tmp_path.parent / f"{tmp_path.name}_elsewhere"
    with pytest.raises(MediaError, match="outside the allowed"):
        transcode.make_variant(clip, "square", out_dir=other, allowed_dirs=[tmp_path], **FAST)


def test_refuses_to_overwrite_source(tmp_path, clip):
    with pytest.raises(MediaError, match="overwrite the source"):
        transcode.make_variant(clip, "square", out_path=clip, allowed_dirs=[tmp_path], **FAST)


def test_build_command_is_argument_list_without_shell_metacharacter_risk(tmp_path):
    src = MediaInfo(
        path=tmp_path / "a; rm -rf ~.mp4",
        width=1920,
        height=1080,
        duration_s=10,
        fps=60,
        video_codec="h264",
        audio_codec="aac",
        size_bytes=1,
    )
    cmd = transcode.build_command(
        src, tmp_path / "out.mp4", presets.get_preset("x_video"), audio_filter=transcode.loudnorm_filter()
    )
    assert isinstance(cmd, list)
    assert f"file:{src.path}" in cmd
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "scale=1280:720" in graph
    assert cmd[cmd.index("-maxrate") + 1] == "6000k"
    assert cmd[cmd.index("-af") + 1].startswith("loudnorm=I=-14.0")
    assert "-map_metadata" in cmd


def test_fps_capped_in_filter(tmp_path):
    src = MediaInfo(
        path=tmp_path / "a.mp4",
        width=1920,
        height=1080,
        duration_s=10,
        fps=120,
        video_codec="h264",
        size_bytes=1,
    )
    assert "fps=60" in transcode.video_filter(presets.get_preset("vertical"), src)
