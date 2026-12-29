"""The music workflow the CLI and the MCP tools share: search, fetch, match, score, mix, credit.

Search results are cached in ``POSTPILOT_HOME/music/last_search.json`` so a track can be fetched
by id afterwards. Fetching downloads into ``<media output folder>/music`` and writes the rights
ledger record; from then on the track lives in the music library like an imported one.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from postpilot.models import Platform
from postpilot.music._ff import MusicError
from postpilot.music.analyze_audio import AudioRhythm, analyze_audio
from postpilot.music.analyze_video import VideoRhythm, analyze_video
from postpilot.music.match import (
    Alignment,
    MatchResult,
    align,
    analyse_candidates,
    beat_map,
    choose_best,
    mood_score,
)
from postpilot.music.mix import MixResult, mix_music
from postpilot.music.sources import (
    MusicLibrary,
    MusicSourceError,
    OpenverseClient,
    Track,
    download_track,
)


def _cache_path() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home() / "music" / "last_search.json"


def _save_cache(tracks: Sequence[Track]) -> None:
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([t.model_dump(mode="json") for t in tracks], indent=2), encoding="utf-8")


def cached_track(track_id: str) -> Track:
    path = _cache_path()
    if path.is_file():
        for raw in json.loads(path.read_text(encoding="utf-8") or "[]"):
            if raw.get("id") == track_id:
                return Track.model_validate(raw)
    raise MusicSourceError(f"{track_id!r} is not in the last search results; search again first.")


def search(
    brief: str,
    query: str | None = None,
    length: str | None = None,
    include_openverse: bool = True,
    include_library: bool = True,
    limit: int = 10,
    client: OpenverseClient | None = None,
) -> dict[str, Any]:
    """Library tracks ranked by mood, plus one page of Openverse results (licence-filtered)."""
    out: dict[str, Any] = {"library": [], "openverse": [], "notes": []}
    if include_library:
        lib = MusicLibrary().tracks()
        ranked = sorted(lib, key=lambda t: mood_score(t, brief)[0], reverse=True)
        out["library"] = ranked[:limit]
    if include_openverse:
        try:
            found = (client or OpenverseClient()).search_audio(
                query or brief.replace(",", " "), length=length, page_size=min(limit, 20)
            )
        except MusicSourceError as exc:
            out["notes"].append(str(exc))
            found = []
        found.sort(key=lambda t: mood_score(t, brief)[0], reverse=True)
        out["openverse"] = found[:limit]
        _save_cache(found)
    if not out["library"] and not out["openverse"]:
        out["notes"].append("Nothing licensed fits yet: the original score is always available.")
    return out


def fetch(track_id: str, folder: Path | str | None = None) -> Track:
    """Download a track from the last search and record its licence in the ledger."""
    from postpilot.config import get_settings

    library = MusicLibrary()
    try:
        existing = library.get(track_id)
    except MusicSourceError:
        existing = None
    if existing is not None and existing.local_path and Path(existing.local_path).is_file():
        return existing
    track = cached_track(track_id)
    dest = Path(folder) if folder else get_settings().media_output_dir / "music"
    path = download_track(track, dest)
    return library.add_openverse(track, path)


def library_track(track_id: str) -> Track:
    return MusicLibrary().get(track_id)


def match_video(
    video: Path | str,
    brief: str,
    platform: Platform | str | None = "youtube",
    track_ids: Sequence[str] | None = None,
    allow_share_alike: bool = False,
    climax: float | None = None,
    end_card: float | None = None,
) -> tuple[VideoRhythm, MatchResult, list[Any]]:
    """Rank library tracks (or the given ids) against a video; returns rhythm, result, beat map."""
    rhythm = analyze_video(video, climax=climax, end_card=end_card)
    library = MusicLibrary()
    tracks = [library.get(t) for t in track_ids] if track_ids else library.tracks()
    tracks = [t for t in tracks if t.origin != "score"]
    candidates = analyse_candidates(tracks)
    result = choose_best(candidates, rhythm, brief, platform, allow_share_alike)
    bmap: list[Any] = []
    if result.best is not None and result.best.alignment is not None:
        audio = dict((t.id, a) for t, a in candidates)[result.best.track.id]
        if audio is not None:
            bmap = beat_map(rhythm, audio, result.best.alignment)
    return rhythm, result, bmap


def mix_track(
    video: Path | str,
    out: Path | str,
    track: Track | None = None,
    music_path: Path | str | None = None,
    do_align: bool = True,
    duck_db: float = -12.0,
    music_gain_db: float = -4.0,
    climax: float | None = None,
    end_card: float | None = None,
) -> tuple[MixResult, VideoRhythm, AudioRhythm | None]:
    """Analyse, align and mix one track under a video."""
    if track is None and music_path is None:
        raise MusicError("Give a library track id or a music file.")
    source = Path(track.local_path) if track is not None and track.local_path else music_path
    if source is None:
        raise MusicError("The track has no local file; fetch or import it first.")
    rhythm = analyze_video(video, climax=climax, end_card=end_card)
    audio: AudioRhythm | None = None
    alignment: Alignment | None = None
    if do_align:
        audio = analyze_audio(source)
        try:
            alignment = align(audio, rhythm)
        except MusicError:
            alignment = None
    result = mix_music(video, source, out, alignment=alignment, speech_regions=rhythm.speech_regions,
                       duck_db=duck_db, music_gain_db=music_gain_db)
    return result, rhythm, audio


def credit(track_id: str, platform: Platform | str = "youtube") -> dict[str, Any]:
    """Credit line and rights id to pass to queue_submit (text and rights_ids)."""
    track = library_track(track_id)
    plat = Platform(platform)
    needs = track.attribution_required or track.licence in ("by", "by-sa")
    return {
        "track_id": track.id,
        "rights_id": track.rights_id,
        "credit_required": needs,
        "credit_line": track.credit_line(short=plat == Platform.X) if needs else "",
        "licence": track.licence_name,
        "content_id_risk": track.content_id_risk,
    }
