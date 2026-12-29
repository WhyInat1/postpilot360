"""User settings, loaded from POSTPILOT_HOME/config.toml (default ~/.postpilot).

The settings file holds preferences only. Tokens and API keys never go here;
they live in the OS keychain through ``postpilot.secrets``.
"""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

import tomli_w
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from postpilot.errors import PostPilotError
from postpilot.models import Platform, Privacy

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

HOME_ENV = "POSTPILOT_HOME"
CONFIG_NAME = "config.toml"

# No built-in niche: the trend radar scores topics against the keywords you set with
# ``postpilot init --niche`` (or ``niche_keywords`` in config.toml).
DEFAULT_NICHE: list[str] = []
DEFAULT_REGION = "US"  # used when the time zone says nothing about the country
DEFAULT_TIMEZONE = "UTC"  # used when the machine's time zone cannot be read

# Time zone -> two-letter country, for a sensible default region. Unknown zones give US.
TZ_REGION = {
    "Asia/Kolkata": "IN", "Asia/Calcutta": "IN", "Asia/Dubai": "AE", "Asia/Muscat": "OM",
    "Asia/Qatar": "QA", "Asia/Riyadh": "SA", "Asia/Bahrain": "BH", "Asia/Kuwait": "KW",
    "Asia/Karachi": "PK", "Asia/Dhaka": "BD", "Asia/Kathmandu": "NP", "Asia/Colombo": "LK",
    "Asia/Singapore": "SG", "Asia/Kuala_Lumpur": "MY", "Asia/Jakarta": "ID", "Asia/Bangkok": "TH",
    "Asia/Manila": "PH", "Asia/Hong_Kong": "HK", "Asia/Shanghai": "CN", "Asia/Tokyo": "JP",
    "Asia/Seoul": "KR", "Asia/Jerusalem": "IL", "Europe/London": "GB", "Europe/Dublin": "IE",
    "Europe/Paris": "FR", "Europe/Berlin": "DE", "Europe/Madrid": "ES", "Europe/Rome": "IT",
    "Europe/Amsterdam": "NL", "Europe/Brussels": "BE", "Europe/Zurich": "CH", "Europe/Vienna": "AT",
    "Europe/Stockholm": "SE", "Europe/Oslo": "NO", "Europe/Copenhagen": "DK", "Europe/Helsinki": "FI",
    "Europe/Warsaw": "PL", "Europe/Lisbon": "PT", "Europe/Istanbul": "TR", "Europe/Moscow": "RU",
    "Africa/Cairo": "EG", "Africa/Lagos": "NG", "Africa/Nairobi": "KE", "Africa/Johannesburg": "ZA",
    "Australia/Sydney": "AU", "Australia/Melbourne": "AU", "Australia/Perth": "AU",
    "Pacific/Auckland": "NZ", "America/Toronto": "CA", "America/Vancouver": "CA",
    "America/Mexico_City": "MX", "America/Sao_Paulo": "BR", "America/Argentina/Buenos_Aires": "AR",
    "America/Bogota": "CO", "America/Lima": "PE", "America/Santiago": "CL",
}


def detect_timezone() -> str:
    """The machine's IANA time zone: $TZ, then /etc/localtime, then tzlocal if installed, else UTC."""
    from postpilot.timeutil import TimeParseError, zone

    def valid(name: str | None) -> str | None:
        if not name:
            return None
        name = name.strip().lstrip(":")
        try:
            zone(name)
        except TimeParseError:
            return None
        return name

    found = valid(os.environ.get("TZ"))
    if found:
        return found
    localtime = Path("/etc/localtime")
    try:
        if localtime.is_symlink():
            target = str(localtime.resolve())
            if "zoneinfo/" in target:
                found = valid(target.split("zoneinfo/", 1)[1])
                if found:
                    return found
    except OSError:  # pragma: no cover
        pass
    try:  # pragma: no cover - optional package
        import tzlocal  # type: ignore[import-not-found]

        found = valid(str(tzlocal.get_localzone_name()))
        if found:
            return found
    except Exception:  # noqa: BLE001, S110 - tzlocal is optional  # nosec B110
        pass
    return DEFAULT_TIMEZONE


def region_for_timezone(tz: str) -> str:
    """Country code for a time zone (``Asia/Kolkata`` -> ``IN``); ``US`` when unknown."""
    if tz in TZ_REGION:
        return TZ_REGION[tz]
    if tz.startswith("America/") and tz not in TZ_REGION:
        return "US"
    return DEFAULT_REGION

# Settings that weaken the approval gate. They can only be changed by a person at a terminal
# (``postpilot config set``); the Claude Code plugin hook also blocks edits to config.toml.
GATE_KEYS = frozenset({"auto_approve", "mcp_can_approve", "allowed_media_dirs", "output_dir"})


class ConfigError(PostPilotError, RuntimeError):
    """Raised when the config file is missing, unreadable or invalid."""


def readable_errors(exc: ValidationError) -> str:
    """One line per problem, without pydantic's internal codes and documentation links."""
    lines = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err.get("loc", ())) or "value"
        msg = str(err.get("msg", "invalid value")).removeprefix("Value error, ")
        lines.append(f"  {where}: {msg}")
    return "\n".join(lines)


class PathNotAllowedError(PostPilotError, PermissionError):
    """Raised when a media path is outside every allowed directory."""


def postpilot_home() -> Path:
    """Directory for config, queue and audit log. Override with POSTPILOT_HOME."""
    raw = os.environ.get(HOME_ENV)
    base = Path(raw).expanduser() if raw else Path.home() / ".postpilot"
    return base.resolve()


def config_path() -> Path:
    return postpilot_home() / CONFIG_NAME


def _default_media_dir() -> Path:
    return postpilot_home() / "media"


def _check_root(path: Path) -> Path:
    """A media folder may not be a filesystem root or your whole home folder."""
    if path == Path(path.anchor) or path.parent == path:
        raise ValueError(f"{path} is a whole drive; pick a media folder instead")
    if path == Path.home().resolve():
        raise ValueError(f"{path} is your whole home folder; pick a media folder inside it")
    return path


def _all_platforms(value: bool) -> dict[Platform, bool]:
    return {p: value for p in Platform}


class BrandKitConfig(BaseModel):
    """The optional ``[brand_kit]`` table in config.toml.

    Visual keys feed the design renderers (``postpilot.design.brand``); the word lists
    feed the brand-voice part of the QA check. Every key is optional. Unknown keys are
    refused so a typo does not silently switch a rule off.
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    handle: str | None = None
    primary: str | None = None
    secondary: str | None = None
    accent: str | None = None
    background: str | None = None
    text: str | None = None
    heading_font: str | None = None
    body_font: str | None = None
    logo_path: Path | None = None
    banned_words: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    confidential_terms: list[str] = Field(default_factory=list)
    require_full_name: bool = True
    max_emojis: int | None = Field(default=None, ge=0)


class Settings(BaseModel):
    """Everything a user can set in config.toml."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    allowed_media_dirs: list[Path] = Field(default_factory=lambda: [_default_media_dir()])
    output_dir: Path | None = None
    niche_keywords: list[str] = Field(default_factory=lambda: list(DEFAULT_NICHE))
    brand_name: str = ""
    brand_footer: str = ""
    contact_block: str = ""
    default_privacy: dict[Platform, Privacy] = Field(
        default_factory=lambda: {
            Platform.YOUTUBE: Privacy.PRIVATE,
            Platform.INSTAGRAM: Privacy.PUBLIC,
            Platform.FACEBOOK: Privacy.PUBLIC,
            Platform.LINKEDIN: Privacy.PUBLIC,
            Platform.X: Privacy.PUBLIC,
        }
    )
    auto_approve: dict[Platform, bool] = Field(default_factory=lambda: _all_platforms(False))
    mcp_can_approve: bool = False  # True: queue_approve works, but only with a terminal code
    reddit_subreddits: list[str] | None = None
    listening_terms: list[str] = Field(default_factory=list)  # brand names, product names, hashtags
    listening_feeds: list[str] = Field(default_factory=list)  # RSS/Atom URLs, e.g. Google Alerts feeds
    anthropic_model: str | None = None
    brand_kit: BrandKitConfig | None = None
    graph_api_version: str = "v26.0"
    linkedin_version: str = "202605"
    region: str = Field(default_factory=lambda: region_for_timezone(detect_timezone()))
    timezone: str = Field(default_factory=detect_timezone)
    media_qa: bool = True  # run loudness, black/freeze, A/V, size and duplicate checks in qa_check
    hd_only: bool = False  # YouTube: block uploads under 1080p or far under the recommended bitrate

    @field_validator("allowed_media_dirs", mode="after")
    @classmethod
    def _resolve_dirs(cls, dirs: list[Path]) -> list[Path]:
        return [_check_root(Path(d).expanduser().resolve()) for d in dirs]

    @field_validator("output_dir", mode="after")
    @classmethod
    def _resolve_output(cls, value: Path | None) -> Path | None:
        return _check_root(Path(value).expanduser().resolve()) if value is not None else None

    @field_validator("default_privacy", mode="after")
    @classmethod
    def _fill_privacy(cls, value: dict[Platform, Privacy]) -> dict[Platform, Privacy]:
        def fallback(p: Platform) -> Privacy:
            return Privacy.PRIVATE if p is Platform.YOUTUBE else Privacy.PUBLIC

        return {p: value.get(p, fallback(p)) for p in Platform}

    @field_validator("auto_approve", mode="after")
    @classmethod
    def _fill_auto(cls, value: dict[Platform, bool]) -> dict[Platform, bool]:
        return {p: bool(value.get(p, False)) for p in Platform}

    @field_validator("listening_feeds")
    @classmethod
    def _check_feeds(cls, value: list[str]) -> list[str]:
        for url in value:
            if not url.lower().startswith(("https://", "http://")):
                raise ValueError(f"listening_feeds must be http(s) URLs, not {url[:60]!r}")
        return value

    @field_validator("region")
    @classmethod
    def _check_region(cls, value: str) -> str:
        value = value.strip().upper()
        if len(value) != 2 or not value.isalpha():
            raise ValueError("region must be a two-letter country code, for example IN or US")
        return value

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        from postpilot.timeutil import TimeParseError, zone

        try:
            zone(value)
        except TimeParseError as exc:
            raise ValueError(str(exc)) from None
        return value

    @field_validator("linkedin_version")
    @classmethod
    def _check_li_version(cls, value: str) -> str:
        if len(value) != 6 or not value.isdigit():
            raise ValueError("linkedin_version must look like yyyymm, for example 202605")
        return value

    @field_validator("graph_api_version")
    @classmethod
    def _check_graph_version(cls, value: str) -> str:
        if not value.startswith("v") or not value[1:].replace(".", "").isdigit():
            raise ValueError("graph_api_version must look like v26.0")
        return value

    @property
    def contact_footer(self) -> str:
        """brand_footer and contact_block joined; appended to descriptions by the writer."""
        parts = [p.strip() for p in (self.brand_footer, self.contact_block) if p and p.strip()]
        return "\n\n".join(parts)

    @property
    def niche(self) -> list[str]:
        """Alias used by the trend radar."""
        return self.niche_keywords

    @property
    def media_output_dir(self) -> Path:
        """Where generated variants go. Defaults to <first allowed dir>/postpilot-out."""
        if self.output_dir is not None:
            return self.output_dir
        return self.allowed_media_dirs[0] / "postpilot-out"

    def is_auto_approve(self, platform: Platform | str) -> bool:
        return self.auto_approve.get(Platform(platform), False)

    def privacy_for(self, platform: Platform | str) -> Privacy:
        return self.default_privacy[Platform(platform)]

    def to_toml(self) -> str:
        data = self.model_dump(mode="json", exclude_none=True)
        return tomli_w.dumps(data)


def load_settings(path: Path | None = None) -> Settings:
    """Read settings from disk. A missing file gives the defaults."""
    path = path or config_path()
    if not path.is_file():
        return Settings()
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"Could not read {path}: {exc}") from exc
    try:
        return Settings.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"Invalid settings in {path}:\n{readable_errors(exc)}") from None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings. Call ``reload_settings()`` after editing the file."""
    return load_settings()


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()


def _secure_mkdir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(0o700)
    except OSError:  # pragma: no cover - e.g. some network filesystems
        pass


def init_config(
    media_dirs: list[Path] | None = None,
    niche_keywords: list[str] | None = None,
    overwrite: bool = False,
    region: str | None = None,
    timezone: str | None = None,
) -> Path:
    """Create POSTPILOT_HOME and a starter config.toml. Returns the config path.

    An existing file is left alone unless ``overwrite`` is true.
    """
    home = postpilot_home()
    _secure_mkdir(home)
    path = home / CONFIG_NAME
    if path.exists() and not overwrite:
        return path

    kwargs: dict[str, object] = {}
    if media_dirs:
        kwargs["allowed_media_dirs"] = media_dirs
    if niche_keywords:
        kwargs["niche_keywords"] = niche_keywords
    if region:
        kwargs["region"] = region
    if timezone:
        kwargs["timezone"] = timezone
    try:
        settings = Settings(**kwargs)
    except ValidationError as exc:
        raise ConfigError(f"Invalid settings:\n{readable_errors(exc)}") from None
    for d in settings.allowed_media_dirs:
        if d == _default_media_dir():
            _secure_mkdir(d)

    _write_settings(path, settings)
    return path


_HEADER = (
    "# PostPilot 360 settings. Tokens and keys are NOT stored here; they live in your\n"
    "# OS keychain. auto_approve skips the human approval step for a platform. Leave it\n"
    "# false unless you accept that anything submitted can go live without review.\n"
    "# Change auto_approve and mcp_can_approve with 'postpilot config set' in a terminal.\n\n"
)


def _write_settings(path: Path, settings: Settings) -> None:
    """Write config.toml atomically with owner-only permissions."""
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(_HEADER + settings.to_toml())
    os.replace(tmp, path)
    get_settings.cache_clear()


def _parse_value(raw: str) -> object:
    """Turn command-line text into a TOML value: true/false, numbers, [a, b] lists, else text."""
    text = raw.strip()
    low = text.lower()
    if low in {"true", "yes", "on"}:
        return True
    if low in {"false", "no", "off"}:
        return False
    if text.startswith("[") and text.endswith("]"):
        return [part.strip().strip("'\"") for part in text[1:-1].split(",") if part.strip()]
    return text


def set_value(key: str, raw: str, path: Path | None = None) -> Settings:
    """Change one setting in config.toml and return the new settings.

    ``key`` is a top-level name (``region``) or ``table.name`` (``auto_approve.youtube``,
    ``brand_kit.primary``). The whole file is validated before it is written, so a typo or a
    bad value never leaves a broken config behind. Callers decide who may change what; the
    CLI only allows :data:`GATE_KEYS` from a person at a terminal.
    """
    path = path or config_path()
    current = load_settings(path)
    data = current.model_dump(mode="json", exclude_none=True)
    head, _, tail = key.strip().partition(".")
    if head not in Settings.model_fields:
        raise ConfigError(f"Unknown setting {head!r}.")
    value = _parse_value(raw)
    if tail:
        table = data.get(head)
        if table is None:
            table = {}
        if not isinstance(table, dict):
            raise ConfigError(f"{head} is not a table; set it as {head} = <value>.")
        table[tail] = value
        data[head] = table
    else:
        field = Settings.model_fields[head]
        if "list" in str(field.annotation) and not isinstance(value, list):
            value = [part.strip() for part in str(value).split(",") if part.strip()]
        data[head] = value
    try:
        settings = Settings.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"Invalid value for {key}:\n{readable_errors(exc)}") from None
    _secure_mkdir(path.parent)
    _write_settings(path, settings)
    return settings


def allowed_roots(settings: Settings | None = None) -> list[Path]:
    """Every folder PostPilot may read media from or write to: allowed_media_dirs plus output_dir."""
    settings = settings or get_settings()
    roots = list(settings.allowed_media_dirs)
    if settings.output_dir is not None and settings.output_dir not in roots:
        roots.append(settings.output_dir)
    return roots


def _inside(path: Path, root: Path) -> bool:
    return path == root or path.is_relative_to(root)


def check_inside(
    path: Path | str,
    roots: list[Path],
    must_exist: bool = True,
    home_exceptions: tuple[Path, ...] = (),
) -> Path:
    """The one allowed-folder rule. Resolve ``path`` (symlinks followed) and require it inside ``roots``.

    Paths inside POSTPILOT_HOME (settings, queue, audit log, upload copies) are refused even
    when an allowed folder contains them, except its ``media`` subfolder and the folders in
    ``home_exceptions`` (the upload copies for connectors, the Piper voice folder).

    Returns the resolved path. Raises PathNotAllowedError when it is outside every root, and
    FileNotFoundError ("File not found") when ``must_exist`` is set and nothing is there.
    """
    if not roots:
        raise PathNotAllowedError("No allowed_media_dirs are configured; add one to config.toml.")
    raw = Path(path).expanduser()
    if "\x00" in str(raw):
        raise PathNotAllowedError("Path contains a null byte.")
    resolved = raw.resolve(strict=False)
    home = postpilot_home()
    if _inside(resolved, home):
        allowed_here = [home / "media", *(Path(e).resolve() for e in home_exceptions)]
        if not any(_inside(resolved, a) for a in allowed_here):
            raise PathNotAllowedError(
                f"{resolved} is inside PostPilot's own folder ({home}); media cannot be read from or "
                "written there."
            )
    for base in roots:
        root = Path(base).expanduser().resolve()
        if resolved == root or resolved.is_relative_to(root):
            if must_exist and not resolved.is_file():
                raise FileNotFoundError(f"File not found: {resolved}")
            return resolved
    allowed = ", ".join(str(d) for d in roots)
    raise PathNotAllowedError(f"{resolved} is outside the allowed media folders ({allowed}).")


def assert_allowed(path: Path | str, settings: Settings | None = None, must_exist: bool = True) -> Path:
    """Resolve ``path`` (following symlinks) and check it sits inside an allowed directory.

    The allowed directories are ``allowed_media_dirs`` plus ``output_dir`` when it is set.
    Returns the resolved path. Raises PathNotAllowedError otherwise, and
    FileNotFoundError when ``must_exist`` is set and the file is missing.
    """
    return check_inside(path, allowed_roots(settings), must_exist)
