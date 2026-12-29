"""Lay music under a video: aligned, ducked under speech, faded, and levelled to -14 LUFS.

* The music follows an :class:`~postpilot.music.match.Alignment` (bar-line entry, loops on bar
  lines, final downbeat and fade) or simply starts at 0 with a fade-in.
* Ducking: during each speech region the music drops by ``duck_db`` (12 dB by default) with
  0.25 s ramps, through a ``volume`` expression evaluated per frame. If speech regions are not
  known but the video has audio, a ``sidechaincompress`` keyed by the original sound is used.
* Loudness: -14 LUFS integrated, the level YouTube, Instagram and Facebook normalise to. The
  first pass measures the finished mix with ``loudnorm``; the second applies the exact gain with
  ``volume`` and catches peaks with a look-ahead ``alimiter`` (ceiling -2 dBFS, delay compensated
  so beats stay where they were). A plain gain keeps the music's dynamics, unlike loudnorm's
  dynamic mode, which it falls into whenever the mix's loudness range is wide. Without a first
  pass (``two_pass=False``), single-pass dynamic ``loudnorm`` is used.
* The video stream is copied untouched (``-c:v copy``); only if the container refuses is it
  re-encoded with x264 CRF 18.

:func:`attach_music` writes the credit line (for CC BY and CC BY-SA, or any track that needs
it) into a draft's description and adds the track's rights ledger id to ``rights_ids``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, Field

from postpilot.models import Platform, PostDraft
from postpilot.music._ff import DEFAULT_TIMEOUT_S, MusicError, capture, merge_regions
from postpilot.music.match import Alignment
from postpilot.music.sources import ATTRIBUTION_LICENCES, Track

TARGET_LUFS = -14.0
TARGET_TP = -1.5
TARGET_LRA = 11.0
LIMIT_DBFS = -2.0
DUCK_RAMP_S = 0.25
MAX_DUCK_REGIONS = 80
SHORT_CREDIT_PLATFORMS = frozenset({Platform.X})
_LOUDNORM_JSON = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)


class MixResult(BaseModel):
    path: Path
    duck_mode: str  # regions, sidechain or none
    ducked_regions: list[tuple[float, float]] = Field(default_factory=list)
    target_lufs: float = TARGET_LUFS
    measured_lufs: float | None = None
    video_copied: bool = True
    alignment: Alignment | None = None


# ---------------------------------------------------------------- filter pieces


def _num(value: float) -> str:
    return f"{float(value):.4f}".rstrip("0").rstrip(".") or "0"


def duck_expression(regions: Sequence[tuple[float, float]], duck_db: float = -12.0,
                    ramp: float = DUCK_RAMP_S) -> str:
    """``volume`` expression: 1 outside speech, ``duck_db`` inside, linear ramps at the edges."""
    merged = merge_regions(regions, gap=2 * ramp)[:MAX_DUCK_REGIONS]
    if not merged:
        return "1"
    floor = 10 ** (min(duck_db, 0.0) / 20.0)
    terms = [
        f"clip(min((t-{_num(a - ramp)})/{_num(ramp)},({_num(b + ramp)}-t)/{_num(ramp)}),0,1)"
        for a, b in merged
    ]
    depth = terms[0]
    for term in terms[1:]:
        depth = f"max({depth},{term})"
    return f"1-{_num(1 - floor)}*{depth}"


def music_chain(
    music_label: str,
    duration: float,
    alignment: Alignment | None,
    music_gain_db: float,
    fade_in: float = 0.5,
    fade_out: float = 1.5,
) -> tuple[list[str], str]:
    """Graph parts that turn the raw music input into a timed bed labelled ``[mus]``."""
    parts: list[str] = []
    if alignment is not None and alignment.segments:
        segs = alignment.segments
        if len(segs) == 1:
            a, b = segs[0]
            parts.append(f"{music_label}atrim=start={_num(a)}:end={_num(b)},asetpts=PTS-STARTPTS[mcat]")
        else:
            outs = "".join(f"[ms{i}]" for i in range(len(segs)))
            parts.append(f"{music_label}asplit={len(segs)}{outs}")
            for i, (a, b) in enumerate(segs):
                parts.append(f"[ms{i}]atrim=start={_num(a)}:end={_num(b)},asetpts=PTS-STARTPTS[mt{i}]")
            joined = "".join(f"[mt{i}]" for i in range(len(segs)))
            parts.append(f"{joined}concat=n={len(segs)}:v=0:a=1[mcat]")
        start = alignment.music_start
        local_fade_start = max(0.0, alignment.fade_out_start - start)
        chain = [
            f"afade=t=in:st=0:d={_num(max(alignment.fade_in, 0.01))}",
            f"afade=t=out:st={_num(local_fade_start)}:d={_num(max(alignment.fade_out, 0.01))}",
        ]
        if start > 0:
            chain.append(f"adelay={int(round(start * 1000))}:all=1")
    else:
        parts.append(f"{music_label}atrim=start=0:duration={_num(duration)},asetpts=PTS-STARTPTS[mcat]")
        out_at = max(0.0, duration - fade_out)
        chain = [f"afade=t=in:st=0:d={_num(fade_in)}", f"afade=t=out:st={_num(out_at)}:d={_num(fade_out)}"]
    chain += ["aresample=48000", "aformat=channel_layouts=stereo", f"volume={_num(music_gain_db)}dB"]
    parts.append(f"[mcat]{','.join(chain)}[mus]")
    return parts, "[mus]"


def build_filtergraph(
    duration: float,
    has_audio: bool,
    alignment: Alignment | None = None,
    speech_regions: Sequence[tuple[float, float]] | None = None,
    duck: str = "auto",
    duck_db: float = -12.0,
    music_gain_db: float = -4.0,
    bed_gain_db: float = 0.0,
    loudnorm: str | None = None,
) -> tuple[str, str]:
    """(filtergraph, duck mode used). Input 0 is the video, input 1 the music."""
    parts, mus = music_chain("[1:a]", duration, alignment, music_gain_db)
    regions = list(speech_regions or [])
    mode = "none"
    if duck != "none":
        if regions:
            mode = "regions"
        elif has_audio and duck in ("auto", "sidechain"):
            mode = "sidechain"
    if mode == "regions":
        parts.append(f"{mus}volume='{duck_expression(regions, duck_db)}':eval=frame[mducked]")
        mus = "[mducked]"
    tail = loudnorm or f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA={TARGET_LRA}"
    if has_audio:
        parts.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,volume={_num(bed_gain_db)}dB[bed]")
        if mode == "sidechain":
            ratio = max(2.0, min(20.0, abs(duck_db)))
            parts.append("[bed]asplit=2[bedmix][bedkey]")
            parts.append("[bedkey]highpass=f=200,lowpass=f=3500[key]")
            parts.append(f"{mus}[key]sidechaincompress=threshold=0.02:ratio={_num(ratio)}:attack=20:"
                         f"release=400[mducked]")
            mus, bed = "[mducked]", "[bedmix]"
        else:
            bed = "[bed]"
        parts.append(f"{bed}{mus}amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                     f"{tail},aresample=48000[aout]")
    else:
        parts.append(f"{mus}apad,atrim=0:{_num(duration)},{tail},aresample=48000[aout]")
    return ";".join(parts), mode


def build_mix_args(
    video: Path, music: Path, out: Path, graph: str, duration: float, copy_video: bool = True
) -> list[str]:
    from postpilot.vfx.effects import ffmpeg_bin

    args = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-i", str(music)]
    args += ["-filter_complex", graph, "-map", "0:v:0", "-map", "[aout]"]
    if copy_video:
        args += ["-c:v", "copy"]
    else:
        args += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
    args += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", _num(duration)]
    args += ["-movflags", "+faststart", str(out)]
    return args


def build_measure_args(video: Path, music: Path, graph: str, duration: float) -> list[str]:
    from postpilot.vfx.effects import ffmpeg_bin

    args = [ffmpeg_bin(), "-hide_banner", "-nostats", "-loglevel", "info", "-i", str(video), "-i", str(music)]
    args += ["-filter_complex", graph, "-map", "[aout]", "-t", _num(duration), "-f", "null", "-"]
    return args


def _measured_loudnorm(stderr: str) -> dict[str, float] | None:
    found = list(_LOUDNORM_JSON.finditer(stderr))
    if not found:
        return None
    match = found[-1]
    try:
        raw = json.loads(match.group(0))
        values = {k: float(raw[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh",
                                              "target_offset")}
    except (KeyError, ValueError):
        return None
    if any(v != v or v in (float("inf"), float("-inf")) for v in values.values()):
        return None
    return values


def second_pass_gain(measured: dict[str, float]) -> str:
    """Exact gain to the target plus a delay-compensated peak limiter."""
    gain = max(-30.0, min(30.0, TARGET_LUFS - measured["input_i"]))
    limit = 10 ** (LIMIT_DBFS / 20.0)
    return f"volume={_num(gain)}dB,alimiter=limit={limit:.4f}:attack=5:release=60:level=0:latency=1"


# ---------------------------------------------------------------- entry points


def mix_music(
    video: Path | str,
    music: Path | str,
    out: Path | str,
    alignment: Alignment | None = None,
    speech_regions: Sequence[tuple[float, float]] | None = None,
    detect_speech: bool = True,
    duck: str = "auto",
    duck_db: float = -12.0,
    music_gain_db: float = -4.0,
    bed_gain_db: float = 0.0,
    two_pass: bool = True,
    timeout: float | None = DEFAULT_TIMEOUT_S,
) -> MixResult:
    """Mix ``music`` under ``video`` into ``out`` (all paths inside allowed media folders)."""
    from postpilot.music.analyze_video import detect_speech as find_speech
    from postpilot.vfx.effects import VfxError, checked_input, checked_output, probe_clip, run_ffmpeg

    if duck not in ("auto", "regions", "sidechain", "none"):
        raise MusicError("duck must be auto, regions, sidechain or none")
    v, m, o = checked_input(video), checked_input(music), checked_output(out)
    if o in (v, m):
        raise MusicError("Output must differ from the inputs")
    info = probe_clip(v)
    duration = info.duration
    regions = list(speech_regions) if speech_regions is not None else []
    if speech_regions is None and detect_speech and info.has_audio and duck in ("auto", "regions"):
        regions = find_speech(v, duration, timeout=timeout)
    tail = None
    if two_pass:
        graph, _ = build_filtergraph(duration, info.has_audio, alignment, regions, duck, duck_db,
                                     music_gain_db, bed_gain_db,
                                     loudnorm=f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA={TARGET_LRA}"
                                              ":print_format=json")
        _, err = capture(build_measure_args(v, m, graph, duration), timeout)
        measured = _measured_loudnorm(err)
        if measured is not None:
            tail = second_pass_gain(measured)
    graph, mode = build_filtergraph(duration, info.has_audio, alignment, regions, duck, duck_db,
                                    music_gain_db, bed_gain_db, loudnorm=tail)
    copied = True
    try:
        run_ffmpeg(build_mix_args(v, m, o, graph, duration, copy_video=True), timeout)
    except VfxError:
        copied = False
        run_ffmpeg(build_mix_args(v, m, o, graph, duration, copy_video=False), timeout)
    measured_out: float | None = None
    try:
        from postpilot.media.probe import measure_loudness

        measured_out = round(measure_loudness(o)["input_i"], 2)
    except Exception:  # measurement is informational; the mix itself succeeded
        measured_out = None
    return MixResult(path=o, duck_mode=mode, ducked_regions=merge_regions(regions, 2 * DUCK_RAMP_S),
                     measured_lufs=measured_out, video_copied=copied, alignment=alignment)


def attach_music(draft: PostDraft, track: Track, rights_id: str | None = None,
                 credit_always: bool = False) -> PostDraft:
    """Credit the track in the description (when its licence needs it) and list its rights id.

    Call before ``queue.submit`` (it changes the fingerprint). Refuses tracks without a rights
    ledger record, because the publish gate would refuse the post anyway.
    """
    rid = rights_id or track.rights_id
    if not rid:
        raise MusicError(f"{track.title!r} has no rights ledger record; import or record it first.")
    if rid not in draft.rights_ids:
        draft.rights_ids = [*draft.rights_ids, rid]
    needs_credit = track.attribution_required or track.licence in ATTRIBUTION_LICENCES
    if needs_credit or credit_always:
        credit = track.credit_line(short=draft.platform in SHORT_CREDIT_PLATFORMS)
        if credit not in draft.text:
            draft.text = f"{draft.text.rstrip()}\n\n{credit}" if draft.text.strip() else credit
    draft.extra = {
        **draft.extra,
        "music": {"track_id": track.id, "title": track.title, "licence": track.licence_name,
                  "source": track.source},
    }
    if track.content_id_risk.lower().startswith(("registered", "medium")):
        step = ("Music may get a Content ID claim: if one appears, dispute it in YouTube Studio > "
                "Content > Copyright with the licence record " + rid + ".")
        if step not in draft.manual_steps:
            draft.manual_steps = [*draft.manual_steps, step]
    return draft
