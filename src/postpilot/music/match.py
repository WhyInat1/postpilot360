"""Match music to an edit: score candidates, pick one, align it, and map beats to cuts.

Scoring (0..1 each, weighted):

* tempo vs pacing (30%): each cuts-per-minute band has a comfortable BPM range
  (:data:`PACING_BANDS`); half- and double-time readings count at 90%.
* energy curve (25%): Pearson correlation between the video's motion energy and the track's
  loudness over the aligned stretch.
* mood (25%): brief words (and their usual synonyms) found in the track's tags, genres and title.
* duration (20%): the aligned track covers the video, or can loop on bar lines.
* licence gate: a track that fails is never ranked. CC BY-SA passes with a warning but is not
  picked automatically (synching makes the video a BY-SA adaptation); a known Content ID
  registration is a warning that lowers the score.

Alignment puts a drop (or the strongest downbeat) exactly on the video's climax, starts the
music on a bar line, loops on bar lines when the track is short, and ends on a downbeat at or
before the end card with a short fade.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from postpilot.models import Platform
from postpilot.music._ff import DEFAULT_TIMEOUT_S, MusicError
from postpilot.music.analyze_audio import AudioRhythm
from postpilot.music.analyze_video import VideoRhythm
from postpilot.music.sources import ATTRIBUTION_LICENCES, SAFE_LICENCES, Track, licence_text_refused

WEIGHTS = {"tempo": 0.30, "energy": 0.25, "mood": 0.25, "duration": 0.20}
PACING_BANDS: list[tuple[float, float, tuple[float, float]]] = [
    (0.0, 6.0, (60.0, 90.0)),
    (6.0, 15.0, (80.0, 110.0)),
    (15.0, 30.0, (100.0, 128.0)),
    (30.0, 60.0, (118.0, 140.0)),
    (60.0, math.inf, (128.0, 160.0)),
]
SYNONYMS: dict[str, tuple[str, ...]] = {
    "cinematic": ("cinematic", "epic", "film", "score", "trailer", "orchestral", "dramatic", "soundtrack"),
    "premium": ("premium", "luxury", "elegant", "minimal", "sophisticated", "piano", "classy"),
    "tech": ("tech", "technology", "electronic", "synth", "digital", "futuristic", "electronica", "edm"),
    "uplifting": ("uplifting", "happy", "positive", "inspiring", "inspirational", "bright", "motivational",
                  "hopeful", "optimistic"),
    "corporate": ("corporate", "business", "presentation", "commercial"),
    "energetic": ("energetic", "upbeat", "driving", "powerful", "action", "rock"),
    "calm": ("calm", "ambient", "chill", "relaxing", "soft", "peaceful", "lofi", "lo-fi"),
    "dark": ("dark", "tense", "suspense", "mysterious", "thriller"),
    "festive": ("festive", "celebration", "party", "dance", "bollywood", "indian"),
}


# ---------------------------------------------------------------- models


class Alignment(BaseModel):
    """Where the track sits under the video (video times unless named *track*)."""

    offset: float  # track time that plays at video t = 0 (may be negative = late entry)
    anchor_track_time: float
    anchor_kind: Literal["drop", "downbeat", "start"]
    climax: float
    music_start: float  # video time when the music enters
    trim_start: float  # track time where playback starts
    segments: list[tuple[float, float]] = Field(default_factory=list)  # track intervals, played in order
    loops: int = 0
    end_hit: float  # video time of the final downbeat
    fade_in: float
    fade_out_start: float
    fade_out: float
    music_end: float
    fps: float
    error_frames: float  # distance between the anchor and the climax, in frames

    def track_to_video(self, track_time: float, segment: int = 0) -> float:
        """Video time of ``track_time`` inside ``segment``."""
        elapsed = sum(b - a for a, b in self.segments[:segment])
        a, _ = self.segments[segment]
        return self.music_start + elapsed + (track_time - a)


class TrackScore(BaseModel):
    track: Track
    total: float
    tempo: float
    energy: float
    mood: float
    duration: float
    problems: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    needs_signoff: bool = False
    alignment: Alignment | None = None

    @property
    def safe(self) -> bool:
        return not self.problems


class MatchResult(BaseModel):
    best: TrackScore | None
    ranked: list[TrackScore] = Field(default_factory=list)
    refused: list[TrackScore] = Field(default_factory=list)
    explanation: str
    use_original_score: bool = False


class BeatMapEntry(BaseModel):
    cut: float
    nearest_beat: float
    delta: float  # nearest_beat - cut (move the cut by this much to land on the beat)
    frames: int  # delta in whole frames
    on_downbeat: bool
    suggestion: str


# ---------------------------------------------------------------- licence gate


def licence_gate(track: Track, platform: Platform | str | None = None) -> tuple[list[str], list[str], bool]:
    """(problems, warnings, needs_signoff). Any problem keeps the track out of the ranking."""
    problems: list[str] = []
    warnings: list[str] = []
    signoff = False
    plat = Platform(platform) if platform else None
    if not track.commercial_use:
        problems.append("licence does not allow commercial use")
    if track.origin == "openverse":
        if track.licence not in SAFE_LICENCES:
            problems.append(f"licence {track.licence!r} is not CC0, PDM, CC BY or CC BY-SA")
        if track.licence in ATTRIBUTION_LICENCES and not (track.attribution_text or track.artist):
            problems.append("attribution required but the creator is unknown")
        if track.licence == "by-sa":
            signoff = True
            warnings.append(
                "CC BY-SA: synching music to video makes the video an adaptation (CC 4.0 section 1(a)), "
                "so the whole video would have to be shared under CC BY-SA. Needs brand-guardian sign-off."
            )
    elif track.origin == "local":
        refused = licence_text_refused(track.licence)
        if refused:
            problems.append(refused)
        if not track.rights_id:
            problems.append("not in the rights ledger (import it with postpilot music import)")
        if plat is not None and track.platforms and plat not in track.platforms:
            names = ", ".join(p.value for p in track.platforms)
            problems.append(f"licensed for {names} only, not {plat.value}")
    if track.rights_id:
        try:
            from postpilot.rights.ledger import RightsLedger

            problems.extend(RightsLedger().check([track.rights_id], plat))
        except Exception as exc:  # unreadable ledger: refuse rather than guess
            problems.append(f"rights ledger could not be read ({type(exc).__name__})")
    if track.attribution_required and not track.attribution_text and track.origin != "openverse":
        problems.append("attribution required but no credit line is recorded")
    risk = track.content_id_risk.lower()
    if risk.startswith(("registered", "medium", "unknown")):
        warnings.append(f"Content ID: {track.content_id_risk}")
    return problems, warnings, signoff


# ---------------------------------------------------------------- component scores


def pacing_band(cuts_per_minute: float) -> tuple[float, float]:
    for lo, hi, band in PACING_BANDS:
        if lo <= cuts_per_minute < hi:
            return band
    return PACING_BANDS[-1][2]


def tempo_score(bpm: float | None, cuts_per_minute: float) -> tuple[float, str]:
    if not bpm or bpm <= 0:
        return 0.5, "tempo unknown"
    lo, hi = pacing_band(cuts_per_minute)
    best, label = 0.0, ""
    for factor, weight, name in ((1.0, 1.0, ""), (2.0, 0.9, " (double time)"), (0.5, 0.9, " (half time)")):
        b = bpm * factor
        dist = 0.0 if lo <= b <= hi else min(abs(b - lo), abs(b - hi))
        score = weight * math.exp(-((dist / 12.0) ** 2))
        if score > best:
            best, label = score, name
    return best, f"{bpm:.0f} BPM vs {lo:.0f}-{hi:.0f} for {cuts_per_minute:.0f} cuts/min{label}"


def _resample(values: Sequence[float], n: int) -> list[float]:
    if not values or n <= 0:
        return []
    if len(values) == 1:
        return [float(values[0])] * n
    out = []
    for i in range(n):
        x = i * (len(values) - 1) / max(1, n - 1)
        j = int(x)
        frac = x - j
        nxt = values[min(j + 1, len(values) - 1)]
        out.append(values[j] * (1 - frac) + nxt * frac)
    return out


def _pearson(a: Sequence[float], b: Sequence[float]) -> float:
    n = min(len(a), len(b))
    if n < 3:
        return 0.0
    ma, mb = sum(a[:n]) / n, sum(b[:n]) / n
    cov = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    va = sum((a[i] - ma) ** 2 for i in range(n))
    vb = sum((b[i] - mb) ** 2 for i in range(n))
    return cov / math.sqrt(va * vb) if va > 0 and vb > 0 else 0.0


def energy_score(video: VideoRhythm, audio: AudioRhythm | None, offset: float = 0.0) -> float:
    """(Pearson r + 1) / 2 between video energy and the aligned track energy."""
    if audio is None or not audio.energy or not video.energy:
        return 0.5
    track_curve: list[float] = []
    for i in range(len(video.energy)):
        t = offset + (i + 0.5) * video.window_s
        j = int(t / audio.window_s)
        track_curve.append(audio.energy[j % len(audio.energy)] if t >= 0 else 0.0)
    return round((_pearson(video.energy, track_curve) + 1.0) / 2.0, 4)


def _tokens(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9-]+", text.lower()) if w}


def brief_terms(brief: str) -> list[str]:
    return [w for w in re.split(r"[,;/]+|\s+", brief.lower()) if len(w) > 2]


def mood_score(track: Track, brief: str) -> tuple[float, list[str]]:
    terms = brief_terms(brief)
    if not terms:
        return 0.5, []
    words = _tokens(" ".join([*track.tags, *track.genre, track.title]))
    if not words:
        return 0.3, []
    hits = []
    for term in terms:
        options = SYNONYMS.get(term, (term,))
        if any(o in words for o in options) or term in words:
            hits.append(term)
    return round(len(hits) / len(terms), 4), hits


def duration_score(track_len: float | None, offset: float, needed: float, loopable: bool) -> float:
    if not track_len:
        return 0.5
    available = track_len - max(0.0, offset)
    if available >= needed:
        return 1.0
    ratio = max(0.0, available / needed) if needed > 0 else 1.0
    return round(0.6 + 0.3 * ratio if loopable else 0.7 * ratio, 4)


# ---------------------------------------------------------------- alignment


def _downbeats_in(audio: AudioRhythm, a: float, b: float) -> list[float]:
    return [d for d in audio.downbeats if a - 1e-6 <= d < b - 1e-6]


def _pick_anchor(audio: AudioRhythm, climax: float, duration: float, track_end_bar: float,
                 allow_loop: bool) -> tuple[float, str]:
    """Best anchor (track time, kind): drops first, then strong downbeats, then coverage."""
    bar = audio.bar_length
    candidates: list[tuple[float, float, str]] = []
    for rank, d in enumerate(audio.drops):
        candidates.append((2.0 - 0.1 * rank, d, "drop"))
    for d in audio.downbeats:
        candidates.append((0.6 + 0.4 * audio.strength_at(d), d, "downbeat"))
    best: tuple[float, float, str] | None = None
    for base, anchor, kind in candidates:
        if anchor >= track_end_bar - 1e-6:
            continue
        offset = anchor - climax
        entry = max(0.0, -offset)
        if allow_loop:
            covered_after = duration
            preroll = 0.4 if entry > bar + 1e-6 else 0.0
            entry = min(entry, bar)
        else:
            covered_after = min(duration, track_end_bar - offset)
            preroll = 0.0
        coverage = max(0.0, covered_after - entry) / duration if duration > 0 else 0.0
        late = max(0.0, entry - bar) / max(duration, 1e-6)
        score = base + 1.5 * coverage - 2.0 * late - preroll
        if best is None or score > best[0]:
            best = (score, anchor, kind)
    if best is None:
        raise MusicError("The track has no usable bar line before its last bar.")
    return best[1], best[2]


def align(
    audio: AudioRhythm,
    video: VideoRhythm,
    climax: float | None = None,
    close: float | None = None,
    enter_on_bar: bool = True,
    fade_in: float = 0.4,
    allow_loop: bool = True,
) -> Alignment:
    """Place the track so a drop or strong downbeat lands on the climax (to the sample).

    Short tracks are looped on bar lines, before the anchor if the music would otherwise start
    late, and after it to reach the end card.
    """
    if len(audio.downbeats) < 2:
        raise MusicError("The track has no detectable bars; use the original score instead.")
    c = float(video.climax if climax is None else climax)
    duration = video.duration
    close_t = float(close if close is not None else (video.end_card or duration))
    close_t = min(max(close_t, 0.0), duration)
    bar = audio.bar_length
    downs = sorted(audio.downbeats)
    track_end_bar = max(d for d in downs if d <= audio.duration + 1e-6)
    anchor, kind = _pick_anchor(audio, c, duration, track_end_bar, allow_loop)
    offset = anchor - c

    # Main segment: from the entry point (on a bar line when possible) to the last full bar.
    start_track = max(0.0, offset)
    trim_start = start_track
    if enter_on_bar:
        bars_after = [d for d in downs if d >= start_track - 1e-6]
        if bars_after and bars_after[0] - start_track <= bar + 1e-6 and bars_after[0] <= anchor + 1e-6:
            trim_start = bars_after[0]
    music_start = trim_start - offset
    segments: list[tuple[float, float]] = [(trim_start, track_end_bar)]
    main_index = 0

    # Loop body: up to 8 bars ending at the last full bar, never shorter than 2 bars when possible.
    inner = [d for d in downs if d < track_end_bar - 1e-6]
    body_start = inner[-8] if len(inner) >= 8 else inner[0]
    if track_end_bar - body_start < 2 * bar - 1e-6:
        body_start = inner[0]
    body = (body_start, track_end_bar)
    body_len = body[1] - body[0]

    if allow_loop and music_start > bar + 1e-6 and body_len > 1e-6:
        copies = int(music_start // body_len)
        for _ in range(copies):
            segments.insert(0, body)
        music_start -= copies * body_len
        main_index = copies
        if music_start > bar + 1e-6:
            fits = [d for d in downs if body[0] <= d < body[1] and body[1] - d <= music_start + 1e-6]
            if fits:
                d = min(fits)
                segments.insert(0, (d, body[1]))
                music_start -= body[1] - d
                main_index += 1

    def covered() -> float:
        return music_start + sum(b - a for a, b in segments)

    loops_after = 0
    target_end = close_t + 2 * audio.beat_length
    if allow_loop and body_len > 1e-6:
        while covered() < target_end and loops_after < 50:
            segments.append(body)
            loops_after += 1

    video_downbeats: list[float] = []
    elapsed = 0.0
    for a, b in segments:
        for d in _downbeats_in(audio, a, b):
            video_downbeats.append(music_start + elapsed + (d - a))
        elapsed += b - a
    video_downbeats.append(music_start + elapsed)  # bar line closing the last segment
    usable = [d for d in video_downbeats if music_start + bar - 1e-6 <= d <= close_t + 1e-6]
    end_hit = max(usable) if usable else min(close_t, covered())
    fade_out = min(max(2 * audio.beat_length, 0.5), 3.0, max(duration - end_hit, 0.05))
    music_end = min(duration, end_hit + fade_out)
    if music_end - end_hit < 0.25:  # no room for a tail: fade into the final downbeat instead
        fade_out = min(audio.beat_length, end_hit - music_start)
        fade_start = end_hit - fade_out
        music_end = end_hit
    else:
        fade_start = end_hit

    remaining = music_end - music_start
    trimmed: list[tuple[float, float]] = []
    for a, b in segments:
        if remaining <= 1e-6:
            break
        length = min(b - a, remaining)
        trimmed.append((round(a, 6), round(a + length, 6)))
        remaining -= length

    landed = music_start + sum(b - a for a, b in segments[:main_index]) + (anchor - segments[main_index][0])
    fps = video.fps or 30.0
    entry_on_bar = any(abs(trimmed[0][0] - d) < 1e-4 for d in downs) if trimmed else False
    return Alignment(
        offset=round(offset, 6),
        anchor_track_time=round(anchor, 6),
        anchor_kind=kind,  # type: ignore[arg-type]
        climax=round(c, 6),
        music_start=round(music_start, 6),
        trim_start=round(trimmed[0][0] if trimmed else trim_start, 6),
        segments=trimmed,
        loops=max(0, len(trimmed) - 1),
        end_hit=round(end_hit, 6),
        fade_in=0.02 if entry_on_bar else round(fade_in, 3),
        fade_out_start=round(fade_start, 6),
        fade_out=round(fade_out, 6),
        music_end=round(music_end, 6),
        fps=fps,
        error_frames=round(abs(landed - c) * fps, 4),
    )


def video_beats(audio: AudioRhythm, alignment: Alignment) -> list[tuple[float, bool]]:
    """(video time, is downbeat) for every beat the viewer hears."""
    downs = set(round(d, 4) for d in audio.downbeats)
    out: list[tuple[float, bool]] = []
    elapsed = 0.0
    for a, b in alignment.segments:
        for bt in audio.beats:
            if a - 1e-6 <= bt < b - 1e-6:
                out.append((round(alignment.music_start + elapsed + bt - a, 4), round(bt, 4) in downs))
        elapsed += b - a
    return out


def beat_map(
    video: VideoRhythm, audio: AudioRhythm, alignment: Alignment, max_shift: float = 0.25
) -> list[BeatMapEntry]:
    """Each cut with its nearest heard beat: a checklist for the editor to snap cuts to the music."""
    beats = video_beats(audio, alignment)
    fps = video.fps or 30.0
    out: list[BeatMapEntry] = []
    if not beats:
        return out
    for cut in video.cuts:
        t, down = min(beats, key=lambda b: abs(b[0] - cut))
        delta = round(t - cut, 4)
        frames = int(round(delta * fps))
        if frames == 0:
            tip = "on the beat"
        elif abs(delta) <= max_shift:
            direction = "later" if delta > 0 else "earlier"
            tip = f"move {abs(frames)} frame{'s' if abs(frames) != 1 else ''} {direction}"
        else:
            tip = "between beats: leave it, or re-time the shot"
        out.append(BeatMapEntry(cut=cut, nearest_beat=t, delta=delta, frames=frames, on_downbeat=down,
                                suggestion=tip + (" (downbeat)" if down and frames == 0 else "")))
    return out


# ---------------------------------------------------------------- ranking


def score_track(
    track: Track,
    video: VideoRhythm,
    brief: str,
    audio: AudioRhythm | None = None,
    platform: Platform | str | None = None,
) -> TrackScore:
    problems, warnings, signoff = licence_gate(track, platform)
    alignment: Alignment | None = None
    offset = 0.0
    if audio is not None and audio.downbeats:
        try:
            alignment = align(audio, video)
            offset = alignment.offset
        except MusicError as exc:
            warnings.append(str(exc))
    bpm = audio.tempo if audio is not None else track.bpm
    t_score, t_reason = tempo_score(bpm, video.cuts_per_minute)
    e_score = energy_score(video, audio, offset)
    m_score, hits = mood_score(track, brief)
    track_len = audio.duration if audio is not None else track.duration
    d_score = duration_score(track_len, offset, video.end_card or video.duration, audio is not None)
    total = (WEIGHTS["tempo"] * t_score + WEIGHTS["energy"] * e_score + WEIGHTS["mood"] * m_score
             + WEIGHTS["duration"] * d_score)
    if signoff:
        total *= 0.85
    if any(w.startswith("Content ID") and ("registered" in w.lower() or "medium" in w.lower())
           for w in warnings):
        total *= 0.9
    reasons = [f"tempo {t_score:.2f}: {t_reason}", f"energy match {e_score:.2f}",
               f"mood {m_score:.2f}: " + (", ".join(hits) if hits else "no brief words in its tags"),
               f"duration {d_score:.2f}"]
    if alignment is not None:
        reasons.append(
            f"{alignment.anchor_kind} at {alignment.anchor_track_time:.2f} s lands on the climax at "
            f"{alignment.climax:.2f} s; music enters at {alignment.music_start:.2f} s, ends on a downbeat "
            f"at {alignment.end_hit:.2f} s" + (f", {alignment.loops} loop(s)" if alignment.loops else "")
        )
    return TrackScore(
        track=track, total=round(total, 4), tempo=round(t_score, 4), energy=e_score, mood=m_score,
        duration=d_score, problems=problems, warnings=warnings, reasons=reasons,
        needs_signoff=signoff, alignment=alignment,
    )


def choose_best(
    candidates: Sequence[tuple[Track, AudioRhythm | None]],
    video: VideoRhythm,
    brief: str,
    platform: Platform | str | None = None,
    allow_share_alike: bool = False,
    min_score: float = 0.45,
) -> MatchResult:
    """Rank candidates and explain the pick. Falls back to the original score when nothing fits."""
    scored = [score_track(t, video, brief, a, platform) for t, a in candidates]
    refused = [s for s in scored if not s.safe]
    ranked = sorted((s for s in scored if s.safe), key=lambda s: s.total, reverse=True)
    eligible = [s for s in ranked if allow_share_alike or not s.needs_signoff]
    best = eligible[0] if eligible and eligible[0].total >= min_score else None
    if best is None:
        why = "no licensed track passed the licence gate" if not ranked else (
            f"the best licensed track scored {ranked[0].total:.2f}, below {min_score:.2f}"
            if not eligible or eligible[0].total < min_score else "only CC BY-SA tracks fit"
        )
        return MatchResult(
            best=None, ranked=ranked, refused=refused, use_original_score=True,
            explanation=(f"Use the original score: {why}. postpilot music score writes one on this "
                         "video's beat grid with zero licence risk."),
        )
    lines = [f"Picked {best.track.title!r} by {best.track.artist or 'unknown'} "
             f"({best.track.licence_name}, score {best.total:.2f})."]
    lines += [f"- {r}" for r in best.reasons]
    lines += [f"- warning: {w}" for w in best.warnings]
    if best.track.attribution_required:
        lines.append(f"- credit line for the description: {best.track.credit_line()}")
    return MatchResult(best=best, ranked=ranked, refused=refused, explanation="\n".join(lines))


# ---------------------------------------------------------------- beat-synced montage


class MontageResult(BaseModel):
    path: Path
    cut_times: list[float]
    tempo: float
    audio_start: float


def montage_cut_times(beats: Sequence[float], clip_count: int, beats_per_clip: int, fps: float,
                      start_index: int = 0) -> list[float]:
    """Frame-exact cut times (relative to the first cut) every ``beats_per_clip`` beats."""
    need = start_index + clip_count * beats_per_clip
    if len(beats) <= need:
        raise MusicError(f"The track has {len(beats)} beats; {need + 1} are needed for this montage.")
    t0 = beats[start_index]
    marks = [beats[start_index + k * beats_per_clip] - t0 for k in range(clip_count + 1)]
    return [round(round(m * fps) / fps, 6) for m in marks]


def build_montage_args(
    clips: Sequence[Path], music: Path, out: Path, cut_times: Sequence[float], audio_start: float,
    width: int, height: int, fps: float, fade_out: float = 0.5,
) -> list[str]:
    """ffmpeg argv: trim each clip to its beat slot, conform, concatenate, lay the music."""
    from postpilot.vfx.effects import ffmpeg_bin

    total = cut_times[-1]
    args = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error"]
    for c in clips:
        args += ["-i", str(c)]
    args += ["-i", str(music)]
    parts = []
    labels = []
    for i, _ in enumerate(clips):
        dur = cut_times[i + 1] - cut_times[i]
        parts.append(
            f"[{i}:v]fps={fps:.6g},scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
            f"tpad=stop_mode=clone:stop_duration={dur:.6f},trim=duration={dur:.6f},"
            f"setpts=PTS-STARTPTS[v{i}]"
        )
        labels.append(f"[v{i}]")
    parts.append(f"{''.join(labels)}concat=n={len(clips)}:v=1:a=0[vout]")
    fade = min(fade_out, total / 4)
    parts.append(
        f"[{len(clips)}:a]atrim=start={audio_start:.6f}:duration={total:.6f},asetpts=PTS-STARTPTS,"
        f"afade=t=out:st={max(0.0, total - fade):.6f}:d={fade:.6f},aresample=48000[aout]"
    )
    args += ["-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]"]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
    args += ["-c:a", "aac", "-b:a", "192k", "-t", f"{total:.6f}", "-movflags", "+faststart", str(out)]
    return args


def beat_sync_montage(
    clips: Sequence[Path | str],
    track: Path | str | Track,
    out_path: Path | str,
    beats_per_clip: int = 2,
    fps: float | None = None,
    size: tuple[int, int] | None = None,
    start_on_downbeat: bool = True,
    audio: AudioRhythm | None = None,
    timeout: float | None = DEFAULT_TIMEOUT_S,
) -> MontageResult:
    """Cut a list of clips on the beats of ``track`` (one clip every ``beats_per_clip`` beats)."""
    from postpilot.music.analyze_audio import analyze_audio
    from postpilot.vfx.effects import checked_input, checked_output, probe_clip, run_ffmpeg

    if not clips:
        raise MusicError("Give at least one clip.")
    if beats_per_clip < 1:
        raise MusicError("beats_per_clip must be 1 or more")
    paths = [checked_input(c) for c in clips]
    music_src = track.local_path if isinstance(track, Track) else track
    if music_src is None:
        raise MusicError("The track has no local file; download or import it first.")
    music = checked_input(music_src)
    out = checked_output(out_path)
    if out in (*paths, music):
        raise MusicError("Output must differ from the inputs")
    first = probe_clip(paths[0])
    rate = float(fps or first.fps or 30.0)
    width, height = size or (first.width - first.width % 2, first.height - first.height % 2)
    rhythm = audio or analyze_audio(music)
    start_index = 0
    if start_on_downbeat and rhythm.downbeats:
        first_down = rhythm.downbeats[0]
        start_index = min(range(len(rhythm.beats)), key=lambda i: abs(rhythm.beats[i] - first_down))
    cuts = montage_cut_times(rhythm.beats, len(paths), beats_per_clip, rate, start_index)
    audio_start = rhythm.beats[start_index]
    run_ffmpeg(build_montage_args(paths, music, out, cuts, audio_start, width, height, rate), timeout)
    return MontageResult(path=out, cut_times=cuts, tempo=rhythm.tempo, audio_start=audio_start)


def analyse_candidates(tracks: Sequence[Track], timeout: float | None = DEFAULT_TIMEOUT_S
                       ) -> list[tuple[Track, AudioRhythm | None]]:
    """Analyse every candidate that has a local file; others are scored from metadata only."""
    from postpilot.music.analyze_audio import analyze_audio

    out: list[tuple[Track, AudioRhythm | None]] = []
    for t in tracks:
        rhythm: AudioRhythm | None = None
        if t.local_path is not None and Path(t.local_path).is_file():
            try:
                rhythm = analyze_audio(t.local_path, timeout=timeout)
            except (MusicError, PermissionError, FileNotFoundError):
                rhythm = None
        out.append((t, rhythm))
    return out


def to_dict(model: Any) -> Any:
    return model.model_dump(mode="json") if hasattr(model, "model_dump") else model
