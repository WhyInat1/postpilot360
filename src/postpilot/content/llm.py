"""Optional Anthropic client used for richer copy. Everything works without it."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from postpilot.errors import PostPilotError

DEFAULT_MODEL = "claude-sonnet-5-6"
SECRET_SERVICE = "anthropic"  # noqa: S105 - keychain service name, not a secret  # nosec B105


class LLMUnavailable(PostPilotError, RuntimeError):
    """The `ai` extra is not installed or no Anthropic key is stored."""


def _secret(service: str, key: str) -> str | None:
    try:
        from postpilot import secrets
    except ImportError:
        return None
    getter = getattr(secrets, "get", None) or getattr(secrets, "get_secret", None)
    if getter is None:
        return None
    try:
        value = getter(service, key)
    except RuntimeError:
        return None
    if isinstance(value, dict):
        value = value.get(key)
    return value if isinstance(value, str) and value else None


def _setting(name: str, default: Any = None) -> Any:
    try:
        from postpilot.config import get_settings
    except ImportError:
        return default
    value = getattr(get_settings(), name, None)
    return default if value is None else value


def model_name() -> str:
    return os.environ.get("POSTPILOT_ANTHROPIC_MODEL") or _setting("anthropic_model", DEFAULT_MODEL)


def get_client() -> Any:
    """Create an Anthropic client with the key from the keychain, or raise LLMUnavailable."""
    try:
        import anthropic
    except ImportError:
        raise LLMUnavailable("install the AI extra: pip install 'postpilot360[ai]'") from None
    key = _secret(SECRET_SERVICE, "api_key")
    if not key:
        raise LLMUnavailable("no Anthropic API key stored under service 'anthropic', key 'api_key'")
    return anthropic.Anthropic(api_key=key, max_retries=3, timeout=60.0)


def resolve_client(client: Any = None, use_llm: bool | None = None) -> Any | None:
    """Pick the client to use.

    use_llm=False never uses a model. use_llm=None uses one if it is available.
    use_llm=True requires one and raises LLMUnavailable otherwise.
    """
    if use_llm is False:
        return None
    if client is not None:
        return client
    try:
        return get_client()
    except LLMUnavailable:
        if use_llm:
            raise
        return None


def complete(client: Any, system: str, user: str, *, max_tokens: int = 2000, model: str | None = None) -> str:
    """Send one message and return the concatenated text blocks."""
    msg = client.messages.create(
        model=model or model_name(),
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    parts = []
    for block in getattr(msg, "content", []) or []:
        text = getattr(block, "text", None)
        if text is None and isinstance(block, dict):
            text = block.get("text")
        if text:
            parts.append(text)
    return "".join(parts)


_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json(text: str) -> Any:
    """Parse JSON from a model reply, tolerating code fences and leading prose."""
    m = _FENCE_RE.search(text)
    candidate = m.group(1) if m else text
    candidate = candidate.strip()
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (candidate.find("{"), candidate.find("[")) if i >= 0]
    if not starts:
        raise ValueError("model reply contained no JSON")
    start = min(starts)
    end = max(candidate.rfind("}"), candidate.rfind("]"))
    if end <= start:
        raise ValueError("model reply contained no JSON")
    return json.loads(candidate[start : end + 1])
