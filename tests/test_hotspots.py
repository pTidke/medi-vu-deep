"""
Known-answer tests for Getis-Ord Gi* and the FDR correction.

The load-bearing ones are test_random_data_yields_few_false_hotspots and
test_planted_cluster_is_detected. Between them they check that the statistic
finds real clustering and does not invent it, which is the entire reason the
project uses a test instead of reading clusters off the map by eye.
"""
import numpy as np
import pandas as pd
import pytest
from scipy import sparse

from lib.hotspots import (
    knn_weights,
    getis_ord_gi_star,
    two_sided_p,
    benjamini_hochberg,
    classify,
    hotspots,
    HOT, COLD, NONE,
)


def grid(nx=20, ny=20, spacing=0.25, lon0=-122.0, lat0=36.0):
    """A regular lon/lat lattice, so neighbourhood structure is predictable."""
    xs, ys = np.meshgrid(np.arange(nx) * spacing + lon0,
                         np.arange(ny) * spacing + lat0)
    return np.column_stack([xs.ravel(), ys.ravel()])


# ---- weights ---------------------------------------------------------------

def test_knn_includes_self_and_has_k_plus_one_neighbours():
    pts = grid(6, 6)
    W = knn_weights(pts, k=4)
    counts = np.asarray(W.sum(axis=1)).ravel()
    assert (counts == 5).all()          # 4 neighbours plus itself
    assert (W.diagonal() == 1).all()    # Gi* includes the focal area


def test_knn_can_exclude_self():
    pts = grid(6, 6)
    W = knn_weights(pts, k=4, include_self=False)
    assert (W.diagonal() == 0).all()
    assert (np.asarray(W.sum(axis=1)).ravel() == 4).all()


def test_knn_picks_the_actually_nearest_points():
    # A tight cluster plus one far outlier: the outlier must not be anyone's
    # nearest neighbour except where unavoidable.
    pts = np.array([[-120.0, 37.0], [-120.01, 37.0], [-120.0, 37.01],
                    [-119.99, 37.0], [-110.0, 30.0]])
    W = knn_weights(pts, k=2)
    # point 0's neighbours should be among the tight cluster, not the outlier
    neighbours = set(W[0].indices)
    assert 4 not in neighbours


def test_knn_rejects_k_too_large():
    with pytest.raises(ValueError, match="fewer neighbours"):
        knn_weights(grid(2, 2), k=10)


# ---- the statistic ---------------------------------------------------------

def test_uniform_values_give_zero_everywhere():
    """No variation means no clustering, and no divide-by-zero either."""
    pts = grid(10, 10)
    W = knn_weights(pts, k=6)
    z = getis_ord_gi_star(np.full(len(pts), 7.0), W)
    assert np.allclose(z, 0.0)


def test_null_z_scores_are_approximately_standard_normal():
    """
    Gi* is only interpretable as a z-score if it behaves like one under the
    null. Randomly arranged values should give roughly mean 0, sd near 1.
    """
    rng = np.random.default_rng(0)
    pts = grid(24, 24)
    W = knn_weights(pts, k=8)
    z = getis_ord_gi_star(rng.normal(size=len(pts)), W)
    assert abs(z.mean()) < 0.15
    assert 0.75 < z.std() < 1.25


def test_planted_cluster_is_detected():
    """A block of high values must come back as a hot spot."""
    pts = grid(20, 20)
    vals = np.zeros(len(pts))
    xs, ys = pts[:, 0], pts[:, 1]
    block = (xs > -122.0 + 3 * 0.25) & (xs < -122.0 + 8 * 0.25) & \
            (ys > 36.0 + 3 * 0.25) & (ys < 36.0 + 8 * 0.25)
    vals[block] = 10.0

    W = knn_weights(pts, k=8)
    z = getis_ord_gi_star(vals, W)
    _, p_adj = benjamini_hochberg(two_sided_p(z))
    cl = classify(z, p_adj)

    assert (cl[block] == HOT).mean() > 0.6      # most of the block is hot
    assert (cl[block] == COLD).sum() == 0       # and none of it is cold
    assert z[block].mean() > z[~block].mean()


def test_a_cold_cluster_reads_as_cold_not_hot():
    pts = grid(20, 20)
    vals = np.full(len(pts), 10.0)
    xs, ys = pts[:, 0], pts[:, 1]
    block = (xs < -122.0 + 5 * 0.25) & (ys < 36.0 + 5 * 0.25)
    vals[block] = 0.0

    W = knn_weights(pts, k=8)
    z = getis_ord_gi_star(vals, W)
    _, p_adj = benjamini_hochberg(two_sided_p(z))
    cl = classify(z, p_adj)
    assert (cl[block] == COLD).mean() > 0.5
    assert (cl[block] == HOT).sum() == 0


def test_shape_mismatch_raises():
    W = sparse.csr_matrix(np.eye(5))
    with pytest.raises(ValueError, match="expected"):
        getis_ord_gi_star(np.zeros(4), W)


def test_nan_input_raises_rather_than_propagating():
    pts = grid(5, 5)
    W = knn_weights(pts, k=3)
    vals = np.zeros(len(pts))
    vals[0] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        getis_ord_gi_star(vals, W)


# ---- multiple testing ------------------------------------------------------

def test_bh_rejects_nothing_when_everything_is_null():
    p = np.full(500, 0.9)
    rejected, adj = benjamini_hochberg(p, alpha=0.05)
    assert rejected.sum() == 0
    assert (adj >= p).all()


def test_bh_keeps_a_clearly_real_signal():
    p = np.concatenate([np.full(5, 1e-8), np.random.default_rng(1).uniform(.2, 1, 495)])
    rejected, _ = benjamini_hochberg(p, alpha=0.05)
    assert rejected[:5].all()


def test_bh_is_stricter_than_the_raw_threshold():
    rng = np.random.default_rng(2)
    p = rng.uniform(0, 1, 2000)
    raw = (p <= 0.05).sum()
    rejected, _ = benjamini_hochberg(p, alpha=0.05)
    assert rejected.sum() < raw


def test_adjusted_p_values_are_monotone():
    rng = np.random.default_rng(3)
    p = rng.uniform(0, 1, 300)
    _, adj = benjamini_hochberg(p)
    order = np.argsort(p)
    assert np.all(np.diff(adj[order]) >= -1e-12)


def test_random_data_yields_few_false_hotspots():
    """
    The guarantee the correction exists to provide. With ~1,400 independent
    tests at alpha=0.05, the uncorrected count would be near 70. After FDR it
    should be a small handful.
    """
    rng = np.random.default_rng(4)
    pts = grid(38, 37)                            # 1,406 areas, CA-like scale
    W = knn_weights(pts, k=8)
    z = getis_ord_gi_star(rng.normal(size=len(pts)), W)
    p = two_sided_p(z)
    rejected, p_adj = benjamini_hochberg(p, alpha=0.05)
    uncorrected = (p <= 0.05).sum()

    assert uncorrected > 25                       # noise does look significant
    assert rejected.sum() <= uncorrected / 3      # and the correction removes it
    assert (classify(z, p_adj) == NONE).mean() > 0.97


# ---- frame wrapper ---------------------------------------------------------

def test_hotspots_frame_end_to_end():
    pts = grid(15, 15)
    vals = np.zeros(len(pts))
    vals[:40] = 8.0
    df = pd.DataFrame({
        "geo_id": [f"9{i:04d}" for i in range(len(pts))],
        "score": vals,
        "longitude": pts[:, 0],
        "latitude": pts[:, 1],
    })
    out = hotspots(df, value_col="score", k=6)
    assert list(out.columns) == ["geo_id", "gi_star", "p_value", "p_adjusted", "cluster"]
    assert len(out) == len(df)
    assert set(out["cluster"]).issubset({HOT, COLD, NONE})


def test_missing_values_are_dropped_not_treated_as_cold():
    """A gap in the data must not become a cold spot."""
    pts = grid(12, 12)
    df = pd.DataFrame({
        "geo_id": [f"9{i:04d}" for i in range(len(pts))],
        "score": np.r_[np.full(20, np.nan), np.random.default_rng(5).normal(size=len(pts) - 20)],
        "longitude": pts[:, 0],
        "latitude": pts[:, 1],
    })
    out = hotspots(df, value_col="score", k=5)
    assert len(out) == len(df) - 20
    assert not out["geo_id"].isin(df["geo_id"][:20]).any()


def test_hotspots_rejects_a_missing_column():
    df = pd.DataFrame({"geo_id": ["a"], "longitude": [0.0], "latitude": [0.0]})
    with pytest.raises(ValueError, match="missing columns"):
        hotspots(df, value_col="nope")


# ---- consensus across neighbourhood sizes ----------------------------------

def test_consensus_is_a_subset_of_any_single_k():
    """Unanimity cannot label more areas than the most permissive single run."""
    from lib.hotspots import consensus_hotspots
    rng = np.random.default_rng(11)
    pts = grid(24, 24)
    vals = rng.normal(size=len(pts))
    vals[(pts[:, 0] < -122.0 + 6 * .25) & (pts[:, 1] < 36.0 + 6 * .25)] += 3.0

    df = pd.DataFrame({
        "geo_id": [f"9{i:04d}" for i in range(len(pts))],
        "score": vals, "longitude": pts[:, 0], "latitude": pts[:, 1],
    })
    ks = (4, 6, 8, 12)
    con = consensus_hotspots(df, value_col="score", ks=ks)
    singles = [ (hotspots(df, value_col="score", k=k)["cluster"] == HOT).sum() for k in ks ]
    assert (con["consensus"] == HOT).sum() <= max(singles)


def test_consensus_requires_unanimity():
    from lib.hotspots import consensus_hotspots
    rng = np.random.default_rng(12)
    pts = grid(20, 20)
    df = pd.DataFrame({
        "geo_id": [f"9{i:04d}" for i in range(len(pts))],
        "score": rng.normal(size=len(pts)),
        "longitude": pts[:, 0], "latitude": pts[:, 1],
    })
    ks = (4, 6, 8, 12, 16)
    con = consensus_hotspots(df, value_col="score", ks=ks)
    # by construction, a consensus label means every k agreed
    assert (con.loc[con["consensus"] == HOT, "n_hot"] == len(ks)).all()
    assert (con.loc[con["consensus"] == COLD, "n_cold"] == len(ks)).all()
    assert (con.loc[con["consensus"] == NONE, "n_hot"] < len(ks)).all()


def test_consensus_keeps_a_strong_planted_cluster():
    """A cluster obvious at every scale must survive the unanimity rule."""
    from lib.hotspots import consensus_hotspots
    pts = grid(22, 22)
    vals = np.zeros(len(pts))
    block = ((pts[:, 0] > -122.0 + 4 * .25) & (pts[:, 0] < -122.0 + 11 * .25) &
             (pts[:, 1] > 36.0 + 4 * .25) & (pts[:, 1] < 36.0 + 11 * .25))
    vals[block] = 12.0
    df = pd.DataFrame({
        "geo_id": [f"9{i:04d}" for i in range(len(pts))],
        "score": vals, "longitude": pts[:, 0], "latitude": pts[:, 1],
    })
    con = consensus_hotspots(df, value_col="score", ks=(4, 6, 8, 12)).set_index("geo_id")
    inside = con.loc[df.loc[block, "geo_id"], "consensus"]
    assert (inside == HOT).mean() > 0.4
    assert (inside == COLD).sum() == 0


def test_consensus_rejects_noise():
    from lib.hotspots import consensus_hotspots
    rng = np.random.default_rng(13)
    pts = grid(30, 30)
    df = pd.DataFrame({
        "geo_id": [f"9{i:04d}" for i in range(len(pts))],
        "score": rng.normal(size=len(pts)),
        "longitude": pts[:, 0], "latitude": pts[:, 1],
    })
    con = consensus_hotspots(df, value_col="score")
    assert (con["consensus"] == NONE).mean() > 0.98
