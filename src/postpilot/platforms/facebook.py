"""Facebook Page videos through the Graph API chunked upload (start / transfer / finish).

The server tells us which byte range to send next, so a failed or interrupted
transfer resumes from the offset Facebook last confirmed rather than from zero.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from postpilot import secrets
from postpilot.disclosure import disclosure_problems
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy, PublishResult
from postpilot.platforms import _meta
from postpilot.platforms._http import (
    UPLOAD_TIMEOUT,
    AmbiguousPublishError,
    Http,
    HttpError,
    backoff_delay,
    failed_result,
    final_create,
    media_path,
    read_range,
    wrap_error,
)
from postpilot.platforms._oauth import Prompt, default_prompt
from postpilot.platforms.base import PlatformError, Publisher

MAX_BYTES = 10 * 1024**3
MAX_DURATION_S = 240 * 60.0
TITLE_MAX = 255
TEXT_MAX = 63206
TRANSFER_ATTEMPTS = 6
MIN_SCHEDULE = timedelta(minutes=10)
MAX_SCHEDULE = timedelta(days=30)


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise PlatformError("Facebook returned an invalid upload offset.") from None


class FacebookPublisher(Publisher):
    platform = Platform.FACEBOOK

    def __init__(self, http: Http | None = None, prompt: Prompt | None = None) -> None:
        self.http = http or Http()
        self.prompt = prompt or default_prompt

    def _creds(self) -> dict[str, Any]:
        creds = secrets.get_secret(self.platform.value)
        if not creds or not creds.get("page_id") or not creds.get("page_token"):
            raise PlatformError("Facebook is not connected. Run 'postpilot connect facebook'.")
        self.http.add_secret(creds.get("page_token"), creds.get("app_secret"), creds.get("user_token"))
        return creds

    def is_connected(self) -> bool:
        creds = secrets.get_secret(self.platform.value)
        return bool(creds and creds.get("page_id") and creds.get("page_token"))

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
            raise wrap_error(exc, "Facebook connect failed", self.http.secrets) from None

    def validate(self, draft: PostDraft, media: MediaInfo | None) -> list[str]:
        problems: list[str] = []
        if draft.platform is not Platform.FACEBOOK:
            problems.append("Draft is not for Facebook.")
        problems.extend(disclosure_problems(draft))
        if len(draft.title) > TITLE_MAX:
            problems.append(f"Title is {len(draft.title)} characters; keep it under {TITLE_MAX}.")
        if len(draft.text) > TEXT_MAX:
            problems.append(f"Description is {len(draft.text)} characters; Facebook allows {TEXT_MAX}.")
        if draft.schedule_at is not None:
            when = draft.schedule_at
            if when.tzinfo is None:
                problems.append("schedule_at needs a timezone (for example +05:30).")
            else:
                delta = when - datetime.now(timezone.utc)
                if not (MIN_SCHEDULE <= delta <= MAX_SCHEDULE):
                    problems.append("Facebook schedules between 10 minutes and 30 days ahead.")
        if draft.media_path is None:
            problems.append("A Facebook Page video needs a video file.")
            return problems
        try:
            path = media_path(draft.media_path)
        except PlatformError as exc:
            problems.append(str(exc))
            return problems
        size = path.stat().st_size
        if size == 0:
            problems.append("Video file is empty.")
        if size > MAX_BYTES:
            problems.append(f"File is {size / 1e9:.1f} GB; Facebook Page videos allow up to 10 GB.")
        if media is not None and media.duration_s > MAX_DURATION_S:
            problems.append("Facebook Page videos can be up to 240 minutes long.")
        return problems

    def publish(self, draft: PostDraft) -> PublishResult:
        try:
            return self._publish(draft)
        except Exception as exc:
            return failed_result(self.platform, exc, "Facebook publish failed", self.http.secrets)

    def _publish(self, draft: PostDraft) -> PublishResult:
        creds = self._creds()
        path = media_path(draft.media_path)
        size = path.stat().st_size
        headers, params = _meta.auth(creds["page_token"], creds.get("app_secret"))
        url = _meta.graph_url(f"{creds['page_id']}/videos", host=_meta.GRAPH_VIDEO_HOST)

        start = self.http.json(
            "POST",
            url,
            headers=headers,
            params=params,
            data={"upload_phase": "start", "file_size": str(size)},
        )
        session_id = start.get("upload_session_id")
        video_id = start.get("video_id")
        if not session_id or not video_id:
            raise PlatformError("Facebook did not start an upload session.")
        self._transfer(url, headers, params, path, str(session_id), start)

        finish: dict[str, str] = {
            "upload_phase": "finish",
            "upload_session_id": str(session_id),
            "description": draft.text or "",
        }
        if draft.title:
            finish["title"] = draft.title
        message = "Video published to the Page."
        if draft.schedule_at is not None:
            finish["published"] = "false"
            finish["scheduled_publish_time"] = str(int(draft.schedule_at.timestamp()))
            message = f"Video scheduled for {draft.schedule_at.isoformat()}."
        elif draft.privacy is not Privacy.PUBLIC:
            finish["published"] = "false"
            message = "Video uploaded unpublished (visible to Page admins only)."
        done = final_create(
            lambda: self.http.json("POST", url, headers=headers, params=params, data=finish, retries=0),
            "the Facebook video",
        )
        if not done.get("success", False):
            raise AmbiguousPublishError(
                f"Facebook did not confirm the upload finished (video {video_id}); check the Page."
            )
        return PublishResult(
            platform=self.platform,
            ok=True,
            remote_id=str(video_id),
            url=f"https://www.facebook.com/{creds['page_id']}/videos/{video_id}",
            message=message,
        )

    def _transfer(
        self,
        url: str,
        headers: dict[str, str],
        params: dict[str, str],
        path: Path,
        session_id: str,
        offsets: dict[str, Any],
    ) -> None:
        from postpilot.platforms import _http

        start, end = _as_int(offsets.get("start_offset")), _as_int(offsets.get("end_offset"))
        failures = 0
        while start < end:
            chunk = read_range(path, start, end - start)
            try:
                resp = self.http.json(
                    "POST",
                    url,
                    headers=headers,
                    params=params,
                    data={
                        "upload_phase": "transfer",
                        "upload_session_id": session_id,
                        "start_offset": str(start),
                    },
                    files={"video_file_chunk": ("chunk", chunk, "application/octet-stream")},
                    timeout=UPLOAD_TIMEOUT,
                )
            except HttpError as exc:
                failures += 1
                server = self._offsets_from_error(exc.payload)
                if failures >= TRANSFER_ATTEMPTS:
                    raise
                if server is not None:
                    start, end = server
                else:
                    _http.sleep(backoff_delay(failures - 1))
                continue
            except PlatformError:
                failures += 1
                if failures >= TRANSFER_ATTEMPTS:
                    raise
                _http.sleep(backoff_delay(failures - 1))
                continue
            failures = 0
            start, end = _as_int(resp.get("start_offset")), _as_int(resp.get("end_offset"))

    @staticmethod
    def _offsets_from_error(payload: Any) -> tuple[int, int] | None:
        """Facebook reports the expected range in error_data when an offset is wrong."""
        if not isinstance(payload, dict):
            return None
        err = payload.get("error") or {}
        data = err.get("error_data") if isinstance(err, dict) else None
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                return None
        if isinstance(data, dict) and "start_offset" in data and "end_offset" in data:
            try:
                return int(data["start_offset"]), int(data["end_offset"])
            except (TypeError, ValueError):
                return None
        return None
