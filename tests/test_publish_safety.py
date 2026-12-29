"""Regression tests for duplicate-post safety (M2): no retries on the final create call, and
an ambiguous failure becomes needs_check instead of failed."""

# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import time

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.community.comments import Comment, ReplyPublisher, reply_draft
from postpilot.models import Platform, PostDraft
from postpilot.platforms import _http
from postpilot.platforms.linkedin import LinkedInPublisher
from postpilot.platforms.x import XPublisher

X_API = "https://api.x.com"
LI_API = "https://api.linkedin.com"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def _x_connected():
    secrets.set_secret(
        "x",
        {"client_id": "cid", "client_secret": "", "access_token": "x-access-token-abcdef0123",
         "refresh_token": "x-refresh-token-999", "expires_at": int(time.time()) + 3600},
    )


def _li_connected():
    secrets.set_secret(
        "linkedin",
        {"client_id": "cid", "client_secret": "li-client-secret-77", "access_token": "li-token-abcdef0123",
         "expires_at": int(time.time()) + 3600, "person_urn": "urn:li:person:abc",
         "organization_urn": "urn:li:organization:555"},
    )


@respx.mock
@pytest.mark.parametrize("answer", [httpx.Response(503), httpx.Response(500, json={"x": 1})])
def test_x_final_create_is_never_retried_and_is_ambiguous(answer):
    _x_connected()
    route = respx.post(f"{X_API}/2/tweets").mock(return_value=answer)
    result = XPublisher().publish(PostDraft(platform=Platform.X, text="hello"))
    assert route.call_count == 1  # a retried create could post twice
    assert not result.ok and result.ambiguous


@respx.mock
def test_x_timeout_on_create_is_ambiguous():
    _x_connected()
    route = respx.post(f"{X_API}/2/tweets").mock(side_effect=httpx.ReadTimeout("slow"))
    result = XPublisher().publish(PostDraft(platform=Platform.X, text="hello"))
    assert route.call_count == 1 and result.ambiguous


@respx.mock
def test_x_answer_without_id_is_ambiguous_but_4xx_is_a_clear_failure():
    _x_connected()
    respx.post(f"{X_API}/2/tweets").mock(return_value=httpx.Response(201, json={"data": {}}))
    assert XPublisher().publish(PostDraft(platform=Platform.X, text="hello")).ambiguous
    respx.post(f"{X_API}/2/tweets").mock(return_value=httpx.Response(403, json={"detail": "no"}))
    result = XPublisher().publish(PostDraft(platform=Platform.X, text="hello"))
    assert not result.ok and not result.ambiguous


@respx.mock
def test_linkedin_accepted_without_id_counts_as_published():
    _li_connected()
    route = respx.post(f"{LI_API}/rest/posts").mock(return_value=httpx.Response(201))
    result = LinkedInPublisher().publish(PostDraft(platform=Platform.LINKEDIN, text="hello"))
    assert route.call_count == 1
    assert result.ok and result.remote_id is None and "did not return the post id" in result.message


@respx.mock
def test_linkedin_5xx_on_create_is_not_retried():
    _li_connected()
    route = respx.post(f"{LI_API}/rest/posts").mock(return_value=httpx.Response(502))
    result = LinkedInPublisher().publish(PostDraft(platform=Platform.LINKEDIN, text="hello"))
    assert route.call_count == 1 and result.ambiguous


@respx.mock
def test_reply_post_is_not_retried_and_ambiguous_on_5xx():
    _x_connected()
    route = respx.post(f"{X_API}/2/tweets").mock(return_value=httpx.Response(503))
    draft = reply_draft(Comment(platform=Platform.X, comment_id="123", post_id="99", text="hi"), "Thanks!")
    result = ReplyPublisher(Platform.X).publish(draft)
    assert route.call_count == 1 and not result.ok and result.ambiguous


def test_is_ambiguous_rules():
    assert _http.is_ambiguous(_http.TransportFailure("reset"))
    assert _http.is_ambiguous(_http.HttpError("x", 503))
    assert not _http.is_ambiguous(_http.HttpError("x", 400))
    assert not _http.is_ambiguous(ValueError("x"))
