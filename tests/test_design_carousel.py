import pytest
from PIL import Image

import postpilot.config as config
from postpilot.design import poster
from postpilot.design.brand import BrandKit
from postpilot.design.carousel import CarouselSlide, build_specs, render_carousel
from postpilot.design.render import DesignError
from postpilot.models import Platform


@pytest.fixture
def media(tmp_path, monkeypatch):
    settings = config.Settings(allowed_media_dirs=[tmp_path], brand_name="Craftech 360")
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path / "home"))
    return tmp_path


@pytest.fixture
def kit():
    return BrandKit(name="Craftech 360", handle="@craftech360")


SLIDES = [
    CarouselSlide(title="5 lessons from a 320-tile kinetic wall", kicker="Build notes"),
    CarouselSlide(title="Motors are the easy part", body="Service access took twice the design time."),
    CarouselSlide(title="Follow for the next build", body="One teardown a week."),
]


def test_slide_count_bounds():
    with pytest.raises(DesignError):
        build_specs(SLIDES[:1])
    with pytest.raises(DesignError):
        build_specs(SLIDES * 7)
    with pytest.raises(DesignError, match="at most 10"):
        build_specs(SLIDES * 4)  # 12 slides: over the Instagram API limit
    assert len(build_specs((SLIDES * 4)[:10])) == 10
    specs = build_specs(SLIDES, handle="@h")
    assert [s.page for s in specs] == [(1, 3), (2, 3), (3, 3)]
    assert all(s.size == "instagram_portrait" and s.handle == "@h" for s in specs)


def test_instagram_carousel_pngs(media, kit):
    paths = render_carousel(SLIDES, media / "ig", "instagram", brand=kit, engine="pillow")
    assert [p.name for p in paths] == ["slide_01.png", "slide_02.png", "slide_03.png"]
    assert all(Image.open(p).size == (1080, 1350) for p in paths)


def test_linkedin_carousel_pdf(media, kit):
    [pdf] = render_carousel(SLIDES, media / "li.pdf", "linkedin", brand=kit, engine="pillow")
    assert pdf.suffix == ".pdf" and pdf.read_bytes()[:4] == b"%PDF"


def test_bad_platform(media, kit):
    with pytest.raises(DesignError):
        render_carousel(SLIDES, media / "x", "tiktok", brand=kit, engine="pillow")  # type: ignore[arg-type]


def test_size_for():
    assert poster.size_for(Platform.YOUTUBE, "thumbnail") == "youtube_thumbnail"
    assert poster.size_for("instagram", "story") == "instagram_story"
    with pytest.raises(DesignError):
        poster.size_for(Platform.X, "story")


def test_poster_helpers(media, kit):
    a = poster.make_poster(
        "Kinetic walls",
        media / "a.png",
        subline="Built in Bengaluru",
        cta="Visit",
        brand=kit,
        engine="pillow",
    )
    q = poster.make_quote_card(
        "Spaces should move people.", "Craftech 360", media / "q.png", brand=kit, engine="pillow"
    )
    t = poster.make_thumbnail("Moving wall build", media / "t.png", brand=kit, engine="pillow")
    s = poster.make_story_frame(
        "Find us at Hall 3", media / "s.png", platform="facebook", brand=kit, engine="pillow"
    )
    assert Image.open(a).size == (1080, 1350)
    assert Image.open(q).size == (1080, 1080)
    assert Image.open(t).size == (1280, 720)
    assert Image.open(s).size == (1080, 1920)


def test_quote_needs_author(media, kit):
    with pytest.raises(DesignError):
        poster.make_quote_card("Words", " ", media / "q.png", brand=kit, engine="pillow")


def test_linkedin_documents_allow_more_pages_than_instagram():
    many = SLIDES * 5  # 15 pages
    assert len(build_specs(many, size="linkedin_carousel")) == 15
    with pytest.raises(DesignError, match="LinkedIn document needs 2..300"):
        build_specs([SLIDES[0]] * 301, size="linkedin_carousel")


def test_render_carousel_instagram_refuses_eleven(media, kit):
    with pytest.raises(DesignError, match="Instagram carousel"):
        render_carousel((SLIDES * 4)[:11], media / "ig11", "instagram", brand=kit, engine="pillow")
