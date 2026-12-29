import pytest

from postpilot.content import hashtags
from postpilot.models import Platform


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("kinetic installation", "#KineticInstallation"),
        ("LED wall", "#LEDWall"),
        ("#eventTech", "#eventTech"),
        ("auto-expo 2027", "#AutoExpo2027"),
        ("  experiential   marketing! ", "#ExperientialMarketing"),
        ("भारत मोबिलिटी", "#भारतमोबिलिटी"),
        ("2027", None),
        ("!!!", None),
    ],
)
def test_to_hashtag(raw, expected):
    assert hashtags.to_hashtag(raw) == expected


def test_normalize_dedupes_case_insensitively_in_order():
    assert hashtags.normalize(["LED wall", "led wall", "#LEDWall", "expo", "Expo"]) == ["#LEDWall", "#Expo"]


@pytest.mark.parametrize(
    ("platform", "cap"),
    [
        (Platform.INSTAGRAM, 5),
        (Platform.X, 2),
        (Platform.LINKEDIN, 3),
        (Platform.FACEBOOK, 5),
        (Platform.YOUTUBE, 15),
    ],
)
def test_caps_per_platform(platform, cap):
    tags = [f"topic {i}" for i in range(50)]
    out = hashtags.hashtags_for(platform, tags)
    assert len(out) == cap
    assert hashtags.hashtags_for(platform, tags, limit=1) == out[:1]


def test_hashtags_for_merges_groups():
    out = hashtags.hashtags_for("linkedin", ["event tech"], ["Event Tech", "kinetic"], [])
    assert out == ["#EventTech", "#Kinetic"]


def test_extract_strip_and_limit():
    text = "Big news #LED #Expo2027 for #भारत fans. Email a#b and&#39; ok #LED"
    assert hashtags.extract(text) == ["#LED", "#Expo2027", "#भारत", "#LED"]
    assert hashtags.remove("Hello #one #two\nWorld") == "Hello\nWorld"
    assert hashtags.limit_in_text("a #x #y #X #z", 2) == "a #x #y"
