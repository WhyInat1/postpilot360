"""Test helpers for the platform, secrets and analytics tests: an in-memory keyring,
an allowed media folder, and a no-op sleep."""

from __future__ import annotations

from pathlib import Path

import keyring
import keyring.core
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from postpilot import config, secrets
from postpilot.platforms import _http


class MemoryKeyring(KeyringBackend):
    priority = 1  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.store:
            raise PasswordDeleteError("missing")
        del self.store[(service, username)]


class Env:
    def __init__(self, ring: MemoryKeyring, media_dir: Path, sleeps: list[float]) -> None:
        self.ring = ring
        self.media_dir = media_dir
        self.sleeps = sleeps

    def video(self, name: str = "clip.mp4", size: int = 100_000) -> Path:
        path = self.media_dir / name
        with open(path, "wb") as f:
            remaining = size
            block = bytes(range(256)) * 4096
            while remaining > 0:
                piece = block[: min(len(block), remaining)]
                f.write(piece)
                remaining -= len(piece)
        return path


def setup_env(monkeypatch, tmp_path: Path) -> Env:
    """Install a memory keyring, an allowed media dir and a recording sleep."""
    ring = MemoryKeyring()
    monkeypatch.setattr(keyring.core, "_keyring_backend", ring)

    media = tmp_path / "media"
    media.mkdir()
    settings = config.Settings(allowed_media_dirs=[media])
    monkeypatch.setattr(config, "get_settings", lambda: settings)

    sleeps: list[float] = []
    monkeypatch.setattr(_http, "sleep", sleeps.append)
    secrets._forget_all()
    return Env(ring, media, sleeps)
