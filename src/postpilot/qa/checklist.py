"""One call that runs every automated check a draft must pass before a person approves it.

``qa_check(draft)`` runs, in order:

1. ``ai_tells``        banned AI-sounding phrases from the content cleaner
2. ``platform_limits`` length, title, tag and hashtag limits for the platform
   ``platform_rules``  the platform connector's own ``validate()``, so nothing passes QA that
                       publishing would refuse (empty X text, < or > in a YouTube title, ...)
3. ``disclosure``      AI disclosure (YouTube flag, Meta label step, caption note) and ASCI labels
4. ``rights``          every ``rights_ids`` entry exists, is current and covers the platform
5. ``brand_voice``     banned words, competitor names, confidential terms, full brand name
6. ``links``           only http:// and https:// links (and none at all in replies a model drafted)
7. ``hidden_chars``    no control characters, bidi overrides or hidden zero-width characters
8. ``media``           for drafts with media: loudness, black and frozen frames, A/V length,
                       resolution and aspect, YouTube HD floor, image size and text contrast
                       (``postpilot.qa.media_check``)
9. ``duplicate``       perceptual-hash match against media already published to the platform

Issues are ``block`` (approval refuses unless a person overrides with a reason, which is
written to the audit log) or ``warn`` (shown, never blocking). The checks read text, the
local rights ledger, the local media files (ffmpeg, Pillow) and the queue database; they
make no network calls. Set ``media_qa = false`` in config.toml to skip checks 8 and 9.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from postpilot.models import Platform, PostDraft

Level = Literal["block", "warn"]
CHECKS = (
    "ai_tells",
    "platform_limits",
    "platform_rules",
    "disclosure",
    "rights",
    "brand_voice",
    "links",
    "hidden_chars",
)
MEDIA_CHECKS = ("media", "duplicate")
REPLY_LIMITS = {
    Platform.YOUTUBE: 10_000,
    Platform.INSTAGRAM: 2_200,
    Platform.FACEBOOK: 8_000,
    Platform.LINKEDIN: 1_250,
    Platform.X: 280,
}

_URL_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]{1,15})://[^\s<>\"')\]]+")
_BARE_SCHEME_RE = re.compile(r"(?i)(?<![\w/])(javascript|vbscript|data|file):[^\s]+")
_EMOJI_RE = re.compile("[\U0001f300-\U0001faff\u2600-\u27bf\U0001f1e6-\U0001f1ff]")


class QAIssue(BaseModel):
    check: str
    level: Level
    message: str


class QAReport(BaseModel):
    platform: Platform
    item_type: str = "post"
    checks: list[str] = Field(default_factory=lambda: list(CHECKS))
    issues: list[QAIssue] = Field(default_factory=list)

    @property
    def blocking(self) -> list[QAIssue]:
        return [i for i in self.issues if i.level == "block"]

    @property
    def warnings(self) -> list[QAIssue]:
        return [i for i in self.issues if i.level == "warn"]

    @property
    def ok(self) -> bool:
        return not self.blocking

    def status(self, check: str) -> str:
        levels = {i.level for i in self.issues if i.check == check}
        return "block" if "block" in levels else "warn" if "warn" in levels else "pass"

    def to_text(self) -> str:
        lines = [f"QA for {self.platform.value} {self.item_type}: {'PASS' if self.ok else 'BLOCKED'}"]
        for check in self.checks:
            lines.append(f"  [{self.status(check):>5}] {check}")
            lines += [f"          - {i.message}" for i in self.issues if i.check == check]
        return "\n".join(lines)

    def as_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform.value,
            "item_type": self.item_type,
            "ok": self.ok,
            "checks": {c: self.status(c) for c in self.checks},
            "issues": [i.model_dump() for i in self.issues],
        }


def _words_re(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<![\w]){re.escape(term.strip())}(?![\w])")


def _settings(settings: Any) -> Any:
    if settings is not None:
        return settings
    try:
        from postpilot.config import get_settings

        return get_settings()
    except Exception:  # noqa: BLE001 - QA must still run without a config file
        return None


def _ai_tells(draft: PostDraft) -> list[QAIssue]:
    from postpilot.content.cleaner import find_ai_tells

    tells = sorted(set(find_ai_tells(draft.title + "\n" + draft.text)))
    if not tells:
        return []
    return [
        QAIssue(
            check="ai_tells", level="block", message="AI-sounding phrases to rewrite: " + ", ".join(tells)
        )
    ]


def _limits(draft: PostDraft) -> list[QAIssue]:
    platform = Platform(draft.platform)
    if draft.item_type == "reply":
        limit = REPLY_LIMITS.get(platform)
        out = []
        if not draft.text.strip():
            out.append(QAIssue(check="platform_limits", level="block", message="The reply is empty."))
        if limit and len(draft.text) > limit:
            out.append(
                QAIssue(
                    check="platform_limits",
                    level="block",
                    message=f"Reply is {len(draft.text)} characters; {platform.value} allows {limit}.",
                )
            )
        return out
    from postpilot.content.cleaner import problems

    out = [
        QAIssue(check="platform_limits", level="block", message=p)
        for p in problems(draft)
        if not p.startswith("AI-sounding")
    ]
    if platform is Platform.YOUTUBE and not draft.title.strip():
        out.append(QAIssue(check="platform_limits", level="block", message="YouTube needs a title."))
    if draft.reply_link and platform is not Platform.X:
        out.append(
            QAIssue(
                check="platform_limits",
                level="warn",
                message="reply_link is only used on X; it will be ignored here.",
            )
        )
    return out


def _disclosure(draft: PostDraft) -> list[QAIssue]:
    from postpilot.disclosure import asci_problems, disclosure_problems
    from postpilot.models import AIUsage

    out = [QAIssue(check="disclosure", level="block", message=m) for m in disclosure_problems(draft)]
    out += [QAIssue(check="disclosure", level="block", message=m) for m in asci_problems(draft)]
    flagged = draft.contains_synthetic_media or bool((draft.extra or {}).get("ai_voice"))
    if flagged and draft.ai_usage is AIUsage.NONE:
        out.append(
            QAIssue(
                check="disclosure",
                level="warn",
                message="The draft is flagged as synthetic but ai_usage is 'none'; set ai_usage.",
            )
        )
    return out


def _rights(draft: PostDraft, on: date | None) -> list[QAIssue]:
    from postpilot.rights.ledger import check_rights

    if not draft.rights_ids:
        if draft.media_path is not None and draft.item_type != "reply":
            return [
                QAIssue(
                    check="rights",
                    level="warn",
                    message="No rights records listed. Fine if every asset (music, footage, fonts) "
                    "is your own; otherwise add rights_ids.",
                )
            ]
        return []
    return [
        QAIssue(check="rights", level="block", message=m)
        for m in check_rights(draft.rights_ids, draft.platform, on)
    ]


def _brand(draft: PostDraft, settings: Any) -> list[QAIssue]:
    kit = getattr(settings, "brand_kit", None) if settings is not None else None
    brand_name = (getattr(settings, "brand_name", "") or "").strip() if settings is not None else ""
    text = draft.title + "\n" + draft.text
    out: list[QAIssue] = []

    def terms(name: str) -> list[str]:
        value = getattr(kit, name, None) if kit is not None else None
        return [t for t in (value or []) if str(t).strip()]

    for word in terms("banned_words"):
        if _words_re(word).search(text):
            out.append(QAIssue(check="brand_voice", level="block", message=f"Banned word: {word!r}."))
    for name in terms("competitors"):
        if _words_re(name.lstrip("@")).search(text):
            out.append(
                QAIssue(
                    check="brand_voice",
                    level="block",
                    message=f"Mentions competitor {name!r}; needs the owner's sign-off.",
                )
            )
    for term in terms("confidential_terms"):
        if _words_re(term).search(text):
            out.append(QAIssue(check="brand_voice", level="block", message=f"Confidential term: {term!r}."))

    full = ((getattr(kit, "name", None) if kit is not None else None) or brand_name).strip()
    require_full = getattr(kit, "require_full_name", True) if kit is not None else True
    parts = full.split()
    if require_full and len(parts) > 1:
        short = re.compile(
            rf"(?i)(?<![\w]){re.escape(parts[0])}(?!\s+{re.escape(' '.join(parts[1:]))})(?![\w])"
        )
        if short.search(text):
            out.append(
                QAIssue(
                    check="brand_voice",
                    level="block",
                    message=f"Write the full brand name {full!r}, not {parts[0]!r} alone.",
                )
            )
    max_emojis = getattr(kit, "max_emojis", None) if kit is not None else None
    if max_emojis is not None:
        count = len(_EMOJI_RE.findall(text))
        if count > max_emojis:
            out.append(
                QAIssue(
                    check="brand_voice",
                    level="warn",
                    message=f"{count} emojis; the brand kit allows {max_emojis}.",
                )
            )
    return out


def _links(draft: PostDraft) -> list[QAIssue]:
    text = draft.title + "\n" + draft.text
    if draft.reply_link:
        text += "\n" + draft.reply_link
    out: list[QAIssue] = []
    for m in _URL_RE.finditer(text):
        scheme = m.group(1).lower()
        if scheme not in ("http", "https"):
            out.append(
                QAIssue(
                    check="links", level="block", message=f"Only http(s) links are allowed: {m.group(0)[:80]}"
                )
            )
        elif scheme == "http":
            out.append(
                QAIssue(
                    check="links",
                    level="warn",
                    message=f"Use https if the site supports it: {m.group(0)[:80]}",
                )
            )
    for m in _BARE_SCHEME_RE.finditer(text):
        out.append(
            QAIssue(
                check="links", level="block", message=f"Only http(s) links are allowed: {m.group(0)[:80]}"
            )
        )
    if draft.reply_link and not re.match(r"(?i)^https?://\S+$", draft.reply_link.strip()):
        out.append(QAIssue(check="links", level="block", message="reply_link must be one http(s) link."))
    if draft.item_type == "reply" and (draft.extra or {}).get("drafted_by") == "llm":
        from postpilot.textsafe import has_link

        if has_link(draft.text):
            out.append(
                QAIssue(
                    check="links",
                    level="block",
                    message="A model drafted this reply and it contains a link. Remove the link, or write "
                    "the reply yourself.",
                )
            )
    return out


def _platform_rules(draft: PostDraft) -> list[QAIssue]:
    """Run the connector's own validate() (without probing media) and report its problems."""
    publisher: Any
    try:
        from postpilot import queue

        if draft.item_type == "reply":
            publisher = queue._get_reply_publisher(draft.platform)
        else:
            publisher = queue._get_publisher(draft.platform)
        problems = publisher.validate(draft, None)
    except Exception as exc:  # noqa: BLE001 - QA reports, it never crashes
        return [QAIssue(check="platform_rules", level="warn", message=f"Platform check could not run: {exc}")]
    return [QAIssue(check="platform_rules", level="block", message=str(p)) for p in problems or []]


def _hidden(draft: PostDraft) -> list[QAIssue]:
    from postpilot.textsafe import describe, hidden_chars

    out: list[QAIssue] = []
    fields = {"title": draft.title, "text": draft.text, "reply_link": draft.reply_link or ""}
    fields.update({f"tag {i + 1}": t for i, t in enumerate(draft.tags)})
    for name, value in fields.items():
        found = hidden_chars(value)
        if found:
            out.append(
                QAIssue(
                    check="hidden_chars",
                    level="block",
                    message=f"The {name} has hidden or control characters that can disguise what is "
                    f"posted: {describe(found)}. Remove them.",
                )
            )
    return out


def qa_check(draft: PostDraft, settings: Any = None, on: date | None = None) -> QAReport:
    """Run every check and return the report. Never raises for content problems."""
    cfg = _settings(settings)
    issues: list[QAIssue] = []
    issues += _ai_tells(draft)
    issues += _limits(draft)
    issues += _platform_rules(draft)
    issues += _disclosure(draft)
    issues += _rights(draft, on)
    issues += _brand(draft, cfg)
    issues += _links(draft)
    issues += _hidden(draft)
    checks = list(CHECKS)
    has_media = draft.media_path is not None or draft.thumbnail_path is not None
    if has_media and draft.item_type != "reply" and getattr(cfg, "media_qa", True) is not False:
        from postpilot.qa.media_check import media_qa

        issues += media_qa(draft, cfg)
        checks += list(MEDIA_CHECKS)
    return QAReport(
        platform=Platform(draft.platform), item_type=draft.item_type, checks=checks, issues=issues
    )
