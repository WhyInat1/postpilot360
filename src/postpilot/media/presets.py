"""Per-platform output targets for transcoding and pre-upload checks.

Figures follow each platform's published upload specs at the time of writing; platforms change
them, so treat these as defaults and override where needed.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from postpilot.models import MediaInfo, Platform

Fit = Literal["keep", "exact", "within"]

GB = 1024**3
MB = 1024**2


@dataclass(frozen=True)
class Preset:
    name: str
    platform: Platform
    fit: Fit
    width: int | None = None
    height: int | None = None
    crf: int = 20
    max_bitrate_kbps: int | None = None
    audio_bitrate_kbps: int = 192
    audio_rate: int = 48000
    fps_max: float | None = 60.0
    min_duration_s: float | None = None
    max_duration_s: float | None = None
    max_size_bytes: int | None = None
    loudnorm: bool = True
    upscale: bool = False
    description: str = ""

    @property
    def aspect(self) -> float | None:
        if self.width and self.height:
            return self.width / self.height
        return None

    def with_options(self, **changes: object) -> Preset:
        return replace(self, **changes)  # type: ignore[arg-type]


PRESETS: dict[str, Preset] = {
    p.name: p
    for p in (
        Preset(
            "youtube_master",
            Platform.YOUTUBE,
            "keep",
            crf=17,
            audio_bitrate_kbps=384,
            fps_max=None,
            max_duration_s=12 * 3600,
            max_size_bytes=256 * GB,
            loudnorm=False,
            description="YouTube upload master at source resolution, high quality H.264 (CRF 17).",
        ),
        Preset(
            "youtube_4k",
            Platform.YOUTUBE,
            "within",
            3840,
            2160,
            crf=17,
            audio_bitrate_kbps=384,
            fps_max=None,
            max_duration_s=12 * 3600,
            max_size_bytes=256 * GB,
            loudnorm=False,
            upscale=True,
            description="Lanczos upscale to 2160p so YouTube serves its higher-bitrate 4K encode.",
        ),
        Preset(
            "youtube_short",
            Platform.YOUTUBE,
            "exact",
            1080,
            1920,
            crf=18,
            max_duration_s=180,
            max_size_bytes=256 * GB,
            description="YouTube Shorts 9:16, up to 3 minutes.",
        ),
        Preset(
            "instagram_reel",
            Platform.INSTAGRAM,
            "exact",
            1080,
            1920,
            crf=20,
            max_bitrate_kbps=24000,
            audio_bitrate_kbps=128,
            min_duration_s=3,
            max_duration_s=15 * 60,
            max_size_bytes=300 * MB,
            description="Instagram Reel 9:16 within the Graph API limits (3 s to 15 min, 300 MB).",
        ),
        Preset(
            "vertical",
            Platform.INSTAGRAM,
            "exact",
            1080,
            1920,
            crf=20,
            max_bitrate_kbps=24000,
            audio_bitrate_kbps=128,
            description="Generic 9:16 1080x1920 for Reels, Shorts and Stories.",
        ),
        Preset(
            "square",
            Platform.INSTAGRAM,
            "exact",
            1080,
            1080,
            crf=20,
            max_bitrate_kbps=20000,
            audio_bitrate_kbps=128,
            description="1:1 1080x1080 for feeds.",
        ),
        Preset(
            "facebook_feed",
            Platform.FACEBOOK,
            "within",
            1920,
            1080,
            crf=20,
            max_bitrate_kbps=16000,
            max_duration_s=240 * 60,
            max_size_bytes=10 * GB,
            description="Facebook Page video up to 1080p on the long side (240 min, 10 GB).",
        ),
        Preset(
            "linkedin_video",
            Platform.LINKEDIN,
            "within",
            1920,
            1080,
            crf=21,
            max_bitrate_kbps=10000,
            min_duration_s=3,
            max_duration_s=30 * 60,
            max_size_bytes=500 * MB,
            description="LinkedIn video up to 1080p (3 s to 30 min, 500 MB).",
        ),
        Preset(
            "x_video",
            Platform.X,
            "within",
            1280,
            720,
            crf=22,
            max_bitrate_kbps=6000,
            audio_bitrate_kbps=128,
            fps_max=60.0,
            min_duration_s=0.5,
            max_duration_s=140,
            max_size_bytes=512 * MB,
            description="X video at 720p (up to 2 min 20 s, 512 MB).",
        ),
    )
}

PLATFORM_DEFAULTS: dict[Platform, str] = {
    Platform.YOUTUBE: "youtube_master",
    Platform.INSTAGRAM: "instagram_reel",
    Platform.FACEBOOK: "facebook_feed",
    Platform.LINKEDIN: "linkedin_video",
    Platform.X: "x_video",
}


def fit_box(preset: Preset, src_width: int, src_height: int) -> tuple[int, int]:
    """Target box for 'within' presets, turned to match the source orientation."""
    long_side = max(preset.width or 0, preset.height or 0)
    short_side = min(preset.width or 0, preset.height or 0)
    return (short_side, long_side) if src_height > src_width else (long_side, short_side)


def within_size(preset: Preset, src_width: int, src_height: int) -> tuple[int, int]:
    """Size for a 'within' preset: fit the box, keep aspect, even sides, upscale only if allowed."""
    box_w, box_h = fit_box(preset, src_width, src_height)
    factor = min(box_w / src_width, box_h / src_height)
    if factor >= 1 and not preset.upscale:
        factor = 1.0
    w = max(2, int(round(src_width * factor / 2)) * 2)
    h = max(2, int(round(src_height * factor / 2)) * 2)
    return w, h


def get_preset(name: str | Preset) -> Preset:
    if isinstance(name, Preset):
        return name
    try:
        return PRESETS[name]
    except KeyError:
        raise KeyError(f"unknown preset {name!r}; choose from {', '.join(sorted(PRESETS))}") from None


def presets_for(platform: Platform | str) -> list[Preset]:
    platform = Platform(platform)
    return [p for p in PRESETS.values() if p.platform == platform]


def check_media(media: MediaInfo, preset: Preset | str) -> list[str]:
    """Problems that would stop this file being used as-is for the preset (empty = fine)."""
    preset = get_preset(preset)
    issues: list[str] = []
    if preset.max_size_bytes and media.size_bytes > preset.max_size_bytes:
        issues.append(f"file is {media.size_bytes / MB:.0f} MB; limit is {preset.max_size_bytes / MB:.0f} MB")
    if preset.max_duration_s and media.duration_s > preset.max_duration_s:
        issues.append(f"video is {media.duration_s:.1f} s; limit is {preset.max_duration_s:.0f} s")
    if preset.min_duration_s and media.duration_s < preset.min_duration_s:
        issues.append(f"video is {media.duration_s:.1f} s; minimum is {preset.min_duration_s:.0f} s")
    if preset.fit == "exact" and (media.width, media.height) != (preset.width, preset.height):
        issues.append(f"frame is {media.width}x{media.height}; target is {preset.width}x{preset.height}")
    if preset.fit == "within" and preset.width and preset.height:
        box_w, box_h = fit_box(preset, media.width, media.height)
        if media.width > box_w or media.height > box_h:
            issues.append(f"frame {media.width}x{media.height} is larger than {box_w}x{box_h}")
    if preset.fps_max and media.fps > preset.fps_max + 0.01:
        issues.append(f"frame rate {media.fps:g} is above {preset.fps_max:g}")
    if media.video_codec not in ("h264", "hevc"):
        issues.append(f"video codec {media.video_codec} should be H.264")
    if media.audio_codec not in (None, "aac"):
        issues.append(f"audio codec {media.audio_codec} should be AAC")
    return issues
