"""A/B experiment log for titles, thumbnails, captions and hooks, with significance math.

Use real audience data only: either the platform's own split test (YouTube Studio's
"Test & Compare" for thumbnails/titles, Meta's A/B tests) or two comparable posts.
Never inflate a variant with bought or bot engagement - it makes the test meaningless
and breaks every platform's terms.

Statistics: a two-sided two-proportion z-test on conversions / impressions (for example
clicks / impressions = CTR). Checking results repeatedly and stopping at the first
"significant" read inflates false positives, so the recommendation also requires a
minimum sample per variant, estimated up front from the minimum lift you care about.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from postpilot.models import Platform

Kind = Literal["title", "thumbnail", "caption", "hook", "posting_time", "other"]


class Variant(BaseModel):
    name: str
    description: str = ""
    impressions: int = Field(0, ge=0)
    conversions: int = Field(0, ge=0)  # clicks, views, likes... whatever the metric counts

    @property
    def rate(self) -> float:
        return self.conversions / self.impressions if self.impressions else 0.0


class Experiment(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    name: str
    kind: Kind = "title"
    platform: Platform
    metric: str = "CTR (clicks / impressions)"
    hypothesis: str = ""
    variants: list[Variant]
    min_lift: float = 0.10  # smallest relative lift worth acting on (10%)
    alpha: float = 0.05
    power: float = 0.8
    status: Literal["running", "concluded"] = "running"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    concluded_at: datetime | None = None
    winner: str | None = None
    notes: str = ""


class Analysis(BaseModel):
    experiment_id: str
    control: str
    challenger: str
    control_rate: float
    challenger_rate: float
    lift: float | None  # relative, challenger vs control
    z: float
    p_value: float
    significant: bool
    needed_per_variant: int
    enough_data: bool
    recommendation: str


def _norm_cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2))


def _norm_ppf(p: float) -> float:
    """Inverse normal CDF (Acklam's rational approximation, |error| < 1.2e-9)."""
    if not 0 < p < 1:
        raise ValueError("p must be in (0, 1)")
    a = [
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    ]
    b = [
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    ]
    c = [
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    ]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    lo, hi = 0.02425, 1 - 0.02425
    if p < lo:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1
        )
    if p > hi:
        return -_norm_ppf(1 - p)
    q = p - 0.5
    r = q * q
    return (
        (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
        * q
        / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    )


def two_proportion_ztest(x1: int, n1: int, x2: int, n2: int) -> tuple[float, float]:
    """Two-sided pooled z-test for p2 vs p1. Returns (z, p_value)."""
    if n1 <= 0 or n2 <= 0:
        raise ValueError("Both groups need impressions")
    if not (0 <= x1 <= n1 and 0 <= x2 <= n2):
        raise ValueError("Conversions must be between 0 and impressions")
    p1, p2 = x1 / n1, x2 / n2
    pooled = (x1 + x2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if se == 0:
        return 0.0, 1.0
    z = (p2 - p1) / se
    return z, 2 * (1 - _norm_cdf(abs(z)))


def sample_size_per_variant(
    base_rate: float, min_lift: float, alpha: float = 0.05, power: float = 0.8
) -> int:
    """Impressions per variant to detect a relative ``min_lift`` over ``base_rate``."""
    if not 0 < base_rate < 1 or min_lift <= 0:
        return 0
    p1, p2 = base_rate, min(base_rate * (1 + min_lift), 0.9999)
    za, zb = _norm_ppf(1 - alpha / 2), _norm_ppf(power)
    pbar = (p1 + p2) / 2
    num = (za * math.sqrt(2 * pbar * (1 - pbar)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p2 - p1) ** 2)


def analyze(exp: Experiment, control: str | None = None) -> Analysis:
    """Compare the best challenger against the control (first variant unless named)."""
    if len(exp.variants) < 2:
        raise ValueError("An experiment needs at least two variants")
    by_name = {v.name: v for v in exp.variants}
    ctrl = by_name[control] if control else exp.variants[0]
    others = [v for v in exp.variants if v.name != ctrl.name]
    chal = max(others, key=lambda v: v.rate)
    z, p = (
        two_proportion_ztest(ctrl.conversions, ctrl.impressions, chal.conversions, chal.impressions)
        if (ctrl.impressions and chal.impressions)
        else (0.0, 1.0)
    )
    alpha = exp.alpha / len(others)  # Bonferroni when several challengers
    needed = sample_size_per_variant(ctrl.rate or chal.rate, exp.min_lift, alpha, exp.power)
    enough = min(ctrl.impressions, chal.impressions) >= needed > 0
    significant = p < alpha
    lift = (chal.rate - ctrl.rate) / ctrl.rate if ctrl.rate else None
    lift_txt = f"{lift * 100:+.1f}%" if lift is not None else "n/a"
    if not ctrl.impressions or not chal.impressions:
        rec = "Collect data first: every variant needs impressions."
    elif not enough:
        more = needed - min(ctrl.impressions, chal.impressions)
        rec = (
            f"Keep running. Need about {needed:,} impressions per variant to detect a "
            f"{exp.min_lift * 100:.0f}% lift; {more:,} more on the smaller variant. Don't stop early."
        )
    elif significant and lift is not None and lift > 0:
        rec = f"Ship '{chal.name}': {lift_txt} vs '{ctrl.name}' (p={p:.4f})."
    elif significant:
        rec = f"Keep '{ctrl.name}': the challenger is worse ({lift_txt}, p={p:.4f})."
    else:
        rec = f"No reliable difference ({lift_txt}, p={p:.3f}). Keep '{ctrl.name}' or test a bolder change."
    return Analysis(
        experiment_id=exp.id,
        control=ctrl.name,
        challenger=chal.name,
        control_rate=round(ctrl.rate, 6),
        challenger_rate=round(chal.rate, 6),
        lift=lift,
        z=round(z, 4),
        p_value=round(p, 6),
        significant=significant,
        needed_per_variant=needed,
        enough_data=enough,
        recommendation=rec,
    )


def _default_path() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home() / "experiments.json"


class ExperimentLog:
    """JSON-file log of experiments (``POSTPILOT_HOME/experiments.json`` by default)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else _default_path()

    def _load(self) -> dict[str, Experiment]:
        if not self.path.is_file():
            return {}
        raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        return {k: Experiment.model_validate(v) for k, v in raw.items()}

    def _save(self, data: dict[str, Experiment]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({k: v.model_dump(mode="json") for k, v in data.items()}, indent=2)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".experiments-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp, self.path)

    def add(self, exp: Experiment) -> Experiment:
        data = self._load()
        if exp.id in data:
            raise ValueError(f"Experiment {exp.id} already exists")
        if len({v.name for v in exp.variants}) != len(exp.variants):
            raise ValueError("Variant names must be unique")
        data[exp.id] = exp
        self._save(data)
        return exp

    def get(self, exp_id: str) -> Experiment:
        data = self._load()
        if exp_id not in data:
            raise KeyError(f"No experiment {exp_id}")
        return data[exp_id]

    def list(self, status: str | None = None) -> list[Experiment]:
        items = sorted(self._load().values(), key=lambda e: e.created_at)
        return [e for e in items if status is None or e.status == status]

    def record(self, exp_id: str, variant: str, impressions: int, conversions: int) -> Experiment:
        """Set a variant's cumulative totals (as read from the platform)."""
        if conversions > impressions or impressions < 0 or conversions < 0:
            raise ValueError("Need 0 <= conversions <= impressions")
        data = self._load()
        exp = data.get(exp_id)
        if exp is None:
            raise KeyError(f"No experiment {exp_id}")
        for v in exp.variants:
            if v.name == variant:
                v.impressions, v.conversions = impressions, conversions
                break
        else:
            raise KeyError(f"No variant {variant!r} in {exp_id}")
        self._save(data)
        return exp

    def analyze(self, exp_id: str) -> Analysis:
        return analyze(self.get(exp_id))

    def conclude(self, exp_id: str, winner: str | None = None, notes: str = "") -> Experiment:
        data = self._load()
        exp = data[exp_id]
        if winner is None:
            result = analyze(exp)
            if result.enough_data and result.significant:
                winner = result.challenger if (result.lift or 0) > 0 else result.control
        exp.status, exp.winner, exp.notes = "concluded", winner, notes or exp.notes
        exp.concluded_at = datetime.now(timezone.utc)
        self._save(data)
        return exp
