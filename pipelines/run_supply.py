"""
Compute spatial accessibility to primary care and safety-net sites.

    python pipelines/run_supply.py                      # drive time, 25.5 min
    python pipelines/run_supply.py --travel haversine   # straight line, 15 km

Demand points are tract population-weighted centroids (9,129 of them). Supply is
placed at ZCTA population-weighted centroids because neither source carries
coordinates. Access is computed per tract, then rolled up to ZCTA weighted by
tract population.

Writes data/gold/zcta_supply.parquet with:
    access_primary_care   providers per person, distance-weighted
    access_safety_net     FQHC sites per person, distance-weighted

BOTH ARE HIGHER-IS-BETTER. They are the first indicators in this project whose
sign must be flipped before entering the composite.

ON THE TRAVEL MODEL
Two are available and the output does not look different, so the run states
which one produced it and the choice is recorded in the sensitivity JSON the
site reads.

  drivetime (default)  OSRM over the road network, in MINUTES. Needs a cached
                       matrix from run_drivetime.py; if one is missing the run
                       stops rather than quietly falling back, because a supply
                       layer that is drive time in some runs and straight line
                       in others is worse than one that fails.
  haversine            Straight line, in KILOMETRES. The original model, kept
                       runnable so the two can be compared.

ON THE CATCHMENT PARAMETER
sigma controls how fast access decays with travel cost, and it carries the unit
of whichever model is in use: 25.5 minutes or 15 km. Neither is derived from the
other — 15km is about 10 minutes on a rural highway and about 37 in city
traffic, which is the whole reason the straight-line model was worth replacing.
Both are judgment calls, so the runner reports a sensitivity sweep in
multiples of the base. If the ZCTA ranking barely moves across that sweep, the
parameter is not driving the result, which is the same defence used for the
composite weight schemes.

A tract with zero access is a real finding, not a gap: it means no primary care
within the cutoff. But zeros tie in the percentile ranking, so the count of them
is reported and matters for interpretation.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib.contracts import zcta_supply
from lib.validate import validate

SILVER = ROOT / "data" / "silver"
GOLD = ROOT / "data" / "gold"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--travel", choices=["drivetime", "haversine"],
                    default="drivetime",
                    help="travel cost the decay runs over (default: drivetime)")
    ap.add_argument("--sigma", type=float, default=None,
                    help="decay sigma; minutes for drivetime, km for haversine. "
                         "Defaults to 25.5 minutes / 15 km.")
    ap.add_argument("--cutoff", type=float, default=60.0, help="catchment cutoff, km")
    ap.add_argument("--skip-sweep", action="store_true")
    args = ap.parse_args()

    from lib.accessibility import SIGMA_KM, SIGMA_MINUTES
    drivetime = args.travel == "drivetime"
    # The sigma default follows the unit, because a 15 that meant kilometres
    # yesterday and minutes today is the exact silent unit error this whole
    # change exists to prevent.
    sigma = args.sigma if args.sigma is not None else (
        SIGMA_MINUTES if drivetime else SIGMA_KM)
    unit = "min" if drivetime else "km"
    print(f"travel model: {args.travel}  (sigma {sigma:g} {unit})")

    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))

    from lib.accessibility import (
        accessibility_frame, accessibility_from_travel, rollup_access_to_zcta,
    )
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

    travel_by_layer = {}
    for name, s in supply.items():
        if drivetime:
            # No silent fallback to haversine. A supply layer that is drive-time
            # in some runs and straight-line in others, with nothing in the
            # output saying which, is worse than a run that stops.
            from pipelines.run_drivetime import load_cached
            d_clean = demand.dropna(subset=["longitude", "latitude"])
            s_clean = s.dropna(subset=["longitude", "latitude", "capacity"])
            s_clean = s_clean[s_clean["capacity"] > 0]
            travel = load_cached(
                name,
                d_clean[["longitude", "latitude"]].to_numpy(float),
                s_clean[["longitude", "latitude"]].to_numpy(float),
            )
            if travel is None:
                print(f"\nno cached drive-time matrix for '{name}'.\n"
                      f"  build it:   make osrm-serve && make drivetime\n"
                      f"  or opt out: make supply TRAVEL=haversine")
                return 3
            travel_by_layer[name] = travel
            acc = accessibility_from_travel(demand, s, travel, sigma=sigma)

            # Origins that could not be put on the road network get NaN, not
            # zero. An empty matrix row is ambiguous — it means either "no
            # facility within reach" (genuinely zero access) or "we never
            # measured this one" — and only the manifest knows which.
            off = json.loads(
                (SILVER / f"drivetime_{name}.json").read_text()
            ).get("snap", {}).get("unroutable_origins", [])
            if off:
                acc.loc[acc.index[off], "access"] = float("nan")
                lost = int(d_clean.iloc[off]["population"].sum())
                print(f"\n{name}: {len(off)} tract origins are off the road "
                      f"network ({lost:,} residents); left unmeasured rather "
                      f"than routed from where they are not")

            reach = f"{travel.data.max():.0f} min at the furthest routed pair"
        else:
            acc = accessibility_frame(
                demand, s, sigma_km=sigma, cutoff_km=args.cutoff
            )
            reach = f"within {args.cutoff:.0f}km"

        zero = int((acc["access"] == 0).sum())
        print(f"\n{name}: {zero:,} of {len(acc):,} tracts have zero access "
              f"({reach})")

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
    out = validate(out, zcta_supply, layer="gold", source="zcta_supply")
    out.to_parquet(out_path, index=False)
    print(f"\nwrote {out_path}  ({len(out):,} ZCTAs)")

    # ---- sensitivity to the catchment parameter ----------------------------
    # The same defence used for the weight schemes: if the ranking is stable
    # across plausible sigma values, the parameter is not driving the result.
    if not args.skip_sweep:
        from scipy.stats import spearmanr
        # Multipliers, not absolute values, so the sweep means the same thing in
        # both units: a catchment two thirds as wide is two thirds as wide
        # whether it is measured in kilometres or minutes. Under haversine these
        # reproduce the original 10 / 12.5 / 15 / 20 km sweep exactly.
        MULTIPLIERS = [1.0, 1.25, 1.5, 2.0]
        ref_sigma = (SIGMA_KM if not drivetime else SIGMA_MINUTES) * (2 / 3)
        print(f"\nsensitivity: ZCTA rank agreement across catchment sigma ({unit})")
        base = None
        rows = []
        for mult in MULTIPLIERS:
            sweep_sigma = ref_sigma * mult
            if drivetime:
                acc = accessibility_from_travel(
                    demand, supply["primary_care"],
                    travel_by_layer["primary_care"], sigma=sweep_sigma)
            else:
                acc = accessibility_frame(demand, supply["primary_care"],
                                          sigma_km=sweep_sigma,
                                          cutoff_km=sweep_sigma * 4)
            z = rollup_access_to_zcta(acc, tract_pop, tract_zcta)
            r = z.set_index("geo_id")["access"].rank(ascending=False)
            if base is None:
                base = r
                rows.append({"sigma": round(sweep_sigma, 2), "spearman": None,
                             "n": int(r.notna().sum()), "reference": True})
                print(f"  sigma={sweep_sigma:>5.1f}{unit}  (reference)")
            else:
                joined = pd.concat([base, r], axis=1).dropna()
                rho, _ = spearmanr(joined.iloc[:, 0], joined.iloc[:, 1])
                rows.append({"sigma": round(sweep_sigma, 2),
                             "spearman": round(float(rho), 4),
                             "n": int(len(joined)), "reference": False})
                # The label used to read "vs 7.5km" while the reference was the
                # first entry of the sweep. It is derived now, so the two cannot
                # disagree again.
                print(f"  sigma={sweep_sigma:>5.1f}{unit}  "
                      f"rho vs {ref_sigma:.1f}{unit} = {rho:+.3f}")

        # The methodology page quotes this. It was computed on every run and
        # then printed and discarded, so the page had nothing to render and the
        # exporter's reader for it never fired.
        SILVER.mkdir(parents=True, exist_ok=True)
        sweep_path = SILVER / "supply_sensitivity.json"
        sweep_path.write_text(json.dumps({
            "travel_model": args.travel,
            "unit": "minutes" if drivetime else "kilometres",
            "reference_sigma": round(ref_sigma, 2),
            "base_sigma": round(sigma, 2),
            "decay": "gaussian",
            "measure": "access_primary_care",
            "rows": rows,
        }, indent=2))
        print(f"wrote {sweep_path.relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
