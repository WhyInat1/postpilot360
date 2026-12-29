"""Shared data models. Every module talks through these types."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field, field_validator


class Platform(str, Enum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"
    LINKEDIN = "linkedin"
    X = "x"


class Privacy(str, Enum):
    PUBLIC = "public"
    UNLISTED = "unlisted"
    PRIVATE = "private"


class AIUsage(str, Enum):
    """How much AI went into a post. Drives disclosure checks on every platform."""

    NONE = "none"
    ASSISTIVE = "assistive"  # scripts, captions, upscaling, own-voice voice-over
    SYNTHETIC_UNREALISTIC = "synthetic_unrealistic"  # clearly stylised or animated
    SYNTHETIC_REALISTIC = "synthetic_realistic"  # could pass as real: must be disclosed


class MediaInfo(BaseModel):
    """Result of probing a media file with ffprobe."""

    path: Path
    width: int
    height: int
    duration_s: float
    fps: float
    video_codec: str
    audio_codec: str | None = None
    size_bytes: int
    bitrate_kbps: int | None = None

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.height else 0.0

    @property
    def is_vertical(self) -> bool:
        return self.height > self.width


class PostDraft(BaseModel):
    """One piece of content aimed at one platform."""

    platform: Platform
    media_path: Path | None = None
    title: str = ""  # YouTube title / LinkedIn article title; ignored where not used
    text: str = ""  # description / caption / post body
    tags: list[str] = Field(default_factory=list)  # YouTube tags; hashtags are written into text
    privacy: Privacy = Privacy.PUBLIC
    thumbnail_path: Path | None = None
    schedule_at: datetime | None = None
    made_for_kids: bool = False
    contains_synthetic_media: bool = False  # YouTube altered/synthetic disclosure
    category_id: str = "28"  # YouTube: 28 = Science & Technology
    playlist_id: str | None = None
    extra: dict = Field(default_factory=dict)  # platform-specific options
    ai_usage: AIUsage = AIUsage.NONE
    rights_ids: list[str] = Field(default_factory=list)  # rights ledger ids for every asset used
    brief_id: str | None = None
    variant_of: str | None = None  # master asset id for repurposed cuts
    asci_label: str | None = None  # "Ad", "Collaboration", "Employee"... (ASCI, India)
    reply_link: str | None = None  # X: link posted as a reply under the post
    manual_steps: list[str] = Field(default_factory=list)  # in-app steps the API cannot do

    @field_validator("schedule_at", mode="after")
    @classmethod
    def _aware_schedule(cls, value: datetime | None) -> datetime | None:
        """A time without an offset means wall-clock time in the configured ``timezone``."""
        if value is None:
            return None
        from postpilot.timeutil import to_aware

        return to_aware(value)

    @property
    def item_type(self) -> str:
        """``post`` for normal posts, ``reply`` for comment replies (set in ``extra``)."""
        return str((self.extra or {}).get("item_type", "post"))

    def fingerprint(self, files: tuple[Path | None, Path | None] | None = None) -> str:
        """Hash of the media bytes plus every field that changes what is published.

        The approval gate stores this hash; publishing refuses if it no longer matches,
        so nothing can be swapped after a human approved it.

        Optional fields added after version 0.1 are hashed only when they differ from
        their defaults, so drafts that do not use them keep the same fingerprint.
        Bookkeeping fields (``brief_id``, ``variant_of``) do not change what goes live
        and are not hashed.

        ``files`` reads the media and thumbnail bytes from other paths (the private copies
        the queue uploads from) while hashing the draft's own fields unchanged.
        """
        h = hashlib.sha256()
        h.update(self.model_dump_json(exclude={"extra", *_OPTIONAL_FIELDS}).encode())
        h.update(repr(sorted(self.extra.items())).encode())
        for name in _HASHED_OPTIONAL:
            value = getattr(self, name)
            if value != _OPTIONAL_DEFAULTS[name]:
                h.update(f"|{name}=".encode())
                h.update(repr(value.value if isinstance(value, Enum) else value).encode())
        for p in files if files is not None else (self.media_path, self.thumbnail_path):
            if p is not None and Path(p).is_file():
                with open(p, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
        return h.hexdigest()


_HASHED_OPTIONAL = ("ai_usage", "rights_ids", "asci_label", "reply_link", "manual_steps")
_OPTIONAL_FIELDS = frozenset({*_HASHED_OPTIONAL, "brief_id", "variant_of"})
_OPTIONAL_DEFAULTS: dict[str, object] = {
    "ai_usage": AIUsage.NONE,
    "rights_ids": [],
    "asci_label": None,
    "reply_link": None,
    "manual_steps": [],
}


class PublishResult(BaseModel):
    platform: Platform
    ok: bool
    remote_id: str | None = None
    url: str | None = None
    message: str = ""
    published_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    # True when the final "create post" call failed in a way that does not prove the post is
    # NOT live (timeout, dropped connection, 5xx, no id in the answer). The queue then marks the
    # item ``needs_check`` instead of ``failed`` so nobody re-publishes a post that went live.
    ambiguous: bool = False


class TrendItem(BaseModel):
    source: str  # "youtube", "google_trends", "reddit"
    title: str
    url: str | None = None
    score: float = 0.0  # normalised 0..1 within its source
    region: str = "IN"
    category: str | None = None
    meta: dict = Field(default_factory=dict)


class TopicIdea(BaseModel):
    topic: str
    angle: str
    why_now: str
    sources: list[str] = Field(default_factory=list)
    formats: list[str] = Field(default_factory=list)  # e.g. ["youtube_long", "reel"]
    niche_hits: list[str] = Field(default_factory=list)  # niche keywords the source trend matched
    relevance: float = 0.0  # 0..1: matched keywords / min(3, number of niche keywords)
