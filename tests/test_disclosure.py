# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

import hashlib
import json
import time

import httpx
import pytest
import respx
from pp_fakes import setup_env

from postpilot import secrets
from postpilot.disclosure import (
    DEFAULT_NOTE,
    META_STEP,
    apply_disclosure,
    asci_problems,
    disclosure_problems,
    has_ai_note,
)
from postpilot.models import AIUsage, Platform, PostDraft
from postpilot.platforms.facebook import FacebookPublisher
from postpilot.platforms.instagram import InstagramPublisher
from postpilot.platforms.linkedin import LinkedInPublisher
from postpilot.platforms.x import XPublisher
from postpilot.platforms.youtube import YouTubePublisher

REAL = AIUsage.SYNTHETIC_REALISTIC


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return setup_env(monkeypatch, tmp_path)


def _old_fingerprint(d: PostDraft) -> str:
    """The 0.1 algorithm: every original field (no new optional ones), then extra."""
    h = hashlib.sha256()
    data = json.loads(d.model_dump_json(exclude={"extra"}))
    for key in (
        "ai_usage",
        "rights_ids",
        "brief_id",
        "variant_of",
        "asci_label",
        "reply_link",
        "manual_steps",
    ):
        data.pop(key)
    h.update(json.dumps(data, separators=(",", ":")).encode())
    h.update(repr(sorted(d.extra.items())).encode())
    return h.hexdigest()


def test_new_fields_default_safely():
    d = PostDraft(platform=Platform.X, text="hi")
    assert d.ai_usage is AIUsage.NONE
    assert d.rights_ids == [] and d.manual_steps == []
    assert d.brief_id is None and d.variant_of is None and d.asci_label is None and d.reply_link is None
    assert d.item_type == "post"
    assert PostDraft(platform=Platform.X, extra={"item_type": "reply"}).item_type == "reply"


def test_fingerprint_unchanged_for_drafts_without_new_fields():
    d = PostDraft(platform=Platform.YOUTUBE, title="T", text="body", tags=["a"], extra={"k": 1})
    assert d.fingerprint() == _old_fingerprint(d)


@pytest.mark.parametrize(
    "field,value",
    [
        ("ai_usage", REAL),
        ("rights_ids", ["r-00000001"]),
        ("asci_label", "Ad"),
        ("reply_link", "https://example.com"),
        ("manual_steps", ["Turn on AI info"]),
    ],
)
def test_published_fields_change_fingerprint(field, value):
    base = PostDraft(platform=Platform.INSTAGRAM, text="hello")
    assert base.model_copy(update={field: value}).fingerprint() != base.fingerprint()


def test_bookkeeping_fields_do_not_change_fingerprint():
    base = PostDraft(platform=Platform.INSTAGRAM, text="hello")
    assert base.model_copy(update={"brief_id": "b-12345678", "variant_of": "master-1"}).fingerprint() == (
        base.fingerprint()
    )


def test_roundtrip_json():
    d = PostDraft(platform=Platform.X, text="t", ai_usage=REAL, rights_ids=["r-1"], manual_steps=["x"])
    again = PostDraft.model_validate_json(d.model_dump_json())
    assert again == d and again.fingerprint() == d.fingerprint()


def test_has_ai_note():
    assert has_ai_note("Concept render. Made with AI.")
    assert has_ai_note("#AIgenerated visuals")
    assert has_ai_note("Voice: synthetic voice")
    assert not has_ai_note("Shot on our own rig in Bengaluru")


def test_disclosure_only_for_realistic():
    for usage in (AIUsage.NONE, AIUsage.ASSISTIVE, AIUsage.SYNTHETIC_UNREALISTIC):
        assert disclosure_problems(PostDraft(platform=Platform.INSTAGRAM, text="x", ai_usage=usage)) == []


def test_disclosure_rules_per_platform():
    yt = PostDraft(platform=Platform.YOUTUBE, title="t", ai_usage=REAL)
    assert "contains_synthetic_media" in disclosure_problems(yt)[0]
    assert disclosure_problems(yt.model_copy(update={"contains_synthetic_media": True})) == []

    ig = PostDraft(platform=Platform.INSTAGRAM, text="new install", ai_usage=REAL)
    msgs = " ".join(disclosure_problems(ig))
    assert "note" in msgs and "AI info" in msgs
    ok = ig.model_copy(update={"text": "new install. Made with AI.", "manual_steps": [META_STEP]})
    assert disclosure_problems(ok) == []

    li = PostDraft(platform=Platform.LINKEDIN, text="post", ai_usage=REAL)
    assert len(disclosure_problems(li)) == 1
    assert disclosure_problems(li.model_copy(update={"text": "post (AI-generated visuals)"})) == []


@pytest.mark.parametrize("platform", list(Platform))
def test_apply_disclosure_satisfies_checks(platform):
    d = PostDraft(platform=platform, title="t", text="Our kinetic wall", ai_usage=REAL)
    fixed = apply_disclosure(d)
    assert disclosure_problems(fixed) == []
    if platform is not Platform.YOUTUBE:
        assert DEFAULT_NOTE in fixed.text
    assert apply_disclosure(fixed) == fixed
    assert apply_disclosure(PostDraft(platform=platform, text="x")).text == "x"


def test_asci_label_upfront():
    assert asci_problems(PostDraft(platform=Platform.INSTAGRAM, text="#Ad Big launch")) == []
    assert asci_problems(PostDraft(platform=Platform.INSTAGRAM, text="hi", asci_label="Ad")) != []
    late = PostDraft(platform=Platform.INSTAGRAM, text="x" * 300 + " #Ad", asci_label="Ad")
    assert "upfront" in asci_problems(late)[0]
    early = PostDraft(platform=Platform.INSTAGRAM, text="#Ad Our new wall", asci_label="Ad")
    assert asci_problems(early) == []
    assert (
        asci_problems(
            PostDraft(platform=Platform.YOUTUBE, title="Collaboration with X", asci_label="Collaboration")
        )
        == []
    )
    assert asci_problems(PostDraft(platform=Platform.INSTAGRAM, text="Advance notice", asci_label="Ad")) != []


@pytest.mark.parametrize(
    "publisher,platform",
    [
        (YouTubePublisher, Platform.YOUTUBE),
        (InstagramPublisher, Platform.INSTAGRAM),
        (FacebookPublisher, Platform.FACEBOOK),
        (LinkedInPublisher, Platform.LINKEDIN),
        (XPublisher, Platform.X),
    ],
)
def test_every_publisher_refuses_undisclosed_synthetic_media(publisher, platform):
    pub = publisher()
    draft = PostDraft(platform=platform, title="t", text="Watch this", ai_usage=REAL)
    problems = " ".join(pub.validate(draft, None))
    assert "realistic AI-made content" in problems
    fixed = apply_disclosure(draft)
    assert "realistic AI-made content" not in " ".join(pub.validate(fixed, None))
    assert "AI info" not in " ".join(pub.validate(fixed, None))


def test_x_reply_link_validation():
    pub = XPublisher()
    assert pub.validate(PostDraft(platform=Platform.X, text="hi", reply_link="https://c360.in/x"), None) == []
    bad = pub.validate(PostDraft(platform=Platform.X, text="hi", reply_link="javascript:alert(1)"), None)
    assert "reply_link" in " ".join(bad)


def _x_connected():
    secrets.set_secret(
        "x",
        {
            "client_id": "cid",
            "client_secret": "",
            "access_token": "x-access-token-abcdef0123",
            "refresh_token": "x-refresh-token-999",
            "expires_at": int(time.time()) + 3600,
        },
    )


@respx.mock
def test_x_posts_reply_link_as_reply():
    _x_connected()
    route = respx.post("https://api.x.com/2/tweets").mock(
        side_effect=[
            httpx.Response(201, json={"data": {"id": "111"}}),
            httpx.Response(201, json={"data": {"id": "222"}}),
        ]
    )
    result = XPublisher().publish(
        PostDraft(platform=Platform.X, text="New wall", reply_link="https://c360.in/w")
    )
    assert result.ok and result.remote_id == "111"
    assert "reply" in result.message
    second = json.loads(route.calls[1].request.content)
    assert second == {"text": "https://c360.in/w", "reply": {"in_reply_to_tweet_id": "111"}}


@respx.mock
def test_x_reply_failure_keeps_post_ok():
    _x_connected()
    respx.post("https://api.x.com/2/tweets").mock(
        side_effect=[
            httpx.Response(201, json={"data": {"id": "111"}}),
            httpx.Response(403, json={"detail": "Bearer x-access-token-abcdef0123 forbidden"}),
        ]
    )
    result = XPublisher().publish(
        PostDraft(platform=Platform.X, text="New wall", reply_link="https://c360.in/w")
    )
    assert result.ok and result.remote_id == "111"
    assert "not posted" in result.message
    assert "x-access-token-abcdef0123" not in result.message
