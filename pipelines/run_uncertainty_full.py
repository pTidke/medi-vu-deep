"""
Monte Carlo rank intervals propagating BOTH mortality and catchment uncertainty.

    python pipelines/run_uncertainty_full.py [--draws 500]

Supersedes run_uncertainty.py, which held the supply layer fixed.

WHY THIS EXISTS
Once supply entered the composite, the top ranks became almost entirely remote
rural ZCTAs, and that ordering is driven by the accessibility indicators. Those
depend on a catchment sigma that is a judgment call: the sensitivity sweep shows
ZCTA rank agreement of 0.98 at 1.25x and 0.93 at 1.5x the reference catchment,
falling to 0.85 at 2x. Holding sigma fixed would treat the least certain input
as exact, directly underneath the headline result.

WHAT IS PROPAGATED NOW
  1. Poisson sampling variation in death counts
  2. Suppression-interval uncertainty in imputed death cells
  3. Catchment size, lognormal around the base sigma
  4. Weight-scheme uncertainty, Dirichlet around the base scheme
  5. PLACES model credible intervals on chronic-disease prevalence
  6. ACS margins of error on the barrier shares, via the Census
     derived-proportion formula
  7. ACS margins of error on the age-standardisation DENOMINATOR -- deaths are
     counted, the people they are divided by are sampled

THE TRAVEL MODEL MUST MATCH run_supply
--travel drivetime resamples the catchment over the cached OSRM matrix, in
minutes; --travel haversine does it over straight-line distance, in kilometres.
Mixing them — a drive-time point estimate with a straight-line interval — would
produce an interval that describes a model the index does not use, which is a
harder error to notice than an outright crash.

STILL NOT PROPAGATED (so intervals remain a lower bound)
  ZIP-to-tract allocation uncertainty in the residential ratios.

  The systematic error from straight-line distance used to head this list. It
  is gone: routing removed it rather than widening around it, which resampling
  never could, because a bias is not a variance.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib.contracts import zcta_uncertainty
from lib.validate import validate

SILVER = ROOT / "data" / "silver"
GOLD = ROOT / "data" / "gold"


def _load_dotenv():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--travel", choices=["drivetime", "haversine"],
                    default="drivetime",
                    help="must match what run_supply used, or the point estimate "
                         "and its interval describe different models")
    ap.add_argument("--sigma", type=float, default=None,
                    help="base catchment; minutes for drivetime, km for haversine")
    ap.add_argument("--cutoff", type=float, default=120.0,
                    help="haversine matrix cutoff; must cover the widest sigma draw")
    args = ap.parse_args()

    from lib.accessibility import SIGMA_KM, SIGMA_MINUTES
    drivetime = args.travel == "drivetime"
    base_sigma = args.sigma if args.sigma is not None else (
        SIGMA_MINUTES if drivetime else SIGMA_KM)
    unit = "min" if drivetime else "km"
    print(f"travel model: {args.travel}  (base sigma {base_sigma:g} {unit})")

    _load_dotenv()
    # This writes a published gold table, so a contract violation halts the
    # run rather than being logged and shipped. Override for exploration.
    os.environ.setdefault("MEDIVU_VALIDATE", "strict")
    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))
    rng = np.random.default_rng(args.seed)

    from lib.accessibility import distance_matrix
    from pipelines.run_drivetime import load_cached
    from lib.geography import load_tract_centroids
    from lib.mortality import COMBINE_MAP
    from lib.spatial import build_tract_zcta, build_zcta_centroids
    from lib.uncertainty import (
        build_zcta_band_table, pivot_bands, draw_asmr, draw_prevalence,
        draw_sigma, draw_access, population_rollup_matrix, monte_carlo_ranks,
    )
    from pipelines.ingest.load_acs import load_population_by_age
    from pipelines.ingest.load_supply import place_at_zcta_centroids

    comp = pd.read_parquet(GOLD / "zcta_composite.parquet").set_index("geo_id")
    target = list(comp.index)
    print(f"target ZCTAs: {len(target):,}")

    # ---- mortality draws ---------------------------------------------------
    # with_moe: the age-standardisation denominator is a survey estimate, and
    # until now it was the one input treated as exact.
    pop_bands = load_population_by_age("tract", with_moe=True)
    pop_bands["band"] = pop_bands["band"].replace(COMBINE_MAP)
    # Collapsing CDPH bands into the combined partition sums the counts and
    # combines their margins in quadrature, same rule as everywhere else.
    pop_bands["_var"] = pop_bands["population_moe"].fillna(0.0) ** 2
    pop_bands = pop_bands.groupby(["geo_id", "band"], as_index=False).agg(
        population=("population", "sum"), _var=("_var", "sum"))
    pop_bands["population_moe"] = np.sqrt(pop_bands.pop("_var"))

    zip_tract = pd.read_excel(data_root / "ZIP-TRACT_032026.xlsx")
    zip_tract = zip_tract.rename(columns={c: c.lower() for c in zip_tract.columns})
    tract_zcta = build_tract_zcta(
        str(data_root / "tl_2025_us_zcta520/tl_2025_us_zcta520.shp"),
        str(data_root / "CenPop2020_Mean_TR.txt"),
    )
    deaths_path = (data_root / "death-profiles-by-zip-code-jjohw8ja"
                   / "2019-2024-final-deaths-by-year-by-zip-code.csv")

    print("building band table...")
    bt = build_zcta_band_table(str(deaths_path), zip_tract, pop_bands, tract_zcta)
    ids, D_, S_, P_, PM_ = pivot_bands(bt)
    keep = [i for i, g in enumerate(ids) if g in set(target)]
    ids = [ids[i] for i in keep]
    print(f"drawing {args.draws} mortality realisations...")
    asmr = draw_asmr(D_[keep], S_[keep], P_[keep], n_draws=args.draws, rng=rng,
                     population_moe=PM_[keep])
    rel = PM_[keep].sum(axis=1) / np.maximum(P_[keep].sum(axis=1), 1)
    print(f"  denominator margin: median {np.median(rel):.1%} of the "
          f"ZCTA population estimate")
    asmr_df = pd.DataFrame(asmr, columns=ids).reindex(columns=target)

    # ---- supply draws ------------------------------------------------------
    demand = load_tract_centroids(str(data_root / "CenPop2020_Mean_TR.txt"))
    # Same filter run_drivetime applied before routing. The cached matrix is
    # row-aligned to THAT frame, and the manifest check below would reject a
    # mismatch, but rebuilding the rollup from a different frame would be a
    # quieter error: every array here derives from these rows.
    demand = demand.dropna(subset=["longitude", "latitude"])
    zcta_cent = build_zcta_centroids(
        str(data_root / "CenPop2020_Mean_TR.txt"), tract_zcta
    )
    tract_ids = demand["geoid"].astype(str).str.zfill(11).tolist()
    tract_pop = demand["population"].to_numpy(float)
    zctas_r, M = population_rollup_matrix(tract_ids, tract_pop, tract_zcta)
    ridx = {z: i for i, z in enumerate(zctas_r)}
    col_take = [ridx.get(z, -1) for z in target]

    sigmas = draw_sigma(base_sigma, n_draws=args.draws, rng=rng)
    print(f"sigma draws: median {np.median(sigmas):.1f}{unit}  "
          f"90% band {np.percentile(sigmas, 5):.1f}-"
          f"{np.percentile(sigmas, 95):.1f}{unit}")

    access_draws = {}
    for name, layer, fname in [
        ("access_primary_care", "primary_care", "supply_primary_care.parquet"),
        ("access_safety_net", "safety_net", "supply_health_centers.parquet"),
    ]:
        placed = place_at_zcta_centroids(pd.read_parquet(SILVER / fname), zcta_cent)

        if drivetime:
            # The same cached matrix run_supply used. Resampling the catchment
            # over straight-line distance while the point estimate came from
            # road routing would make the interval describe a model the index
            # does not use — the point estimate and its uncertainty have to be
            # answers about the same thing.
            clean = placed.dropna(subset=["longitude", "latitude", "capacity"])
            clean = clean[clean["capacity"] > 0]
            Dm = load_cached(
                layer,
                demand[["longitude", "latitude"]].to_numpy(float),
                clean[["longitude", "latitude"]].to_numpy(float),
            )
            if Dm is None:
                print(f"no cached drive-time matrix for '{layer}'; "
                      f"run `make drivetime` or pass --travel haversine")
                return 3
            placed = clean
            print(f"{name}: drive-time matrix, {Dm.nnz:,} routed pairs")
        else:
            print(f"computing {name} distance matrix (cutoff {args.cutoff:.0f}km)...")
            Dm = distance_matrix(
                demand[["longitude", "latitude"]].to_numpy(float),
                placed[["longitude", "latitude"]].to_numpy(float),
                cutoff_km=args.cutoff,
            )

        a = draw_access(Dm, tract_pop, placed["capacity"].to_numpy(float), M, sigmas)
        aligned = np.full((args.draws, len(target)), np.nan)
        for j, ci in enumerate(col_take):
            if ci >= 0:
                aligned[:, j] = a[:, ci]
        access_draws[name] = aligned
        print(f"  {name}: median across draws {np.nanmedian(aligned) * 1e5:.1f} per 100k")

    # ---- composite ---------------------------------------------------------
    places = pd.read_parquet(GOLD / "zcta_places.parquet").set_index("geo_id")
    barriers = pd.read_parquet(GOLD / "zcta_barriers.parquet").set_index("geo_id")
    supply_pt = pd.read_parquet(GOLD / "zcta_supply.parquet").set_index("geo_id")

    ind = pd.DataFrame(index=pd.Index(target, name="geo_id"))
    ind["asmr_per_100k"] = np.nanmean(asmr_df.to_numpy(), axis=0)
    ind["access_primary_care"] = supply_pt["access_primary_care"].reindex(target).to_numpy()
    ind["access_safety_net"] = supply_pt["access_safety_net"].reindex(target).to_numpy()
    ind["uninsured_pct"] = barriers["uninsured_pct"].reindex(target).to_numpy()
    ind["no_vehicle_pct"] = barriers["no_vehicle_pct"].reindex(target).to_numpy()
    ind["copd_pct"] = places["copd_pct"].reindex(target).to_numpy()
    ind["diabetes_pct"] = places["diabetes_pct"].reindex(target).to_numpy()

    # supply is higher-is-better, so negate before ranking (sign_align does this
    # in the deterministic path; here we do it to the draws too)
    for k in access_draws:
        access_draws[k] = -access_draws[k]
    ind["access_primary_care"] = -ind["access_primary_care"]
    ind["access_safety_net"] = -ind["access_safety_net"]

    # ---- prevalence draws --------------------------------------------------
    # PLACES is modelled, not measured, and the release publishes the model's
    # own 95% interval. Holding the point estimate fixed treated a small-area
    # model output as if it were an observation, and did so hardest in small
    # areas, where the model is least sure and the interval was already
    # narrowest. Requires a places table built with with_ci=True.
    places_draws = {}
    for col in ("copd_pct", "diabetes_pct"):
        se_col = f"{col}_se"
        if se_col not in places.columns:
            print(f"  {col}: no published standard error in the gold table; "
                  f"held fixed (rerun `make places` to propagate it)")
            continue
        se = places[se_col].reindex(target).to_numpy(float)
        places_draws[col] = draw_prevalence(
            ind[col].to_numpy(float), se, n_draws=args.draws, rng=rng)
        print(f"  {col}: median published SE "
              f"{np.nanmedian(se):.2f} percentage points")

    # ---- barrier draws -----------------------------------------------------
    # ACS is a survey. Uninsured share and no-vehicle share were carried as if
    # counted, which understated the intervals most in small areas — the same
    # places the rural finding lives in, so the finding was being tested
    # against a narrower band than the evidence supports.
    barrier_draws = {}
    for col in ("uninsured_pct", "no_vehicle_pct"):
        se_col = f"{col}_se"
        if se_col not in barriers.columns:
            print(f"  {col}: no margin in the gold table; held fixed "
                  f"(rerun `make barriers` to propagate it)")
            continue
        se = barriers[se_col].reindex(target).to_numpy(float)
        barrier_draws[col] = draw_prevalence(
            ind[col].to_numpy(float), se, n_draws=args.draws, rng=rng)
        print(f"  {col}: median standard error "
              f"{np.nanmedian(se):.2f} percentage points")

    draws = {"asmr_per_100k": asmr_df.to_numpy(), **access_draws,
             **places_draws, **barrier_draws}
    weights = {c: 1 / len(ind.columns) for c in ind.columns}

    print("recomputing the composite per draw...")
    res = monte_carlo_ranks(ind, draws, weights, rng=rng)
    res = res.merge(comp[["population", "low_reliability", "rank_equal"]].reset_index(),
                    on="geo_id", how="left")

    # The composite and the simulation must agree on which ZCTAs are scorable.
    # They did not once: both aggregate with the same rule but each had its own
    # copy of it, and two zero-population ZCTAs the composite refused to score
    # came out of the simulation ranked 4th worst in California. They share one
    # implementation now (lib.composite.complement_geometric_score), and this
    # asserts the property that implementation exists to guarantee.
    scored = set(comp.index[comp["score_equal"].notna()].astype(str))
    ranked = set(res.loc[res["rank_median"].notna(), "geo_id"].astype(str))
    if scored != ranked:
        raise ValueError(
            "composite-scored and Monte-Carlo-ranked ZCTAs disagree: "
            f"scored not ranked {sorted(scored - ranked)[:10]}, "
            f"ranked not scored {sorted(ranked - scored)[:10]}"
        )
    print(f"scored universe agrees between composite and simulation: {len(ranked)} ZCTAs")

    res = validate(res, zcta_uncertainty, layer="gold", source="zcta_uncertainty")
    res.to_parquet(GOLD / "zcta_composite_uncertainty_full.parquet", index=False)
    print(f"\nwrote {GOLD / 'zcta_composite_uncertainty_full.parquet'}")

    rel = res[~res["low_reliability"] & res["rank_median"].notna()].copy()
    print(f"\ninterval width by population quartile ({len(rel)} reliable ZCTAs):")
    rel["popq"] = pd.qcut(rel["population"], 4,
                          labels=["smallest", "small", "large", "largest"])
    print(rel.groupby("popq", observed=True)["rank_width"]
             .agg(["mean", "median", "size"]).to_string(float_format=lambda v: f"{v:.0f}"))

    print("\nRELIABLY worst-decile (prob >= 0.80):")
    solid = rel[rel["prob_worst_decile"] >= 0.80]
    print(solid.nlargest(12, "prob_worst_decile")[
        ["geo_id", "rank_median", "rank_p05", "rank_p95",
         "prob_worst_decile", "population"]
    ].to_string(index=False, float_format=lambda v: f"{v:.2f}"))
    print(f"  total: {len(solid)}")

    n_worst = max(1, int(round(len(res) * 0.10)))
    shaky = rel[(rel["rank_equal"] <= n_worst) & (rel["prob_worst_decile"] < 0.50)]
    print(f"\npoint-estimate worst-decile that the interval will NOT support: {len(shaky)}")
    if len(shaky):
        print(shaky.nsmallest(10, "rank_equal")[
            ["geo_id", "rank_equal", "rank_median", "rank_p05", "rank_p95",
             "prob_worst_decile", "population"]
        ].to_string(index=False, float_format=lambda v: f"{v:.2f}"))

    print("\nrural/small-population finding under full uncertainty:")
    for label, grp in [("population < 6k", rel[rel["population"] < 6_000]),
                       ("population >= 6k", rel[rel["population"] >= 6_000])]:
        if len(grp):
            print(f"  {label:18s} n={len(grp):4d}  reliably worst-decile: "
                  f"{(grp['prob_worst_decile'] >= 0.80).sum():3d}"
                  f"  ({(grp['prob_worst_decile'] >= 0.80).mean():.1%})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
