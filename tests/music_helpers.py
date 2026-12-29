"""Synthetic media for the music tests: cut videos, click tracks with a known tempo."""

# ruff: noqa: S603, S607 - tests run ffmpeg with fixed argument lists
from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

import postpilot.config as config

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")

CUT_TIMES = [2.0, 4.0, 6.0, 8.0]
SPEECH = (3.0, 5.0)


def use_media(tmp_path: Path, monkeypatch) -> Path:
    settings = config.Settings(allowed_media_dirs=[tmp_path])
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path / "home"))
    return tmp_path


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def make_cut_video(path: Path, with_speech: bool = True) -> Path:
    """10 s, 25 fps: five visually different 2 s shots (cuts at 2, 4, 6, 8 s), a tone at 3-5 s."""
    sources = [
        "testsrc=d=2:s=320x180:r=25",
        "smptebars=d=2:s=320x180:r=25",
        "color=c=red:d=2:s=320x180:r=25",
        "mandelbrot=s=320x180:r=25",
        "rgbtestsrc=d=2:s=320x180:r=25",
    ]
    args: list[str] = []
    for src in sources:
        args += ["-f", "lavfi", "-i", src]
    graph = "[3:v]trim=duration=2,setpts=PTS-STARTPTS[m];[0:v][1:v][2:v][m][4:v]concat=n=5:v=1:a=0[v]"
    if with_speech:
        a, b = SPEECH
        args += ["-f", "lavfi", "-i", f"aevalsrc=0.5*sin(2*PI*440*t)*between(t\\,{a}\\,{b}):d=10:s=48000"]
        args += ["-filter_complex", graph, "-map", "[v]", "-map", "5:a", "-c:a", "aac", "-shortest"]
    else:
        args += ["-filter_complex", graph, "-map", "[v]"]
    ff(*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path))
    return path


def make_clicks(
    path: Path, bpm: float, seconds: float = 20.0, first: float = 0.3, sr: int = 44100
) -> list[float]:
    """Click track at ``bpm`` with accented downbeats (every 4th click). Returns true beat times."""
    import numpy as np

    y = np.zeros(int(sr * seconds))
    period = 60.0 / bpm
    beats: list[float] = []
    t, k = first, 0
    length = int(0.03 * sr)
    tt = np.arange(length) / sr
    while t < seconds - 0.1:
        n = int(round(t * sr))
        down = k % 4 == 0
        burst = (0.9 if down else 0.4) * np.sin(2 * np.pi * (1000 if down else 2000) * tt) * np.exp(-tt * 120)
        if down:
            burst = burst + 0.6 * np.sin(2 * np.pi * 80 * tt) * np.exp(-tt * 40)
        seg = y[n:n + length]
        seg += burst[: len(seg)]
        beats.append(t)
        t += period
        k += 1
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    return beats
