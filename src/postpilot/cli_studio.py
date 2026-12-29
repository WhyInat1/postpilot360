"""CLI groups for the creative and team modules: design, voice, vfx, meme, report360, growth,
brief, rights and comments. Registered on the main app by ``postpilot.cli``.

Every input and output file must sit inside ``allowed_media_dirs``; reports, calendars and
briefs may also go under ``POSTPILOT_HOME``. Nothing here publishes: posts and replies only
go live through ``postpilot queue publish`` after a person approved them.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.table import Table

from postpilot import config
from postpilot import queue as q
from postpilot.cli import (
    _default_user,
    _fail,
    _media,
    _platforms,
    _print_json,
    _settings,
    console,
    err,
)
from postpilot.models import Platform
from postpilot.textsafe import print_plain

design_app = typer.Typer(
    help="Posters, quote cards, thumbnails, story frames and carousels.", no_args_is_help=True
)
voice_app = typer.Typer(help="Text-to-speech voice-overs and mixing.", no_args_is_help=True)
vfx_app = typer.Typer(help="Video effects, speed ramps and 3D turntables.", no_args_is_help=True)
meme_app = typer.Typer(help="Meme captions on images and videos (with a rights check).", no_args_is_help=True)
growth_app = typer.Typer(
    help="Best posting times, A/B experiments and the content calendar.", no_args_is_help=True
)
experiment_app = typer.Typer(help="A/B experiment log.", no_args_is_help=True)
brief_app = typer.Typer(help="Creative briefs.", no_args_is_help=True)
rights_app = typer.Typer(help="Rights ledger for music, footage, memes and fonts.", no_args_is_help=True)
comments_app = typer.Typer(help="Read comments and queue replies for approval.", no_args_is_help=True)
seo_app = typer.Typer(help="YouTube keyword research, title checks and chapters.", no_args_is_help=True)
localize_app = typer.Typer(
    help="Transcreate captions and subtitles (hi, kn, ta, te, ar).", no_args_is_help=True
)
growth_app.add_typer(experiment_app, name="experiment")

Engine = Annotated[str, typer.Option("--engine", help="auto, playwright or pillow")]


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Call a feature and turn any failure into a short, scrubbed error message."""
    try:
        return fn(*args, **kwargs)
    except typer.Exit:
        raise
    except (config.PathNotAllowedError, FileNotFoundError) as exc:
        _fail(f"{exc}\nAdd the folder to allowed_media_dirs in {config.config_path()} if it should be used.")
    except ImportError as exc:
        _fail(f"This feature needs an optional package that is not installed ({exc.name or exc}).")
    except Exception as exc:
        _fail(q.scrub(f"{type(exc).__name__}: {exc}", 600))


def media_out(path: Path) -> Path:
    """An output path inside an allowed media folder (the folder is created)."""
    try:
        out = config.assert_allowed(path, _settings(), must_exist=False)
    except config.PathNotAllowedError as exc:
        _fail(f"{exc}\nWrite outputs inside an allowed media folder.")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def doc_out(path: Path | None, default: Path) -> Path:
    """Reports and calendars: inside an allowed media folder or under POSTPILOT_HOME."""
    if path is None:
        default.parent.mkdir(parents=True, exist_ok=True)
        return default
    resolved = path.expanduser().resolve()
    home = config.postpilot_home()
    if resolved == home or resolved.is_relative_to(home):
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved
    return media_out(path)


def _one_platform(value: str) -> Platform:
    return _platforms([value])[0]


# ---------------------------------------------------------------- design


@design_app.command("poster")
def design_poster(
    headline: str,
    out: Annotated[Path, typer.Option("--out", "-o", help="PNG or JPEG path in an allowed folder.")],
    subline: str = "",
    kicker: str = "",
    cta: str = "",
    size: Annotated[str, typer.Option(help="Size key, e.g. instagram_portrait, linkedin_square.")] = (
        "instagram_portrait"
    ),
    bg: Annotated[Path | None, typer.Option("--bg", help="Background image.")] = None,
    engine: Engine = "auto",
) -> None:
    """Brand poster: kicker, headline, supporting line and a call to action."""
    from postpilot.design.poster import make_poster

    path = _run(
        make_poster,
        headline,
        media_out(out),
        subline=subline,
        kicker=kicker,
        cta=cta,
        size=size,
        background_image=_media(bg) if bg else None,
        engine=engine,
    )
    console.print(f"Saved {path}")


@design_app.command("quote")
def design_quote(
    quote: str,
    author: Annotated[str, typer.Option("--author", help="Who said it. Required.")],
    out: Annotated[Path, typer.Option("--out", "-o")],
    size: str = "instagram_square",
    kicker: str = "",
    bg: Annotated[Path | None, typer.Option("--bg")] = None,
    engine: Engine = "auto",
) -> None:
    """Quote card with attribution."""
    from postpilot.design.poster import make_quote_card

    path = _run(
        make_quote_card,
        quote,
        author,
        media_out(out),
        size=size,
        kicker=kicker,
        background_image=_media(bg) if bg else None,
        engine=engine,
    )
    console.print(f"Saved {path}")


@design_app.command("thumbnail")
def design_thumbnail(
    headline: str,
    out: Annotated[Path, typer.Option("--out", "-o")],
    image: Annotated[Path | None, typer.Option("--image", help="Frame or photo for the right side.")] = None,
    subline: str = "",
    tag: str = "",
    engine: Engine = "auto",
) -> None:
    """YouTube thumbnail, 1280x720."""
    from postpilot.design.poster import make_thumbnail

    path = _run(
        make_thumbnail,
        headline,
        media_out(out),
        image=_media(image) if image else None,
        subline=subline,
        tag=tag,
        engine=engine,
    )
    console.print(f"Saved {path}")


@design_app.command("story")
def design_story(
    headline: str,
    out: Annotated[Path, typer.Option("--out", "-o")],
    subline: str = "",
    cta: str = "",
    kicker: str = "",
    platform: str = "instagram",
    bg: Annotated[Path | None, typer.Option("--bg")] = None,
    engine: Engine = "auto",
) -> None:
    """Story or Shorts frame, 1080x1920, with the app's top and bottom bars kept clear."""
    from postpilot.design.poster import make_story_frame

    path = _run(
        make_story_frame,
        headline,
        media_out(out),
        subline=subline,
        cta=cta,
        kicker=kicker,
        platform=_one_platform(platform),
        background_image=_media(bg) if bg else None,
        engine=engine,
    )
    console.print(f"Saved {path}")


@design_app.command("carousel")
def design_carousel(
    slide: Annotated[
        list[str],
        typer.Option("--slide", "-s", help='"Title|Body". Instagram: 2 to 10. LinkedIn PDF: up to 300.'),
    ],
    out: Annotated[Path, typer.Option("--out", "-o", help="Instagram: a folder. LinkedIn: a .pdf file.")],
    platform: Annotated[str, typer.Option(help="instagram or linkedin")] = "instagram",
    handle: str = "",
    engine: Engine = "auto",
) -> None:
    """Carousel: PNG slides for Instagram, or one PDF document for LinkedIn."""
    from postpilot.design.carousel import CarouselSlide, render_carousel

    if platform not in ("instagram", "linkedin"):
        _fail("platform must be instagram or linkedin")
    slides = []
    for raw in slide:
        title, _, body = raw.partition("|")
        slides.append(CarouselSlide(title=title.strip(), body=body.strip()))
    target = media_out(out / "slide_01.png").parent if platform == "instagram" else media_out(out)
    paths = _run(render_carousel, slides, target, platform=platform, handle=handle, engine=engine)
    for p in paths:
        console.print(f"Saved {p}")


# ---------------------------------------------------------------- voice


@voice_app.command("say")
def voice_say(
    text: str,
    out: Annotated[Path, typer.Option("--out", "-o", help="WAV path in an allowed folder.")],
    voice: Annotated[str, typer.Option("--voice", help="Voice id or model for the backend.")],
    backend: Annotated[
        str, typer.Option(help="auto (local only), piper, kokoro, indic_parler or elevenlabs")
    ] = "auto",
    allow_noncommercial: Annotated[
        bool,
        typer.Option(
            "--allow-noncommercial",
            help="Personal, non-business use only: allow voices whose licence forbids commercial use.",
        ),
    ] = False,
) -> None:
    """Speak text into an audio file. The voice must be cleared for commercial use."""
    from postpilot.voice.tts import get_backend, synthesize, voice_licence

    target = media_out(out)
    engine = _run(get_backend, backend)
    lic = _run(voice_licence, voice, engine, allow_noncommercial)
    path = _run(synthesize, text, voice, target, backend=engine, allow_noncommercial=allow_noncommercial)
    console.print(f"Saved {path}")
    console.print(f"Voice licence: {lic.licence} {lic.source}".rstrip(), markup=False)
    if not lic.commercial:
        console.print("Personal use only: do not put this audio in a business post.", style="yellow")
    elif lic.share_alike:
        console.print(
            "Share-alike voice: credit the dataset in the post, and expect the share-alike terms to "
            "apply to work built on it.",
            style="yellow",
        )
    console.print("A synthetic voice is AI-made media: set ai_usage on drafts that use it.")


@voice_app.command("licences")
def voice_licences() -> None:
    """List voices and models cleared for commercial use, and the ones that are blocked."""
    from postpilot.voice.licences import allowlist, blocklist

    cleared = [v for v in allowlist() if not v.share_alike]
    share_alike = [v for v in allowlist() if v.share_alike]
    console.print("Cleared for commercial use", style="bold")
    for v in cleared:
        console.print(f"  {v.key:34} {v.licence}", markup=False)
    console.print("Commercial use allowed with conditions: share-alike, credit required", style="bold")
    for v in share_alike:
        console.print(f"  {v.key:34} {v.licence}", markup=False)
    console.print("Blocked (non-commercial or unclear)", style="bold")
    for v in blocklist():
        console.print(f"  {v.key:34} {v.licence}", markup=False)
    console.print("Declare your own voices in POSTPILOT_HOME/voice_licences.toml.")


@voice_app.command("mix")
def voice_mix(
    video: Path,
    voice: Path,
    out: Annotated[Path, typer.Option("--out", "-o")],
    delay: Annotated[float, typer.Option(help="Seconds before the voice starts.")] = 0.0,
    voice_gain: Annotated[float, typer.Option(help="Voice gain in dB.")] = 0.0,
    bed_gain: Annotated[float, typer.Option(help="Original audio gain in dB.")] = -3.0,
    no_duck: Annotated[bool, typer.Option("--no-duck", help="Do not lower the music under speech.")] = False,
) -> None:
    """Lay a voice-over on a video; the original audio ducks under speech."""
    from postpilot.voice.tts import mix_voiceover

    path = _run(
        mix_voiceover,
        _media(video),
        _media(voice),
        media_out(out),
        voice_delay_s=delay,
        voice_gain_db=voice_gain,
        bed_gain_db=bed_gain,
        duck=not no_duck,
    )
    console.print(f"Saved {path}")


# ---------------------------------------------------------------- vfx


@vfx_app.command("apply")
def vfx_apply(
    src: Path,
    out: Annotated[Path, typer.Option("--out", "-o")],
    effect: Annotated[
        list[str],
        typer.Option(
            "--effect", "-e", help='e.g. "zoom_punch:at=1.5", "film_grain", "progress_bar". Repeat.'
        ),
    ],
    crf: Annotated[int, typer.Option(min=10, max=35)] = 18,
) -> None:
    """Render effect presets onto a video with ffmpeg."""
    from postpilot.vfx.effects import PRESETS, apply_effects, parse_effect_spec

    effects = [_run(parse_effect_spec, e) for e in effect]
    if not effects:
        _fail(f"Give at least one --effect: {', '.join(sorted(PRESETS))}")
    path = _run(apply_effects, _media(src), media_out(out), effects, crf=crf)
    console.print(f"Saved {path}")


@vfx_app.command("speed")
def vfx_speed(
    src: Path,
    out: Annotated[Path, typer.Option("--out", "-o")],
    start: Annotated[float, typer.Option(help="Section start, seconds.")],
    end: Annotated[float, typer.Option(help="Section end, seconds.")],
    factor: Annotated[float, typer.Option(help="0.25 to 4 (2 = twice as fast).")] = 2.0,
) -> None:
    """Speed up or slow down one section of a clip."""
    from postpilot.vfx.effects import speed_ramp

    path = _run(speed_ramp, _media(src), media_out(out), start, end, factor)
    console.print(f"Saved {path}")


@vfx_app.command("turntable")
def vfx_turntable(
    model: Path,
    out_dir: Annotated[Path, typer.Option("--out-dir", "-o", help="Folder for frames and turntable.mp4.")],
    frames: int = 120,
    width: int = 1080,
    height: int = 1080,
    fps: int = 30,
    engine: Annotated[str, typer.Option(help="BLENDER_EEVEE_NEXT, CYCLES, ...")] = "BLENDER_EEVEE_NEXT",
) -> None:
    """360-degree turntable render of a 3D model with headless Blender."""
    from postpilot.vfx.blender import turntable

    target = media_out(out_dir / "turntable.mp4").parent
    path = _run(
        turntable, _media(model), target, frames=frames, width=width, height=height, fps=fps, engine=engine
    )
    console.print(f"Saved {path}")


# ---------------------------------------------------------------- memes

Rights = Annotated[str, typer.Option(help="own, cc0, public_domain, licensed or unknown")]
Confirm = Annotated[
    bool, typer.Option("--confirm-rights", help="I hold the rights or a licence for this media.")
]


@meme_app.command("image")
def meme_image(
    out: Annotated[Path, typer.Option("--out", "-o")],
    top: str = "",
    bottom: str = "",
    source: Annotated[Path | None, typer.Option("--source", help="Your image.")] = None,
    template: Annotated[str | None, typer.Option("--template", help="A bundled CC0 template.")] = None,
    style: Annotated[str, typer.Option(help="classic or modern")] = "classic",
    rights: Rights = "unknown",
    confirm_rights: Confirm = False,
) -> None:
    """Caption an image or a bundled template."""
    from postpilot.memes.meme import caption_image

    path = _run(
        caption_image,
        media_out(out),
        top=top,
        bottom=bottom,
        source=_media(source) if source else None,
        template=template,
        style=style,
        rights=rights,
        confirm_rights=confirm_rights,
    )
    console.print(f"Saved {path}")


@meme_app.command("video")
def meme_video(
    source: Path,
    out: Annotated[Path, typer.Option("--out", "-o")],
    top: str = "",
    bottom: str = "",
    style: Annotated[str, typer.Option(help="classic or modern")] = "classic",
    rights: Rights = "unknown",
    confirm_rights: Confirm = False,
) -> None:
    """Caption a video."""
    from postpilot.memes.meme import caption_video

    path = _run(
        caption_video,
        _media(source),
        media_out(out),
        top=top,
        bottom=bottom,
        style=style,
        rights=rights,
        confirm_rights=confirm_rights,
    )
    console.print(f"Saved {path}")


# ---------------------------------------------------------------- report360


def report360(
    days: Annotated[int, typer.Option(min=1, max=90, help="Report period in days.")] = 7,
    platform: Annotated[list[str] | None, typer.Option("--platform", "-p")] = None,
    out: Annotated[
        Path | None, typer.Option("--out", "-o", help="Folder for report360.md and .html.")
    ] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Cross-platform report from your own accounts: KPIs, week-over-week, top posts, best hours."""
    from postpilot.analytics.report360 import build_360, to_markdown, write_report

    report = _run(build_360, days=days, platforms=_platforms(platform) if platform else None)
    if as_json:
        _print_json(report)
        return
    folder = doc_out(
        out / "report360.md" if out else None, config.postpilot_home() / "reports" / "report360.md"
    )
    md, html_path = _run(write_report, report, folder.parent)
    console.print(to_markdown(report), markup=False, highlight=False)
    console.print(f"Saved {md} and {html_path}")


# ---------------------------------------------------------------- growth


def _history(platform: Platform) -> list[Any]:
    from postpilot.analytics.report360 import collect_post_metrics

    metrics, errors = collect_post_metrics(90, [platform])
    for name, msg in errors.items():
        err.print(f"{name}: {msg}", style="yellow")
    return metrics


@growth_app.command("times")
def growth_times(
    platform: Annotated[str, typer.Option("--platform", "-p")],
    n: Annotated[int, typer.Option(min=1, max=24)] = 5,
    history: Annotated[
        bool, typer.Option("--history/--no-history", help="Use your own past posts if connected.")
    ] = True,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Best weekday and hour slots to post, from your history or India defaults."""
    from postpilot.growth.timing import suggest_times

    plat = _one_platform(platform)
    past = _history(plat) if history else []
    slots = _run(suggest_times, past, plat, n=n)
    if as_json:
        _print_json([{**s.model_dump(), "label": s.label} for s in slots])
        return
    table = Table("Slot", "Score", "Source", "Posts")
    for s in slots:
        table.add_row(s.label, f"{s.score:.3f}", s.source, str(s.posts))
    console.print(table)


@experiment_app.command("new")
def experiment_new(
    name: Annotated[str, typer.Option("--name")],
    platform: Annotated[str, typer.Option("--platform", "-p")],
    variant: Annotated[
        list[str], typer.Option("--variant", "-v", help="Variant name; first is the control.")
    ],
    kind: Annotated[str, typer.Option(help="title, thumbnail, caption, hook, posting_time, other")] = "title",
    metric: str = "CTR (clicks / impressions)",
    hypothesis: str = "",
    min_lift: Annotated[float, typer.Option(min=0.01, max=5.0)] = 0.10,
) -> None:
    """Start an experiment with two or more variants."""
    from postpilot.growth.experiments import Experiment, ExperimentLog, Variant

    if len(variant) < 2:
        _fail("Give at least two --variant values (the first is the control).")
    exp = _run(
        Experiment,
        name=name,
        kind=kind,
        platform=_one_platform(platform),
        metric=metric,
        hypothesis=hypothesis,
        min_lift=min_lift,
        variants=[Variant(name=v) for v in variant],
    )
    _run(ExperimentLog().add, exp)
    console.print(f"Experiment {exp.id} started with {len(variant)} variants.")


@experiment_app.command("record")
def experiment_record(
    exp_id: str,
    variant: str,
    impressions: Annotated[int, typer.Option(min=0)],
    conversions: Annotated[int, typer.Option(min=0)],
) -> None:
    """Set a variant's running totals, as read from the platform."""
    from postpilot.growth.experiments import ExperimentLog

    _run(ExperimentLog().record, exp_id, variant, impressions, conversions)
    console.print(f"Recorded {variant}: {conversions}/{impressions}.")


@experiment_app.command("analyze")
def experiment_analyze(exp_id: str, as_json: Annotated[bool, typer.Option("--json")] = False) -> None:
    """Is the difference real yet? Two-proportion z-test with a sample-size check."""
    from postpilot.growth.experiments import ExperimentLog

    result = _run(ExperimentLog().analyze, exp_id)
    if as_json:
        _print_json(result)
        return
    console.print(
        f"{result.challenger} vs {result.control}: p={result.p_value:.4f}, "
        f"need ~{result.needed_per_variant:,} impressions per variant"
    )
    console.print(result.recommendation)


@experiment_app.command("ls")
def experiment_ls(status: Annotated[str | None, typer.Option(help="running or concluded")] = None) -> None:
    """List experiments."""
    from postpilot.growth.experiments import ExperimentLog

    table = Table("ID", "Name", "Platform", "Kind", "Status", "Winner")
    for e in _run(ExperimentLog().list, status):
        table.add_row(e.id, e.name, e.platform.value, e.kind, e.status, e.winner or "")
    console.print(table)


@growth_app.command("calendar")
def growth_calendar(
    topic: Annotated[list[str], typer.Option("--topic", "-t", help="Repeat for each topic.")],
    start: Annotated[str | None, typer.Option(help="First day, YYYY-MM-DD. Default: tomorrow.")] = None,
    platform: Annotated[list[str] | None, typer.Option("--platform", "-p")] = None,
    out: Annotated[Path | None, typer.Option("--out", "-o", help=".ics or .json file.")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Plan a week of posts across platforms at good times. Nothing is published."""
    from postpilot.growth.calendar import plan_week

    try:
        first = date.fromisoformat(start) if start else None
    except ValueError:
        _fail("start must be YYYY-MM-DD")
    cal = _run(plan_week, topic, start=first, platforms=_platforms(platform) if platform else None)
    if out is not None:
        if out.suffix.lower() not in (".ics", ".json"):
            _fail("Use a .ics or .json file name.")
        path = _run(cal.write, doc_out(out, out))
        console.print(f"Saved {path}")
    if as_json:
        _print_json(cal)
        return
    table = Table("When", "Platform", "Format", "Topic")
    for item in cal.sorted_items():
        table.add_row(item.start.strftime("%a %d %b %H:%M"), item.platform.value, item.format, item.title)
    console.print(table)


# ---------------------------------------------------------------- briefs


@brief_app.command("new")
def brief_new(
    objective: Annotated[str, typer.Option("--objective", help="What this content must achieve.")],
    audience: str = "",
    platform: Annotated[str | None, typer.Option("--platform", "-p")] = None,
    fmt: Annotated[str, typer.Option("--format", help="reel, long_video, carousel, poster...")] = "",
    hook: str = "",
    key_message: str = "",
    cta: str = "",
    deliverable: Annotated[list[str] | None, typer.Option("--deliverable")] = None,
    deadline: Annotated[str | None, typer.Option(help="YYYY-MM-DD")] = None,
    reference: Annotated[list[str] | None, typer.Option("--reference")] = None,
) -> None:
    """Write a creative brief and save it under POSTPILOT_HOME/briefs."""
    from postpilot.briefs.brief import create_brief

    try:
        due = date.fromisoformat(deadline) if deadline else None
    except ValueError:
        _fail("deadline must be YYYY-MM-DD")
    brief = _run(
        create_brief,
        objective,
        audience=audience,
        platform=_one_platform(platform) if platform else None,
        format=fmt,
        hook=hook,
        key_message=key_message,
        cta=cta,
        deliverables=deliverable or [],
        deadline=due,
        references=reference or [],
    )
    console.print(f"Saved brief {brief.id}")


@brief_app.command("show")
def brief_show(brief_id: str) -> None:
    """Print a brief."""
    from postpilot.briefs.brief import load_brief

    console.print(_run(load_brief, brief_id).to_markdown(), markup=False, highlight=False)


@brief_app.command("ls")
def brief_ls() -> None:
    """List briefs."""
    from postpilot.briefs.brief import list_briefs

    table = Table("ID", "Platform", "Format", "Deadline", "Objective")
    for b in list_briefs():
        table.add_row(
            b.id,
            b.platform.value if b.platform else "",
            b.format,
            b.deadline.isoformat() if b.deadline else "",
            b.objective[:60],
        )
    console.print(table)


# ---------------------------------------------------------------- rights


@rights_app.command("add")
def rights_add(
    asset: Annotated[str, typer.Option("--asset", help="File path or short description.")],
    licence: Annotated[str, typer.Option("--licence", help='e.g. "own", "CC0", "Artlist subscription".')],
    kind: Annotated[
        str, typer.Option(help="music, meme, footage, image, font, voice, template, other")
    ] = "other",
    source_url: Annotated[str | None, typer.Option("--source-url")] = None,
    platform: Annotated[list[str] | None, typer.Option("--platform", "-p", help="Default: all.")] = None,
    expires: Annotated[str | None, typer.Option(help="YYYY-MM-DD")] = None,
    non_commercial: Annotated[
        bool, typer.Option("--non-commercial", help="Licence excludes commercial use.")
    ] = False,
    consent_doc: Annotated[
        str | None, typer.Option("--consent-doc", help="Path or URL of the licence.")
    ] = None,
    notes: str = "",
) -> None:
    """Record a licence. Put the printed id in a draft's rights_ids."""
    from postpilot.rights.ledger import RightsLedger

    try:
        until = date.fromisoformat(expires) if expires else None
    except ValueError:
        _fail("expires must be YYYY-MM-DD")
    rec = _run(
        RightsLedger().record,
        asset,
        licence,
        kind=kind,
        source_url=source_url,
        platforms=_platforms(platform) if platform else [],
        commercial_use=not non_commercial,
        expires=until,
        consent_doc=consent_doc,
        notes=notes,
    )
    console.print(f"Recorded {rec.id}")


@rights_app.command("ls")
def rights_ls(as_json: Annotated[bool, typer.Option("--json")] = False) -> None:
    """List rights records."""
    from postpilot.rights.ledger import RightsLedger

    records = RightsLedger().records()
    if as_json:
        _print_json(records)
        return
    table = Table("ID", "Kind", "Asset", "Licence", "Platforms", "Expires", "State")
    for r in records:
        today = date.today()
        if r.revoked:
            state = "revoked"
        elif r.expires is not None and r.expires < today:
            state = "expired"
        elif not r.commercial_use:
            state = "not commercial"
        else:
            state = "ok"
        table.add_row(
            r.id,
            r.kind,
            r.asset[:40],
            r.licence[:30],
            ", ".join(p.value for p in r.platforms) or "all",
            r.expires.isoformat() if r.expires else "-",
            state,
        )
    console.print(table)


@rights_app.command("check")
def rights_check(
    rights_id: Annotated[list[str], typer.Argument(help="One or more rights ids.")],
    platform: Annotated[str | None, typer.Option("--platform", "-p")] = None,
) -> None:
    """Check rights ids for a platform."""
    from postpilot.rights.ledger import check_rights

    problems = check_rights(rights_id, _one_platform(platform) if platform else None)
    if problems:
        for p in problems:
            err.print(p, markup=False)
        raise typer.Exit(1)
    console.print("All clear.")


@rights_app.command("revoke")
def rights_revoke(rights_id: str, notes: str = "") -> None:
    """Mark a record revoked; drafts that use it can no longer be published."""
    from postpilot.rights.ledger import RightsLedger

    _run(RightsLedger().revoke, rights_id, notes)
    console.print(f"Revoked {rights_id}")


# ---------------------------------------------------------------- comments


@comments_app.command("fetch")
def comments_fetch(
    platform: Annotated[
        str, typer.Option("--platform", "-p", help="youtube, instagram, facebook, linkedin or x")
    ],
    post_id: Annotated[
        str | None,
        typer.Option(
            "--post",
            help="Video, media or post id; LinkedIn: org post URN. Optional for YouTube.",
        ),
    ] = None,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 20,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Read recent comments on your own posts, with a first triage."""
    from postpilot.community.comments import fetch_comments, triage

    items = _run(fetch_comments, _one_platform(platform), post_id, limit)
    if as_json:
        _print_json([{**c.model_dump(mode="json"), "triage": triage(c)} for c in items])
        return
    table = Table("Comment id", "Type", "Author", "Text")
    for c in items:
        table.add_row(c.comment_id, triage(c), c.author[:20], c.text[:80])
    console.print(table)


@comments_app.command("reply")
def comments_reply(
    platform: Annotated[
        str, typer.Option("--platform", "-p", help="youtube, instagram, facebook, linkedin or x")
    ],
    comment_id: Annotated[str, typer.Option("--comment", help="The comment id to reply to.")],
    comment_text: Annotated[str, typer.Option("--comment-text", help="What the comment says.")],
    post_id: Annotated[
        str, typer.Option("--post", help="Video id / media id / post id (LinkedIn: the post URN, required).")
    ] = "",
    author: str = "",
    text: Annotated[
        str | None, typer.Option("--text", help="Your reply. Default: a draft is written.")
    ] = None,
    notes: Annotated[str, typer.Option(help="Facts the drafted reply may use.")] = "",
) -> None:
    """Draft a reply and put it in the approval queue. It is posted only after approval."""
    from postpilot.community.comments import Comment, draft_reply_detail, submit_reply

    comment = Comment(
        platform=_one_platform(platform),
        comment_id=comment_id,
        post_id=post_id,
        author=author,
        text=comment_text,
    )
    if text:
        body, drafted_by = text, "human"
    else:
        body, drafted_by = _run(draft_reply_detail, comment, brand_name=_settings().brand_name, notes=notes)
    item = _run(submit_reply, comment, body, submitted_by=_default_user(), drafted_by=drafted_by)
    print_plain(console, body)
    console.print(f"Queued reply #{item.id} ({item.status.value}). Review: postpilot queue approve {item.id}")


# ---------------------------------------------------------------- seo


@seo_app.command("keywords")
def seo_keywords(
    seed: str,
    niche: Annotated[
        list[str] | None, typer.Option("--niche", help="Default: niche_keywords from config.")
    ] = None,
    lookups: Annotated[
        int, typer.Option(min=0, max=25, help="YouTube searches for competition (100 quota units each).")
    ] = 8,
    max_keywords: Annotated[int, typer.Option("--max", min=1, max=100)] = 20,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Rank keyword ideas for a topic from YouTube, Google Trends and your niche."""
    from postpilot.seo.keywords import research

    rows, errors = _run(research, seed, niche=niche, max_keywords=max_keywords, lookups=lookups)
    if as_json:
        _print_json({"keywords": rows, "errors": errors})
        return
    table = Table("Keyword", "Score", "Signals", "YouTube results")
    for r in rows:
        results = f"{r.search_results:,}" if r.search_results is not None else "-"
        table.add_row(r.keyword, f"{r.score:.2f}", ", ".join(r.sources) or "-", results)
    console.print(table)
    for name, msg in errors.items():
        err.print(f"{name} skipped: {msg}", markup=False)


@seo_app.command("check")
def seo_check(
    title: Annotated[str, typer.Option("--title")],
    keyword: Annotated[list[str], typer.Option("--keyword", "-k", help="Repeat; the first is the primary.")],
    description: Annotated[str, typer.Option("--description")] = "",
) -> None:
    """Check a title and description against your keywords."""
    from postpilot.seo.keywords import check_copy

    result = _run(check_copy, title, description, keyword)
    console.print(f"Primary keyword: {result.primary}", markup=False)
    console.print("Found: " + (", ".join(result.keywords_found) or "none"), markup=False)
    for tip in result.tips:
        console.print(f"- {tip}", markup=False)
    if not result.tips:
        console.print("Looks good.")


@seo_app.command("chapters")
def seo_chapters(
    file: Annotated[Path, typer.Argument(help="An .srt file, or a transcript with lines like '1:23 text'.")],
    max_chapters: Annotated[int, typer.Option("--max", min=3, max=20)] = 8,
    llm: Annotated[
        bool, typer.Option("--llm/--no-llm", help="Let Claude title the chapters if a key is set.")
    ] = True,
) -> None:
    """Build YouTube chapters (timestamps) to paste into the description."""
    from postpilot.media.srt import parse_srt
    from postpilot.seo.keywords import chapters_from_cues, format_chapters, llm_titler, parse_transcript

    path = _media(file)
    text = path.read_text(encoding="utf-8-sig")
    cues = _run(parse_srt if path.suffix.lower() == ".srt" else parse_transcript, text)
    titler = _run(llm_titler) if llm else None
    console.print(
        format_chapters(_run(chapters_from_cues, cues, max_chapters=max_chapters, titler=titler)),
        markup=False,
    )


# ---------------------------------------------------------------- listening


def listen(
    term: Annotated[
        list[str] | None, typer.Option("--term", "-t", help="Default: listening_terms or brand_name.")
    ] = None,
    competitor: Annotated[list[str] | None, typer.Option("--competitor", "-c")] = None,
    days: Annotated[int, typer.Option(min=1, max=30)] = 7,
    source: Annotated[list[str] | None, typer.Option("--source", "-s", help="youtube, reddit, rss")] = None,
    llm: Annotated[bool, typer.Option("--llm", help="Refine sentiment with Claude.")] = False,
    out: Annotated[Path | None, typer.Option("--out", "-o", help="Markdown file.")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Brand and competitor mentions from public data, with sentiment and a crisis flag. Read-only."""
    from postpilot.listening.scan import scan, to_markdown

    report = _run(
        scan,
        terms=term,
        competitors=competitor,
        days=days,
        sources=source or ("youtube", "reddit", "rss"),
        use_llm=llm,
    )
    if as_json:
        _print_json(report)
        return
    md = to_markdown(report)
    path = doc_out(out, config.postpilot_home() / "reports" / "listening.md")
    path.write_text(md, encoding="utf-8")
    console.print(md, markup=False, highlight=False)
    if report.crisis:
        err.print("CRISIS FLAG: " + report.crisis_reason, markup=False)
    console.print(f"Saved {path}")


# ---------------------------------------------------------------- localize


@localize_app.command("text")
def localize_text(
    text: str,
    lang: Annotated[list[str], typer.Option("--lang", "-l", help="hi, kn, ta, te or ar. Repeat.")],
    platform: Annotated[
        str | None, typer.Option("--platform", "-p", help="Trim to this platform's limit.")
    ] = None,
) -> None:
    """Transcreate a caption into other languages (needs Claude)."""
    from postpilot.localize.translate import translate_text

    plat = _one_platform(platform).value if platform else None
    for code in lang:
        console.rule(code)
        console.print(_run(translate_text, text, code, platform=plat), markup=False)


@localize_app.command("srt")
def localize_srt(
    file: Path,
    lang: Annotated[list[str], typer.Option("--lang", "-l", help="hi, kn, ta, te or ar. Repeat.")],
) -> None:
    """Translate an .srt file; every timestamp stays the same. Writes <name>.<lang>.srt."""
    from postpilot.localize.translate import translate_srt_file

    src = _media(file)
    for code in lang:
        console.print(f"Saved {_run(translate_srt_file, src, code)}")


# ---------------------------------------------------------------- retouch


def retouch(
    src: Path,
    out: Annotated[Path, typer.Option("--out", "-o")],
    size: Annotated[str | None, typer.Option(help="Crop to a size key, e.g. instagram_portrait.")] = None,
    no_levels: Annotated[bool, typer.Option("--no-levels")] = False,
    no_balance: Annotated[bool, typer.Option("--no-balance", help="Skip white balance.")] = False,
    sharpen: Annotated[float, typer.Option(min=0.0, max=2.0)] = 0.6,
    remove_bg: Annotated[
        bool, typer.Option("--remove-bg", help="Cut out the subject (retouch extra).")
    ] = False,
    bg_model: Annotated[str, typer.Option(help="u2net, isnet-general-use, birefnet-general...")] = "u2net",
    alt: Annotated[bool, typer.Option("--alt", help="Also draft alt text.")] = False,
    context: Annotated[str, typer.Option(help="What the photo shows, for the alt text.")] = "",
    strip: Annotated[
        str, typer.Option(help="Metadata: gps (drop location, keep camera info), all, or none.")
    ] = "gps",
) -> None:
    """Prepare a photo: levels, white balance, sharpen, crop, optional cut-out.

    GPS is removed by default; camera make, model and capture time stay (--strip all removes them).
    """
    from postpilot.design.retouch import alt_text
    from postpilot.design.retouch import retouch as run_retouch

    path = _run(
        run_retouch,
        _media(src),
        media_out(out),
        size=size,
        levels=not no_levels,
        balance=not no_balance,
        sharpen_amount=sharpen,
        remove_bg=remove_bg,
        bg_model=bg_model,
        strip=strip,
    )
    console.print(f"Saved {path}")
    if alt:
        console.print("Alt text (check before posting): " + _run(alt_text, path, context), markup=False)


# ---------------------------------------------------------------- ads plan


def ads_plan(
    objective: Annotated[
        str, typer.Option(help="awareness, traffic, engagement, leads, video_views, conversions")
    ],
    budget: Annotated[float, typer.Option(help="Total budget.")],
    days: Annotated[int, typer.Option(min=1, max=90)],
    url: Annotated[str, typer.Option("--url", help="Landing page; UTM tags are added per variant.")],
    hook: Annotated[list[str], typer.Option("--hook", help="Opening line to test. Repeat, up to 5.")],
    platform: Annotated[list[str] | None, typer.Option("--platform", "-p")] = None,
    campaign: str | None = None,
    offer: str = "",
    currency: str = "INR",
    location: Annotated[list[str] | None, typer.Option("--location")] = None,
    age_min: int = 25,
    age_max: int = 55,
    interest: Annotated[list[str] | None, typer.Option("--interest")] = None,
    job_title: Annotated[list[str] | None, typer.Option("--job-title")] = None,
    out: Annotated[Path | None, typer.Option("--out", "-o", help="Folder for the .json and .md.")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Draft a paid social plan for review. Never touches an ads account or spends money."""
    from postpilot.growth.ads_plan import Audience, draft_plan, save_plan, to_markdown

    audience = _run(
        Audience,
        locations=location or ["India"],
        age_min=age_min,
        age_max=age_max,
        interests=interest or [],
        job_titles=job_title or [],
    )
    plan = _run(
        draft_plan,
        objective,
        budget,
        days,
        url,
        hook,
        platforms=_platforms(platform) if platform else None,
        audience=audience,
        campaign=campaign,
        brand_name=_settings().brand_name,
        offer=offer,
        currency=currency.upper(),
    )
    if as_json:
        _print_json(plan)
        return
    folder = doc_out(out / "plan.json" if out else None, config.postpilot_home() / "ads" / "plan.json").parent
    js, md = _run(save_plan, plan, folder)
    console.print(to_markdown(plan), markup=False, highlight=False)
    console.print(f"Saved {js} and {md}. Nothing was sent to any ads platform.")


def register(app: typer.Typer) -> None:
    app.add_typer(design_app, name="design")
    app.add_typer(voice_app, name="voice")
    app.add_typer(vfx_app, name="vfx")
    app.add_typer(meme_app, name="meme")
    app.add_typer(growth_app, name="growth")
    app.add_typer(brief_app, name="brief")
    app.add_typer(rights_app, name="rights")
    app.add_typer(comments_app, name="comments")
    app.add_typer(seo_app, name="seo")
    app.add_typer(localize_app, name="localize")
    app.command("report360")(report360)
    app.command("listen")(listen)
    app.command("retouch")(retouch)
    app.command("ads-plan")(ads_plan)
