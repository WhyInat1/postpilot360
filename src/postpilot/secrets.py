"""Keychain storage for tokens and API keys.

Everything secret goes through this module and nowhere else. Values are stored as
JSON in the OS keychain (macOS Keychain, Windows Credential Manager, Secret Service
on Linux) under a namespaced service name such as ``postpilot360:youtube``.

Every value read or written here is also remembered in memory, for this process
only, so ``redact()`` can scrub it from error text before it reaches a log or a user.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterable
from typing import Any

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from postpilot.errors import PostPilotError

SERVICE_PREFIX = "postpilot360"
DEFAULT_KEY = "credentials"
MASK = "****"

_NAMESPACE_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
_MIN_SECRET_LEN = 6
_SECRET_KEY_HINTS = ("token", "secret", "password", "verifier", "proof", "api_key", "apikey", "key")

_known: set[str] = set()
_known_lock = threading.Lock()

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)\b(bearer|oauth|basic)\s+[A-Za-z0-9._~+/=\-]{6,}"), r"\1 " + MASK),
    (
        re.compile(
            r"(?i)\b(access_token|refresh_token|id_token|client_secret|code_verifier|appsecret_proof"
            r"|fb_exchange_token|api_key|apikey|client_id_secret|code|password|token)=([^&\s\"']+)"
        ),
        r"\1=" + MASK,
    ),
    (
        re.compile(
            r"(?i)([\"'](?:access_token|refresh_token|id_token|client_secret|token|code_verifier"
            r"|appsecret_proof|api_key|password)[\"']\s*:\s*[\"'])([^\"']+)([\"'])"
        ),
        r"\1" + MASK + r"\3",
    ),
]


class SecretsError(PostPilotError, RuntimeError):
    """Raised when the keychain is unavailable or a stored value is unreadable."""


def service_name(namespace: str) -> str:
    """Keychain service name for a namespace, e.g. ``postpilot360:youtube``."""
    ns = str(getattr(namespace, "value", namespace)).strip().lower()
    if not _NAMESPACE_RE.match(ns):
        raise SecretsError(
            f"Invalid secrets namespace {ns!r}; use lowercase letters, digits, '-', '_' or '.'."
        )
    return f"{SERVICE_PREFIX}:{ns}"


def _check_key(key: str) -> str:
    if not key or len(key) > 128 or any(c in key for c in "\r\n\x00"):
        raise SecretsError("Invalid secret key name.")
    return key


def remember(value: Any, *, key_hint: str | None = None) -> None:
    """Register secret strings in ``value`` so ``redact()`` scrubs them.

    Plain strings are always registered. In dicts, only values whose key looks
    secret (token, secret, password, ...) are registered, so IDs stay readable.
    """
    found: list[str] = []

    def walk(v: Any, hint: str | None) -> None:
        if isinstance(v, str):
            if hint is None or any(h in hint.lower() for h in _SECRET_KEY_HINTS):
                if len(v) >= _MIN_SECRET_LEN:
                    found.append(v)
        elif isinstance(v, dict):
            for k, sub in v.items():
                walk(sub, str(k))
        elif isinstance(v, (list, tuple)):
            for sub in v:
                walk(sub, hint)

    walk(value, key_hint)
    if found:
        with _known_lock:
            _known.update(found)


def set_secret(namespace: str, value: Any, key: str = DEFAULT_KEY) -> None:
    """Store a JSON-serialisable value in the keychain."""
    service = service_name(namespace)
    _check_key(key)
    try:
        payload = json.dumps(value, separators=(",", ":"), sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise SecretsError(f"Value for {service} is not JSON-serialisable.") from exc
    remember(value)
    try:
        keyring.set_password(service, key, payload)
    except KeyringError as exc:
        raise SecretsError(
            f"Could not write to the OS keychain for {service} ({type(exc).__name__}). "
            "Make sure a keychain/credential manager is available and unlocked."
        ) from None


def get_secret(namespace: str, key: str = DEFAULT_KEY, default: Any = None) -> Any:
    """Read a value from the keychain, or ``default`` when nothing is stored."""
    service = service_name(namespace)
    _check_key(key)
    try:
        raw = keyring.get_password(service, key)
    except KeyringError as exc:
        raise SecretsError(
            f"Could not read the OS keychain for {service} ({type(exc).__name__}). "
            "Make sure a keychain/credential manager is available and unlocked."
        ) from None
    if raw is None:
        return default
    try:
        value = json.loads(raw)
    except ValueError:
        raise SecretsError(
            f"The keychain entry for {service} is not valid JSON. "
            f"Run 'postpilot connect {service.split(':', 1)[1]}' again."
        ) from None
    remember(value)
    return value


def delete_secret(namespace: str, key: str = DEFAULT_KEY) -> bool:
    """Remove a value. Returns False if nothing was stored."""
    service = service_name(namespace)
    _check_key(key)
    try:
        if keyring.get_password(service, key) is None:
            return False
        keyring.delete_password(service, key)
    except PasswordDeleteError:
        return False
    except KeyringError as exc:
        raise SecretsError(
            f"The OS keychain refused to remove {service} ({type(exc).__name__})."
        ) from None
    return True


def has_secret(namespace: str, key: str = DEFAULT_KEY) -> bool:
    try:
        return get_secret(namespace, key) is not None
    except SecretsError:
        return False


def mask(value: str | None, visible: int = 4) -> str:
    """Show only the last few characters of a secret: ``****wxyz``.

    Short values are fully masked so nothing useful leaks.
    """
    if not value:
        return ""
    if len(value) < 12 or visible <= 0:
        return MASK
    return MASK + value[-visible:]


def mask_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Copy of ``data`` with secret-looking values masked, for status displays."""
    out: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(v, dict):
            out[k] = mask_mapping(v)
        elif isinstance(v, str) and any(h in k.lower() for h in _SECRET_KEY_HINTS):
            out[k] = mask(v)
        else:
            out[k] = v
    return out


def redact(text: object, extra: Iterable[str | None] = ()) -> str:
    """Remove known secrets and common token patterns from ``text``."""
    out = str(text)
    with _known_lock:
        values = set(_known)
    values.update(v for v in extra if v and len(v) >= _MIN_SECRET_LEN)
    for v in sorted(values, key=len, reverse=True):
        if v in out:
            out = out.replace(v, MASK)
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    return out


def _forget_all() -> None:
    """Test helper: clear the in-memory list of known secrets."""
    with _known_lock:
        _known.clear()
