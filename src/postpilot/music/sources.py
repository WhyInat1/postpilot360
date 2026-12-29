"""Rights-safe music sources: Openverse search and a local library of tracks you licensed.

Openverse (https://openverse.org) is a search engine for openly licensed media run by the
WordPress project. Its audio index covers Jamendo, Freesound, Wikimedia Commons and others.

API facts used here (Openverse API reference, https://api.openverse.org/v1/ and
https://docs.openverse.org/api/index.html):

* ``GET https://api.openverse.org/v1/audio/`` with ``q``, ``license``, ``license_type``,
  ``category`` (``music``, ``sound_effect``...), ``length`` (``shortest``, ``short``, ``medium``,
  ``long``), ``source``, ``page_size``, ``filter_dead`` and ``mature``.
* ``license`` values: ``by``, ``by-nc``, ``by-nc-nd``, ``by-nc-sa``, ``by-nd``, ``by-sa``, ``cc0``,
  ``nc-sampling+``, ``pdm``, ``sampling+``. ``license_type`` values: ``all``, ``all-cc``,
  ``commercial``, ``modification``.
* Result fields used: ``id``, ``title``, ``creator``, ``license``, ``license_version``,
  ``license_url``, ``foreign_landing_url``, ``url`` (the audio file), ``attribution``
  ("legally valid attribution in plain-text English"), ``duration`` (milliseconds),
  ``genres``, ``tags``, ``source``, ``provider``, ``filesize`` and ``filetype``.
* Every endpoint is rate limited. Anonymous use allows only a few searches a day; responses
  carry ``X-RateLimit-*`` headers and ``Retry-After`` on 429. Registered applications get higher
  limits: ``POST /v1/auth_tokens/register/`` once, then ``POST /v1/auth_tokens/token/`` with
  ``grant_type=client_credentials`` (form encoded) and send ``Authorization: Bearer <token>``.
  Store your client id and secret with ``postpilot.secrets`` (namespace ``openverse``, keys
  ``client_id`` and ``client_secret``) and they are used automatically.
* The Terms of Service forbid scraping, so this client asks for one page at a time and never
  walks the whole index (https://docs.openverse.org/terms_of_service.html).

Licence gate: only works that allow commercial use *and* modification are kept: CC0, Public
Domain Mark, CC BY and CC BY-SA. NC (non-commercial), ND (no derivatives, and synching music to
video is a derivative) and the Sampling licences are refused even if the API returns them.
Openverse itself warns that it cannot guarantee licence data, so every track keeps its landing
page URL for the human check and the rights ledger.

CC BY-SA note: under CC 4.0 section 1(a), music synched in timed relation with a moving image
always makes "Adapted Material", so a video using a BY-SA track must itself be shared under
BY-SA. :mod:`postpilot.music.match` therefore never picks BY-SA automatically.

Local library: drop licensed files into an allowed media folder with a sidecar file
``<name>.licence.toml`` next to each track (see :data:`SIDECAR_EXAMPLE`), then run
``postpilot music import <folder>``. There is no Pixabay Music API, so Pixabay tracks are
downloaded by hand and imported this way. Pixabay's licence allows free commercial use without
attribution, but some Pixabay tracks are registered in YouTube Content ID by their authors, so
a claim can still appear; keep the licence certificate Pixabay offers for those tracks and
dispute the claim in YouTube Studio (Content > the video > Copyright > Dispute, reason "I have a
licence"). See https://support.google.com/youtube/answer/2797454.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from postpilot import _net
from postpilot.errors import PostPilotError
from postpilot.models import Platform

OPENVERSE_API = "https://api.openverse.org/v1"
USER_AGENT = "PostPilot360/0.1 (+https://github.com/WhyInat1/postpilot360)"
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
DOWNLOAD_TIMEOUT = httpx.Timeout(120.0, connect=15.0)
MAX_RETRIES = 3
MAX_RETRY_WAIT_S = 60.0
DEFAULT_MAX_BYTES = 60 * 1024 * 1024
AUDIO_SUFFIXES = frozenset({".mp3", ".wav", ".ogg", ".oga", ".flac", ".m4a", ".aac", ".opus"})

SAFE_LICENCES = frozenset({"cc0", "pdm", "by", "by-sa"})
ATTRIBUTION_LICENCES = frozenset({"by", "by-sa"})
REFUSED_MARKERS = (
    "nc", "nd", "sampling", "non-commercial", "noncommercial", "no derivatives", "noderivatives", "noderivs",
)

LICENCE_NAMES = {
    "cc0": "CC0 1.0",
    "pdm": "Public Domain Mark 1.0",
    "by": "CC BY",
    "by-sa": "CC BY-SA",
}

CONTENT_ID_NOTES = {
    "jamendo": (
        "Low to medium: some Jamendo artists also distribute tracks to stores that register them "
        "in YouTube Content ID. If a claim appears, dispute it with the CC licence link and the "
        "Jamendo page."
    ),
    "freesound": "Low: Freesound uploads are rarely registered in Content ID.",
    "wikimedia_audio": "Low: Wikimedia Commons files are rarely registered in Content ID.",
    "ccmixter": (
        "Low to medium: ccMixter remixes can contain samples registered by others; check the "
        "sample credits on the page."
    ),
    "pixabay": (
        "Medium: Pixabay's licence allows commercial use, but some tracks are registered in "
        "YouTube Content ID (shield icon on the track page). Keep Pixabay's licence certificate "
        "and dispute any claim with it."
    ),
    "youtube_audio_library": (
        "Low on YouTube. Tracks marked 'attribution required' need the credit line in the "
        "description."
    ),
    "own": "None: you own the recording.",
    "postpilot_score": "None: generated by PostPilot 360 for this video.",
}
DEFAULT_CONTENT_ID_NOTE = (
    "Unknown: check whether the track is registered in YouTube Content ID before publishing."
)

SIDECAR_EXAMPLE = """\
# <track file name>.licence.toml, saved next to the audio file
title = "Bright Horizons"
artist = "Artist name"
source = "pixabay"            # pixabay, youtube_audio_library, own, artlist, epidemic, other
licence = "Pixabay Content License"
licence_url = "https://pixabay.com/service/license-summary/"
source_url = "https://pixabay.com/music/..."
commercial_use = true
attribution_required = false
attribution = ""              # credit line, required when attribution_required = true
platforms = []                # empty = every platform; youtube_audio_library defaults to ["youtube"]
tags = ["uplifting", "corporate"]
genre = ["corporate"]
bpm = 120                     # optional
content_id_registered = false # true if the track page says it is in Content ID
expires = 2027-12-31          # optional, licence end date
consent_doc = ""              # optional path or URL of the licence certificate
"""


class MusicSourceError(PostPilotError, RuntimeError):
    """Raised for search, download or import failures. Never contains secrets."""


class Track(BaseModel):
    """One candidate music track, from Openverse, the local library or the score generator."""

    id: str
    title: str
    artist: str = ""
    source: str = ""
    url: str | None = None  # landing page (licence evidence)
    audio_url: str | None = None
    licence: str  # short code: cc0, pdm, by, by-sa, or the local licence name
    licence_version: str | None = None
    licence_url: str | None = None
    attribution_text: str = ""
    attribution_required: bool = False
    duration: float | None = None  # seconds
    tags: list[str] = Field(default_factory=list)
    genre: list[str] = Field(default_factory=list)
    bpm: float | None = None
    content_id_risk: str = DEFAULT_CONTENT_ID_NOTE
    commercial_use: bool = True
    platforms: list[Platform] = Field(default_factory=list)  # empty = every platform
    local_path: Path | None = None
    rights_id: str | None = None
    origin: str = "openverse"  # openverse, local, score

    @property
    def licence_name(self) -> str:
        base = LICENCE_NAMES.get(self.licence, self.licence)
        if self.licence in ("by", "by-sa") and self.licence_version:
            return f"{base} {self.licence_version}"
        return base

    def credit_line(self, short: bool = False) -> str:
        """Attribution for a description. ``short`` is for 280-character platforms."""
        if short or not self.attribution_text:
            who = f" by {self.artist}" if self.artist else ""
            link = f" {self.licence_url}" if self.licence_url else ""
            return f'Music: "{self.title}"{who} ({self.licence_name}){link}'.strip()
        return f"Music: {self.attribution_text}"


# ---------------------------------------------------------------- licence gate


def normalise_licence(value: str | None) -> str:
    return (value or "").strip().lower().replace("_", "-")


def is_safe_openverse_licence(code: str | None) -> bool:
    """True only for CC0, PDM, CC BY and CC BY-SA."""
    return normalise_licence(code) in SAFE_LICENCES


def licence_text_refused(text: str) -> str | None:
    """Reason if a free-text licence name looks non-commercial or no-derivatives."""
    low = f" {text.lower()} "
    for marker in REFUSED_MARKERS:
        if re.search(rf"(?<![a-z]){re.escape(marker)}(?![a-z])", low):
            return f"licence {text!r} looks like it forbids commercial use or changes ({marker})"
    return None


def content_id_note(source: str) -> str:
    return CONTENT_ID_NOTES.get(source.lower(), DEFAULT_CONTENT_ID_NOTE)


# ---------------------------------------------------------------- Openverse client


SleepFn = Callable[[float], None]


def _retry_after(response: httpx.Response) -> float | None:
    raw = (response.headers.get("retry-after") or "").strip()
    return float(raw) if raw.isdigit() else None


def _secret(key: str) -> str | None:
    try:
        from postpilot import secrets

        value = secrets.get_secret("openverse", key)
    except Exception:  # keychain missing or locked: fall back to anonymous access
        return None
    return str(value) if value else None


def _mask(text: str, *values: str | None) -> str:
    for v in values:
        if v:
            text = text.replace(v, "***")
    return text


class OpenverseClient:
    """Small Openverse audio client: one page per call, polite retries, optional app token."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        base_url: str = OPENVERSE_API,
        sleep: SleepFn = time.sleep,
        use_token: bool = True,
    ) -> None:
        self._client = client
        self.base_url = base_url.rstrip("/")
        self.sleep = sleep
        self.use_token = use_token
        self._token: str | None = None

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
        return self._client

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        token = self._access_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _access_token(self) -> str | None:
        if not self.use_token:
            return None
        if self._token:
            return self._token
        cid, secret = _secret("client_id"), _secret("client_secret")
        if not cid or not secret:
            return None
        try:
            resp = self._http().post(
                f"{self.base_url}/auth_tokens/token/",
                data={"client_id": cid, "client_secret": secret, "grant_type": "client_credentials"},
                headers={"User-Agent": USER_AGENT},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise MusicSourceError(_mask(f"Openverse token request failed: {exc}", cid, secret)) from None
        if resp.status_code != 200:
            raise MusicSourceError(
                f"Openverse refused the stored client credentials (HTTP {resp.status_code}). "
                "Check them, or delete them to search anonymously."
            )
        self._token = str(resp.json().get("access_token") or "") or None
        return self._token

    def get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/{path.lstrip('/')}"

        def rate_limited(_resp: httpx.Response | None, wait: float | None) -> Exception:
            hours = f" for about {wait / 3600:.1f} h" if wait else ""
            return MusicSourceError(
                f"Openverse rate limit reached{hours}. Anonymous use allows only a few "
                "searches a day: register a free app (POST /v1/auth_tokens/register/) and "
                "store client_id and client_secret with 'postpilot connect openverse', "
                "or use the local library and the original score meanwhile."
            )

        resp = _net.send_with_retry(
            lambda: self._http().get(url, params=params, headers=self._headers(), timeout=TIMEOUT),
            retries=MAX_RETRIES,
            sleep=self.sleep,
            base_delay=1.0,
            max_delay=MAX_RETRY_WAIT_S,
            max_wait=MAX_RETRY_WAIT_S,
            jitter=False,
            on_transport_error=lambda exc, _n: MusicSourceError(
                f"Openverse request failed: {type(exc).__name__}"
            ),
            on_long_wait=rate_limited,
            retry_if=lambda r: not (r.status_code == 429 and _retry_after(r) is None),
        )
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code == 429:
            raise rate_limited(resp, _retry_after(resp))
        if resp.status_code >= 500:
            raise MusicSourceError(f"Openverse is unavailable (HTTP {resp.status_code}).")
        raise MusicSourceError(f"Openverse returned HTTP {resp.status_code} for {path}.")

    def search_audio(
        self,
        query: str,
        category: str | None = "music",
        length: str | None = None,
        source: str | None = None,
        page_size: int = 20,
        page: int = 1,
    ) -> list[Track]:
        """One page of commercially usable, modifiable audio for ``query``; unsafe licences dropped."""
        query = " ".join(query.split())[:200]
        if not query:
            raise MusicSourceError("Give a search query, for example 'cinematic uplifting'.")
        params: dict[str, Any] = {
            "q": query,
            "license_type": "commercial,modification",
            "license": ",".join(sorted(SAFE_LICENCES)),
            "page_size": max(1, min(int(page_size), 20)),
            "page": max(1, int(page)),
            "filter_dead": "true",
            "mature": "false",
        }
        if category:
            params["category"] = category
        if length:
            params["length"] = length
        if source:
            params["source"] = source
        data = self.get("audio/", params)
        out: list[Track] = []
        for item in data.get("results") or []:
            track = track_from_openverse(item)
            if track is not None:
                out.append(track)
        return out


def _tag_names(raw: Iterable[Any] | None) -> list[str]:
    names: list[str] = []
    for t in raw or []:
        name = t.get("name") if isinstance(t, dict) else t
        if isinstance(name, str) and name.strip():
            names.append(name.strip().lower())
    return list(dict.fromkeys(names))


_LICENCE_HOSTS = ("creativecommons.org",)
MAX_REDIRECTS = 3


def _clean_meta(value: Any, limit: int) -> str:
    """Openverse metadata is third-party text: no hidden characters, no tags, bounded length."""
    from postpilot.textsafe import strip_hidden

    text = re.sub(r"<[^>]{0,200}>", "", strip_hidden(str(value or "")))
    return " ".join(text.split())[:limit]


def _safe_licence_url(value: Any) -> str | None:
    """Only https links to creativecommons.org are kept as licence links."""
    if not isinstance(value, str):
        return None
    try:
        parsed = urlparse(value.strip())
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == h or host.endswith("." + h) for h in _LICENCE_HOSTS):
        return None
    return value.strip()[:300]


def _safe_page_url(value: Any) -> str | None:
    if isinstance(value, str) and value.strip().lower().startswith("https://") and len(value) < 500:
        from postpilot.textsafe import hidden_chars

        if not hidden_chars(value) and not any(c.isspace() for c in value.strip()):
            return value.strip()
    return None


def check_public_host(url: str) -> list[str] | None:
    """Refuse URLs whose host resolves to a private, loopback, link-local or reserved address (SSRF).

    Returns the checked addresses; the download then connects to one of them (with the
    original host name for TLS and the Host header), so a second DNS answer cannot point the
    connection somewhere else (DNS rebinding).
    """
    import ipaddress
    import socket

    parsed = urlparse(url)
    host = parsed.hostname
    if parsed.scheme != "https" or not host:
        raise MusicSourceError("Only https:// audio URLs are downloaded.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as exc:
        raise MusicSourceError(f"Could not resolve {host}: {exc}") from None
    for info in infos:
        addr = ipaddress.ip_address(info[4][0])
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_reserved
            or addr.is_multicast
            or addr.is_unspecified
            or (addr.version == 6 and addr.ipv4_mapped is not None and not addr.ipv4_mapped.is_global)
            or not addr.is_global
        ):
            raise MusicSourceError(f"Refusing to download from {host}: it points to a non-public address.")
    return [str(info[4][0]) for info in infos]


_check_public_host_impl = check_public_host  # tests swap check_public_host; this keeps the real one


def track_from_openverse(item: dict[str, Any]) -> Track | None:
    """Convert one API result; returns None when the licence is not on the safe list."""
    code = normalise_licence(item.get("license"))
    if not is_safe_openverse_licence(code):
        return None
    audio_url = item.get("url")
    if not isinstance(audio_url, str) or not audio_url.lower().startswith("https://"):
        return None
    raw_source = str(item.get("source") or item.get("provider") or "openverse").lower()
    source = re.sub(r"[^a-z0-9_.-]", "", raw_source)
    duration_ms = item.get("duration")
    attribution = _clean_meta(item.get("attribution"), 400)
    track_id = re.sub(r"[^A-Za-z0-9-]", "", str(item.get("id") or ""))[:64]
    if not track_id:
        return None
    return Track(
        id=f"ov-{track_id}",
        title=_clean_meta(item.get("title") or "Untitled", 200) or "Untitled",
        artist=_clean_meta(item.get("creator"), 120),
        source=source or "openverse",
        url=_safe_page_url(item.get("foreign_landing_url")) or _safe_page_url(item.get("detail_url")),
        audio_url=audio_url,
        licence=code,
        licence_version=str(item.get("license_version") or "") or None,
        licence_url=_safe_licence_url(item.get("license_url")),
        attribution_text=attribution,
        attribution_required=code in ATTRIBUTION_LICENCES,
        duration=float(duration_ms) / 1000.0 if isinstance(duration_ms, (int, float)) else None,
        tags=_tag_names(item.get("tags")),
        genre=[g.lower() for g in item.get("genres") or [] if isinstance(g, str)],
        content_id_risk=content_id_note(source),
        commercial_use=True,
        origin="openverse",
    )


def search_openverse(query: str, client: OpenverseClient | None = None, **kwargs: Any) -> list[Track]:
    """Search Openverse for rights-safe music (see :meth:`OpenverseClient.search_audio`)."""
    return (client or OpenverseClient()).search_audio(query, **kwargs)


# ---------------------------------------------------------------- downloads


def _safe_suffix(track: Track) -> str:
    suffix = Path(urlparse(track.audio_url or "").path).suffix.lower()
    return suffix if suffix in AUDIO_SUFFIXES else ".mp3"


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-.")[:80] or "track"


def _pinned_request(url: str, addresses: list[str] | None) -> tuple[str, dict[str, str], dict[str, Any]]:
    """Point the request at the checked IP, keeping the host name for TLS (SNI) and the Host header."""
    import urllib.request

    headers = {"User-Agent": USER_AGENT}
    parsed = httpx.URL(url)
    if not addresses:
        return url, headers, {}
    if urllib.request.getproxies().get("https") and not urllib.request.proxy_bypass(parsed.host):
        # Through an HTTPS proxy the proxy resolves the name; pinning would only break the request.
        return url, headers, {}
    ip = addresses[0]
    host_part = f"[{ip}]" if ":" in ip else ip
    headers["Host"] = parsed.host if parsed.port in (None, 443) else f"{parsed.host}:{parsed.port}"
    return str(parsed.copy_with(host=host_part.strip("[]"))), headers, {"sni_hostname": parsed.host}


@contextlib.contextmanager
def _open_download(http: httpx.Client, track: Track) -> Iterator[httpx.Response]:
    """Stream the audio, following at most MAX_REDIRECTS redirects by hand and re-checking that
    every hop is https and resolves to a public address."""
    url = str(track.audio_url)
    for _hop in range(MAX_REDIRECTS + 1):
        addresses = check_public_host(url)
        target, headers, extensions = _pinned_request(url, addresses)
        with http.stream(
            "GET", target, headers=headers, timeout=DOWNLOAD_TIMEOUT, follow_redirects=False,
            extensions=extensions,
        ) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("location")
                if not location:
                    raise MusicSourceError(f"Download of {track.title!r} redirected nowhere.")
                url = str(httpx.URL(url).join(location))
                if not url.lower().startswith("https://"):
                    raise MusicSourceError(f"{track.title!r} redirected to a non-https URL; not downloaded.")
                continue
            if resp.status_code != 200:
                raise MusicSourceError(f"Download failed (HTTP {resp.status_code}) for {track.title!r}.")
            yield resp
            return
    raise MusicSourceError(f"{track.title!r} redirected more than {MAX_REDIRECTS} times; not downloaded.")


def download_track(
    track: Track,
    dest_dir: Path | str,
    max_bytes: int = DEFAULT_MAX_BYTES,
    client: httpx.Client | None = None,
) -> Path:
    """Download ``track.audio_url`` into ``dest_dir`` (inside an allowed folder), capped in size."""
    from postpilot.vfx.effects import checked_output

    if not track.audio_url or not track.audio_url.lower().startswith("https://"):
        raise MusicSourceError("Only https:// audio URLs are downloaded.")
    if track.origin == "openverse" and not is_safe_openverse_licence(track.licence):
        raise MusicSourceError(f"Refusing to download {track.title!r}: licence {track.licence!r}.")
    out = checked_output(Path(dest_dir) / f"{_slug(track.id)}{_safe_suffix(track)}")
    http = client or httpx.Client(timeout=DOWNLOAD_TIMEOUT, follow_redirects=False)
    fd, tmp_name = tempfile.mkstemp(dir=out.parent, prefix=".dl-", suffix=out.suffix)
    tmp = Path(tmp_name)
    written = 0
    try:
        with os.fdopen(fd, "wb") as fh, _open_download(http, track) as resp:
            declared = resp.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise MusicSourceError(f"{track.title!r} is larger than the {max_bytes} byte limit.")
            for chunk in resp.iter_bytes(1 << 16):
                written += len(chunk)
                if written > max_bytes:
                    raise MusicSourceError(f"{track.title!r} is larger than the {max_bytes} byte limit.")
                fh.write(chunk)
        if written == 0:
            raise MusicSourceError(f"{track.title!r} downloaded as an empty file.")
        os.replace(tmp, out)
    except httpx.HTTPError as exc:
        raise MusicSourceError(f"Download failed for {track.title!r}: {type(exc).__name__}") from None
    finally:
        if tmp.exists():
            tmp.unlink()
        if client is None:
            http.close()
    return out


# ---------------------------------------------------------------- local library


def _home() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sidecar_for(path: Path) -> Path | None:
    for name in (f"{path.stem}.licence.toml", f"{path.stem}.license.toml", f"{path.name}.licence.toml"):
        candidate = path.with_name(name)
        if candidate.is_file():
            return candidate
    return None


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover - Python 3.10
        import tomli as tomllib  # type: ignore[no-redef]
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MusicSourceError(f"Cannot read {path.name}: {exc}") from None


class ImportReport(BaseModel):
    imported: list[Track] = Field(default_factory=list)
    skipped: list[tuple[str, str]] = Field(default_factory=list)  # (file, reason)


class MusicLibrary:
    """Index of licensed tracks at ``POSTPILOT_HOME/music/library.json`` plus their ledger records."""

    def __init__(self, path: Path | str | None = None, ledger: Any = None) -> None:
        self.path = Path(path) if path else _home() / "music" / "library.json"
        self._ledger = ledger

    @property
    def ledger(self) -> Any:
        if self._ledger is None:
            from postpilot.rights.ledger import RightsLedger

            self._ledger = RightsLedger()
        return self._ledger

    def _load(self) -> dict[str, Track]:
        if not self.path.is_file():
            return {}
        raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        return {k: Track.model_validate(v) for k, v in raw.items()}

    def _save(self, data: dict[str, Track]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({k: v.model_dump(mode="json") for k, v in data.items()}, indent=2)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".library-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def tracks(self) -> list[Track]:
        return sorted(self._load().values(), key=lambda t: t.title.lower())

    def get(self, track_id: str) -> Track:
        track = self._load().get(track_id)
        if track is None:
            raise MusicSourceError(f"No track {track_id!r} in the music library.")
        return track

    def add(self, track: Track) -> Track:
        data = self._load()
        data[track.id] = track
        self._save(data)
        return track

    # -- ledger

    def record_rights(self, track: Track, expires: date | None = None, consent_doc: str | None = None) -> str:
        """Write a ``music`` rights record for ``track`` and return its id."""
        notes = [
            f"track_id={track.id}",
            f"source={track.source}",
            f"attribution_required={'yes' if track.attribution_required else 'no'}",
        ]
        if track.attribution_text:
            notes.append(f"attribution={track.attribution_text}")
        if track.licence_url:
            notes.append(f"licence_url={track.licence_url}")
        notes.append(f"content_id={track.content_id_risk}")
        if track.licence == "by-sa":
            notes.append("ShareAlike: a video synched to this track must be shared under CC BY-SA.")
        source_url = track.url if track.url and re.match(r"(?i)^https?://", track.url) else None
        rec = self.ledger.record(
            asset=str(track.local_path) if track.local_path else f"{track.title} ({track.id})",
            licence=track.licence_name,
            kind="music",
            source_url=source_url,
            platforms=list(track.platforms),
            commercial_use=track.commercial_use,
            expires=expires,
            consent_doc=consent_doc,
            notes="\n".join(notes),
        )
        return rec.id

    # -- Openverse tracks

    def add_openverse(self, track: Track, local_path: Path) -> Track:
        """Store a downloaded Openverse track and record its licence."""
        if not is_safe_openverse_licence(track.licence):
            raise MusicSourceError(f"Licence {track.licence!r} is not allowed.")
        stored = track.model_copy(update={"local_path": local_path})
        existing = self._load().get(stored.id)
        if existing and existing.rights_id:
            stored.rights_id = existing.rights_id
        else:
            stored.rights_id = self.record_rights(stored)
        return self.add(stored)

    # -- local files with sidecars

    def import_file(self, audio: Path | str) -> Track:
        from postpilot.vfx.effects import checked_input

        path = checked_input(audio)
        if path.suffix.lower() not in AUDIO_SUFFIXES:
            raise MusicSourceError(f"{path.name} is not an audio file this tool reads.")
        sidecar = sidecar_for(path)
        if sidecar is None:
            raise MusicSourceError(
                f"{path.name} has no licence sidecar. Create {path.stem}.licence.toml next to it "
                "(postpilot music register writes one for you)."
            )
        meta = _load_toml(sidecar)
        return self._import_with_meta(path, meta)

    def _import_with_meta(self, path: Path, meta: dict[str, Any]) -> Track:
        licence = str(meta.get("licence") or meta.get("license") or "").strip()
        if not licence:
            raise MusicSourceError(f"{path.name}: the sidecar has no 'licence' value.")
        refused = licence_text_refused(licence)
        if refused:
            raise MusicSourceError(f"{path.name}: {refused}.")
        commercial = bool(meta.get("commercial_use", False))
        if not commercial:
            raise MusicSourceError(
                f"{path.name}: commercial_use is not true in the sidecar, so it cannot be used in "
                "brand posts."
            )
        source = str(meta.get("source") or "other").strip().lower()
        platforms_raw = meta.get("platforms")
        if platforms_raw is None and source == "youtube_audio_library":
            platforms_raw = ["youtube"]
        try:
            platforms = [Platform(str(p).lower()) for p in platforms_raw or []]
        except ValueError as exc:
            raise MusicSourceError(f"{path.name}: {exc}") from None
        attribution_required = bool(meta.get("attribution_required", False))
        attribution = str(meta.get("attribution") or "").strip()
        if attribution_required and not attribution:
            raise MusicSourceError(f"{path.name}: attribution_required is true but 'attribution' is empty.")
        risk = content_id_note(source)
        if meta.get("content_id_registered"):
            risk = (
                "Registered in YouTube Content ID: expect a claim. Keep the licence certificate "
                "(consent_doc) and dispute in YouTube Studio > Content > Copyright > Dispute."
            )
        expires = meta.get("expires")
        if expires is not None and not isinstance(expires, date):
            try:
                expires = date.fromisoformat(str(expires))
            except ValueError:
                raise MusicSourceError(f"{path.name}: 'expires' must be YYYY-MM-DD.") from None
        bpm = meta.get("bpm")
        digest = _sha256(path)
        track = Track(
            id=f"lib-{digest[:12]}",
            title=str(meta.get("title") or path.stem),
            artist=str(meta.get("artist") or ""),
            source=source,
            url=str(meta.get("source_url") or "") or None,
            licence=licence,
            licence_url=str(meta.get("licence_url") or meta.get("license_url") or "") or None,
            attribution_text=attribution,
            attribution_required=attribution_required,
            tags=[str(t).lower() for t in meta.get("tags") or []],
            genre=[str(g).lower() for g in meta.get("genre") or []],
            bpm=float(bpm) if isinstance(bpm, (int, float)) and bpm > 0 else None,
            content_id_risk=risk,
            commercial_use=True,
            platforms=platforms,
            local_path=path,
            origin="local",
        )
        existing = self._load().get(track.id)
        if existing and existing.rights_id:
            track.rights_id = existing.rights_id
        else:
            consent = str(meta.get("consent_doc") or "") or None
            track.rights_id = self.record_rights(track, expires=expires, consent_doc=consent)
        return self.add(track)

    def import_folder(self, folder: Path | str) -> ImportReport:
        """Import every audio file with a sidecar under ``folder`` (inside an allowed folder)."""
        from postpilot.config import assert_allowed, get_settings

        root = Path(folder).expanduser().resolve()
        assert_allowed(root, get_settings(), must_exist=False)
        if not root.is_dir():
            raise MusicSourceError(f"{root} is not a folder.")
        report = ImportReport()
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in AUDIO_SUFFIXES:
                continue
            try:
                report.imported.append(self.import_file(path))
            except (MusicSourceError, PermissionError, FileNotFoundError) as exc:
                report.skipped.append((str(path), str(exc)))
        return report

    def register(self, audio: Path | str, **meta: Any) -> Track:
        """Write a sidecar for ``audio`` from keyword values, then import it."""
        import tomli_w

        from postpilot.vfx.effects import checked_input

        path = checked_input(audio)
        clean = {k: v for k, v in meta.items() if v is not None and v != ""}
        if "platforms" in clean:
            clean["platforms"] = [Platform(str(p).lower()).value for p in clean["platforms"]]
        sidecar = path.with_name(f"{path.stem}.licence.toml")
        sidecar.write_text(tomli_w.dumps(clean), encoding="utf-8")
        return self._import_with_meta(path, _load_toml(sidecar))


def library_tracks() -> list[Track]:
    return MusicLibrary().tracks()
