"""
Sanity checks on the published ranking, run against real gold tables.

Skipped unless the pipeline has been run, because the parquets are generated
artefacts and are not committed. Set MEDIVU_DATA or just run `make composite`
followed by `make uncertainty` first.

These are the checks that would catch a ranking silently inverting, which is the
kind of error that produces a completely plausible map of exactly the wrong
places.
"""
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "data" / "gold"
COMPOSITE = GOLD / "zcta_composite.parquet"
UNCERTAINTY = GOLD / "zcta_composite_uncertainty_full.parquet"

pytestmark = pytest.mark.skipif(
    not (COMPOSITE.exists() and UNCERTAINTY.exists()),
    reason="gold tables not built; run `make composite uncertainty`",
)


@pytest.fixture(scope="module")
def composite():
    return pd.read_parquet(COMPOSITE)


@pytest.fixture(scope="module")
def uncertainty():
    # Read this alone rather than merging it with the composite: it already
    # carries rank_equal, population and low_reliability, so a merge produces
    # _x/_y suffixes and a confusing KeyError downstream.
    return pd.read_parquet(UNCERTAINTY)


def test_rank_one_is_the_worst_served(composite):
    """Rank 1 must be the highest composite score, not the lowest."""
    worst_by_rank = composite.nsmallest(1, "rank_equal")["geo_id"].iloc[0]
    worst_by_score = composite.nlargest(1, "score_equal")["geo_id"].iloc[0]
    assert worst_by_rank == worst_by_score


def test_ranks_span_the_scored_areas(composite):
    scored = composite["score_equal"].notna().sum()
    assert composite["rank_equal"].min() == 1
    # method="min" leaves gaps after ties, so the max can equal but not exceed
    # the number of scored areas.
    assert composite["rank_equal"].max() <= scored


def test_every_scored_area_has_a_rank(composite):
    scored = composite[composite["score_equal"].notna()]
    assert scored["rank_equal"].notna().all()


def test_score_and_rank_are_perfectly_anticorrelated(composite):
    from scipy.stats import spearmanr
    ok = composite[["score_equal", "rank_equal"]].dropna()
    rho, _ = spearmanr(ok["score_equal"], ok["rank_equal"])
    assert rho == pytest.approx(-1.0, abs=1e-6)


def test_point_rank_agrees_with_the_simulated_median(uncertainty):
    """
    The Monte Carlo should widen the intervals without moving the centre. If
    this correlation drops, the point estimate and the simulation disagree about
    the ordering itself, which is a much bigger problem than a wide interval.
    """
    from scipy.stats import spearmanr
    ok = uncertainty[["rank_equal", "rank_median"]].dropna()
    assert len(ok) > 1000
    rho, _ = spearmanr(ok["rank_equal"], ok["rank_median"])
    assert rho > 0.99


def test_intervals_are_ordered_and_bounded(uncertainty):
    u = uncertainty.dropna(subset=["rank_median"])
    assert (u["rank_p05"] <= u["rank_median"]).all()
    assert (u["rank_median"] <= u["rank_p95"]).all()
    assert (u["rank_p05"] >= 1).all()
    assert u["prob_worst_decile"].between(0, 1).all()


def test_worst_decile_probability_tracks_rank(uncertainty):
    """Areas ranked worse should reach the worst decile more often."""
    from scipy.stats import spearmanr
    ok = uncertainty[["rank_median", "prob_worst_decile"]].dropna()
    rho, _ = spearmanr(ok["rank_median"], ok["prob_worst_decile"])
    assert rho < -0.5
