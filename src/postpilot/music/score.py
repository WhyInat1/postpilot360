"""Original background score, generated with numpy: the zero-risk default.

When no licensed track fits the edit, PostPilot writes one. Nothing is sampled or copied: every
sound is synthesised here from sine waves and noise, so the result belongs to the user, has no
Content ID registration and needs no attribution.

What it lays down, all locked to one tempo grid whose bar line falls exactly on the climax:

* warm pad chords (detuned additive voices, one chord per bar, slow attack and release) from a
  progression chosen by mood;
* a soft pulse on every beat (a pitched-down kick) that builds towards the climax;
* a riser over the two bars before the climax (noise plus a rising tone, with a short breath of
  silence just before the hit);
* an impact on the climax (sub boom plus a noise burst);
* light accents on the editor's cut times (``hit_points``);
* a soft bell chime at the close (the end card), with the pad resolving on the tonic;
* gentle reverb (convolution with a decaying noise impulse response).
"""

from __future__ import annotations

import hashlib
import math
import wave
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from postpilot.music._ff import MusicError
from postpilot.music.sources import Track

SR = 48000
NOTE_INDEX = {
    "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6,
    "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11,
}
CHORDS = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10),
    "sus2": (0, 2, 7),
}
MOODS: dict[str, dict[str, Any]] = {
    "uplifting": {"mode": "major", "bpm": 112, "prog": [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")]},
    "cinematic": {"mode": "minor", "bpm": 90, "prog": [(0, "min"), (8, "maj"), (3, "maj"), (10, "maj")]},
    "tech": {"mode": "minor", "bpm": 120, "prog": [(0, "min7"), (8, "maj7"), (10, "sus2"), (0, "min7")]},
    "premium": {"mode": "major", "bpm": 86, "prog": [(0, "maj7"), (5, "maj7"), (9, "min7"), (7, "sus2")]},
    "calm": {"mode": "major", "bpm": 78, "prog": [(0, "maj7"), (4, "min7"), (5, "maj7"), (7, "sus2")]},
}
MINOR_FALLBACK = [(0, "min"), (8, "maj"), (3, "maj"), (10, "maj")]
MAJOR_FALLBACK = [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")]
MOOD_WORDS = {
    "cinematic": ("cinematic", "epic", "film", "trailer", "dramatic", "reveal"),
    "tech": ("tech", "electronic", "futuristic", "digital", "synth", "innovation"),
    "premium": ("premium", "luxury", "elegant", "minimal", "sophisticated"),
    "calm": ("calm", "ambient", "relaxed", "soft", "peaceful", "gentle"),
    "uplifting": ("uplifting", "happy", "positive", "inspiring", "bright", "motivational"),
}


class ScoreResult(BaseModel):
    path: Path
    duration: float
    bpm: float
    key: str
    mode: str
    mood: str
    grid_origin: float  # time of the first bar line (the climax sits on a bar line)
    downbeats: list[float] = Field(default_factory=list)
    beats: list[float] = Field(default_factory=list)
    climax: float | None = None
    close: float | None = None
    hit_points: list[float] = Field(default_factory=list)
    track: Track


def _np() -> Any:
    import numpy as np

    return np


def mood_from_brief(brief: str) -> str:
    """Pick the closest mood for words such as "premium, cinematic, tech, uplifting"."""
    words = brief.lower()
    scores = {m: sum(w in words for w in ws) for m, ws in MOOD_WORDS.items()}
    best = max(scores, key=lambda m: (scores[m], m == "cinematic"))
    return best if scores[best] > 0 else "uplifting"


def parse_key(key: str) -> int:
    name = key.strip().upper().replace("♯", "#").replace("♭", "B")
    if name not in NOTE_INDEX:
        raise MusicError(f"Unknown key {key!r}; use a note name such as C, D, F# or Bb.")
    return NOTE_INDEX[name]


def _freq(semitone_from_a4: float) -> float:
    return 440.0 * 2.0 ** (semitone_from_a4 / 12.0)


def _midi_hz(midi: float) -> float:
    return _freq(midi - 69)


# ---------------------------------------------------------------- voices


def _env(n: int, attack: int, release: int) -> Any:
    np = _np()
    env = np.ones(n)
    a = min(attack, n)
    r = min(release, n - a)
    if a:
        env[:a] = np.linspace(0.0, 1.0, a) ** 1.5
    if r:
        env[n - r:] *= np.linspace(1.0, 0.0, r) ** 2
    return env


def _pad_note(freq: float, n: int, sr: int, detune_cents: float, phase: float) -> Any:
    np = _np()
    t = np.arange(n) / sr
    f = freq * 2.0 ** (detune_cents / 1200.0)
    vib = 1.0 + 0.0015 * np.sin(2 * math.pi * 4.8 * t + phase)
    out = np.zeros(n)
    for h in range(1, 6):
        if f * h > sr / 2.5:
            break
        out += np.sin(2 * math.pi * f * h * t * vib + phase * h) / h**1.6
    return out


def _add(buf: Any, start: int, sig: Any, gain: float = 1.0) -> None:
    if start >= buf.shape[-1] or start + sig.shape[-1] <= 0:
        return
    s0 = max(0, start)
    cut = s0 - start
    end = min(buf.shape[-1], start + sig.shape[-1])
    buf[..., s0:end] += gain * sig[..., cut:cut + end - s0]


def _kick(sr: int) -> Any:
    np = _np()
    n = int(0.35 * sr)
    t = np.arange(n) / sr
    freq = 45.0 + 70.0 * np.exp(-t * 30.0)
    phase = 2 * math.pi * np.cumsum(freq) / sr
    return np.sin(phase) * np.exp(-t * 14.0)


def _tick(sr: int, rng: Any) -> Any:
    np = _np()
    n = int(0.05 * sr)
    noise = np.diff(rng.standard_normal(n + 1))
    return noise * np.exp(-np.arange(n) / sr * 90.0) * 0.5


def _tom(sr: int) -> Any:
    np = _np()
    n = int(0.25 * sr)
    t = np.arange(n) / sr
    freq = 120.0 + 80.0 * np.exp(-t * 25.0)
    return np.sin(2 * math.pi * np.cumsum(freq) / sr) * np.exp(-t * 20.0)


def _impact(sr: int, rng: Any) -> Any:
    np = _np()
    n = int(2.5 * sr)
    t = np.arange(n) / sr
    freq = 38.0 + 30.0 * np.exp(-t * 6.0)
    boom = np.sin(2 * math.pi * np.cumsum(freq) / sr) * np.exp(-t * 2.2)
    burst = rng.standard_normal(n) * np.exp(-t * 25.0) * 0.35
    return boom + burst


def _riser(n: int, sr: int, rng: Any) -> Any:
    np = _np()
    t = np.arange(n) / sr
    ramp = (t / max(t[-1], 1e-6)) ** 2.2 if n > 1 else np.ones(n)
    noise = np.diff(rng.standard_normal(n + 1)) * 0.25
    sweep = np.sin(2 * math.pi * np.cumsum(200.0 + 1000.0 * ramp) / sr) * 0.15
    return (noise + sweep) * ramp


def _chime(freq: float, sr: int) -> Any:
    np = _np()
    n = int(4.0 * sr)
    t = np.arange(n) / sr
    out = np.zeros(n)
    for ratio, amp, decay in ((1.0, 1.0, 1.2), (2.0, 0.5, 1.8), (2.76, 0.35, 2.5), (5.4, 0.18, 4.0),
                              (8.93, 0.08, 6.0)):
        out += amp * np.sin(2 * math.pi * freq * ratio * t) * np.exp(-t * decay)
    attack = min(n, int(0.004 * sr))
    out[:attack] *= np.linspace(0.0, 1.0, attack)
    return out


def _reverb(stereo: Any, sr: int, seconds: float = 2.2, wet: float = 0.2, seed: int = 7) -> Any:
    np = _np()
    rng = np.random.default_rng(seed)
    n_ir = int(seconds * sr)
    t = np.arange(n_ir) / sr
    decay = np.exp(-t * 3.2)
    out = np.empty_like(stereo)
    size = 1 << int(math.ceil(math.log2(stereo.shape[1] + n_ir)))
    for ch in range(stereo.shape[0]):
        ir = rng.standard_normal(n_ir) * decay
        ir[: int(0.012 * sr)] = 0.0  # short pre-delay
        ir /= np.sqrt((ir**2).sum()) or 1.0
        conv = np.fft.irfft(np.fft.rfft(stereo[ch], size) * np.fft.rfft(ir, size), size)
        out[ch] = (1 - wet) * stereo[ch] + wet * conv[: stereo.shape[1]]
    return out


# ---------------------------------------------------------------- arrangement


def _intensity(t: Any, climax: float | None, close: float, duration: float) -> Any:
    """0..1 arrangement intensity: build to the climax, hold, settle into the close."""
    np = _np()
    if climax is None:
        base = 0.45 + 0.35 * np.clip(t / max(duration * 0.6, 1e-6), 0, 1)
    else:
        build = 0.3 + 0.7 * np.clip(t / max(climax, 1e-6), 0, 1) ** 1.6
        after = np.where(t >= climax, 0.85, build)
        base = np.where(t < climax, build, after)
    settle = np.clip((close - t) / 2.0 + 1.0, 0.25, 1.0) if close < duration else 1.0
    return base * settle


def _breakdown(t: Any, climax: float | None, bar: float) -> Any:
    """Pull the bed back in the bar before the climax, so the hit lands as a drop."""
    np = _np()
    if climax is None:
        return np.ones_like(t)
    return np.where((t >= climax - bar) & (t < climax), 0.45, 1.0)


def generate_score(
    out_path: Path | str,
    duration: float,
    bpm: float | None = None,
    key: str = "D",
    mode: str | None = None,
    mood: str = "uplifting",
    hit_points: list[float] | None = None,
    climax: float | None = None,
    close: float | None = None,
    seed: int = 360,
    sr: int = SR,
    record_rights: bool = True,
) -> ScoreResult:
    """Write an original score WAV (16-bit stereo) to ``out_path`` inside an allowed folder."""
    np = _np()
    from postpilot.vfx.effects import checked_output

    if not 1.0 <= duration <= 1800.0:
        raise MusicError("duration must be between 1 s and 30 minutes")
    mood = mood.lower().strip()
    if mood not in MOODS:
        mood = mood_from_brief(mood)
    spec = MOODS[mood]
    tempo = float(bpm or spec["bpm"])
    if not 50.0 <= tempo <= 200.0:
        raise MusicError("bpm must be between 50 and 200")
    mode = (mode or spec["mode"]).lower()
    if mode not in ("major", "minor"):
        raise MusicError("mode must be major or minor")
    prog = spec["prog"]
    if mode != spec["mode"]:
        prog = MINOR_FALLBACK if mode == "minor" else MAJOR_FALLBACK
    tonic = parse_key(key)
    if climax is not None and not 0.0 <= climax < duration:
        raise MusicError("climax must be inside the score")
    close_t = float(close) if close is not None and 0 < close <= duration else duration
    hits = sorted(float(h) for h in hit_points or [] if 0.0 <= h < duration)

    out = checked_output(out_path)
    rng = np.random.default_rng(seed)
    beat = 60.0 / tempo
    bar = 4 * beat
    origin = (climax % bar) if climax is not None else 0.0
    n = int(round(duration * sr))
    mix = np.zeros((2, n))
    t_all = np.arange(n) / sr
    inten = _intensity(t_all, climax, close_t, duration) * _breakdown(t_all, climax, bar)

    # Pad: one chord per bar from one bar before the origin to the end.
    first_bar = -1 if origin > 0 else 0
    bar_count = int(math.ceil((duration - origin) / bar)) + 1
    attack, release = int(min(0.45, bar * 0.3) * sr), int(0.9 * sr)
    for b in range(first_bar, bar_count):
        start_t = origin + b * bar
        if start_t >= duration:
            break
        root, quality = prog[b % len(prog)]
        if start_t >= close_t - 1e-6:
            root, quality = 0, "maj" if mode == "major" else "min"
        length = int((bar + 0.9) * sr)
        env = _env(length, attack, release)
        base_midi = 48 + tonic + root
        voices = [base_midi + iv for iv in CHORDS[quality]] + [base_midi + 12]
        left = np.zeros(length)
        right = np.zeros(length)
        for k, midi in enumerate(voices):
            f = _midi_hz(midi)
            left += _pad_note(f, length, sr, -5.0, 0.3 * k)
            right += _pad_note(f, length, sr, 5.0, 0.7 * k)
        bass = np.sin(2 * math.pi * _midi_hz(36 + tonic + root) * np.arange(length) / sr) * 0.6
        start = int(round(start_t * sr))
        level = 0.6 + 0.4 * float(inten[min(max(start, 0), n - 1)])
        _add(mix, start, np.vstack([(left + bass) * env, (right + bass) * env]), 0.07 * level)

    # Pulse on every beat; light ticks on off-beats for the faster moods.
    kick, tick = _kick(sr), _tick(sr, rng)
    k0 = -int(origin // beat) if origin > 0 else 0
    beats: list[float] = []
    for k in range(k0, int(duration / beat) + 2):
        bt = origin + k * beat
        if bt < 0 or bt >= duration:
            continue
        beats.append(round(bt, 6))
        if bt >= close_t:
            continue
        i = int(round(bt * sr))
        level = float(inten[min(i, n - 1)])
        accent = 1.6 if abs(((bt - origin) / bar) - round((bt - origin) / bar)) < 1e-6 else 1.0
        _add(mix, i, np.vstack([kick, kick]), 0.32 * level * accent)
        if mood in ("tech", "uplifting"):
            off = int(round((bt + beat / 2) * sr))
            _add(mix, off, np.vstack([tick * 0.9, tick]), 0.10 * level)

    if climax is not None:
        rise_len = int(min(2 * bar, climax) * sr)
        gap = int(min(beat / 4, 0.12) * sr)
        c = int(round(climax * sr))
        if rise_len > gap:
            riser = _riser(rise_len - gap, sr, rng)
            _add(mix, c - rise_len, np.vstack([riser, riser]), 0.35)
        mix[:, max(0, c - gap):c] *= np.linspace(1.0, 0.15, min(gap, c))[None, :]
        imp = _impact(sr, rng)
        _add(mix, c, np.vstack([imp, imp]), 0.55)

    tom = _tom(sr)
    for h in hits:
        if climax is not None and abs(h - climax) < 0.15:
            continue
        i = int(round(h * sr))
        _add(mix, i, np.vstack([tom * 0.9, tom]), 0.16 * float(inten[min(i, n - 1)]))

    chime = _chime(_midi_hz(72 + tonic), sr)
    _add(mix, int(round(close_t * sr)) if close_t < duration else max(0, n - int(3.0 * sr)),
         np.vstack([chime, chime * 0.9]), 0.18)

    mix = _reverb(mix, sr)
    fade_in = min(n, int(0.8 * sr))
    mix[:, :fade_in] *= np.linspace(0.0, 1.0, fade_in)[None, :]
    fade_out = min(n, int(1.0 * sr))
    mix[:, n - fade_out:] *= np.linspace(1.0, 0.0, fade_out)[None, :] ** 2
    peak = float(np.abs(mix).max()) or 1.0
    mix *= 0.89 / peak

    pcm = (np.clip(mix.T, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())

    downbeats = [round(origin + b * bar, 6) for b in range(bar_count)
                 if 0 <= origin + b * bar < duration]
    digest = hashlib.sha256(pcm.tobytes()).hexdigest()[:12]
    track = Track(
        id=f"score-{digest}",
        title=f"Original score ({mood}, {tempo:.0f} BPM, {key.upper()} {mode})",
        artist="PostPilot 360 score generator",
        source="postpilot_score",
        licence="own",
        licence_url=None,
        attribution_text="",
        attribution_required=False,
        duration=round(duration, 3),
        tags=[mood, mode, "original", "generated"],
        genre=["score"],
        bpm=round(tempo, 3),
        content_id_risk="None: generated by PostPilot 360 for this video, never registered anywhere.",
        commercial_use=True,
        local_path=out,
        origin="score",
    )
    if record_rights:
        from postpilot.music.sources import MusicLibrary

        library = MusicLibrary()
        track.rights_id = library.ledger.record(
            asset=str(out),
            licence="Original score generated by PostPilot 360 (owned by the user)",
            kind="music",
            commercial_use=True,
            notes=f"track_id={track.id}\nseed={seed}\nbpm={tempo}\nkey={key} {mode}\nmood={mood}",
        ).id
        library.add(track)
    return ScoreResult(
        path=out,
        duration=round(duration, 3),
        bpm=round(tempo, 3),
        key=key.upper(),
        mode=mode,
        mood=mood,
        grid_origin=round(origin, 6),
        downbeats=downbeats,
        beats=beats,
        climax=climax,
        close=close_t,
        hit_points=hits,
        track=track,
    )


def score_for_video(out_path: Path | str, video: Any, brief: str = "", key: str = "D",
                    bpm: float | None = None, record_rights: bool = True) -> ScoreResult:
    """Score fitted to a :class:`~postpilot.music.analyze_video.VideoRhythm`."""
    from postpilot.music.match import pacing_band

    mood = mood_from_brief(brief) if brief else "cinematic"
    if bpm is None:
        lo, hi = pacing_band(video.cuts_per_minute)
        default = MOODS[mood]["bpm"]
        bpm = float(min(max(default, lo), hi))
    return generate_score(
        out_path,
        duration=video.duration,
        bpm=bpm,
        key=key,
        mood=mood,
        hit_points=list(video.cuts),
        climax=video.climax if video.climax > 0 else None,
        close=video.end_card if 0 < video.end_card < video.duration else None,
        record_rights=record_rights,
    )
