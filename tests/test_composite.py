"""
Known-answer tests for composite construction.

The load-bearing one is test_imbalance_is_penalised_not_rewarded. A plain
geometric mean under a higher-is-worse orientation silently inverts the
aggregation's intent, and the resulting index looks completely plausible. That
test is the guard.
"""
import numpy as np
import pandas as pd
import pytest

from lib.composite import (
    sign_align,
    winsorize,
    percentile_rank,
    normalize_indicators,
    prune_correlated,
    weights_equal,
    weights_pca,
    weights_expert,
    weighted_geometric_mean,
    weighted_arithmetic_mean,
    build_composite,
)


# ---- sign alignment ---------------------------------------------------------

def test_sign_align_flips_only_better_is_higher():
    df = pd.DataFrame({"mortality": [1.0, 2.0], "access": [10.0, 20.0]})
    out = sign_align(df, {"mortality": True, "access": False})
    assert list(out["mortality"]) == [1.0, 2.0]      # untouched
    assert list(out["access"]) == [-10.0, -20.0]     # negated
    # order is inverted for the flipped column, which is the whole point
    assert out["access"].iloc[0] > out["access"].iloc[1]


def test_sign_align_raises_on_unlisted_indicator():
    df = pd.DataFrame({"a": [1.0], "b": [2.0]})
    with pytest.raises(ValueError, match="unaligned"):
        sign_align(df, {"a": True})


# ---- normalization ----------------------------------------------------------

def test_winsorize_clips_extremes():
    s = pd.Series([1.0] + [5.0] * 98 + [1000.0])
    w = winsorize(s)
    assert w.max() < 1000.0
    assert w.min() > 1.0


def test_percentile_rank_strictly_inside_unit_interval():
    s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    r = percentile_rank(s)
    # strictly inside (0,1): required or the complement geometric mean breaks
    assert (r > 0).all() and (r < 1).all()
    assert r.is_monotonic_increasing


def test_percentile_rank_preserves_order_and_handles_nan():
    s = pd.Series([10.0, np.nan, 30.0, 20.0])
    r = percentile_rank(s)
    assert pd.isna(r.iloc[1])
    assert r.iloc[0] < r.iloc[3] < r.iloc[2]
    # NaN did not consume a rank slot: 3 present values -> denominator 4
    assert r.dropna().tolist() == pytest.approx([0.25, 0.75, 0.5])


# ---- correlation pruning ----------------------------------------------------

def test_prune_drops_one_of_a_perfectly_correlated_pair():
    df = pd.DataFrame({
        "a": [0.1, 0.2, 0.3, 0.4, 0.5],
        "a_copy": [0.1, 0.2, 0.3, 0.4, 0.5],   # rho = 1.0
        "b": [0.5, 0.1, 0.4, 0.2, 0.3],
    })
    kept, dropped = prune_correlated(df, ["a", "a_copy", "b"], threshold=0.85)
    assert len(kept) == 2
    assert len(dropped) == 1
    dropped_col, because_of, rho = dropped[0]
    assert {dropped_col, because_of} == {"a", "a_copy"}
    assert rho == pytest.approx(1.0)


def test_prune_priority_decides_the_survivor():
    df = pd.DataFrame({
        "keep_me": [1.0, 2.0, 3.0, 4.0],
        "drop_me": [1.0, 2.0, 3.0, 4.0],
    })
    kept, dropped = prune_correlated(
        df, ["keep_me", "drop_me"], threshold=0.85, priority=["keep_me"]
    )
    assert kept == ["keep_me"]
    assert dropped[0][0] == "drop_me"


def test_prune_keeps_uncorrelated_indicators():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"a": rng.normal(size=200), "b": rng.normal(size=200)})
    kept, dropped = prune_correlated(df, ["a", "b"], threshold=0.85)
    assert set(kept) == {"a", "b"}
    assert dropped == []


# ---- weights ----------------------------------------------------------------

def test_all_weight_schemes_sum_to_one():
    rng = np.random.default_rng(1)
    df = pd.DataFrame({c: rng.uniform(0.01, 0.99, 100) for c in ["a", "b", "c"]})
    cols = ["a", "b", "c"]
    assert sum(weights_equal(cols).values()) == pytest.approx(1.0)
    assert sum(weights_pca(df, cols).values()) == pytest.approx(1.0)
    assert sum(weights_expert({"a": 2, "b": 1, "c": 1}, cols).values()) == pytest.approx(1.0)


def test_expert_scheme_renormalises_over_survivors():
    # full scheme has 4 indicators; only 2 survived the prune
    w = weights_expert({"a": 0.4, "b": 0.3, "c": 0.2, "d": 0.1}, ["a", "b"])
    assert w["a"] == pytest.approx(0.4 / 0.7)
    assert w["b"] == pytest.approx(0.3 / 0.7)
    assert sum(w.values()) == pytest.approx(1.0)


def test_expert_scheme_raises_on_missing_weight():
    with pytest.raises(ValueError, match="missing weights"):
        weights_expert({"a": 1.0}, ["a", "b"])


# ---- aggregation: THE load-bearing test ------------------------------------

def test_imbalance_is_penalised_not_rewarded():
    """
    Under higher-is-worse, a ZCTA that is catastrophic on one dimension must
    score WORSE than one that is mediocre on both, even though their arithmetic
    means are identical. A plain geometric mean gets this backwards.
    """
    df = pd.DataFrame(
        {"x": [0.5, 0.9], "y": [0.5, 0.1]},
        index=["balanced", "one_catastrophe"],
    )
    w = {"x": 0.5, "y": 0.5}

    arith = weighted_arithmetic_mean(df, w)
    geo = weighted_geometric_mean(df, w)

    # arithmetic cannot tell them apart
    assert arith["balanced"] == pytest.approx(arith["one_catastrophe"])
    # the composite must
    assert geo["one_catastrophe"] > geo["balanced"]
    assert geo["balanced"] == pytest.approx(0.5)
    assert geo["one_catastrophe"] == pytest.approx(0.7)


def test_composite_is_monotonic_in_each_indicator():
    df = pd.DataFrame({"x": [0.2, 0.2, 0.8], "y": [0.2, 0.8, 0.8]})
    s = weighted_geometric_mean(df, {"x": 0.5, "y": 0.5})
    assert s.iloc[0] < s.iloc[1] < s.iloc[2]


def test_composite_stays_inside_unit_interval():
    rng = np.random.default_rng(2)
    df = pd.DataFrame({c: rng.uniform(0.001, 0.999, 500) for c in ["a", "b", "c"]})
    s = weighted_geometric_mean(df, weights_equal(["a", "b", "c"]))
    assert (s > 0).all() and (s < 1).all()


def test_row_below_min_coverage_returns_nan():
    df = pd.DataFrame({"x": [0.5, 0.5], "y": [0.5, np.nan], "z": [0.5, np.nan]})
    w = {"x": 1 / 3, "y": 1 / 3, "z": 1 / 3}
    s = weighted_geometric_mean(df, w, min_coverage=0.5)
    assert not pd.isna(s.iloc[0])
    assert pd.isna(s.iloc[1])          # only 1/3 of weight present


def test_partial_coverage_renormalises_weights():
    # one indicator missing but coverage still above the floor
    df = pd.DataFrame({"x": [0.5], "y": [0.5], "z": [np.nan]})
    w = {"x": 0.4, "y": 0.4, "z": 0.2}
    s = weighted_geometric_mean(df, w, min_coverage=0.5)
    # both present indicators are 0.5, so the score is 0.5 regardless of z
    assert s.iloc[0] == pytest.approx(0.5)


# ---- full chain -------------------------------------------------------------

def test_build_composite_end_to_end():
    rng = np.random.default_rng(3)
    n = 200
    base = rng.normal(size=n)
    idx = pd.DataFrame({
        "mortality": base + rng.normal(scale=0.5, size=n),
        "disease": base + rng.normal(scale=0.5, size=n),
        "uninsured": rng.normal(size=n),
        "access_score": rng.normal(size=n),      # higher is BETTER
    }, index=[f"9{i:04d}" for i in range(n)])

    res = build_composite(
        idx,
        higher_is_worse={"mortality": True, "disease": True,
                         "uninsured": True, "access_score": False},
        expert_scheme={"mortality": 0.4, "disease": 0.3,
                       "uninsured": 0.2, "access_score": 0.1},
    )

    assert set(res["scores"].columns) == {"equal", "pca", "expert"}
    for scheme in res["scores"].columns:
        s = res["scores"][scheme].dropna()
        assert (s > 0).all() and (s < 1).all()
    # rank 1 = most underserved = highest score
    top = res["ranks"]["equal"].idxmin()
    assert res["scores"]["equal"].idxmax() == top


def test_build_composite_reports_what_it_dropped():
    n = 100
    rng = np.random.default_rng(4)
    base = rng.normal(size=n)
    idx = pd.DataFrame({
        "a": base,
        "a_twin": base * 2 + 1,      # perfectly rank-correlated with a
        "b": rng.normal(size=n),
    }, index=range(n))
    res = build_composite(
        idx, higher_is_worse={"a": True, "a_twin": True, "b": True},
        priority=["a"],
    )
    assert "a_twin" not in res["kept"]
    assert res["dropped"][0][0] == "a_twin"
    assert res["dropped"][0][2] > 0.85
