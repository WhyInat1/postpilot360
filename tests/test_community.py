# ruff: noqa: S105, S106 - fake credentials used only as test fixtures
from __future__ import annotations

from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import keyring.core
import pytest
import respx
from _core_helpers import FakePublisher, install_fake_registry, make_home
from pp_fakes import MemoryKeyring

from postpilot import config, mcp_server, queue, secrets
from postpilot.community import comments as cm
from postpilot.community.comments import (
    Comment,
    ReplyPublisher,
    draft_reply,
    reply_draft,
    submit_reply,
    triage,
)
from postpilot.models import Platform
from postpilot.platforms import _http
from postpilot.platforms.base import PlatformError
from postpilot.platforms.youtube import SCOPE_FORCE_SSL

GRAPH = "https://graph.facebook.com/v26.0"


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(keyring.core, "_keyring_backend", MemoryKeyring())
    monkeypatch.setattr(_http, "sleep", lambda s: None)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    secrets._forget_all()
    yield h
    config.get_settings.cache_clear()


@pytest.fixture
def pubs(monkeypatch):
    p = {plat: FakePublisher(plat) for plat in Platform}
    install_fake_registry(monkeypatch, p)
    return p


def _ig_connected():
    secrets.set_secret(
        "instagram", {"ig_user_id": "1784", "page_token": "FAKEpagetoken1234567890", "app_secret": ""}
    )


class FakeYouTube:
    """Minimal googleapiclient stand-in recording calls."""

    def __init__(self, scopes=(SCOPE_FORCE_SSL,)):
        self.calls: list[tuple[str, dict]] = []
        self.scopes = list(scopes)
        self._secrets: list[str] = []

    def has_scope(self, scope):
        return scope in self.scopes

    def _exec(self, name, result):
        def call(**kw):
            self.calls.append((name, kw))
            return SimpleNamespace(execute=lambda num_retries=0: result)

        return call

    def service(self, api, version):
        yt = self

        class S:
            def channels(self):
                return SimpleNamespace(list=yt._exec("channels.list", {"items": [{"id": "UC1"}]}))

            def commentThreads(self):  # noqa: N802 - Google API name
                return SimpleNamespace(
                    list=yt._exec(
                        "commentThreads.list",
                        {
                            "items": [
                                {
                                    "id": "t1",
                                    "snippet": {
                                        "videoId": "vid1",
                                        "totalReplyCount": 2,
                                        "topLevelComment": {
                                            "id": "c1",
                                            "snippet": {
                                                "authorDisplayName": "Asha",
                                                "textOriginal": "How much does this cost?",
                                                "publishedAt": "2026-12-20T10:00:00Z",
                                                "likeCount": 3,
                                            },
                                        },
                                    },
                                }
                            ]
                        },
                    )
                )

            def comments(self):
                return SimpleNamespace(insert=yt._exec("comments.insert", {"id": "reply-9"}))

        return S()


def test_triage():
    assert triage("What is the price for a 3 day rental?") == "lead"
    assert triage("Check out my channel https://spam.example") == "spam"
    assert triage("Worst experience, not working") == "complaint"
    assert triage("Which motor is this?") == "question"
    assert triage("Wow, amazing work") == "praise"
    assert triage("ok") == "other"


def test_fetch_youtube_comments_for_video_and_channel():
    yt = FakeYouTube()
    out = cm.fetch_youtube_comments("vid1", publisher=yt)
    assert out[0].comment_id == "c1" and out[0].post_id == "vid1" and out[0].author == "Asha"
    assert out[0].reply_count == 2 and out[0].published_at.year == 2026
    assert yt.calls[0][1]["videoId"] == "vid1" and yt.calls[0][1]["textFormat"] == "plainText"
    yt2 = FakeYouTube()
    cm.fetch_youtube_comments(None, publisher=yt2)
    assert yt2.calls[1][1]["allThreadsRelatedToChannelId"] == "UC1"


@respx.mock
def test_fetch_instagram_comments(home):
    _ig_connected()
    route = respx.get(f"{GRAPH}/555/comments").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "901",
                        "text": "Love it",
                        "username": "ravi",
                        "timestamp": "2026-12-01T10:00:00+0000",
                    }
                ]
            },
        )
    )
    out = cm.fetch_instagram_comments("555")
    assert out[0].comment_id == "901" and out[0].author == "ravi"
    assert "OAuth FAKEpagetoken" in route.calls[0].request.headers["Authorization"]
    assert "FAKEpagetoken" not in str(route.calls[0].request.url)
    with pytest.raises(PlatformError):
        cm.fetch_instagram_comments("../me")


def test_fetch_comments_dispatch(home):
    with pytest.raises(PlatformError, match="organization post URN"):
        cm.fetch_comments("linkedin")
    with pytest.raises(PlatformError, match="media id"):
        cm.fetch_comments("instagram")
    with pytest.raises(PlatformError, match="X post id"):
        cm.fetch_comments("x")


def test_draft_reply_template_and_llm():
    c = Comment(
        platform=Platform.YOUTUBE, comment_id="c1", post_id="v", author="@asha", text="Price for Delhi?"
    )
    text = draft_reply(c, use_llm=False)
    assert "asha" in text and "message" in text
    with pytest.raises(ValueError, match="spam"):
        draft_reply(
            Comment(platform=Platform.YOUTUBE, comment_id="c", post_id="v", text="follow me"), use_llm=False
        )

    seen = {}

    class Client:
        class messages:  # noqa: N801 - mirrors the SDK
            @staticmethod
            def create(**kw):
                seen.update(kw)
                return SimpleNamespace(
                    content=[SimpleNamespace(text="Let's delve into it: send us your dates.")]
                )

    out = draft_reply(c, client=Client(), brand_name="Craftech 360")
    assert "delve" not in out.lower()
    assert "Price for Delhi?" in seen["messages"][0]["content"]


def test_submit_reply_is_pending_even_with_auto_approve(home, pubs):
    (home / "config.toml").write_text("[auto_approve]\nyoutube = true\n")
    config.reload_settings()
    c = Comment(platform=Platform.YOUTUBE, comment_id="c1", post_id="vid1", author="Asha", text="Nice")
    item = submit_reply(c, "Thank you, Asha!")
    assert item.status is queue.Status.PENDING and item.item_type == "reply"
    with pytest.raises(queue.QueueError, match="approved"):
        queue.publish(item.id)
    refused = [r for r in queue.audit_log(item.id) if r["action"] == "publish_refused"]
    assert refused, "refusals must stay in the audit table"
    assert [i.id for i in queue.list_items(item_type="reply")] == [item.id]
    assert queue.list_items(item_type="post") == []


def test_reply_publish_youtube_after_approval(home, pubs, monkeypatch):
    yt = FakeYouTube()
    monkeypatch.setattr(queue, "_get_reply_publisher", lambda platform: ReplyPublisher(platform, youtube=yt))
    c = Comment(platform=Platform.YOUTUBE, comment_id="c1", post_id="vid1", author="Asha", text="Nice")
    item = submit_reply(c, "Thank you, Asha!")
    queue.approve(item.id, "Asha")
    done = queue.publish(item.id)
    assert done.status is queue.Status.PUBLISHED and done.remote_id == "reply-9"
    name, kw = yt.calls[-1]
    assert name == "comments.insert"
    assert kw["body"] == {"snippet": {"parentId": "c1", "textOriginal": "Thank you, Asha!"}}
    assert pubs[Platform.YOUTUBE].published == []  # never went through the video publisher


def test_reply_needs_force_ssl_scope():
    pub = ReplyPublisher(Platform.YOUTUBE, youtube=FakeYouTube(scopes=()))
    d = reply_draft(Comment(platform=Platform.YOUTUBE, comment_id="c1", post_id="v", text="hi"), "Thanks")
    assert "--enable-comments" in " ".join(pub.validate(d, None))
    assert ReplyPublisher(Platform.YOUTUBE, youtube=FakeYouTube()).validate(d, None) == []
    with pytest.raises(PlatformError, match="numbers"):
        reply_draft(Comment(platform=Platform.X, comment_id="not-an-id", post_id="2", text="hi"), "x")


@respx.mock
def test_reply_publish_instagram(home):
    _ig_connected()
    route = respx.post(f"{GRAPH}/901/replies").mock(return_value=httpx.Response(200, json={"id": "777"}))
    d = reply_draft(
        Comment(platform=Platform.INSTAGRAM, comment_id="901", post_id="555", text="Love it"), "Thanks!"
    )
    pub = ReplyPublisher(Platform.INSTAGRAM)
    assert pub.validate(d, None) == []
    result = pub.publish(d)
    assert result.ok and result.remote_id == "777"
    assert parse_qs(route.calls[0].request.content.decode())["message"] == ["Thanks!"]


def test_mcp_reply_draft_and_comments_fetch(home, pubs, monkeypatch):
    item = mcp_server.comment_reply_draft(
        "youtube",
        "c1",
        "Which city is this?",
        post_id="vid1",
        author="Asha",
        text="It was in Mumbai, at the auto expo.",
    )
    assert item["item_type"] == "reply" and item["status"] == "pending" and item["reply_to"] == "c1"
    monkeypatch.setattr(
        cm,
        "fetch_youtube_comments",
        lambda post_id, n: [
            Comment(platform=Platform.YOUTUBE, comment_id="c2", post_id="vid1", text="What is the price?")
        ],
    )
    out = mcp_server.comments_fetch("youtube", "vid1")
    assert out[0]["triage"] == "lead"


# ---------------------------------------------------------------- Facebook, LinkedIn, X


def _fb_connected():
    creds = {"page_id": "55", "page_token": "FAKEpagetoken1234567890", "app_secret": ""}
    secrets.set_secret("facebook", creds)


def _li_connected(org=True):
    import time

    creds = {"access_token": "AQVlinkedin0987654321", "person_urn": "urn:li:person:p"}
    creds["expires_at"] = int(time.time()) + 86_400
    if org:
        creds["organization_urn"] = "urn:li:organization:777"
    secrets.set_secret("linkedin", creds)


def _x_connected():
    import time

    secrets.set_secret(
        "x",
        {"access_token": "xtoken1234567890abc", "client_id": "cid", "expires_at": int(time.time()) + 3600},
    )


LI_COMMENT = "urn:li:comment:(urn:li:activity:7001,7002)"


@respx.mock
def test_fetch_facebook_comments(home):
    _fb_connected()
    route = respx.get(f"{GRAPH}/55_99/comments").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "99_1",
                        "message": "What is the rental price?",
                        "from": {"name": "Asha"},
                        "created_time": "2026-12-29T10:00:00+0000",
                        "like_count": 2,
                        "comment_count": 1,
                    }
                ]
            },
        )
    )
    [c] = cm.fetch_comments("facebook", "55_99")
    assert (c.comment_id, c.author, c.reply_count) == ("99_1", "Asha", 1) and triage(c) == "lead"
    assert route.calls[0].request.url.params["filter"] == "toplevel"
    assert "FAKEpagetoken" not in str(route.calls[0].request.url)
    with pytest.raises(PlatformError, match="look like"):
        cm.fetch_facebook_comments("55/../me")


@respx.mock
def test_facebook_reply_through_gate(home, pubs):
    _fb_connected()
    route = respx.post(f"{GRAPH}/99_1/comments").mock(return_value=httpx.Response(200, json={"id": "99_7"}))
    comment = Comment(platform=Platform.FACEBOOK, comment_id="99_1", post_id="55_99", text="Love it")
    item = submit_reply(comment, "Thank you, Asha!")
    assert item.status.value == "pending"
    queue.approve(item.id, "Asha")
    pub = ReplyPublisher(Platform.FACEBOOK)
    assert pub.validate(item.draft, None) == []
    result = pub.publish(item.draft)
    assert result.ok and result.remote_id == "99_7"
    assert parse_qs(route.calls[0].request.content.decode())["message"] == ["Thank you, Asha!"]


@respx.mock
def test_fetch_linkedin_comments_org_only(home):
    _li_connected()
    route = respx.get(url__startswith="https://api.linkedin.com/rest/socialActions/").mock(
        return_value=httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "commentUrn": LI_COMMENT,
                        "actor": "urn:li:person:abc",
                        "message": {"text": "Can you do this in Dubai?"},
                        "created": {"time": 1767000000000},
                        "likesSummary": {"totalLikes": 3},
                    }
                ]
            },
        )
    )
    [c] = cm.fetch_comments("linkedin", "urn:li:share:7001")
    assert c.comment_id == LI_COMMENT and c.like_count == 3 and c.published_at.year == 2025
    assert "urn%3Ali%3Ashare%3A7001" in str(route.calls[0].request.url)
    assert route.calls[0].request.headers["LinkedIn-Version"]
    _li_connected(org=False)
    with pytest.raises(PlatformError, match="unsupported"):
        cm.fetch_comments("linkedin", "urn:li:share:7001")


@respx.mock
def test_linkedin_reply_as_organization(home):
    _li_connected()
    route = respx.post(url__startswith="https://api.linkedin.com/rest/socialActions/").mock(
        return_value=httpx.Response(
            201, headers={"x-restli-id": "urn:li:comment:(urn:li:activity:7001,7009)"}
        )
    )
    comment = Comment(
        platform=Platform.LINKEDIN, comment_id=LI_COMMENT, post_id="urn:li:share:7001", text="Hi"
    )
    d = reply_draft(comment, "Yes, we work across the Gulf. Send us a message.")
    pub = ReplyPublisher(Platform.LINKEDIN)
    assert pub.validate(d, None) == []
    result = pub.publish(d)
    assert result.ok and result.remote_id.endswith("7009)")
    import json

    body = json.loads(route.calls[0].request.content)
    assert body["actor"] == "urn:li:organization:777" and body["parentComment"] == LI_COMMENT
    assert body["object"] == "urn:li:share:7001"
    assert "urn%3Ali%3Acomment%3A%28urn%3Ali%3Aactivity%3A7001%2C7002%29" in str(route.calls[0].request.url)
    with pytest.raises(PlatformError, match="post URN"):
        reply_draft(Comment(platform=Platform.LINKEDIN, comment_id=LI_COMMENT, post_id="", text="x"), "y")


@respx.mock
def test_fetch_x_replies_and_reply(home):
    _x_connected()
    search = respx.get("https://api.x.com/2/tweets/search/recent").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "222",
                        "text": "How much for a 3 day expo?",
                        "author_id": "9",
                        "created_at": "2026-12-29T08:00:00.000Z",
                        "public_metrics": {"like_count": 1},
                    }
                ],
                "includes": {"users": [{"id": "9", "username": "eventpro"}]},
            },
        )
    )
    [c] = cm.fetch_comments("x", "111")
    assert c.author == "@eventpro" and c.comment_id == "222" and triage(c) == "lead"
    assert search.calls[0].request.url.params["query"] == "conversation_id:111 is:reply"
    post = respx.post("https://api.x.com/2/tweets").mock(
        return_value=httpx.Response(201, json={"data": {"id": "333"}})
    )
    d = reply_draft(c, "Thanks! Send us a DM with the dates.")
    pub = ReplyPublisher(Platform.X)
    assert pub.validate(d, None) == []
    result = pub.publish(d)
    assert result.ok and result.url.endswith("/333")
    import json

    assert json.loads(post.calls[0].request.content)["reply"] == {"in_reply_to_tweet_id": "222"}
    long = reply_draft(c, "a" * 300)
    assert any("allows 280" in p for p in pub.validate(long, None))


@respx.mock
def test_x_search_plan_error(home):
    _x_connected()
    respx.get("https://api.x.com/2/tweets/search/recent").mock(return_value=httpx.Response(403))
    with pytest.raises(PlatformError, match="recent search"):
        cm.fetch_x_replies("111")


def test_support_matrix_marks_linkedin_profiles_unsupported():
    rows = {r["platform"]: r for r in cm.support_matrix()}
    assert set(rows) == {p.value for p in Platform}
    assert "unsupported" in rows["linkedin"]["note"] and rows["x"]["reply"]
