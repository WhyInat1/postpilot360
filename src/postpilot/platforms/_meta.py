"""Shared Meta (Facebook / Instagram) Graph API helpers."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from postpilot import secrets
from postpilot.models import Platform
from postpilot.platforms._http import Http, setting
from postpilot.platforms._oauth import Prompt, ask
from postpilot.platforms.base import PlatformError

GRAPH_HOST = "https://graph.facebook.com"
GRAPH_VIDEO_HOST = "https://graph-video.facebook.com"
RUPLOAD_HOST = "https://rupload.facebook.com"
DEFAULT_GRAPH_VERSION = "v26.0"


def graph_version() -> str:
    return str(setting("graph_api_version", DEFAULT_GRAPH_VERSION))


def graph_url(path: str, host: str = GRAPH_HOST) -> str:
    return f"{host}/{graph_version()}/{path.lstrip('/')}"


def appsecret_proof(token: str, app_secret: str) -> str:
    """HMAC-SHA256 of the token keyed by the app secret, as Meta recommends for server calls."""
    return hmac.new(app_secret.encode(), token.encode(), hashlib.sha256).hexdigest()


def auth(token: str, app_secret: str | None) -> tuple[dict[str, str], dict[str, str]]:
    """(headers, params) for an authenticated Graph call. The token stays out of URLs."""
    headers = {"Authorization": f"OAuth {token}"}
    params = {"appsecret_proof": appsecret_proof(token, app_secret)} if app_secret else {}
    return headers, params


def graph_error_code(payload: Any) -> int | None:
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        code = payload["error"].get("code")
        return int(code) if isinstance(code, int) else None
    return None


def connect_meta(
    platform: Platform,
    http: Http,
    prompt: Prompt,
    *,
    app_id: str | None = None,
    app_secret: str | None = None,
    user_token: str | None = None,
    page_id: str | None = None,
) -> dict[str, Any]:
    """Swap a short-lived user token for long-lived Page credentials and store them.

    The user creates their own Meta app, then copies a User access token from the
    Graph API Explorer (or their own Facebook Login). We exchange it for a
    long-lived user token, then read the Page token, which does not expire while
    the user keeps their role on the Page and the app stays authorised.
    """
    app_id = ask(prompt, "Meta App ID", value=app_id)
    app_secret = ask(prompt, "Meta App Secret", secret=True, value=app_secret)
    user_token = ask(prompt, "User access token (from Graph API Explorer)", secret=True, value=user_token)
    secrets.remember({"app_secret": app_secret, "user_token": user_token})
    http.add_secret(app_secret, user_token)

    exchanged = http.json(
        "GET",
        graph_url("oauth/access_token"),
        params={
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": user_token,
        },
    )
    long_token = exchanged.get("access_token")
    if not long_token:
        raise PlatformError("Meta did not return a long-lived token. Check the App ID and App Secret.")
    secrets.remember({"user_token": long_token})
    http.add_secret(long_token)

    headers, params = auth(long_token, app_secret)
    pages = http.json(
        "GET",
        graph_url("me/accounts"),
        headers=headers,
        params={**params, "fields": "id,name,access_token,instagram_business_account", "limit": "100"},
    ).get("data", [])
    if not pages:
        raise PlatformError(
            "No Facebook Pages found for this user. The token needs pages_show_list and the user "
            "must have a role on the Page."
        )
    if page_id is None and len(pages) > 1:
        listing = ", ".join(f"{p.get('name')} ({p.get('id')})" for p in pages)
        page_id = ask(prompt, f"Page ID to use [{listing}]")
    page = pages[0] if page_id is None else next((p for p in pages if p.get("id") == page_id), None)
    if page is None:
        raise PlatformError(f"Page {page_id} is not in the list of Pages this user manages.")
    page_token = page.get("access_token")
    if not page_token:
        raise PlatformError("Meta did not return a Page access token; the user needs a role on the Page.")
    http.add_secret(page_token)

    creds: dict[str, Any] = {
        "app_id": app_id,
        "app_secret": app_secret,
        "user_token": long_token,
        "page_id": page["id"],
        "page_name": page.get("name", ""),
        "page_token": page_token,
    }
    if platform is Platform.INSTAGRAM:
        ig = (page.get("instagram_business_account") or {}).get("id")
        if not ig:
            raise PlatformError(
                f"Page {page.get('name')} has no linked Instagram professional account. Link one in "
                "Meta Business Suite, then connect again."
            )
        creds["ig_user_id"] = ig
    secrets.set_secret(platform.value, creds)
    return creds
