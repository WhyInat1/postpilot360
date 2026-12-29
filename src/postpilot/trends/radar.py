"""Trend radar: merge sources, dedupe similar titles, score, filter by niche, and suggest ideas."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from postpilot.models import TopicIdea, TrendItem
from postpilot.trends import _common
from postpilot.trends._common import TrendError, to_datetime

DEFAULT_SOURCES = ("youtube", "google_trends", "reddit")
RECENCY_HALF_LIFE_H = 24.0
SOURCE_WEIGHT = 0.65
RECENCY_WEIGHT = 0.35
NICHE_BOOST_PER_HIT = 0.25
NICHE_BOOST_MAX = 0.6
CROSS_SOURCE_BONUS = 0.15

_STOPWORDS = frozenset(
    "a an the and or of to in on for with at by from is are was be this that it its vs v "
    "new latest live today official video full episode part hd 4k".split()
)


@dataclass
class RadarResult:
    items: list[TrendItem]
    errors: dict[str, str] = field(default_factory=dict)


def parse_keywords(niche: str | Sequence[str] | None) -> list[str]:
    """'kinetic installation, LED; expo' -> ['kinetic installation', 'LED', 'expo'] (deduped, any case)."""
    if not niche:
        return []
    parts = re.split(r"[,;\n]", niche) if isinstance(niche, str) else list(niche)
    seen: list[str] = []
    lowered: set[str] = set()
    for p in parts:
        kw = " ".join(str(p).split())
        if kw and kw.lower() not in lowered:
            seen.append(kw)
            lowered.add(kw.lower())
    return seen


def _normalise(title: str) -> str:
    text = unicodedata.normalize("NFKC", title).lower()
    text = re.sub(r"#\w+", " ", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def _tokens(title: str) -> set[str]:
    return {t for t in _normalise(title).split() if t not in _STOPWORDS and len(t) > 1}


def similar(a: str, b: str, threshold: float = 0.85) -> bool:
    """Fuzzy title match: near-identical text, high token overlap, or a short query inside a longer title."""
    na, nb = _normalise(a), _normalise(b)
    if not na or not nb:
        return False
    if na == nb or SequenceMatcher(None, na, nb).ratio() >= threshold:
        return True
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    if len(ta & tb) / len(ta | tb) >= 0.75:
        return True
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return len(short) >= 2 and short <= long_


def _haystack(item: TrendItem) -> str:
    meta = item.meta or {}
    parts = [item.title, item.category or ""]
    parts += [str(t) for t in meta.get("tags", []) or []]
    parts += [str(n.get("title", "")) for n in meta.get("news", []) or [] if isinstance(n, dict)]
    parts.append(str(meta.get("description", "")))
    return " ".join(parts).lower()


def keyword_hits(item: TrendItem, keywords: Iterable[str]) -> list[str]:
    hay = _haystack(item)
    hits = []
    for kw in keywords:
        if re.search(rf"(?<!\w){re.escape(kw.lower())}(?!\w)", hay):
            hits.append(kw)
    return hits


def recency_score(item: TrendItem, now: datetime) -> float:
    meta = item.meta or {}
    when = to_datetime(meta.get("published_at")) or to_datetime(meta.get("created_utc"))
    if when is None:
        return 0.5
    age_h = max(0.0, (now - when).total_seconds() / 3600)
    return round(0.5 ** (age_h / RECENCY_HALF_LIFE_H), 4)


def merge(
    *sources: Iterable[TrendItem],
    niche: str | Sequence[str] | None = None,
    include: str | Sequence[str] | None = None,
    exclude: str | Sequence[str] | None = None,
    niche_only: bool = False,
    limit: int | None = 50,
    now: datetime | None = None,
    similarity: float = 0.85,
) -> list[TrendItem]:
    """Merge items from several sources into one ranked list (scores rescaled to 0..1).

    raw = 0.65 * source score + 0.35 * recency (24 h half-life)
    then x (1 + niche boost) x (1 + 0.15 per extra source reporting the same topic).
    """
    now = now or datetime.now(timezone.utc)
    niche_kw = parse_keywords(niche)
    include_kw = parse_keywords(include)
    exclude_kw = parse_keywords(exclude)

    groups: list[list[TrendItem]] = []
    for item in (i for src in sources for i in src):
        if exclude_kw and keyword_hits(item, exclude_kw):
            continue
        for group in groups:
            if any(similar(item.title, other.title, similarity) for other in group):
                group.append(item)
                break
        else:
            groups.append([item])

    scored: list[tuple[float, TrendItem]] = []
    for group in groups:
        best = max(group, key=lambda i: i.score)
        group_sources = sorted({i.source for i in group})
        merged_meta: dict[str, Any] = dict(best.meta or {})
        tags: list[str] = []
        news: list[Any] = []
        for i in group:
            tags += [t for t in (i.meta or {}).get("tags", []) or [] if t not in tags]
            news += (i.meta or {}).get("news", []) or []
        if tags:
            merged_meta["tags"] = tags[:30]
        if news:
            merged_meta["news"] = news[:5]
        candidate = best.model_copy(update={"meta": merged_meta})
        if include_kw and not keyword_hits(candidate, include_kw):
            continue
        hits = keyword_hits(candidate, niche_kw) if niche_kw else []
        if niche_only and niche_kw and not hits:
            continue
        recency = max(recency_score(i, now) for i in group)
        base = SOURCE_WEIGHT * best.score + RECENCY_WEIGHT * recency
        niche_boost = min(NICHE_BOOST_MAX, NICHE_BOOST_PER_HIT * len(hits))
        raw = base * (1 + niche_boost) * (1 + CROSS_SOURCE_BONUS * (len(group_sources) - 1))
        merged_meta.update(
            {
                "sources": group_sources,
                "urls": [i.url for i in group if i.url],
                "niche_hits": hits,
                "radar": {"base": round(base, 4), "recency": recency, "raw": round(raw, 4)},
            }
        )
        scored.append((raw, candidate.model_copy(update={"meta": merged_meta})))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    top = scored[0][0] if scored else 1.0
    result = [item.model_copy(update={"score": round(raw / top, 4) if top else 0.0}) for raw, item in scored]
    return result[:limit] if limit else result


Fetcher = Callable[[str], list[TrendItem]]


def _default_fetchers() -> dict[str, Fetcher]:
    from postpilot.trends import google_trends, reddit, youtube

    return {
        "youtube": lambda region: youtube.fetch_trending(region=region),
        "google_trends": lambda region: google_trends.fetch_daily(geo=region),
        "reddit": lambda region: reddit.fetch_hot(region=region),
    }


def scan(
    sources: Sequence[str] = DEFAULT_SOURCES,
    *,
    niche: str | Sequence[str] | None = None,
    region: str | None = None,
    limit: int = 30,
    niche_only: bool = False,
    include: str | Sequence[str] | None = None,
    exclude: str | Sequence[str] | None = None,
    fetchers: dict[str, Fetcher] | None = None,
    now: datetime | None = None,
) -> RadarResult:
    """Fetch every requested source, keep going when one fails, and return merged results plus errors."""
    region = region or _common.setting("region", "IN")
    if niche is None:
        niche = _common.setting("niche", None)
    available = fetchers or _default_fetchers()
    batches: list[list[TrendItem]] = []
    errors: dict[str, str] = {}
    for name in sources:
        fetch = available.get(name)
        if fetch is None:
            errors[name] = "unknown source"
            continue
        try:
            batches.append(fetch(region))
        except TrendError as exc:
            errors[name] = str(exc)
    items = merge(
        *batches, niche=niche, include=include, exclude=exclude, niche_only=niche_only, limit=limit, now=now
    )
    return RadarResult(items=items, errors=errors)


_FORMATS_BY_SOURCE = {
    "youtube": ["youtube_long", "short"],
    "google_trends": ["reel", "short", "x_post"],
    "reddit": ["linkedin_post", "x_post"],
}
_ALLOWED_FORMATS = {"youtube_long", "short", "reel", "linkedin_post", "x_post", "facebook_post"}


def _why_now(item: TrendItem) -> str:
    meta = item.meta or {}
    sources = meta.get("sources") or [item.source]
    labels = {"youtube": "YouTube trending", "google_trends": "Google Trends", "reddit": "Reddit"}
    where = ", ".join(labels.get(s, s) for s in sources)
    detail = ""
    if meta.get("approx_traffic"):
        detail = f" with about {meta['approx_traffic']:,}+ searches"
    elif meta.get("views"):
        detail = f" with {meta['views']:,} views"
    elif meta.get("ups"):
        detail = f" with {meta['ups']:,} upvotes"
    region = item.region or "IN"
    return f"Trending on {where} in {region}{detail}."


def relevance(hits: Sequence[str], niche_kw: Sequence[str]) -> float:
    """0..1: share of niche keywords matched, where three matches (or all of them) count as 1."""
    if not hits or not niche_kw:
        return 0.0
    return round(min(1.0, len(set(hits)) / min(3, len(niche_kw))), 2)


def _rule_ideas(
    trends: Sequence[TrendItem], niche_kw: list[str], brand_notes: str, max_ideas: int
) -> list[TopicIdea]:
    ideas: list[TopicIdea] = []
    lens = niche_kw[0] if niche_kw else "our audience"
    tie_in = " ".join(brand_notes.split())[:160]
    for item in trends[:max_ideas]:
        hits = (item.meta or {}).get("niche_hits") or keyword_hits(item, niche_kw)
        if hits:
            angle = (
                f'Break down what "{item.title}" means for {hits[0]}, with a quick behind-the-scenes demo.'
            )
        else:
            angle = f'Take "{item.title}" and show how {lens} would turn it into a real-world experience.'
        if tie_in:
            angle += f" Tie it back to: {tie_in}"
        formats: list[str] = []
        for src in (item.meta or {}).get("sources") or [item.source]:
            formats += [f for f in _FORMATS_BY_SOURCE.get(src, ["reel"]) if f not in formats]
        ideas.append(
            TopicIdea(
                topic=item.title,
                angle=angle,
                why_now=_why_now(item),
                sources=[u for u in (item.meta or {}).get("urls", []) or ([item.url] if item.url else [])],
                formats=formats,
                niche_hits=list(hits),
                relevance=relevance(hits, niche_kw),
            )
        )
    return ideas


def _llm_ideas(
    client: Any, trends: Sequence[TrendItem], niche: str, brand_notes: str, max_ideas: int
) -> list[TopicIdea]:
    from postpilot.content import cleaner, llm, prompts
    from postpilot.textsafe import strip_hidden

    def _line(t: TrendItem) -> str:
        title = " ".join(strip_hidden(t.title).split())[:200].replace("<", "(").replace(">", ")")
        return f"{t.source} | {title} | {t.score:.2f}"

    lines = "\n".join(_line(t) for t in trends[:25])
    niche_kw = parse_keywords(niche)
    reply = llm.complete(
        client,
        prompts.IDEAS_SYSTEM,
        prompts.IDEAS_USER.format(
            niche=niche or "general",
            brand_notes=brand_notes or "none",
            max_ideas=max_ideas,
            trend_lines=lines,
        ),
    )
    data = llm.parse_json(reply)
    if isinstance(data, dict):
        data = data.get("ideas", [])
    if not isinstance(data, list):
        raise ValueError("expected a JSON list of ideas")
    url_by_title = {t.title.lower(): (t.meta or {}).get("urls") or ([t.url] if t.url else []) for t in trends}
    ideas = []
    for raw in data[:max_ideas]:
        if not isinstance(raw, dict) or not raw.get("topic"):
            continue
        topic = str(raw["topic"]).strip()
        sources = [str(s) for s in raw.get("sources", []) if isinstance(s, str)] or url_by_title.get(
            topic.lower(), []
        )
        hits = keyword_hits(TrendItem(source="idea", title=topic), niche_kw) if niche_kw else []
        ideas.append(
            TopicIdea(
                niche_hits=hits,
                relevance=relevance(hits, niche_kw),
                topic=cleaner.clean_text(topic, max_emojis=0),
                angle=cleaner.clean_text(str(raw.get("angle", "")), max_emojis=0),
                why_now=cleaner.clean_text(str(raw.get("why_now", "")), max_emojis=0),
                sources=sources,
                formats=[f for f in raw.get("formats", []) if f in _ALLOWED_FORMATS] or ["reel"],
            )
        )
    if not ideas:
        raise ValueError("model returned no usable ideas")
    return ideas


def ideas_from_trends(
    trends: Sequence[TrendItem],
    niche: str | Sequence[str] | None = None,
    brand_notes: str = "",
    *,
    max_ideas: int = 5,
    client: Any = None,
    use_llm: bool | None = None,
    niche_only: bool = False,
) -> list[TopicIdea]:
    """Turn trends into content ideas.

    Rule-based by default. If an Anthropic client is passed, or the `ai` extra and a key are
    available (use_llm=None), the model writes the ideas; any model failure falls back to rules.
    Each idea carries ``niche_hits`` and a 0..1 ``relevance``. ``niche_only`` drops trends that
    match none of your niche keywords before any idea is written.
    """
    from postpilot.content import llm

    niche_kw = parse_keywords(niche)
    ordered = sorted(trends, key=lambda t: t.score, reverse=True)
    if niche_only and niche_kw:
        ordered = [t for t in ordered if (t.meta or {}).get("niche_hits") or keyword_hits(t, niche_kw)]
    if niche_kw:
        ordered.sort(
            key=lambda t: len((t.meta or {}).get("niche_hits") or keyword_hits(t, niche_kw)) > 0, reverse=True
        )
    resolved = llm.resolve_client(client, use_llm)
    if resolved is not None and ordered:
        try:
            return _llm_ideas(resolved, ordered, ", ".join(niche_kw), brand_notes, max_ideas)
        except Exception:
            if use_llm:
                raise
    return _rule_ideas(ordered, niche_kw, brand_notes, max_ideas)
