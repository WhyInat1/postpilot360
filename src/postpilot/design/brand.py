"""Brand kit and colour-contrast helpers shared by every design renderer.

The kit is merged in this order, each step overriding the one before it key by key:

1. built-in defaults, with ``brand_name`` taken from ``config.toml``;
2. ``POSTPILOT_HOME/brand.toml``: the same keys as :class:`BrandKit`, either at the top level
   or inside a ``[brand_kit]`` table (so the example file works as-is);
3. the ``[brand_kit]`` table in ``config.toml``: every key that is set there wins.

The QA word lists (banned words, competitors, confidential terms) are read from the
``config.toml`` table only.

Only two typefaces exist in a kit (heading and body), which enforces the
"maximum two fonts" rule by construction.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, field_validator

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
FONT_RE = re.compile(r"^[A-Za-z0-9 \-]{1,64}$")

WCAG_AA_NORMAL = 4.5
WCAG_AA_LARGE = 3.0


class BrandKit(BaseModel):
    """Colours, typefaces and logo for every generated visual."""

    model_config = ConfigDict(extra="ignore")

    name: str = ""
    handle: str = ""
    primary: str = "#111111"
    secondary: str = "#F4F1EA"
    accent: str = "#E4572E"
    background: str = "#0E0E10"
    text: str = "#F5F5F5"
    heading_font: str = "Inter"
    body_font: str = "Inter"
    logo_path: Path | None = None

    @field_validator("primary", "secondary", "accent", "background", "text")
    @classmethod
    def _hex(cls, value: str) -> str:
        if not HEX_RE.match(value):
            raise ValueError(f"{value!r} is not a hex colour like #1A2B3C")
        return normalise_hex(value)

    @field_validator("heading_font", "body_font")
    @classmethod
    def _font(cls, value: str) -> str:
        if not FONT_RE.match(value):
            raise ValueError("Font names may contain letters, digits, spaces and hyphens only")
        return value

    @property
    def fonts(self) -> list[str]:
        return list(dict.fromkeys([self.heading_font, self.body_font]))


def normalise_hex(value: str) -> str:
    value = value.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return "#" + value.upper()


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = normalise_hex(value).lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def relative_luminance(value: str) -> float:
    """WCAG 2.x relative luminance of an sRGB hex colour."""

    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = hex_to_rgb(value)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg: str, bg: str) -> float:
    a, b = relative_luminance(fg), relative_luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def passes_aa(fg: str, bg: str, large: bool = False) -> bool:
    return contrast_ratio(fg, bg) >= (WCAG_AA_LARGE if large else WCAG_AA_NORMAL)


def readable_on(bg: str, preferred: str, large: bool = False) -> str:
    """Return ``preferred`` if it meets WCAG AA on ``bg``; otherwise near-black or white."""
    if passes_aa(preferred, bg, large):
        return normalise_hex(preferred)
    dark, light = "#111111", "#FFFFFF"
    return dark if contrast_ratio(dark, bg) >= contrast_ratio(light, bg) else light


def _settings():
    from postpilot.config import get_settings

    return get_settings()


def _home() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home()


def load_brand_kit(path: Path | None = None) -> BrandKit:
    """Build the brand kit from settings and the optional ``brand.toml`` file."""
    settings = _settings()
    data: dict = {"name": getattr(settings, "brand_name", "") or ""}
    toml_path = path or (_home() / "brand.toml")
    if toml_path.is_file():
        with open(toml_path, "rb") as f:
            loaded = tomllib.load(f)
        table = loaded.pop("brand_kit", None)
        data.update(loaded)
        if isinstance(table, dict):
            data.update(table)
    from_settings = getattr(settings, "brand_kit", None)
    if isinstance(from_settings, BaseModel):
        from_settings = from_settings.model_dump()
    if isinstance(from_settings, dict):
        data.update({k: v for k, v in from_settings.items() if v not in (None, "", [])})
    kit = BrandKit.model_validate(data)
    if kit.logo_path is not None:
        kit.logo_path = Path(kit.logo_path).expanduser()
    return kit
