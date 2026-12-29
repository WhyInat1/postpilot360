from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from postpilot import config
from postpilot.models import Platform, Privacy


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    h = tmp_path / "home"
    monkeypatch.setenv(config.HOME_ENV, str(h))
    config.get_settings.cache_clear()
    yield h
    config.get_settings.cache_clear()


def test_home_env_override(home):
    assert config.postpilot_home() == home.resolve()
    assert config.config_path() == home.resolve() / "config.toml"


def test_defaults_without_file(home):
    s = config.get_settings()
    assert s.region == "US"  # TZ=UTC (conftest): no country hint
    assert s.timezone == "UTC"
    assert s.mcp_can_approve is False
    assert s.niche_keywords == []
    assert all(v is False for v in s.auto_approve.values())
    assert set(s.auto_approve) == set(Platform)
    assert s.default_privacy[Platform.YOUTUBE] is Privacy.PRIVATE
    assert s.allowed_media_dirs == [home.resolve() / "media"]
    assert s.linkedin_version.isdigit() and len(s.linkedin_version) == 6
    assert s.graph_api_version.startswith("v")


def test_init_config_writes_private_file(home):
    path = config.init_config()
    assert path.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(home.stat().st_mode) == 0o700
    text = path.read_text()
    assert "auto_approve" in text
    assert "keychain" in text
    s = config.load_settings(path)
    assert s == config.Settings()


def test_init_does_not_overwrite(home):
    path = config.init_config()
    path.write_text('region = "IN"\n')
    config.init_config()
    assert config.load_settings(path).region == "IN"
    config.init_config(overwrite=True)
    assert config.load_settings(path).region == "US"


def test_init_with_custom_dirs_and_niche(home, tmp_path):
    media = tmp_path / "videos"
    media.mkdir()
    config.init_config(media_dirs=[media], niche_keywords=["LED", "expo"])
    s = config.reload_settings()
    assert s.allowed_media_dirs == [media.resolve()]
    assert s.niche_keywords == ["LED", "expo"]


def test_partial_toml_fills_missing_platforms(home):
    home.mkdir(parents=True)
    (home / "config.toml").write_text('[auto_approve]\nyoutube = true\n[default_privacy]\nx = "private"\n')
    s = config.get_settings()
    assert s.is_auto_approve("youtube") is True
    assert s.is_auto_approve(Platform.LINKEDIN) is False
    assert s.privacy_for("x") is Privacy.PRIVATE
    assert s.privacy_for("youtube") is Privacy.PRIVATE


def test_unknown_key_rejected(home):
    home.mkdir(parents=True)
    (home / "config.toml").write_text('auto_aprove = true\n')
    with pytest.raises(config.ConfigError):
        config.load_settings()


def test_bad_toml_rejected(home):
    home.mkdir(parents=True)
    (home / "config.toml").write_text("this is = = not toml")
    with pytest.raises(config.ConfigError):
        config.load_settings()


@pytest.mark.parametrize("field,value", [("linkedin_version", "2026-05"), ("graph_api_version", "26.0")])
def test_version_validation(home, field, value):
    with pytest.raises(ValueError):
        config.Settings(**{field: value})


def test_get_settings_is_cached(home):
    assert config.get_settings() is config.get_settings()
    first = config.get_settings()
    assert config.reload_settings() is not first


def test_media_output_dir(home, tmp_path):
    s = config.Settings(allowed_media_dirs=[tmp_path])
    assert s.media_output_dir == tmp_path.resolve() / "postpilot-out"
    s2 = config.Settings(allowed_media_dirs=[tmp_path], output_dir=tmp_path / "out")
    assert s2.media_output_dir == (tmp_path / "out").resolve()


def test_assert_allowed_inside(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    f = media / "a.mp4"
    f.write_bytes(b"x")
    s = config.Settings(allowed_media_dirs=[media])
    assert config.assert_allowed(f, s) == f.resolve()
    assert config.assert_allowed(str(media / "sub" / ".." / "a.mp4"), s) == f.resolve()


def test_assert_allowed_rejects_outside_and_traversal(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    s = config.Settings(allowed_media_dirs=[media])
    with pytest.raises(config.PathNotAllowedError):
        config.assert_allowed(outside, s)
    with pytest.raises(config.PathNotAllowedError):
        config.assert_allowed(media / ".." / "secret.txt", s)
    sibling = tmp_path / "media-evil"
    sibling.mkdir()
    (sibling / "b.mp4").write_bytes(b"x")
    with pytest.raises(config.PathNotAllowedError):
        config.assert_allowed(sibling / "b.mp4", s)


@pytest.mark.skipif(os.name != "posix", reason="symlinks")
def test_assert_allowed_resolves_symlinks(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    outside = tmp_path / "passwd"
    outside.write_text("x")
    link = media / "innocent.mp4"
    link.symlink_to(outside)
    s = config.Settings(allowed_media_dirs=[media])
    with pytest.raises(config.PathNotAllowedError):
        config.assert_allowed(link, s)


@pytest.mark.skipif(os.name != "posix", reason="symlinks")
def test_allowed_dir_itself_a_symlink(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "a.mp4").write_bytes(b"x")
    link_dir = tmp_path / "linkdir"
    link_dir.symlink_to(real)
    s = config.Settings(allowed_media_dirs=[link_dir])
    assert config.assert_allowed(link_dir / "a.mp4", s) == (real / "a.mp4").resolve()


def test_assert_allowed_missing_file(tmp_path):
    s = config.Settings(allowed_media_dirs=[tmp_path])
    with pytest.raises(FileNotFoundError):
        config.assert_allowed(tmp_path / "nope.mp4", s)
    missing = tmp_path / "nope.mp4"
    assert config.assert_allowed(missing, s, must_exist=False) == missing.resolve()


def test_assert_allowed_no_dirs(tmp_path):
    s = config.Settings(allowed_media_dirs=[])
    with pytest.raises(config.PathNotAllowedError):
        config.assert_allowed(tmp_path / "a.mp4", s)


def test_assert_allowed_null_byte(tmp_path):
    s = config.Settings(allowed_media_dirs=[tmp_path])
    with pytest.raises((config.PathNotAllowedError, ValueError)):
        config.assert_allowed(str(tmp_path) + "/a\x00.mp4", s)
