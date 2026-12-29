"""Build platform-specific PostDrafts from a TopicIdea or a video file plus notes.

Works with plain templates. When an Anthropic client is available (the `ai` extra and a key in
the keychain, or a client passed in), the model writes the copy and the same cleaner and limits
are applied to its output.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from postpilot.content import cleaner, hashtags, llm, prompts
from postpilot.models import MediaInfo, Platform, PostDraft, TopicIdea

DEFAULT_PLATFORMS: tuple[Platform, ...] = tuple(Platform)
FOOTER_PLATFORMS = frozenset({Platform.YOUTUBE, Platform.FACEBOOK, Platform.LINKEDIN, Platform.INSTAGRAM})
SHORTS_MAX_S = 180.0


def _setting(name: str, default: Any = None) -> Any:
    try:
        from postpilot.config import get_settings
    except ImportError:
        return default
    value = getattr(get_settings(), name, None)
    return default if value is None else value


def _keywords(value: str | Sequence[str] | None) -> list[str]:
    if not value:
        return []
    parts = re.split(r"[,;\n]", value) if isinstance(value, str) else list(value)
    return [" ".join(str(p).split()) for p in parts if str(p).strip()]


def _sentence(text: str) -> str:
    text = " ".join(text.split())
    if text and text[-1] not in ".!?":
        text += "."
    return text


def _is_short(video: MediaInfo | None) -> bool:
    return bool(video and video.is_vertical and 0 < video.duration_s <= SHORTS_MAX_S)


def _video_facts(video: MediaInfo | None) -> str:
    if video is None:
        return "none"
    shape = "vertical" if video.is_vertical else "horizontal"
    return f"{video.width}x{video.height} {shape}, {video.duration_s:.0f} seconds"


def _template_copy(platform: Platform, idea: TopicIdea, notes: str, niche: list[str]) -> dict[str, str]:
    topic = " ".join(idea.topic.split())
    angle = _sentence(idea.angle)
    why_now = _sentence(idea.why_now)
    notes = notes.strip()
    hook = _sentence(topic)
    fields = {
        "topic": topic,
        "angle": angle,
        "why_now": why_now,
        "notes": notes,
        "hook": hook,
        "cta": prompts.CTA.format(niche=niche[0] if niche else "ideas like this"),
        "question": prompts.QUESTION,
    }
    if platform == Platform.X:
        fields["hook"] = f"{topic}: {angle}" if angle else hook
    template = prompts.TEMPLATES[platform.value]
    return {key: value.format(**fields) for key, value in template.items()}


def _llm_copy(
    client: Any,
    platforms: Sequence[Platform],
    idea: TopicIdea,
    notes: str,
    brand: str,
    keywords: list[str],
    video: MediaInfo | None,
) -> dict[Platform, dict[str, Any]]:
    reply = llm.complete(
        client,
        prompts.WRITER_SYSTEM.format(platforms=", ".join(p.value for p in platforms)),
        prompts.WRITER_USER.format(
            topic=idea.topic,
            angle=idea.angle,
            why_now=idea.why_now or "n/a",
            notes=notes or "none",
            brand=brand or "n/a",
            keywords=", ".join(keywords) or "none",
            video_facts=_video_facts(video),
        ),
        max_tokens=3000,
    )
    data = llm.parse_json(reply)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object keyed by platform")
    out: dict[Platform, dict[str, Any]] = {}
    for platform in platforms:
        entry = data.get(platform.value)
        if isinstance(entry, dict) and entry.get("text"):
            out[platform] = entry
    return out


def _build_draft(
    platform: Platform,
    copy: dict[str, Any],
    *,
    idea: TopicIdea,
    keywords: list[str],
    footer: str,
    media_path: Path | None,
    video: MediaInfo | None,
    draft_options: dict[str, Any],
) -> PostDraft:
    raw_text = str(copy.get("text", ""))
    body = hashtags.remove(raw_text)
    body = cleaner.clean_text(body, max_emojis=2 if platform in (Platform.LINKEDIN, Platform.YOUTUBE) else 3)
    topic_words = [idea.topic] if len(idea.topic.split()) <= 3 else []
    suggested = [str(h) for h in copy.get("hashtags", []) or []] + hashtags.extract(raw_text)
    shorts = platform == Platform.YOUTUBE and _is_short(video)
    tag_line = hashtags.hashtags_for(platform, suggested, keywords, topic_words, ["Shorts"] if shorts else [])
    limits = cleaner.LIMITS[platform]
    text = cleaner.compose(
        body,
        footer=footer if platform in FOOTER_PLATFORMS else "",
        tags=tag_line,
        limit=limits["text"],
        measure=cleaner.length_fn(platform),
    )
    title = ""
    tags: list[str] = []
    if platform == Platform.YOUTUBE:
        title = cleaner.clean_text(str(copy.get("title") or idea.topic), max_emojis=0).replace("\n", " ")
        if shorts and "#shorts" not in title.lower() and len(title) <= limits["title"] - 8:
            title = f"{title} #Shorts"
        tags = cleaner.fit_youtube_tags(
            [str(t) for t in copy.get("tags", []) or []] + keywords + topic_words, limits["tags_total"]
        )
    draft = PostDraft(
        platform=platform, media_path=media_path, title=title, text=text, tags=tags, **draft_options
    )
    return cleaner.enforce_limits(draft)


def drafts_from_idea(
    idea: TopicIdea,
    platforms: Sequence[Platform | str] | None = None,
    *,
    notes: str = "",
    media_path: Path | str | None = None,
    video: MediaInfo | None = None,
    keywords: str | Sequence[str] | None = None,
    brand: str = "",
    footer: str | None = None,
    client: Any = None,
    use_llm: bool | None = None,
    **draft_options: Any,
) -> dict[Platform, PostDraft]:
    """Return one cleaned, limit-checked draft per platform.

    keywords defaults to the configured niche; footer defaults to the configured contact block.
    Extra keyword arguments (privacy, schedule_at, contains_synthetic_media, ...) go to every PostDraft.
    """
    targets = [Platform(p) for p in (platforms or DEFAULT_PLATFORMS)]
    kw = _keywords(keywords if keywords is not None else _setting("niche", ""))
    footer_text = footer if footer is not None else str(_setting("contact_footer", "") or "")
    path = Path(media_path) if media_path is not None else (video.path if video else None)

    llm_copy: dict[Platform, dict[str, Any]] = {}
    resolved = llm.resolve_client(client, use_llm)
    if resolved is not None:
        try:
            llm_copy = _llm_copy(resolved, targets, idea, notes, brand, kw, video)
        except Exception:
            if use_llm:
                raise
            llm_copy = {}

    drafts: dict[Platform, PostDraft] = {}
    for platform in targets:
        copy = llm_copy.get(platform) or _template_copy(platform, idea, notes, kw)
        drafts[platform] = _build_draft(
            platform,
            copy,
            idea=idea,
            keywords=kw,
            footer=footer_text,
            media_path=path,
            video=video,
            draft_options=draft_options,
        )
    return drafts


def _title_from_path(path: Path) -> str:
    stem = re.sub(r"[_\-.]+", " ", path.stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem[:1].upper() + stem[1:] if stem else "New video"


def drafts_from_video(
    video_path: Path | str,
    notes: str = "",
    platforms: Sequence[Platform | str] | None = None,
    *,
    title: str | None = None,
    allowed_dirs: Sequence[Path | str] | None = None,
    video: MediaInfo | None = None,
    **kwargs: Any,
) -> dict[Platform, PostDraft]:
    """Drafts for a video file. The first line of notes (or the file name) becomes the topic.

    The file is probed (inside the allowed media directories) so vertical clips up to 3 minutes
    get YouTube Shorts treatment.
    """
    if video is None:
        from postpilot.media.probe import probe

        video = probe(video_path, allowed_dirs=allowed_dirs)
    lines = [ln.strip() for ln in notes.strip().splitlines() if ln.strip()]
    topic = title or (lines[0] if lines else _title_from_path(Path(video.path)))
    rest = lines[1:] if not title and lines else lines
    angle = rest[0] if rest else ""
    extra_notes = "\n".join(rest[1:])
    idea = TopicIdea(topic=topic, angle=angle, why_now="", formats=[])
    return drafts_from_idea(idea, platforms, notes=extra_notes, video=video, media_path=video.path, **kwargs)
