"""Read the rhythm of a music track: tempo, beats, bars, onsets, energy, peaks and drops.

Two backends:

* ``librosa`` (ISC licence, https://github.com/librosa/librosa, ``pip install
  'postpilot360[music]'``): ``librosa.onset.onset_strength`` and ``librosa.beat.beat_track``.
* ``numpy`` fallback, always available with numpy: a spectral-flux onset envelope, tempo from
  its autocorrelation (60-200 BPM, weak preference for about 120 BPM), and beats from the best
  phase of that grid with each beat moved to its local onset peak.

Both backends then share the same steps: each beat is moved to the attack of its transient
(a 1.5 ms envelope, so beats are accurate to a few milliseconds instead of one 12 ms analysis
frame), the tempo is re-measured by a straight-line fit through the beat times, downbeats are
the beat phase (of 4) with the strongest onsets and bass, and drops are bar lines where the
loudness jumps by 3 dB or more from the bar before.

Audio is decoded with ffmpeg to mono 22.05 kHz float samples, so any format ffmpeg reads works.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from postpilot.music._ff import DEFAULT_TIMEOUT_S, MusicError, capture

SR = 22050
N_FFT = 1024
HOP = 256
MIN_BPM = 60.0
MAX_BPM = 200.0
PRIOR_BPM = 120.0
WINDOW_S = 0.5
MAX_SECONDS = 1200
DROP_DB = 3.0


class AudioRhythm(BaseModel):
    """Timing and energy of one track (times in seconds from the start of the file)."""

    duration: float
    tempo: float
    beats: list[float] = Field(default_factory=list)
    beat_strength: list[float] = Field(default_factory=list)  # 0..1 onset strength at each beat
    downbeats: list[float] = Field(default_factory=list)
    beats_per_bar: int = 4
    window_s: float = WINDOW_S
    energy: list[float] = Field(default_factory=list)  # 0..1 RMS per window
    onset_curve: list[float] = Field(default_factory=list)  # 0..1 peak onset strength per window
    peaks: list[float] = Field(default_factory=list)  # energy peaks, strongest first
    drops: list[float] = Field(default_factory=list)  # bar lines with a loudness jump, strongest first
    backend: str = "numpy"
    confidence: float = 0.0  # 0..1, how clearly one tempo stands out

    @property
    def beat_length(self) -> float:
        return 60.0 / self.tempo if self.tempo > 0 else 0.5

    @property
    def bar_length(self) -> float:
        return self.beat_length * self.beats_per_bar

    def strength_at(self, t: float) -> float:
        if not self.beats:
            return 0.0
        i = min(range(len(self.beats)), key=lambda k: abs(self.beats[k] - t))
        return self.beat_strength[i] if i < len(self.beat_strength) else 0.0


def _np() -> Any:
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - numpy ships with the music extra
        raise ImportError("numpy") from exc
    return np


def _librosa() -> Any | None:
    try:
        import librosa
    except Exception:  # missing or broken install: use the numpy backend
        return None
    return librosa


# ---------------------------------------------------------------- decoding


def decode_mono(path: Path, sr: int = SR, max_seconds: float = MAX_SECONDS,
                timeout: float | None = DEFAULT_TIMEOUT_S) -> Any:
    """Mono float32 samples at ``sr`` decoded by ffmpeg."""
    from postpilot.vfx.effects import ffmpeg_bin

    np = _np()
    args = [ffmpeg_bin(), "-hide_banner", "-nostats", "-loglevel", "error", "-i", str(path), "-vn"]
    args += ["-t", f"{max_seconds:.0f}", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    out, _ = capture(args, timeout)
    y = np.frombuffer(out, dtype=np.float32).astype(np.float64)
    if y.size < sr // 2:
        raise MusicError(f"{path.name} has less than half a second of audio")
    return y


# ---------------------------------------------------------------- features


def spectral_features(y: Any, sr: int = SR) -> tuple[Any, Any, Any]:
    """(onset envelope, bass onset envelope, chroma) per frame of ``HOP`` samples.

    Frames are centred on ``HOP * i``. The bass envelope (below 200 Hz) tells kicks on the beat
    from hi-hats on the off-beat; the 12-bin chroma (55-2000 Hz) shows where chords change.
    """
    np = _np()
    pad = np.pad(y, (N_FFT // 2, N_FFT // 2))
    n = 1 + (len(pad) - N_FFT) // HOP
    window = np.hanning(N_FFT)
    freqs = np.fft.rfftfreq(N_FFT, 1.0 / sr)
    bass = freqs < 200.0
    offsets = np.arange(N_FFT)[None, :]
    pitched = (freqs >= 55.0) & (freqs <= 2000.0)
    classes = np.zeros((len(freqs), 12))
    pcs = np.round(12.0 * np.log2(freqs[pitched] / 440.0) + 69.0).astype(int) % 12
    classes[np.flatnonzero(pitched), pcs] = 1.0
    flux = np.zeros(n)
    low = np.zeros(n)
    chroma = np.zeros((n, 12))
    prev = None
    step = 2048
    for start in range(0, n, step):
        rows = HOP * np.arange(start, min(n, start + step))[:, None]
        block = pad[rows + offsets] * window
        mag = np.log1p(100.0 * np.abs(np.fft.rfft(block, axis=1)))
        diff = np.maximum(np.diff(mag, axis=0, prepend=mag[:1] if prev is None else prev[None, :]), 0.0)
        flux[start:start + step] = diff.sum(axis=1)
        low[start:start + step] = diff[:, bass].sum(axis=1)
        chroma[start:start + step] = mag @ classes
        prev = mag[-1]
    flux[0] = 0.0
    low[0] = 0.0
    return flux, low, chroma


def _normalise_onset(env: Any, sr: int = SR) -> Any:
    np = _np()
    width = max(3, int(0.5 * sr / HOP))
    kernel = np.ones(width) / width
    local = np.convolve(env, kernel, mode="same")
    out = np.maximum(env - local, 0.0)
    std = out.std()
    return out / std if std > 0 else out


def estimate_tempo(onset: Any, sr: int = SR) -> tuple[float, float]:
    """(bpm, confidence) from the autocorrelation of the onset envelope."""
    np = _np()
    x = onset - onset.mean()
    n = len(x)
    size = 1 << int(np.ceil(np.log2(2 * n)))
    spec = np.fft.rfft(x, size)
    ac = np.fft.irfft(spec * np.conj(spec), size)[:n]
    if ac[0] <= 0:
        return PRIOR_BPM, 0.0
    ac = ac / ac[0]
    hop_s = HOP / sr
    lo = max(1, int(60.0 / (MAX_BPM * hop_s)))
    hi = min(n - 2, int(60.0 / (MIN_BPM * hop_s)) + 1)
    if hi <= lo + 2:
        return PRIOR_BPM, 0.0
    lags = np.arange(lo, hi + 1)
    bpms = 60.0 / (lags * hop_s)
    prior = np.exp(-0.5 * (np.log2(bpms / PRIOR_BPM) / 1.0) ** 2)
    weighted = ac[lags] * (0.5 + 0.5 * prior)
    best = int(np.argmax(weighted))
    # Prefer the faster of two near-equal peaks an octave apart (avoids half-time picks).
    half = int(round(lags[best] / 2.0))
    if lo <= half <= hi and ac[half] >= 0.8 * ac[lags[best]]:
        best = int(half - lo)
    lag = float(lags[best])
    i = lags[best]
    if 1 <= i < n - 1:
        a, b, c = ac[i - 1], ac[i], ac[i + 1]
        denom = a - 2 * b + c
        if denom < 0:
            lag += 0.5 * (a - c) / denom
    bpm = 60.0 / (lag * hop_s)
    others = np.delete(weighted, best)
    confidence = float(np.clip(weighted[best] - (others.max() if others.size else 0.0), 0.0, 1.0))
    return float(bpm), confidence


def track_beats(onset: Any, bpm: float, sr: int = SR, bass: Any = None) -> Any:
    """Beat frame indices: best grid phase, then each beat moved to its local onset peak.

    If ``bass`` (a bass onset envelope) is given and the half-beat-shifted grid carries clearly
    more bass, the grid is shifted: kicks mark the beat, hi-hats often mark the off-beat.
    """
    np = _np()
    period = 60.0 / bpm * sr / HOP
    n = len(onset)
    if n < period * 2:
        return np.array([0])
    best_phase, best_score = 0.0, -1.0
    for phase in np.arange(0.0, period, 1.0):
        pos = np.round(np.arange(phase, n, period)).astype(int)
        pos = pos[pos < n]
        score = onset[pos].mean() if pos.size else 0.0
        if score > best_score:
            best_phase, best_score = float(phase), float(score)
    if bass is not None and bass.size == n and bass.max() > 0:
        def bass_sum(phase: float) -> float:
            pos = np.round(np.arange(phase, n, period)).astype(int)
            pos = pos[pos < n]
            win = [bass[max(0, p - 2):p + 3].max() for p in pos]
            return float(np.mean(win)) if win else 0.0

        shifted = (best_phase + period / 2.0) % period
        if bass_sum(shifted) > 1.3 * bass_sum(best_phase):
            best_phase = shifted
    grid = np.arange(best_phase, n, period)
    radius = max(1, int(period * 0.12))
    beats = []
    for g in grid:
        c = int(round(g))
        lo, hi = max(0, c - radius), min(n, c + radius + 1)
        if hi <= lo:
            continue
        beats.append(lo + int(np.argmax(onset[lo:hi])) if onset[lo:hi].max() > 0 else c)
    return np.unique(np.array(beats, dtype=int))


def trim_to_activity(frames: Any, onset: Any, bpm: float, sr: int = SR) -> Any:
    """Drop beats in leading or trailing silence (before the first or after the last onset)."""
    np = _np()
    active = np.flatnonzero(onset > 1.0)
    if frames.size == 0 or active.size == 0:
        return frames
    slack = int(0.25 * 60.0 / bpm * sr / HOP)
    keep = (frames >= active[0] - slack) & (frames <= active[-1] + slack)
    return frames[keep] if keep.sum() >= 2 else frames


def refine_to_attacks(y: Any, times: Any, sr: int = SR, search_s: float = 0.035) -> Any:
    """Move each time to the steepest rise of a 1.5 ms loudness envelope within ``search_s``."""
    np = _np()
    if len(times) == 0:
        return np.asarray(times, dtype=float)
    hop = 32
    win = 64
    sq = np.convolve(y * y, np.ones(win) / win, mode="same")[::hop]
    env = np.sqrt(np.maximum(sq, 0.0))
    rise = np.diff(env, prepend=env[0])
    floor = 0.1 * float(np.percentile(rise, 99.5)) if rise.size else 0.0
    out = []
    span = int(search_s * sr / hop)
    for t in times:
        c = int(round(t * sr / hop))
        lo, hi = max(0, c - span), min(len(rise), c + span + 1)
        if hi <= lo:
            out.append(float(t))
            continue
        k = lo + int(np.argmax(rise[lo:hi]))
        out.append((k - 0.5) * hop / sr if rise[k] >= floor and rise[k] > 0 else float(t))
    return np.array(out)


def fix_outliers(times: Any, radius: int = 4, tolerance: float = 0.03) -> Any:
    """Replace beats more than ``tolerance`` s off the local line through their neighbours."""
    np = _np()
    t = np.asarray(times, dtype=float).copy()
    if len(t) < 2 * radius + 1:
        return t
    original = t.copy()
    idx = np.arange(len(t))
    for i in range(len(t)):
        lo, hi = max(0, i - radius), min(len(t), i + radius + 1)
        mask = (idx[lo:hi] != i)
        xs, ys = idx[lo:hi][mask], original[lo:hi][mask]
        slope, intercept = np.polyfit(xs, ys, 1)
        pred = slope * i + intercept
        if abs(original[i] - pred) > tolerance:
            t[i] = pred
    return t


def fit_tempo(beat_times: Any) -> float | None:
    """BPM from a least-squares line through beat times (robust to small jitter)."""
    np = _np()
    if len(beat_times) < 4:
        return None
    idx = np.arange(len(beat_times))
    slope = np.polyfit(idx, beat_times, 1)[0]
    return float(60.0 / slope) if slope > 0 else None


def window_rms(y: Any, sr: int, window: float = WINDOW_S) -> Any:
    np = _np()
    size = max(1, int(window * sr))
    n = int(np.ceil(len(y) / size))
    padded = np.pad(y, (0, n * size - len(y)))
    return np.sqrt((padded.reshape(n, size) ** 2).mean(axis=1))


def harmonic_novelty(chroma: Any, beat_frames: Any, span: int = 2) -> Any:
    """Chord change at each beat: 1 - cosine(chroma of the ``span`` beats before, ``span`` after).

    Two-beat windows keep slow pad attacks and reverb tails from moving the change late.
    """
    np = _np()
    n = len(beat_frames)
    out = np.zeros(n)
    if n < 2 * span + 1:
        return out
    bounds = [*beat_frames, chroma.shape[0]]
    for i in range(span, n - span + 1):
        before = chroma[bounds[i - span]:bounds[i]].mean(axis=0)
        after = chroma[bounds[i]:bounds[min(i + span, n)]].mean(axis=0)
        nb, na = np.linalg.norm(before), np.linalg.norm(after)
        if nb > 0 and na > 0:
            out[i] = 1.0 - float(np.dot(before, after) / (nb * na))
    return out


def bar_jumps(y: Any, sr: int, times: Any, bar: float) -> Any:
    """Loudness change in dB from the bar before each time to the bar after it."""
    np = _np()
    out = np.zeros(len(times))
    for i, t in enumerate(times):
        a, b, c = int((t - bar) * sr), int(t * sr), int((t + bar) * sr)
        if a < 0 or c > len(y):
            continue
        before = np.sqrt(np.mean(y[a:b] ** 2)) + 1e-9
        after = np.sqrt(np.mean(y[b:c] ** 2)) + 1e-9
        out[i] = 20.0 * np.log10(after / before)
    return out


def find_downbeats(beats: Any, strength: Any, bass_at_beats: Any, per_bar: int = 4,
                   novelty: Any = None, jumps: Any = None) -> int:
    """Beat phase (0..per_bar-1) with the strongest onsets, bass and chord changes.

    A clear drop (a beat where the next bar is 6 dB or more louder than the one before) is a
    strong vote for its phase: arrangements change on the bar line.
    """
    np = _np()
    if len(beats) < per_bar * 2:
        return 0

    def norm(a: Any) -> Any:
        a = np.asarray(a, dtype=float)
        lo, hi = np.percentile(a, 5), np.percentile(a, 95)
        return np.clip((a - lo) / (hi - lo), 0.0, 1.0) if hi > lo else np.zeros_like(a)

    score = 1.5 * norm(strength) + norm(bass_at_beats)
    if novelty is not None and len(novelty) == len(score):
        score = score + 0.75 * norm(novelty)
    phases = [float(score[k::per_bar].mean()) for k in range(per_bar)]
    if jumps is not None and len(jumps) == len(score) and float(np.max(jumps)) >= 2 * DROP_DB:
        phases[int(np.argmax(jumps)) % per_bar] += 0.75
    return int(np.argmax(phases))


def find_drops(y: Any, sr: int, downbeats: list[float], bar: float, top: int = 3) -> list[float]:
    """Bar lines where the next bar is at least ``DROP_DB`` louder than the bar before."""
    np = _np()
    out: list[tuple[float, float]] = []
    for d in downbeats:
        a, b, c = int((d - bar) * sr), int(d * sr), int((d + bar) * sr)
        if a < 0 or c > len(y):
            continue
        before = np.sqrt(np.mean(y[a:b] ** 2)) + 1e-9
        after = np.sqrt(np.mean(y[b:c] ** 2)) + 1e-9
        jump = 20.0 * np.log10(after / before)
        if jump >= DROP_DB:
            out.append((float(jump), float(d)))
    out.sort(reverse=True)
    return [round(d, 4) for _, d in out[:top]]


def find_peaks(curve: Any, window: float, top: int = 5) -> list[float]:
    np = _np()
    if len(curve) < 3:
        return []
    k = max(1, int(2.0 / window))
    smooth = np.convolve(curve, np.ones(2 * k + 1) / (2 * k + 1), mode="same")
    med = float(np.median(smooth))
    idx = [i for i in range(1, len(smooth) - 1)
           if smooth[i] >= smooth[i - 1] and smooth[i] > smooth[i + 1] and smooth[i] > med]
    idx.sort(key=lambda i: smooth[i], reverse=True)
    picked: list[int] = []
    for i in idx:
        if all(abs(i - j) > k for j in picked):
            picked.append(i)
        if len(picked) >= top:
            break
    return [round((i + 0.5) * window, 3) for i in picked]


# ---------------------------------------------------------------- entry points


def analyze_samples(y: Any, sr: int = SR, backend: str = "auto", beats_per_bar: int = 4) -> AudioRhythm:
    """Analyse mono samples. ``backend``: auto (librosa if installed), librosa or numpy."""
    np = _np()
    duration = len(y) / sr
    flux, bass, chroma = spectral_features(y, sr)
    onset = _normalise_onset(flux, sr)
    used = "numpy"
    lib = _librosa() if backend in ("auto", "librosa") else None
    if backend == "librosa" and lib is None:
        raise ImportError("librosa")
    bpm, confidence = estimate_tempo(onset, sr)
    if lib is not None:
        env = lib.onset.onset_strength(y=y.astype(np.float32), sr=sr, hop_length=HOP)
        tempo, frames = lib.beat.beat_track(onset_envelope=env, sr=sr, hop_length=HOP, units="frames")
        frames = np.asarray(frames, dtype=int)
        if frames.size >= 4:
            beat_frames = frames
            bpm = float(np.atleast_1d(tempo)[0]) or bpm
            used = "librosa"
        else:
            beat_frames = track_beats(onset, bpm, sr, bass)
    else:
        beat_frames = track_beats(onset, bpm, sr, bass)
    beat_frames = trim_to_activity(beat_frames[beat_frames < len(onset)], onset, bpm, sr)
    times = fix_outliers(refine_to_attacks(y, beat_frames * HOP / sr, sr))
    fitted = fit_tempo(times)
    if fitted and MIN_BPM / 1.5 <= fitted <= MAX_BPM * 1.5:
        bpm = fitted
    strength = onset[beat_frames] if beat_frames.size else np.zeros(0)
    top = strength.max() if strength.size and strength.max() > 0 else 1.0
    bass_at = bass[beat_frames] if beat_frames.size else np.zeros(0)
    novelty = harmonic_novelty(chroma, beat_frames)
    bar = 60.0 / bpm * beats_per_bar
    jumps = bar_jumps(y, sr, times, bar)
    phase = find_downbeats(times, strength, bass_at, beats_per_bar, novelty, jumps)
    downbeats = [round(float(t), 4) for t in times[phase::beats_per_bar]]
    rms = window_rms(y, sr)
    rms_norm = rms / (rms.max() or 1.0)
    per_window = max(1, int(WINDOW_S * sr / HOP))
    n_win = len(rms_norm)
    onset_curve = [float(onset[i * per_window:(i + 1) * per_window].max(initial=0.0)) for i in range(n_win)]
    oc_top = max(onset_curve) or 1.0
    return AudioRhythm(
        duration=round(duration, 4),
        tempo=round(float(bpm), 2),
        beats=[round(float(t), 4) for t in times],
        beat_strength=[round(float(s / top), 4) for s in strength],
        downbeats=downbeats,
        beats_per_bar=beats_per_bar,
        energy=[round(float(v), 4) for v in rms_norm],
        onset_curve=[round(v / oc_top, 4) for v in onset_curve],
        peaks=find_peaks(rms_norm, WINDOW_S),
        drops=find_drops(y, sr, downbeats, bar),
        backend=used,
        confidence=round(confidence, 3),
    )


def analyze_audio(path: Path | str, backend: str = "auto", beats_per_bar: int = 4,
                  timeout: float | None = DEFAULT_TIMEOUT_S) -> AudioRhythm:
    """Analyse an audio (or video) file inside an allowed media folder."""
    from postpilot.vfx.effects import checked_input

    src = checked_input(path)
    if backend not in ("auto", "librosa", "numpy"):
        raise MusicError("backend must be auto, librosa or numpy")
    return analyze_samples(decode_mono(src, timeout=timeout), SR, backend, beats_per_bar)
