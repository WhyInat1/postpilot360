# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import pytest
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.models import Platform
from postpilot.platforms.base import PlatformError, Publisher
from postpilot.platforms.registry import connection_status, get_publisher, publisher_class


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


@pytest.mark.parametrize("platform", list(Platform))
def test_every_platform_has_a_publisher(platform):
    pub = get_publisher(platform)
    assert isinstance(pub, Publisher)
    assert pub.platform is platform
    assert publisher_class(platform.value) is type(pub)


def test_aliases_and_unknown():
    assert get_publisher("twitter").platform is Platform.X
    assert get_publisher(" YouTube ").platform is Platform.YOUTUBE
    with pytest.raises(PlatformError, match="tiktok"):
        get_publisher("tiktok")


def test_connection_status_reads_keychain():
    assert connection_status() == {p.value: False for p in Platform}
    secrets.set_secret("x", {"access_token": "abcdefgh", "refresh_token": "ijklmnop"})
    assert connection_status()["x"] is True
