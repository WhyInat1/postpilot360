"""AI and advertising disclosure rules shared by the publishers and the QA check.

Realistic synthetic media (a cloned voice, a generated person, an edited event that
looks real) must be disclosed:

* YouTube: the ``containsSyntheticMedia`` flag on the upload.
* Instagram and Facebook: Meta's "AI info" label, which the API cannot set. The post
  needs a short note in the caption, and a manual step to turn the label on in the app
  must be listed in ``manual_steps``.
* LinkedIn and X: a note in the post text (neither API has a label field).

ASCI (India) labels such as "Ad" or "Collaboration" must be upfront, not buried at the end
of a caption among hashtags.
"""

from __future__ import annotations

import re

from postpilot.models import AIUsage, Platform, PostDraft

AI_NOTE_RE = re.compile(
    r"(?i)(#?\bai[- ]?generated\b|#madewithai\b|\bmade (?:with|using) ai\b|\bcreated (?:with|using) ai\b|"
    r"\bgenerated (?:with|by|using) ai\b|\bai[- ]created\b|\bsynthetic (?:media|voice|video|image)\b|"
    r"\bai voice\b|\bai[- ]voice[- ]?over\b|\bdigitally (?:altered|created|generated)\b)"
)
META_LABEL_RE = re.compile(r"(?i)\b(ai info|ai label|made with ai|ai[- ]generated label)\b")
META_PLATFORMS = frozenset({Platform.INSTAGRAM, Platform.FACEBOOK})
NOTE_PLATFORMS = frozenset({Platform.INSTAGRAM, Platform.FACEBOOK, Platform.LINKEDIN, Platform.X})
DEFAULT_NOTE = "Made with AI."
META_STEP = "Turn on the 'AI info' label in the app (Advanced settings) before or right after posting."
ASCI_UPFRONT_CHARS = 150
ASCI_LABELS = ("Ad", "Advertisement", "Sponsored", "Collaboration", "Partnership", "Employee", "Free gift")


def has_ai_note(text: str) -> bool:
    return bool(AI_NOTE_RE.search(text or ""))


def has_meta_label_step(steps: list[str]) -> bool:
    return any(META_LABEL_RE.search(s or "") for s in steps)


def disclosure_problems(draft: PostDraft) -> list[str]:
    """Blocking problems when realistic synthetic media is not disclosed for the draft's platform."""
    if draft.ai_usage is not AIUsage.SYNTHETIC_REALISTIC:
        return []
    platform = Platform(draft.platform)
    problems: list[str] = []
    if platform is Platform.YOUTUBE and not draft.contains_synthetic_media:
        problems.append(
            "This video uses realistic AI-made content: set contains_synthetic_media=True "
            "(YouTube's altered or synthetic content disclosure)."
        )
    if platform in NOTE_PLATFORMS and not has_ai_note(draft.title + "\n" + draft.text):
        problems.append(
            "This post uses realistic AI-made content: add a short note such as "
            f"'{DEFAULT_NOTE}' to the text."
        )
    if platform in META_PLATFORMS and not has_meta_label_step(draft.manual_steps):
        problems.append(
            "Meta's 'AI info' label cannot be set through the API: list it in manual_steps "
            f'(for example: "{META_STEP}").'
        )
    return problems


def apply_disclosure(draft: PostDraft, note: str = DEFAULT_NOTE) -> PostDraft:
    """Return a copy of ``draft`` with the disclosure its ``ai_usage`` needs on its platform.

    Changes the fingerprint, so call it before submitting to the queue.
    """
    if draft.ai_usage is not AIUsage.SYNTHETIC_REALISTIC:
        return draft
    platform = Platform(draft.platform)
    update: dict[str, object] = {}
    if platform is Platform.YOUTUBE:
        update["contains_synthetic_media"] = True
    if platform in NOTE_PLATFORMS and not has_ai_note(draft.title + "\n" + draft.text):
        text = draft.text.rstrip()
        update["text"] = f"{text}\n\n{note}" if text else note
    if platform in META_PLATFORMS and not has_meta_label_step(draft.manual_steps):
        update["manual_steps"] = [*draft.manual_steps, META_STEP]
    return draft.model_copy(update=update) if update else draft


def asci_problems(draft: PostDraft) -> list[str]:
    """ASCI labels must appear near the start of the post, where people see them first."""
    label = (draft.asci_label or "").strip()
    if not label:
        return []
    head = (draft.title + "\n" + draft.text)[: ASCI_UPFRONT_CHARS + len(draft.title)]
    pattern = re.compile(rf"(?i)(?<![\w]){re.escape(label)}(?![\w])")
    if pattern.search(head):
        return []
    return [
        f"ASCI label '{label}' must appear upfront (in the title or the first {ASCI_UPFRONT_CHARS} "
        "characters of the text), not only at the end."
    ]
