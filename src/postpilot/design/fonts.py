"""Script-aware font choice, so Hindi, Kannada, Tamil and other Indic text never renders as boxes.

:func:`font_for_text` looks at the scripts in a piece of text. Latin-only text uses the
requested family as before. Text in an Indic script needs a font that has its glyphs:
``Noto Sans <Script>`` first, then any installed font that fontconfig says covers the
characters, searched in this order:

1. ``POSTPILOT_HOME/fonts`` (drop .ttf/.otf files here; brand fonts go here too),
2. the system font folders (and ``fc-list`` where fontconfig is installed),
3. well-known system fonts (Nirmala UI on Windows, the Sangam MN family on macOS).

When nothing covers the text, :class:`FontMissingError` explains what to install; text is
never silently drawn as empty boxes ("tofu").
"""

from __future__ import annotations

import shutil
import subprocess  # nosec B404 - fixed argument lists only
from functools import lru_cache
from pathlib import Path

from postpilot.errors import PostPilotError

# (script name, first code point, last code point)
SCRIPTS: tuple[tuple[str, int, int], ...] = (
    ("Devanagari", 0x0900, 0x097F),
    ("Bengali", 0x0980, 0x09FF),
    ("Gurmukhi", 0x0A00, 0x0A7F),
    ("Gujarati", 0x0A80, 0x0AFF),
    ("Oriya", 0x0B00, 0x0B7F),
    ("Tamil", 0x0B80, 0x0BFF),
    ("Telugu", 0x0C00, 0x0C7F),
    ("Kannada", 0x0C80, 0x0CFF),
    ("Malayalam", 0x0D00, 0x0D7F),
)
# Font names to look for per script, best first. "Oriya" is Unicode's name for Odia.
_NAME_HINTS: dict[str, tuple[str, ...]] = {
    "Devanagari": ("NotoSansDevanagari", "KohinoorDevanagari", "ITFDevanagari", "DevanagariSangam", "Mukta"),
    "Bengali": ("NotoSansBengali", "BanglaSangam", "KohinoorBangla"),
    "Gurmukhi": ("NotoSansGurmukhi", "GurmukhiSangam", "GurmukhiMN"),
    "Gujarati": ("NotoSansGujarati", "GujaratiSangam", "KohinoorGujarati"),
    "Oriya": ("NotoSansOriya", "NotoSansOdia", "OriyaSangam"),
    "Tamil": ("NotoSansTamil", "TamilSangam", "TamilMN"),
    "Telugu": ("NotoSansTelugu", "TeluguSangam", "KohinoorTelugu"),
    "Kannada": ("NotoSansKannada", "KannadaSangam", "KannadaMN"),
    "Malayalam": ("NotoSansMalayalam", "MalayalamSangam", "MalayalamMN"),
}
_WINDOWS_ALL_INDIC = ("Nirmala",)
FONT_SUFFIXES = {".ttf", ".otf", ".ttc"}
NOTO_FALLBACK_CSS = ", ".join(f"'Noto Sans {name}'" for name, _a, _b in SCRIPTS) + ", 'Nirmala UI'"


class FontMissingError(PostPilotError, RuntimeError):
    """No installed font can draw the text's script."""


def scripts_in(text: str) -> list[str]:
    """Indic scripts used in ``text``, in order of first appearance."""
    found: list[str] = []
    for ch in text or "":
        cp = ord(ch)
        if cp < 0x0900 or cp > 0x0D7F:
            continue
        for name, lo, hi in SCRIPTS:
            if lo <= cp <= hi and name not in found:
                found.append(name)
    return found


def noto_family(script: str) -> str:
    return f"Noto Sans {script}"


def font_dirs() -> list[Path]:
    """POSTPILOT_HOME/fonts first, then the usual system folders."""
    from postpilot.config import postpilot_home

    dirs = [postpilot_home() / "fonts"]
    try:
        from postpilot.design.render import FONT_DIRS
    except ImportError:  # pragma: no cover
        FONT_DIRS = []  # noqa: N806
    dirs += [Path(d) for d in FONT_DIRS]
    return dirs


def _norm(name: str) -> str:
    return name.lower().replace(" ", "").replace("-", "").replace("_", "")


def _scan(dirs: list[Path]) -> list[Path]:
    out: list[Path] = []
    for d in dirs:
        if d.is_dir():
            out += [p for p in d.rglob("*") if p.suffix.lower() in FONT_SUFFIXES and p.is_file()]
    return out


def _by_name(files: list[Path], hints: tuple[str, ...], bold: bool) -> Path | None:
    for hint in hints:
        key = _norm(hint)
        matches = [p for p in files if _norm(p.stem).startswith(key)]
        if matches:
            want = "bold" if bold else "regular"
            matches.sort(key=lambda p: (want not in p.name.lower(), "italic" in p.name.lower(), len(p.name)))
            return matches[0]
    return None


@lru_cache(maxsize=64)
def _fc_covering(chars: str) -> tuple[str, ...]:
    """Font files fontconfig says cover every character in ``chars`` (empty without fontconfig)."""
    fc = shutil.which("fc-list")
    if not fc or not chars:
        return ()
    charset = " ".join(f"{ord(c):04x}" for c in chars)
    try:
        out = subprocess.run(  # noqa: S603 - fixed argv  # nosec B603
            [fc, f":charset={charset}", "file"], capture_output=True, text=True, timeout=10, check=False
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ()
    files = [line.split(":", 1)[0].strip() for line in out.splitlines() if line.strip()]
    return tuple(f for f in files if Path(f).suffix.lower() in FONT_SUFFIXES)


def _sample(text: str, script: str) -> str:
    lo, hi = next((a, b) for n, a, b in SCRIPTS if n == script)
    seen: list[str] = []
    for ch in text:
        if lo <= ord(ch) <= hi and ch not in seen and not 0x093C <= ord(ch) <= 0x094D:
            seen.append(ch)
        if len(seen) >= 8:
            break
    return "".join(seen) or chr(lo + 0x15)


def find_script_font(script: str, text: str = "", bold: bool = False) -> Path | None:
    """Best installed font for one Indic script, or None."""
    files = _scan(font_dirs())
    hit = _by_name(files, _NAME_HINTS.get(script, ()) + _WINDOWS_ALL_INDIC, bold)
    if hit is not None:
        return hit
    covering = [Path(f) for f in _fc_covering(_sample(text, script))]
    if covering:
        noto = _by_name(covering, _NAME_HINTS.get(script, ()), bold)
        if noto is not None:
            return noto
        # Prefer outline fonts over the Unifont bitmap fallback.
        covering.sort(key=lambda p: ("unifont" in p.name.lower(), "mono" in p.name.lower(), len(p.name)))
        return covering[0]
    return None


def install_hint(script: str) -> str:
    return (
        f"No installed font can draw {script} text, so it would show as empty boxes. Install "
        f"'{noto_family(script)}' (free, SIL Open Font License) from https://fonts.google.com/noto, "
        "for example 'sudo apt install fonts-noto-core' on Debian/Ubuntu, or copy the .ttf file into "
        "POSTPILOT_HOME/fonts."
    )


def font_for_text(text: str, family: str = "", bold: bool = False) -> Path | None:
    """A font file able to draw ``text``.

    Latin-only text: the requested family (or None to let the caller use its default).
    Indic text: a font covering the first Indic script found; raises FontMissingError when
    no installed font covers it.
    """
    scripts = scripts_in(text)
    if not scripts:
        if not family:
            return None
        from postpilot.design.render import find_font_file

        return find_font_file(family, bold)
    script = scripts[0]
    path = find_script_font(script, text, bold)
    if path is None:
        raise FontMissingError(install_hint(script))
    return path


__all__ = [
    "FontMissingError",
    "NOTO_FALLBACK_CSS",
    "SCRIPTS",
    "find_script_font",
    "font_for_text",
    "font_dirs",
    "install_hint",
    "noto_family",
    "scripts_in",
]
