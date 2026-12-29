"""Instagram Reels through the Instagram Graph API (Facebook Login for Business).

Flow: create a resumable REELS container, stream the file to rupload.facebook.com
(resuming from ``bytes_transferred`` after a failure), poll the container until
FINISHED, then call media_publish.
"""

from __future__ import annotations

import functools
import json
import re
from typing import Any

from postpilot import secrets
from postpilot.disclosure import disclosure_problems
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy, PublishResult
from postpilot.platforms import _meta
from postpilot.platforms._http import (
    UPLOAD_TIMEOUT,
    AmbiguousPublishError,
    Http,
    backoff_delay,
    failed_result,
    final_create,
    iter_file,
    media_path,
    poll,
    wrap_error,
)
from postpilot.platforms._oauth import Prompt, default_prompt
from postpilot.platforms.base import PlatformError, Publisher

CAPTION_MAX = 2200
HASHTAG_MAX = 5  # Instagram limits Reels captions to 5 hashtags (2025 change)
MENTION_MAX = 20
MAX_BYTES = 300 * 1024 * 1024
MIN_DURATION_S = 3.0
MAX_DURATION_S = 15 * 60.0
MAX_WIDTH = 1920
MIN_FPS, MAX_FPS = 23.0, 60.0
VIDEO_SUFFIXES = {".mp4", ".mov"}
UPLOAD_ATTEMPTS = 6

_HASHTAG_RE = re.compile(r"(?<![\w&])#\w+", re.UNICODE)
_MENTION_RE = re.compile(r"(?<![\w.])@[\w.]+", re.UNICODE)


def count_hashtags(text: str) -> int:
    return len(_HASHTAG_RE.findall(text))


def count_mentions(text: str) -> int:
    return len(_MENTION_RE.findall(text))


class InstagramPublisher(Publisher):
    platform = Platform.INSTAGRAM

    def __init__(
        self,
        http: Http | None = None,
        prompt: Prompt | None = None,
        poll_interval: float = 5.0,
        poll_timeout: float = 1800.0,
    ) -> None:
        self.http = http or Http()
        self.prompt = prompt or default_prompt
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout

    def _creds(self) -> dict[str, Any]:
        creds = secrets.get_secret(self.platform.value)
        if not creds or not creds.get("ig_user_id") or not creds.get("page_token"):
            raise PlatformError("Instagram is not connected. Run 'postpilot connect instagram'.")
        self.http.add_secret(creds.get("page_token"), creds.get("app_secret"), creds.get("user_token"))
        return creds

    def is_connected(self) -> bool:
        creds = secrets.get_secret(self.platform.value)
        return bool(creds and creds.get("ig_user_id") and creds.get("page_token"))

    def connect(
        self,
        *,
        app_id: str | None = None,
        app_secret: str | None = None,
        user_token: str | None = None,
        page_id: str | None = None,
    ) -> None:
        try:
            _meta.connect_meta(
                self.platform,
                self.http,
                self.prompt,
                app_id=app_id,
                app_secret=app_secret,
                user_token=user_token,
                page_id=page_id,
            )
        except Exception as exc:
            raise wrap_error(exc, "Instagram connect failed", self.http.secrets) from None

    def validate(self, draft: PostDraft, media: MediaInfo | None) -> list[str]:
        problems: list[str] = []
        if draft.platform is not Platform.INSTAGRAM:
            problems.append("Draft is not for Instagram.")
        problems.extend(disclosure_problems(draft))
        text = draft.text or ""
        if len(text) > CAPTION_MAX:
            problems.append(f"Caption is {len(text)} characters; Instagram allows {CAPTION_MAX}.")
        if count_hashtags(text) > HASHTAG_MAX:
            problems.append(f"Caption has {count_hashtags(text)} hashtags; Instagram allows {HASHTAG_MAX}.")
        if count_mentions(text) > MENTION_MAX:
            problems.append(f"Caption has {count_mentions(text)} @mentions; Instagram allows {MENTION_MAX}.")
        if draft.privacy is not Privacy.PUBLIC:
            problems.append("Instagram posts are public; set privacy to public.")
        if draft.schedule_at is not None and draft.schedule_at.tzinfo is None:
            # Instagram's API cannot schedule; 'postpilot scheduler run' publishes the item at schedule_at.
            problems.append("schedule_at needs a timezone (for example +05:30).")
        if draft.media_path is None:
            problems.append("A Reel needs a video file.")
            return problems
        try:
            path = media_path(draft.media_path)
        except PlatformError as exc:
            problems.append(str(exc))
            return problems
        if path.suffix.lower() not in VIDEO_SUFFIXES:
            problems.append("Reels must be MP4 or MOV.")
        size = path.stat().st_size
        if size > MAX_BYTES:
            problems.append(f"File is {size / 1e6:.0f} MB; Reels allow up to 300 MB.")
        if media is not None:
            if media.duration_s < MIN_DURATION_S or media.duration_s > MAX_DURATION_S:
                problems.append(f"Reels must be 3 s to 15 min long (this is {media.duration_s:.1f} s).")
            if media.width > MAX_WIDTH:
                problems.append(f"Video is {media.width} px wide; Reels allow up to {MAX_WIDTH}.")
            if media.fps and not (MIN_FPS <= media.fps <= MAX_FPS + 0.01):
                problems.append(f"Frame rate {media.fps:.2f} fps is outside 23-60 fps.")
            if media.video_codec.lower() not in {"h264", "hevc", "h265"}:
                problems.append(f"Video codec {media.video_codec} is not H.264 or HEVC.")
            if media.audio_codec and media.audio_codec.lower() != "aac":
                problems.append(f"Audio codec {media.audio_codec} is not AAC.")
        return problems

    def publish(self, draft: PostDraft) -> PublishResult:
        try:
            return self._publish(draft)
        except Exception as exc:
            return failed_result(self.platform, exc, "Instagram publish failed", self.http.secrets)

    def _publish(self, draft: PostDraft) -> PublishResult:
        creds = self._creds()
        path = media_path(draft.media_path)
        size = path.stat().st_size
        token, app_secret = creds["page_token"], creds.get("app_secret")
        headers, params = _meta.auth(token, app_secret)
        ig_user = creds["ig_user_id"]

        form: dict[str, str] = {
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": draft.text or "",
        }
        extra = draft.extra or {}
        if "share_to_feed" in extra:
            form["share_to_feed"] = "true" if extra["share_to_feed"] else "false"
        if extra.get("thumb_offset_ms") is not None:
            form["thumb_offset"] = str(int(extra["thumb_offset_ms"]))
        if extra.get("collaborators"):
            form["collaborators"] = json.dumps([str(c) for c in extra["collaborators"][:3]])
        if extra.get("location_id"):
            form["location_id"] = str(extra["location_id"])

        container = self.http.json(
            "POST", _meta.graph_url(f"{ig_user}/media"), headers=headers, params=params, data=form
        )
        container_id = container.get("id")
        if not container_id:
            raise PlatformError("Instagram did not return a media container id.")
        upload_uri = container.get("uri") or (
            f"{_meta.RUPLOAD_HOST}/ig-api-upload/{_meta.graph_version()}/{container_id}"
        )

        self._upload(upload_uri, container_id, path, size, headers, params)
        status = poll(
            lambda: self._status(container_id, headers, params),
            lambda s: s.get("status_code") in {"FINISHED", "ERROR", "EXPIRED", "PUBLISHED"},
            interval=self.poll_interval,
            timeout=self.poll_timeout,
            what="Instagram to process the Reel",
        )
        if status.get("status_code") not in {"FINISHED", "PUBLISHED"}:
            detail = status.get("status") or status.get("status_code")
            raise PlatformError(f"Instagram could not process the video ({detail}).")

        published = final_create(
            lambda: self.http.json(
                "POST",
                _meta.graph_url(f"{ig_user}/media_publish"),
                headers=headers,
                params=params,
                data={"creation_id": container_id},
                retries=0,
            ),
            "the Instagram Reel",
        )
        media_id = published.get("id")
        if not media_id:
            raise AmbiguousPublishError(
                "Instagram did not return a media id after publishing; check the account."
            )
        url = None
        try:
            info = self.http.json(
                "GET",
                _meta.graph_url(str(media_id)),
                headers=headers,
                params={**params, "fields": "permalink"},
                retries=1,
            )
            url = info.get("permalink")
        except PlatformError:
            url = None
        return PublishResult(
            platform=self.platform, ok=True, remote_id=str(media_id), url=url, message="Reel published."
        )

    def _status(self, container_id: str, headers: dict[str, str], params: dict[str, str]) -> dict[str, Any]:
        return self.http.json(
            "GET",
            _meta.graph_url(container_id),
            headers=headers,
            params={**params, "fields": "id,status,status_code,video_status"},
        )

    def _bytes_received(self, container_id: str, headers: dict[str, str], params: dict[str, str]) -> int:
        status = self._status(container_id, headers, params)
        phase = (status.get("video_status") or {}).get("uploading_phase") or {}
        try:
            return int(phase.get("bytes_transferred") or 0)
        except (TypeError, ValueError):
            return 0

    def _upload(
        self,
        upload_uri: str,
        container_id: str,
        path: Any,
        size: int,
        headers: dict[str, str],
        params: dict[str, str],
    ) -> None:
        """Stream the file; after a failure ask how much arrived and resume from there."""
        from postpilot.platforms import _http

        offset = 0
        last_error: Exception | None = None
        for attempt in range(UPLOAD_ATTEMPTS):
            if attempt:
                _http.sleep(backoff_delay(attempt - 1))
                try:
                    offset = self._bytes_received(container_id, headers, params)
                except PlatformError:
                    pass
                if offset >= size:
                    return
            start = offset
            up_headers = {
                "Authorization": headers["Authorization"],
                "offset": str(start),
                "file_size": str(size),
                "Content-Length": str(size - start),
                "Content-Type": "application/octet-stream",
            }
            try:
                response = self.http.request(
                    "POST",
                    upload_uri,
                    headers=up_headers,
                    content_factory=functools.partial(iter_file, path, start),
                    timeout=UPLOAD_TIMEOUT,
                    retries=0,
                )
            except PlatformError as exc:
                last_error = exc
                status = getattr(exc, "status_code", None)
                if status is not None and status < 500 and status != 429:
                    raise
                continue
            try:
                body = response.json() if response.content else {}
            except ValueError:
                body = {}
            if not isinstance(body, dict) or body.get("success", True):
                return
            last_error = PlatformError(str(body.get("message") or "upload not accepted"))
        raise PlatformError(f"Upload to Instagram failed after {UPLOAD_ATTEMPTS} attempts: {last_error}")
