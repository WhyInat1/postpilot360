"""Render brand visuals from HTML/CSS templates with headless Chromium (Playwright).

Pillow is the fallback when Playwright or its Chromium build is missing.

Design discipline (Hallmark-style rules applied to every render):

* clear hierarchy: one headline, one optional supporting line, one optional CTA;
* at most two typefaces (heading + body from the brand kit);
* safe margins per format, including the UI-covered zones of Stories/Shorts and the
  timestamp corner of YouTube thumbnails;
* WCAG AA contrast (4.5:1 for body text, 3:1 for large text) checked and auto-fixed;
* no placeholder copy: lorem ipsum, "your text here" and similar are refused.

Chromium runs with every network request blocked and a strict CSP; images and the
logo are embedded as data URIs, so a render can never fetch anything.
"""

from __future__ import annotations

import base64
import html
import logging
import re
import shutil
import subprocess  # noqa: S404 - fc-match lookup with a fixed argv  # nosec B404
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from string import Template
from typing import Any, Literal

from pydantic import BaseModel, Field

from postpilot.design.brand import BrandKit, contrast_ratio, load_brand_kit, readable_on
from postpilot.errors import PostPilotError

log = logging.getLogger(__name__)

TemplateName = Literal["poster", "quote", "thumbnail", "story", "slide"]
Engine = Literal["auto", "playwright", "pillow"]

SIZES: dict[str, tuple[int, int]] = {
    "instagram_square": (1080, 1080),
    "instagram_portrait": (1080, 1350),
    "instagram_story": (1080, 1920),
    "facebook_post": (1080, 1350),
    "facebook_landscape": (1200, 630),
    "facebook_story": (1080, 1920),
    "linkedin_square": (1080, 1080),
    "linkedin_portrait": (1080, 1350),
    "linkedin_landscape": (1200, 627),
    "linkedin_carousel": (1080, 1350),
    "x_landscape": (1600, 900),
    "x_square": (1080, 1080),
    "youtube_thumbnail": (1280, 720),
    "youtube_community": (1080, 1080),
    "shorts_frame": (1080, 1920),
}

# Extra keep-out zones (top, right, bottom, left) in px on top of the base margin.
UI_ZONES: dict[str, tuple[int, int, int, int]] = {
    "instagram_story": (250, 0, 340, 0),
    "facebook_story": (250, 0, 340, 0),
    "shorts_frame": (220, 120, 420, 0),
    "youtube_thumbnail": (0, 0, 70, 0),
}

PLACEHOLDER_RE = re.compile(
    r"lorem\s+ipsum|dolor\s+sit\s+amet|your\s+(text|title|headline)\s+here|placeholder|\bTBD\b|\bxxx+\b"
    r"|insert\s+(text|title)|sample\s+text",
    re.IGNORECASE,
)

HEADLINE_WORD_LIMITS: dict[str, int] = {"thumbnail": 6, "poster": 12, "story": 12, "slide": 14, "quote": 40}

SCRIM_COLOR = "#1A1A1A"  # effective background under text when a photo sits behind it


class DesignError(PostPilotError, ValueError):
    """Raised when a design breaks a blocking rule (placeholder copy, contrast, size)."""


class DesignSpec(BaseModel):
    """Everything one canvas needs. Text fields are plain text; they are HTML-escaped."""

    template: TemplateName = "poster"
    size: str = "instagram_portrait"
    headline: str
    subline: str = ""
    body: str = ""
    kicker: str = ""
    cta: str = ""
    author: str = ""
    handle: str = ""
    background_image: Path | None = None
    page: tuple[int, int] | None = None
    lang: str = "en"
    extra_classes: list[str] = Field(default_factory=list)

    @property
    def dimensions(self) -> tuple[int, int]:
        if self.size not in SIZES:
            raise DesignError(f"Unknown size {self.size!r}; choose from {sorted(SIZES)}")
        return SIZES[self.size]


@dataclass(frozen=True)
class Issue:
    level: Literal["error", "warning"]
    message: str


@dataclass(frozen=True)
class Palette:
    bg: str
    fg: str
    kicker: str
    accent: str
    accent_fg: str


def palette_for(spec: DesignSpec, brand: BrandKit) -> Palette:
    """Pick text colours that pass WCAG AA on the background actually under them."""
    bg = SCRIM_COLOR if spec.background_image else brand.background
    fg = readable_on(bg, brand.text)
    kicker = brand.accent if contrast_ratio(brand.accent, bg) >= 4.5 else fg
    accent_fg = readable_on(brand.accent, "#FFFFFF")
    return Palette(bg=brand.background, fg=fg, kicker=kicker, accent=brand.accent, accent_fg=accent_fg)


def margins(spec: DesignSpec) -> tuple[int, int, int, int]:
    w, h = spec.dimensions
    base = round(min(w, h) * 0.074)
    zt, zr, zb, zl = UI_ZONES.get(spec.size, (0, 0, 0, 0))
    return base + zt, base + zr, base + zb, base + zl


def lint(spec: DesignSpec, brand: BrandKit) -> list[Issue]:
    """Check a spec against the design rules. Errors block rendering; warnings are logged."""
    issues: list[Issue] = []
    if not spec.headline.strip():
        issues.append(Issue("error", "A headline is required"))
    for name in ("headline", "subline", "body", "kicker", "cta", "author", "handle"):
        value = getattr(spec, name)
        if value and PLACEHOLDER_RE.search(value):
            issues.append(
                Issue("error", f"{name} contains placeholder text ({value[:40]!r}); write real copy")
            )
    words = len(spec.headline.split())
    limit = HEADLINE_WORD_LIMITS.get(spec.template, 14)
    if words > limit * 2:
        issues.append(
            Issue("error", f"Headline has {words} words; keep it under {limit} for a {spec.template}")
        )
    elif words > limit:
        issues.append(Issue("warning", f"Headline has {words} words; {limit} or fewer reads faster"))
    if spec.template == "thumbnail" and len(spec.subline.split()) > 6:
        issues.append(Issue("warning", "Thumbnail subline is long; thumbnails read best with one short line"))
    if len(brand.fonts) > 2:
        issues.append(Issue("error", "Use at most two typefaces"))
    pal = palette_for(spec, brand)
    text_bg = SCRIM_COLOR if spec.background_image else brand.background
    if contrast_ratio(pal.fg, text_bg) < 4.5:
        issues.append(Issue("error", "Text colour fails WCAG AA contrast on the background"))
    if contrast_ratio(pal.accent_fg, pal.accent) < 3.0:
        issues.append(Issue("error", "CTA text fails WCAG AA large-text contrast on the accent colour"))
    spec.dimensions  # noqa: B018 - raises DesignError for unknown sizes
    return issues


def _enforce(spec: DesignSpec, brand: BrandKit) -> None:
    issues = lint(spec, brand)
    errors = [i.message for i in issues if i.level == "error"]
    if errors:
        raise DesignError("; ".join(errors))
    for i in issues:
        log.warning("design: %s", i.message)


# ---------------------------------------------------------------- file helpers

MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}
MAX_IMAGE_BYTES = 30 * 1024 * 1024


def _checked_image(path: Path, allow_home: bool = False) -> Path:
    from postpilot.config import PathNotAllowedError, postpilot_home
    from postpilot.vfx.effects import checked_input

    try:
        p = checked_input(path)
    except PathNotAllowedError:
        if not allow_home:
            raise
        p = Path(path).expanduser().resolve()
        if not p.is_relative_to(postpilot_home()) or not p.is_file():
            raise
    if p.suffix.lower() not in MIME:
        raise DesignError(f"Unsupported image type {p.suffix}; use PNG, JPEG, WebP or SVG")
    if p.stat().st_size > MAX_IMAGE_BYTES:
        raise DesignError(f"{p.name} is larger than 30 MB")
    return p


def data_uri(path: Path, allow_home: bool = False) -> str:
    p = _checked_image(path, allow_home)
    return f"data:{MIME[p.suffix.lower()]};base64," + base64.b64encode(p.read_bytes()).decode()


def _checked_out(path: Path | str) -> Path:
    from postpilot.vfx.effects import checked_output

    return checked_output(path)


# ---------------------------------------------------------------- HTML assembly


def _tpl(name: str) -> str:
    return resources.files("postpilot.design").joinpath("templates", name).read_text(encoding="utf-8")


def _esc(text: str) -> str:
    return html.escape(text.strip(), quote=True).replace("\n", "<br>")


def _font_css(name: str) -> str:
    """CSS font-family list: the brand font, then Noto fonts for every Indic script, then sans-serif."""
    from postpilot.design.fonts import NOTO_FALLBACK_CSS

    clean = name.replace("'", "").replace('"', "").replace(";", "").replace("}", "").replace("{", "")
    return f"'{clean}', {NOTO_FALLBACK_CSS}, sans-serif"


def section_html(spec: DesignSpec, brand: BrandKit) -> str:
    """One ``<section class="canvas">`` for the spec, ready to drop into base.html."""
    w, h = spec.dimensions
    pt, pr, pb, pl = margins(spec)
    pal = palette_for(spec, brand)
    unit = min(w, h) / 100
    css_vars = (
        f"--w:{w}px;--h:{h}px;--u:{unit:.3f}px;--pt:{pt}px;--pr:{pr}px;--pb:{pb}px;--pl:{pl}px;"
        f"--bg:{pal.bg};--fg:{pal.fg};--kicker:{pal.kicker};--accent:{pal.accent};--accent-fg:{pal.accent_fg};"
        f"--heading-font:{_font_css(brand.heading_font)};--body-font:{_font_css(brand.body_font)};"
    )
    bg_layer = ""
    if spec.background_image:
        uri = data_uri(spec.background_image)
        scrim = "" if spec.template == "thumbnail" else '<div class="scrim"></div>'
        bg_layer = f'<div class="bgimg" style="background-image:url(&quot;{uri}&quot;)"></div>{scrim}'
    logo = ""
    if brand.logo_path:
        try:
            logo_uri = data_uri(brand.logo_path, allow_home=True)
            logo = f'<img class="logo" alt="{_esc(brand.name)}" src="{logo_uri}">'
        except (OSError, DesignError, PermissionError) as exc:
            log.warning("design: logo skipped (%s)", exc)
    page = ""
    progress = 0.0
    if spec.page:
        page = f"{spec.page[0]}/{spec.page[1]}"
        progress = 100.0 * spec.page[0] / max(spec.page[1], 1)
    is_last = bool(spec.page and spec.page[0] >= spec.page[1])
    values = {
        "vars": css_vars,
        "bg_layer": bg_layer,
        "logo": logo or "<span></span>",
        "kicker": _esc(spec.kicker or brand.name),
        "kicker_tag": f'<span class="kicker">{_esc(spec.kicker)}</span>' if spec.kicker else "",
        "headline": _esc(spec.headline),
        "subline": f'<p class="subline">{_esc(spec.subline)}</p>' if spec.subline else "",
        "body": f'<p class="body">{_esc(spec.body)}</p>' if spec.body else "",
        "cta": f'<span class="cta">{_esc(spec.cta)}</span>' if spec.cta else "<span></span>",
        "author": _esc(spec.author),
        "handle": _esc(spec.handle or brand.handle),
        "page": page,
        "progress": f"{progress:.1f}",
        "swipe": "" if (is_last or not spec.page) else "Swipe &rarr;",
        "slide_class": " ".join(
            ["cover" if spec.page and spec.page[0] == 1 else "", *spec.extra_classes]
        ).strip(),
    }
    return Template(_tpl(f"{spec.template}.html")).safe_substitute(values)


def document_html(specs: list[DesignSpec], brand: BrandKit) -> str:
    if not specs:
        raise DesignError("Nothing to render")
    w, h = specs[0].dimensions
    sections = "\n".join(section_html(s, brand) for s in specs)
    return Template(_tpl("base.html")).substitute(
        lang=html.escape(specs[0].lang), width=w, height=h, css=_tpl("base.css"), pages=sections
    )


# ---------------------------------------------------------------- engines


def playwright_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            browser.close()
    except Exception:  # noqa: BLE001 - any launch failure means "not available"
        return False
    return True


def _with_page(width: int, height: int, html_doc: str, action) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-gpu", "--no-first-run"])
        try:
            context = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=1,
                java_script_enabled=True,
                offline=True,
            )
            page = context.new_page()
            page.route("**/*", lambda route: route.abort())
            page.set_content(html_doc, wait_until="load")
            page.wait_for_function("window.__ppReady === true", timeout=15_000)
            action(page)
        finally:
            browser.close()


def _render_playwright(spec: DesignSpec, brand: BrandKit, out: Path) -> Path:
    w, h = spec.dimensions
    doc = document_html([spec], brand)
    fmt = "jpeg" if out.suffix.lower() in {".jpg", ".jpeg"} else "png"

    def shoot(page) -> None:
        clip = {"x": 0, "y": 0, "width": w, "height": h}
        kwargs: dict[str, Any] = {"path": str(out), "type": fmt, "clip": clip}
        if fmt == "jpeg":
            kwargs["quality"] = 92
        page.screenshot(**kwargs)

    _with_page(w, h, doc, shoot)
    return out


def _pdf_playwright(specs: list[DesignSpec], brand: BrandKit, out: Path) -> Path:
    w, h = specs[0].dimensions
    doc = document_html(specs, brand)
    _with_page(
        w,
        h,
        doc,
        lambda page: page.pdf(
            path=str(out), width=f"{w}px", height=f"{h}px", print_background=True, prefer_css_page_size=True
        ),
    )
    return out


# ------------------------------------------------ Pillow fallback

FONT_DIRS = [
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path.home() / ".fonts",
    Path("/System/Library/Fonts"),
    Path("/Library/Fonts"),
    Path.home() / "Library/Fonts",
    Path("C:/Windows/Fonts"),
]


def find_font_file(family: str, bold: bool = False) -> Path | None:
    """Best-effort lookup of a font file by family name (fontconfig first, then common folders)."""
    fc = shutil.which("fc-match")
    if fc:
        pattern = f"{family}:weight={'bold' if bold else 'regular'}"
        try:
            out = subprocess.run(  # noqa: S603 - fixed argv  # nosec B603
                [fc, "-f", "%{file}", pattern], capture_output=True, text=True, timeout=5, check=False
            ).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            out = ""
        if out and Path(out).is_file() and family.lower().replace(" ", "") in Path(out).name.lower():
            return Path(out)
    key = family.lower().replace(" ", "")
    want = "bold" if bold else "regular"
    candidates: list[Path] = []
    for d in FONT_DIRS:
        if d.is_dir():
            candidates += [
                p
                for p in d.rglob("*")
                if p.suffix.lower() in {".ttf", ".otf"}
                and p.name.lower().replace(" ", "").replace("-", "").startswith(key)
            ]
    candidates.sort(key=lambda p: (want not in p.name.lower(), "italic" in p.name.lower(), len(p.name)))
    return candidates[0] if candidates else None


def _font(family: str, size: int, bold: bool, text: str = ""):
    """A Pillow font for ``family`` that can draw ``text`` (Indic text gets a script font).

    Raises FontMissingError instead of drawing empty boxes when no font covers the script.
    """
    from PIL import ImageFont, features

    from postpilot.design.fonts import font_for_text, scripts_in

    indic = bool(scripts_in(text))
    path = font_for_text(text, family, bold) if indic else None
    path = path or find_font_file(family, bold) or find_font_file("DejaVu Sans", bold)
    if path:
        try:
            engine = ImageFont.Layout.RAQM if indic and features.check("raqm") else None
            return ImageFont.truetype(str(path), size, layout_engine=engine)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def _wrap(draw, text: str, font, max_w: int) -> list[str]:
    lines: list[str] = []
    for para in text.splitlines() or [""]:
        line = ""
        for word in para.split():
            trial = f"{line} {word}".strip()
            if draw.textlength(trial, font=font) <= max_w or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def _fit_block(draw, text: str, family: str, bold: bool, start: int, max_w: int, max_h: int, lh: float):
    size = start
    while True:
        font = _font(family, size, bold, text)
        lines = _wrap(draw, text, font, max_w)
        too_wide = any(draw.textlength(ln, font=font) > max_w for ln in lines)
        height = int(len(lines) * size * lh)
        if (height <= max_h and not too_wide) or size <= max(10, start * 0.4):
            return font, lines, size
        size = int(size * 0.92)


def _render_pillow(spec: DesignSpec, brand: BrandKit, out: Path) -> Path:
    from PIL import Image, ImageDraw, ImageOps

    from postpilot.design.brand import hex_to_rgb

    w, h = spec.dimensions
    pt, pr, pb, pl = margins(spec)
    pal = palette_for(spec, brand)
    img = Image.new("RGB", (w, h), hex_to_rgb(pal.bg))
    if spec.background_image:
        photo = Image.open(_checked_image(spec.background_image)).convert("RGB")
        if spec.template == "thumbnail":
            box = (int(w * 0.56), 0, w, h)
            img.paste(ImageOps.fit(photo, (box[2] - box[0], h)), box[:2])
        else:
            img.paste(ImageOps.fit(photo, (w, h)), (0, 0))
            img = Image.blend(img, Image.new("RGB", (w, h), (0, 0, 0)), 0.62)
    elif spec.template == "thumbnail":
        ImageDraw.Draw(img).rectangle((int(w * 0.56), 0, w, h), fill=hex_to_rgb(pal.accent))
    draw = ImageDraw.Draw(img)
    u = min(w, h) / 100
    fg, accent = hex_to_rgb(pal.fg), hex_to_rgb(pal.accent)
    text_w = (int(w * 0.56) - pl - int(u * 2)) if spec.template == "thumbnail" else (w - pl - pr)

    top = pt
    if brand.logo_path and spec.template != "thumbnail":
        try:
            logo = Image.open(_checked_image(brand.logo_path, allow_home=True)).convert("RGBA")
            logo.thumbnail((int(w * 0.4), int(u * 6)))
            img.paste(logo, (pl, top), logo)
        except (OSError, DesignError, PermissionError) as exc:
            log.warning("design: logo skipped (%s)", exc)
    kicker = spec.kicker or brand.name
    if kicker:
        kf = _font(brand.body_font, int(u * 2.4), True, kicker)
        kx = w - pr - int(draw.textlength(kicker.upper(), font=kf)) if spec.template != "thumbnail" else pl
        draw.text((kx, top), kicker.upper(), font=kf, fill=hex_to_rgb(pal.kicker))
    if spec.page:
        pf = _font(brand.body_font, int(u * 2.4), True)
        label = f"{spec.page[0]}/{spec.page[1]}"
        draw.text((w - pr - int(draw.textlength(label, font=pf)), top + int(u * 4)), label, font=pf, fill=fg)

    head_size = {"thumbnail": 14, "quote": 7, "slide": 8}.get(spec.template, 10)
    head_text = spec.headline.upper() if spec.template == "thumbnail" else spec.headline
    if spec.template == "quote":
        head_text = f"\u201c{head_text}\u201d"
    avail_h = h - pt - pb - int(u * 22)
    hf, lines, hs = _fit_block(
        draw, head_text, brand.heading_font, True, int(u * head_size), text_w, int(avail_h * 0.7), 1.08
    )
    second = spec.subline or spec.body or (f"\u2014 {spec.author}" if spec.author else "")
    sf, slines, ss = (
        _fit_block(
            draw, second, brand.body_font, False, int(u * 3.6), int(text_w * 0.92), int(avail_h * 0.3), 1.35
        )
        if second
        else (None, [], 0)
    )
    block_h = int(len(lines) * hs * 1.08) + (int(u * 3.5) + int(len(slines) * ss * 1.35) if slines else 0)
    y = max(pt + int(u * 9), (h - block_h) // 2)
    if spec.template != "thumbnail":
        draw.rectangle((pl, y - int(u * 4.9), pl + int(u * 10), y - int(u * 4)), fill=accent)
    for ln in lines:
        draw.text((pl, y), ln, font=hf, fill=fg)
        y += int(hs * 1.08)
    if slines:
        y += int(u * 3.5)
        for ln in slines:
            draw.text((pl, y), ln, font=sf, fill=fg)
            y += int(ss * 1.35)

    bottom = h - pb
    if spec.cta:
        cf = _font(brand.body_font, int(u * 2.8), True, spec.cta)
        tw = int(draw.textlength(spec.cta, font=cf))
        pad_x, pad_y = int(u * 3.2), int(u * 1.6)
        box = (pl, bottom - int(u * 2.8) - 2 * pad_y, pl + tw + 2 * pad_x, bottom)
        draw.rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=accent)
        draw.text((pl + pad_x, box[1] + pad_y), spec.cta, font=cf, fill=hex_to_rgb(pal.accent_fg))
    handle = spec.handle or brand.handle
    if handle and spec.template != "thumbnail":
        hf2 = _font(brand.body_font, int(u * 2.4), False, handle)
        draw.text(
            (w - pr - int(draw.textlength(handle, font=hf2)), bottom - int(u * 2.8)),
            handle,
            font=hf2,
            fill=fg,
        )
    if spec.page:
        draw.rectangle((0, h - int(u * 0.9), int(w * spec.page[0] / spec.page[1]), h), fill=accent)

    if out.suffix.lower() in {".jpg", ".jpeg"}:
        img.save(out, quality=92)
    else:
        img.save(out)
    return out


def _engine(engine: Engine) -> str:
    if engine == "auto":
        return "playwright" if playwright_available() else "pillow"
    return engine


def render(
    spec: DesignSpec, out_path: Path | str, brand: BrandKit | None = None, engine: Engine = "auto"
) -> Path:
    """Render one canvas to PNG or JPEG. Returns the written path."""
    brand = brand or load_brand_kit()
    _enforce(spec, brand)
    out = _checked_out(out_path)
    if out.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        raise DesignError("Output must be .png, .jpg or .jpeg")
    if _engine(engine) == "playwright":
        return _render_playwright(spec, brand, out)
    return _render_pillow(spec, brand, out)


def render_pdf(
    specs: list[DesignSpec], out_path: Path | str, brand: BrandKit | None = None, engine: Engine = "auto"
) -> Path:
    """Render several canvases of the same size into one multi-page PDF."""
    brand = brand or load_brand_kit()
    if not specs:
        raise DesignError("Nothing to render")
    if len({s.dimensions for s in specs}) != 1:
        raise DesignError("All pages of a PDF must share one size")
    for s in specs:
        _enforce(s, brand)
    out = _checked_out(out_path)
    if out.suffix.lower() != ".pdf":
        raise DesignError("Output must be .pdf")
    if _engine(engine) == "playwright":
        return _pdf_playwright(specs, brand, out)
    from PIL import Image

    pages = []
    for i, s in enumerate(specs):
        tmp = out.with_name(f".{out.stem}_p{i}.png")
        _render_pillow(s, brand, tmp)
        pages.append(Image.open(tmp).convert("RGB"))
        tmp.unlink(missing_ok=True)
    pages[0].save(out, save_all=True, append_images=pages[1:], resolution=72)
    return out
