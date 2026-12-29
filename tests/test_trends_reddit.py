import httpx
import pytest
import respx

from postpilot.trends import _common, reddit
from postpilot.trends._common import TrendError, TrendSourceUnavailable


def _listing(posts):
    return {"data": {"children": [{"kind": "t3", "data": p} for p in posts]}}


POSTS = [
    {"title": "Weekly thread", "stickied": True, "ups": 10, "num_comments": 5, "permalink": "/r/india/s"},
    {
        "title": "LED drone show over Bengaluru",
        "ups": 4000,
        "num_comments": 300,
        "permalink": "/r/india/a",
        "subreddit": "india",
        "created_utc": 1767000000,
    },
    {"title": "NSFW post", "over_18": True, "ups": 9999, "num_comments": 1},
    {
        "title": "Metro opening date announced",
        "ups": 800,
        "num_comments": 50,
        "permalink": "/r/india/b",
        "subreddit": "india",
    },
]


@respx.mock
def test_fetch_hot_authenticates_and_filters():
    token = respx.post(reddit.TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "tok-abc", "token_type": "bearer"})
    )
    listing = respx.get(f"{reddit.API_BASE}/r/india/hot").mock(
        return_value=httpx.Response(200, json=_listing(POSTS))
    )

    client = reddit.RedditClient("cid", "csecret")
    items = reddit.fetch_hot(["india"], limit=10, client=client)

    assert token.calls.last.request.headers["Authorization"].startswith("Basic ")
    assert b"grant_type=client_credentials" in token.calls.last.request.content
    req = listing.calls.last.request
    assert req.headers["Authorization"] == "Bearer tok-abc"
    assert req.headers["User-Agent"].startswith("python:postpilot360:")
    assert req.url.params["limit"] == "10"

    assert [i.title for i in items] == ["LED drone show over Bengaluru", "Metro opening date announced"]
    assert items[0].source == "reddit"
    assert items[0].url == "https://www.reddit.com/r/india/a"
    assert items[0].score == 1.0
    assert items[0].meta["ups"] == 4000
    assert items[0].category == "r/india"


@respx.mock
def test_token_is_reused_across_subreddits():
    token = respx.post(reddit.TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "t"}))
    respx.get(f"{reddit.API_BASE}/r/india/hot").mock(return_value=httpx.Response(200, json=_listing(POSTS)))
    respx.get(f"{reddit.API_BASE}/r/technology/hot").mock(return_value=httpx.Response(200, json=_listing([])))
    reddit.fetch_hot(["india", "r/technology"], client=reddit.RedditClient("cid", "csecret"))
    assert token.call_count == 1


def test_missing_credentials_raise_unavailable(monkeypatch):
    monkeypatch.setattr(_common, "get_secret", lambda service, key: None)
    with pytest.raises(TrendSourceUnavailable):
        reddit.RedditClient()


def test_credentials_come_from_keychain(monkeypatch):
    store = {("reddit", "client_id"): "id-from-keychain", ("reddit", "client_secret"): "secret-from-keychain"}
    monkeypatch.setattr(_common, "get_secret", lambda service, key: store.get((service, key)))
    client = reddit.RedditClient()
    assert "secret" not in repr(client)
    client.close()


@respx.mock
def test_errors_do_not_leak_secrets(monkeypatch):
    monkeypatch.setattr(_common.time, "sleep", lambda s: None)
    respx.post(reddit.TOKEN_URL).mock(return_value=httpx.Response(401, text="bad csecret-value"))
    client = reddit.RedditClient("cid-value", "csecret-value")
    with pytest.raises(TrendError) as err:
        client.hot("india")
    assert "csecret-value" not in str(err.value)
    assert "401" in str(err.value)


@respx.mock
def test_invalid_subreddit_rejected():
    respx.post(reddit.TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "t"}))
    client = reddit.RedditClient("cid", "csecret")
    with pytest.raises(TrendError, match="invalid subreddit"):
        client.hot("../../api/v1/me")
