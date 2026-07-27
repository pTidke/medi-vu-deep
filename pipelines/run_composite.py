"""
Build the composite index from the gold indicator tables.

    python pipelines/run_composite.py

SCOPE
This composite spans all three layers: SUPPLY (spatial accessibility to primary
care and safety-net sites), NEED (age-standardized mortality, chronic disease
burden) and BARRIER (uninsured, no-vehicle). It is a healthcare access index.

The supply layer uses straight-line distance rather than drive time. No single
distance catchment is correct statewide: thirty minutes of travel is roughly
12km in Los Angeles traffic and 45km on a rural highway, so a fixed-distance
catchment encodes a different behavioural assumption in every region. Rank
agreement across catchment sigma is 0.98 at 12.5km and 0.94 at 15km against a
10km reference, falling to 0.85 at 20km, so the ranking is stable within a
plausible band but not parameter-independent. Drive-time routing is the fix and
changes the numbers without changing any of the architecture.

Indicator selection (and what is deliberately excluded):

  IN, need     asmr_per_100k     measured, age-standardized, externally validated
               diabetes_pct      \\
               chd_pct            > CDC PLACES modeled prevalence
               copd_pct          /
  IN, barrier  uninsured_pct     ACS, measured
               no_vehicle_pct    ACS, measured

  OUT  PLACES ACCESS2 (no insurance): duplicates ACS uninsured. ACS is measured,
       PLACES is modeled from BRFSS, so we keep the measured one. Including both
       would double-count insurance and silently inflate its effective weight.
  OUT  PLACES CHECKUP: modeled from the same survey, and it measures checkup
       UPTAKE (higher = better), which makes it an access proxy rather than a
       need indicator. Held out as a candidate validator instead.
  OUT  SVI and HRSA HPSA: held out as independent external validators. Feeding
       either into the index and then validating against it would be circular.

The three disease measures are expected to correlate heavily with each other.
That is fine and intentional: the correlation prune resolves it on the data
rather than by assertion, and reports what it dropped.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib.contracts import zcta_composite
from lib.validate import validate

GOLD = ROOT / "data" / "gold"

# Every indicator must be declared, or sign_align raises. All six are already
# oriented higher-is-worse, so nothing flips yet; the supply indicators added in
# Phase 4 (where higher = better access) will be the first False entries.
HIGHER_IS_WORSE = {
    # supply: capacity per person, so MORE is BETTER. These are the first
    # indicators in the project that have to be flipped.
    "access_primary_care": False,
    "access_safety_net": False,
    # need
    "asmr_per_100k": True,
    "diabetes_pct": True,
    "chd_pct": True,
    "copd_pct": True,
    # barrier
    "uninsured_pct": True,
    "no_vehicle_pct": True,
}

# Documented expert scheme. Argued, not asserted:
#   mortality carries the most weight because it is a measured OUTCOME rather
#   than a modeled risk factor, and it survived external cross-validation.
#   Chronic disease splits 0.30 across three modeled measures.
#   Uninsured outweighs no-vehicle because lack of coverage blocks care outright,
#   whereas transport is one of several ways to reach it.
# Renormalized over whatever survives the correlation prune.
# Balanced across the three layers: supply 0.35, need 0.35, barrier 0.30.
# Within each layer, measured indicators outweigh modelled ones.
#   access_primary_care carries most of supply because it is the direct measure
#     of the thing the index is named for; safety-net access is narrower.
#   asmr carries most of need because it is a measured outcome that survived
#     external cross-validation, while PLACES prevalence is model-based.
#   uninsured outweighs no-vehicle because lack of coverage blocks care
#     outright, whereas transport is one of several ways to reach it.
EXPERT_SCHEME = {
    "access_primary_care": 0.25,
    "access_safety_net": 0.10,
    "asmr_per_100k": 0.20,
    "diabetes_pct": 0.05,
    "chd_pct": 0.05,
    "copd_pct": 0.05,
    "uninsured_pct": 0.20,
    "no_vehicle_pct": 0.10,
}

# Survivor priority on a correlation collision: prefer measured over modeled,
# and prefer the indicator with the strongest external validation.
PRIORITY = ["asmr_per_100k", "access_primary_care", "uninsured_pct",
            "no_vehicle_pct", "access_safety_net",
            "copd_pct", "chd_pct", "diabetes_pct"]


def main() -> int:
    os.environ.setdefault("MEDIVU_VALIDATE", "strict")

    from lib.composite import build_composite

    mort = pd.read_parquet(GOLD / "zcta_mortality.parquet")
    places = pd.read_parquet(GOLD / "zcta_places.parquet")
    barriers = pd.read_parquet(GOLD / "zcta_barriers.parquet")

    supply = pd.read_parquet(GOLD / "zcta_supply.parquet")

    df = (mort[["geo_id", "asmr_per_100k", "low_reliability", "population"]]
          .merge(places[["geo_id", "diabetes_pct", "chd_pct", "copd_pct"]],
                 on="geo_id", how="left")
          .merge(barriers[["geo_id", "uninsured_pct", "no_vehicle_pct"]],
                 on="geo_id", how="left")
          .merge(supply[["geo_id", "access_primary_care", "access_safety_net"]],
                 on="geo_id", how="left"))

    print(f"assembled {len(df)} ZCTAs")
    for c in HIGHER_IS_WORSE:
        print(f"  {c:16s} nulls {df[c].isna().sum():4d}")

    indicators = df.set_index("geo_id")[list(HIGHER_IS_WORSE)]
    res = build_composite(
        indicators,
        higher_is_worse=HIGHER_IS_WORSE,
        expert_scheme=EXPERT_SCHEME,
        priority=PRIORITY,
    )

    print(f"\nkept after correlation prune (r>0.85): {res['kept']}")
    if res["dropped"]:
        for col, because, rho in res["dropped"]:
            print(f"  dropped {col} (rho={rho:.3f} with {because})")
    else:
        print("  nothing dropped")

    print("\nweights:")
    for scheme, w in res["weights"].items():
        parts = "  ".join(f"{c}={v:.3f}" for c, v in w.items())
        print(f"  {scheme:8s} {parts}")

    out = df.set_index("geo_id")[["population", "low_reliability"]].copy()
    for scheme in res["scores"].columns:
        out[f"score_{scheme}"] = res["scores"][scheme]
        out[f"rank_{scheme}"] = res["ranks"][scheme]
    out = out.reset_index()

    out_path = GOLD / "zcta_composite.parquet"
    out = validate(out, zcta_composite, layer="gold", source="zcta_composite")
    out.to_parquet(out_path, index=False)
    print(f"\nwrote {out_path}")

    # Agreement between schemes is the headline robustness check. If three very
    # different weightings rank ZCTAs the same way, the ranking is being driven
    # by the data rather than by our choice of weights.
    from scipy.stats import spearmanr
    print("\nrank agreement between weight schemes (Spearman):")
    cols = [c for c in out.columns if c.startswith("rank_")]
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            ok = out[[a, b]].dropna()
            rho, _ = spearmanr(ok[a], ok[b])
            print(f"  {a.replace('rank_',''):8s} vs {b.replace('rank_',''):8s} rho={rho:+.3f}")

    rel = out[~out["low_reliability"]].nlargest(10, "score_equal")
    print("\nmost underserved (equal weights, reliable ZCTAs only):")
    print(rel[["geo_id", "score_equal", "rank_equal", "population"]]
          .to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
