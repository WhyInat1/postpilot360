"""Carousels: Instagram slides (1080x1350 PNG each) and LinkedIn document posts (one PDF).

A good carousel has a cover slide that makes a promise, one idea per slide, and a
closing slide with a single call to action.

Slide limits per platform:

* Instagram: 2 to 10 slides. The Instagram Graph API publishes carousels of up to 10
  items, even though the app itself allows 20, so anything longer would fail at publish.
* LinkedIn document posts: 2 to 300 pages (the documented limit for a document is 300
  pages and 100 MB). Engagement usually drops after about 15 pages, so keep them short.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from postpilot.design.brand import BrandKit
from postpilot.design.render import DesignError, DesignSpec, Engine, render, render_pdf

MIN_SLIDES = 2
INSTAGRAM_MAX_SLIDES = 10
LINKEDIN_MAX_PAGES = 300
MAX_SLIDES = INSTAGRAM_MAX_SLIDES  # default for build_specs without a platform
_MAX_BY_SIZE = {"instagram_portrait": INSTAGRAM_MAX_SLIDES, "linkedin_carousel": LINKEDIN_MAX_PAGES}


class CarouselSlide(BaseModel):
    title: str
    body: str = ""
    kicker: str = ""
    background_image: Path | None = None


def build_specs(
    slides: list[CarouselSlide], handle: str = "", size: str = "instagram_portrait"
) -> list[DesignSpec]:
    limit = _MAX_BY_SIZE.get(size, MAX_SLIDES)
    if not MIN_SLIDES <= len(slides) <= limit:
        where = "a LinkedIn document" if limit == LINKEDIN_MAX_PAGES else "an Instagram carousel"
        reason = (
            " (the Instagram Graph API publishes at most 10 items per carousel)"
            if limit == INSTAGRAM_MAX_SLIDES
            else ""
        )
        raise DesignError(f"{where} needs {MIN_SLIDES}..{limit} slides, got {len(slides)}{reason}")
    total = len(slides)
    return [
        DesignSpec(
            template="slide",
            size=size,
            headline=s.title,
            body=s.body,
            kicker=s.kicker,
            handle=handle,
            background_image=s.background_image,
            page=(i, total),
        )
        for i, s in enumerate(slides, start=1)
    ]


def render_carousel(
    slides: list[CarouselSlide],
    out: Path | str,
    platform: Literal["instagram", "linkedin"] = "instagram",
    handle: str = "",
    brand: BrandKit | None = None,
    engine: Engine = "auto",
) -> list[Path]:
    """Render a carousel.

    * ``instagram``: ``out`` is a folder; writes ``slide_01.png`` ... at 1080x1350.
    * ``linkedin``: ``out`` is a ``.pdf`` path; writes one 1080x1350 page per slide
      (upload as a LinkedIn document post).
    """
    if platform == "instagram":
        specs = build_specs(slides, handle, "instagram_portrait")
        folder = Path(out)
        return [render(s, folder / f"slide_{i:02d}.png", brand, engine) for i, s in enumerate(specs, start=1)]
    if platform == "linkedin":
        specs = build_specs(slides, handle, "linkedin_carousel")
        return [render_pdf(specs, out, brand, engine)]
    raise DesignError("platform must be instagram or linkedin")
