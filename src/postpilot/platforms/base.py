"""Publisher interface every platform connector implements."""

from __future__ import annotations

from abc import ABC, abstractmethod

from postpilot.errors import PostPilotError
from postpilot.models import MediaInfo, Platform, PostDraft, PublishResult


class PlatformError(PostPilotError, RuntimeError):
    """Raised for any platform failure. The message must never contain tokens or secrets."""


class Publisher(ABC):
    platform: Platform

    @abstractmethod
    def is_connected(self) -> bool:
        """True if credentials for this platform exist in the keychain."""

    @abstractmethod
    def connect(self) -> None:
        """Run the platform's official OAuth flow and store tokens in the keychain."""

    @abstractmethod
    def validate(self, draft: PostDraft, media: MediaInfo | None) -> list[str]:
        """Return a list of human-readable problems (empty list = ready to publish)."""

    @abstractmethod
    def publish(self, draft: PostDraft) -> PublishResult:
        """Upload and publish. Must only be called by the approval gate (postpilot.queue)."""
