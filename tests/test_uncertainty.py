"""
Tests for Monte Carlo rank uncertainty.

The load-bearing one is test_small_zctas_get_wider_intervals. The entire reason
this module exists is to distinguish a reliably-underserved small community from
small-denominator noise, and if interval width does not respond to population
the output is decorative.
"""
import numpy as np
import pandas as pd
import pytest

from lib.uncertainty import (
    draw_asmr,
    draw_weights,
    monte_carlo_ranks,
    SUPPRESSION_MEAN,
    SUPPRESSION_MIN,
    SUPPRESSION_MAX,
)
from lib.mortality import COMBINED_BANDS, STANDARD_WEIGHTS_COMBINED
from lib.deaths import SUPPRESSED_MIDPOINT

NB = len(COMBINED_BANDS)


def _flat(n_zcta, deaths_per_band, pop_per_band, nsup_per_band=0.0):
    d = np.full((n_zcta, NB), float(deaths_per_band))
    s = np.full((n_zcta, NB), float(nsup_per_band))
    p = np.full((n_zcta, NB), float(pop_per_band))
    return d, s, p


# ---- draw mechanics ---------------------------------------------------------

def test_asmr_draws_centre_on_the_point_estimate():
    rng = np.random.default_rng(0)
    d, s, p = _flat(1, deaths_per_band=60, pop_per_band=5_000)
    draws = draw_asmr(d, s, p, n_draws=400, rng=rng)

    # analytic point estimate: same crude rate in every band -> that rate
    point = sum((60 / (5_000 * 6)) * STANDARD_WEIGHTS_COMBINED[b]
                for b in COMBINED_BANDS) * 100_000
    assert draws.mean() == pytest.approx(point, rel=0.02)


def test_suppressed_cells_are_drawn_inside_their_interval():
    """Every death in this fixture is imputed, so the draw must stay in 1..10."""
    rng = np.random.default_rng(1)
    n_sup = 1.0
    d, s, p = _flat(1, deaths_per_band=SUPPRESSED_MIDPOINT, pop_per_band=1_000,
                    nsup_per_band=n_sup)
    draws = draw_asmr(d, s, p, n_draws=300, rng=rng)

    per_band_lo = SUPPRESSION_MIN / (1_000 * 6)
    per_band_hi = SUPPRESSION_MAX / (1_000 * 6)
    lo = per_band_lo * 100_000
    hi = per_band_hi * 100_000
    assert draws.min() >= lo - 1e-6
    assert draws.max() <= hi + 1e-6


def test_suppression_draw_mean_is_five_point_five_not_five():
    """The MC centre sits slightly above the point imputation, by construction."""
    rng = np.random.default_rng(2)
    d, s, p = _flat(1, deaths_per_band=SUPPRESSED_MIDPOINT, pop_per_band=10_000,
                    nsup_per_band=1.0)
    draws = draw_asmr(d, s, p, n_draws=2000, rng=rng)
    point = sum((SUPPRESSED_MIDPOINT / (10_000 * 6)) * STANDARD_WEIGHTS_COMBINED[b]
                for b in COMBINED_BANDS) * 100_000
    expected = point * (SUPPRESSION_MEAN / SUPPRESSED_MIDPOINT)
    assert draws.mean() == pytest.approx(expected, rel=0.02)
    assert draws.mean() > point


def test_draws_are_reproducible_from_a_seed():
    d, s, p = _flat(3, 40, 4_000)
    a = draw_asmr(d, s, p, n_draws=25, rng=np.random.default_rng(7))
    b = draw_asmr(d, s, p, n_draws=25, rng=np.random.default_rng(7))
    assert np.allclose(a, b)


# ---- weights ----------------------------------------------------------------

def test_weight_draws_sum_to_one_and_centre_on_base():
    base = {"a": 0.5, "b": 0.3, "c": 0.2}
    w = draw_weights(base, n_draws=800, concentration=50.0,
                     rng=np.random.default_rng(3))
    assert np.allclose(w.sum(axis=1), 1.0)
    assert w.mean(axis=0) == pytest.approx([0.5, 0.3, 0.2], abs=0.03)


def test_higher_concentration_tightens_weight_draws():
    base = {"a": 0.5, "b": 0.5}
    loose = draw_weights(base, n_draws=500, concentration=5.0,
                         rng=np.random.default_rng(4))
    tight = draw_weights(base, n_draws=500, concentration=500.0,
                         rng=np.random.default_rng(4))
    assert tight[:, 0].std() < loose[:, 0].std()


# ---- THE load-bearing property ---------------------------------------------

def test_small_zctas_get_wider_intervals():
    """
    Two ZCTAs with an identical crude rate but 50x different population must not
    receive the same confidence. The small one's rank interval has to be wider,
    or the whole module is decoration.
    """
    rng = np.random.default_rng(5)
    n = 60
    pops = np.array([200.0] * (n // 2) + [10_000.0] * (n // 2))
    deaths = pops * 6 * 0.008          # same crude rate everywhere

    d = np.repeat((deaths / NB)[:, None], NB, axis=1)
    p = np.repeat((pops / NB)[:, None], NB, axis=1)
    s = np.zeros_like(d)

    draws = draw_asmr(d, s, p, n_draws=200, rng=rng)

    ids = [f"9{i:04d}" for i in range(n)]
    ind = pd.DataFrame({
        "asmr_per_100k": draws.mean(axis=0),
        "uninsured_pct": rng.uniform(3, 12, n),
    }, index=ids)

    res = monte_carlo_ranks(
        ind, draws, {"asmr_per_100k": 0.6, "uninsured_pct": 0.4},
        rng=np.random.default_rng(6),
    )
    small = res.iloc[: n // 2]["rank_width"].mean()
    large = res.iloc[n // 2 :]["rank_width"].mean()
    assert small > large, f"small={small:.1f} not wider than large={large:.1f}"


def test_rank_summary_is_internally_consistent():
    rng = np.random.default_rng(8)
    n = 40
    d, s, p = _flat(n, 30, 3_000)
    d = d * rng.uniform(0.4, 2.0, (n, 1))       # spread the ZCTAs out
    draws = draw_asmr(d, s, p, n_draws=120, rng=rng)

    ids = [f"9{i:04d}" for i in range(n)]
    ind = pd.DataFrame({
        "asmr_per_100k": draws.mean(axis=0),
        "uninsured_pct": rng.uniform(3, 12, n),
    }, index=ids)
    res = monte_carlo_ranks(
        ind, draws, {"asmr_per_100k": 0.5, "uninsured_pct": 0.5},
        rng=np.random.default_rng(9),
    )

    assert (res["rank_p05"] <= res["rank_median"]).all()
    assert (res["rank_median"] <= res["rank_p95"]).all()
    assert (res["rank_width"] >= 0).all()
    assert res["prob_worst_decile"].between(0, 1).all()
    assert (res["rank_median"] >= 1).all() and (res["rank_median"] <= n).all()


def test_worst_ranked_zcta_has_highest_probability_of_worst_decile():
    rng = np.random.default_rng(10)
    n = 50
    d, s, p = _flat(n, 30, 5_000)
    # make one ZCTA dramatically worse than the rest
    d[0] = d[0] * 6.0
    draws = draw_asmr(d, s, p, n_draws=200, rng=rng)

    ids = [f"9{i:04d}" for i in range(n)]
    ind = pd.DataFrame({
        "asmr_per_100k": draws.mean(axis=0),
        "uninsured_pct": np.full(n, 6.0),
    }, index=ids)
    res = monte_carlo_ranks(
        ind, draws, {"asmr_per_100k": 0.7, "uninsured_pct": 0.3},
        rng=np.random.default_rng(11),
    ).set_index("geo_id")

    assert res.loc[ids[0], "prob_worst_decile"] > 0.9
    assert res.loc[ids[0], "rank_median"] == 1


def test_misaligned_draws_raise():
    ind = pd.DataFrame({"asmr_per_100k": [1.0, 2.0]}, index=["a", "b"])
    bad = np.zeros((5, 3))
    with pytest.raises(ValueError, match="aligned"):
        monte_carlo_ranks(ind, bad, {"asmr_per_100k": 1.0})


# ---- catchment (sigma) uncertainty -----------------------------------------

def test_sigma_draws_are_positive_and_centred_on_base():
    from lib.uncertainty import draw_sigma
    s = draw_sigma(15.0, n_draws=4000, rng=np.random.default_rng(20))
    assert (s > 0).all()
    assert np.median(s) == pytest.approx(15.0, rel=0.05)
    lo, hi = np.percentile(s, [5, 95])
    assert 9.0 < lo < 12.5 and 18.0 < hi < 23.0   # the defensible band


def test_sigma_log_sd_controls_spread():
    from lib.uncertainty import draw_sigma
    tight = draw_sigma(15.0, n_draws=2000, log_sd=0.05,
                       rng=np.random.default_rng(21))
    loose = draw_sigma(15.0, n_draws=2000, log_sd=0.40,
                       rng=np.random.default_rng(21))
    assert tight.std() < loose.std()


def test_population_rollup_matrix_is_weighted_not_plain():
    from lib.uncertainty import population_rollup_matrix
    tract_ids = ["06001000100", "06001000200"]
    pop = np.array([19_000.0, 1_000.0])
    tz = pd.DataFrame({"geoid": tract_ids, "zcta": ["94601", "94601"]})
    zctas, M = population_rollup_matrix(tract_ids, pop, tz)
    vals = np.array([0.001, 0.100])
    got = (M @ vals)[0]
    assert got == pytest.approx((0.001 * 19_000 + 0.100 * 1_000) / 20_000)
    assert got < 0.0505                       # a plain mean would be 0.0505
    assert zctas == ["94601"]


def test_rollup_rows_sum_to_one():
    from lib.uncertainty import population_rollup_matrix
    ids = [f"0600100{i:04d}" for i in range(6)]
    pop = np.array([100.0, 200.0, 300.0, 50.0, 50.0, 400.0])
    tz = pd.DataFrame({"geoid": ids, "zcta": ["A", "A", "A", "B", "B", "C"]})
    _, M = population_rollup_matrix(ids, pop, tz)
    assert np.allclose(np.asarray(M.sum(axis=1)).ravel(), 1.0)


def test_wider_catchment_raises_access_for_a_remote_zcta():
    """
    A remote ZCTA gains reachable supply as the catchment widens.

    Note the two tracts must be in DIFFERENT ZCTAs. With one facility and every
    tract in a single ZCTA, the E2SFCA conservation identity forces access to
    exactly capacity/population no matter what the decay is: sigma cancels
    entirely. That degenerate case tests nothing.
    """
    from lib.accessibility import distance_matrix
    from lib.uncertainty import draw_access, population_rollup_matrix

    demand = np.array([[-120.0, 40.0],      # near the facility
                       [-120.0, 40.55]])    # ~60km away
    supply = np.array([[-120.0, 40.05]])
    D = distance_matrix(demand, supply, cutoff_km=200.0)
    pop = np.array([1000.0, 1000.0])
    cap = np.array([10.0])
    ids = ["06001000100", "06001000200"]
    tz = pd.DataFrame({"geoid": ids, "zcta": ["NEAR", "FAR"]})
    zctas, M = population_rollup_matrix(ids, pop, tz)
    far = zctas.index("FAR")
    near = zctas.index("NEAR")

    a = draw_access(D, pop, cap, M, np.array([5.0, 40.0]))
    assert a[1, far] > a[0, far]        # the remote ZCTA gains
    assert a[1, near] < a[0, near]      # and the near one loses share to it


def test_conservation_survives_the_zcta_rollup():
    """Total access-weighted population still equals supply after rolling up."""
    from lib.accessibility import distance_matrix, weights_from_distances, e2sfca
    from lib.uncertainty import population_rollup_matrix

    rng = np.random.default_rng(30)
    demand = np.column_stack([rng.uniform(-120.2, -119.8, 40),
                              rng.uniform(39.9, 40.1, 40)])
    supply = np.column_stack([rng.uniform(-120.2, -119.8, 5),
                              rng.uniform(39.9, 40.1, 5)])
    D = distance_matrix(demand, supply, cutoff_km=200.0)
    pop = rng.uniform(500, 5000, 40)
    cap = rng.uniform(1, 20, 5)
    W = weights_from_distances(D, sigma_km=15.0)
    a = e2sfca(pop, cap, W)
    assert (pop * a).sum() == pytest.approx(cap.sum(), rel=1e-9)


def test_multi_column_draws_accepted():
    """The generalised API takes several resampled indicators at once."""
    rng = np.random.default_rng(22)
    n = 40
    ids = [f"9{i:04d}" for i in range(n)]
    ind = pd.DataFrame({
        "asmr_per_100k": rng.uniform(400, 1200, n),
        "access_primary_care": rng.uniform(0.0005, 0.004, n),
        "uninsured_pct": rng.uniform(2, 20, n),
    }, index=ids)
    d = {
        "asmr_per_100k": rng.uniform(400, 1200, (30, n)),
        "access_primary_care": rng.uniform(0.0005, 0.004, (30, n)),
    }
    res = monte_carlo_ranks(
        ind, d,
        {"asmr_per_100k": 0.4, "access_primary_care": 0.4, "uninsured_pct": 0.2},
        rng=np.random.default_rng(23),
    )
    assert len(res) == n
    assert (res["rank_p05"] <= res["rank_p95"]).all()


def test_mismatched_draw_shapes_raise():
    ind = pd.DataFrame({"a": [1.0, 2.0], "b": [3.0, 4.0]}, index=["x", "y"])
    bad = {"a": np.zeros((5, 2)), "b": np.zeros((5, 3))}
    with pytest.raises(ValueError, match="disagree on shape"):
        monte_carlo_ranks(ind, bad, {"a": 0.5, "b": 0.5})
