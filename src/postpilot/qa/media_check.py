"""Media QA: checks on the actual video and image files before a person approves a post.

Everything runs locally with ffmpeg, ffprobe and Pillow; nothing is uploaded.

Video
    * Integrated loudness (EBU R128, ffmpeg ``ebur128``). Social platforms normalise to
      about -14 LUFS, so anything outside -14 +/- 2 LUFS is flagged; a true peak above
      -1 dBTP risks clipping after the platform's encode.
    * Black frames (``blackdetect``) and frozen frames (``freezedetect``): a black opening
      kills the hook, long black or frozen stretches look like a broken export.
    * Audio and video stream lengths that differ (a sign of a broken edit or export).
    * Resolution and aspect against the platform (for example 9:16 for Reels).
    * YouTube "HD only": uploads under 1080p, or far under YouTube's recommended upload
      bitrate, are warnings. Set ``hd_only = true`` in config.toml to make them blocking.

Image
    * Dimensions and aspect against the platform, file size, and the WCAG contrast of
      overlaid text when the draft says which colours it uses (``extra.text_color`` and
      ``extra.background_color``).

Duplicates
    A perceptual hash (dHash, 64 bits, via Pillow) of the image or of five keyframes of the
    video is compared with every file already published to the same platform, recorded in
    ``queue.db``. Platforms demote "unoriginal" reposts, so a near duplicate is a warning
    and an exact repost of the same file is blocking (a person can still approve it with an
    override reason, which is audited).
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from postpilot import _ffmpeg
from postpilot.errors import PostPilotError
from postpilot.models import Platform, PostDraft
from postpilot.qa.checklist import QAIssue

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
LOUDNESS_TARGET = -14.0
LOUDNESS_TOLERANCE = 2.0
TRUE_PEAK_MAX = -1.0
BLACK_OPENING_S = 0.5
BLACK_GAP_S = 2.0
FREEZE_S = 2.0
AV_WARN_S = 0.5
AV_BLOCK_S = 5.0
NEAR_DUPLICATE_BITS = 10  # of 64; dHash distance at or below this is a near duplicate
KEYFRAME_POINTS = (0.1, 0.3, 0.5, 0.7, 0.9)
DEFAULT_TIMEOUT_S = 900.0

# YouTube's recommended SDR upload bitrates (Mbps) at 24-30 fps; high frame rates need 1.5x.
YOUTUBE_BITRATE_MBPS = {2160: 35.0, 1440: 16.0, 1080: 8.0}
BITRATE_FLOOR_SHARE = 0.5  # flag only when far under the recommendation

# (min aspect, max aspect, ideal label) for videos per platform; aspect = width / height.
VIDEO_ASPECT: dict[Platform, tuple[float, float, str]] = {
    Platform.INSTAGRAM: (0.5, 0.57, "9:16 (1080x1920) for Reels"),
    Platform.LINKEDIN: (1 / 2.4, 2.4, "between 1:2.4 and 2.4:1"),
    Platform.X: (1 / 3, 3.0, "between 1:3 and 3:1"),
    Platform.FACEBOOK: (0.5, 1.91, "between 9:16 and 16:9"),
}
# (min aspect, max aspect, min short side px, max bytes) for images per platform.
IMAGE_RULES: dict[Platform, tuple[float, float, int, int]] = {
    Platform.INSTAGRAM: (0.8, 1.91, 320, 8 * 1024**2),
    Platform.FACEBOOK: (0.5, 1.91, 200, 10 * 1024**2),
    Platform.LINKEDIN: (1 / 2.4, 2.4, 200, 8 * 1024**2),
    Platform.X: (1 / 3, 3.0, 200, 5 * 1024**2),
    Platform.YOUTUBE: (1.7, 1.8, 640, 2 * 1024**2),  # custom thumbnail: 16:9, 2 MB, 640 px wide+
}

_EBUR_I = re.compile(r"Integrated loudness:\s*\n\s*I:\s*(-?[\d.]+|-inf)\s*LUFS", re.S)
_EBUR_PEAK = re.compile(r"True peak:\s*\n\s*Peak:\s*(-?[\d.]+|-inf)\s*dBFS", re.S)
_BLACK = re.compile(r"black_start:\s*(-?[\d.]+)\s+black_end:\s*(-?[\d.]+)\s+black_duration:\s*([\d.]+)")
_FREEZE_START = re.compile(r"freeze_start:\s*(-?[\d.]+)")
_FREEZE_DUR = re.compile(r"freeze_duration:\s*([\d.]+)")


class MediaQAError(PostPilotError, RuntimeError):
    """Raised when a file cannot be analysed at all."""


@dataclass
class VideoAnalysis:
    width: int = 0
    height: int = 0
    fps: float = 0.0
    duration_s: float = 0.0
    video_duration_s: float | None = None
    audio_duration_s: float | None = None
    bitrate_kbps: int | None = None
    has_audio: bool = False
    loudness_lufs: float | None = None
    true_peak_dbtp: float | None = None
    black: list[tuple[float, float]] = field(default_factory=list)  # (start, duration)
    freezes: list[tuple[float, float]] = field(default_factory=list)  # (start, duration)

    @property
    def short_side(self) -> int:
        return min(self.width, self.height)


def _tool(name: str) -> str:
    return _ffmpeg.bin(name, MediaQAError)


def _num(value: str | None) -> float | None:
    if value is None or value == "-inf":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def parse_filter_log(log: str) -> dict[str, Any]:
    """Loudness, true peak, black and frozen segments from ffmpeg's stderr."""
    out: dict[str, Any] = {"loudness": None, "peak": None, "black": [], "freezes": []}
    if m := _EBUR_I.search(log):
        out["loudness"] = _num(m.group(1))
    if m := _EBUR_PEAK.search(log):
        out["peak"] = _num(m.group(1))
    out["black"] = [(float(a), float(d)) for a, _b, d in _BLACK.findall(log)]
    starts = [float(s) for s in _FREEZE_START.findall(log)]
    durations = [float(d) for d in _FREEZE_DUR.findall(log)]
    out["freezes"] = list(zip(starts, durations, strict=False))
    return out


def _stream_duration(stream: dict[str, Any]) -> float | None:
    raw = stream.get("duration")
    if raw in (None, "N/A"):
        tags = stream.get("tags") or {}
        raw = tags.get("DURATION")
        if raw and ":" in str(raw):
            h, m, s = str(raw).split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    try:
        return float(raw) if raw is not None else None
    except ValueError:
        return None


def analyse_video(path: Path, timeout: float | None = DEFAULT_TIMEOUT_S) -> VideoAnalysis:
    """Probe and analyse one video in a single ffmpeg decode pass."""
    from postpilot.media.probe import parse_probe, probe_raw

    try:
        data = probe_raw(path)
        info = parse_probe(data, path)
    except Exception as exc:  # noqa: BLE001 - any probe failure means "cannot analyse"
        raise MediaQAError(f"Could not read {path.name}: {exc}") from None
    streams = data.get("streams", []) or []
    video: dict[str, Any] = next((s for s in streams if s.get("codec_type") == "video"), {}) or {}
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    result = VideoAnalysis(
        width=info.width,
        height=info.height,
        fps=info.fps,
        duration_s=info.duration_s,
        video_duration_s=_stream_duration(video),
        audio_duration_s=_stream_duration(audio) if audio else None,
        bitrate_kbps=info.bitrate_kbps,
        has_audio=audio is not None,
    )
    cmd = [_tool("ffmpeg"), "-hide_banner", "-nostats", "-i", f"file:{path}"]
    cmd += ["-map", "0:v:0", "-vf", "blackdetect=d=0.2:pix_th=0.10,freezedetect=n=-60dB:d=1"]
    if audio is not None:
        cmd += ["-map", "0:a:0", "-af", "ebur128=peak=true"]
    cmd += ["-f", "null", "-"]
    try:
        res = _ffmpeg.run(cmd, timeout, check=False, error=MediaQAError)
    except MediaQAError:
        raise MediaQAError(f"Analysis of {path.name} timed out") from None
    log = res.stderr
    if res.returncode != 0:
        raise MediaQAError(f"ffmpeg could not analyse {path.name}: {log.strip()[-200:]}")
    parsed = parse_filter_log(log)
    result.loudness_lufs = parsed["loudness"]
    result.true_peak_dbtp = parsed["peak"]
    result.black = parsed["black"]
    result.freezes = parsed["freezes"]
    return result


# ---------------------------------------------------------------- video checks


def _issue(level: str, message: str, check: str = "media") -> QAIssue:
    return QAIssue(check=check, level=level, message=message)  # type: ignore[arg-type]


def video_issues(a: VideoAnalysis, platform: Platform, hd_only: bool = False) -> list[QAIssue]:
    """Turn a video analysis into QA issues for ``platform``."""
    out: list[QAIssue] = []
    if not a.has_audio:
        out.append(_issue("warn", "The video has no audio track."))
    elif a.loudness_lufs is None:
        out.append(_issue("warn", "The audio is silent (no measurable loudness)."))
    else:
        diff = a.loudness_lufs - LOUDNESS_TARGET
        if abs(diff) > LOUDNESS_TOLERANCE:
            way = "louder" if diff > 0 else "quieter"
            out.append(
                _issue(
                    "warn",
                    f"Loudness is {a.loudness_lufs:.1f} LUFS, {abs(diff):.1f} LU {way} than the "
                    f"{LOUDNESS_TARGET:.0f} LUFS social target (+/-{LOUDNESS_TOLERANCE:.0f}). "
                    "Normalise it (loudnorm I=-14).",
                )
            )
        if a.true_peak_dbtp is not None and a.true_peak_dbtp > TRUE_PEAK_MAX:
            out.append(
                _issue(
                    "warn",
                    f"True peak is {a.true_peak_dbtp:.1f} dBTP; keep it under {TRUE_PEAK_MAX:.0f} dBTP "
                    "to avoid clipping after the platform's encode.",
                )
            )
    total = a.duration_s or 0.0
    black_total = sum(d for _s, d in a.black)
    if total and black_total >= 0.95 * total:
        out.append(_issue("block", "The video is black from start to end."))
    else:
        for start, dur in a.black:
            if start <= 0.05 and dur >= BLACK_OPENING_S:
                out.append(
                    _issue("warn", f"The video opens on {dur:.1f} s of black; the first second is the hook.")
                )
            elif dur >= BLACK_GAP_S and (not total or start + dur < total - 0.05):
                out.append(_issue("warn", f"{dur:.1f} s of black frames at {start:.1f} s."))
    freeze_total = sum(d for _s, d in a.freezes)
    if total and freeze_total >= 0.9 * total and total > FREEZE_S:
        out.append(_issue("warn", "The picture is frozen for almost the whole video (a still image?)."))
    else:
        for start, dur in a.freezes:
            if dur >= FREEZE_S:
                out.append(_issue("warn", f"The picture freezes for {dur:.1f} s at {start:.1f} s."))
    if a.video_duration_s is not None and a.audio_duration_s is not None:
        gap = abs(a.video_duration_s - a.audio_duration_s)
        if gap > AV_BLOCK_S:
            out.append(
                _issue(
                    "block",
                    f"Audio and video lengths differ by {gap:.1f} s "
                    f"(video {a.video_duration_s:.1f} s, audio {a.audio_duration_s:.1f} s); re-export it.",
                )
            )
        elif gap > AV_WARN_S:
            out.append(
                _issue(
                    "warn",
                    f"Audio and video lengths differ by {gap:.1f} s; check the end of the edit for sync.",
                )
            )
    out += _video_shape(a, platform)
    if platform is Platform.YOUTUBE:
        out += _youtube_hd(a, hd_only)
    return out


def _video_shape(a: VideoAnalysis, platform: Platform) -> list[QAIssue]:
    if not a.width or not a.height:
        return []
    aspect = a.width / a.height
    out: list[QAIssue] = []
    rule = VIDEO_ASPECT.get(platform)
    if rule and not (rule[0] <= aspect <= rule[1]):
        out.append(_issue("warn", f"{a.width}x{a.height} is not {rule[2]} for {platform.value}."))
    if a.short_side < 720:
        out.append(
            _issue("warn", f"{a.width}x{a.height} is under 720p; it will look soft on {platform.value}.")
        )
    return out


def _youtube_hd(a: VideoAnalysis, hd_only: bool) -> list[QAIssue]:
    level = "block" if hd_only else "warn"
    note = " (hd_only is on in config.toml)" if hd_only else ""
    out: list[QAIssue] = []
    if a.short_side and a.short_side < 1080:
        out.append(
            _issue(
                level,
                f"{a.width}x{a.height} is under 1080p; YouTube gives 1080p and higher uploads a better "
                f"encode{note}.",
            )
        )
    tier = next((h for h in sorted(YOUTUBE_BITRATE_MBPS, reverse=True) if a.short_side >= h), None)
    if tier and a.bitrate_kbps:
        rec = YOUTUBE_BITRATE_MBPS[tier] * (1.5 if a.fps > 30.5 else 1.0)
        floor = rec * BITRATE_FLOOR_SHARE
        if a.bitrate_kbps / 1000 < floor:
            out.append(
                _issue(
                    level,
                    f"Bitrate is {a.bitrate_kbps / 1000:.1f} Mbps; YouTube recommends about {rec:.0f} Mbps "
                    f"for {tier}p uploads at this frame rate{note}.",
                )
            )
    return out


# ---------------------------------------------------------------- image checks


def image_issues(
    path: Path,
    platform: Platform,
    text_color: str | None = None,
    background_color: str | None = None,
    large_text: bool = False,
) -> list[QAIssue]:
    """Dimensions, aspect, file size and text contrast for an image on ``platform``."""
    from PIL import Image

    out: list[QAIssue] = []
    try:
        with Image.open(path) as img:
            width, height = img.size
    except Exception as exc:  # noqa: BLE001 - unreadable image
        return [_issue("block", f"Could not open the image {path.name}: {exc}")]
    lo, hi, min_side, max_bytes = IMAGE_RULES.get(platform, (0.0, 100.0, 1, 1 << 40))
    aspect = width / height if height else 0.0
    if not (lo - 0.01 <= aspect <= hi + 0.01):
        out.append(
            _issue(
                "warn",
                f"{width}x{height} (aspect {aspect:.2f}) is outside {lo:.2f}..{hi:.2f} for {platform.value}.",
            )
        )
    if min(width, height) < min_side:
        out.append(
            _issue("block", f"{width}x{height} is too small for {platform.value} (min {min_side} px).")
        )
    size = path.stat().st_size
    if size > max_bytes:
        mb, limit = size / 1024**2, max_bytes // 1024**2
        out.append(_issue("block", f"Image is {mb:.1f} MB; {platform.value} allows {limit} MB."))
    if text_color and background_color:
        from postpilot.design.brand import contrast_ratio

        try:
            ratio = contrast_ratio(text_color, background_color)
        except ValueError:
            out.append(_issue("warn", "Text or background colour is not a valid hex colour."))
        else:
            need = 3.0 if large_text else 4.5
            if ratio < need:
                out.append(
                    _issue(
                        "warn",
                        f"Text contrast is {ratio:.2f}:1; WCAG AA needs {need}:1 for "
                        f"{'large' if large_text else 'body'} text.",
                    )
                )
    return out


# ---------------------------------------------------------------- perceptual hashes


def dhash(image: Any, size: int = 8) -> int:
    """64-bit difference hash: shrink to 9x8 greyscale and compare neighbouring pixels."""
    from PIL import Image

    img = image.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = img.tobytes()  # one byte per pixel in mode "L"
    bits = 0
    for row in range(size):
        for col in range(size):
            left = px[row * (size + 1) + col]
            right = px[row * (size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count() if hasattr(int, "bit_count") else bin(a ^ b).count("1")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def keyframe_hashes(path: Path, duration_s: float, timeout: float = 120.0) -> list[int]:
    """dHash of frames at 10/30/50/70/90 percent of the video."""
    from PIL import Image

    hashes: list[int] = []
    with tempfile.TemporaryDirectory(prefix="pp-frames-") as tmp:
        for i, point in enumerate(KEYFRAME_POINTS):
            at = max(0.0, duration_s * point) if duration_s else 0.0
            frame = Path(tmp) / f"f{i}.png"
            cmd = [_tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", f"file:{path}"]
            cmd += ["-frames:v", "1", "-vf", "scale=64:-2", str(frame)]
            try:
                _ffmpeg.run(cmd, timeout, check=False, error=MediaQAError)
            except MediaQAError:
                continue
            if frame.is_file():
                with Image.open(frame) as img:
                    hashes.append(dhash(img))
    return hashes


def media_hashes(path: Path, duration_s: float | None = None) -> tuple[str, list[int]]:
    """(sha256, perceptual hashes) for an image or a video."""
    from PIL import Image

    sha = file_sha256(path)
    if path.suffix.lower() in IMAGE_SUFFIXES:
        try:
            with Image.open(path) as img:
                return sha, [dhash(img)]
        except Exception:  # noqa: BLE001 - not an image after all
            return sha, []
    if duration_s is None:
        try:
            from postpilot.media.probe import parse_probe, probe_raw

            duration_s = parse_probe(probe_raw(path), path).duration_s
        except Exception:  # noqa: BLE001 - cannot read: no keyframes
            return sha, []
    return sha, keyframe_hashes(path, duration_s or 0.0)


_HASH_TABLE = """
CREATE TABLE IF NOT EXISTS media_hashes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER,
    platform TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    phashes TEXT NOT NULL,
    path_name TEXT NOT NULL,
    remote_id TEXT,
    published_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS media_hashes_platform ON media_hashes(platform);
"""


def _db() -> Any:
    from postpilot import queue

    return queue._connect()


def record_published(
    item_id: int | None,
    platform: Platform,
    path: Path,
    remote_id: str | None = None,
    duration_s: float | None = None,
) -> None:
    """Store the hashes of a file that went live, for future duplicate checks."""
    sha, phashes = media_hashes(path, duration_s)
    with _db() as conn:
        conn.executescript(_HASH_TABLE)
        conn.execute(
            "INSERT INTO media_hashes (item_id, platform, sha256, phashes, path_name, remote_id, "
            "published_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                item_id,
                Platform(platform).value,
                sha,
                json.dumps([f"{h:016x}" for h in phashes]),
                path.name[:200],
                remote_id,
                datetime.now(timezone.utc).isoformat(),
            ),
        )


def published_hashes(platform: Platform) -> list[dict[str, Any]]:
    with _db() as conn:
        conn.executescript(_HASH_TABLE)
        rows = conn.execute(
            "SELECT item_id, sha256, phashes, path_name, remote_id FROM media_hashes WHERE platform = ?",
            (Platform(platform).value,),
        ).fetchall()
    out = []
    for r in rows:
        rec = dict(r)
        rec["phashes"] = [int(h, 16) for h in json.loads(rec["phashes"] or "[]")]
        out.append(rec)
    return out


def _distance(new: list[int], old: list[int]) -> float | None:
    """Median, over the new frames, of the distance to the closest old frame."""
    if not new or not old:
        return None
    best = sorted(min(hamming(n, o) for o in old) for n in new)
    return float(best[len(best) // 2])


def duplicate_issues(
    path: Path, platform: Platform, duration_s: float | None = None, exclude_item: int | None = None
) -> list[QAIssue]:
    """Compare a file with everything already published to ``platform``."""
    sha, phashes = media_hashes(path, duration_s)
    out: list[QAIssue] = []
    for rec in published_hashes(platform):
        if exclude_item is not None and rec["item_id"] == exclude_item:
            continue
        ref = f"#{rec['item_id']}" if rec["item_id"] else rec["path_name"]
        if rec["sha256"] == sha:
            out.append(
                _issue(
                    "block",
                    f"This exact file was already published to {platform.value} ({ref}). Reposting the "
                    "same file can be demoted as unoriginal; approve with an override reason only if it "
                    "is intended.",
                    check="duplicate",
                )
            )
            return out
        dist = _distance(phashes, rec["phashes"])
        if dist is not None and dist <= NEAR_DUPLICATE_BITS:
            out.append(
                _issue(
                    "warn",
                    f"Looks like a near duplicate of media already published to {platform.value} ({ref}, "
                    f"hash distance {dist:.0f}/64). Change the edit, crop or opening so it reads as new.",
                    check="duplicate",
                )
            )
            return out
    return out


# ---------------------------------------------------------------- one call for a draft


def media_qa(
    draft: PostDraft, settings: Any = None, duplicates: bool = True, timeout: float | None = DEFAULT_TIMEOUT_S
) -> list[QAIssue]:
    """Every media check for a draft's media file and thumbnail. Never raises."""
    hd_only = bool(getattr(settings, "hd_only", False)) if settings is not None else False
    platform = Platform(draft.platform)
    extra = draft.extra or {}
    out: list[QAIssue] = []
    if draft.media_path is not None:
        path = Path(draft.media_path)
        suffix = path.suffix.lower()
        duration: float | None = None
        if not path.is_file():
            return [_issue("block", f"Media file not found: {path.name}")]
        if suffix in VIDEO_SUFFIXES:
            try:
                analysis = analyse_video(path, timeout)
            except MediaQAError as exc:
                out.append(_issue("warn", f"Video checks skipped: {exc}"))
            else:
                duration = analysis.duration_s
                out += video_issues(analysis, platform, hd_only)
        elif suffix in IMAGE_SUFFIXES:
            out += image_issues(
                path,
                platform,
                extra.get("text_color"),
                extra.get("background_color"),
                bool(extra.get("large_text")),
            )
        else:
            out.append(_issue("warn", f"No media checks for {suffix or 'files without an extension'}."))
        if duplicates and draft.item_type != "reply":
            try:
                out += duplicate_issues(path, platform, duration)
            except Exception as exc:  # noqa: BLE001 - a hash failure must not stop QA
                out.append(_issue("warn", f"Duplicate check skipped: {exc}", check="duplicate"))
    if draft.thumbnail_path is not None and platform is Platform.YOUTUBE:
        thumb = Path(draft.thumbnail_path)
        if thumb.is_file():
            found = image_issues(
                thumb,
                Platform.YOUTUBE,
                extra.get("thumbnail_text_color"),
                extra.get("thumbnail_background_color"),
                True,
            )
            out += [QAIssue(check="media", level=i.level, message=f"Thumbnail: {i.message}") for i in found]
    return out


def check_file(
    path: Path | str,
    platform: Platform | str,
    hd_only: bool | None = None,
    text_color: str | None = None,
    background_color: str | None = None,
) -> dict[str, Any]:
    """Run media QA on one file (inside an allowed folder) without a queued draft."""
    from postpilot.config import assert_allowed, get_settings

    settings = get_settings()
    real = assert_allowed(path, settings)
    extra: dict[str, Any] = {}
    if text_color and background_color:
        extra = {"text_color": text_color, "background_color": background_color}
    draft = PostDraft(platform=Platform(platform), media_path=real, extra=extra)
    cfg = settings.model_copy(update={"hd_only": hd_only}) if hd_only is not None else settings
    issues = media_qa(draft, cfg)
    return {
        "path": str(real),
        "platform": Platform(platform).value,
        "ok": not any(i.level == "block" for i in issues),
        "issues": [i.model_dump() for i in issues],
    }
