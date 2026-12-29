"""Look up the Publisher for a platform. Imports are lazy so one broken SDK can't block the rest."""

from __future__ import annotations

from importlib import import_module
from typing import Any

from postpilot.models import Platform
from postpilot.platforms.base import PlatformError, Publisher

_PUBLISHERS: dict[Platform, tuple[str, str]] = {
    Platform.YOUTUBE: ("postpilot.platforms.youtube", "YouTubePublisher"),
    Platform.INSTAGRAM: ("postpilot.platforms.instagram", "InstagramPublisher"),
    Platform.FACEBOOK: ("postpilot.platforms.facebook", "FacebookPublisher"),
    Platform.LINKEDIN: ("postpilot.platforms.linkedin", "LinkedInPublisher"),
    Platform.X: ("postpilot.platforms.x", "XPublisher"),
}


def _platform(value: Platform | str) -> Platform:
    if isinstance(value, Platform):
        return value
    name = str(value).strip().lower()
    if name == "twitter":
        name = "x"
    try:
        return Platform(name)
    except ValueError:
        options = ", ".join(p.value for p in Platform)
        raise PlatformError(f"Unknown platform {value!r}. Choose one of: {options}.") from None


def publisher_class(platform: Platform | str) -> type[Publisher]:
    module_name, class_name = _PUBLISHERS[_platform(platform)]
    return getattr(import_module(module_name), class_name)


def get_publisher(platform: Platform | str, **kwargs: Any) -> Publisher:
    """A ready Publisher instance. ``kwargs`` go to the class constructor (handy in tests)."""
    return publisher_class(platform)(**kwargs)


def connection_status() -> dict[str, bool]:
    """{platform: connected?} for every platform, reading only the keychain."""
    status: dict[str, bool] = {}
    for p in Platform:
        try:
            status[p.value] = get_publisher(p).is_connected()
        except Exception:  # a missing keychain means "not connected"
            status[p.value] = False
    return status
