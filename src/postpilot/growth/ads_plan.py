"""Draft-only paid social plans: objective, audience, budget split, creative variants, UTM links.

This module never calls an ads API, never logs in to an ads manager and never spends money.
It writes a plan (JSON and Markdown) for a person to review and then set up by hand in
Meta Ads Manager, LinkedIn Campaign Manager, Google Ads (YouTube) or X Ads.

UTM links: every creative gets its own ``utm_content`` so results can be traced back to
the exact variant in your web analytics.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, Field, field_validator

from postpilot.errors import PostPilotError
from postpilot.models import Platform

Objective = Literal["awareness", "traffic", "engagement", "leads", "video_views", "conversions"]

SPLITS: dict[str, dict[Platform, float]] = {
    "awareness": {Platform.YOUTUBE: 0.35, Platform.INSTAGRAM: 0.35, Platform.FACEBOOK: 0.2, Platform.X: 0.1},
    "video_views": {Platform.YOUTUBE: 0.5, Platform.INSTAGRAM: 0.3, Platform.FACEBOOK: 0.2},
    "traffic": {Platform.INSTAGRAM: 0.3, Platform.FACEBOOK: 0.3, Platform.LINKEDIN: 0.25, Platform.X: 0.15},
    "engagement": {Platform.INSTAGRAM: 0.45, Platform.FACEBOOK: 0.3, Platform.X: 0.25},
    "leads": {
        Platform.LINKEDIN: 0.45,
        Platform.INSTAGRAM: 0.25,
        Platform.FACEBOOK: 0.2,
        Platform.YOUTUBE: 0.1,
    },
    "conversions": {
        Platform.FACEBOOK: 0.35,
        Platform.INSTAGRAM: 0.35,
        Platform.YOUTUBE: 0.2,
        Platform.LINKEDIN: 0.1,
    },
}
FORMATS: dict[Platform, str] = {
    Platform.YOUTUBE: "in-stream video (15-30 s) or Shorts ad",
    Platform.INSTAGRAM: "Reel (9:16) or carousel",
    Platform.FACEBOOK: "Reel or feed video (4:5)",
    Platform.LINKEDIN: "single image or document ad",
    Platform.X: "promoted video post",
}
WATCH: dict[str, str] = {
    "awareness": "reach, frequency (keep under 3 a week), cost per 1,000 people reached",
    "video_views": "3-second and ThruPlay views, average watch time, cost per view",
    "traffic": "link clicks, landing-page views, cost per landing-page view, bounce rate (UTM)",
    "engagement": "saves, shares and comments per 1,000 impressions",
    "leads": "leads, cost per lead, lead quality from sales follow-up",
    "conversions": "conversions by utm_content, cost per conversion, return on ad spend",
}
CTAS: dict[str, str] = {
    "awareness": "Learn more",
    "video_views": "Watch now",
    "traffic": "Learn more",
    "engagement": "See more",
    "leads": "Get a quote",
    "conversions": "Book now",
}
_SLUG_RE = re.compile(r"[^a-z0-9]+")
MIN_DAILY = 100.0  # below about this per platform per day, delivery is too thin to learn anything


class AdsPlanError(PostPilotError, ValueError):
    """Raised for invalid plan input."""


def slug(value: str) -> str:
    return _SLUG_RE.sub("_", value.lower()).strip("_")[:60]


def utm(
    url: str, source: str, medium: str, campaign: str, content: str | None = None, term: str | None = None
) -> str:
    """``url`` with UTM parameters. Existing query parameters stay; existing utm_* values are replaced."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise AdsPlanError("UTM links need a full http(s) URL, e.g. https://example.com/page")
    tags = {
        "utm_source": source,
        "utm_medium": medium,
        "utm_campaign": campaign,
        "utm_content": content,
        "utm_term": term,
    }
    clean = {k: slug(v) for k, v in tags.items() if v}
    if not all(clean.get(k) for k in ("utm_source", "utm_medium", "utm_campaign")):
        raise AdsPlanError("utm source, medium and campaign must not be empty")
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.startswith("utm_")]
    query += list(clean.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


class Audience(BaseModel):
    locations: list[str] = Field(default_factory=lambda: ["India"])
    age_min: int = Field(25, ge=18, le=65)
    age_max: int = Field(55, ge=18, le=65)
    languages: list[str] = Field(default_factory=lambda: ["English"])
    interests: list[str] = Field(default_factory=list)
    job_titles: list[str] = Field(default_factory=list)  # LinkedIn
    notes: str = ""


class CreativeVariant(BaseModel):
    id: str
    platform: Platform
    format: str
    hook: str
    primary_text: str
    headline: str
    cta: str
    landing_url: str


class PlatformBudget(BaseModel):
    platform: Platform
    share: float
    total: float
    daily: float


class AdsPlan(BaseModel):
    name: str
    status: Literal["draft"] = "draft"
    objective: Objective
    currency: str = "INR"
    total_budget: float
    duration_days: int
    start: date | None = None
    audience: Audience
    budgets: list[PlatformBudget]
    variants: list[CreativeVariant]
    metrics_to_watch: str
    test_plan: list[str]
    compliance: list[str]
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("currency")
    @classmethod
    def _currency(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Z]{3}", value):
            raise ValueError("currency must be a 3-letter code such as INR, AED or USD")
        return value


def draft_plan(
    objective: Objective,
    total_budget: float,
    duration_days: int,
    landing_url: str,
    hooks: list[str],
    platforms: list[Platform | str] | None = None,
    audience: Audience | None = None,
    campaign: str | None = None,
    brand_name: str = "",
    offer: str = "",
    currency: str = "INR",
    split: dict[Platform | str, float] | None = None,
    start: date | None = None,
) -> AdsPlan:
    """Build a draft plan. ``hooks`` are the opening lines to test (one variant per hook per platform)."""
    from postpilot.content.cleaner import clean_text

    if objective not in SPLITS:
        raise AdsPlanError(f"objective must be one of {', '.join(SPLITS)}")
    if total_budget <= 0 or not 1 <= duration_days <= 90:
        raise AdsPlanError("Budget must be positive and the duration 1 to 90 days.")
    hooks = [h.strip() for h in hooks if h.strip()][:5]
    if not hooks:
        raise AdsPlanError("Give at least one hook (the first line people see) to build creative variants.")
    weights = {Platform(k): float(v) for k, v in (split or {}).items()} or dict(SPLITS[objective])
    if platforms:
        wanted = [Platform(p) for p in platforms]
        weights = {p: weights.get(p, 1.0 / len(wanted)) for p in wanted}
    if any(v < 0 for v in weights.values()) or not sum(weights.values()):
        raise AdsPlanError("Budget split weights must be positive.")
    total_w = sum(weights.values())
    name = campaign or f"{slug(brand_name) or 'brand'}_{objective}_{date.today():%Y%m}"
    camp = slug(name)
    budgets = []
    warnings = []
    for plat, w in sorted(weights.items(), key=lambda kv: -kv[1]):
        amount = round(total_budget * w / total_w, 2)
        daily = round(amount / duration_days, 2)
        budgets.append(PlatformBudget(platform=plat, share=round(w / total_w, 4), total=amount, daily=daily))
        if currency == "INR" and daily < MIN_DAILY:
            warnings.append(
                f"{plat.value}: {daily:.0f} {currency} a day is too little to learn from; "
                "drop a platform or raise the budget."
            )
    cta = CTAS[objective]
    variants = []
    for b in budgets:
        for i, hook in enumerate(hooks, start=1):
            vid = f"{b.platform.value[:2]}{i:02d}"
            body = f"{hook} {offer}".strip() if offer else hook
            variants.append(
                CreativeVariant(
                    id=vid,
                    platform=b.platform,
                    format=FORMATS[b.platform],
                    hook=clean_text(hook, max_emojis=1),
                    primary_text=clean_text(body, max_emojis=1),
                    headline=clean_text(
                        (brand_name + ": " if brand_name else "") + hook.split(".")[0], max_emojis=0
                    )[:40],
                    cta=cta,
                    landing_url=utm(landing_url, b.platform.value, "paid_social", camp, content=vid),
                )
            )
    test_plan = [
        f"Run all {len(hooks)} hook(s) per platform for the first 3 to 4 days with equal budget.",
        "Then move most of the budget to the variant with the best cost per result; keep one challenger.",
        "Change one thing at a time (hook, visual or audience) so you know what made the difference.",
        "Judge variants on the same metric and only after each has about 1,000 impressions or more.",
    ]
    compliance = [
        "Every ad shows 'Ad' or 'Sponsored' automatically; influencer or employee posts boosted as ads "
        "still need an upfront ASCI label (#Ad, Collaboration, Employee).",
        "Claims (numbers, 'first', 'only', 'best') need proof on file before launch (ASCI chapter I).",
        "If a creative uses realistic AI-made people or scenes, label it as AI-made on every platform.",
        "Meta: housing, jobs, credit and political ads need a Special Ad Category and limited targeting.",
        "Nothing in this plan has been sent to any ads platform; set it up and approve spend yourself.",
    ]
    return AdsPlan(
        name=name,
        objective=objective,
        currency=currency,
        total_budget=round(total_budget, 2),
        duration_days=duration_days,
        start=start,
        audience=audience or Audience(),
        budgets=budgets,
        variants=variants,
        metrics_to_watch=WATCH[objective],
        test_plan=test_plan,
        compliance=compliance,
        warnings=warnings,
    )


def _md(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>|])", r"\\\1", str(text).replace("\n", " "))


def to_markdown(plan: AdsPlan) -> str:
    a = plan.audience
    lines = [
        f"# Paid social plan (DRAFT): {_md(plan.name)}",
        "",
        "Status: draft for human review. No ads were created and no money was spent.",
        "",
        f"- Objective: {plan.objective}",
        f"- Budget: {plan.total_budget:,.0f} {plan.currency} over {plan.duration_days} days"
        + (f", starting {plan.start.isoformat()}" if plan.start else ""),
        f"- Audience: {', '.join(a.locations)}; ages {a.age_min}-{a.age_max}; {', '.join(a.languages)}"
        + (f"; interests: {', '.join(a.interests)}" if a.interests else "")
        + (f"; job titles: {', '.join(a.job_titles)}" if a.job_titles else ""),
        f"- Watch: {plan.metrics_to_watch}",
        "",
        "## Budget split",
        "",
        "| Platform | Share | Total | Per day |",
        "|---|---:|---:|---:|",
    ]
    for b in plan.budgets:
        lines.append(f"| {b.platform.value} | {b.share:.0%} | {b.total:,.0f} | {b.daily:,.0f} |")
    lines += [
        "",
        "## Creative variants",
        "",
        "| ID | Platform | Format | Hook | CTA | Link |",
        "|---|---|---|---|---|---|",
    ]
    for v in plan.variants:
        lines.append(
            f"| {v.id} | {v.platform.value} | {_md(v.format)} | {_md(v.hook)} | {v.cta} | {v.landing_url} |"
        )
    lines += ["", "## Test plan", "", *[f"- {t}" for t in plan.test_plan]]
    lines += ["", "## Compliance checks", "", *[f"- {c}" for c in plan.compliance]]
    if plan.warnings:
        lines += ["", "## Warnings", "", *[f"- {w}" for w in plan.warnings]]
    return "\n".join(lines) + "\n"


def save_plan(plan: AdsPlan, folder: Path | str) -> tuple[Path, Path]:
    """Write ``<name>.json`` and ``<name>.md`` into ``folder``."""
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    stem = slug(plan.name) or "ads_plan"
    js, md = out / f"{stem}.json", out / f"{stem}.md"
    js.write_text(json.dumps(plan.model_dump(mode="json"), indent=2), encoding="utf-8")
    md.write_text(to_markdown(plan), encoding="utf-8")
    return js, md
