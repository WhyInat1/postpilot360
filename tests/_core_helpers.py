"""Shared helpers for the core (config, queue, CLI, MCP) tests."""

from __future__ import annotations

import sys
import types
from pathlib import Path

from postpilot import config
from postpilot.models import MediaInfo, Platform, PostDraft, PublishResult
from postpilot.platforms.base import Publisher


def make_home(tmp_path: Path, monkeypatch) -> Path:
    home = tmp_path / "pphome"
    monkeypatch.setenv(config.HOME_ENV, str(home))
    config.get_settings.cache_clear()
    config.init_config()
    (home / "media").mkdir(parents=True, exist_ok=True)
    return home


class FakePublisher(Publisher):
    def __init__(self, platform: Platform, ok: bool = True, problems: list[str] | None = None,
                 raises: Exception | None = None) -> None:
        self.platform = platform
        self.ok = ok
        self.problems = problems or []
        self.raises = raises
        self.published: list[PostDraft] = []
        self.connected = True

    def is_connected(self) -> bool:
        return self.connected

    def connect(self) -> None:
        self.connected = True

    def validate(self, draft: PostDraft, media: MediaInfo | None) -> list[str]:
        return list(self.problems)

    def publish(self, draft: PostDraft) -> PublishResult:
        if self.raises is not None:
            raise self.raises
        self.published.append(draft)
        return PublishResult(
            platform=self.platform,
            ok=self.ok,
            remote_id="abc123" if self.ok else None,
            url="https://example.invalid/abc123" if self.ok else None,
            message="done" if self.ok else "upload rejected",
        )


def install_fake_registry(monkeypatch, publishers: dict[Platform, FakePublisher]) -> None:
    mod = types.ModuleType("postpilot.platforms.registry")

    def get_publisher(platform):
        return publishers[Platform(platform)]

    mod.get_publisher = get_publisher
    monkeypatch.setitem(sys.modules, "postpilot.platforms.registry", mod)


def media_file(home: Path, name: str = "clip.mp4", data: bytes = b"fake video bytes") -> Path:
    p = home / "media" / name
    p.write_bytes(data)
    return p


def fake_module(monkeypatch, name: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    monkeypatch.setitem(sys.modules, name, mod)
    return mod
