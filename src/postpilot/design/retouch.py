"""Photo prep for posts: auto levels, white balance, sharpening, platform crops and alt text.

Everything runs locally with Pillow. Metadata handling is set by ``strip``:

* ``"gps"`` (default): removes the GPS block, so the photo no longer says where it was
  taken, and keeps the camera provenance (make, model, lens, exposure, capture time).
  Keeping these helps a documentary photo read as a real camera capture.
* ``"all"``: removes every EXIF field (only the colour profile stays).
* ``"none"``: keeps EXIF as it is, GPS included. Use it only for your own archive copies.

In every mode the orientation tag is cleared (the pixels are already turned upright), and
XMP and the embedded EXIF thumbnail are not copied, because both can carry a copy of the
location or of the uncropped picture. Re-encoding with Pillow does not keep C2PA content
credentials; use a C2PA-aware editor when a hero photo must keep them.

Background removal is optional: ``pip install 'postpilot360[retouch]'`` installs
``rembg`` (MIT). On first use rembg downloads the chosen model to ``~/.u2net``. Only
models whose licence allows commercial use are accepted here:

* ``u2net``, ``u2netp``, ``silueta`` - U^2-Net, Apache-2.0 (github.com/xuebinqin/U-2-Net)
* ``isnet-general-use`` - DIS / IS-Net, Apache-2.0 (github.com/xuebinqin/DIS)
* ``birefnet-general``, ``birefnet-general-lite``, ``birefnet-portrait`` - BiRefNet, MIT
  (github.com/ZhengPeng7/BiRefNet)

BRIA's RMBG models (``bria-rmbg``) are refused: their licence does not allow commercial
use without a separate agreement.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

from postpilot.errors import PostPilotError
from postpilot.vfx.effects import checked_input, checked_output

COMMERCIAL_OK_MODELS = frozenset(
    {
        "u2net",
        "u2netp",
        "silueta",
        "isnet-general-use",
        "birefnet-general",
        "birefnet-general-lite",
        "birefnet-portrait",
    }
)
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
STRIP_MODES = ("gps", "all", "none")
_TAG_ORIENTATION = 0x0112
_TAG_EXIF_IFD = 0x8769
_TAG_GPS_IFD = 0x8825
MAX_PIXELS = 60_000_000
ALT_TEXT_MAX = 250
ALT_SYSTEM = (
    "Write alt text for a social media image: one plain sentence under 200 characters that says "
    "what is in the picture and any readable text. No 'image of' or 'picture of'. No hashtags or emojis."
)


class RetouchError(PostPilotError, ValueError):
    """Raised for unsupported images, sizes or models."""


def _img(value: Any) -> Any:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    if isinstance(value, Image.Image):
        return value
    img = Image.open(value)
    img.load()
    return img


def auto_levels(img: Any, cutoff: float = 0.5) -> Any:
    """Stretch the tonal range, clipping ``cutoff`` percent at each end, keeping colours in balance."""
    from PIL import ImageOps

    rgb = img.convert("RGB")
    try:
        return ImageOps.autocontrast(rgb, cutoff=cutoff, preserve_tone=True)
    except TypeError:  # Pillow < 8.2
        return ImageOps.autocontrast(rgb, cutoff=cutoff)


def white_balance(img: Any, strength: float = 1.0) -> Any:
    """Grey-world white balance: scale each channel so the image averages to neutral grey."""
    from PIL import Image, ImageStat

    rgb = img.convert("RGB")
    means = ImageStat.Stat(rgb).mean
    grey = sum(means) / 3
    bands = []
    for band, mean in zip(rgb.split(), means, strict=True):
        gain = 1 + strength * ((grey / mean if mean else 1.0) - 1)
        gain = max(0.5, min(gain, 2.0))
        bands.append(band.point(lambda v, g=gain: min(255, int(v * g + 0.5))))
    return Image.merge("RGB", bands)


def sharpen(img: Any, amount: float = 0.6, radius: float = 1.6) -> Any:
    """Unsharp mask. ``amount`` 0..2 (0.6 is gentle and safe for faces)."""
    from PIL import ImageFilter

    if amount <= 0:
        return img
    return img.filter(
        ImageFilter.UnsharpMask(radius=radius, percent=int(min(amount, 2.0) * 100), threshold=3)
    )


def crop_to(img: Any, size: str | tuple[int, int], focus: tuple[float, float] = (0.5, 0.5)) -> Any:
    """Fill-crop to an exact size. ``size`` is a design size key (e.g. ``instagram_portrait``) or (w, h)."""
    from PIL import Image, ImageOps

    if isinstance(size, str):
        from postpilot.design.render import SIZES

        if size not in SIZES:
            raise RetouchError(f"Unknown size {size!r}; choose from {', '.join(sorted(SIZES))}")
        size = SIZES[size]
    w, h = int(size[0]), int(size[1])
    if not (16 <= w <= 8000 and 16 <= h <= 8000):
        raise RetouchError("Width and height must be 16..8000 pixels.")
    return ImageOps.fit(img, (w, h), method=Image.Resampling.LANCZOS, centering=focus)


def remove_background(img: Any, model: str = "u2net") -> Any:
    """Cut out the subject (RGBA). Needs the ``retouch`` extra; only commercially usable models."""
    if model not in COMMERCIAL_OK_MODELS:
        raise RetouchError(
            f"Model {model!r} is not allowed: use one of {', '.join(sorted(COMMERCIAL_OK_MODELS))} "
            "(their licences allow commercial use)."
        )
    try:
        from rembg import new_session, remove
    except ImportError:
        raise RetouchError(
            "Background removal needs the retouch extra: pip install 'postpilot360[retouch]'"
        ) from None
    return remove(img, session=new_session(model))


def exif_for_output(source: Any, strip: str = "gps") -> bytes | None:
    """EXIF bytes to write on the output, or ``None`` for no EXIF.

    ``source`` is the opened original (before any edit). See the module notes for the modes.
    """
    if strip not in STRIP_MODES:
        raise RetouchError(f"strip must be one of {', '.join(STRIP_MODES)}, got {strip!r}")
    if strip == "all":
        return None
    from PIL import Image

    cached = source.getexif()
    if not cached:
        return None
    exif = Image.Exif()  # work on a copy: the cached object still drives exif_transpose
    exif.load(cached.tobytes())
    exif.get_ifd(_TAG_EXIF_IFD)  # load the sub-IFD so it is written back out
    exif.pop(_TAG_ORIENTATION, None)
    if strip == "gps" and _TAG_GPS_IFD in exif:
        del exif[_TAG_GPS_IFD]
    return exif.tobytes() if exif else None


def _strip_metadata(img: Any) -> Any:
    from PIL import Image

    clean = Image.new(img.mode, img.size)
    clean.paste(img)
    if "icc_profile" in img.info:
        clean.info["icc_profile"] = img.info["icc_profile"]
    return clean


def retouch(
    src: Path | str,
    out: Path | str,
    size: str | None = None,
    levels: bool = True,
    balance: bool = True,
    sharpen_amount: float = 0.6,
    remove_bg: bool = False,
    bg_model: str = "u2net",
    quality: int = 90,
    strip: str = "gps",
) -> Path:
    """Prepare a photo for posting. Both paths must be inside the allowed media folders.

    ``strip`` is ``"gps"`` (default: drop location, keep camera provenance), ``"all"`` or
    ``"none"``.
    """
    from PIL import ImageOps

    source = checked_input(src)
    if source.suffix.lower() not in IMAGE_SUFFIXES:
        raise RetouchError("Use a JPEG, PNG or WebP image.")
    target = checked_output(out)
    if target.suffix.lower() not in IMAGE_SUFFIXES:
        raise RetouchError("Save as .jpg, .png or .webp.")
    if target == source:
        raise RetouchError("Output must differ from the input; originals are never overwritten.")
    if strip not in STRIP_MODES:
        raise RetouchError(f"strip must be one of {', '.join(STRIP_MODES)}, got {strip!r}")
    original = _img(source)
    exif_bytes = exif_for_output(original, strip)
    img = ImageOps.exif_transpose(original)
    if levels:
        img = auto_levels(img)
    if balance:
        img = white_balance(img)
    if size:
        img = crop_to(img, size)
    img = sharpen(img.convert("RGB"), sharpen_amount)
    if remove_bg:
        img = remove_background(img, bg_model)
        if target.suffix.lower() in {".jpg", ".jpeg"}:
            raise RetouchError("A cut-out needs transparency: save it as .png or .webp.")
    img = _strip_metadata(img)
    extra: dict[str, Any] = {"exif": exif_bytes} if exif_bytes else {}
    if target.suffix.lower() in {".jpg", ".jpeg"}:
        img.convert("RGB").save(
            target, quality=max(60, min(quality, 95)), optimize=True, progressive=True, **extra
        )
    else:
        img.save(target, **extra)
    return target


def _describe(img: Any) -> str:
    from PIL import ImageStat

    w, h = img.size
    shape = "square" if abs(w - h) < 0.05 * max(w, h) else "portrait" if h > w else "landscape"
    r, g, b = ImageStat.Stat(img.convert("RGB").resize((64, 64))).mean
    light = (r + g + b) / 3
    tone = "dark" if light < 70 else "bright" if light > 185 else "mid-tone"
    return f"{tone} {shape} photo"


def alt_text(image: Path | str, context: str = "", client: Any = None, use_llm: bool | None = None) -> str:
    """Draft alt text (under 250 characters) for screen readers. Check it before posting.

    With a Claude key it describes the picture itself; without one it builds a short draft
    from ``context`` and basic image facts, which a person should finish.
    """
    from postpilot.content.cleaner import clean_text
    from postpilot.content.llm import resolve_client

    path = checked_input(image)
    img = _open_upright(path)
    llm = resolve_client(client, use_llm)
    if llm is not None:
        thumb = img.convert("RGB")
        thumb.thumbnail((1024, 1024))
        buf = io.BytesIO()
        thumb.save(buf, format="JPEG", quality=85)
        data = base64.b64encode(buf.getvalue()).decode()
        from postpilot.content.llm import model_name

        msg = llm.messages.create(
            model=model_name(),
            max_tokens=200,
            system=ALT_SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": "image/jpeg", "data": data},
                        },
                        {
                            "type": "text",
                            "text": f"Context from the team: {context[:500]}" if context else "Describe it.",
                        },
                    ],
                }
            ],
        )
        text = "".join(getattr(b, "text", "") or "" for b in getattr(msg, "content", []) or []).strip()
        if text:
            return clean_text(text, max_emojis=0)[:ALT_TEXT_MAX]
    base = _describe(img)
    draft = (
        f"{context.strip().rstrip('.')}. {base[:1].upper()}{base[1:]}."
        if context.strip()
        else base.capitalize()
    )
    return clean_text(draft, max_emojis=0)[:ALT_TEXT_MAX]


def _open_upright(path: Path) -> Any:
    from PIL import ImageOps

    return ImageOps.exif_transpose(_img(path))
