"""Social listening: brand and competitor mentions from public data, read through official APIs.

Sources:

* YouTube ``search.list`` for each term (public videos; 100 quota units per term).
* Reddit search through your own Reddit app (app-only OAuth), if you stored its keys.
* RSS or Atom feeds you list in ``listening_feeds`` (for example Google Alerts RSS feeds).

Each mention gets a lexicon sentiment score from -1 to 1 (optionally refined by Claude).
A crisis flag fires when negative mentions in the last 24 hours spike against the
period's daily average. The output is a Markdown report.

This module only reads. It never posts, comments, likes, follows or messages anyone.
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

Label = Literal["positive", "neutral", "negative"]
MAX_TERMS = 10
MAX_FEEDS = 20

POSITIVE = frozenset(
    """amazing awesome beautiful best brilliant clean cool creative excellent fantastic fun genius gorgeous
    great happy impressed impressive incredible innovative inspiring love loved lovely nice outstanding
    perfect premium professional recommend reliable smooth stunning superb thanks wonderful wow""".split()
)
NEGATIVE = frozenset(
    """angry annoying awful bad boring broke broken cancel cheat cheated complaint crash danger dangerous
    delay delayed disappointed disappointing disaster fail failed failure fake fraud hate horrible injured
    injury issue lawsuit late lie lied lost mess poor problem refund rude scam slow sue terrible threat
    ugly unsafe useless waste worst wrong""".split()
)
NEGATORS = frozenset(
    {"not", "no", "never", "dont", "don't", "isn't", "wasn't", "aren't", "cant", "can't", "won't"}
)
_WORD_RE = re.compile(r"[a-z']+")


class Mention(BaseModel):
    source: str  # youtube, reddit, rss
    term: str
    title: str
    text: str = ""
    url: str | None = None
    author: str = ""
    published_at: datetime | None = None
    sentiment: float = 0.0
    label: Label = "neutral"
    competitor: bool = False


class ListeningReport(BaseModel):
    generated_at: datetime
    days: int
    terms: list[str]
    competitors: list[str]
    mentions: list[Mention]
    by_source: dict[str, int]
    by_label: dict[str, int]
    share_of_voice: dict[str, int]
    crisis: bool
    crisis_reason: str = ""
    errors: dict[str, str] = Field(default_factory=dict)


def sentiment(text: str) -> tuple[float, Label]:
    """Lexicon score in -1..1. A negator within two words flips a word's polarity."""
    words = _WORD_RE.findall((text or "").lower())
    score = 0
    hits = 0
    for i, w in enumerate(words):
        pol = 1 if w in POSITIVE else -1 if w in NEGATIVE else 0
        if not pol:
            continue
        if any(x in NEGATORS for x in words[max(0, i - 2) : i]):
            pol = -pol
        score += pol
        hits += 1
    value = score / hits if hits else 0.0
    label: Label = "positive" if value > 0.2 else "negative" if value < -0.2 else "neutral"
    return round(value, 3), label


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- sources


def youtube_mentions(terms: list[str], days: int, service: Any = None, per_term: int = 25) -> list[Mention]:
    if service is None:
        from postpilot.trends.youtube import build_service

        service = build_service()
    after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for term in terms:
        res = (
            service.search()
            .list(
                part="snippet",
                q=term,
                type="video",
                order="date",
                publishedAfter=after,
                maxResults=max(1, min(per_term, 50)),
            )
            .execute(num_retries=2)
        )
        for it in res.get("items", []):
            sn = it.get("snippet") or {}
            vid = (it.get("id") or {}).get("videoId")
            out.append(
                Mention(
                    source="youtube",
                    term=term,
                    title=str(sn.get("title", "")),
                    text=str(sn.get("description", ""))[:500],
                    url=f"https://www.youtube.com/watch?v={vid}" if vid else None,
                    author=str(sn.get("channelTitle", "")),
                    published_at=_parse_time(sn.get("publishedAt")),
                )
            )
    return out


def reddit_mentions(terms: list[str], days: int, client: Any = None, per_term: int = 25) -> list[Mention]:
    from postpilot.trends.reddit import RedditClient

    window = "day" if days <= 1 else "week" if days <= 7 else "month" if days <= 31 else "year"
    own = client is None
    client = client or RedditClient()
    out = []
    try:
        for term in terms:
            for post in client.search(f'"{term}"', per_term, window):
                if post.get("over_18"):
                    continue
                link = post.get("permalink")
                out.append(
                    Mention(
                        source="reddit",
                        term=term,
                        title=str(post.get("title", "")),
                        text=str(post.get("selftext", ""))[:500],
                        url=f"https://www.reddit.com{link}" if link else None,
                        author=f"r/{post.get('subreddit', '')}",
                        published_at=_parse_time(post.get("created_utc")),
                    )
                )
    finally:
        if own:
            client.close()
    return out


def rss_mentions(feeds: list[str], terms: list[str], http: Any = None) -> list[Mention]:
    """Entries from the given feeds. Entries that name no term are kept under the feed's own name
    (Google Alerts feeds are already filtered by their query)."""
    import feedparser
    import httpx

    from postpilot.trends._common import DEFAULT_TIMEOUT, request_with_retry

    own = http is None
    client = http or httpx.Client(timeout=DEFAULT_TIMEOUT, follow_redirects=False)
    out = []
    try:
        for url in feeds[:MAX_FEEDS]:
            if not url.lower().startswith(("https://", "http://")):
                continue
            feed = feedparser.parse(request_with_retry(client, "GET", url).text)
            for e in feed.entries:
                title = re.sub(r"<[^>]+>", "", str(e.get("title", "")))
                summary = re.sub(r"<[^>]+>", "", str(e.get("summary", "")))[:500]
                blob = f"{title} {summary}".lower()
                term = next((t for t in terms if t.lower() in blob), "feed")
                parsed = e.get("published_parsed") or e.get("updated_parsed")
                stamp = calendar.timegm(parsed) if parsed else None
                out.append(
                    Mention(
                        source="rss",
                        term=term,
                        title=title,
                        text=summary,
                        url=e.get("link"),
                        published_at=_parse_time(stamp) if stamp is not None else None,
                    )
                )
    finally:
        if own:
            client.close()
    return out


# ---------------------------------------------------------------- analysis


def llm_sentiment(mentions: list[Mention], client: Any = None) -> bool:
    """Refine labels with Claude when a key is stored. Returns True if it ran."""
    from postpilot.content.llm import complete, parse_json, resolve_client

    llm = resolve_client(client, None)
    if llm is None or not mentions:
        return False
    for start in range(0, len(mentions), 40):
        batch = mentions[start : start + 40]
        body = "\n".join(f"{i + 1}. {m.title} {m.text[:300]}" for i, m in enumerate(batch))
        reply = complete(
            llm,
            "Label the sentiment of each numbered public mention toward the brand or product it names: "
            "positive, neutral or negative. Return only a JSON array of labels in order.",
            body,
            max_tokens=800,
        )
        try:
            labels = parse_json(reply)
        except ValueError:
            continue
        if isinstance(labels, list) and len(labels) == len(batch):
            for m, lab in zip(batch, labels, strict=True):
                if lab in ("positive", "neutral", "negative"):
                    m.label = lab
                    m.sentiment = {"positive": 1.0, "neutral": 0.0, "negative": -1.0}[lab]
    return True


def crisis_check(
    mentions: list[Mention], days: int, now: datetime, min_negative: int = 5, spike_ratio: float = 3.0
) -> tuple[bool, str]:
    """Flag when negative mentions in the last 24 hours reach ``min_negative`` and are at least
    ``spike_ratio`` times the period's daily average."""
    cutoff = now - timedelta(hours=24)
    neg = [
        (m, m.published_at)
        for m in mentions
        if m.label == "negative" and not m.competitor and m.published_at is not None
    ]
    recent = [m for m, when in neg if when >= cutoff]
    older = [m for m, when in neg if when < cutoff]
    baseline = len(older) / max(days - 1, 1)
    if len(recent) >= min_negative and len(recent) >= spike_ratio * max(baseline, 1.0):
        return True, (
            f"{len(recent)} negative mentions in the last 24 hours against a daily average of "
            f"{baseline:.1f}. Pause scheduled posts and tell the team before replying."
        )
    return False, ""


def scan(
    terms: list[str] | None = None,
    competitors: list[str] | None = None,
    days: int = 7,
    sources: Iterable[str] = ("youtube", "reddit", "rss"),
    feeds: list[str] | None = None,
    fetchers: dict[str, Callable[[list[str], int], list[Mention]]] | None = None,
    use_llm: bool = False,
    now: datetime | None = None,
) -> ListeningReport:
    """Collect mentions of ``terms`` (default: listening_terms, else brand_name) and competitors."""
    from postpilot.secrets import redact

    settings = _settings()
    now = now or datetime.now(timezone.utc)
    days = max(1, min(days, 30))
    if terms is None:
        terms = list(getattr(settings, "listening_terms", []) or [])
        brand = (getattr(settings, "brand_name", "") or "").strip()
        if not terms and brand:
            terms = [brand]
    if competitors is None:
        kit = getattr(settings, "brand_kit", None)
        competitors = [c.lstrip("@") for c in (getattr(kit, "competitors", None) or [])]
    terms = [t.strip() for t in terms if t.strip()][:MAX_TERMS]
    competitors = [c.strip() for c in competitors if c.strip()][:MAX_TERMS]
    if not terms:
        raise ValueError(
            "Nothing to listen for: pass terms or set listening_terms / brand_name in config.toml."
        )
    feeds = list(feeds if feeds is not None else getattr(settings, "listening_feeds", []) or [])
    all_terms = terms + competitors
    default: dict[str, Callable[[list[str], int], list[Mention]]] = {
        "youtube": lambda t, d: youtube_mentions(t, d),
        "reddit": lambda t, d: reddit_mentions(t, d),
        "rss": lambda t, d: rss_mentions(feeds, t) if feeds else [],
    }
    fetchers = {**default, **(fetchers or {})}
    mentions: list[Mention] = []
    errors: dict[str, str] = {}
    for name in sources:
        fn = fetchers.get(name)
        if fn is None:
            errors[name] = "unknown source"
            continue
        try:
            mentions.extend(fn(all_terms, days))
        except Exception as exc:  # noqa: BLE001 - one source failing must not hide the rest
            errors[name] = redact(str(exc))[:200]
    seen: set[str] = set()
    unique = []
    cutoff = now - timedelta(days=days)
    comp_lower = {c.lower() for c in competitors}
    for m in mentions:
        key = m.url or f"{m.source}:{m.title}"
        if key in seen or (m.published_at and m.published_at < cutoff):
            continue
        seen.add(key)
        m.competitor = m.term.lower() in comp_lower
        m.sentiment, m.label = sentiment(f"{m.title} {m.text}")
        unique.append(m)
    if use_llm:
        llm_sentiment(unique)
    flag, reason = crisis_check(unique, days, now)
    unique.sort(key=lambda m: m.published_at or cutoff, reverse=True)
    return ListeningReport(
        generated_at=now,
        days=days,
        terms=terms,
        competitors=competitors,
        mentions=unique,
        by_source=dict(Counter(m.source for m in unique)),
        by_label=dict(Counter(m.label for m in unique if not m.competitor)),
        share_of_voice=dict(Counter(m.term for m in unique if m.term in all_terms)),
        crisis=flag,
        crisis_reason=reason,
        errors=errors,
    )


def _settings() -> Any:
    try:
        from postpilot.config import get_settings

        return get_settings()
    except Exception:  # noqa: BLE001
        return None


def _md(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>|])", r"\\\1", text.replace("\n", " ")).strip()


def to_markdown(report: ListeningReport, top: int = 10) -> str:
    lines = [f"# Listening report, last {report.days} days", ""]
    lines.append(f"Generated {report.generated_at:%Y-%m-%d %H:%M} UTC. Terms: {', '.join(report.terms)}.")
    if report.competitors:
        lines.append(f"Competitors: {', '.join(report.competitors)}.")
    lines.append("")
    if report.crisis:
        lines += ["## Crisis alert", "", report.crisis_reason, ""]
    own = [m for m in report.mentions if not m.competitor]
    lines += ["## Summary", "", f"- Mentions of you: {len(own)}"]
    for label in ("positive", "neutral", "negative"):
        lines.append(f"- {label.capitalize()}: {report.by_label.get(label, 0)}")
    if report.by_source:
        lines.append("- By source: " + ", ".join(f"{k} {v}" for k, v in sorted(report.by_source.items())))
    if report.share_of_voice:
        total = sum(report.share_of_voice.values()) or 1
        lines += ["", "## Share of voice", "", "| Term | Mentions | Share |", "|---|---:|---:|"]
        for term, n in sorted(report.share_of_voice.items(), key=lambda kv: -kv[1]):
            lines.append(f"| {_md(term)} | {n} | {n / total:.0%} |")
    negatives = [m for m in own if m.label == "negative"][:top]
    if negatives:
        lines += ["", "## Negative mentions to read first", ""]
        for m in negatives:
            link = f" ({m.url})" if m.url else ""
            lines.append(f"- [{m.source}] {_md(m.title)}{link}")
    positives = [m for m in own if m.label == "positive"][:top]
    if positives:
        lines += ["", "## Positive mentions", ""]
        lines += [f"- [{m.source}] {_md(m.title)}" + (f" ({m.url})" if m.url else "") for m in positives]
    if report.errors:
        lines += ["", "## Sources skipped", ""]
        lines += [f"- {k}: {_md(v)}" for k, v in sorted(report.errors.items())]
    lines += [
        "",
        "This report only reads public data. Reply to people yourself, or queue replies for approval.",
    ]
    return "\n".join(lines) + "\n"
