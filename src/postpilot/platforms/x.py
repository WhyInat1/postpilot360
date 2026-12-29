"""X (Twitter) posts through API v2: chunked media upload, then POST /2/tweets.

Auth is OAuth 2.0 user context with PKCE. Access tokens last about two hours, so
the stored refresh token (offline.access) is used and rotated automatically.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from postpilot import secrets
from postpilot.disclosure import disclosure_problems
from postpilot.models import MediaInfo, Platform, PostDraft, Privacy, PublishResult
from postpilot.platforms._http import (
    UPLOAD_TIMEOUT,
    AmbiguousPublishError,
    Http,
    chunk_ranges,
    failed_result,
    final_create,
    media_path,
    poll,
    read_range,
    wrap_error,
)
from postpilot.platforms._oauth import DEFAULT_PORT, Prompt, ask, default_prompt, pkce_pair, run_browser_flow
from postpilot.platforms.base import PlatformError, Publisher

API = "https://api.x.com"
AUTH_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = f"{API}/2/oauth2/token"
# media.write is the scope X documents for the v2 media upload endpoints.
SCOPES = ["tweet.read", "tweet.write", "users.read", "media.write", "offline.access"]
TEXT_MAX = 280
URL_WEIGHT = 23
APPEND_CHUNK = 4 * 1024 * 1024
EXPIRY_MARGIN_S = 120

MEDIA_TYPES = {
    ".mp4": ("video/mp4", "tweet_video"),
    ".mov": ("video/quicktime", "tweet_video"),
    ".jpg": ("image/jpeg", "tweet_image"),
    ".jpeg": ("image/jpeg", "tweet_image"),
    ".png": ("image/png", "tweet_image"),
    ".webp": ("image/webp", "tweet_image"),
    ".gif": ("image/gif", "tweet_gif"),
}
LIMITS = {
    "tweet_video": 512 * 1024 * 1024,
    "tweet_gif": 15 * 1024 * 1024,
    "tweet_image": 5 * 1024 * 1024,
}
VIDEO_MAX_S = 140.0

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def weighted_length(text: str) -> int:
    """Approximate X's counting: every URL counts as 23 characters."""
    return len(_URL_RE.sub("x" * URL_WEIGHT, text))


class XPublisher(Publisher):
    platform = Platform.X

    def __init__(
        self,
        http: Http | None = None,
        prompt: Prompt | None = None,
        poll_timeout: float = 1800.0,
        open_browser: Any = None,
    ) -> None:
        self.http = http or Http()
        self.prompt = prompt or default_prompt
        self.poll_timeout = poll_timeout
        self.open_browser = open_browser

    def is_connected(self) -> bool:
        creds = secrets.get_secret(self.platform.value)
        return bool(creds and (creds.get("refresh_token") or creds.get("access_token")))

    def connect(
        self,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        port: int = DEFAULT_PORT,
    ) -> None:
        """OAuth 2.0 PKCE with a loopback redirect: http://127.0.0.1:<port>/callback.

        ``client_secret`` is only for confidential clients (Web App type); leave it
        empty for a Native App / public client.
        """
        try:
            self._connect(client_id, client_secret, port)
        except Exception as exc:
            raise wrap_error(exc, "X connect failed", self.http.secrets) from None

    def _connect(self, client_id: str | None, client_secret: str | None, port: int) -> None:
        client_id = ask(self.prompt, "X OAuth 2.0 Client ID", value=client_id)
        if client_secret is None:
            client_secret = self.prompt("X Client Secret (leave empty for a public client)", True).strip()
        self.http.add_secret(client_secret or None)
        secrets.remember({"client_secret": client_secret})
        verifier, challenge = pkce_pair()
        self.http.add_secret(verifier)

        def build(redirect_uri: str, state: str) -> str:
            query = {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "scope": " ".join(SCOPES),
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
            return f"{AUTH_URL}?{urlencode(query)}"

        kwargs: dict[str, Any] = {"port": port, "host_name": "127.0.0.1"}
        if self.open_browser is not None:
            kwargs["open_browser"] = self.open_browser
        code, redirect_uri = run_browser_flow(build, **kwargs)
        self.http.add_secret(code)
        base = {"client_id": client_id, "client_secret": client_secret or ""}
        token = self._token_request(
            base,
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
            },
        )
        secrets.set_secret(self.platform.value, self._token_to_creds(token, base))

    def _token_request(self, creds: dict[str, Any], form: dict[str, str]) -> dict[str, Any]:
        data = dict(form)
        kwargs: dict[str, Any] = {}
        if creds.get("client_secret"):
            kwargs["auth"] = (creds["client_id"], creds["client_secret"])
        else:
            data["client_id"] = creds["client_id"]
        return self.http.json(
            "POST",
            TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            **kwargs,
        )

    def _token_to_creds(self, token: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
        access = token.get("access_token")
        if not access:
            raise PlatformError("X did not return an access token.")
        self.http.add_secret(access, token.get("refresh_token"))
        creds = dict(base)
        creds["access_token"] = access
        creds["expires_at"] = int(time.time()) + int(token.get("expires_in", 7200) or 7200)
        if token.get("refresh_token"):
            creds["refresh_token"] = token["refresh_token"]
        creds["scope"] = token.get("scope", " ".join(SCOPES))
        return creds

    def _creds(self) -> dict[str, Any]:
        creds = secrets.get_secret(self.platform.value)
        if not creds or not creds.get("access_token"):
            raise PlatformError("X is not connected. Run 'postpilot connect x'.")
        self.http.add_secret(
            creds.get("access_token"), creds.get("refresh_token"), creds.get("client_secret")
        )
        if int(creds.get("expires_at", 0)) - EXPIRY_MARGIN_S <= time.time():
            if not creds.get("refresh_token"):
                raise PlatformError("The X token has expired. Run 'postpilot connect x' again.")
            token = self._token_request(
                creds, {"grant_type": "refresh_token", "refresh_token": creds["refresh_token"]}
            )
            base = {k: v for k, v in creds.items() if k in {"client_id", "client_secret", "refresh_token"}}
            creds = self._token_to_creds(token, base)
            secrets.set_secret(self.platform.value, creds)
        return creds

    def validate(self, draft: PostDraft, media: MediaInfo | None) -> list[str]:
        problems: list[str] = []
        if draft.platform is not Platform.X:
            problems.append("Draft is not for X.")
        problems.extend(disclosure_problems(draft))
        limit = int((draft.extra or {}).get("max_chars", TEXT_MAX))
        length = weighted_length(draft.text or "")
        if length > limit:
            problems.append(f"Post is {length} characters (URLs count as 23); the limit is {limit}.")
        if not (draft.text or "").strip() and draft.media_path is None:
            problems.append("An X post needs text or media.")
        if draft.privacy is not Privacy.PUBLIC:
            problems.append("X posts are public; set privacy to public.")
        if draft.schedule_at is not None and draft.schedule_at.tzinfo is None:
            # X's API cannot schedule; 'postpilot scheduler run' publishes the item at schedule_at.
            problems.append("schedule_at needs a timezone (for example +05:30).")
        if draft.reply_link is not None:
            link = draft.reply_link.strip()
            if not re.fullmatch(r"https?://\S+", link, flags=re.IGNORECASE):
                problems.append("reply_link must be a single http:// or https:// link.")
        if draft.media_path is None:
            return problems
        try:
            path = media_path(draft.media_path)
        except PlatformError as exc:
            problems.append(str(exc))
            return problems
        kind = MEDIA_TYPES.get(path.suffix.lower())
        if kind is None:
            problems.append(f"X does not accept {path.suffix or 'files without an extension'} here.")
            return problems
        size = path.stat().st_size
        if size > LIMITS[kind[1]]:
            problems.append(f"File is {size / 1e6:.1f} MB; X allows {LIMITS[kind[1]] // (1024 * 1024)} MB.")
        long_ok = bool((draft.extra or {}).get("long_video"))
        if kind[1] == "tweet_video" and media is not None and media.duration_s > VIDEO_MAX_S and not long_ok:
            problems.append(
                f"Video is {media.duration_s:.0f} s; X allows 140 s unless the account "
                "can post longer videos (set extra.long_video)."
            )
        return problems

    def publish(self, draft: PostDraft) -> PublishResult:
        try:
            return self._publish(draft)
        except Exception as exc:
            return failed_result(self.platform, exc, "X publish failed", self.http.secrets)

    def _publish(self, draft: PostDraft) -> PublishResult:
        creds = self._creds()
        token = creds["access_token"]
        body: dict[str, Any] = {"text": draft.text or ""}
        if draft.media_path is not None:
            media_id = self._upload(token, media_path(draft.media_path))
            body["media"] = {"media_ids": [media_id]}
        answer = final_create(
            lambda: self.http.json(
                "POST",
                f"{API}/2/tweets",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json=body,
                retries=0,
            ),
            "the X post",
        )
        post_id = (answer.get("data") or {}).get("id")
        if not post_id:
            raise AmbiguousPublishError("X accepted the request but returned no post id; check the account.")
        message = "Posted to X."
        if draft.reply_link:
            message += " " + self._reply_with_link(token, str(post_id), draft.reply_link.strip())
        return PublishResult(
            platform=self.platform,
            ok=True,
            remote_id=str(post_id),
            url=f"https://x.com/i/web/status/{post_id}",
            message=message,
        )

    def _reply_with_link(self, token: str, post_id: str, link: str) -> str:
        """Post ``link`` as a reply under the new post. The main post is live either way, so a
        failure here is reported in the message instead of failing the publish (no duplicates)."""
        try:
            self.http.json(
                "POST",
                f"{API}/2/tweets",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"text": link, "reply": {"in_reply_to_tweet_id": post_id}},
                retries=0,
            )
        except Exception as exc:
            safe = secrets.redact(str(exc), self.http.secrets)
            return f"The link reply was not posted ({safe}); add it by hand."
        return "Link posted as a reply."

    def _upload(self, token: str, path: Path) -> str:
        kind = MEDIA_TYPES.get(path.suffix.lower())
        if kind is None:
            raise PlatformError(f"Unsupported media type {path.suffix}.")
        media_type, category = kind
        size = path.stat().st_size
        auth = {"Authorization": f"Bearer {token}"}
        init = (
            self.http.json(
                "POST",
                f"{API}/2/media/upload/initialize",
                headers={**auth, "Content-Type": "application/json"},
                json={"media_type": media_type, "total_bytes": size, "media_category": category},
            ).get("data")
            or {}
        )
        media_id = init.get("id")
        if not media_id:
            raise PlatformError("X did not return a media id.")

        for index, (start, length) in enumerate(chunk_ranges(size, APPEND_CHUNK)):
            chunk = read_range(path, start, length)
            self.http.request(
                "POST",
                f"{API}/2/media/upload/{media_id}/append",
                headers=auth,
                data={"segment_index": str(index)},
                files={"media": ("chunk", chunk, "application/octet-stream")},
                timeout=UPLOAD_TIMEOUT,
            )

        final = (
            self.http.json("POST", f"{API}/2/media/upload/{media_id}/finalize", headers=auth).get("data")
            or {}
        )
        info = final.get("processing_info")
        if info and info.get("state") not in {"succeeded", None}:

            def fetch() -> dict[str, Any]:
                got = self.http.json(
                    "GET",
                    f"{API}/2/media/upload",
                    headers=auth,
                    params={"command": "STATUS", "media_id": str(media_id)},
                )
                return (got.get("data") or {}).get("processing_info") or {"state": "succeeded"}

            info = poll(
                fetch,
                lambda i: i.get("state") in {"succeeded", "failed"},
                interval=float(info.get("check_after_secs") or 5),
                timeout=self.poll_timeout,
                what="X to process the media",
                next_interval=lambda i: i.get("check_after_secs"),
            )
            if info.get("state") != "succeeded":
                detail = (info.get("error") or {}).get("message") or info.get("state")
                raise PlatformError(f"X could not process the media ({detail}).")
        return str(media_id)
