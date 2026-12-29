"""MCP tools for music. Wire into the server with ``register(server)`` after the core tools.

Every path is checked against the allowed media folders. Nothing here publishes: a post that
uses a track gets the track's ``rights_id`` (and credit line, when needed) through
``music_credit``, then goes through ``queue_submit`` and the human approval gate as usual.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from postpilot import config
from postpilot.errors import ToolFailure


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    from postpilot import queue as q

    try:
        return fn(*args, **kwargs)
    except ToolFailure:
        raise
    except (config.PathNotAllowedError, FileNotFoundError) as exc:
        raise ToolFailure(str(exc)) from exc
    except ImportError as exc:
        raise ToolFailure(
            f"This needs an optional package: pip install 'postpilot360[music]' ({exc.name or exc})."
        ) from exc
    except Exception as exc:
        raise ToolFailure(q.scrub(f"{type(exc).__name__}: {exc}", 600)) from exc


def _media(path: str) -> Path:
    try:
        return config.assert_allowed(path, config.get_settings())
    except (config.PathNotAllowedError, FileNotFoundError) as exc:
        raise ToolFailure(str(exc)) from exc


def _out(path: str) -> Path:
    try:
        out = config.assert_allowed(path, config.get_settings(), must_exist=False)
    except config.PathNotAllowedError as exc:
        raise ToolFailure(str(exc)) from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def _json(value: Any) -> Any:
    from postpilot.cli import to_jsonable

    return to_jsonable(value)


def _short_track(t: Any) -> dict[str, Any]:
    return {
        "id": t.id, "title": t.title, "artist": t.artist, "source": t.source, "licence": t.licence_name,
        "licence_url": t.licence_url, "page": t.url, "duration_s": t.duration, "tags": t.tags[:12],
        "attribution_required": t.attribution_required, "content_id_risk": t.content_id_risk,
        "rights_id": t.rights_id, "local_path": str(t.local_path) if t.local_path else None,
    }


# ---------------------------------------------------------------- tools


def music_search(
    brief: str,
    query: str | None = None,
    length: str | None = None,
    include_openverse: bool = True,
    limit: int = 10,
) -> dict[str, Any]:
    """Find rights-safe background music for a brief such as "premium, cinematic, tech, uplifting".
    Returns the user's licensed library (ranked by mood) and one page of Openverse results, which
    are filtered to CC0, Public Domain Mark, CC BY and CC BY-SA (NC and ND are refused). length:
    shortest, short, medium or long. Each track shows its licence, credit needs and Content ID risk.
    Fetch an Openverse track with music_fetch before using it."""
    from postpilot.music.workflow import search

    found = _call(search, brief, query=query, length=length, include_openverse=include_openverse,
                  limit=max(1, min(limit, 20)))
    return {
        "library": [_short_track(t) for t in found["library"]],
        "openverse": [_short_track(t) for t in found["openverse"]],
        "notes": found["notes"],
    }


def music_fetch(track_id: str, folder: str | None = None) -> dict[str, Any]:
    """Download an Openverse track from the last music_search into the media folder (size-capped)
    and record its licence in the rights ledger. Returns the local path, rights_id and credit line."""
    from postpilot.music.workflow import fetch

    track = _call(fetch, track_id, _out(str(Path(folder) / ".keep")).parent if folder else None)
    out = _short_track(track)
    out["credit_line"] = track.credit_line() if track.attribution_required else ""
    if track.licence == "by-sa":
        out["warning"] = "CC BY-SA: a video using this track must itself be shared under CC BY-SA."
    return out


def music_import(folder: str) -> dict[str, Any]:
    """Import licensed tracks (YouTube Audio Library, Pixabay Music, paid libraries) from a folder
    inside the allowed media folders. Each audio file needs a sidecar <name>.licence.toml with
    title, source, licence, commercial_use, attribution and platforms; each import becomes a music
    record in the rights ledger. Files without a sidecar or with a non-commercial licence are skipped."""
    from postpilot.music.sources import MusicLibrary

    report = _call(MusicLibrary().import_folder, folder)
    return {"imported": [_short_track(t) for t in report.imported],
            "skipped": [{"file": f, "reason": r} for f, r in report.skipped]}


def music_library() -> dict[str, Any]:
    """List the licensed tracks in the user's music library with licence and rights ids."""
    from postpilot.music.sources import MusicLibrary

    return {"tracks": [_short_track(t) for t in _call(MusicLibrary().tracks)]}


def music_analyze_video(video_path: str, scene_threshold: float = 0.3, climax: float | None = None,
                        end_card: float | None = None) -> dict[str, Any]:
    """Read an edit's rhythm: cut times, cuts per minute, average shot length, motion energy and
    brightness per 0.5 s, the climax (energy peak plus cut cluster, snapped to a cut), the end card
    start, and speech regions where music should duck."""
    from postpilot.music.analyze_video import analyze_video

    r = _call(analyze_video, _media(video_path), scene_threshold=scene_threshold, climax=climax,
              end_card=end_card)
    data = _json(r)
    data["pacing"] = r.pacing_label()
    return data


def music_analyze_audio(audio_path: str, backend: str = "auto") -> dict[str, Any]:
    """Read a track's rhythm: tempo (BPM), beat and downbeat (bar) times, energy, peaks and drops.
    backend: auto (librosa if installed, else numpy), librosa or numpy."""
    from postpilot.music.analyze_audio import analyze_audio

    r = _call(analyze_audio, _media(audio_path), backend=backend)
    data = _json(r)
    data.pop("onset_curve", None)
    return data


def music_match(
    video_path: str,
    brief: str,
    platform: str = "youtube",
    track_ids: list[str] | None = None,
    allow_share_alike: bool = False,
    climax: float | None = None,
    end_card: float | None = None,
) -> dict[str, Any]:
    """Score library tracks against an edit and a brief (tempo vs pacing, energy curve, mood tags,
    duration, licence gate), pick the best and explain why, with the alignment that puts a drop or
    strong downbeat on the climax and a beat map of every cut against the music. If nothing
    licensed fits, it says so: use music_score for an original, rights-clean score."""
    from postpilot.music.workflow import match_video

    rhythm, result, bmap = _call(match_video, _media(video_path), brief, platform, track_ids,
                                 allow_share_alike, climax, end_card)
    return {
        "explanation": result.explanation,
        "use_original_score": result.use_original_score,
        "best": _json(result.best) if result.best else None,
        "ranked": [{"track": _short_track(s.track), "total": s.total, "warnings": s.warnings}
                   for s in result.ranked],
        "refused": [{"track": _short_track(s.track), "problems": s.problems} for s in result.refused],
        "beat_map": _json(bmap),
        "video": {"duration": rhythm.duration, "cuts": rhythm.cuts, "climax": rhythm.climax,
                  "end_card": rhythm.end_card, "cuts_per_minute": rhythm.cuts_per_minute},
    }


def music_score(
    video_path: str | None = None,
    duration_s: float | None = None,
    brief: str = "cinematic",
    bpm: float | None = None,
    key: str = "D",
    mode: str | None = None,
    climax: float | None = None,
    close: float | None = None,
    *,
    out_path: str,
) -> dict[str, Any]:
    """Write an original background score (WAV) generated by PostPilot: pad chords, a pulse at a
    tempo that suits the pacing, a riser into the climax, an impact on it, accents on the cuts and
    a chime at the close. No licence, no attribution and no Content ID risk. Give video_path to fit
    the edit, or duration_s. The rights record id is returned for the post's rights_ids."""
    from postpilot.music.analyze_video import analyze_video
    from postpilot.music.score import generate_score, mood_from_brief, score_for_video

    out = _out(out_path)
    if video_path:
        rhythm = _call(analyze_video, _media(video_path), climax=climax, end_card=close)
        res = _call(score_for_video, out, rhythm, brief=brief, key=key, bpm=bpm)
    elif duration_s:
        res = _call(generate_score, out, duration_s, bpm=bpm, key=key, mode=mode,
                    mood=mood_from_brief(brief), climax=climax, close=close)
    else:
        raise ToolFailure("Give video_path or duration_s.")
    return {"path": str(res.path), "bpm": res.bpm, "key": res.key, "mode": res.mode, "mood": res.mood,
            "downbeats": res.downbeats[:64], "rights_id": res.track.rights_id, "track_id": res.track.id}


def music_mix(
    video_path: str,
    track_id: str | None = None,
    music_path: str | None = None,
    align: bool = True,
    duck_db: float = -12.0,
    music_gain_db: float = -4.0,
    climax: float | None = None,
    end_card: float | None = None,
    *,
    out_path: str,
) -> dict[str, Any]:
    """Lay music under a video: a drop or downbeat on the climax, bar-line entry and loops, a final
    downbeat at or before the end card with a fade, ducking under speech, loudness -14 LUFS, video
    stream copied. Use a library track_id (preferred: it carries the rights record) or music_path."""
    from postpilot.music.workflow import library_track, mix_track

    track = _call(library_track, track_id) if track_id else None
    res, _, _ = _call(mix_track, _media(video_path), _out(out_path), track=track,
                      music_path=_media(music_path) if music_path else None, do_align=align,
                      duck_db=duck_db, music_gain_db=music_gain_db, climax=climax, end_card=end_card)
    out = _json(res)
    if track is not None:
        out["rights_id"] = track.rights_id
        out["note"] = "Pass rights_id in queue_submit's rights_ids; use music_credit for the credit line."
    return out


def music_credit(track_id: str, platform: str = "youtube") -> dict[str, Any]:
    """Credit line (for CC BY / BY-SA or any track that needs one) and the rights_id to include when
    calling queue_submit for a post that uses this library track."""
    from postpilot.music.workflow import credit

    return _call(credit, track_id, platform)


def music_montage(
    clip_paths: list[str], music_path: str, beats_per_clip: int = 2, *, out_path: str
) -> dict[str, Any]:
    """Cut a list of clips on the beat of a music file (one clip every beats_per_clip beats, starting
    on a downbeat) and lay the music under it. Returns the cut times."""
    from postpilot.music.match import beat_sync_montage

    if not clip_paths:
        raise ToolFailure("Give at least one clip.")
    res = _call(beat_sync_montage, [_media(c) for c in clip_paths], _media(music_path), _out(out_path),
                beats_per_clip=max(1, min(beats_per_clip, 16)))
    return _json(res)


TOOLS = [
    music_search,
    music_fetch,
    music_import,
    music_library,
    music_analyze_video,
    music_analyze_audio,
    music_match,
    music_score,
    music_mix,
    music_credit,
    music_montage,
]
READ_ONLY = {"music_search", "music_library", "music_analyze_video", "music_analyze_audio", "music_match",
             "music_credit"}
OPEN_WORLD = {"music_search", "music_fetch"}


def _annotations(name: str) -> Any:
    try:
        from mcp.types import ToolAnnotations
    except ImportError:  # pragma: no cover
        return None
    return ToolAnnotations.model_validate(
        {
            "title": name.replace("_", " "),
            "readOnlyHint": name in READ_ONLY,
            "destructiveHint": False,
            "openWorldHint": name in OPEN_WORLD,
        }
    )


def register(server: Any) -> None:
    """Register every music tool on a FastMCP / MCPServer instance."""
    from postpilot.mcp_server import register_tools

    register_tools(server, TOOLS, _annotations)
