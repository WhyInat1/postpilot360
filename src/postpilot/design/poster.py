"""Single-canvas visuals: brand posters, quote cards, YouTube thumbnails and story frames.

Each helper builds a :class:`~postpilot.design.render.DesignSpec` and renders it. Sizes come
from :data:`~postpilot.design.render.SIZES`; pick the one for the target platform, or use
:func:`size_for` to map a platform + format to a size key.
"""

from __future__ import annotations

from pathlib import Path

from postpilot.design.brand import BrandKit
from postpilot.design.render import SIZES, DesignError, DesignSpec, Engine, render
from postpilot.models import Platform

PLATFORM_SIZES: dict[tuple[Platform, str], str] = {
    (Platform.INSTAGRAM, "feed"): "instagram_portrait",
    (Platform.INSTAGRAM, "square"): "instagram_square",
    (Platform.INSTAGRAM, "story"): "instagram_story",
    (Platform.FACEBOOK, "feed"): "facebook_post",
    (Platform.FACEBOOK, "landscape"): "facebook_landscape",
    (Platform.FACEBOOK, "story"): "facebook_story",
    (Platform.LINKEDIN, "feed"): "linkedin_portrait",
    (Platform.LINKEDIN, "square"): "linkedin_square",
    (Platform.LINKEDIN, "landscape"): "linkedin_landscape",
    (Platform.X, "feed"): "x_landscape",
    (Platform.X, "square"): "x_square",
    (Platform.YOUTUBE, "thumbnail"): "youtube_thumbnail",
    (Platform.YOUTUBE, "feed"): "youtube_community",
    (Platform.YOUTUBE, "story"): "shorts_frame",
}


def size_for(platform: Platform | str, fmt: str = "feed") -> str:
    """Size key for a platform and format (``feed``, ``square``, ``landscape``, ``story``, ``thumbnail``)."""
    key = (Platform(platform), fmt)
    if key not in PLATFORM_SIZES:
        options = sorted(f for p, f in PLATFORM_SIZES if p == Platform(platform))
        raise DesignError(f"No {fmt!r} size for {Platform(platform).value}; options: {options}")
    return PLATFORM_SIZES[key]


def make_poster(
    headline: str,
    out_path: Path | str,
    subline: str = "",
    kicker: str = "",
    cta: str = "",
    size: str = "instagram_portrait",
    background_image: Path | str | None = None,
    brand: BrandKit | None = None,
    engine: Engine = "auto",
) -> Path:
    """Brand poster: kicker, headline, supporting line and CTA pill."""
    spec = DesignSpec(
        template="poster",
        size=size,
        headline=headline,
        subline=subline,
        kicker=kicker,
        cta=cta,
        background_image=Path(background_image) if background_image else None,
    )
    return render(spec, out_path, brand, engine)


def make_quote_card(
    quote: str,
    author: str,
    out_path: Path | str,
    size: str = "instagram_square",
    kicker: str = "",
    background_image: Path | str | None = None,
    brand: BrandKit | None = None,
    engine: Engine = "auto",
) -> Path:
    """Quote card with attribution. Only quote people with permission or from public record."""
    if not author.strip():
        raise DesignError("A quote card needs an author: attribute every quote")
    spec = DesignSpec(
        template="quote",
        size=size,
        headline=quote,
        author=author,
        kicker=kicker,
        background_image=Path(background_image) if background_image else None,
    )
    return render(spec, out_path, brand, engine)


def make_thumbnail(
    headline: str,
    out_path: Path | str,
    image: Path | str | None = None,
    subline: str = "",
    tag: str = "",
    brand: BrandKit | None = None,
    engine: Engine = "auto",
) -> Path:
    """YouTube thumbnail (1280x720): huge 2-6 word headline left, image right.

    Text stays clear of the bottom-right corner where YouTube draws the duration.
    """
    spec = DesignSpec(
        template="thumbnail",
        size="youtube_thumbnail",
        headline=headline,
        subline=subline,
        kicker=tag,
        background_image=Path(image) if image else None,
    )
    return render(spec, out_path, brand, engine)


def make_story_frame(
    headline: str,
    out_path: Path | str,
    subline: str = "",
    cta: str = "",
    kicker: str = "",
    platform: Platform | str = Platform.INSTAGRAM,
    background_image: Path | str | None = None,
    brand: BrandKit | None = None,
    engine: Engine = "auto",
) -> Path:
    """Story / Shorts frame (1080x1920) with the UI-covered top and bottom kept clear."""
    size = size_for(platform, "story")
    spec = DesignSpec(
        template="story",
        size=size,
        headline=headline,
        subline=subline,
        cta=cta,
        kicker=kicker,
        background_image=Path(background_image) if background_image else None,
    )
    return render(spec, out_path, brand, engine)


__all__ = ["SIZES", "make_poster", "make_quote_card", "make_story_frame", "make_thumbnail", "size_for"]
