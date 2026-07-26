"""
Getis-Ord Gi* hotspot statistics.

WHY THIS EXISTS
The map shows a visible cluster of badly-served areas across the San Bernardino
desert, and another through central and south Los Angeles. Reading clusters off
a choropleth is exactly how the original version of this project drew its
"hotspots": by eye, in red pen. The eye finds patterns in random noise reliably,
so a cluster is worth nothing until it has been tested against the null
hypothesis that the values are randomly arranged in space.

Gi* answers that. For each area it asks whether that area and its neighbours
together hold more extreme values than you would expect if the same values were
shuffled across the map at random. The result is a z-score: strongly positive
means a cluster of high values (a hot spot), strongly negative a cluster of low
values (a cold spot).

TWO CHOICES THAT MATTER

1. Neighbours are the k nearest, NOT everything within a fixed distance.
   California's ZCTAs vary in area by four orders of magnitude. A fixed-distance
   band would give a dense Los Angeles ZCTA hundreds of neighbours and a desert
   ZCTA none at all, so the test would be far more powerful in cities than in
   the countryside — and the rural cluster is precisely what we are testing.
   k-nearest gives every area the same amount of evidence.

2. Multiple testing is corrected with Benjamini-Hochberg, not Bonferroni.
   Running ~1,389 simultaneous tests at alpha = 0.05 would produce roughly 69
   significant results from pure noise. Bonferroni controls the chance of even
   one false positive and is far too conservative here: it would erase real,
   moderate clusters. BH controls the expected PROPORTION of false discoveries
   among those reported, which is the right guarantee when the output is "here
   is a set of places worth looking at".
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import sparse, stats

EARTH_RADIUS_KM = 6371.0088


# ---- spatial weights --------------------------------------------------------

def knn_weights(
    lonlat: np.ndarray,
    k: int = 8,
    *,
    include_self: bool = True,
) -> sparse.csr_matrix:
    """
    Binary k-nearest-neighbour weights on great-circle distance.

    Gi* (as distinct from plain Gi) includes the focal area in its own
    neighbourhood, which is what `include_self` does. Without it the statistic
    asks whether an area's SURROUNDINGS are extreme while ignoring the area
    itself, which is a different and less useful question here.

    Binary rather than distance-decayed: Gi* is classically defined on binary
    weights, and adding a decay function would introduce a second free parameter
    on top of k with no principled way to choose it.
    """
    from sklearn.neighbors import BallTree

    n = len(lonlat)
    if k >= n:
        raise ValueError(f"k={k} needs fewer neighbours than areas (n={n})")

    rad = np.radians(lonlat[:, ::-1])          # BallTree wants (lat, lon)
    tree = BallTree(rad, metric="haversine")
    # query k+1 because the nearest point to any area is itself
    _, idx = tree.query(rad, k=k + 1)

    rows, cols = [], []
    for i, neigh in enumerate(idx):
        for j in neigh:
            if j == i and not include_self:
                continue
            rows.append(i)
            cols.append(j)
        if include_self and i not in neigh:
            rows.append(i)
            cols.append(i)

    W = sparse.csr_matrix(
        (np.ones(len(rows)), (rows, cols)), shape=(n, n)
    )
    W.data[:] = 1.0                            # collapse any duplicate entries
    return W


# ---- the statistic ----------------------------------------------------------

def getis_ord_gi_star(values: np.ndarray, W: sparse.csr_matrix) -> np.ndarray:
    """
    Gi* z-score per area.

        Gi* = [ sum_j w_ij x_j  -  Xbar * sum_j w_ij ]
              / [ S * sqrt( (n * sum_j w_ij^2 - (sum_j w_ij)^2) / (n - 1) ) ]

    with Xbar the global mean and S the population standard deviation. Under the
    null hypothesis of random spatial arrangement this is approximately standard
    normal, which is what makes the p-values interpretable.

    Note S uses the population (not sample) standard deviation: that is the
    definition, and using the sample version would inflate every z-score
    slightly.
    """
    x = np.asarray(values, dtype=float)
    n = len(x)
    if W.shape != (n, n):
        raise ValueError(f"W is {W.shape}, expected ({n}, {n})")
    if not np.isfinite(x).all():
        raise ValueError("values contain NaN or inf; filter before calling")

    xbar = x.mean()
    s = np.sqrt((x ** 2).mean() - xbar ** 2)
    if s == 0:
        # Every area identical: no variation, so no clustering to detect.
        return np.zeros(n)

    w_sum = np.asarray(W.sum(axis=1)).ravel()
    w_sq_sum = np.asarray(W.multiply(W).sum(axis=1)).ravel()
    local_sum = W @ x

    numerator = local_sum - xbar * w_sum
    denominator = s * np.sqrt((n * w_sq_sum - w_sum ** 2) / (n - 1))

    out = np.zeros(n)
    ok = denominator > 0
    out[ok] = numerator[ok] / denominator[ok]
    return out


def two_sided_p(z: np.ndarray) -> np.ndarray:
    """Two-sided p-values. Clusters of low values matter as much as high ones."""
    return 2.0 * stats.norm.sf(np.abs(z))


# ---- multiple testing -------------------------------------------------------

def benjamini_hochberg(p: np.ndarray, alpha: float = 0.05) -> tuple[np.ndarray, np.ndarray]:
    """
    Benjamini-Hochberg FDR control.

    Returns (rejected, p_adjusted). Adjusted values are monotonised from the
    largest p downward, which is what keeps them a valid step-up procedure.
    """
    p = np.asarray(p, dtype=float)
    m = len(p)
    order = np.argsort(p)
    ranked = p[order]

    adj = ranked * m / np.arange(1, m + 1)
    adj = np.minimum.accumulate(adj[::-1])[::-1]   # enforce monotonicity
    adj = np.clip(adj, 0, 1)

    p_adj = np.empty(m)
    p_adj[order] = adj
    return p_adj <= alpha, p_adj


# ---- classification ---------------------------------------------------------

HOT = "hot"
COLD = "cold"
NONE = "none"


def classify(
    z: np.ndarray,
    p_adj: np.ndarray,
    alpha: float = 0.05,
) -> np.ndarray:
    """
    Label each area hot, cold, or not significant, after FDR correction.

    An area is only ever labelled if it survives the correction. Reporting an
    uncorrected significant result among 1,389 tests would be reporting noise.
    """
    out = np.full(len(z), NONE, dtype=object)
    sig = p_adj <= alpha
    out[sig & (z > 0)] = HOT
    out[sig & (z < 0)] = COLD
    return out


def hotspots(
    frame: pd.DataFrame,
    *,
    value_col: str,
    lon_col: str = "longitude",
    lat_col: str = "latitude",
    id_col: str = "geo_id",
    k: int = 8,
    alpha: float = 0.05,
) -> pd.DataFrame:
    """
    Full chain on a frame of areas.

    Rows missing a value or a coordinate are dropped before the test and are
    absent from the result: a hole in the data is not a cold spot, and letting
    one become one would be the same class of error as reading a suppressed
    death count as zero.

    Returns [id_col, gi_star, p_value, p_adjusted, cluster].
    """
    need = [id_col, value_col, lon_col, lat_col]
    missing = [c for c in need if c not in frame.columns]
    if missing:
        raise ValueError(f"frame is missing columns: {missing}")

    df = frame.dropna(subset=need).copy()
    if len(df) < k + 2:
        raise ValueError(f"only {len(df)} usable areas for k={k}")

    W = knn_weights(df[[lon_col, lat_col]].to_numpy(float), k=k)
    z = getis_ord_gi_star(df[value_col].to_numpy(float), W)
    p = two_sided_p(z)
    _, p_adj = benjamini_hochberg(p, alpha=alpha)

    return pd.DataFrame({
        id_col: df[id_col].to_numpy(),
        "gi_star": z,
        "p_value": p,
        "p_adjusted": p_adj,
        "cluster": classify(z, p_adj, alpha=alpha),
    })


# ---- consensus across neighbourhood sizes -----------------------------------
#
# Gi* needs a neighbourhood size, and on real access data the answer moves with
# it: on the California composite, hot-spot counts run from 100 at k=4 to 382 at
# k=16, and label agreement falls to about 0.76 at the extremes. Which places
# are hot is stable; how many is not.
#
# So report only what survives every k tested. An area is a consensus hot spot
# if it is significantly hot at EVERY neighbourhood size in the sweep, which
# makes the finding independent of a parameter nobody can derive. It is a
# conservative definition and it will miss real clusters at the margins; that is
# the intended trade, since the alternative is a count that can be quadrupled by
# a choice the reader cannot see.

DEFAULT_KS = (4, 6, 8, 12, 16)


def consensus_hotspots(
    frame: pd.DataFrame,
    *,
    value_col: str,
    ks: tuple[int, ...] = DEFAULT_KS,
    lon_col: str = "longitude",
    lat_col: str = "latitude",
    id_col: str = "geo_id",
    alpha: float = 0.05,
) -> pd.DataFrame:
    """
    Run Gi* at several neighbourhood sizes and keep only unanimous labels.

    Returns one row per area with:
        gi_star_<k>     the z-score at each k
        n_hot, n_cold   how many neighbourhood sizes gave each label
        cluster         the label at the middle k, for reference
        consensus       'hot'/'cold'/'none', unanimous across every k
        gi_star         the mean z-score across k, for shading

    `consensus` is what belongs on a map. `cluster` is kept so the sensitivity
    can be shown rather than asserted.
    """
    runs = {k: hotspots(frame, value_col=value_col, lon_col=lon_col,
                        lat_col=lat_col, id_col=id_col, k=k, alpha=alpha)
            for k in ks}

    base = runs[ks[len(ks) // 2]][[id_col]].copy()
    labels = pd.DataFrame({id_col: base[id_col]})
    zs = pd.DataFrame({id_col: base[id_col]})

    for k, r in runs.items():
        r = r.set_index(id_col)
        labels[f"k{k}"] = base[id_col].map(r["cluster"])
        zs[f"gi_star_{k}"] = base[id_col].map(r["gi_star"])

    lab_cols = [f"k{k}" for k in ks]
    n_hot = (labels[lab_cols] == HOT).sum(axis=1)
    n_cold = (labels[lab_cols] == COLD).sum(axis=1)

    consensus = np.where(
        n_hot == len(ks), HOT,
        np.where(n_cold == len(ks), COLD, NONE),
    )

    mid = runs[ks[len(ks) // 2]].set_index(id_col)
    out = pd.DataFrame({
        id_col: base[id_col],
        "gi_star": zs[[f"gi_star_{k}" for k in ks]].mean(axis=1),
        "cluster": base[id_col].map(mid["cluster"]),
        "p_adjusted": base[id_col].map(mid["p_adjusted"]),
        "n_hot": n_hot,
        "n_cold": n_cold,
        "consensus": consensus,
    })
    for k in ks:
        out[f"gi_star_{k}"] = zs[f"gi_star_{k}"]
    return out
