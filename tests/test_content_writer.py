import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from postpilot.content import cleaner, writer
from postpilot.models import MediaInfo, Platform, Privacy, TopicIdea

IDEA = TopicIdea(
    topic="Kinetic LED wall at Auto Expo",
    angle="Show how 400 moving LED tiles reveal a new SUV",
    why_now="Auto Expo 2027 is trending in India",
    sources=["https://example.com"],
    formats=["reel"],
)
FOOTER = "Contact: hello@example.com | +91 00000 00000"


def _video(path="/media/clip.mp4", w=1080, h=1920, duration=30.0):
    return MediaInfo(
        path=Path(path),
        width=w,
        height=h,
        duration_s=duration,
        fps=30,
        video_codec="h264",
        audio_codec="aac",
        size_bytes=1000,
    )


def test_template_drafts_for_all_platforms_without_llm():
    drafts = writer.drafts_from_idea(
        IDEA, keywords="kinetic installation, LED, expo", footer=FOOTER, use_llm=False
    )
    assert set(drafts) == set(Platform)
    for platform, draft in drafts.items():
        assert draft.platform == platform
        assert cleaner.problems(draft) == [], platform
        assert IDEA.topic.split()[0] in draft.text

    yt = drafts[Platform.YOUTUBE]
    assert yt.title == IDEA.topic
    assert FOOTER in yt.text
    assert "#KineticInstallation" in yt.text
    assert "kinetic installation" in yt.tags

    ig = drafts[Platform.INSTAGRAM]
    assert "Follow for more kinetic installation." in ig.text
    assert FOOTER in ig.text

    x = drafts[Platform.X]
    assert FOOTER not in x.text
    assert cleaner.x_length(x.text) <= 280
    assert len([w for w in x.text.split() if w.startswith("#")]) <= 3

    li = drafts[Platform.LINKEDIN]
    assert "?" in li.text
    assert len([w for w in li.text.split() if w.startswith("#")]) <= 5


def test_draft_options_and_media_path_pass_through():
    drafts = writer.drafts_from_idea(
        IDEA,
        ["youtube", "x"],
        media_path="/media/v.mp4",
        privacy=Privacy.PRIVATE,
        contains_synthetic_media=True,
        use_llm=False,
        keywords=[],
        footer="",
    )
    assert set(drafts) == {Platform.YOUTUBE, Platform.X}
    assert drafts[Platform.YOUTUBE].privacy == Privacy.PRIVATE
    assert drafts[Platform.YOUTUBE].contains_synthetic_media is True
    assert drafts[Platform.X].media_path == Path("/media/v.mp4")


def test_x_draft_stays_under_limit_for_long_topics():
    idea = IDEA.model_copy(update={"topic": "Very long topic " * 30, "angle": "angle " * 80})
    x = writer.drafts_from_idea(idea, ["x"], use_llm=False, keywords=["LED"], footer="")[Platform.X]
    assert cleaner.x_length(x.text) <= 280


def test_shorts_treatment_for_vertical_video():
    drafts = writer.drafts_from_idea(IDEA, ["youtube"], video=_video(), use_llm=False, keywords=[], footer="")
    yt = drafts[Platform.YOUTUBE]
    assert yt.title.endswith("#Shorts")
    assert "#Shorts" in yt.text
    assert yt.media_path == Path("/media/clip.mp4")
    long_form = writer.drafts_from_idea(
        IDEA, ["youtube"], video=_video(w=1920, h=1080), use_llm=False, keywords=[], footer=""
    )[Platform.YOUTUBE]
    assert "#Shorts" not in long_form.title


def test_drafts_from_video_uses_notes_and_probe(monkeypatch):
    seen = {}

    def fake_probe(path, allowed_dirs=None):
        seen["path"], seen["dirs"] = path, allowed_dirs
        return _video(path=str(path), w=1920, h=1080, duration=300)

    monkeypatch.setattr("postpilot.media.probe.probe", fake_probe)
    drafts = writer.drafts_from_video(
        "/media/halo_launch.mp4",
        "Halo kinetic sculpture launch\nA 3 metre ring of moving mirrors\nBuilt in Bengaluru #KineticArt",
        ["youtube", "instagram"],
        allowed_dirs=["/media"],
        use_llm=False,
        keywords=["kinetic"],
        footer="",
    )
    assert seen == {"path": "/media/halo_launch.mp4", "dirs": ["/media"]}
    yt = drafts[Platform.YOUTUBE]
    assert yt.title == "Halo kinetic sculpture launch"
    assert "A 3 metre ring of moving mirrors." in yt.text
    assert "Built in Bengaluru" in yt.text
    assert "#KineticArt" in drafts[Platform.INSTAGRAM].text
    assert yt.media_path == Path("/media/halo_launch.mp4")


def test_title_from_file_name_when_no_notes():
    drafts = writer.drafts_from_video(
        "/m/led_wall-final.mp4",
        "",
        ["youtube"],
        video=_video("/m/led_wall-final.mp4"),
        use_llm=False,
        keywords=[],
        footer="",
    )
    assert drafts[Platform.YOUTUBE].title.startswith("Led wall final")


class FakeClient:
    def __init__(self, text=None, exc=None):
        self.text, self.exc, self.calls = text, exc, []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.text)])


def test_llm_copy_is_cleaned_and_limited():
    reply = json.dumps(
        {
            "youtube": {
                "title": "Seamless 🚀 kinetic reveal",
                "text": "We delve into how motion works. #Motion",
                "tags": ["kinetic wall"],
                "hashtags": ["KineticDesign"],
            },
            "x": {
                "text": "It's not just a wall, it's a show. " + "more " * 80,
                "hashtags": ["LED", "Expo", "A", "B"],
            },
        }
    )
    client = FakeClient(reply)
    drafts = writer.drafts_from_idea(
        IDEA, ["youtube", "x", "linkedin"], client=client, keywords=["LED"], footer=FOOTER, brand="Studio"
    )
    yt = drafts[Platform.YOUTUBE]
    assert yt.title == "Smooth kinetic reveal"
    assert "delve" not in yt.text and "look at" in yt.text
    assert "#KineticDesign" in yt.text and "#Motion" in yt.text
    assert "kinetic wall" in yt.tags
    assert FOOTER in yt.text
    x = drafts[Platform.X]
    assert x.text.startswith("It is a show.")
    assert cleaner.x_length(x.text) <= 280
    assert "Studio" in client.calls[0]["messages"][0]["content"]
    assert "What would you build around this?" in drafts[Platform.LINKEDIN].text


def test_llm_failure_falls_back_to_templates():
    drafts = writer.drafts_from_idea(
        IDEA, ["youtube"], client=FakeClient(exc=RuntimeError("down")), footer="", keywords=[]
    )
    assert drafts[Platform.YOUTUBE].title == IDEA.topic


def test_llm_required_raises_when_unavailable(monkeypatch):
    monkeypatch.setattr("postpilot.content.llm._secret", lambda s, k: None)
    with pytest.raises(Exception, match="AI extra|API key"):
        writer.drafts_from_idea(IDEA, ["youtube"], use_llm=True, footer="", keywords=[])


def test_llm_parse_json_variants():
    from postpilot.content import llm

    assert llm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.parse_json('Sure! [{"a": 1}] done') == [{"a": 1}]
    with pytest.raises(ValueError):
        llm.parse_json("no json")
