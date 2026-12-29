import math

import pytest

from postpilot.growth.experiments import (
    Experiment,
    ExperimentLog,
    Variant,
    _norm_ppf,
    analyze,
    sample_size_per_variant,
    two_proportion_ztest,
)


def exp(a=(10000, 200), b=(10000, 260), **kw):
    return Experiment(
        name="Thumbnail test",
        kind="thumbnail",
        platform="youtube",
        variants=[
            Variant(name="A", impressions=a[0], conversions=a[1]),
            Variant(name="B", impressions=b[0], conversions=b[1]),
        ],
        **kw,
    )


def test_ztest_matches_hand_calculation():
    z, p = two_proportion_ztest(200, 10000, 260, 10000)
    pooled = 460 / 20000
    expected = (0.026 - 0.02) / math.sqrt(pooled * (1 - pooled) * (2 / 10000))
    assert z == pytest.approx(expected) and z == pytest.approx(2.8303, abs=1e-3)
    assert p == pytest.approx(0.00468, abs=2e-4)
    z2, p2 = two_proportion_ztest(260, 10000, 200, 10000)
    assert z2 == pytest.approx(-z) and p2 == pytest.approx(p)


def test_ztest_edges():
    assert two_proportion_ztest(0, 100, 0, 100) == (0.0, 1.0)
    with pytest.raises(ValueError):
        two_proportion_ztest(1, 0, 1, 10)
    with pytest.raises(ValueError):
        two_proportion_ztest(11, 10, 1, 10)


def test_norm_ppf():
    assert _norm_ppf(0.975) == pytest.approx(1.959964, abs=1e-6)
    assert _norm_ppf(0.8) == pytest.approx(0.841621, abs=1e-6)
    assert _norm_ppf(0.01) == pytest.approx(-2.326348, abs=1e-6)


def test_sample_size():
    n = sample_size_per_variant(0.05, 0.10)
    assert 29_000 < n < 33_000
    assert sample_size_per_variant(0.05, 0.5) < n
    assert sample_size_per_variant(0, 0.1) == 0


def test_recommendations():
    keep_running = analyze(exp(min_lift=0.10))
    assert not keep_running.enough_data and "Keep running" in keep_running.recommendation
    ship = analyze(exp(a=(40000, 800), b=(40000, 1000), min_lift=0.2))
    assert ship.enough_data and ship.significant and ship.recommendation.startswith("Ship 'B'")
    worse = analyze(exp(a=(40000, 1000), b=(40000, 800), min_lift=0.2))
    assert worse.challenger == "B" and "Keep 'A'" in worse.recommendation and worse.lift < 0
    flat = analyze(exp(a=(40000, 800), b=(40000, 805), min_lift=0.2))
    assert not flat.significant and "No reliable difference" in flat.recommendation
    empty = analyze(exp(a=(0, 0), b=(0, 0)))
    assert "Collect data" in empty.recommendation


def test_bonferroni_with_three_variants():
    e = exp(a=(40000, 800), b=(40000, 900))
    e.variants.append(Variant(name="C", impressions=40000, conversions=860))
    r = analyze(e)
    assert r.challenger == "B"
    two = analyze(exp(a=(40000, 800), b=(40000, 900)))
    assert r.needed_per_variant > two.needed_per_variant


def test_log_roundtrip(tmp_path):
    log = ExperimentLog(tmp_path / "exp.json")
    e = log.add(exp(a=(0, 0), b=(0, 0), min_lift=0.2))
    log.record(e.id, "A", 40000, 800)
    log.record(e.id, "B", 40000, 1000)
    assert ExperimentLog(tmp_path / "exp.json").get(e.id).variants[1].conversions == 1000
    assert log.analyze(e.id).recommendation.startswith("Ship")
    done = log.conclude(e.id)
    assert done.status == "concluded" and done.winner == "B" and done.concluded_at is not None
    assert log.list("running") == [] and len(log.list()) == 1
    assert not list(tmp_path.glob(".experiments-*"))


def test_log_validation(tmp_path):
    log = ExperimentLog(tmp_path / "exp.json")
    e = log.add(exp())
    with pytest.raises(ValueError):
        log.add(e)
    dup = exp()
    dup.variants[1].name = "A"
    with pytest.raises(ValueError):
        log.add(dup)
    with pytest.raises(ValueError):
        log.record(e.id, "A", 10, 11)
    with pytest.raises(KeyError):
        log.record(e.id, "Z", 10, 1)
    with pytest.raises(KeyError):
        log.get("nope")


def test_default_path_uses_postpilot_home(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path))
    assert ExperimentLog().path == tmp_path.resolve() / "experiments.json"
