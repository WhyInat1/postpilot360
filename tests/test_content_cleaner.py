import pytest

from postpilot.content import cleaner
from postpilot.models import Platform, PostDraft


@pytest.mark.parametrize(
    ("text", "banned"),
    [
        ("In today's fast-paced world, events need more.", "fast-paced"),
        ("We delve into the details.", "delve"),
        ("A rich tapestry of lights.", "tapestry"),
        ("This will elevate your launch.", "elevate"),
        ("Unlock new experiences.", "unlock"),
        ("A seamless handover.", "seamless"),
        ("A total game-changer for expos.", "game-changer"),
        ("We leverage motion.", "leverage"),
        ("Let's dive in! The rig is ready.", "dive in"),
    ],
)
def test_banned_phrases_removed(text, banned):
    out = cleaner.clean_text(text)
    assert banned.lower() not in out.lower()
    assert out


def test_not_just_pattern_rewritten():
    out = cleaner.clean_text("It's not just a screen, it's an experience.")
    assert out == "It is an experience."


def test_articles_fixed_after_replacement():
    assert cleaner.clean_text("It was an elevated show.") == "It was a better show."
    assert cleaner.clean_text("A seamless setup.") == "A smooth setup."


def test_capitalisation_after_removed_lead_in_but_not_brand_names():
    assert cleaner.clean_text("In today's fast-paced world, brands need motion.") == "Brands need motion."
    assert cleaner.clean_text("Buckle up. iPhone owners love it.") == "iPhone owners love it."


def test_em_dashes_replaced():
    out = cleaner.clean_text("Kinetic walls \u2014 the real deal \u2014 for expos.")
    assert "\u2014" not in out
    assert out == "Kinetic walls, the real deal, for expos."
    assert "\u2014" in cleaner.clean_text("One \u2014 dash.", max_em_dashes=1)


def test_emoji_spam_capped_and_repeats_collapsed():
    out = cleaner.clean_text("Launch day 🚀🚀🚀🔥🔥✨🎉💯")
    assert out == "Launch day 🚀🔥✨"
    assert cleaner.clean_text("No emojis 🚀", max_emojis=0) == "No emojis"


def test_find_ai_tells_reports():
    tells = cleaner.find_ai_tells("We delve into a seamless world \u2014 truly \u2014 game-changer.")
    joined = " ".join(tells).lower()
    assert "delve" in joined and "seamless" in joined and "game-changer" in joined
    assert "2 em dashes" in tells


def test_hindi_text_untouched():
    text = "नया किनेटिक इंस्टॉलेशन देखिए"
    assert cleaner.clean_text(text) == text


def test_x_length_counts_urls_and_wide_chars():
    assert cleaner.x_length("hello") == 5
    assert cleaner.x_length("see https://example.com/a/very/long/path/that/is/long") == 4 + 23
    assert cleaner.x_length("日本") == 4
    assert cleaner.x_length("नमस्ते") == len("नमस्ते")


def test_truncate_at_word_boundary():
    out = cleaner.truncate("word " * 100, 50)
    assert len(out) <= 50
    assert out.endswith(cleaner.ELLIPSIS)
    assert "wor\u2026" not in out


def test_compose_drops_hashtags_before_body():
    text = cleaner.compose(
        "Short body.", footer="Contact: hello@example.com", tags=["#One", "#Two"], limit=60
    )
    assert text.startswith("Short body.")
    assert "Contact" in text
    assert len(text) <= 60
    long_text = cleaner.compose("x " * 300, tags=["#Tag"], limit=280, measure=cleaner.x_length)
    assert cleaner.x_length(long_text) <= 280


def test_youtube_tags_length_and_fit():
    assert cleaner.youtube_tags_length(["a", "b c"]) == 1 + 5 + 1
    tags = [f"tag number {i}" for i in range(100)]
    fitted = cleaner.fit_youtube_tags(tags)
    assert cleaner.youtube_tags_length(fitted) <= 500
    assert cleaner.fit_youtube_tags(["#LED", "led", "<b>"]) == ["LED", "b"]


@pytest.mark.parametrize(
    ("platform", "limit"),
    [
        (Platform.INSTAGRAM, 2200),
        (Platform.FACEBOOK, 63206),
        (Platform.LINKEDIN, 3000),
        (Platform.X, 280),
        (Platform.YOUTUBE, 5000),
    ],
)
def test_enforce_limits_text(platform, limit):
    draft = PostDraft(platform=platform, text="word " * 20000)
    out = cleaner.enforce_limits(draft)
    assert cleaner.length_fn(platform)(out.text) <= limit
    assert cleaner.LIMITS[platform]["text"] == limit


def test_enforce_limits_youtube_title_tags_and_brackets():
    draft = PostDraft(
        platform=Platform.YOUTUBE,
        title="<Big> " + "t" * 200,
        text="a <b> c",
        tags=[f"keyword {i}" for i in range(80)],
    )
    out = cleaner.enforce_limits(draft)
    assert len(out.title) <= 100 and "<" not in out.title
    assert "<" not in out.text
    assert cleaner.youtube_tags_length(out.tags) <= 500


def test_enforce_limits_instagram_hashtags():
    text = "Caption " + " ".join(f"#tag{i}" for i in range(40))
    out = cleaner.enforce_limits(PostDraft(platform=Platform.INSTAGRAM, text=text))
    assert out.text.count("#") == 5  # Instagram allows 5 hashtags per post


def test_clean_draft_and_problems():
    draft = PostDraft(
        platform=Platform.LINKEDIN, title="Seamless 🚀", text="We delve into LED walls 🚀🔥✨🎉"
    )
    assert any("AI-sounding" in p for p in cleaner.problems(draft))
    out = cleaner.clean_draft(draft)
    assert out.title == "Smooth"
    assert "delve" not in out.text
    assert cleaner.problems(out) == []
    assert cleaner.problems(PostDraft(platform=Platform.X, text="x" * 300))[0].startswith("x text is 300")
