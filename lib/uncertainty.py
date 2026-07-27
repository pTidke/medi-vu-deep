"""
Monte Carlo rank intervals for the composite index.

WHY THIS EXISTS
The composite currently reports point estimates. Its headline finding rests on
rural ZCTAs of 1,000-5,500 people, and at that size a mortality rate is genuinely
unstable: a community with 25 pooled deaths could plausibly have produced 18 or
33 by chance alone, which moves its rank a long way. Without intervals there is
no way to tell "reliably underserved" from "small-denominator noise that cleared
the reliability filter", and that is the first question anyone will ask about the
rural result.

WHAT IS PROPAGATED
  1. Poisson sampling variation in death counts. The dominant term for small
     areas. Deaths in a ZCTA-band are treated as Poisson around the observed
     count, which is the standard small-area treatment for a rate numerator.
  2. Suppression-interval uncertainty. 28% of the CDPH file is suppressed; each
     suppressed cell's true value is somewhere in 1..10 and we impute a point
     value. Here each suppressed cell is instead drawn from DiscreteUniform{1..10},
     summed by the CLT since allocation makes cell counts fractional.
  3. Weight-scheme uncertainty. Weights are drawn from a Dirichlet centred on the
     base scheme, so the reported interval covers "reasonable weightings" rather
     than one arbitrary choice.

  4. Catchment size. The decay parameter is a judgement, not a measurement, so
     it is drawn lognormally around its base rather than asserted.
  5. PLACES model credible intervals, from the published _Crude95CI columns.
  6. ACS margins of error on the barrier indicators, combined in quadrature
     across tracts and converted with the derived-proportion formula. See
     lib/acs_moe.py — the arithmetic is not the obvious arithmetic.

WHAT IS NOT YET PROPAGATED (state this on the methodology page; do not imply the
interval is complete)
  - ACS margins of error on the population denominators used for age
    standardisation. The barrier indicators carry theirs; the denominators do
    not yet.
  - Geographic allocation uncertainty in the ZIP-to-tract residential ratios.
  Adding these would widen intervals, so the reported bands are a LOWER BOUND on
  total uncertainty.

A NOTE ON THE POINT IMPUTATION
lib.deaths imputes suppressed cells at 5. DiscreteUniform{1..10} has mean 5.5, so
the point estimate sits marginally below the MC centre in high-suppression ZCTAs.
The gap is small and we keep 5 for the deterministic path rather than silently
changing published numbers, but it is a real inconsistency worth stating. Note
also that true small counts are right-skewed toward 1-3 rather than uniform, so
a uniform prior is conservative: it pushes rates up slightly where suppression is
heavy.
"""

from __future__ import annotations

from pandas.core.arrays import sparse
import numpy as np
import pandas as pd

from lib.deaths import read_deaths, reconstruct_complementary, SUPPRESSED_MIDPOINT
from lib.mortality import COMBINE_MAP, COMBINED_BANDS, STANDARD_WEIGHTS_COMBINED
from lib.acs_moe import Z90
from lib.composite import complement_geometric_score, percentile_rank, winsorize

# DiscreteUniform{1..10}: mean 5.5, variance (10^2 - 1)/12 = 8.25
SUPPRESSION_MEAN = 5.5
SUPPRESSION_VAR = 8.25
SUPPRESSION_MIN = 1
SUPPRESSION_MAX = 10


# ---- band-level table with suppression carried through ----------------------

def build_zcta_band_table(
    deaths_path: str,
    zip_tract_crosswalk: pd.DataFrame,
    acs_pop_tract: pd.DataFrame,
    tract_zcta_crosswalk: pd.DataFrame,
) -> pd.DataFrame:
    """
    ZCTA x band table carrying deaths, the fractional number of suppressed cells
    behind them, and single-year population.

    The deterministic chain in lib.mortality throws the suppression count away
    once it has imputed. The MC needs it back, because a ZCTA whose deaths are
    mostly imputed carries far more uncertainty than one whose deaths were all
    reported, even at identical totals.
    """
    df = reconstruct_complementary(read_deaths(deaths_path))
    age = df[(df["Cause"] == "ALL") & (df["Strata"] == "Age")].copy()
    age = age.rename(columns={"Strata_Name": "band"})
    age["band"] = age["band"].replace(COMBINE_MAP)
    age["is_sup"] = (age["suppress_kind"] == "small").astype(float)

    pooled = age.groupby(["ZIP_Code", "band"], as_index=False).agg(
        deaths=("count_imp", "sum"),
        n_suppressed=("is_sup", "sum"),
    )

    cw = zip_tract_crosswalk.copy()
    cw["zip"] = cw["zip"].astype(str).str.zfill(5)
    cw["geoid"] = cw["geoid"].astype(str).str.zfill(11)
    pooled["ZIP_Code"] = pooled["ZIP_Code"].astype(str).str.zfill(5)

    m = pooled.merge(cw[["zip", "geoid", "res_ratio"]],
                     left_on="ZIP_Code", right_on="zip", how="inner")
    # both quantities allocate by the same residential ratio
    m["deaths"] = m["deaths"] * m["res_ratio"]
    m["n_suppressed"] = m["n_suppressed"] * m["res_ratio"]

    tz = tract_zcta_crosswalk.copy()
    tz["geoid"] = tz["geoid"].astype(str).str.zfill(11)
    m = m.merge(tz, on="geoid", how="left")
    zdeaths = m.groupby(["zcta", "band"], as_index=False)[["deaths", "n_suppressed"]].sum()

    pop = acs_pop_tract.rename(columns={"geo_id": "geoid"}).copy()
    pop["geoid"] = pop["geoid"].astype(str).str.zfill(11)
    pop = pop.merge(tz, on="geoid", how="left")

    # The denominator's margin travels with it, in quadrature. Without it the
    # rate is treated as though its denominator were counted rather than
    # surveyed, and at ZCTA-band grain that denominator is often a few hundred
    # people estimated from a sample.
    agg = {"population": ("population", "sum")}
    if "population_moe" in pop.columns:
        pop["_pop_var"] = pop["population_moe"].fillna(0.0) ** 2
        agg["_pop_var"] = ("_pop_var", "sum")
    zpop = pop.groupby(["zcta", "band"], as_index=False).agg(**agg)
    if "_pop_var" in zpop:
        zpop["population_moe"] = np.sqrt(zpop.pop("_pop_var"))

    out = zdeaths.merge(zpop, on=["zcta", "band"], how="outer")
    return out.rename(columns={"zcta": "geo_id"}).fillna(
        {"deaths": 0.0, "n_suppressed": 0.0, "population": 0.0,
         "population_moe": 0.0}
    )


def pivot_bands(band_table: pd.DataFrame):
    """
    Pivot to aligned (n_zcta, n_band) matrices in canonical band order.

    Returns (geo_ids, deaths, n_suppressed, population, population_moe). The
    last is all zeros when the band table was built without margins, which the
    draw reads as "no denominator uncertainty" rather than inventing one.
    """
    def m(col):
        if col not in band_table.columns:
            col_zero = band_table.assign(**{col: 0.0})
            return m_from(col_zero, col)
        return m_from(band_table, col)

    def m_from(frame, col):
        w = frame.pivot_table(index="geo_id", columns="band", values=col,
                              aggfunc="sum", fill_value=0.0)
        for b in COMBINED_BANDS:
            if b not in w.columns:
                w[b] = 0.0
        return w[COMBINED_BANDS].sort_index()

    d, s, p = m("deaths"), m("n_suppressed"), m("population")
    pm = m("population_moe")
    return (list(d.index), d.to_numpy(float), s.to_numpy(float),
            p.to_numpy(float), pm.to_numpy(float))


# ---- the draws --------------------------------------------------------------

def draw_asmr(
    deaths: np.ndarray,
    n_suppressed: np.ndarray,
    population: np.ndarray,
    *,
    n_draws: int,
    n_years: int = 6,
    rng: np.random.Generator | None = None,
    population_moe: np.ndarray | None = None,
) -> np.ndarray:
    """
    Return an (n_draws, n_zcta) array of age-standardized rates per 100k.

    The observed (reported) portion of deaths is resampled Poisson. The imputed
    portion is resampled from the suppression interval. Splitting them matters:
    applying Poisson to an imputed value would treat a guess as if it were a
    measurement.

    THE DENOMINATOR IS A SURVEY ESTIMATE TOO. Deaths are counted; the people
    they are divided by are sampled. Passing population_moe resamples the
    denominator alongside the numerator, which matters most in exactly the
    small ZCTAs the headline finding rests on — a band of a few hundred people
    carries a margin worth a third of itself. Omit it and the denominator is
    treated as exact, which is what this pipeline did until now.

    Population is drawn per band and floored at zero. A band that draws to zero
    contributes nothing to the standardised rate rather than dividing by zero,
    which is the same rule the deterministic path uses.
    """
    rng = rng or np.random.default_rng()
    weights = np.array([STANDARD_WEIGHTS_COMBINED[b] for b in COMBINED_BANDS])
    person_years = population * n_years

    # deaths that were actually reported, backing out the point imputation
    observed = np.maximum(deaths - n_suppressed * SUPPRESSED_MIDPOINT, 0.0)

    sup_mu = SUPPRESSION_MEAN * n_suppressed
    sup_sd = np.sqrt(SUPPRESSION_VAR * n_suppressed)
    sup_lo = SUPPRESSION_MIN * n_suppressed      # a cell cannot be below 1
    sup_hi = SUPPRESSION_MAX * n_suppressed      # nor above 10

    pop_sd = (None if population_moe is None
              else np.asarray(population_moe, dtype=float) / Z90)

    out = np.empty((n_draws, deaths.shape[0]), dtype=float)
    for i in range(n_draws):
        drawn = rng.poisson(observed).astype(float)
        if n_suppressed.any():
            sup = rng.normal(sup_mu, np.where(sup_sd > 0, sup_sd, 1e-12))
            drawn = drawn + np.clip(sup, sup_lo, sup_hi)

        if pop_sd is None:
            py = person_years
        else:
            py = np.maximum(rng.normal(population, pop_sd), 0.0) * n_years

        rate = np.divide(drawn, py, out=np.zeros_like(drawn), where=py > 0)
        out[i] = (rate * weights).sum(axis=1) * 100_000
    return out


def draw_weights(
    base: dict[str, float],
    *,
    n_draws: int,
    concentration: float = 50.0,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """
    (n_draws, n_indicator) Dirichlet weight draws centred on `base`.

    Higher `concentration` means tighter around the base scheme. 50 keeps draws
    recognisably similar to the stated weights while still exploring alternatives;
    the three explicit schemes already agree at rho>0.96, so this is a sensitivity
    band rather than a claim that any weighting is as good as any other.
    """
    rng = rng or np.random.default_rng()
    alpha = np.array([base[k] for k in base]) * concentration
    return rng.dirichlet(alpha, size=n_draws)


# ---- full composite Monte Carlo --------------------------------------------

def monte_carlo_ranks(
    indicators: pd.DataFrame,
    draws: dict[str, np.ndarray] | np.ndarray,
    base_weights: dict[str, float],
    *,
    asmr_col: str = "asmr_per_100k",
    concentration: float = 50.0,
    worst_decile_frac: float = 0.10,
    rng: np.random.Generator | None = None,
) -> pd.DataFrame:
    """
    Recompute the composite once per draw and summarise the rank distribution.

    `indicators` is ZCTA-indexed with the pruned indicator columns, already
    sign-aligned. `asmr_draws` is (n_draws, n_zcta) aligned to indicators.index.

    `draws` maps indicator name -> (n_draws, n_zcta) array for every column being
    resampled. Passing a bare array is accepted for backward compatibility and
    treated as {asmr_col: array}.

    Columns absent from `draws` are held at their point values, and their
    percentile ranks are computed once rather than per draw. That is what keeps
    this fast enough for 1000+ draws even with several resampled indicators.

    Returns per-ZCTA: median rank, 5th/95th percentile rank, interval width, and
    the probability of landing in the worst decile.
    """
    rng = rng or np.random.default_rng()
    cols = list(base_weights)
    if isinstance(draws, np.ndarray):
        draws = {asmr_col: draws}
    if not draws:
        raise ValueError("no resampled indicators supplied")

    shapes = {a.shape for a in draws.values()}
    if len(shapes) != 1:
        raise ValueError(f"draw arrays disagree on shape: {shapes}")
    n_draws, n_zcta = shapes.pop()
    if n_zcta != len(indicators):
        raise ValueError("draws are not aligned to indicators")

    # fixed percentile ranks for every indicator that is NOT resampled
    fixed = {}
    for c in cols:
        if c not in draws:
            fixed[c] = percentile_rank(winsorize(indicators[c])).to_numpy(float)

    w_draws = draw_weights(base_weights, n_draws=n_draws,
                           concentration=concentration, rng=rng)
    order = {c: i for i, c in enumerate(cols)}
    n_worst = max(1, int(round(n_zcta * worst_decile_frac)))

    ranks = np.empty((n_draws, n_zcta), dtype=float)

    for i in range(n_draws):
        p = np.empty((n_zcta, len(cols)), dtype=float)
        for c in cols:
            if c in draws:
                p[:, order[c]] = percentile_rank(
                    winsorize(pd.Series(draws[c][i], index=indicators.index))
                ).to_numpy(float)
            else:
                p[:, order[c]] = fixed[c]

        # Same aggregation the composite uses, from the same function. An
        # unscorable ZCTA comes back NaN here exactly as it does there.
        score = complement_geometric_score(p, w_draws[i])

        # rank 1 = most underserved; NaN scores keep a NaN rank
        ranks[i] = pd.Series(score).rank(ascending=False, method="min").to_numpy(float)

    # Probability is conditional on the draws where the ZCTA was scorable at
    # all. Dividing by n_draws would quietly report "never in the worst decile"
    # for a ZCTA that was never rankable, which is a different claim.
    scored = np.isfinite(ranks)
    n_scored = scored.sum(axis=0)
    in_worst = (scored & (ranks <= n_worst)).sum(axis=0)

    with np.errstate(invalid="ignore"):
        out = pd.DataFrame({
            "geo_id": indicators.index,
            "rank_median": np.nanmedian(ranks, axis=0),
            "rank_p05": np.nanpercentile(ranks, 5, axis=0),
            "rank_p95": np.nanpercentile(ranks, 95, axis=0),
            "rank_width": (np.nanpercentile(ranks, 95, axis=0)
                           - np.nanpercentile(ranks, 5, axis=0)),
            "prob_worst_decile": np.where(n_scored > 0, in_worst / n_scored, np.nan),
        })

    # A ZCTA scorable in only a handful of draws has a median drawn from those
    # few, which reads as a confident estimate. Require a majority.
    thin = n_scored < n_draws / 2
    out.loc[thin, ["rank_median", "rank_p05", "rank_p95",
                   "rank_width", "prob_worst_decile"]] = np.nan
    return out


# ---- catchment-size uncertainty in the supply layer -------------------------
#
# The composite's top ranks are now dominated by remote rural ZCTAs, and that
# ordering comes largely from the supply indicators. Those depend on a catchment
# parameter (sigma) that is a judgment call, not a measured quantity, and the
# sensitivity sweep showed the ZCTA ranking is only stable within roughly +/-50%
# of it (rho 0.98 at 12.5km, 0.94 at 15km, 0.85 at 20km against a 10km
# reference). Treating sigma as certain would therefore understate uncertainty
# exactly where the headline result sits. These functions resample it.
#
# The deeper issue is that straight-line distance is standing in for travel time,
# and no single distance catchment is correct statewide. Resampling sigma widens
# the interval honestly but does not fix that; drive-time routing does.

def draw_prevalence(
    point: np.ndarray,
    se: np.ndarray,
    *,
    n_draws: int,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """
    Return an (n_draws, n_zcta) array of draws for a published percentage.

    Used for both CDC PLACES prevalence and the ACS barrier shares: both are
    percentages published with a stated uncertainty that this project used to
    discard.

    PLACES prevalence is MODELLED, not measured: a small-area estimate from
    BRFSS with its own credible interval, which the release publishes and which
    this project previously discarded. Treating the point estimate as exact made
    the rank intervals narrower than the evidence supports, and narrowest
    exactly where the model is least sure.

    Normal on the prevalence scale, truncated at zero. Prevalence is a
    percentage and a normal draw can wander below it; clipping is the honest
    floor because a negative prevalence is not a wider interval, it is an
    impossible value. The upper end needs no clip at these magnitudes — the
    largest published estimate here is far from 100.

    A ZCTA with no published standard error keeps its point estimate in every
    draw. That is deliberate: it contributes no width rather than an invented
    one, which keeps the intervals a lower bound in the same direction as
    everything else this pipeline does not yet propagate.

    KNOWN LIMITATION. Clipping a symmetric normal at zero shifts its mean
    upward, and the shift is large when the standard error rivals the estimate
    — a 0% area with a 20-point standard error draws a half-normal averaging
    well above zero. A Beta or logit-normal draw would respect the bounds
    properly. It matters little here because the estimates with standard errors
    that large sit on denominators of a few dozen people and are already
    flagged low-reliability, and because upstream anything whose margin spans
    the whole scale is dropped rather than drawn. Worth revisiting before
    trusting a single small area's interval on its own.
    """
    rng = rng or np.random.default_rng()
    point = np.asarray(point, dtype=float)
    se = np.nan_to_num(np.asarray(se, dtype=float), nan=0.0)
    draws = rng.normal(point[None, :], se[None, :], size=(n_draws, point.size))
    return np.maximum(draws, 0.0)


SIGMA_LOG_SD = 0.20   # 90% of draws land within roughly 0.72x to 1.39x of base


def draw_sigma(
    base: float,
    *,
    n_draws: int,
    log_sd: float = SIGMA_LOG_SD,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """
    Lognormal draws for the catchment sigma, centred on `base`.

    Lognormal rather than normal because sigma is a positive scale parameter: a
    catchment twice as wide and one half as wide are equally plausible
    departures, which is multiplicative, not additive. The default log_sd of 0.20
    puts a 90% interval at roughly 0.72x to 1.39x the base — 10.8-20.8km around
    a 15km base, the band the sensitivity sweep showed as defensible.

    THE SPREAD TRANSFERS ACROSS UNITS AND THE CENTRE DOES NOT. Because the
    prior is multiplicative, that same log_sd means the same +/-39% whether the
    base is kilometres or minutes, so moving the model to drive time does not
    require re-justifying the width. The base itself does have to move: see
    lib.accessibility.SIGMA_MINUTES. This parameter was named base_km, which
    would have made a minutes value look like a kilometres one at every call
    site.
    """
    rng = rng or np.random.default_rng()
    return np.exp(rng.normal(np.log(base), log_sd, size=n_draws))


def population_rollup_matrix(
    tract_ids: list[str],
    tract_pop: np.ndarray,
    tract_zcta: pd.DataFrame,
) -> tuple[list[str], "sparse.csr_matrix"]:
    """
    Sparse (n_zcta, n_tract) matrix that population-weights tract values up to
    ZCTA in a single matrix multiply.

    Row z holds pop[t] / sum(pop in z) for each tract t in ZCTA z, so the product
    is a weighted mean rather than a plain one. Precomputing it turns the rollup
    from a groupby per draw into one matvec per draw.
    """
    from scipy import sparse as sp

    idx = {t: i for i, t in enumerate(tract_ids)}
    tz = tract_zcta.copy()
    tz["geoid"] = tz["geoid"].astype(str).str.zfill(11)
    tz = tz[tz["geoid"].isin(idx)]

    zctas = sorted(tz["zcta"].unique())
    zidx = {z: i for i, z in enumerate(zctas)}

    rows = tz["zcta"].map(zidx).to_numpy()
    cols = tz["geoid"].map(idx).to_numpy()
    vals = tract_pop[cols].astype(float)

    M = sp.csr_matrix((vals, (rows, cols)),
                      shape=(len(zctas), len(tract_ids)))
    totals = np.asarray(M.sum(axis=1)).ravel()
    inv = np.divide(1.0, totals, out=np.zeros_like(totals), where=totals > 0)
    scale = sp.diags(inv)
    return zctas, (scale @ M).tocsr()


def draw_access(
    D: "sparse.csr_matrix",
    demand_pop: np.ndarray,
    supply_capacity: np.ndarray,
    rollup: "sparse.csr_matrix",
    sigmas: np.ndarray,
    *,
    decay: str = "gaussian",
) -> np.ndarray:
    """
    (n_draws, n_zcta) accessibility, one row per sigma draw.

    D is the precomputed sparse TRAVEL COST matrix — kilometres from
    lib.accessibility.distance_matrix, or minutes from the cached OSRM matrix.
    `sigmas` must be in the same unit as D; the caller owns that, because
    nothing here can tell the two apart and a 25.5 read as kilometres is a
    plausible number and a different model.

    Built once at the widest reach. Each draw only re-applies the decay to
    D.data and runs two sparse matvecs, so the cost per draw is milliseconds
    rather than the seconds a rebuild would take.
    """
    from lib.accessibility import weights_from_travel, e2sfca

    out = np.empty((len(sigmas), rollup.shape[0]), dtype=float)
    for i, s in enumerate(sigmas):
        W = weights_from_travel(D, decay=decay, sigma=float(s))
        out[i] = rollup @ e2sfca(demand_pop, supply_capacity, W)
    return out
