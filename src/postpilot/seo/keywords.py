"""YouTube keyword research, title/description checks and chapter generation.

Research uses official sources only:

* YouTube Data API ``search.list`` for how many videos already target a phrase
  (``pageInfo.totalResults``, a rough competition signal). Each lookup costs 100 quota
  units of the default 10,000 a day, so only the top candidates are looked up
  (``lookups``, default 8).
* YouTube ``videos.list chart=mostPopular`` for the region (what people watch now).
* Google Trends daily trending RSS for the region (what people search now).
* Your niche keywords from ``config.toml``.

Scores are relative within one run, 0..1. They rank ideas; they are not search volumes,
which YouTube does not publish.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from typing import Any

from pydantic import BaseModel, Field

from postpilot.media.srt import Cue, parse_srt

STOPWORDS = frozenset(
    """a an and are as at be but by for from has have how i in is it its of on or our so that the this
    to was we what when where which who why will with you your vs new video full official live part
    episode ep shorts short reel reels trailer song songs hd 4k 2024 2025 2026 2027 latest today day
    best top my me us out up get got more most all one two not no do does did can just now very""".split()
)
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9+#.'-]*", re.IGNORECASE)
TITLE_MAX = 100
TITLE_IDEAL = 70
DESCRIPTION_HEAD = 150
MIN_CHAPTERS = 3
MIN_CHAPTER_S = 10.0


class KeywordScore(BaseModel):
    keyword: str
    score: float = 0.0
    trend_overlap: bool = False
    popular_hits: int = 0
    niche_match: bool = False
    search_results: int | None = None  # YouTube totalResults (None = not looked up)
    sources: list[str] = Field(default_factory=list)


class CopyCheck(BaseModel):
    primary: str
    in_title: bool
    title_front: bool  # in the first 40 characters, where mobile shows it
    in_description_head: bool
    keywords_found: list[str]
    keywords_missing: list[str]
    tips: list[str]


class Chapter(BaseModel):
    start: float
    title: str

    @property
    def stamp(self) -> str:
        total = int(self.start)
        h, rem = divmod(total, 3600)
        m, s = divmod(rem, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _tokens(text: str) -> list[str]:
    return [w.lower().strip(".'-") for w in _WORD_RE.findall(text or "")]


def ngrams(text: str, n_max: int = 3) -> list[str]:
    """Phrases of 1..n_max words that do not start or end with a stop word."""
    words = _tokens(text)
    out = []
    for n in range(1, n_max + 1):
        for i in range(len(words) - n + 1):
            gram = words[i : i + n]
            if any(w in STOPWORDS or len(w) < 2 for w in gram):
                continue
            if n == 1 and (len(gram[0]) < 3 or gram[0].isdigit()):
                continue
            out.append(" ".join(gram))
    return out


def _contains(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<![\w]){re.escape(phrase)}(?![\w])", text.lower()))


def candidates(
    seed: str, niche: Iterable[str], popular_titles: Iterable[str], trend_titles: Iterable[str]
) -> list[str]:
    """Candidate phrases: the seed, seed + niche combinations, and phrases from live titles that share a word
    with the seed or niche."""
    seed = " ".join(_tokens(seed))
    niche = [" ".join(_tokens(k)) for k in niche if k.strip()]
    anchor = set(_tokens(seed)) | {w for k in niche for w in _tokens(k)}
    anchor -= STOPWORDS
    found: list[str] = []
    if seed:
        found.append(seed)
        seed_words = set(_tokens(seed))
        found += [f"{seed} {k}" for k in niche if k and not set(k.split()) & seed_words]
        found += ngrams(seed)
    found += niche
    for title in [*popular_titles, *trend_titles]:
        for gram in ngrams(title):
            if set(gram.split()) & anchor:
                found.append(gram)
    return list(dict.fromkeys(g for g in found if g))


def score_keywords(
    phrases: list[str],
    niche: Iterable[str],
    popular_titles: list[str],
    trend_titles: list[str],
    result_counts: dict[str, int] | None = None,
    seed: str = "",
) -> list[KeywordScore]:
    """Rank phrases: demand (trend overlap, popular-title hits, niche and seed fit) over competition
    (how many videos already target the phrase). Single words are broad, so they rank lower."""
    niche_terms = [k.lower() for k in niche if k.strip()]
    seed_words = set(_tokens(seed)) - STOPWORDS
    counts = result_counts or {}
    rows = []
    for phrase in phrases:
        hits = sum(_contains(t, phrase) for t in popular_titles)
        trend = any(_contains(t, phrase) for t in trend_titles)
        fit = any(_contains(phrase, k) or _contains(k, phrase) for k in niche_terms)
        sources = [s for s, on in (("youtube_popular", hits), ("google_trends", trend), ("niche", fit)) if on]
        rows.append(
            KeywordScore(
                keyword=phrase,
                trend_overlap=trend,
                popular_hits=hits,
                niche_match=fit,
                search_results=counts.get(phrase),
                sources=sources,
            )
        )
    max_hits = max((r.popular_hits for r in rows), default=0) or 1
    for r in rows:
        words = r.keyword.split()
        overlap = len(set(words) & seed_words) / len(seed_words) if seed_words else 0.0
        demand = 0.25 * r.trend_overlap + 0.25 * (r.popular_hits / max_hits) + 0.2 * r.niche_match
        demand += 0.3 * overlap
        if len(words) == 1:
            demand *= 0.6
        competition = 1.0
        if r.search_results is not None:
            competition += 0.08 * math.log10(r.search_results + 1)
        r.score = round(min(1.0, demand / competition), 4)
    return sorted(rows, key=lambda r: (-r.score, -r.popular_hits, r.keyword))


def youtube_result_count(service: Any, query: str, region: str = "IN") -> int:
    """``pageInfo.totalResults`` for a video search (100 quota units per call)."""
    res = (
        service.search()
        .list(part="id", q=query, type="video", maxResults=1, regionCode=region)
        .execute(num_retries=2)
    )
    return int((res.get("pageInfo") or {}).get("totalResults") or 0)


def _setting(name: str, default: Any) -> Any:
    try:
        from postpilot.config import get_settings

        value = getattr(get_settings(), name, None)
    except Exception:  # noqa: BLE001
        return default
    return default if value is None else value


def research(
    seed: str,
    niche: list[str] | None = None,
    max_keywords: int = 20,
    lookups: int = 8,
    region: str | None = None,
    service: Any = None,
    popular: Callable[[], list[str]] | None = None,
    trending: Callable[[], list[str]] | None = None,
) -> tuple[list[KeywordScore], dict[str, str]]:
    """Ranked keywords for ``seed``. Returns ``(keywords, errors)``; a missing source is skipped."""
    if not seed.strip():
        raise ValueError("Give a seed topic, e.g. 'kinetic led wall'.")
    region = region or _setting("region", "IN")
    niche = list(niche if niche is not None else _setting("niche_keywords", []))
    errors: dict[str, str] = {}

    def _yt_service() -> Any:
        nonlocal service
        if service is None:
            from postpilot.trends.youtube import build_service

            service = build_service()
        return service

    def _popular() -> list[str]:
        from postpilot.trends.youtube import fetch_trending

        return [t.title for t in fetch_trending(region, 50, service=_yt_service())]

    def _trending() -> list[str]:
        from postpilot.trends.google_trends import fetch_daily

        items = fetch_daily(region)
        return [t.title for t in items] + [n.get("title", "") for t in items for n in t.meta.get("news", [])]

    from postpilot.secrets import redact

    titles: dict[str, list[str]] = {}
    for name, fn in (("youtube_popular", popular or _popular), ("google_trends", trending or _trending)):
        try:
            titles[name] = [t for t in fn() if t]
        except Exception as exc:  # noqa: BLE001 - one source failing must not stop the rest
            titles[name] = []
            errors[name] = redact(str(exc))[:200]
    phrases = candidates(seed, niche, titles["youtube_popular"], titles["google_trends"])
    first = score_keywords(phrases, niche, titles["youtube_popular"], titles["google_trends"], seed=seed)
    counts: dict[str, int] = {}
    if lookups > 0:
        try:
            svc = _yt_service()
            for row in first[: min(lookups, 25)]:
                counts[row.keyword] = youtube_result_count(svc, row.keyword, region)
        except Exception as exc:  # noqa: BLE001
            errors["youtube_search"] = redact(str(exc))[:200]
    ranked = score_keywords(
        [r.keyword for r in first],
        niche,
        titles["youtube_popular"],
        titles["google_trends"],
        counts,
        seed=seed,
    )
    return ranked[: max(1, max_keywords)], errors


def check_copy(title: str, description: str, keywords: list[str]) -> CopyCheck:
    """Is the main keyword where people and search look first? ``keywords[0]`` is the primary."""
    kws = [k.strip().lower() for k in keywords if k.strip()]
    if not kws:
        raise ValueError("Give at least one keyword; the first one is the primary keyword.")
    primary = kws[0]
    text = f"{title}\n{description}".lower()
    found = [k for k in kws if _contains(text, k)]
    tips: list[str] = []
    in_title = _contains(title, primary)
    front = _contains(title[:40], primary)
    head = _contains(description[:DESCRIPTION_HEAD], primary)
    if not in_title:
        tips.append(f"Put '{primary}' in the title.")
    elif not front:
        tips.append(f"Move '{primary}' into the first 40 characters of the title; phones cut long titles.")
    if len(title) > TITLE_MAX:
        tips.append(f"Title is {len(title)} characters; YouTube allows {TITLE_MAX}.")
    elif len(title) > TITLE_IDEAL:
        tips.append(f"Title is {len(title)} characters; under {TITLE_IDEAL} shows in full in most places.")
    if not head:
        tips.append(f"Use '{primary}' in the first {DESCRIPTION_HEAD} characters of the description.")
    if len(description) < 200:
        tips.append("Write at least two or three sentences of description so YouTube understands the video.")
    if not re.search(r"(?m)^\s*0?0:00\b", description):
        tips.append(
            "Add chapters (timestamps starting at 0:00) if the video is longer than a couple of minutes."
        )
    stuffed = [k for k in kws if text.count(k) > 4]
    if stuffed:
        tips.append("Do not repeat keywords many times; YouTube treats that as spam: " + ", ".join(stuffed))
    return CopyCheck(
        primary=primary,
        in_title=in_title,
        title_front=front,
        in_description_head=head,
        keywords_found=found,
        keywords_missing=[k for k in kws if k not in found],
        tips=tips,
    )


# ---------------------------------------------------------------- chapters

_TRANSCRIPT_RE = re.compile(r"^\s*\[?((?:\d{1,2}:)?\d{1,2}:\d{2})\]?\s*[-:]?\s*(.+)$")


def _label(text: str, words: int = 6) -> str:
    from postpilot.content.cleaner import clean_text

    plain = re.sub(r"<[^>]+>|\{[^}]+\}", "", text).replace("\n", " ").strip()
    first = re.split(r"(?<=[.!?])\s", plain)[0]
    tokens = first.split()
    label = " ".join(tokens[:words]).rstrip(",;:-")
    label = clean_text(label, max_emojis=0).strip(" .")
    return (label[:1].upper() + label[1:]) if label else "Part"


def parse_transcript(text: str) -> list[Cue]:
    """Lines like ``0:00 Intro``, ``[01:23] text`` or ``1:02:03 - text`` as cues."""
    cues: list[Cue] = []
    for line in text.splitlines():
        m = _TRANSCRIPT_RE.match(line)
        if not m:
            continue
        parts = [int(p) for p in m.group(1).split(":")]
        secs = parts[-1] + 60 * parts[-2] + (3600 * parts[0] if len(parts) == 3 else 0)
        cues.append(Cue(len(cues) + 1, float(secs), float(secs), m.group(2).strip()))
    for a, b in zip(cues, cues[1:], strict=False):
        a.end = b.start
    if not cues:
        raise ValueError("No timestamped lines found (expected lines like '1:23 text').")
    return cues


def _nearest_cue(cues: list[Any], t: float) -> int:
    return min(range(len(cues)), key=lambda i: abs(cues[i].start - t))


def chapters_from_cues(
    cues: list[Cue],
    max_chapters: int = 8,
    min_len_s: float = 30.0,
    titler: Callable[[list[str]], list[str]] | None = None,
) -> list[Chapter]:
    """Split the video at the longest pauses into chapters that follow YouTube's rules:
    first at 0:00, at least three, each at least 10 seconds long."""
    if not cues:
        raise ValueError("No subtitles to build chapters from.")
    duration = max(c.end for c in cues)
    min_len = max(MIN_CHAPTER_S, min_len_s)
    if duration < MIN_CHAPTERS * min_len:
        min_len = max(MIN_CHAPTER_S, duration / MIN_CHAPTERS)
    if duration < MIN_CHAPTERS * MIN_CHAPTER_S:
        raise ValueError("The video is too short for chapters (YouTube needs 3 chapters of 10 s or more).")
    gaps = sorted(
        ((cues[i + 1].start - cues[i].end, i + 1) for i in range(len(cues) - 1)), key=lambda g: (-g[0], g[1])
    )
    starts = [0]
    times = [0.0]
    for _gap, idx in gaps:
        if len(starts) >= max_chapters:
            break
        t = cues[idx].start
        if all(abs(t - x) >= min_len for x in times) and duration - t >= min_len:
            starts.append(idx)
            times.append(t)
    starts.sort()
    if len(starts) < MIN_CHAPTERS:  # no useful pauses: split into equal parts at the nearest cue
        step = duration / MIN_CHAPTERS
        nearest = [_nearest_cue(cues, step * k) for k in (1, 2)]
        starts = sorted({0, *nearest})
    texts = []
    for n, idx in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(cues)
        texts.append(" ".join(c.text for c in cues[idx:end]))
    titles = titler(texts) if titler else []
    if len(titles) != len(texts):
        titles = [_label(t) for t in texts]
    chapters = [
        Chapter(start=0.0 if n == 0 else cues[idx].start, title=titles[n][:60])
        for n, idx in enumerate(starts)
    ]
    return chapters


def chapters_from_srt(
    srt_text: str, max_chapters: int = 8, titler: Callable[[list[str]], list[str]] | None = None
) -> list[Chapter]:
    return chapters_from_cues(parse_srt(srt_text), max_chapters=max_chapters, titler=titler)


def llm_titler(client: Any = None) -> Callable[[list[str]], list[str]] | None:
    """A chapter titler that asks Claude for short titles, or None when no key is stored."""
    from postpilot.content.llm import complete, parse_json, resolve_client

    llm = resolve_client(client, None)
    if llm is None:
        return None

    def titler(texts: list[str]) -> list[str]:
        body = "\n".join(f"{i + 1}. {t[:1200]}" for i, t in enumerate(texts))
        reply = complete(
            llm,
            "You title YouTube chapters. For each numbered transcript part, write a plain title of 2 to 6 "
            "words that says what happens. No clickbait, no emojis. Return a JSON array of strings only.",
            body,
            max_tokens=600,
        )
        try:
            out = parse_json(reply)
        except ValueError:
            return []
        return [str(x) for x in out] if isinstance(out, list) else []

    return titler


def format_chapters(chapters: list[Chapter]) -> str:
    return "\n".join(f"{c.stamp} {c.title}" for c in chapters)
