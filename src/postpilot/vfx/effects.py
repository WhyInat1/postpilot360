"""ffmpeg effect presets: zoom punch, speed ramp, glitch, light leak, grain, vignette,
kinetic text, progress bar and end card.

Every command is an argument list handed to ``subprocess.run`` without a shell.
Text never goes into the filter string itself: it is written to a temporary file
and read with ``drawtext=textfile=...:expansion=none``, so captions cannot inject
filter options or ``%{...}`` expansions.

The module also holds the small amount of ffmpeg plumbing the creative modules
share (allowed-path checks, probing and running ffmpeg with a timeout).
"""

from __future__ import annotations

import re
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from postpilot import _ffmpeg
from postpilot.errors import PostPilotError

DEFAULT_TIMEOUT_S = 1800


class VfxError(PostPilotError, RuntimeError):
    """Raised when ffmpeg, ffprobe or a preset fails."""


# ---------------------------------------------------------------- paths and process


def checked_input(path: Path | str) -> Path:
    """Resolve ``path`` and require it to be an existing file inside an allowed media folder."""
    from postpilot.config import assert_allowed, get_settings

    return assert_allowed(path, get_settings(), must_exist=True)


def checked_output(path: Path | str) -> Path:
    """Resolve an output path, require it inside an allowed folder and create its parent."""
    from postpilot.config import assert_allowed, get_settings

    resolved = assert_allowed(path, get_settings(), must_exist=False)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def ffmpeg_bin() -> str:
    return _ffmpeg.bin("ffmpeg", VfxError)


def ffprobe_bin() -> str:
    return _ffmpeg.bin("ffprobe", VfxError)


def run_ffmpeg(args: Sequence[str], timeout: float | None = DEFAULT_TIMEOUT_S) -> None:
    """Run an ffmpeg argument list. ``args[0]`` must be the ffmpeg executable."""
    _ffmpeg.run(args, timeout, label="ffmpeg", error=VfxError)


@dataclass(frozen=True)
class ClipInfo:
    width: int
    height: int
    duration: float
    fps: float
    has_audio: bool


def probe_clip(path: Path) -> ClipInfo:
    """Minimal ffprobe read: size, duration, frame rate and whether audio exists."""
    data = _ffmpeg.probe(path, timeout=60, error=VfxError)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise VfxError(f"{path.name} has no video stream")
    num, _, den = str(video.get("avg_frame_rate") or video.get("r_frame_rate") or "30/1").partition("/")
    try:
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        fps = 30.0
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0.0)
    return ClipInfo(
        width=int(video["width"]),
        height=int(video["height"]),
        duration=duration,
        fps=fps if fps > 0 else 30.0,
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


# ---------------------------------------------------------------- escaping helpers


def ff_escape(value: str) -> str:
    """Escape a string for use as a filter option value inside a filtergraph.

    Two levels apply: option-value escaping (``\\ ' :``) and graph escaping
    (``\\ ' [ ] , ;``). See "Notes on filtergraph escaping" in the ffmpeg docs.
    """
    level1 = value.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
    out = []
    for ch in level1:
        if ch in "\\'[],;":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def ff_color(value: str, alpha: float | None = None) -> str:
    """Turn ``#RRGGBB`` or a colour name into an ffmpeg colour, with optional alpha."""
    value = value.strip()
    if value.startswith("#"):
        hexpart = value[1:]
        if len(hexpart) == 3:
            hexpart = "".join(c * 2 for c in hexpart)
        if len(hexpart) != 6 or any(c not in "0123456789abcdefABCDEF" for c in hexpart):
            raise VfxError(f"Bad colour {value!r}")
        value = "0x" + hexpart.upper()
    elif not value.replace("_", "").isalnum():
        raise VfxError(f"Bad colour {value!r}")
    if alpha is not None:
        value = f"{value}@{max(0.0, min(1.0, alpha)):.3f}"
    return value


def _num(value: float) -> str:
    return f"{float(value):.4f}".rstrip("0").rstrip(".") or "0"


# ---------------------------------------------------------------- effect model


@dataclass
class BuildContext:
    width: int
    height: int
    duration: float
    fps: float
    workdir: Path
    _counter: int = 0

    def text_file(self, text: str) -> Path:
        """Write text to a private temp file so drawtext reads it without escaping."""
        self._counter += 1
        path = self.workdir / f"text_{self._counter}.txt"
        path.write_text(text, encoding="utf-8")
        return path


GraphBuilder = Callable[[str, str, int, BuildContext], str]


@dataclass(frozen=True)
class Effect:
    """One preset. ``build(in_label, out_label, index, ctx)`` returns a filtergraph segment."""

    name: str
    build: GraphBuilder
    params: dict = field(default_factory=dict)


def _simple(name: str, chain: Callable[[BuildContext], str], **params) -> Effect:
    def build(src: str, dst: str, _i: int, ctx: BuildContext) -> str:
        return f"[{src}]{chain(ctx)}[{dst}]"

    return Effect(name=name, build=build, params=params)


_FONT_NAME = re.compile(r"^[A-Za-z0-9 _-]{1,64}$")


def _font_opt(font: str | None, fontfile: Path | None, text: str = "") -> str:
    if fontfile is None and text:
        from postpilot.design.fonts import font_for_text, scripts_in

        if scripts_in(text):
            fontfile = font_for_text(text)  # FontMissingError instead of empty boxes
    if fontfile is not None:
        return f"fontfile={ff_escape(str(fontfile))}"
    name = font or "Sans"
    if not _FONT_NAME.match(name):
        raise VfxError("font must be 1 to 64 letters, digits, spaces, '-' or '_'")
    return f"font={ff_escape(name)}"


# ---------------------------------------------------------------- presets


def zoom_punch(at: float, duration: float = 0.3, strength: float = 1.12) -> Effect:
    """Quick push-in and release around ``at`` seconds (beat hits, punchlines)."""
    if not 1.0 < strength <= 2.0 or duration <= 0:
        raise VfxError("zoom_punch needs 1.0 < strength <= 2.0 and a positive duration")
    a, b, k = at, at + duration, strength - 1.0
    env = f"{_num(k)}*between(t,{_num(a)},{_num(b)})*sin(PI*(t-{_num(a)})/{_num(duration)})"

    def chain(ctx: BuildContext) -> str:
        return (
            f"scale=w='2*trunc(iw*(1+{env})/2)':h='2*trunc(ih*(1+{env})/2)':eval=frame,"
            f"crop={ctx.width}:{ctx.height}"
        )

    return _simple("zoom_punch", chain, at=at, duration=duration, strength=strength)


def glitch(at: float, duration: float = 0.4, intensity: float = 1.0) -> Effect:
    """RGB split plus temporal noise for a short window."""
    if duration <= 0 or not 0 < intensity <= 3:
        raise VfxError("glitch needs a positive duration and 0 < intensity <= 3")
    px = max(2, int(round(10 * intensity)))
    noise = max(5, int(round(35 * intensity)))
    win = f"enable='between(t,{_num(at)},{_num(at + duration)})'"
    return _simple(
        "glitch",
        lambda _ctx: f"rgbashift=rh=-{px}:bh={px}:gv={px // 2}:{win},noise=alls={noise}:allf=t+u:{win}",
        at=at,
        duration=duration,
        intensity=intensity,
    )


def film_grain(strength: int = 10) -> Effect:
    """Luma-only temporal grain."""
    if not 1 <= strength <= 60:
        raise VfxError("film_grain strength must be 1..60")
    return _simple("film_grain", lambda _ctx: f"noise=c0s={strength}:c0f=t+u", strength=strength)


def vignette(angle: float = 0.6283) -> Effect:
    """Darken the corners. ``angle`` in radians, ~PI/5 is subtle."""
    if not 0 < angle < 1.5708:
        raise VfxError("vignette angle must be between 0 and PI/2")
    return _simple("vignette", lambda _ctx: f"vignette=angle={_num(angle)}", angle=angle)


def light_leak(
    opacity: float = 0.3,
    colors: Sequence[str] = ("#FF8A3D", "#FF3D7F", "#FFD166"),
    speed: float = 0.015,
    seed: int = 7,
) -> Effect:
    """Procedural light leak: a slowly rotating colour gradient overlaid with alpha."""
    if not 0 < opacity <= 1 or not 2 <= len(colors) <= 8:
        raise VfxError("light_leak needs 0 < opacity <= 1 and 2..8 colours")
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**31 - 1:
        raise VfxError("light_leak seed must be a whole number from 0 to 2147483647")
    if not 0 < float(speed) <= 1:
        raise VfxError("light_leak speed must be above 0 and at most 1")
    seed = int(seed)
    cols = ":".join(f"c{i}={ff_color(c)}" for i, c in enumerate(colors))

    def build(src: str, dst: str, i: int, ctx: BuildContext) -> str:
        return (
            f"gradients=s={ctx.width}x{ctx.height}:r={_num(ctx.fps)}:{cols}:n={len(colors)}"
            f":speed={_num(speed)}:seed={int(seed)}:type=radial:d={_num(max(ctx.duration, 0.1))},"
            f"format=yuva420p,colorchannelmixer=aa={_num(opacity)}[leak{i}];"
            f"[{src}][leak{i}]overlay=format=auto:shortest=1[{dst}]"
        )

    return Effect(name="light_leak", build=build, params={"opacity": opacity, "colors": list(colors)})


def kinetic_text(
    text: str,
    start: float,
    end: float,
    position: str = "lower",
    size_ratio: float = 0.07,
    color: str = "#FFFFFF",
    box_color: str | None = "#000000",
    font: str | None = "Inter",
    fontfile: Path | None = None,
) -> Effect:
    """Text that fades and slides up into place, then fades out.

    ``position`` is ``upper``, ``center`` or ``lower``. The text is read from a temp file.
    """
    if not text.strip():
        raise VfxError("kinetic_text needs text")
    if end <= start:
        raise VfxError("kinetic_text end must be after start")
    if position not in {"upper", "center", "lower"}:
        raise VfxError("position must be upper, center or lower")
    fade = min(0.3, (end - start) / 3)
    s, e = _num(start), _num(end)
    alpha = (
        f"if(lt(t,{s}+{_num(fade)}),(t-{s})/{_num(fade)},if(gt(t,{e}-{_num(fade)}),({e}-t)/{_num(fade)},1))"
    )
    base_y = {"upper": "h*0.12", "center": "(h-text_h)/2", "lower": "h*0.78-text_h"}[position]
    slide = f"{base_y}+h*0.03*max(0,1-(t-{s})/{_num(fade)})"

    def build(src: str, dst: str, _i: int, ctx: BuildContext) -> str:
        tf = ctx.text_file(text)
        size = max(12, int(ctx.height * size_ratio))
        box = (
            f":box=1:boxcolor={ff_color(box_color, 0.55)}:boxborderw={max(4, size // 3)}" if box_color else ""
        )
        return (
            f"[{src}]drawtext={_font_opt(font, fontfile, text)}:textfile={ff_escape(str(tf))}:expansion=none"
            f":fontsize={size}:fontcolor={ff_color(color)}:x=(w-text_w)/2:y='{slide}'"
            f":alpha='{alpha}'{box}:enable='between(t,{s},{e})'[{dst}]"
        )

    return Effect(name="kinetic_text", build=build, params={"text": text, "start": start, "end": end})


def progress_bar(height_px: int = 8, color: str = "#FFFFFF", position: str = "bottom") -> Effect:
    """A bar that fills left to right over the clip (retention cue for Shorts/Reels)."""
    if not 1 <= height_px <= 64 or position not in {"top", "bottom"}:
        raise VfxError("progress_bar needs 1..64 px and position top or bottom")

    def build(src: str, dst: str, i: int, ctx: BuildContext) -> str:
        d = _num(max(ctx.duration, 0.1))
        y = "0" if position == "top" else f"H-{height_px}"
        return (
            f"color=c={ff_color(color)}:s={ctx.width}x{height_px}:r={_num(ctx.fps)}:d={d}[pb{i}];"
            f"[{src}][pb{i}]overlay=x='-w+w*t/{d}':y={y}:shortest=1[{dst}]"
        )

    return Effect(name="progress_bar", build=build, params={"height_px": height_px})


def end_card(
    headline: str,
    subline: str = "",
    seconds: float = 3.0,
    bg: str = "#0E0E10",
    fg: str = "#FFFFFF",
    font: str | None = "Inter",
    fontfile: Path | None = None,
) -> Effect:
    """Solid card over the last ``seconds`` with a headline and optional subline (CTA)."""
    if not headline.strip() or seconds <= 0:
        raise VfxError("end_card needs a headline and positive seconds")

    def build(src: str, dst: str, i: int, ctx: BuildContext) -> str:
        t0 = _num(max(0.0, ctx.duration - seconds))
        on = f"enable='gte(t,{t0})'"
        alpha = f"alpha='min(1,(t-{t0})/0.4)'"
        big = max(16, int(ctx.height * 0.08))
        small = max(12, int(ctx.height * 0.04))
        parts = [
            f"[{src}]drawbox=x=0:y=0:w=iw:h=ih:color={ff_color(bg, 0.94)}:t=fill:{on}",
            f"drawtext={_font_opt(font, fontfile, headline)}"
            f":textfile={ff_escape(str(ctx.text_file(headline)))}"
            f":expansion=none:fontsize={big}:fontcolor={ff_color(fg)}:x=(w-text_w)/2:y=h*0.42-text_h"
            f":{alpha}:{on}",
        ]
        if subline.strip():
            parts.append(
                f"drawtext={_font_opt(font, fontfile, subline)}"
                f":textfile={ff_escape(str(ctx.text_file(subline)))}"
                f":expansion=none:fontsize={small}:fontcolor={ff_color(fg)}:x=(w-text_w)/2:y=h*0.52"
                f":{alpha}:{on}"
            )
        return ",".join(parts) + f"[{dst}]"

    return Effect(name="end_card", build=build, params={"headline": headline, "seconds": seconds})


# ---------------------------------------------------------------- graph assembly


def build_filtergraph(effects: Sequence[Effect], ctx: BuildContext) -> tuple[str, str]:
    """Chain effects into one ``-filter_complex`` string. Returns (graph, output_label)."""
    if not effects:
        raise VfxError("No effects given")
    segments = []
    src = "0:v"
    for i, effect in enumerate(effects):
        dst = f"v{i}"
        segments.append(effect.build(src, dst, i, ctx))
        src = dst
    segments.append(f"[{src}]format=yuv420p[vout]")
    return ";".join(segments), "vout"


def build_effects_args(
    src: Path, dst: Path, effects: Sequence[Effect], ctx: BuildContext, has_audio: bool, crf: int = 18
) -> list[str]:
    graph, out = build_filtergraph(effects, ctx)
    args = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(src)]
    args += ["-filter_complex", graph, "-map", f"[{out}]"]
    if has_audio:
        args += ["-map", "0:a:0", "-c:a", "copy"]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-movflags", "+faststart", str(dst)]
    return args


def apply_effects(
    src: Path | str,
    dst: Path | str,
    effects: Sequence[Effect],
    crf: int = 18,
    timeout: float | None = DEFAULT_TIMEOUT_S,
) -> Path:
    """Render ``effects`` onto ``src`` and write ``dst``. Both paths must be in allowed folders."""
    src_p, dst_p = checked_input(src), checked_output(dst)
    if src_p == dst_p:
        raise VfxError("Output must differ from input")
    info = probe_clip(src_p)
    with tempfile.TemporaryDirectory(prefix="postpilot-vfx-") as tmp:
        ctx = BuildContext(info.width, info.height, info.duration, info.fps, Path(tmp))
        run_ffmpeg(build_effects_args(src_p, dst_p, effects, ctx, info.has_audio, crf), timeout)
    return dst_p


def _atempo_chain(factor: float) -> str:
    parts = []
    f = factor
    while f < 0.5:
        parts.append("atempo=0.5")
        f /= 0.5
    while f > 2.0:
        parts.append("atempo=2.0")
        f /= 2.0
    parts.append(f"atempo={_num(f)}")
    return ",".join(parts)


def speed_ramp_graph(start: float, end: float, factor: float, duration: float, has_audio: bool) -> str:
    """Filtergraph that plays ``start..end`` at ``factor`` speed (0.25..4) and the rest at 1x."""
    if not 0.25 <= factor <= 4.0:
        raise VfxError("speed factor must be between 0.25 and 4")
    if not 0 <= start < end:
        raise VfxError("speed ramp needs 0 <= start < end")
    end = min(end, duration) if duration > 0 else end
    pieces = []
    if start > 0:
        pieces.append((f"trim=0:{_num(start)}", f"atrim=0:{_num(start)}", 1.0))
    pieces.append((f"trim={_num(start)}:{_num(end)}", f"atrim={_num(start)}:{_num(end)}", factor))
    if duration <= 0 or end < duration:
        pieces.append((f"trim=start={_num(end)}", f"atrim=start={_num(end)}", 1.0))
    n = len(pieces)
    seg = [f"[0:v]split={n}" + "".join(f"[vs{i}]" for i in range(n))]
    if has_audio:
        seg.append(f"[0:a]asplit={n}" + "".join(f"[as{i}]" for i in range(n)))
    concat_in = ""
    for i, (vt, at, f) in enumerate(pieces):
        pts = "PTS-STARTPTS" if f == 1.0 else f"(PTS-STARTPTS)/{_num(f)}"
        seg.append(f"[vs{i}]{vt},setpts={pts}[vp{i}]")
        concat_in += f"[vp{i}]"
        if has_audio:
            tempo = "" if f == 1.0 else "," + _atempo_chain(f)
            seg.append(f"[as{i}]{at},asetpts=PTS-STARTPTS{tempo}[ap{i}]")
            concat_in += f"[ap{i}]"
    seg.append(
        f"{concat_in}concat=n={n}:v=1:a={1 if has_audio else 0}[vout]" + ("[aout]" if has_audio else "")
    )
    return ";".join(seg)


def speed_ramp(
    src: Path | str,
    dst: Path | str,
    start: float,
    end: float,
    factor: float,
    timeout: float | None = DEFAULT_TIMEOUT_S,
) -> Path:
    """Speed up (factor > 1) or slow down (factor < 1) one section of a clip."""
    src_p, dst_p = checked_input(src), checked_output(dst)
    info = probe_clip(src_p)
    graph = speed_ramp_graph(start, end, factor, info.duration, info.has_audio)
    args = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_p)]
    args += ["-filter_complex", graph, "-map", "[vout]"]
    if info.has_audio:
        args += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-movflags", "+faststart", str(dst_p)]
    run_ffmpeg(args, timeout)
    return dst_p


PRESETS: dict[str, Callable[..., Effect]] = {
    "zoom_punch": zoom_punch,
    "glitch": glitch,
    "film_grain": film_grain,
    "vignette": vignette,
    "light_leak": light_leak,
    "kinetic_text": kinetic_text,
    "progress_bar": progress_bar,
    "end_card": end_card,
}
_BLOCKED_PARAMS = {"fontfile"}  # a path; callers outside Python get the font name option only
# Characters with meaning in an ffmpeg filtergraph. Values from the CLI or MCP never need them.
_FORBIDDEN_CHARS = frozenset("[]';\\")


def _coerce_param(effect: str, key: str, value: object, annotation: object) -> object:
    """Convert ``value`` to the parameter's annotated type, refusing anything else.

    int and float parameters never accept text, so nothing a caller types can reach the
    filtergraph as raw text except through the escaped, file-based text options.
    """
    text = str(annotation)
    if value is None:
        if "None" in text:
            return None
        raise VfxError(f"{effect}: {key} needs a value")
    if isinstance(value, bool):
        if text.startswith("bool") or text == "<class 'bool'>":
            return value
        raise VfxError(f"{effect}: {key} must not be true/false")
    if annotation is int or text in {"int", "<class 'int'>"}:
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        raise VfxError(f"{effect}: {key} must be a whole number, not {str(value)[:30]!r}")
    if annotation is float or text in {"float", "<class 'float'>"}:
        if isinstance(value, (int, float)):
            out = float(value)
            if out != out or out in (float("inf"), float("-inf")):
                raise VfxError(f"{effect}: {key} must be a finite number")
            return out
        raise VfxError(f"{effect}: {key} must be a number, not {str(value)[:30]!r}")
    if "Sequence" in text or "list" in text:
        items = [c for c in value.split("|") if c] if isinstance(value, str) else value
        if not isinstance(items, (list, tuple)) or not all(isinstance(c, str) for c in items):
            raise VfxError(f"{effect}: {key} must be a list of text values separated by |")
        for c in items:
            _check_text(effect, key, c)
        return list(items)
    if "str" in text:
        if not isinstance(value, str):
            raise VfxError(f"{effect}: {key} must be text")
        return value
    raise VfxError(f"{effect}: {key} cannot be set here")


def _check_text(effect: str, key: str, value: str) -> None:
    if any(c in _FORBIDDEN_CHARS for c in value):
        raise VfxError(f"{effect}: {key} must not contain any of [ ] ' ; \\")


def make_effect(name: str, **params: object) -> Effect:
    """Build a preset by name from plain values (for the CLI and MCP server).

    Unknown parameters are refused, and every value is converted to and checked against
    the parameter's annotated type. ``fontfile`` is not accepted here; use ``font``.
    """
    import inspect
    import typing

    factory = PRESETS.get(name)
    if factory is None:
        raise VfxError(f"Unknown effect {name!r}; choose from {', '.join(sorted(PRESETS))}")
    allowed = set(inspect.signature(factory).parameters) - _BLOCKED_PARAMS
    unknown = set(params) - allowed
    if unknown:
        bad, ok = ", ".join(sorted(unknown)), ", ".join(sorted(allowed))
        raise VfxError(f"{name} does not take {bad}; it takes {ok}")
    hints = typing.get_type_hints(factory)
    clean = {key: _coerce_param(name, key, value, hints.get(key, str)) for key, value in params.items()}
    try:
        return factory(**clean)
    except TypeError as exc:
        raise VfxError(f"Bad options for {name}: {exc}") from exc


def _split_options(rest: str) -> list[str]:
    """Split ``a=1,text="Hi, there",b=2`` on commas outside double quotes; ``\\,`` is a literal comma.

    Surrounding double quotes are removed from values.
    """
    parts: list[str] = []
    buf: list[str] = []
    quoted = False
    i = 0
    while i < len(rest):
        ch = rest[i]
        if ch == "\\" and i + 1 < len(rest) and rest[i + 1] == ",":
            buf.append(",")
            i += 2
            continue
        if ch == '"':
            quoted = not quoted
        elif ch == "," and not quoted:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
        i += 1
    if quoted:
        raise VfxError("An effect option has an opening double quote without a closing one.")
    parts.append("".join(buf))
    return parts


def parse_effect_spec(spec: str) -> Effect:
    """Parse ``name`` or ``name:key=value,key=value`` (numbers are converted) into an Effect.

    Values containing filtergraph syntax (``[ ] ' ; \\``) are refused outright.
    """
    name, _, rest = spec.partition(":")
    params: dict[str, object] = {}
    for part in filter(None, (p.strip() for p in _split_options(rest))):
        key, sep, value = part.partition("=")
        if not sep:
            raise VfxError(f"Effect option {part!r} must look like key=value")
        _check_text(name.strip(), key.strip(), value)
        params[key.strip()] = _coerce(value.strip())
    return make_effect(name.strip(), **params)
def _coerce(value: str) -> object:
    for cast in (int, float):
        try:
            return cast(value)
        except ValueError:
            continue
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if value.lower() == "none":
        return None
    return value
