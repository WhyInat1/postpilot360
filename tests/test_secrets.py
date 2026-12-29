# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import keyring.core
import pytest
from keyring.errors import KeyringError
from pp_fakes import setup_env

from postpilot import secrets


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def test_service_name_is_namespaced():
    assert secrets.service_name("youtube") == "postpilot360:youtube"
    assert secrets.service_name("YouTube") == "postpilot360:youtube"


@pytest.mark.parametrize("bad", ["", "a b", "../x", "x:y", "ü"])
def test_service_name_rejects_bad_namespaces(bad):
    with pytest.raises(secrets.SecretsError):
        secrets.service_name(bad)


def test_set_get_delete_roundtrip_json(env):
    value = {"access_token": "tok-1234567890", "page_id": "42", "nested": {"a": [1, 2]}}
    secrets.set_secret("facebook", value)
    assert env.ring.store[("postpilot360:facebook", "credentials")].startswith("{")
    assert secrets.get_secret("facebook") == value
    assert secrets.has_secret("facebook")
    assert secrets.delete_secret("facebook") is True
    assert secrets.get_secret("facebook") is None
    assert secrets.delete_secret("facebook") is False
    assert not secrets.has_secret("facebook")


def test_custom_key_and_default():
    assert secrets.get_secret("x", key="other", default={"d": 1}) == {"d": 1}
    secrets.set_secret("x", "plain-string-value", key="other")
    assert secrets.get_secret("x", key="other") == "plain-string-value"


def test_non_json_value_rejected():
    with pytest.raises(secrets.SecretsError):
        secrets.set_secret("x", {"bad": object()})


def test_corrupt_entry_raises_helpful_error(env):
    env.ring.store[("postpilot360:linkedin", "credentials")] = "not json"
    with pytest.raises(secrets.SecretsError) as err:
        secrets.get_secret("linkedin")
    assert "postpilot connect linkedin" in str(err.value)


def test_keyring_failure_is_wrapped_without_secret(monkeypatch):
    class Broken(keyring.backend.KeyringBackend):
        priority = 1

        def get_password(self, service, username):
            raise KeyringError("locked")

        def set_password(self, service, username, password):
            raise KeyringError(f"cannot store {password}")

        def delete_password(self, service, username):
            raise KeyringError("locked")

    monkeypatch.setattr(keyring.core, "_keyring_backend", Broken())
    with pytest.raises(secrets.SecretsError) as err:
        secrets.set_secret("x", {"access_token": "super-secret-token-value"})
    assert "super-secret-token-value" not in str(err.value)
    with pytest.raises(secrets.SecretsError):
        secrets.get_secret("x")
    assert secrets.has_secret("x") is False


def test_mask():
    assert secrets.mask(None) == ""
    assert secrets.mask("short") == "****"
    assert secrets.mask("abcdefghijklmnop") == "****mnop"
    assert "abcdefghijkl" not in secrets.mask("abcdefghijklmnop")


def test_mask_mapping_masks_only_secret_keys():
    out = secrets.mask_mapping(
        {"access_token": "abcdefghijklmnop", "page_id": "123", "inner": {"client_secret": "zzzzzzzzzzzzzz"}}
    )
    assert out["access_token"] == "****mnop"
    assert out["page_id"] == "123"
    assert out["inner"]["client_secret"] == "****zzzz"


def test_redact_known_values_and_patterns():
    secrets.set_secret("youtube", {"refresh_token": "1//refresh-abcdef", "client_id": "public-client-id"})
    text = (
        "boom 1//refresh-abcdef Authorization: Bearer eyJhbGciOi.payload.sig "
        "url?access_token=AAAA1234&x=1 {'client_secret': 'shh-secret'} public-client-id"
    )
    out = secrets.redact(text)
    assert "1//refresh-abcdef" not in out
    assert "eyJhbGciOi" not in out
    assert "AAAA1234" not in out
    assert "shh-secret" not in out
    assert "public-client-id" in out  # ids are not secrets
    assert "x=1" in out


def test_redact_extra_values():
    assert "hunter22" not in secrets.redact("pw hunter22", extra=["hunter22", None])


def test_redact_does_not_touch_status_code():
    assert secrets.redact("status_code=ERROR") == "status_code=ERROR"
