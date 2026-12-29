import re
from pathlib import Path

import pytest
from PIL import Image

import postpilot.config as config
from postpilot.design import render as render_mod
from postpilot.design.brand import BrandKit
from postpilot.design.render import (
    DesignError,
    DesignSpec,
    document_html,
    lint,
    margins,
    palette_for,
    render,
    render_pdf,
    section_html,
)

_PW: bool | None = None


def playwright_ok() -> bool:
    global _PW
    if _PW is None:
        _PW = render_mod.playwright_available()
    return _PW


@pytest.fixture
def media(tmp_path, monkeypatch):
    settings = config.Settings(allowed_media_dirs=[tmp_path], brand_name="Craftech 360")
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path / "home"))
    return tmp_path


@pytest.fixture
def kit():
    return BrandKit(name="Craftech 360", handle="@craftech360")


def photo(path: Path, size=(800, 600)) -> Path:
    Image.new("RGB", size, (30, 80, 120)).save(path)
    return path


def test_lint_blocks_placeholder_copy(kit):
    issues = lint(DesignSpec(headline="Lorem ipsum dolor sit amet"), kit)
    assert any(i.level == "error" and "placeholder" in i.message for i in issues)
    issues = lint(DesignSpec(headline="Real headline", subline="Your text here"), kit)
    assert any(i.level == "error" for i in issues)


def test_lint_headline_length(kit):
    warn = lint(
        DesignSpec(
            template="thumbnail", size="youtube_thumbnail", headline="one two three four five six seven"
        ),
        kit,
    )
    assert [i.level for i in warn] == ["warning"]
    err = lint(DesignSpec(template="thumbnail", size="youtube_thumbnail", headline=" ".join(["w"] * 13)), kit)
    assert any(i.level == "error" for i in err)
    assert any(i.level == "error" for i in lint(DesignSpec(headline="   "), kit))


def test_unknown_size(kit):
    with pytest.raises(DesignError):
        lint(DesignSpec(headline="Hi there", size="billboard"), kit)


def test_contrast_autofix_meets_aa():
    bad = BrandKit(background="#FFFFFF", text="#EEEEEE", accent="#FFFF00")
    pal = palette_for(DesignSpec(headline="x"), bad)
    from postpilot.design.brand import contrast_ratio

    assert contrast_ratio(pal.fg, "#FFFFFF") >= 4.5
    assert contrast_ratio(pal.accent_fg, pal.accent) >= 4.5
    assert not [i for i in lint(DesignSpec(headline="Readable"), bad) if i.level == "error"]


def test_story_margins_keep_ui_zones_clear():
    feed = margins(DesignSpec(headline="x", size="instagram_portrait"))
    story = margins(DesignSpec(headline="x", size="instagram_story"))
    assert story[0] >= feed[0] + 250 and story[2] >= feed[2] + 340
    assert all(m >= 70 for m in feed)


def test_html_escapes_user_text(kit, media):
    spec = DesignSpec(headline="<script>alert(1)</script>", subline='"onload=x', kicker="A & B")
    doc = document_html([spec], kit)
    assert "<script>alert" not in doc
    assert "&lt;script&gt;" in doc and "A &amp; B" in doc
    assert not re.search(r"https?://", doc), "rendered HTML must not reference the network"
    assert "default-src 'none'" in doc


def test_section_embeds_background_as_data_uri(kit, media):
    spec = DesignSpec(headline="Hello world", background_image=photo(media / "bg.jpg"))
    html = section_html(spec, kit)
    assert "data:image/jpeg;base64," in html and 'class="scrim"' in html


def test_background_outside_allowed_dir_refused(kit, media, tmp_path_factory):
    outside = photo(tmp_path_factory.mktemp("elsewhere") / "x.png")
    with pytest.raises(PermissionError):
        render(DesignSpec(headline="Hi", background_image=outside), media / "o.png", kit, engine="pillow")


def test_output_outside_allowed_dir_refused(kit, media, tmp_path_factory):
    with pytest.raises(PermissionError):
        render(DesignSpec(headline="Hi"), tmp_path_factory.mktemp("o") / "o.png", kit, engine="pillow")


def test_bad_output_suffix(kit, media):
    with pytest.raises(DesignError):
        render(DesignSpec(headline="Hi"), media / "o.gif", kit, engine="pillow")


@pytest.mark.parametrize(
    "template,size",
    [
        ("poster", "instagram_portrait"),
        ("quote", "instagram_square"),
        ("thumbnail", "youtube_thumbnail"),
        ("story", "instagram_story"),
        ("slide", "linkedin_carousel"),
    ],
)
def test_pillow_renders_each_template(kit, media, template, size):
    spec = DesignSpec(
        template=template,
        size=size,
        headline="Kinetic walls that move",
        subline="Built in Bengaluru",
        cta="See it live",
        author="Craftech 360",
        page=(1, 3) if template == "slide" else None,
        background_image=photo(media / "bg.png") if template in {"thumbnail", "story"} else None,
    )
    out = render(spec, media / f"{template}.png", kit, engine="pillow")
    assert Image.open(out).size == render_mod.SIZES[size]


def test_pillow_jpeg_and_pdf(kit, media):
    out = render(DesignSpec(headline="Hello there"), media / "p.jpg", kit, engine="pillow")
    assert Image.open(out).format == "JPEG"
    specs = [
        DesignSpec(template="slide", size="linkedin_carousel", headline=f"Slide {i}", page=(i, 3))
        for i in (1, 2, 3)
    ]
    pdf = render_pdf(specs, media / "deck.pdf", kit, engine="pillow")
    assert pdf.read_bytes().startswith(b"%PDF") and not list(media.glob(".deck_p*.png"))


def test_pdf_requires_one_size(kit, media):
    with pytest.raises(DesignError):
        render_pdf(
            [DesignSpec(headline="a"), DesignSpec(headline="b", size="instagram_square")],
            media / "d.pdf",
            kit,
        )


def test_logo_from_postpilot_home_allowed(media, monkeypatch):
    home = media.parent / "pp_home"
    home.mkdir()
    monkeypatch.setenv("POSTPILOT_HOME", str(home))
    logo = home / "logo.png"
    Image.new("RGBA", (200, 60), (255, 0, 0, 255)).save(logo)
    kit = BrandKit(name="B", logo_path=logo)
    assert "data:image/png;base64," in section_html(DesignSpec(headline="Hi"), kit)


def test_find_font_file_returns_path_or_none():
    found = render_mod.find_font_file("DejaVu Sans")
    assert found is None or found.is_file()


@pytest.mark.skipif(not playwright_ok(), reason="Playwright Chromium not available")
def test_playwright_poster_and_thumbnail(kit, media):
    p = render(
        DesignSpec(headline="Kinetic walls that move with you", cta="See it live"),
        media / "a.png",
        kit,
        engine="playwright",
    )
    assert Image.open(p).size == (1080, 1350)
    t = render(
        DesignSpec(
            template="thumbnail",
            size="youtube_thumbnail",
            headline="We built a moving wall",
            background_image=photo(media / "bg.jpg"),
        ),
        media / "t.jpg",
        kit,
        engine="playwright",
    )
    assert Image.open(t).size == (1280, 720)
    # the left (text) side must not be a flat colour: text was drawn
    left = Image.open(t).convert("L").crop((40, 100, 700, 620))
    assert left.getextrema()[1] - left.getextrema()[0] > 100


@pytest.mark.skipif(not playwright_ok(), reason="Playwright Chromium not available")
def test_playwright_pdf_has_one_page_per_slide(kit, media):
    specs = [
        DesignSpec(template="slide", size="linkedin_carousel", headline=f"Point number {i}", page=(i, 4))
        for i in range(1, 5)
    ]
    pdf = render_pdf(specs, media / "deck.pdf", kit, engine="playwright").read_bytes()
    assert len(re.findall(rb"/Type\s*/Page[^s]", pdf)) == 4
