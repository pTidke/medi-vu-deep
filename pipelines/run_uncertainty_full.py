"""
Monte Carlo rank intervals propagating BOTH mortality and catchment uncertainty.

    python pipelines/run_uncertainty_full.py [--draws 500]

Supersedes run_uncertainty.py, which held the supply layer fixed.

WHY THIS EXISTS
Once supply entered the composite, the top ranks became almost entirely remote
rural ZCTAs, and that ordering is driven by the accessibility indicators. Those
depend on a catchment sigma that is a judgment call: the sensitivity sweep showed
ZCTA rank agreement of 0.98 at 12.5km and 0.94 at 15km against a 10km reference,
falling to 0.85 at 20km. Holding sigma fixed would treat the least certain input
as exact, directly underneath the headline result.

WHAT IS PROPAGATED NOW
  1. Poisson sampling variation in death counts
  2. Suppression-interval uncertainty in imputed death cells
  3. CATCHMENT SIZE, lognormal around the base sigma (new)
  4. Weight-scheme uncertainty, Dirichlet around the base scheme

STILL NOT PROPAGATED (so intervals remain a lower bound)
  ACS margins of error, PLACES model confidence intervals, ZIP-to-tract
  allocation uncertainty, and the systematic error from using straight-line
  distance as a proxy for travel time. That last one is not random and cannot be
  fixed by resampling: only drive-time routing addresses it.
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
    ap.add_argument("--sigma", type=float, default=15.0)
    ap.add_argument("--cutoff", type=float, default=120.0,
                    help="distance matrix cutoff; must cover the widest sigma draw")
    args = ap.parse_args()

    _load_dotenv()
    os.environ.setdefault("MEDIVU_VALIDATE", "lazy")
    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))
    rng = np.random.default_rng(args.seed)

    from lib.accessibility import distance_matrix
    from lib.geography import load_tract_centroids
    from lib.mortality import COMBINE_MAP
    from lib.spatial import build_tract_zcta, build_zcta_centroids
    from lib.uncertainty import (
        build_zcta_band_table, pivot_bands, draw_asmr,
        draw_sigma, draw_access, population_rollup_matrix, monte_carlo_ranks,
    )
    from pipelines.ingest.load_acs import load_population_by_age
    from pipelines.ingest.load_supply import place_at_zcta_centroids

    comp = pd.read_parquet(GOLD / "zcta_composite.parquet").set_index("geo_id")
    target = list(comp.index)
    print(f"target ZCTAs: {len(target):,}")

    # ---- mortality draws ---------------------------------------------------
    pop_bands = load_population_by_age("tract")
    pop_bands["band"] = pop_bands["band"].replace(COMBINE_MAP)
    pop_bands = pop_bands.groupby(["geo_id", "band"], as_index=False)["population"].sum()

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
    ids, D_, S_, P_ = pivot_bands(bt)
    keep = [i for i, g in enumerate(ids) if g in set(target)]
    ids = [ids[i] for i in keep]
    print(f"drawing {args.draws} mortality realisations...")
    asmr = draw_asmr(D_[keep], S_[keep], P_[keep], n_draws=args.draws, rng=rng)
    asmr_df = pd.DataFrame(asmr, columns=ids).reindex(columns=target)

    # ---- supply draws ------------------------------------------------------
    demand = load_tract_centroids(str(data_root / "CenPop2020_Mean_TR.txt"))
    zcta_cent = build_zcta_centroids(
        str(data_root / "CenPop2020_Mean_TR.txt"), tract_zcta
    )
    tract_ids = demand["geoid"].astype(str).str.zfill(11).tolist()
    tract_pop = demand["population"].to_numpy(float)
    zctas_r, M = population_rollup_matrix(tract_ids, tract_pop, tract_zcta)
    ridx = {z: i for i, z in enumerate(zctas_r)}
    col_take = [ridx.get(z, -1) for z in target]

    sigmas = draw_sigma(args.sigma, n_draws=args.draws, rng=rng)
    print(f"sigma draws: median {np.median(sigmas):.1f}km  "
          f"90% band {np.percentile(sigmas, 5):.1f}-{np.percentile(sigmas, 95):.1f}km")

    access_draws = {}
    for name, fname in [("access_primary_care", "supply_primary_care.parquet"),
                        ("access_safety_net", "supply_health_centers.parquet")]:
        placed = place_at_zcta_centroids(pd.read_parquet(SILVER / fname), zcta_cent)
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

    draws = {"asmr_per_100k": asmr_df.to_numpy(), **access_draws}
    weights = {c: 1 / len(ind.columns) for c in ind.columns}

    print("recomputing the composite per draw...")
    res = monte_carlo_ranks(ind, draws, weights, rng=rng)
    res = res.merge(comp[["population", "low_reliability", "rank_equal"]].reset_index(),
                    on="geo_id", how="left")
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
