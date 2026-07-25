"""
Compute spatial accessibility to primary care and safety-net sites.

    python pipelines/run_supply.py [--sigma 15] [--cutoff 60]

Demand points are tract population-weighted centroids (9,129 of them). Supply is
placed at ZCTA population-weighted centroids because neither source carries
coordinates. Access is computed per tract, then rolled up to ZCTA weighted by
tract population.

Writes data/gold/zcta_supply.parquet with:
    access_primary_care   providers per person, distance-weighted
    access_safety_net     FQHC sites per person, distance-weighted

BOTH ARE HIGHER-IS-BETTER. They are the first indicators in this project whose
sign must be flipped before entering the composite.

ON THE CATCHMENT PARAMETERS
sigma controls how fast access decays with distance; cutoff is where it stops
counting entirely. Defaults are sigma=15km, cutoff=60km (4 sigma, where the
Gaussian weight is ~3e-4). These are judgment calls, not derived quantities, so
the runner reports a sensitivity sweep across several sigma values. If the ZCTA
ranking barely moves across that sweep, the parameter choice is not driving the
result, which is the same defence used for the composite weight schemes.

A tract with zero access is a real finding, not a gap: it means no primary care
within the cutoff. But zeros tie in the percentile ranking, so the count of them
is reported and matters for interpretation.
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sigma", type=float, default=15.0, help="decay sigma, km")
    ap.add_argument("--cutoff", type=float, default=60.0, help="catchment cutoff, km")
    ap.add_argument("--skip-sweep", action="store_true")
    args = ap.parse_args()

    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))

    from lib.accessibility import accessibility_frame, rollup_access_to_zcta
    from lib.geography import load_tract_centroids
    from lib.spatial import build_tract_zcta, build_zcta_centroids
    from pipelines.ingest.load_supply import place_at_zcta_centroids

    # ---- demand: tract population-weighted centroids -----------------------
    demand = load_tract_centroids(str(data_root / "CenPop2020_Mean_TR.txt"))
    demand = demand.rename(columns={"geoid": "geoid"})
    print(f"demand points (tracts): {len(demand):,}  "
          f"population {int(demand['population'].sum()):,}")

    tract_zcta = build_tract_zcta(
        str(data_root / "tl_2025_us_zcta520/tl_2025_us_zcta520.shp"),
        str(data_root / "CenPop2020_Mean_TR.txt"),
    )
    zcta_cent = build_zcta_centroids(
        str(data_root / "CenPop2020_Mean_TR.txt"), tract_zcta
    )
    print(f"ZCTA centroids: {len(zcta_cent):,}")

    # ---- supply ------------------------------------------------------------
    sources = {
        "primary_care": SILVER / "supply_primary_care.parquet",
        "safety_net": SILVER / "supply_health_centers.parquet",
    }
    supply = {}
    for name, path in sources.items():
        if not path.exists():
            print(f"missing {path}; run pipelines/run_supply_extract.py first")
            return 2
        raw = pd.read_parquet(path)
        placed = place_at_zcta_centroids(raw, zcta_cent)
        supply[name] = placed
        print(f"{name:14s} ZIPs {len(placed):>5,}  "
              f"capacity {int(placed['capacity'].sum()):>7,}")

    # ---- accessibility -----------------------------------------------------
    out = pd.DataFrame({"geo_id": sorted(tract_zcta["zcta"].unique())})
    tract_pop = demand[["geoid", "population"]]

    for name, s in supply.items():
        acc = accessibility_frame(
            demand, s, sigma_km=args.sigma, cutoff_km=args.cutoff
        )
        zero = int((acc["access"] == 0).sum())
        print(f"\n{name}: {zero:,} of {len(acc):,} tracts have zero access "
              f"within {args.cutoff:.0f}km")

        z = rollup_access_to_zcta(acc, tract_pop, tract_zcta)
        out = out.merge(z.rename(columns={"access": f"access_{name}"}),
                        on="geo_id", how="left")

        col = out[f"access_{name}"]
        # per 100k people is the readable unit for a capacity-per-person ratio
        print(f"  ZCTA access per 100k: median {col.median()*1e5:.1f}  "
              f"p10 {col.quantile(0.10)*1e5:.1f}  p90 {col.quantile(0.90)*1e5:.1f}")
        print(f"  ZCTAs with zero access: {int((col == 0).sum()):,}")

    GOLD.mkdir(parents=True, exist_ok=True)
    out_path = GOLD / "zcta_supply.parquet"
    out.to_parquet(out_path, index=False)
    print(f"\nwrote {out_path}  ({len(out):,} ZCTAs)")

    # ---- sensitivity to the catchment parameter ----------------------------
    # The same defence used for the weight schemes: if the ranking is stable
    # across plausible sigma values, the parameter is not driving the result.
    if not args.skip_sweep:
        from scipy.stats import spearmanr
        print("\nsensitivity: ZCTA rank agreement across catchment sigma")
        base = None
        for sigma in [10.0, 12.5, 15.0, 20.0]:
            acc = accessibility_frame(demand, supply["primary_care"],
                                      sigma_km=sigma, cutoff_km=sigma * 4)
            z = rollup_access_to_zcta(acc, tract_pop, tract_zcta)
            r = z.set_index("geo_id")["access"].rank(ascending=False)
            if base is None:
                base = r
                print(f"  sigma={sigma:>5.1f}km  (reference)")
            else:
                joined = pd.concat([base, r], axis=1).dropna()
                rho, _ = spearmanr(joined.iloc[:, 0], joined.iloc[:, 1])
                print(f"  sigma={sigma:>5.1f}km  rho vs 7.5km = {rho:+.3f}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
