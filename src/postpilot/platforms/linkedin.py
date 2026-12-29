"""LinkedIn posts through the Videos API and Posts API (versioned REST, ``/rest``).

Video flow: initializeUpload -> PUT each part to its upload URL (collecting ETags)
-> finalizeUpload -> wait for AVAILABLE -> create the post. Text-only posts skip
straight to the Posts API.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from postpilot import secrets
from postpilot.disclosure import disclosure_problems
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy, PublishResult
from postpilot.platforms._http import (
    UPLOAD_TIMEOUT,
    Http,
    failed_result,
    final_create,
    media_path,
    poll,
    read_range,
    setting,
    wrap_error,
)
from postpilot.platforms._oauth import DEFAULT_PORT, Prompt, ask, default_prompt, run_browser_flow
from postpilot.platforms.base import PlatformError, Publisher

API = "https://api.linkedin.com"
AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"  # noqa: S105  # nosec B105 - endpoint URL
DEFAULT_VERSION = "202605"
COMMENTARY_MAX = 3000
MIN_BYTES = 75 * 1024
MAX_BYTES = 500 * 1024 * 1024
MIN_DURATION_S, MAX_DURATION_S = 3.0, 30 * 60.0
EXPIRY_MARGIN_S = 300

_RESERVED = set("\\|{}@[]()<>#*_~")
_HASHTAG_RE = re.compile(r"(?<![\w&])#(\w+)", re.UNICODE)


def li_version() -> str:
    return str(setting("linkedin_version", DEFAULT_VERSION))


def escape_commentary(text: str) -> str:
    """Escape LinkedIn 'little text' reserved characters; keep #hashtags as real hashtags."""
    out: list[str] = []
    pos = 0
    for m in _HASHTAG_RE.finditer(text):
        out.append(_escape_plain(text[pos : m.start()]))
        out.append("{hashtag|\\#|" + _escape_plain(m.group(1)) + "}")
        pos = m.end()
    out.append(_escape_plain(text[pos:]))
    return "".join(out)


def _escape_plain(text: str) -> str:
    return "".join("\\" + c if c in _RESERVED else c for c in text)


class LinkedInPublisher(Publisher):
    platform = Platform.LINKEDIN

    def __init__(
        self,
        http: Http | None = None,
        prompt: Prompt | None = None,
        poll_interval: float = 5.0,
        poll_timeout: float = 1800.0,
        open_browser: Any = None,
    ) -> None:
        self.http = http or Http()
        self.prompt = prompt or default_prompt
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout
        self.open_browser = open_browser

    def _headers(self, token: str, json_body: bool = True) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {token}",
            "LinkedIn-Version": li_version(),
            "X-Restli-Protocol-Version": "2.0.0",
        }
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    def is_connected(self) -> bool:
        creds = secrets.get_secret(self.platform.value)
        return bool(creds and creds.get("access_token") and creds.get("person_urn"))

    def connect(
        self,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        organization_urn: str | None = None,
        port: int = DEFAULT_PORT,
    ) -> None:
        """Three-legged OAuth with a loopback redirect: http://localhost:<port>/callback."""
        try:
            self._connect(client_id, client_secret, organization_urn, port)
        except Exception as exc:
            raise wrap_error(exc, "LinkedIn connect failed", self.http.secrets) from None

    def _connect(
        self, client_id: str | None, client_secret: str | None, organization_urn: str | None, port: int
    ) -> None:
        client_id = ask(self.prompt, "LinkedIn Client ID", value=client_id)
        client_secret = ask(self.prompt, "LinkedIn Client Secret", secret=True, value=client_secret)
        self.http.add_secret(client_secret)
        secrets.remember({"client_secret": client_secret})
        scopes = ["openid", "profile", "w_member_social"]
        if organization_urn:
            if not organization_urn.startswith("urn:li:organization:"):
                raise PlatformError("Organization must look like urn:li:organization:12345.")
            scopes += ["w_organization_social", "r_organization_social", "r_organization_admin"]

        def build(redirect_uri: str, state: str) -> str:
            query = {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "state": state,
                "scope": " ".join(scopes),
            }
            return f"{AUTH_URL}?{urlencode(query)}"

        kwargs: dict[str, Any] = {"port": port, "host_name": "localhost"}
        if self.open_browser is not None:
            kwargs["open_browser"] = self.open_browser
        code, redirect_uri = run_browser_flow(build, **kwargs)
        self.http.add_secret(code)
        token = self.http.json(
            "POST",
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": client_id,
                "client_secret": client_secret,
            },
        )
        creds = self._token_to_creds(token, {"client_id": client_id, "client_secret": client_secret})
        me = self.http.json(
            "GET", f"{API}/v2/userinfo", headers={"Authorization": f"Bearer {creds['access_token']}"}
        )
        sub = me.get("sub")
        if not sub:
            raise PlatformError(
                "LinkedIn did not return the member id; the app needs 'Sign In with LinkedIn'."
            )
        creds["person_urn"] = f"urn:li:person:{sub}"
        creds["name"] = me.get("name", "")
        if organization_urn:
            creds["organization_urn"] = organization_urn
        secrets.set_secret(self.platform.value, creds)

    def _token_to_creds(self, token: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
        access = token.get("access_token")
        if not access:
            raise PlatformError("LinkedIn did not return an access token.")
        self.http.add_secret(access, token.get("refresh_token"))
        now = int(time.time())
        creds = dict(base)
        creds["access_token"] = access
        creds["expires_at"] = now + int(token.get("expires_in", 0) or 0)
        if token.get("refresh_token"):
            creds["refresh_token"] = token["refresh_token"]
            creds["refresh_expires_at"] = now + int(token.get("refresh_token_expires_in", 0) or 0)
        return creds

    def _creds(self) -> dict[str, Any]:
        creds = secrets.get_secret(self.platform.value)
        if not creds or not creds.get("access_token"):
            raise PlatformError("LinkedIn is not connected. Run 'postpilot connect linkedin'.")
        self.http.add_secret(
            creds.get("access_token"), creds.get("refresh_token"), creds.get("client_secret")
        )
        if int(creds.get("expires_at", 0)) - EXPIRY_MARGIN_S <= time.time():
            creds = self._refresh(creds)
        return creds

    def _refresh(self, creds: dict[str, Any]) -> dict[str, Any]:
        if not creds.get("refresh_token") or int(creds.get("refresh_expires_at", 0)) <= time.time():
            raise PlatformError(
                "The LinkedIn token has expired (they last 60 days). Run 'postpilot connect linkedin' again."
            )
        token = self.http.json(
            "POST",
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": creds["refresh_token"],
                "client_id": creds.get("client_id", ""),
                "client_secret": creds.get("client_secret", ""),
            },
        )
        keep = {k: v for k, v in creds.items() if k not in {"access_token", "expires_at"}}
        updated = self._token_to_creds(token, keep)
        secrets.set_secret(self.platform.value, updated)
        return updated

    @staticmethod
    def _author(creds: dict[str, Any], draft: PostDraft) -> str:
        choice = str((draft.extra or {}).get("author", "")).strip()
        if choice.startswith("urn:li:"):
            return choice
        if choice == "organization":
            org = creds.get("organization_urn")
            if not org:
                raise PlatformError("No organization connected; run 'postpilot connect linkedin' with one.")
            return str(org)
        return str(creds.get("default_author") or creds["person_urn"])

    def validate(self, draft: PostDraft, media: MediaInfo | None) -> list[str]:
        problems: list[str] = []
        if draft.platform is not Platform.LINKEDIN:
            problems.append("Draft is not for LinkedIn.")
        problems.extend(disclosure_problems(draft))
        if not draft.text.strip() and draft.media_path is None:
            problems.append("A LinkedIn post needs text or a video.")
        if len(draft.text) > COMMENTARY_MAX:
            problems.append(f"Post text is {len(draft.text)} characters; LinkedIn allows {COMMENTARY_MAX}.")
        if draft.schedule_at is not None and draft.schedule_at.tzinfo is None:
            # LinkedIn's API cannot schedule; 'postpilot scheduler run' publishes the item at schedule_at.
            problems.append("schedule_at needs a timezone (for example +05:30).")
        author = str((draft.extra or {}).get("author", ""))
        if draft.privacy is not Privacy.PUBLIC and (author == "organization" or "organization" in author):
            problems.append("Organization posts must be public on LinkedIn.")
        if draft.media_path is None:
            return problems
        try:
            path = media_path(draft.media_path)
        except PlatformError as exc:
            problems.append(str(exc))
            return problems
        if path.suffix.lower() != ".mp4":
            problems.append("LinkedIn videos must be MP4.")
        size = path.stat().st_size
        if size < MIN_BYTES or size > MAX_BYTES:
            problems.append(f"LinkedIn videos must be 75 KB to 500 MB (this is {size / 1e6:.1f} MB).")
        if media is not None and not (MIN_DURATION_S <= media.duration_s <= MAX_DURATION_S):
            problems.append(f"LinkedIn videos must be 3 s to 30 min long (this is {media.duration_s:.1f} s).")
        return problems

    def publish(self, draft: PostDraft) -> PublishResult:
        try:
            return self._publish(draft)
        except Exception as exc:
            return failed_result(self.platform, exc, "LinkedIn publish failed", self.http.secrets)

    def _publish(self, draft: PostDraft) -> PublishResult:
        creds = self._creds()
        token = creds["access_token"]
        author = self._author(creds, draft)
        video_urn = None
        if draft.media_path is not None:
            path = media_path(draft.media_path)
            video_urn = self._upload_video(token, author, path)

        body: dict[str, Any] = {
            "author": author,
            "commentary": escape_commentary(draft.text or ""),
            "visibility": "PUBLIC" if draft.privacy is Privacy.PUBLIC else "CONNECTIONS",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        if video_urn:
            media: dict[str, Any] = {"id": video_urn}
            if draft.title:
                media["title"] = draft.title[:200]
            body["content"] = {"media": media}
        resp = final_create(
            lambda: self.http.request(
                "POST", f"{API}/rest/posts", headers=self._headers(token), json=body, retries=0
            ),
            "the LinkedIn post",
        )
        post_urn = resp.headers.get("x-restli-id") or resp.headers.get("x-linkedin-id")
        if not post_urn:
            # A 2xx answer means LinkedIn created the post; only the id header is missing.
            return PublishResult(
                platform=self.platform,
                ok=True,
                remote_id=None,
                url=None,
                message="Posted to LinkedIn. LinkedIn did not return the post id; find it on the page.",
            )
        return PublishResult(
            platform=self.platform,
            ok=True,
            remote_id=post_urn,
            url=f"https://www.linkedin.com/feed/update/{post_urn}/",
            message="Posted to LinkedIn.",
        )

    def _upload_video(self, token: str, owner: str, path: Path) -> str:
        size = path.stat().st_size
        init = self.http.json(
            "POST",
            f"{API}/rest/videos?action=initializeUpload",
            headers=self._headers(token),
            json={
                "initializeUploadRequest": {
                    "owner": owner,
                    "fileSizeBytes": size,
                    "uploadCaptions": False,
                    "uploadThumbnail": False,
                }
            },
        )
        value = init.get("value") or {}
        video_urn = value.get("video")
        instructions = sorted(value.get("uploadInstructions") or [], key=lambda i: int(i["firstByte"]))
        if not video_urn or not instructions:
            raise PlatformError("LinkedIn did not return upload instructions.")

        etags: list[str] = []
        for part in instructions:
            first, last = int(part["firstByte"]), int(part["lastByte"])
            chunk = read_range(path, first, last - first + 1)
            resp = self.http.request(
                "PUT",
                part["uploadUrl"],
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream"},
                content=chunk,
                timeout=UPLOAD_TIMEOUT,
            )
            etag = resp.headers.get("etag")
            if not etag:
                raise PlatformError("LinkedIn did not return an ETag for an uploaded part.")
            etags.append(etag)

        self.http.request(
            "POST",
            f"{API}/rest/videos?action=finalizeUpload",
            headers=self._headers(token),
            json={
                "finalizeUploadRequest": {
                    "video": video_urn,
                    "uploadToken": value.get("uploadToken", ""),
                    "uploadedPartIds": etags,
                }
            },
        )
        status = poll(
            lambda: self.http.json(
                "GET", f"{API}/rest/videos/{quote(video_urn, safe='')}", headers=self._headers(token, False)
            ),
            lambda v: v.get("status") in {"AVAILABLE", "PROCESSING_FAILED"},
            interval=self.poll_interval,
            timeout=self.poll_timeout,
            what="LinkedIn to process the video",
        )
        if status.get("status") != "AVAILABLE":
            reason = status.get("processingFailureReason") or status.get("status")
            raise PlatformError(f"LinkedIn could not process the video ({reason}).")
        return str(video_urn)
