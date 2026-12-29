from unittest.mock import MagicMock

import pytest

from postpilot.trends import _common, youtube
from postpilot.trends._common import TrendError, TrendSourceUnavailable


def _response():
    return {
        "items": [
            {
                "id": "vid1",
                "snippet": {
                    "title": "IND vs AUS 3rd Test Highlights",
                    "channelTitle": "Sports Channel",
                    "publishedAt": "2026-12-29T10:00:00Z",
                    "categoryId": "17",
                    "tags": ["cricket", "india"],
                    "description": "Highlights",
                },
                "statistics": {"viewCount": "5000000", "likeCount": "100000", "commentCount": "2000"},
                "contentDetails": {"duration": "PT10M"},
            },
            {
                "id": "vid2",
                "snippet": {
                    "title": "Kinetic LED installation at Auto Expo",
                    "publishedAt": "2026-12-28T10:00:00Z",
                },
                "statistics": {"viewCount": "20000"},
            },
            {"id": "vid3", "snippet": {"title": ""}, "statistics": {}},
        ]
    }


def _service(response=None, exc=None):
    service = MagicMock()
    request = service.videos.return_value.list.return_value
    if exc is not None:
        request.execute.side_effect = exc
    else:
        request.execute.return_value = response or _response()
    return service


def test_fetch_trending_calls_most_popular_and_scores():
    service = _service()
    items = youtube.fetch_trending(region="IN", max_results=10, service=service)

    kwargs = service.videos.return_value.list.call_args.kwargs
    assert kwargs["chart"] == "mostPopular"
    assert kwargs["regionCode"] == "IN"
    assert kwargs["maxResults"] == 10
    assert "snippet" in kwargs["part"] and "statistics" in kwargs["part"]

    assert [i.title for i in items] == [
        "IND vs AUS 3rd Test Highlights",
        "Kinetic LED installation at Auto Expo",
    ]
    first, second = items
    assert first.source == "youtube"
    assert first.url == "https://www.youtube.com/watch?v=vid1"
    assert first.score == 1.0
    assert 0 < second.score < first.score
    assert first.meta["views"] == 5_000_000
    assert first.meta["tags"] == ["cricket", "india"]
    assert first.meta["published_at"] == "2026-12-29T10:00:00Z"


def test_category_and_max_results_are_clamped():
    service = _service({"items": []})
    youtube.fetch_trending(max_results=500, category_id="28", service=service)
    kwargs = service.videos.return_value.list.call_args.kwargs
    assert kwargs["maxResults"] == 50
    assert kwargs["videoCategoryId"] == "28"


def test_api_errors_are_wrapped_without_details():
    class FakeHttpError(Exception):
        def __init__(self):
            super().__init__("key=SECRETKEY123 invalid")
            self.resp = MagicMock(status=403)

    with pytest.raises(TrendError) as err:
        youtube.fetch_trending(service=_service(exc=FakeHttpError()))
    assert "403" in str(err.value)
    assert "SECRETKEY123" not in str(err.value)


def test_missing_api_key_raises_unavailable(monkeypatch):
    monkeypatch.setattr(_common, "get_secret", lambda service, key: None)
    monkeypatch.setattr(youtube, "_oauth_service", lambda: None)
    with pytest.raises(TrendSourceUnavailable):
        youtube.build_service()


def test_falls_back_to_connected_account(monkeypatch):
    monkeypatch.setattr(_common, "get_secret", lambda service, key: None)
    monkeypatch.setattr(youtube, "_oauth_service", lambda: "oauth-service")
    assert youtube.build_service() == "oauth-service"


def test_secret_lookup_tolerates_keychain_errors(monkeypatch):
    import sys
    import types

    fake = types.ModuleType("postpilot.secrets")

    def broken(service, key):
        raise RuntimeError("keychain locked")

    fake.get_secret = broken
    monkeypatch.setitem(sys.modules, "postpilot.secrets", fake)
    monkeypatch.delattr("postpilot.secrets", raising=False)
    assert _common.get_secret("youtube_trends", "api_key") is None
    fake.get_secret = lambda service, key: {"api_key": "from-dict"}
    assert _common.get_secret("youtube_trends", "api_key") == "from-dict"


def test_api_key_from_keychain_is_used(monkeypatch):
    calls = {}
    monkeypatch.setattr(
        _common,
        "get_secret",
        lambda service, key: "FAKE-youtube-api-key" if service == "youtube_trends" else None,
    )

    def fake_build(name, version, **kwargs):
        calls.update(kwargs, name=name, version=version)
        return "service"

    monkeypatch.setattr("googleapiclient.discovery.build", fake_build)
    assert youtube.build_service() == "service"
    assert calls["developerKey"] == "FAKE-youtube-api-key"
    assert calls["name"] == "youtube" and calls["version"] == "v3"
