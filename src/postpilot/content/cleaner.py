"""Remove AI tells from copy and enforce each platform's length limits."""

from __future__ import annotations

import re
from collections.abc import Callable

from postpilot.content import hashtags
from postpilot.models import Platform, PostDraft

LIMITS: dict[Platform, dict[str, int]] = {
    Platform.YOUTUBE: {"title": 100, "text": 5000, "tags_total": 500},
    Platform.INSTAGRAM: {"text": 2200, "hashtags": 5},
    Platform.FACEBOOK: {"text": 63206},
    Platform.LINKEDIN: {"text": 3000},
    Platform.X: {"text": 280},
}

ELLIPSIS = "\u2026"

# (pattern, replacement). An empty replacement deletes the phrase. Patterns are case-insensitive;
# the replacement keeps the capitalisation of the original's first letter and fixes a/an before it.
BANNED_PHRASES: list[tuple[str, str]] = [
    (r"in today'?s (?:fast[- ]paced|digital|modern|ever[- ]changing) (?:world|age|landscape|era),?", ""),
    (r"in (?:the|an) ever[- ](?:evolving|changing) (?:world|landscape|realm) of", "in"),
    (r"in a world where", ""),
    (r"(?:let'?s|let us) (?:dive|delve) (?:right )?in(?:to it)?[.!]?", ""),
    (r"buckle up[,.!]?", ""),
    (r"look no further[.!]?", ""),
    (r"without further ado,?", ""),
    (r"(?:are you )?ready to take [^.?!]* to the next level\??", ""),
    (r"take (?:it|this|your \w+) to the next level", "improve it"),
    (r"in conclusion,?", ""),
    (r"as an ai(?: language model)?,?", ""),
    (r"i hope this helps[.!]?", ""),
    (r"delve(?:s|d)? (?:deep(?:er)? )?into", "look at"),
    (r"delving into", "looking at"),
    (r"delve", "dig"),
    (r"deep dive into", "close look at"),
    (r"deep[- ]dive", "close look"),
    (r"(?:a |the )?rich tapestry of", "a mix of"),
    (r"tapestry", "mix"),
    (r"elevates", "lifts"),
    (r"elevated", "better"),
    (r"elevating", "lifting"),
    (r"elevate", "lift"),
    (r"unlocks", "opens up"),
    (r"unlocking", "opening up"),
    (r"unlock", "open up"),
    (r"seamlessly", "smoothly"),
    (r"seamless", "smooth"),
    (r"game[- ]changers?", "big shift"),
    (r"game[- ]changing", "major"),
    (r"leverag(?:e|es|ing)", "use"),
    (r"harness(?:ing)? the power of", "using"),
    (r"cutting[- ]edge", "new"),
    (r"state[- ]of[- ]the[- ]art", "modern"),
    (r"revolutioni[sz](?:e|es|ing)", "changing"),
    (r"unleash(?:es|ing)?", "bring out"),
    (r"embark(?:s|ed|ing)? on (?:a|an|this|our|your) (?:\w+ )?journey", "start"),
    (r"navigat(?:e|ing) the complexities of", "handling"),
    (r"(?:is |stands as )?a testament to", "shows"),
    (r"in the realm of", "in"),
    (r"realm", "area"),
    (r"plethora of", "lot of"),
    (r"myriad of", "many"),
    (r"paradigm shift", "big change"),
    (r"synerg(?:y|ies)", "teamwork"),
    (r"transformative", "big"),
    (r"unparalleled", "rare"),
    (r"meticulously", "carefully"),
    (r"meticulous", "careful"),
    (r"bustling", "busy"),
    (r"captivating", "gripping"),
    (r"furthermore", "also"),
    (r"moreover", "also"),
    (r"(?:^|(?<=[.!?]\s))(?:certainly|absolutely|great question)!\s*", ""),
]

_COMPILED = [
    (re.compile(rf"(?:\b(?P<art>a|an)\s+)?(?<![\w-])(?P<phrase>{pat})(?![\w-])", re.I | re.M), rep)
    for pat, rep in BANNED_PHRASES
]
_NOT_JUST_RE = re.compile(
    r"\b(?P<lead>it|this|that)(?:'s| is) not (?:just|only|merely) (?P<x>[^,.;!?\u2014]+?)"
    r"\s*[,;\u2014-]+\s*(?:it|this|that)(?:'s| is) (?P<y>[^.!?]+)",
    re.I,
)
_EMOJI_RE = re.compile(
    "["
    "\U0001f1e6-\U0001f1ff"
    "\U0001f300-\U0001f5ff"
    "\U0001f600-\U0001f64f"
    "\U0001f680-\U0001f6ff"
    "\U0001f700-\U0001f77f"
    "\U0001f780-\U0001f7ff"
    "\U0001f800-\U0001f8ff"
    "\U0001f900-\U0001f9ff"
    "\U0001fa00-\U0001faff"
    "\u2600-\u26ff"
    "\u2700-\u27bf"
    "\u2b50\u2b55\u2b06\u2b07\u2b05\u27a1"
    "]\ufe0f?(?:\u200d[\U0001f300-\U0001faff\u2600-\u27bf]\ufe0f?)*"
)
_EM_DASH_RE = re.compile(r"\s*\u2014\s*")


def _match_case(original: str, replacement: str) -> str:
    if replacement and original[:1].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _article_for(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


_GAP = "\x00"
_LOWER_WORD = r"(?=[a-z'\u2019]*(?![A-Za-z0-9]))"


def _replace(rep: str) -> Callable[[re.Match[str]], str]:
    def inner(m: re.Match[str]) -> str:
        art, phrase = m.group("art"), m.group("phrase")
        new = _match_case(phrase, rep)
        if not new:
            return f"{art} {_GAP}" if art else _GAP
        if art:
            return f"{_match_case(art, _article_for(new))} {new}"
        return new

    return inner


def find_ai_tells(text: str) -> list[str]:
    """List the banned phrases present in text (for reporting; clean_text fixes them)."""
    found = [m.group("phrase") for pat, _ in _COMPILED for m in pat.finditer(text)]
    found += [m.group(0) for m in _NOT_JUST_RE.finditer(text)]
    if text.count("\u2014") > 1:
        found.append(f"{text.count(chr(0x2014))} em dashes")
    return found


def _limit_emojis(text: str, max_emojis: int) -> str:
    count = 0
    last = ""

    def repl(m: re.Match[str]) -> str:
        nonlocal count, last
        emoji = m.group(0)
        if emoji == last or count >= max_emojis:
            return ""
        count += 1
        last = emoji
        return emoji

    out = []
    for line in text.split("\n"):
        last = ""
        out.append(_EMOJI_RE.sub(repl, line))
    return "\n".join(out)


def _tidy(text: str) -> str:
    def capitalise_after_gap(m: re.Match[str]) -> str:
        return m.group(1) + m.group(2).upper()

    text = re.sub(
        rf"((?:^|[.!?]\s|\n)[\s{_GAP},;:]*{_GAP}[\s,;:]*)([a-z]){_LOWER_WORD}", capitalise_after_gap, text
    )
    text = text.replace(_GAP, "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" +([,.;:!?])", r"\1", text)
    text = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", text)
    text = re.sub(r",\s*([.!?])", r"\1", text)
    text = re.sub(r"^[ \t]*[,;:][ \t]*", "", text, flags=re.M)
    text = re.sub(rf"^([ \t]*)([a-z]){_LOWER_WORD}", lambda m: m.group(1) + m.group(2).upper(), text, count=1)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def clean_text(text: str, *, max_emojis: int = 3, max_em_dashes: int = 0) -> str:
    """Rewrite banned phrases, cap emojis and em dashes, and tidy punctuation and spacing."""
    if not text:
        return ""
    text = _NOT_JUST_RE.sub(
        lambda m: f"{_match_case(m.group('lead'), m.group('lead'))} is {m.group('y')}", text
    )
    for pat, rep in _COMPILED:
        text = pat.sub(_replace(rep), text)
    if text.count("\u2014") > max_em_dashes:
        text = _EM_DASH_RE.sub(", ", text)
    text = _limit_emojis(text, max_emojis)
    return _tidy(text)


def x_length(text: str) -> int:
    """Weighted length as X counts it: URLs are 23, most Latin/Indic characters 1, others 2."""
    total = 0
    for part in re.split(r"(https?://\S+)", text):
        if part.startswith(("http://", "https://")):
            total += 23
            continue
        for ch in part:
            cp = ord(ch)
            light = cp <= 4351 or 8192 <= cp <= 8205 or 8208 <= cp <= 8223 or 8242 <= cp <= 8247
            total += 1 if light else 2
    return total


def length_fn(platform: Platform | str) -> Callable[[str], int]:
    return x_length if Platform(platform) == Platform.X else len


def truncate(text: str, limit: int, *, measure: Callable[[str], int] = len) -> str:
    """Cut text to fit limit at a word boundary, adding an ellipsis."""
    if measure(text) <= limit:
        return text
    cut = text
    while cut and measure(cut + ELLIPSIS) > limit:
        cut = cut[: max(0, len(cut) - max(1, (measure(cut + ELLIPSIS) - limit)))]
    space = cut.rfind(" ")
    if space > len(cut) * 0.6:
        cut = cut[:space]
    return cut.rstrip(" ,;:-\u2014") + ELLIPSIS


def compose(
    body: str,
    *,
    footer: str = "",
    tags: list[str] | None = None,
    limit: int | None = None,
    measure: Callable[[str], int] = len,
) -> str:
    """Join body, footer and a hashtag line; when over the limit, drop hashtags first, then trim the body."""
    tags = list(tags or [])

    def join(b: str, t: list[str]) -> str:
        return "\n\n".join(p for p in (b.strip(), footer.strip(), hashtags.format_line(t)) if p)

    text = join(body, tags)
    if limit is None or measure(text) <= limit:
        return text
    while tags and measure(join(body, tags)) > limit:
        tags.pop()
    if measure(join(body, tags)) <= limit:
        return join(body, tags)
    fixed = measure(join("", tags))
    sep = 2 if fixed else 0
    return join(truncate(body, max(1, limit - fixed - sep), measure=measure), tags)


def youtube_tags_length(tags: list[str]) -> int:
    """YouTube counts quotes around tags containing spaces and the commas between tags."""
    if not tags:
        return 0
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + len(tags) - 1


def fit_youtube_tags(tags: list[str], limit: int = 500) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        tag = re.sub(r"[<>,]", "", raw.lstrip("#")).strip()
        if not tag or tag.lower() in seen:
            continue
        if youtube_tags_length([*out, tag]) > limit:
            continue
        seen.add(tag.lower())
        out.append(tag)
    return out


def enforce_limits(draft: PostDraft) -> PostDraft:
    """Return a copy of draft trimmed to its platform's limits."""
    platform = Platform(draft.platform)
    limits = LIMITS[platform]
    measure = length_fn(platform)
    update: dict = {}
    text = draft.text
    if platform == Platform.YOUTUBE:
        title = re.sub(r"[<>]", "", draft.title).replace("\n", " ").strip()
        update["title"] = truncate(title, limits["title"])
        text = re.sub(r"[<>]", "", text)
        update["tags"] = fit_youtube_tags(draft.tags, limits["tags_total"])
    if "hashtags" in limits:
        text = hashtags.limit_in_text(text, limits["hashtags"])
    if measure(text) > limits["text"]:
        text = truncate(text, limits["text"], measure=measure)
    update["text"] = text
    return draft.model_copy(update=update)


def clean_draft(draft: PostDraft, *, max_emojis: int | None = None) -> PostDraft:
    """Clean title and text, then enforce limits. Titles never keep emojis."""
    platform = Platform(draft.platform)
    if max_emojis is None:
        max_emojis = 2 if platform in (Platform.LINKEDIN, Platform.YOUTUBE) else 3
    cleaned = draft.model_copy(
        update={
            "title": clean_text(draft.title, max_emojis=0) if draft.title else "",
            "text": clean_text(draft.text, max_emojis=max_emojis),
        }
    )
    return enforce_limits(cleaned)


def problems(draft: PostDraft) -> list[str]:
    """Human-readable limit problems without changing the draft."""
    platform = Platform(draft.platform)
    limits = LIMITS[platform]
    measure = length_fn(platform)
    out = []
    if measure(draft.text) > limits["text"]:
        out.append(f"{platform.value} text is {measure(draft.text)} characters (limit {limits['text']})")
    if "title" in limits and len(draft.title) > limits["title"]:
        out.append(f"title is {len(draft.title)} characters (limit {limits['title']})")
    if "tags_total" in limits and youtube_tags_length(draft.tags) > limits["tags_total"]:
        out.append(f"tags total {youtube_tags_length(draft.tags)} characters (limit {limits['tags_total']})")
    if "hashtags" in limits and len(hashtags.extract(draft.text)) > limits["hashtags"]:
        out.append(f"{len(hashtags.extract(draft.text))} hashtags (limit {limits['hashtags']})")
    tells = find_ai_tells(draft.title + "\n" + draft.text)
    if tells:
        out.append("AI-sounding phrases: " + ", ".join(sorted(set(tells))))
    return out
