"""
Composite healthcare-access index construction.

Every methodology decision the index makes lives here, in one place, so the
methodology page can be written straight from this file.

Chain (each step is a separate tested function, not a monolith):

  1. sign-align      every indicator so HIGHER ALWAYS MEANS WORSE ACCESS
  2. winsorize       clip at the 1st/99th percentile to stop a single extreme
                     ZCTA (Camp Pendleton, a 40-person ZCTA) from dominating
  3. percentile-rank normalize to (0,1) exclusive; robust, unit-free, and makes
                     no distributional assumption
  4. correlation prune  drop one of any pair above r=0.85, because redundant
                     indicators silently inflate the weight of whatever they
                     measure in common
  5. weight          three schemes computed side by side: equal, PCA first
                     component, and a documented expert scheme. Publishing all
                     three is the defense against "why 0.30?"
  6. aggregate       COMPLEMENT WEIGHTED GEOMETRIC MEAN, not arithmetic, so a
                     ZCTA that is catastrophic on one dimension cannot average
                     its way to the middle. UNDP made the geometric switch for
                     the HDI in 2010 for the same reason -- but note the HDI is
                     oriented higher-is-better and ours is higher-is-worse, so
                     the plain geometric mean would push the wrong way. See
                     weighted_geometric_mean for the full argument.

Why percentile ranks are mapped to (0,1) EXCLUSIVE: a geometric mean containing
a single exact zero is zero, which would collapse the best-ranked ZCTA on any
indicator to a meaningless 0. rank/(n+1) keeps every value strictly inside the
open interval and preserves the ordering exactly.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import rankdata


# ---- 1. sign alignment ------------------------------------------------------

def sign_align(
    df: pd.DataFrame,
    higher_is_worse: dict[str, bool],
) -> pd.DataFrame:
    """
    Flip any indicator where a HIGHER raw value means BETTER access, so that
    after this step higher always means worse.

    higher_is_worse maps column -> True (already worse-is-higher, leave alone)
                                or False (better-is-higher, negate).

    Negation rather than reciprocal: we are about to percentile-rank anyway, and
    only the ORDER matters at that point. Negating is monotonic and cannot divide
    by zero, which a reciprocal can.

    Every indicator must be listed explicitly. An unlisted column raises, because
    a silently-unaligned indicator inverts that dimension of the whole index and
    is nearly impossible to spot in the output.
    """
    missing = set(df.columns) - set(higher_is_worse)
    if missing:
        raise ValueError(
            f"unaligned indicators (add to higher_is_worse): {sorted(missing)}"
        )
    out = df.copy()
    for col, worse in higher_is_worse.items():
        if col in out.columns and not worse:
            out[col] = -out[col]
    return out


# ---- 2. winsorize -----------------------------------------------------------

def winsorize(s: pd.Series, lower: float = 0.01, upper: float = 0.99) -> pd.Series:
    """Clip to the [lower, upper] quantiles. NaNs pass through untouched."""
    lo, hi = s.quantile(lower), s.quantile(upper)
    return s.clip(lower=lo, upper=hi)


# ---- 3. percentile-rank normalization --------------------------------------

def percentile_rank(s: pd.Series) -> pd.Series:
    """
    Map to (0,1) EXCLUSIVE via rank/(n+1), average-ranking ties.

    NaNs stay NaN and do not consume a rank slot, so a ZCTA missing one
    indicator does not distort the others' ranks.
    """
    out = pd.Series(np.nan, index=s.index, dtype=float)
    present = s.notna()
    n = int(present.sum())
    if n == 0:
        return out
    out.loc[present] = rankdata(s.loc[present], method="average") / (n + 1)
    return out


def normalize_indicators(
    df: pd.DataFrame,
    cols: list[str],
    *,
    winsor_lower: float = 0.01,
    winsor_upper: float = 0.99,
) -> pd.DataFrame:
    """Winsorize then percentile-rank each column. Returns a new frame."""
    out = pd.DataFrame(index=df.index)
    for c in cols:
        out[c] = percentile_rank(winsorize(df[c], winsor_lower, winsor_upper))
    return out


# ---- 4. correlation prune ---------------------------------------------------

def prune_correlated(
    df: pd.DataFrame,
    cols: list[str],
    threshold: float = 0.85,
    *,
    priority: list[str] | None = None,
) -> tuple[list[str], list[tuple[str, str, float]]]:
    """
    Drop one of every pair correlating above `threshold` (Spearman).

    Returns (kept_columns, dropped) where dropped records
    (dropped_col, kept_because_of_col, rho) so the methodology page can state
    exactly what was removed and why.

    `priority` orders which column survives a collision (earlier = keep).
    Anything unlisted is ranked after the listed ones, then alphabetically, so
    the outcome is deterministic and never depends on dict ordering.
    """
    priority = priority or []
    order = sorted(cols, key=lambda c: (priority.index(c) if c in priority
                                        else len(priority), c))
    corr = df[cols].corr(method="spearman").abs()

    kept: list[str] = []
    dropped: list[tuple[str, str, float]] = []
    for c in order:
        collision = None
        for k in kept:
            rho = corr.loc[c, k]
            if pd.notna(rho) and rho > threshold:
                collision = (k, float(rho))
                break
        if collision is None:
            kept.append(c)
        else:
            dropped.append((c, collision[0], collision[1]))
    return kept, dropped


# ---- 5. weight schemes ------------------------------------------------------

def weights_equal(cols: list[str]) -> dict[str, float]:
    """Every surviving indicator counts the same. The honest default."""
    w = 1.0 / len(cols)
    return {c: w for c in cols}


def weights_pca(df: pd.DataFrame, cols: list[str]) -> dict[str, float]:
    """
    Weights from the absolute loadings of the first principal component,
    normalized to sum to 1. This lets the data say which indicators carry the
    shared 'underserved' signal rather than asserting it.

    Rows with any NaN are dropped for the fit only; the returned weights apply
    to every row.
    """
    from sklearn.decomposition import PCA

    X = df[cols].dropna()
    if len(X) < len(cols) + 1:
        raise ValueError("not enough complete rows to fit PCA")
    pca = PCA(n_components=1)
    pca.fit((X - X.mean()) / X.std(ddof=0))
    loadings = np.abs(pca.components_[0])
    loadings = loadings / loadings.sum()
    return {c: float(w) for c, w in zip(cols, loadings)}


def weights_expert(scheme: dict[str, float], cols: list[str]) -> dict[str, float]:
    """
    A documented, argued-for weighting, renormalized over whatever survived the
    correlation prune. Raises if a surviving indicator has no stated weight,
    because a silent zero-weight would quietly delete a dimension.
    """
    missing = [c for c in cols if c not in scheme]
    if missing:
        raise ValueError(f"expert scheme missing weights for: {missing}")
    total = sum(scheme[c] for c in cols)
    return {c: scheme[c] / total for c in cols}


# ---- 6. aggregation ---------------------------------------------------------

#: Fraction of total indicator weight that must be present before a row gets a
#: score at all. Below it the row is NaN rather than an index built from one
#: indicator pretending to be the whole thing.
MIN_COVERAGE = 0.5


def complement_geometric_score(
    p: np.ndarray,
    w: np.ndarray,
    *,
    min_coverage: float = MIN_COVERAGE,
) -> np.ndarray:
    """
    The index's aggregation rule, as one implementation on plain arrays.

    THIS FUNCTION EXISTS BECAUSE THERE USED TO BE TWO OF IT. `build_composite`
    aggregated with a pandas version of this rule and the Monte Carlo in
    lib/uncertainty.py aggregated with a numpy version, and the two drifted:
    they applied the coverage gate to different quantities, so ZCTAs the
    composite refused to score still came out of the simulation with a rank.
    Two zero-population ZCTAs were published at 4th worst in California that
    way. A rule this important gets one implementation, and both callers use it.

    p : (n_rows, n_cols) percentile ranks in (0,1). NaN means "not measured".
    w : (n_cols,) weights, aligned to p's columns.

    Returns (n_rows,) scores, NaN where present weight is below min_coverage.
    """
    present = ~np.isnan(p)
    covered = present.astype(float) @ w

    # log1p(-p) rather than log(1 - p): more accurate near p = 0, and the clip
    # keeps p = 1 from producing -inf if a caller ever hands over a closed
    # interval. percentile_rank already guarantees the open one.
    logs = np.log1p(-np.clip(np.nan_to_num(p, nan=0.0), 0.0, 1.0 - 1e-12))
    weighted = (np.where(present, logs, 0.0) * w).sum(axis=1)

    with np.errstate(invalid="ignore", divide="ignore"):
        score = 1.0 - np.exp(weighted / np.where(covered > 0, covered, np.nan))
    return np.where(covered >= min_coverage, score, np.nan)


def weighted_geometric_mean(
    df: pd.DataFrame,
    weights: dict[str, float],
    *,
    min_coverage: float = 0.5,
) -> pd.Series:
    """
    Deprivation score via the COMPLEMENT geometric mean:

        score = 1 - exp( sum_i w_i * ln(1 - p_i) )

    Read the reasoning carefully, because the naive version is wrong here.

    A plain geometric mean is pulled toward the MINIMUM of its inputs. The HDI
    exploits that: HDI dimensions are oriented higher-is-better, so pulling
    toward the minimum penalizes a country for being bad at anything.

    Our indicators are oriented higher-is-WORSE. Under that orientation the
    minimum is the GOOD end, so a plain geometric mean would REWARD a ZCTA for
    being catastrophic on one dimension:

        balanced   [0.5, 0.5] -> geo 0.500
        one catastrophe [0.9, 0.1] -> geo 0.300   (looks better. wrong.)

    So we geometrically aggregate ADEQUACY (1 - p), which is oriented
    higher-is-better exactly like HDI, then report its complement:

        balanced   -> 0.500
        one catastrophe -> 0.700   (correctly ranks worse)

    A ZCTA cannot now average its way out of one catastrophic dimension.

    Inputs must lie strictly inside (0,1); percentile_rank guarantees that, and
    it is also what keeps ln(1 - p) finite.

    Rows missing some indicators renormalize weights over the present ones, but
    only if at least `min_coverage` of total weight is present; otherwise the
    row is NaN rather than a composite built from one indicator pretending to be
    the whole index.
    """
    cols = list(weights)
    w = np.asarray([weights[c] for c in cols], dtype=float)
    score = complement_geometric_score(
        df[cols].to_numpy(dtype=float), w, min_coverage=min_coverage,
    )
    return pd.Series(score, index=df.index)


def weighted_arithmetic_mean(
    df: pd.DataFrame,
    weights: dict[str, float],
) -> pd.Series:
    """Provided only to demonstrate, in the write-up, what geometric buys."""
    cols = list(weights)
    W = pd.Series(weights, dtype=float)
    X = df[cols]
    present = X.notna()
    covered = present.mul(W, axis=1).sum(axis=1)
    return X.mul(W, axis=1).sum(axis=1, skipna=True) / covered.where(covered > 0)


# ---- full chain -------------------------------------------------------------

def build_composite(
    indicators: pd.DataFrame,
    higher_is_worse: dict[str, bool],
    *,
    expert_scheme: dict[str, float] | None = None,
    corr_threshold: float = 0.85,
    priority: list[str] | None = None,
) -> dict:
    """
    Run the whole chain and return every intermediate, because the methodology
    page needs them and a reviewer will ask.

    `indicators` is ZCTA-indexed, one column per raw indicator.

    Returns a dict with: aligned, normalized, kept, dropped, weights (per
    scheme), scores (per scheme), and ranks (per scheme).
    """
    aligned = sign_align(indicators, higher_is_worse)
    normalized = normalize_indicators(aligned, list(aligned.columns))
    kept, dropped = prune_correlated(
        normalized, list(normalized.columns), corr_threshold, priority=priority
    )

    schemes: dict[str, dict[str, float]] = {
        "equal": weights_equal(kept),
        "pca": weights_pca(normalized, kept),
    }
    if expert_scheme:
        schemes["expert"] = weights_expert(expert_scheme, kept)

    scores, ranks = {}, {}
    for name, w in schemes.items():
        s = weighted_geometric_mean(normalized[kept], w)
        scores[name] = s
        # rank 1 = most underserved (highest composite)
        ranks[name] = s.rank(ascending=False, method="min")

    return {
        "aligned": aligned,
        "normalized": normalized,
        "kept": kept,
        "dropped": dropped,
        "weights": schemes,
        "scores": pd.DataFrame(scores),
        "ranks": pd.DataFrame(ranks),
    }
