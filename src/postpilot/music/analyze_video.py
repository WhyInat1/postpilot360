"""Read the rhythm of an edit: cuts, pacing, motion energy, brightness, climax and speech.

Everything comes from ffmpeg filters, so no extra Python packages are needed:

* cuts: ``select='gt(scene,T)',showinfo`` logs the time of every frame whose scene-change score
  is above ``T`` (0.3 by default; lower finds softer cuts, higher ignores flashes).
* motion energy and brightness: ``signalstats`` per frame at 10 fps. ``YDIF`` (average luma
  difference from the previous sampled frame) is the motion/visual energy, ``YAVG`` the
  brightness. Both are averaged over 0.5 s windows.
* speech regions: ``silencedetect`` on the audio after a 200-3500 Hz band-pass (the speech
  band). Music is ducked under these regions by :mod:`postpilot.music.mix`.
* climax: the strongest point of smoothed energy plus cut density, snapped to the nearest cut
  within 0.75 s, because a drop that lands on a cut reads as one deliberate hit.
"""

from __future__ import annotations

import re
import statistics
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field

from postpilot.music._ff import DEFAULT_TIMEOUT_S, MusicError, capture, merge_regions

WINDOW_S = 0.5
SAMPLE_FPS = 10
CUT_SNAP_S = 0.75
CLUSTER_WINDOW_S = 3.0

_PTS_RE = re.compile(r"pts_time:\s*([0-9]+(?:\.[0-9]+)?)")
_FRAME_RE = re.compile(r"frame:\s*\d+\s+pts:\s*-?\d+\s+pts_time:\s*([0-9.]+)")
_KEY_RE = re.compile(r"lavfi\.signalstats\.(YAVG|YDIF)=([0-9.]+)")
_SIL_START = re.compile(r"silence_start:\s*(-?[0-9.]+)")
_SIL_END = re.compile(r"silence_end:\s*(-?[0-9.]+)")


class VideoRhythm(BaseModel):
    """What the music has to fit."""

    duration: float
    fps: float
    width: int
    height: int
    has_audio: bool
    scene_threshold: float
    cuts: list[float] = Field(default_factory=list)
    shot_lengths: list[float] = Field(default_factory=list)
    cuts_per_minute: float = 0.0
    avg_shot_length: float = 0.0
    window_s: float = WINDOW_S
    energy: list[float] = Field(default_factory=list)  # 0..1 per window
    brightness: list[float] = Field(default_factory=list)  # 0..1 per window
    energy_peak: float = 0.0
    cut_cluster_peak: float | None = None
    climax: float = 0.0
    climax_reason: str = ""
    end_card: float = 0.0  # where the end card (or the last shot) starts
    speech_regions: list[tuple[float, float]] = Field(default_factory=list)

    @property
    def frame_s(self) -> float:
        return 1.0 / self.fps if self.fps > 0 else 1.0 / 30.0

    def pacing_label(self) -> str:
        cpm = self.cuts_per_minute
        if cpm < 6:
            return "slow (long, lingering shots)"
        if cpm < 15:
            return "moderate"
        if cpm < 30:
            return "brisk"
        if cpm < 60:
            return "fast"
        return "rapid montage"


# ---------------------------------------------------------------- ffmpeg passes


def detect_cuts(path: Path, threshold: float = 0.3, timeout: float | None = DEFAULT_TIMEOUT_S) -> list[float]:
    """Times (s) of the first frame of each new shot."""
    from postpilot.vfx.effects import ffmpeg_bin

    if not 0.0 < threshold < 1.0:
        raise MusicError("scene threshold must be between 0 and 1")
    vf = f"scale=320:-2,select='gt(scene,{threshold:.3f})',showinfo"
    args = [ffmpeg_bin(), "-hide_banner", "-nostats", "-loglevel", "info", "-i", str(path), "-an"]
    args += ["-vf", vf, "-f", "null", "-"]
    _, err = capture(args, timeout)
    times = [float(m.group(1)) for line in err.splitlines() if "showinfo" in line.lower()
             for m in [_PTS_RE.search(line)] if m]
    return sorted(dict.fromkeys(round(t, 3) for t in times if t > 0.0))


def frame_stats(path: Path, timeout: float | None = DEFAULT_TIMEOUT_S) -> list[tuple[float, float, float]]:
    """(time, brightness 0..1, luma difference 0..255) per sampled frame."""
    from postpilot.vfx.effects import ff_escape, ffmpeg_bin

    with tempfile.TemporaryDirectory(prefix="pp-music-") as tmp:
        stats = Path(tmp) / "stats.txt"
        target = ff_escape(str(stats))
        vf = (
            f"fps={SAMPLE_FPS},scale=160:-2,format=yuv420p,signalstats,"
            f"metadata=mode=print:file={target}"
        )
        args = [ffmpeg_bin(), "-hide_banner", "-nostats", "-loglevel", "error", "-i", str(path), "-an"]
        args += ["-vf", vf, "-f", "null", "-"]
        capture(args, timeout)
        text = stats.read_text(encoding="utf-8", errors="replace") if stats.is_file() else ""
    rows: list[tuple[float, float, float]] = []
    current: dict[str, float] = {}
    t: float | None = None
    for line in text.splitlines():
        fm = _FRAME_RE.search(line)
        if fm:
            if t is not None and "YAVG" in current:
                rows.append((t, current["YAVG"] / 255.0, current.get("YDIF", 0.0)))
            t, current = float(fm.group(1)), {}
            continue
        km = _KEY_RE.search(line)
        if km:
            current[km.group(1)] = float(km.group(2))
    if t is not None and "YAVG" in current:
        rows.append((t, current["YAVG"] / 255.0, current.get("YDIF", 0.0)))
    return rows


def detect_speech(
    path: Path,
    duration: float,
    noise_db: float = -35.0,
    min_silence: float = 0.35,
    timeout: float | None = DEFAULT_TIMEOUT_S,
) -> list[tuple[float, float]]:
    """Non-silent stretches in the speech band (200-3500 Hz)."""
    from postpilot.vfx.effects import ffmpeg_bin

    af = f"highpass=f=200,lowpass=f=3500,silencedetect=noise={noise_db:.1f}dB:d={min_silence:.2f}"
    args = [ffmpeg_bin(), "-hide_banner", "-nostats", "-loglevel", "info", "-i", str(path), "-vn"]
    args += ["-af", af, "-f", "null", "-"]
    _, err = capture(args, timeout)
    silences: list[tuple[float, float]] = []
    start: float | None = None
    for line in err.splitlines():
        sm = _SIL_START.search(line)
        if sm:
            start = max(0.0, float(sm.group(1)))
            continue
        em = _SIL_END.search(line)
        if em and start is not None:
            silences.append((start, float(em.group(1))))
            start = None
    if start is not None:
        silences.append((start, duration))
    return speech_from_silences(silences, duration)


def speech_from_silences(
    silences: list[tuple[float, float]], duration: float, min_len: float = 0.25, gap: float = 0.3
) -> list[tuple[float, float]]:
    """Complement of the silent intervals inside [0, duration]."""
    regions: list[tuple[float, float]] = []
    cursor = 0.0
    for a, b in merge_regions(silences):
        if a > cursor:
            regions.append((cursor, min(a, duration)))
        cursor = max(cursor, b)
    if cursor < duration:
        regions.append((cursor, duration))
    merged = merge_regions(regions, gap)
    return [(round(a, 3), round(b, 3)) for a, b in merged if b - a >= min_len]


# ---------------------------------------------------------------- curves and climax


def window_curves(
    rows: list[tuple[float, float, float]], duration: float, window: float = WINDOW_S
) -> tuple[list[float], list[float]]:
    """Energy (normalised 0..1) and brightness per window."""
    n = max(1, int(duration / window + 0.999))
    diff_sum = [0.0] * n
    bright_sum = [0.0] * n
    count = [0] * n
    for t, level, ydif in rows:
        i = min(n - 1, max(0, int(t / window)))
        diff_sum[i] += ydif
        bright_sum[i] += level
        count[i] += 1
    raw = [diff_sum[i] / count[i] if count[i] else 0.0 for i in range(n)]
    bright = [bright_sum[i] / count[i] if count[i] else 0.0 for i in range(n)]
    for i in range(n):  # fill gaps from neighbours
        if not count[i] and i > 0:
            raw[i], bright[i] = raw[i - 1], bright[i - 1]
    ref = sorted(raw)[int(0.95 * (n - 1))] if n > 1 else (raw[0] or 1.0)
    ref = ref or max(raw) or 1.0
    energy = [round(min(1.0, v / ref), 4) for v in raw]
    return energy, [round(b, 4) for b in bright]


def _smooth(values: list[float], radius: int) -> list[float]:
    out = []
    for i in range(len(values)):
        lo, hi = max(0, i - radius), min(len(values), i + radius + 1)
        out.append(sum(values[lo:hi]) / (hi - lo))
    return out


def find_climax(
    energy: list[float], cuts: list[float], duration: float, window: float = WINDOW_S,
    before: float | None = None,
) -> tuple[float, float, float | None, str]:
    """(climax, energy peak, cut cluster peak, reason). ``before`` excludes the end card."""
    if duration <= 0 or not energy:
        return 0.0, 0.0, None, "empty video"
    smooth = _smooth(energy, max(1, int(1.0 / window)))
    centres = [(i + 0.5) * window for i in range(len(smooth))]
    lo = 0.15 * duration if duration > 4 else 0.0
    hi = 0.95 * duration if duration > 4 else duration
    if before is not None and lo < before < duration:
        hi = min(hi, before - 0.25)
    allowed = [i for i, c in enumerate(centres) if lo <= c <= hi] or list(range(len(centres)))
    peak_i = max(allowed, key=lambda i: smooth[i])
    energy_peak = centres[peak_i]

    density = [sum(1 for c in cuts if abs(c - t) <= CLUSTER_WINDOW_S / 2) for t in centres]
    max_density = max(density) if density else 0
    cluster_peak: float | None = None
    if max_density >= 2:
        best = max(allowed, key=lambda i: (density[i], smooth[i]))
        cluster_peak = centres[best]
    top_e = max(smooth) or 1.0
    scores = [
        0.6 * smooth[i] / top_e + 0.4 * (density[i] / max_density if max_density else 0.0)
        + 0.05 * centres[i] / duration
        for i in range(len(smooth))
    ]
    best_i = max(allowed, key=lambda i: scores[i])
    climax = centres[best_i]
    reason = f"energy {smooth[best_i]:.2f} of peak"
    if max_density:
        reason += f", {density[best_i]} cuts within {CLUSTER_WINDOW_S:.0f} s"
    near = [c for c in cuts if abs(c - climax) <= CUT_SNAP_S and (before is None or c < before - 1e-6)]
    if near:
        climax = min(near, key=lambda c: abs(c - climax))
        reason += f", snapped to the cut at {climax:.2f} s"
    return round(climax, 3), round(energy_peak, 3), cluster_peak, reason


def estimate_end_card(cuts: list[float], duration: float) -> float:
    """Start of a short final shot (likely an end card), else the end of the video."""
    if cuts and duration - cuts[-1] <= min(5.0, 0.25 * duration):
        return cuts[-1]
    return duration


# ---------------------------------------------------------------- entry point


def analyze_video(
    path: Path | str,
    scene_threshold: float = 0.3,
    climax: float | None = None,
    end_card: float | None = None,
    detect_speech_regions: bool = True,
    timeout: float | None = DEFAULT_TIMEOUT_S,
) -> VideoRhythm:
    """Analyse an edit inside an allowed media folder. ``climax``/``end_card`` override the guesses."""
    from postpilot.vfx.effects import checked_input, probe_clip

    src = checked_input(path)
    info = probe_clip(src)
    duration = info.duration
    if duration <= 0:
        raise MusicError(f"Could not read the duration of {src.name}")
    cuts = [c for c in detect_cuts(src, scene_threshold, timeout) if c < duration]
    bounds = [0.0, *cuts, duration]
    shots = [round(b - a, 3) for a, b in zip(bounds, bounds[1:], strict=False) if b > a]
    energy, brightness = window_curves(frame_stats(src, timeout), duration)
    card = float(end_card) if end_card is not None else estimate_end_card(cuts, duration)
    found_climax, energy_peak, cluster_peak, reason = find_climax(energy, cuts, duration, before=card)
    if climax is not None:
        if not 0 <= climax <= duration:
            raise MusicError(f"climax {climax} is outside the video (0-{duration:.2f} s)")
        found_climax, reason = float(climax), "set by the editor"
    speech: list[tuple[float, float]] = []
    if detect_speech_regions and info.has_audio:
        speech = detect_speech(src, duration, timeout=timeout)
    return VideoRhythm(
        duration=round(duration, 3),
        fps=info.fps,
        width=info.width,
        height=info.height,
        has_audio=info.has_audio,
        scene_threshold=scene_threshold,
        cuts=cuts,
        shot_lengths=shots,
        cuts_per_minute=round(len(cuts) / duration * 60.0, 2),
        avg_shot_length=round(statistics.fmean(shots), 3) if shots else round(duration, 3),
        energy=energy,
        brightness=brightness,
        energy_peak=energy_peak,
        cut_cluster_peak=cluster_peak,
        climax=found_climax,
        climax_reason=reason,
        end_card=card,
        speech_regions=speech,
    )
