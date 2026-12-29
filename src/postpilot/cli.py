"""Command line interface: ``postpilot ...``."""

from __future__ import annotations

import getpass
import importlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, NoReturn

import click
import typer
from rich.table import Table
from rich.text import Text

from postpilot import __version__, config
from postpilot import queue as q
from postpilot.errors import PostPilotError
from postpilot.models import Platform, PostDraft
from postpilot.textsafe import safe_console, visible

# Rich markup is OFF on both consoles and every string is passed through textsafe.visible, so
# captions, comments and titles can never style the terminal, hide text or inject escapes.
console = safe_console(soft_wrap=True)
err = safe_console(stderr=True, soft_wrap=True)

def _is_bool_option(option: Any) -> bool:
    if getattr(option, "is_flag", False) or getattr(option, "is_bool_flag", False):
        return True
    kind = getattr(option, "type", None)
    return type(kind).__name__ == "BoolParamType"


def _hide_bool_metavar() -> None:
    """Boolean flags take no value, so help should not show a ``BOOLEAN``/``<bool>`` metavar."""
    original = click.Option.make_metavar

    def make_metavar(self: click.Option, *args: Any, **kwargs: Any) -> str:
        if _is_bool_option(self):
            return ""
        return original(self, *args, **kwargs)

    if not getattr(click.Option.make_metavar, "_postpilot", False):
        make_metavar._postpilot = True  # type: ignore[attr-defined]
        click.Option.make_metavar = make_metavar  # type: ignore[method-assign,assignment]
    try:  # Typer's rich help shows its own type column ("<bool>")
        from typer.core import TyperOption
    except ImportError:  # pragma: no cover
        return
    shown = getattr(TyperOption, "display_type_rich", None)
    if shown is not None and not getattr(shown, "_postpilot", False):

        def display_type_rich(self: Any, ctx: Any) -> str | None:
            if _is_bool_option(self):
                return None
            return shown(self, ctx)

        display_type_rich._postpilot = True  # type: ignore[attr-defined]
        TyperOption.display_type_rich = display_type_rich  # type: ignore[method-assign]


_hide_bool_metavar()

app = typer.Typer(
    name="postpilot",
    help="PostPilot 360: find topics, write posts, cut videos and publish after human approval.",
    no_args_is_help=True,
    add_completion=False,
)
queue_app = typer.Typer(help="Review, approve, reject and publish queued posts.", no_args_is_help=True)
app.add_typer(queue_app, name="queue")
config_app = typer.Typer(help="Show or change settings in config.toml.", no_args_is_help=True)
app.add_typer(config_app, name="config")


class FeatureUnavailable(PostPilotError, RuntimeError):
    """A module this command needs is not installed or not built yet."""


class FeatureFailed(PostPilotError, RuntimeError):
    """A feature ran but failed; the message is safe to show."""


def load_feature(module: str, name: str) -> Callable[..., Any]:
    """Import ``name`` from ``module`` lazily, with a friendly error when it is missing.

    In-tree features are imported directly; this stays for code that depends on an
    optional extra, so a missing package gives an install hint instead of a traceback.
    """
    try:
        mod = importlib.import_module(module)
    except ImportError as exc:
        raise FeatureUnavailable(
            f"This feature needs {module}, which is not available ({exc.name or exc}). "
            "Check your install, or install the optional extra it needs."
        ) from exc
    fn = getattr(mod, name, None)
    if not callable(fn):
        raise FeatureUnavailable(f"{module} does not provide {name} in this version.")
    return fn


def to_jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "__dataclass_fields__"):
        return {k: to_jsonable(getattr(value, k)) for k in value.__dataclass_fields__}
    if hasattr(value, "value") and not isinstance(value, (str, int, float, bool)):
        return value.value
    return value


def _fail(message: str, code: int = 1) -> NoReturn:
    err.print(Text.assemble(("Error:", "red"), " ", visible(message)))
    raise typer.Exit(code)


def _human_terminal(action: str) -> None:
    """Refuse unless a person runs this in their own terminal (not Claude Code, not a pipe)."""
    from postpilot import approval

    problem = approval.human_terminal_problem()
    if problem:
        _fail(f"Refused to {action}: {problem}.")


def _platforms(values: list[str] | None) -> list[Platform]:
    if not values:
        return list(Platform)
    out = []
    for v in values:
        for part in v.split(","):
            part = part.strip().lower()
            if not part:
                continue
            try:
                out.append(Platform(part))
            except ValueError:
                _fail(f"Unknown platform {part!r}. Choose from: {', '.join(p.value for p in Platform)}")
    return out


def _settings() -> config.Settings:
    try:
        return config.get_settings()
    except config.ConfigError as exc:
        _fail(str(exc))


def _media(path: Path) -> Path:
    try:
        return config.assert_allowed(path, _settings())
    except FileNotFoundError as exc:
        _fail(str(exc))
    except config.PathNotAllowedError as exc:
        _fail(f"{exc}\nAdd the folder to allowed_media_dirs in {config.config_path()} if it should be used.")


def _print_json(data: Any) -> None:
    console.print_json(json.dumps(to_jsonable(data), default=str), ensure_ascii=True)


def _default_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "user"


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"postpilot {__version__}")
        raise typer.Exit()


@app.callback()
def _main(
    version: Annotated[
        bool,
        typer.Option("--version", help="Show the version.", is_eager=True, callback=_version_callback),
    ] = False,
) -> None:
    """PostPilot 360: find topics, write posts, cut videos and publish after human approval."""


def _interactive() -> bool:
    """True when init can ask questions (a terminal on both ends)."""
    import sys

    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def _prompt(label: str, default: str) -> str:
    return str(typer.prompt(label, default=default)).strip()


@app.command()
def init(
    media_dir: Annotated[
        list[Path] | None, typer.Option("--media-dir", "-m", help="Folder PostPilot may read media from.")
    ] = None,
    niche: Annotated[
        str | None, typer.Option(help="Comma-separated niche keywords for the trend radar.")
    ] = None,
    region: Annotated[
        str | None, typer.Option(help="Two-letter country code for trends, e.g. IN, US, AE.")
    ] = None,
    timezone: Annotated[
        str | None, typer.Option("--timezone", help="IANA time zone for schedules, e.g. Asia/Kolkata.")
    ] = None,
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing config.toml.")] = False,
) -> None:
    """Create ~/.postpilot and a starter config.toml (asks for niche, region and time zone in a terminal)."""
    existed = config.config_path().exists()
    if existed and not force:
        console.print(f"Config already exists at {config.config_path()}. Use --force to replace it.")
        return
    interactive = _interactive()
    if interactive and niche is None:
        niche = _prompt("Niche keywords for the trend radar (comma-separated, Enter to skip)", "")
    if interactive and timezone is None:
        timezone = _prompt("Time zone for schedules (IANA name)", config.detect_timezone())
    if interactive and region is None:
        guess = config.region_for_timezone(timezone or config.detect_timezone())
        region = _prompt("Country for trends (two letters)", guess)
    dirs = [d.expanduser() for d in media_dir] if media_dir else None
    keywords = [k.strip() for k in (niche or "").split(",") if k.strip()] or None
    try:
        path = config.init_config(
            media_dirs=dirs, niche_keywords=keywords, overwrite=force, region=region, timezone=timezone
        )
    except config.ConfigError as exc:
        _fail(str(exc))
    settings = config.reload_settings()
    console.print(f"Created {path}")
    console.print(f"Region: {settings.region}   Time zone: {settings.timezone}")
    if not settings.niche_keywords:
        console.print("No niche keywords yet: set them with postpilot config set niche_keywords \"a, b\".")
    console.print("Media folders PostPilot may read from:")
    for d in settings.allowed_media_dirs:
        console.print(f"  {d}")
    console.print("Every post needs human approval before it goes live (auto_approve is off).")
    console.print("Next: postpilot connect youtube --client-secret /path/to/client_secret.json")


KEY_STORES: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "youtube-trends": ("youtube_trends", [("api_key", "YouTube Data API key (for trend scans)")]),
    "reddit": (
        "reddit",
        [("client_id", "Reddit app client id"), ("client_secret", "Reddit app client secret")],
    ),
    "anthropic": ("anthropic", [("api_key", "Anthropic API key")]),
    "elevenlabs": ("elevenlabs", [("api_key", "ElevenLabs API key")]),
    "openverse": (
        "openverse",
        [("client_id", "Openverse client id"), ("client_secret", "Openverse client secret")],
    ),
}


def _ask_secret(label: str) -> str:
    value = getpass.getpass(f"{label} (input hidden): ").strip()
    if not value:
        _fail(f"No value entered for {label}; nothing was saved.")
    if len(value) > 1024 or any(c.isspace() for c in value):
        _fail(f"That does not look like a valid {label} (no spaces, under 1024 characters).")
    return value


def store_keys(name: str) -> str:
    """Prompt (no echo) for the keys a service needs and store them in the OS keychain."""
    from postpilot import secrets

    service, fields = KEY_STORES[name]
    values = [(key, _ask_secret(label)) for key, label in fields]
    try:
        for key, value in values:
            secrets.set_secret(service, value, key=key)
    except Exception as exc:
        _fail(q.scrub(f"Could not save to the keychain: {exc}"))
    return service


def _get_publisher(plat: Platform) -> Any:
    from postpilot.platforms.registry import get_publisher

    return get_publisher(plat)


@app.command()
def connect(
    platform: Annotated[
        str,
        typer.Argument(
            help="youtube, instagram, facebook, linkedin, x; or a key store: "
            "youtube-trends, reddit, anthropic, elevenlabs, openverse"
        ),
    ],
    client_secret: Annotated[
        Path | None,
        typer.Option("--client-secret", help="YouTube: path to your OAuth client_secret JSON (read once).")
    ] = None,
    enable_playlists: Annotated[
        bool,
        typer.Option(
            "--enable-playlists", help="YouTube: also ask for youtube.force-ssl (playlists, thumbnails)."
        ),
    ] = False,
    enable_comments: Annotated[
        bool,
        typer.Option("--enable-comments", help="YouTube: also ask for youtube.force-ssl (comment replies)."),
    ] = False,
    organization: Annotated[
        str | None,
        typer.Option(
            "--organization", help="LinkedIn: organization URN to post as, e.g. urn:li:organization:123."
        ),
    ] = None,
) -> None:
    """Run the platform's official sign-in, or save an API key; everything goes to your OS keychain."""
    name = platform.strip().lower()
    if name in KEY_STORES:
        service = store_keys(name)
        console.print(f"Saved {name} credentials in your OS keychain (service {service}).", style="green")
        return
    plat = _platforms([platform])[0]
    if (enable_playlists or enable_comments) and plat is not Platform.YOUTUBE:
        _fail("--enable-playlists and --enable-comments are YouTube options.")
    if client_secret is not None and plat is not Platform.YOUTUBE:
        _fail(f"{plat.value} does not use --client-secret. Run: postpilot connect {plat.value}")
    if organization is not None:
        if plat is not Platform.LINKEDIN:
            _fail("--organization is a LinkedIn option.")
        if not organization.startswith("urn:li:organization:") or not organization.split(":")[-1].isdigit():
            _fail("The organization must look like urn:li:organization:12345.")
    try:
        pub = _get_publisher(plat)
    except ImportError as exc:
        _fail(f"The {plat.value} connector is not available ({exc}).")
    args: list[Any] = []
    kwargs: dict[str, Any] = {}
    if client_secret is not None:
        path = client_secret.expanduser().resolve()
        if not path.is_file():
            _fail(f"File not found: {path}")
        args.append(path)
    if enable_playlists or enable_comments:
        kwargs["enable_playlists"] = True
    if organization is not None:
        kwargs["organization_urn"] = organization
    try:
        pub.connect(*args, **kwargs)
    except typer.Exit:
        raise
    except TypeError as exc:
        _fail(f"This {plat.value} connector does not accept those options ({exc}).")
    except Exception as exc:
        _fail(q.scrub(f"Could not connect {plat.value}: {exc}"))
    console.print(f"Connected {plat.value}. Tokens are in your OS keychain, not on disk.", style="green")


@app.command()
def status() -> None:
    """Show config, connected platforms and queue counts."""
    from postpilot import scheduler

    settings = _settings()
    console.print(f"PostPilot 360 {__version__}")
    cfg = config.config_path()
    console.print(f"Config: {cfg} ({'found' if cfg.exists() else 'not created'})")
    console.print(f"Region: {settings.region}   Timezone: {settings.timezone}")
    console.print("Media folders: " + ", ".join(str(d) for d in settings.allowed_media_dirs))
    console.print(f"MCP approval: {'on (needs a terminal code)' if settings.mcp_can_approve else 'off'}")
    if scheduler.is_paused():
        console.print("Scheduler: PAUSED (postpilot scheduler resume)", style="yellow")

    table = Table("Platform", "Connected", "Approval", "Default privacy")
    try:
        from postpilot.platforms.registry import get_publisher
    except ImportError:
        get_publisher = None  # type: ignore[assignment]
    problems: list[str] = []
    for plat in Platform:
        connected = "n/a"
        if get_publisher is not None:
            try:
                connected = "yes" if get_publisher(plat).is_connected() else "no"
            except Exception as exc:
                connected = "unknown (see below)"
                problems.append(f"{plat.value}: {q.scrub(str(exc), 300)}")
        approval: Text | str = (
            Text("AUTO (no review)", style="red") if settings.is_auto_approve(plat) else "human"
        )
        table.add_row(plat.value, connected, approval, settings.privacy_for(plat).value)
    console.print(table)
    for line in problems:
        err.print(line, style="yellow")

    counts: dict[str, int] = {}
    for item in q.list_items(limit=1000):
        counts[item.status.value] = counts.get(item.status.value, 0) + 1
    console.print("Queue: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "empty"))


def _radar() -> tuple[Callable[..., Any], Callable[..., Any]]:
    try:
        from postpilot.trends.radar import ideas_from_trends, scan
    except ImportError as exc:
        _fail(f"The trend radar is not available ({exc}).")
    return scan, ideas_from_trends


@app.command()
def trends(
    source: Annotated[
        list[str] | None, typer.Option("--source", "-s", help="youtube, google_trends, reddit")
    ] = None,
    limit: Annotated[int, typer.Option(min=1, max=200)] = 20,
    niche_only: Annotated[
        bool, typer.Option("--niche-only", help="Only topics matching your niche keywords.")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Scan trending topics for your region."""
    settings = _settings()
    scan, _ideas = _radar()
    kwargs: dict[str, Any] = {"niche": settings.niche_keywords, "region": settings.region, "limit": limit,
                              "niche_only": niche_only}
    result = scan(source, **kwargs) if source else scan(**kwargs)
    items = result.items
    errors = result.errors or {}
    if as_json:
        _print_json({"items": items, "errors": errors})
        return
    table = Table("#", "Score", "Source", "Topic")
    for i, item in enumerate(items, 1):
        table.add_row(str(i), f"{item.score:.2f}", item.source, item.title)
    console.print(table)
    for name, msg in errors.items():
        err.print(f"{name} skipped: {q.scrub(str(msg), 200)}", style="yellow")


@app.command()
def ideas(
    limit: Annotated[int, typer.Option(help="How many trends to consider.")] = 30,
    max_ideas: Annotated[int, typer.Option("--max", min=1, max=50)] = 5,
    notes: Annotated[str, typer.Option(help="Brand notes to steer the ideas.")] = "",
    niche_only: Annotated[
        bool, typer.Option("--niche-only", help="Only ideas from trends that match your niche keywords.")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Turn current trends into content ideas for your niche."""
    settings = _settings()
    scan, make_ideas = _radar()
    result = scan(niche=settings.niche_keywords, region=settings.region, limit=limit, niche_only=niche_only)
    out = make_ideas(result.items, settings.niche_keywords, notes or settings.brand_name, max_ideas=max_ideas)
    if as_json:
        _print_json(out)
        return
    for i, idea in enumerate(out, 1):
        console.print(f"{i}. {idea.topic}", style="bold")
        console.print(f"   Angle: {idea.angle}")
        console.print(f"   Why now: {idea.why_now}")
        if getattr(idea, "niche_hits", None):
            console.print(f"   Niche: {', '.join(idea.niche_hits)} (relevance {idea.relevance:.2f})")
        if idea.formats:
            console.print(f"   Formats: {', '.join(idea.formats)}")


def build_drafts(video: Path, platforms: list[Platform], notes: str, title: str = "") -> list[PostDraft]:
    """Ask the content writer for one draft per platform."""
    try:
        from postpilot.content.writer import drafts_from_video
    except ImportError as exc:
        raise FeatureUnavailable(f"The content writer is not available ({exc}).") from exc
    settings = config.get_settings()
    result = drafts_from_video(video, notes=notes, platforms=platforms, title=title or None,
                               allowed_dirs=settings.allowed_media_dirs)
    drafts = list(result.values()) if isinstance(result, dict) else list(result)
    out = []
    for d in drafts:
        if not isinstance(d, PostDraft):
            continue
        if d.media_path is None:
            d = d.model_copy(update={"media_path": video})
        if "privacy" not in d.model_fields_set:
            d = d.model_copy(update={"privacy": settings.privacy_for(d.platform)})
        out.append(d)
    return out


def _schedule(value: str | None) -> Any:
    """Parse --schedule (ISO 8601; no offset = your configured time zone)."""
    if not value:
        return None
    from postpilot.timeutil import TimeParseError, parse_dt

    try:
        return parse_dt(value)
    except TimeParseError as exc:
        _fail(str(exc))


ScheduleOpt = Annotated[
    str | None,
    typer.Option(
        "--schedule",
        help="Publish time, ISO 8601, e.g. 2027-01-05T18:30 (your time zone) or 2027-01-05T13:00Z.",
    ),
]


@app.command()
def draft(
    video: Annotated[Path, typer.Argument(help="Video file inside an allowed media folder.")],
    platform: Annotated[
        list[str] | None, typer.Option("--platform", "-p", help="Repeat or comma-separate. Default: all.")
    ] = None,
    notes: Annotated[str, typer.Option(help="What the video shows; used to write the copy.")] = "",
    title: Annotated[str, typer.Option(help="Working title.")] = "",
    text: Annotated[
        str | None, typer.Option("--text", help="Use this caption on every platform.")
    ] = None,
    submit: Annotated[bool, typer.Option("--submit", help="Put the drafts in the approval queue.")] = False,
    schedule: ScheduleOpt = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Write titles, captions and hashtags for a video, per platform."""
    path = _media(video)
    plats = _platforms(platform)
    when = _schedule(schedule)
    try:
        drafts = build_drafts(path, plats, notes, title)
    except FeatureUnavailable as exc:
        _fail(str(exc))
    if when is not None:
        drafts = [d.model_copy(update={"schedule_at": when}) for d in drafts]
    if text is not None:
        drafts = [d.model_copy(update={"text": text}) for d in drafts]
    if as_json and not submit:
        _print_json(drafts)
        return
    for d in drafts:
        console.rule(d.platform.value)
        if d.title:
            console.print(d.title, style="bold")
        console.print(d.text)
        if d.tags:
            console.print(f"Tags: {', '.join(d.tags)}")
    if submit:
        for d in drafts:
            try:
                item = q.submit(d, submitted_by=_default_user())
            except q.QueueError as exc:
                err.print(f"{d.platform.value}: {exc}", style="yellow")
                continue
            console.print(f"Queued #{item.id} for {d.platform.value} ({item.status.value}).")


def run_variants(fn: Callable[..., Any], path: Path, target: Path, targets: list[str],
                 settings: config.Settings) -> Any:
    kwargs: dict[str, Any] = {"out_dir": target, "allowed_dirs": config.allowed_roots(settings)}
    if targets:
        kwargs["targets"] = targets
    try:
        return fn(path, **kwargs)
    except Exception as exc:
        raise FeatureFailed(q.scrub(f"Could not make variants: {exc}")) from exc


@app.command()
def variants(
    video: Annotated[Path, typer.Argument(help="Source video inside an allowed media folder.")],
    preset: Annotated[
        list[str] | None,
        typer.Option("--preset", help="e.g. youtube_master, vertical, square, instagram_reel, x_video."),
    ] = None,
    out_dir: Annotated[
        Path | None, typer.Option("--out", help="Output folder (must be inside an allowed folder).")
    ] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Cut platform-ready versions of a video with ffmpeg."""
    path = _media(video)
    settings = _settings()
    target = out_dir or settings.media_output_dir
    try:
        target = config.assert_allowed(target, settings, must_exist=False)
    except config.PathNotAllowedError as exc:
        _fail(str(exc))
    try:
        from postpilot.media.transcode import make_variants
    except ImportError as exc:
        _fail(f"The transcoder is not available ({exc}).")
    target.mkdir(parents=True, exist_ok=True)
    targets = [p.strip() for v in preset or [] for p in v.split(",") if p.strip()]
    try:
        result = run_variants(make_variants, path, target, targets, settings)
    except FeatureFailed as exc:
        _fail(str(exc))
    if as_json:
        _print_json(result)
        return
    items = result.items() if isinstance(result, dict) else enumerate(result)
    for name, value in items:
        console.print(f"{name}: {getattr(value, 'path', value)}")


@app.command()
def analytics(
    platform: Annotated[list[str] | None, typer.Option("--platform", "-p")] = None,
    days: Annotated[int, typer.Option(min=1, max=365)] = 28,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Pull basic performance numbers for published posts."""
    plats = _platforms(platform)
    try:
        from postpilot.analytics.summary import collect_summary, format_summary
    except ImportError as exc:
        _fail(f"Analytics are not available ({exc}).")
    try:
        metrics = collect_summary(days=days, platforms=plats)
    except Exception as exc:
        _fail(q.scrub(f"Analytics failed: {exc}"))
    if as_json:
        _print_json(metrics)
        return
    console.print(format_summary(metrics))


# Draft.extra keys that change what a platform does when it publishes. They are shown in
# 'queue show' and the MCP item view so the approver sees them.
PUBLISH_EXTRA_KEYS = (
    "share_to_feed",
    "thumb_offset_ms",
    "collaborators",
    "location_id",
    "notify_subscribers",
    "default_language",
    "default_audio_language",
    "long_video",
    "author",
    "max_chars",
)


def _local_time(when: Any) -> str:
    """A datetime in the configured time zone with its name, e.g. 2027-01-05 18:30 (Asia/Kolkata)."""
    if when is None:
        return "-"
    from postpilot.timeutil import configured_zone, to_aware

    tz = configured_zone()
    local = to_aware(when).astimezone(tz)
    return f"{local:%Y-%m-%d %H:%M} ({getattr(tz, 'key', None) or local.tzname()})"


def publish_extras(draft: PostDraft) -> dict[str, Any]:
    """The publish-affecting ``extra`` fields of a draft (see PUBLISH_EXTRA_KEYS)."""
    extra = draft.extra or {}
    return {k: extra[k] for k in PUBLISH_EXTRA_KEYS if k in extra}


def _show_item(item: q.QueueItem) -> None:
    d = item.draft
    head = f"#{item.id} {item.platform.value} {item.item_type}  status: {item.status.value}"
    console.print(head, style="bold")
    if item.held:
        console.print("ON HOLD: nothing will publish it until 'postpilot queue unhold'.", style="yellow")
    if item.status is q.Status.NEEDS_CHECK:
        console.print(
            "NEEDS CHECK: the platform may already have this post. Look at the account first.", style="red"
        )
    if item.item_type == "reply":
        console.print(f"Replying to {d.extra.get('comment_author') or 'comment'} "
                      f"({d.extra.get('reply_to_id')}): {d.extra.get('comment_text', '')}")
        console.print(f"Drafted by: {d.extra.get('drafted_by', 'human')}")
    console.print(f"Media: {d.media_path or '-'}")
    if d.thumbnail_path:
        console.print(f"Thumbnail: {d.thumbnail_path}")
    if d.title:
        console.print(f"Title: {d.title}")
    scheduled = f"  Scheduled: {_local_time(d.schedule_at)}" if d.schedule_at else ""
    console.print(f"Privacy: {d.privacy.value}{scheduled}")
    console.print(d.text or "(no text)")
    if d.tags:
        console.print(f"Tags: {', '.join(d.tags)}")
    if d.playlist_id:
        console.print(f"Playlist: {d.playlist_id}")
    if d.made_for_kids:
        console.print("Made for kids: yes")
    if d.contains_synthetic_media:
        console.print("Synthetic media flag: on")
    if d.ai_usage.value != "none":
        console.print(f"AI usage: {d.ai_usage.value}")
    if d.asci_label:
        console.print(f"ASCI label: {d.asci_label}")
    if d.rights_ids:
        console.print(f"Rights: {', '.join(d.rights_ids)}")
    if d.reply_link:
        console.print(f"Reply link: {d.reply_link}")
    for key, value in publish_extras(d).items():
        console.print(f"Option {key}: {value}")
    for step in d.manual_steps:
        console.print(f"Manual step: {step}")
    console.print(f"Fingerprint: {item.fingerprint[:16]}")
    if item.approved_by:
        console.print(f"Approved by {item.approved_by} at {_local_time(item.approved_at)}")
    if item.url:
        console.print(f"URL: {item.url}")
    if item.result_message:
        console.print(f"Result: {item.result_message}")


@queue_app.command("ls")
def queue_ls(
    status_filter: Annotated[
        str | None, typer.Option("--status", help="pending, approved, published, failed, needs_check...")
    ] = None,
    platform: Annotated[str | None, typer.Option("--platform")] = None,
    limit: Annotated[int, typer.Option(min=1, max=1000)] = 50,
    item_type: Annotated[str | None, typer.Option("--type", help="post or reply")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List queued posts, newest first."""
    try:
        items = q.list_items(status=status_filter, platform=platform, limit=limit, item_type=item_type)
    except ValueError as exc:
        _fail(str(exc))
    if as_json:
        _print_json(items)
        return
    table = Table("ID", "Platform", "Type", "Status", "Title / text", "Approved by")
    for it in items:
        label = it.draft.title or (it.draft.text.splitlines()[0] if it.draft.text else "")
        state = it.status.value + (" (held)" if it.held else "")
        table.add_row(str(it.id), it.platform.value, it.item_type, state, label[:60], it.approved_by or "")
    console.print(table)


@queue_app.command("show")
def queue_show(item_id: int) -> None:
    """Show one queued post in full, with its QA report."""
    try:
        item = q.get(item_id)
    except q.QueueError as exc:
        _fail(str(exc))
    _show_item(item)
    _show_qa(item)


def _show_qa(item: q.QueueItem) -> Any:
    try:
        report = q.run_qa(item.draft)
    except Exception as exc:  # QA must never hide the item itself
        err.print(f"QA could not run: {q.scrub(str(exc), 200)}", style="yellow")
        return None
    console.print(Text(visible(report.to_text()), style="green" if report.ok else "red"))
    return report


@queue_app.command("submit")
def queue_submit_cmd(
    platform: Annotated[str, typer.Argument(help="youtube, instagram, facebook, linkedin or x")],
    text: Annotated[str, typer.Option("--text", "-t", help="Caption, description or post body.")],
    media: Annotated[
        Path | None, typer.Option("--media", "-m", help="Media file in an allowed folder.")
    ] = None,
    title: Annotated[str, typer.Option(help="YouTube title.")] = "",
    tag: Annotated[list[str] | None, typer.Option("--tag", help="YouTube tag. Repeat.")] = None,
    privacy: Annotated[str | None, typer.Option(help="public, unlisted or private.")] = None,
    thumbnail: Annotated[Path | None, typer.Option("--thumbnail", help="Thumbnail image.")] = None,
    schedule: ScheduleOpt = None,
) -> None:
    """Add one post to the approval queue as pending."""
    from postpilot.models import Privacy

    plat = _platforms([platform])[0]
    settings = _settings()
    try:
        priv = Privacy(privacy) if privacy else settings.privacy_for(plat)
    except ValueError:
        _fail("privacy must be public, unlisted or private")
    draft_obj = PostDraft(
        platform=plat,
        text=text,
        title=title,
        tags=list(tag or []),
        privacy=priv,
        media_path=_media(media) if media else None,
        thumbnail_path=_media(thumbnail) if thumbnail else None,
        schedule_at=_schedule(schedule),
    )
    try:
        item = q.submit(draft_obj, submitted_by=_default_user())
    except q.QueueError as exc:
        _fail(str(exc))
    console.print(
        f"Queued #{item.id} for {plat.value} ({item.status.value}). Review: postpilot queue show {item.id}"
    )


@queue_app.command("approve")
def queue_approve(
    item_id: int,
    by: Annotated[
        str | None, typer.Option("--by", help="Your name, recorded in the audit log. Default: OS user.")
    ] = None,
    override: Annotated[
        str | None,
        typer.Option(
            "--override", help="Approve despite blocking QA issues; the reason goes to the audit log."
        ),
    ] = None,
) -> None:
    """Approve a post after reading it and its QA report. Needs a person at a terminal."""
    _human_terminal("approve")
    confirmed_not_live = False
    try:
        item = q.get(item_id)
        _show_item(item)
        report = _show_qa(item)
        if report is not None and not report.ok and override is None:
            _fail("QA found blocking issues. Fix the draft and submit it again, or approve with "
                  f'--override "<reason>": postpilot queue approve {item_id} --override "..."')
        if item.status is q.Status.NEEDS_CHECK:
            console.print(
                f"Open {item.platform.value} and check that this post is NOT live before you continue.",
                style="red",
            )
            typed = typer.prompt(f"Type '{q.CONFIRM_NOT_LIVE}' to continue", default="", show_default=False)
            if typed.strip().lower() != q.CONFIRM_NOT_LIVE:
                console.print("Not approved.")
                raise typer.Exit(1)
            confirmed_not_live = True
        if not typer.confirm("Approve this post for publishing?"):
            console.print("Not approved.")
            raise typer.Exit(1)
        item = q.approve(
            item_id, by or _default_user(), channel="cli", override_reason=override,
            confirmed_not_live=confirmed_not_live,
        )
    except q.QueueError as exc:
        _fail(str(exc))
    console.print(
        f"Approved #{item.id} by {item.approved_by}. Publish with: postpilot queue publish {item.id}",
        style="green",
    )


@queue_app.command("code")
def queue_code(item_id: int) -> None:
    """Print the 6-digit code that lets Claude approve this one item over MCP (terminal only)."""
    _human_terminal("show an approval code")
    from postpilot import approval

    try:
        item = q.get(item_id)
    except q.QueueError as exc:
        _fail(str(exc))
    if not _settings().mcp_can_approve:
        _fail("MCP approval is off (mcp_can_approve = false). Approve here with: "
              f"postpilot queue approve {item_id}")
    _show_item(item)
    _show_qa(item)
    if not typer.confirm("Read the post above. Show the approval code for it?"):
        raise typer.Exit(1)
    try:
        code = approval.approval_code(item.id, item.fingerprint)
    except Exception as exc:
        _fail(q.scrub(f"Could not read the approval key from the keychain: {exc}"))
    q.unlock_approval_codes(_default_user())
    console.print(f"Approval code for #{item.id}: {code}", style="bold")
    console.print("It works for this exact content only. Give it to Claude only if you approve this post.")


@queue_app.command("reject")
def queue_reject(
    item_id: int,
    reason: Annotated[str, typer.Option("--reason", "-r")] = "",
    by: Annotated[str | None, typer.Option("--by")] = None,
) -> None:
    """Reject a post so it can never be published."""
    try:
        item = q.reject(item_id, by or _default_user(), reason, channel="cli")
    except q.QueueError as exc:
        _fail(str(exc))
    console.print(f"Rejected #{item.id}.")


@queue_app.command("hold")
def queue_hold(
    item_id: int,
    reason: Annotated[str, typer.Option("--reason", "-r")] = "",
    by: Annotated[str | None, typer.Option("--by")] = None,
) -> None:
    """Put a post on hold: nothing publishes it and the scheduler skips it."""
    try:
        item = q.set_hold(item_id, by or _default_user(), True, reason)
    except q.QueueError as exc:
        _fail(str(exc))
    console.print(f"#{item.id} is on hold. Release it with: postpilot queue unhold {item.id}")


@queue_app.command("unhold")
def queue_unhold(item_id: int, by: Annotated[str | None, typer.Option("--by")] = None) -> None:
    """Release a post from hold."""
    try:
        item = q.set_hold(item_id, by or _default_user(), False)
    except q.QueueError as exc:
        _fail(str(exc))
    console.print(f"#{item.id} is no longer on hold.")


@queue_app.command("recover")
def queue_recover(item_id: int, by: Annotated[str | None, typer.Option("--by")] = None) -> None:
    """Move a post stuck in 'publishing' for 15+ minutes to 'needs_check' (terminal only)."""
    _human_terminal("recover a publishing item")
    try:
        item = q.recover(item_id, by or _default_user())
    except q.QueueError as exc:
        _fail(str(exc))
    err.print(
        f"#{item.id} is now needs_check. The post may or may not be live on {item.platform.value}: check the "
        f"account, then re-approve (postpilot queue approve {item.id}) or reject it.",
        style="yellow",
    )


@queue_app.command("publish")
def queue_publish(
    item_id: int,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Skip the confirmation prompt.")] = False,
    now: Annotated[
        bool,
        typer.Option("--now", help="Instagram, LinkedIn, X: publish before the item's schedule_at time."),
    ] = False,
) -> None:
    """Publish an approved post through the platform's official API."""
    if now:
        _human_terminal("publish ahead of schedule")
    try:
        item = q.get(item_id)
        if not yes and not typer.confirm(f"Publish #{item.id} to {item.platform.value} now?"):
            raise typer.Exit(1)
        item = q.publish(item_id, actor=_default_user(), allow_early=now)
    except q.QueueError as exc:
        _fail(str(exc))
    if item.status is q.Status.PUBLISHED:
        console.print(f"Published #{item.id} {item.url or item.remote_id or ''}", style="green")
    elif item.status is q.Status.NEEDS_CHECK:
        _fail(f"Publishing #{item.id} may or may not have worked: {item.result_message}. Check "
              f"{item.platform.value} before doing anything else.")
    else:
        _fail(f"Publishing #{item.id} failed: {item.result_message}")


@queue_app.command("log")
def queue_log(
    item_id: Annotated[int | None, typer.Argument()] = None,
    limit: Annotated[int, typer.Option()] = 50,
) -> None:
    """Show the audit log (all items, or one)."""
    for rec in q.audit_log(item_id, limit=limit):
        console.print(f"{rec['ts']}  #{rec['item_id']}  {rec['action']:<16} {rec['actor']}  {rec['detail']}")


# ---------------------------------------------------------------- config


@config_app.command("show")
def config_show() -> None:
    """Print the current settings (no secrets are stored in config.toml)."""
    settings = _settings()
    console.print(f"# {config.config_path()}")
    console.print(settings.to_toml())


@config_app.command("set")
def config_set(
    key: Annotated[str, typer.Argument(help="e.g. region, timezone, niche_keywords, auto_approve.youtube")],
    value: Annotated[str, typer.Argument(help='e.g. IN, Asia/Kolkata, "led, expo", true')],
) -> None:
    """Change one setting. auto_approve and mcp_can_approve need a person at a terminal."""
    head = key.strip().split(".", 1)[0]
    if head in config.GATE_KEYS:
        _human_terminal(f"change {head}")
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "on"}:
            warning = (
                "auto_approve lets posts go live with NO human review."
                if head == "auto_approve"
                else "mcp_can_approve lets Claude approve a post when you give it the code from "
                "'postpilot queue code'."
            )
            console.print(warning, style="red")
            if not typer.confirm(f"Set {key} = {value}?"):
                raise typer.Exit(1)
    try:
        config.set_value(key, value)
    except config.ConfigError as exc:
        _fail(str(exc))
    if head in config.GATE_KEYS:
        with q._connect() as conn, q._tx(conn):
            q._audit(conn, None, "config_set", _default_user(), key=key, value=value.strip()[:40])
    config.reload_settings()
    console.print(f"Set {key} = {value} in {config.config_path()}")


def _register_studio() -> None:
    from postpilot.cli_ops import register as register_ops
    from postpilot.cli_studio import register

    register(app)
    register_ops(app)
    from postpilot.music.cli import register as register_music

    register_music(app)


_register_studio()


if __name__ == "__main__":  # pragma: no cover
    app()
