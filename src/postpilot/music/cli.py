"""``postpilot music``: find rights-safe music, fit it to the edit, write an original score, mix.

Wire into the main app with :func:`register` (``register(app)`` adds the ``music`` group).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer
from rich.table import Table

from postpilot import config
from postpilot.cli import _fail, _print_json, _settings, console

music_app = typer.Typer(
    help="Rights-safe background music: search, licence import, beat matching, original score, mix.",
    no_args_is_help=True,
)

JsonOpt = Annotated[bool, typer.Option("--json", help="Print JSON instead of a table.")]


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    from postpilot import queue as q

    try:
        return fn(*args, **kwargs)
    except typer.Exit:
        raise
    except (config.PathNotAllowedError, FileNotFoundError) as exc:
        _fail(f"{exc}\nAdd the folder to allowed_media_dirs in {config.config_path()} if it should be used.")
    except ImportError as exc:
        _fail(f"This needs an optional package: pip install 'postpilot360[music]' ({exc.name or exc}).")
    except Exception as exc:
        _fail(q.scrub(f"{type(exc).__name__}: {exc}", 600))


def _out(path: Path) -> Path:
    try:
        out = config.assert_allowed(path, _settings(), must_exist=False)
    except config.PathNotAllowedError as exc:
        _fail(f"{exc}\nWrite outputs inside an allowed media folder.")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def _track_table(title: str, tracks: list[Any]) -> Table:
    table = Table(title=title)
    for col in ("id", "title", "artist", "licence", "length", "Content ID"):
        table.add_column(col, overflow="fold")
    for t in tracks:
        length = f"{t.duration:.0f} s" if t.duration else "-"
        table.add_row(t.id, t.title, t.artist or "-", t.licence_name, length, t.content_id_risk.split(":")[0])
    return table


@music_app.command("search")
def search_cmd(
    brief: Annotated[str, typer.Argument(help='Mood words, e.g. "premium, cinematic, tech, uplifting".')],
    query: Annotated[str | None, typer.Option(help="Openverse search words (default: the brief).")] = None,
    length: Annotated[str | None, typer.Option(help="shortest, short, medium or long")] = None,
    openverse: Annotated[bool, typer.Option("--openverse/--no-openverse")] = True,
    limit: Annotated[int, typer.Option(min=1, max=20)] = 10,
    as_json: JsonOpt = False,
) -> None:
    """Search your licensed library and Openverse (CC0, PDM, CC BY, CC BY-SA only)."""
    from postpilot.music.workflow import search

    found = _run(search, brief, query=query, length=length, include_openverse=openverse, limit=limit)
    if as_json:
        _print_json(found)
        return
    if found["library"]:
        console.print(_track_table("Your library", found["library"]))
    if found["openverse"]:
        console.print(_track_table("Openverse", found["openverse"]))
        console.print("Fetch one with: postpilot music fetch <id>")
    for note in found["notes"]:
        console.print(note, style="yellow")


@music_app.command("fetch")
def fetch_cmd(
    track_id: str, folder: Annotated[Path | None, typer.Option(help="Download folder.")] = None
) -> None:
    """Download a track from the last search and record its licence in the rights ledger."""
    from postpilot.music.workflow import fetch

    track = _run(fetch, track_id, _out(folder / "x").parent if folder else None)
    console.print(f"Saved {track.local_path}", markup=False)
    console.print(f"Rights record: {track.rights_id} ({track.licence_name})", markup=False)
    if track.attribution_required:
        console.print(f"Credit line: {track.credit_line()}", markup=False)
    if track.licence == "by-sa":
        console.print("CC BY-SA: the video using this track must be CC BY-SA too.", style="yellow")


@music_app.command("import")
def import_cmd(folder: Path, as_json: JsonOpt = False) -> None:
    """Import licensed tracks that have a <name>.licence.toml sidecar (Pixabay, YouTube Audio Library...)."""
    from postpilot.music.sources import MusicLibrary

    report = _run(MusicLibrary().import_folder, folder)
    if as_json:
        _print_json(report)
        return
    for t in report.imported:
        console.print(f"Imported {t.title} -> {t.id}, rights record {t.rights_id}", markup=False)
    for path, reason in report.skipped:
        console.print(f"Skipped {Path(path).name}: {reason}", style="yellow")
    if not report.imported and not report.skipped:
        console.print("No tracks with licence sidecars found. 'postpilot music sidecar' prints a template.")


@music_app.command("sidecar")
def sidecar_cmd() -> None:
    """Print a licence sidecar template to save next to a track."""
    from postpilot.music.sources import SIDECAR_EXAMPLE

    console.print(SIDECAR_EXAMPLE, markup=False)


@music_app.command("register")
def register_cmd(
    audio: Path,
    licence: Annotated[str, typer.Option(help='e.g. "Pixabay Content License" or "YouTube Audio Library".')],
    source: Annotated[str, typer.Option(help="pixabay, youtube_audio_library, own, artlist, other")],
    title: Annotated[str | None, typer.Option()] = None,
    artist: Annotated[str | None, typer.Option()] = None,
    licence_url: Annotated[str | None, typer.Option()] = None,
    source_url: Annotated[str | None, typer.Option(help="Track page URL (licence evidence).")] = None,
    commercial: Annotated[bool, typer.Option("--commercial/--not-commercial")] = True,
    attribution: Annotated[str | None, typer.Option(help="Credit line, if the licence asks for one.")] = None,
    platform: Annotated[list[str] | None, typer.Option(help="Allowed platform (repeat).")] = None,
    tag: Annotated[list[str] | None, typer.Option(help="Mood or genre tag (repeat).")] = None,
    bpm: Annotated[float | None, typer.Option()] = None,
    content_id_registered: Annotated[bool, typer.Option("--content-id-registered")] = False,
    expires: Annotated[str | None, typer.Option(help="Licence end date YYYY-MM-DD.")] = None,
    consent_doc: Annotated[str | None, typer.Option(help="Licence certificate path or URL.")] = None,
) -> None:
    """Write a licence sidecar for one track and import it into the library and the rights ledger."""
    from datetime import date

    from postpilot.music.sources import MusicLibrary

    meta: dict[str, Any] = {
        "title": title, "artist": artist, "source": source, "licence": licence, "licence_url": licence_url,
        "source_url": source_url, "commercial_use": commercial, "attribution_required": bool(attribution),
        "attribution": attribution, "tags": tag or None, "bpm": bpm,
        "content_id_registered": content_id_registered, "consent_doc": consent_doc,
    }
    if platform:
        meta["platforms"] = platform
    if expires:
        try:
            meta["expires"] = date.fromisoformat(expires)
        except ValueError:
            _fail("--expires must be YYYY-MM-DD")
    track = _run(MusicLibrary().register, audio, **meta)
    console.print(f"Imported {track.title} -> {track.id}, rights record {track.rights_id}", markup=False)


@music_app.command("library")
def library_cmd(as_json: JsonOpt = False) -> None:
    """List licensed tracks in your music library."""
    from postpilot.music.sources import MusicLibrary

    tracks = _run(MusicLibrary().tracks)
    if as_json:
        _print_json(tracks)
    elif tracks:
        console.print(_track_table("Music library", tracks))
    else:
        console.print("The library is empty. Use 'postpilot music import' or 'postpilot music fetch'.")


@music_app.command("analyze-video")
def analyze_video_cmd(
    video: Path,
    threshold: Annotated[float, typer.Option(help="Scene-change threshold (0-1).")] = 0.3,
    climax: Annotated[float | None, typer.Option(help="Override the climax time (s).")] = None,
    end_card: Annotated[float | None, typer.Option(help="Override the end card start (s).")] = None,
    as_json: JsonOpt = False,
) -> None:
    """Cuts, pacing, energy, climax, end card and speech regions of an edit."""
    from postpilot.music.analyze_video import analyze_video

    r = _run(analyze_video, video, scene_threshold=threshold, climax=climax, end_card=end_card)
    if as_json:
        _print_json(r)
        return
    console.print(f"Duration {r.duration:.2f} s, {len(r.cuts)} cuts, {r.cuts_per_minute:.1f} cuts/min "
                  f"({r.pacing_label()}), average shot {r.avg_shot_length:.2f} s", markup=False)
    console.print(f"Climax {r.climax:.2f} s ({r.climax_reason}); end card at {r.end_card:.2f} s",
                  markup=False)
    console.print("Cuts: " + ", ".join(f"{c:.2f}" for c in r.cuts), markup=False)
    if r.speech_regions:
        console.print("Speech: " + ", ".join(f"{a:.1f}-{b:.1f}" for a, b in r.speech_regions), markup=False)


@music_app.command("analyze-audio")
def analyze_audio_cmd(
    audio: Path,
    backend: Annotated[str, typer.Option(help="auto, librosa or numpy")] = "auto",
    as_json: JsonOpt = False,
) -> None:
    """Tempo, beats, bars, peaks and drops of a track."""
    from postpilot.music.analyze_audio import analyze_audio

    r = _run(analyze_audio, audio, backend=backend)
    if as_json:
        _print_json(r)
        return
    console.print(f"{r.tempo:.1f} BPM ({r.backend}), {len(r.beats)} beats, {len(r.downbeats)} bars, "
                  f"duration {r.duration:.1f} s", markup=False)
    console.print("Drops: " + (", ".join(f"{d:.2f}" for d in r.drops) or "none"), markup=False)
    console.print("Peaks: " + (", ".join(f"{d:.2f}" for d in r.peaks) or "none"), markup=False)


# British spellings work too.
music_app.command("analyse-video", help="Same as analyze-video.")(analyze_video_cmd)
music_app.command("analyse-audio", help="Same as analyze-audio.")(analyze_audio_cmd)


@music_app.command("match")
def match_cmd(
    video: Path,
    brief: Annotated[str, typer.Option(help='Mood words, e.g. "premium, cinematic, tech, uplifting".')],
    platform: Annotated[str, typer.Option()] = "youtube",
    track: Annotated[list[str] | None, typer.Option(help="Library track id (repeat). Default: all.")] = None,
    share_alike: Annotated[bool, typer.Option("--allow-share-alike",
                                              help="Allow CC BY-SA picks (video must be BY-SA).")] = False,
    climax: Annotated[float | None, typer.Option()] = None,
    end_card: Annotated[float | None, typer.Option()] = None,
    as_json: JsonOpt = False,
) -> None:
    """Pick the library track that fits the edit best, aligned to the climax, with a beat map."""
    from postpilot.music.workflow import match_video

    rhythm, result, bmap = _run(match_video, video, brief, platform, track, share_alike, climax, end_card)
    if as_json:
        _print_json({"video": rhythm, "result": result, "beat_map": bmap})
        return
    console.print(result.explanation, markup=False)
    for s in result.ranked[1:5]:
        console.print(f"  also: {s.track.title} ({s.total:.2f})", markup=False)
    for s in result.refused:
        console.print(f"refused {s.track.title}: {'; '.join(s.problems)}", style="yellow")
    if bmap:
        table = Table(title="Beat map (cuts vs the music)")
        for col in ("cut", "beat", "shift", "note"):
            table.add_column(col)
        for e in bmap:
            table.add_row(f"{e.cut:.2f}", f"{e.nearest_beat:.2f}", f"{e.frames:+d} f", e.suggestion)
        console.print(table)


@music_app.command("score")
def score_cmd(
    out: Annotated[Path, typer.Option("--out", "-o", help="WAV path in an allowed folder.")],
    video: Annotated[Path | None, typer.Option(help="Fit the score to this edit.")] = None,
    duration: Annotated[float | None, typer.Option(help="Seconds (when no video is given).")] = None,
    brief: Annotated[str, typer.Option(help="Mood words.")] = "cinematic",
    bpm: Annotated[float | None, typer.Option()] = None,
    key: Annotated[str, typer.Option()] = "D",
    mode: Annotated[str | None, typer.Option(help="major or minor")] = None,
    climax: Annotated[float | None, typer.Option()] = None,
    close: Annotated[float | None, typer.Option(help="End card time for the closing chime.")] = None,
) -> None:
    """Write an original, rights-clean score (no licence, no Content ID, no credit needed)."""
    from postpilot.music.analyze_video import analyze_video
    from postpilot.music.score import generate_score, mood_from_brief, score_for_video

    target = _out(out)
    if video is not None:
        rhythm = _run(analyze_video, video, climax=climax, end_card=close)
        res = _run(score_for_video, target, rhythm, brief=brief, key=key, bpm=bpm)
    elif duration:
        res = _run(generate_score, target, duration, bpm=bpm, key=key, mode=mode,
                   mood=mood_from_brief(brief), climax=climax, close=close)
    else:
        _fail("Give --video or --duration.")
    console.print(f"Saved {res.path}", markup=False)
    console.print(f"{res.mood}, {res.bpm:.0f} BPM, {res.key} {res.mode}; rights record {res.track.rights_id}",
                  markup=False)


@music_app.command("mix")
def mix_cmd(
    video: Path,
    out: Annotated[Path, typer.Option("--out", "-o")],
    track: Annotated[str | None, typer.Option(help="Library track id.")] = None,
    music: Annotated[Path | None, typer.Option(help="Music file (instead of --track).")] = None,
    align_music: Annotated[bool, typer.Option("--align/--no-align",
                                              help="Put a drop or downbeat on the climax.")] = True,
    duck_db: Annotated[float, typer.Option(help="Music level under speech, dB.")] = -12.0,
    music_gain: Annotated[float, typer.Option(help="Music gain, dB.")] = -4.0,
    climax: Annotated[float | None, typer.Option()] = None,
    end_card: Annotated[float | None, typer.Option()] = None,
) -> None:
    """Lay music under a video: aligned, ducked under speech, -14 LUFS, video stream copied."""
    from postpilot.music.workflow import library_track, mix_track

    if not track and not music:
        _fail("Give --track <id> or --music <file>.")
    t = _run(library_track, track) if track else None
    res, _, _ = _run(mix_track, video, _out(out), track=t, music_path=music, do_align=align_music,
                     duck_db=duck_db, music_gain_db=music_gain, climax=climax, end_card=end_card)
    console.print(f"Saved {res.path}", markup=False)
    if res.alignment:
        a = res.alignment
        console.print(f"{a.anchor_kind} at {a.anchor_track_time:.2f} s in the track lands on "
                      f"{a.climax:.2f} s; ends on a downbeat at {a.end_hit:.2f} s", markup=False)
    console.print(f"Ducking: {res.duck_mode}; loudness {res.measured_lufs} LUFS (target {res.target_lufs})",
                  markup=False)
    if t is not None and t.rights_id:
        console.print(f"Add rights id {t.rights_id} to the post (postpilot music credit {t.id}).",
                      markup=False)


@music_app.command("credit")
def credit_cmd(track_id: str, platform: Annotated[str, typer.Option()] = "youtube") -> None:
    """Credit line and rights id for a post that uses a library track."""
    from postpilot.music.workflow import credit

    info = _run(credit, track_id, platform)
    _print_json(info)


@music_app.command("montage")
def montage_cmd(
    clips: list[Path],
    music: Annotated[Path, typer.Option(help="Music file in an allowed folder.")],
    out: Annotated[Path, typer.Option("--out", "-o")],
    beats_per_clip: Annotated[int, typer.Option(min=1, max=16)] = 2,
) -> None:
    """Cut clips on the beat: one clip every N beats, starting on a downbeat."""
    from postpilot.music.match import beat_sync_montage

    res = _run(beat_sync_montage, clips, music, _out(out), beats_per_clip=beats_per_clip)
    console.print(f"Saved {res.path} ({res.tempo:.1f} BPM)", markup=False)
    console.print("Cuts at: " + ", ".join(f"{c:.2f}" for c in res.cut_times[1:-1]), markup=False)


def register(app: typer.Typer) -> None:
    """Add the ``music`` command group to the main app."""
    app.add_typer(music_app, name="music")
