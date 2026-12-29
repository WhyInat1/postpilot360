"""YouTube uploads through the YouTube Data API v3 (google-api-python-client).

OAuth uses the installed-app flow with the user's own client_secret JSON. Only the
refresh token and client config are kept, in the OS keychain. Uploads are resumable
and chunked: each chunk is retried with backoff, and after an error the client asks
YouTube how many bytes it already has and carries on from there.
"""

from __future__ import annotations

import json
import mimetypes
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from postpilot import secrets
from postpilot.disclosure import disclosure_problems
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy, PublishResult
from postpilot.platforms._http import backoff_delay, media_path, wrap_error
from postpilot.platforms.base import PlatformError, Publisher

SCOPE_UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
SCOPE_ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"
SCOPE_FORCE_SSL = "https://www.googleapis.com/auth/youtube.force-ssl"
BASE_SCOPES = [SCOPE_UPLOAD, SCOPE_READONLY, SCOPE_ANALYTICS]
TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105  # nosec B105 - endpoint URL

TITLE_MAX = 100
DESCRIPTION_MAX = 5000
TAGS_TOTAL_MAX = 500
MAX_BYTES = 256 * 1024**3
MAX_DURATION_S = 12 * 3600.0
THUMB_MAX = 50 * 1024 * 1024
THUMB_MAX_MOVIES = 2 * 1024 * 1024
CHUNK_SIZE = 32 * 1024 * 1024
RETRY_STATUSES = {500, 502, 503, 504}
MAX_CHUNK_FAILURES = 10

ServiceFactory = Callable[[str, str, Any], Any]


def tags_length(tags: list[str]) -> int:
    """Length as YouTube counts it: separators count, and tags with spaces gain two quotes."""
    if not tags:
        return 0
    total = sum(len(t) + (2 if " " in t else 0) for t in tags)
    return total + len(tags) - 1


def _rfc3339(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _default_factory(api: str, version: str, credentials: Any) -> Any:
    from googleapiclient.discovery import build

    return build(api, version, credentials=credentials, cache_discovery=False)


def _transient(exc: BaseException) -> bool:
    from googleapiclient.errors import HttpError

    if isinstance(exc, HttpError):
        status = getattr(exc.resp, "status", 0)
        return int(status) in RETRY_STATUSES
    try:
        import httplib2

        if isinstance(exc, httplib2.HttpLib2Error):
            return True
    except ImportError:  # pragma: no cover
        pass
    return isinstance(exc, (OSError, TimeoutError, ConnectionError))


class YouTubePublisher(Publisher):
    platform = Platform.YOUTUBE

    def __init__(
        self,
        service_factory: ServiceFactory | None = None,
        flow_factory: Callable[[dict[str, Any], list[str]], Any] | None = None,
        chunk_size: int = CHUNK_SIZE,
    ) -> None:
        self.service_factory = service_factory or _default_factory
        self.flow_factory = flow_factory
        self.chunk_size = chunk_size
        self._secrets: list[str | None] = []

    def is_connected(self) -> bool:
        creds = secrets.get_secret(self.platform.value)
        return bool(creds and creds.get("refresh_token"))

    def connect(
        self, client_secrets_file: Path | str | None = None, *, enable_playlists: bool = False
    ) -> None:
        """Run Google's installed-app consent flow and store the refresh token.

        ``client_secrets_file`` is the JSON downloaded from Google Cloud Console
        (OAuth client of type 'Desktop app'). It is read once; its contents are
        kept in the keychain so the file can be deleted afterwards.
        """
        try:
            self._connect(client_secrets_file, enable_playlists)
        except Exception as exc:
            raise wrap_error(exc, "YouTube connect failed", self._secrets) from None

    def _connect(self, client_secrets_file: Path | str | None, enable_playlists: bool) -> None:
        stored = secrets.get_secret(self.platform.value) or {}
        if client_secrets_file is not None:
            path = Path(client_secrets_file).expanduser().resolve(strict=True)
            with open(path, encoding="utf-8") as f:
                client_config = json.load(f)
        elif stored.get("client_config"):
            client_config = stored["client_config"]
        else:
            raise PlatformError(
                "Give the path to your OAuth client JSON: postpilot connect youtube --client-secret <file>"
            )
        section = client_config.get("installed") or client_config.get("web")
        if not section or not section.get("client_id") or not section.get("client_secret"):
            raise PlatformError(
                "The client JSON has no client_id/client_secret. Use a 'Desktop app' OAuth client."
            )
        self._secrets.append(section["client_secret"])
        secrets.remember({"client_secret": section["client_secret"]})

        scopes = list(BASE_SCOPES)
        if enable_playlists:
            scopes.append(SCOPE_FORCE_SSL)
        if self.flow_factory is not None:
            flow = self.flow_factory(client_config, scopes)
        else:
            from google_auth_oauthlib.flow import InstalledAppFlow

            flow = InstalledAppFlow.from_client_config(client_config, scopes=scopes)
        credentials = flow.run_local_server(
            host="localhost", port=0, open_browser=True, access_type="offline", prompt="consent"
        )
        if not getattr(credentials, "refresh_token", None):
            raise PlatformError(
                "Google did not return a refresh token. Remove the app's access and try again."
            )
        self._secrets.extend([credentials.refresh_token, getattr(credentials, "token", None)])
        secrets.set_secret(
            self.platform.value,
            {
                "client_config": client_config,
                "client_id": section["client_id"],
                "client_secret": section["client_secret"],
                "refresh_token": credentials.refresh_token,
                "token_uri": section.get("token_uri", TOKEN_URI),
                "scopes": scopes,
            },
        )

    def credentials(self) -> Any:
        """google.oauth2 Credentials built from the keychain (refreshed on first use)."""
        stored = secrets.get_secret(self.platform.value)
        if not stored or not stored.get("refresh_token"):
            raise PlatformError("YouTube is not connected. Run 'postpilot connect youtube'.")
        self._secrets.extend([stored.get("refresh_token"), stored.get("client_secret")])
        from google.oauth2.credentials import Credentials

        return Credentials(
            token=None,
            refresh_token=stored["refresh_token"],
            token_uri=stored.get("token_uri", TOKEN_URI),
            client_id=stored["client_id"],
            client_secret=stored["client_secret"],
            scopes=stored.get("scopes", BASE_SCOPES),
        )

    def service(self, api: str = "youtube", version: str = "v3") -> Any:
        return self.service_factory(api, version, self.credentials())

    def has_scope(self, scope: str) -> bool:
        stored = secrets.get_secret(self.platform.value) or {}
        return scope in stored.get("scopes", [])

    def validate(self, draft: PostDraft, media: MediaInfo | None) -> list[str]:
        problems: list[str] = []
        if draft.platform is not Platform.YOUTUBE:
            problems.append("Draft is not for YouTube.")
        problems.extend(disclosure_problems(draft))
        title = draft.title.strip()
        if not title:
            problems.append("YouTube needs a title.")
        if len(draft.title) > TITLE_MAX:
            problems.append(f"Title is {len(draft.title)} characters; YouTube allows {TITLE_MAX}.")
        if len(draft.text) > DESCRIPTION_MAX:
            problems.append(f"Description is {len(draft.text)} characters; YouTube allows {DESCRIPTION_MAX}.")
        for label, value in (("Title", draft.title), ("Description", draft.text)):
            if "<" in value or ">" in value:
                problems.append(f"{label} cannot contain < or >.")
        tl = tags_length(draft.tags)
        if tl > TAGS_TOTAL_MAX:
            problems.append(
                f"Tags add up to {tl} characters as YouTube counts them; the limit is {TAGS_TOTAL_MAX}."
            )
        if any("<" in t or ">" in t or "," in t for t in draft.tags):
            problems.append("Tags cannot contain <, > or commas.")
        if not draft.category_id.isdigit():
            problems.append("category_id must be a number such as 28 (Science & Technology).")
        if draft.schedule_at is not None:
            if draft.privacy is not Privacy.PRIVATE:
                problems.append(
                    "A scheduled YouTube video must be uploaded as private (it goes public at schedule_at)."
                )
            if draft.schedule_at.tzinfo is None:
                problems.append("schedule_at needs a timezone (for example +05:30).")
            elif draft.schedule_at <= datetime.now(timezone.utc):
                problems.append("schedule_at is in the past.")
        if draft.playlist_id and not self._safe_has_scope(SCOPE_FORCE_SSL):
            problems.append(
                "Adding to a playlist needs the youtube.force-ssl scope: run "
                "'postpilot connect youtube --enable-playlists'."
            )
        if draft.media_path is None:
            problems.append("YouTube needs a video file.")
        else:
            try:
                path = media_path(draft.media_path)
                size = path.stat().st_size
                if size == 0:
                    problems.append("Video file is empty.")
                if size > MAX_BYTES:
                    problems.append("YouTube accepts files up to 256 GB.")
            except PlatformError as exc:
                problems.append(str(exc))
        if media is not None and media.duration_s > MAX_DURATION_S:
            problems.append("YouTube accepts videos up to 12 hours long.")
        if draft.thumbnail_path is not None:
            try:
                thumb = media_path(draft.thumbnail_path, "thumbnail")
                limit = THUMB_MAX_MOVIES if draft.category_id == "30" else THUMB_MAX
                if thumb.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                    problems.append("Thumbnail must be JPG or PNG.")
                if thumb.stat().st_size > limit:
                    problems.append(f"Thumbnail is larger than {limit // (1024 * 1024)} MB.")
            except PlatformError as exc:
                problems.append(str(exc))
        return problems

    def _safe_has_scope(self, scope: str) -> bool:
        try:
            return self.has_scope(scope)
        except secrets.SecretsError:
            return False

    def build_body(self, draft: PostDraft) -> dict[str, Any]:
        snippet: dict[str, Any] = {
            "title": draft.title.strip()[:TITLE_MAX],
            "description": draft.text[:DESCRIPTION_MAX],
            "categoryId": draft.category_id,
        }
        if draft.tags:
            snippet["tags"] = list(draft.tags)
        extra = draft.extra or {}
        if extra.get("default_language"):
            snippet["defaultLanguage"] = str(extra["default_language"])
            snippet["defaultAudioLanguage"] = str(
                extra.get("default_audio_language", extra["default_language"])
            )
        status: dict[str, Any] = {
            "privacyStatus": draft.privacy.value,
            "selfDeclaredMadeForKids": bool(draft.made_for_kids),
            "containsSyntheticMedia": bool(draft.contains_synthetic_media),
        }
        if draft.schedule_at is not None:
            status["privacyStatus"] = Privacy.PRIVATE.value
            status["publishAt"] = _rfc3339(draft.schedule_at)
        return {"snippet": snippet, "status": status}

    def publish(self, draft: PostDraft) -> PublishResult:
        self._upload_started = False
        try:
            return self._publish(draft)
        except Exception as exc:
            err = wrap_error(exc, "YouTube publish failed", self._secrets)
            # Once the resumable upload has sent a chunk, YouTube may finish creating the video
            # even if we never see the answer: a person must check before anything retries.
            started = bool(getattr(self, "_upload_started", False))
            message = str(err) + (" The video may or may not exist: check YouTube Studio." if started else "")
            return PublishResult(platform=self.platform, ok=False, message=message, ambiguous=started)

    def _publish(self, draft: PostDraft) -> PublishResult:
        from googleapiclient.http import MediaFileUpload

        path = media_path(draft.media_path)
        youtube = self.service()
        mimetype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if not mimetype.startswith("video/"):
            mimetype = "application/octet-stream"
        media = MediaFileUpload(str(path), mimetype=mimetype, chunksize=self.chunk_size, resumable=True)
        request = youtube.videos().insert(
            part="snippet,status",
            body=self.build_body(draft),
            media_body=media,
            notifySubscribers=bool((draft.extra or {}).get("notify_subscribers", True)),
        )
        response = self._upload(request)
        video_id = response.get("id")
        if not video_id:
            raise PlatformError("YouTube did not return a video id.")

        notes: list[str] = []
        got_privacy = (response.get("status") or {}).get("privacyStatus")
        wanted = draft.privacy.value if draft.schedule_at is None else Privacy.PRIVATE.value
        if got_privacy and got_privacy != wanted:
            notes.append(
                f"YouTube set privacy to {got_privacy}. Unverified API projects can only upload private "
                "videos until Google's API compliance audit is passed."
            )
        if draft.thumbnail_path is not None:
            try:
                thumb = media_path(draft.thumbnail_path, "thumbnail")
                youtube.thumbnails().set(
                    videoId=video_id, media_body=MediaFileUpload(str(thumb), resumable=False)
                ).execute(num_retries=3)
            except Exception as exc:  # the video is already up; report, don't fail
                notes.append(str(wrap_error(exc, "Thumbnail not set", self._secrets)))
        if draft.playlist_id:
            try:
                youtube.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "playlistId": draft.playlist_id,
                            "resourceId": {"kind": "youtube#video", "videoId": video_id},
                        }
                    },
                ).execute(num_retries=3)
            except Exception as exc:
                notes.append(str(wrap_error(exc, "Not added to playlist", self._secrets)))

        message = "Uploaded to YouTube."
        if draft.schedule_at is not None:
            message = f"Uploaded to YouTube, scheduled for {draft.schedule_at.isoformat()}."
        if notes:
            message += " " + " ".join(notes)
        return PublishResult(
            platform=self.platform,
            ok=True,
            remote_id=str(video_id),
            url=f"https://youtu.be/{video_id}",
            message=message,
        )

    def _upload(self, request: Any) -> dict[str, Any]:
        """Drive the resumable upload chunk by chunk, retrying transient failures."""
        from postpilot.platforms import _http

        response = None
        failures = 0
        while response is None:
            try:
                self._upload_started = True
                _status, response = request.next_chunk()
                failures = 0
            except Exception as exc:
                if not _transient(exc):
                    raise
                failures += 1
                if failures > MAX_CHUNK_FAILURES:
                    raise PlatformError(f"Upload kept failing after {MAX_CHUNK_FAILURES} retries.") from None
                _http.sleep(backoff_delay(failures - 1))
        return response
