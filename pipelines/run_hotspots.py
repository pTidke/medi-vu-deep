"""
Test the composite index for spatial clustering.

    python pipelines/run_hotspots.py [--k 8] [--alpha 0.05]

Writes data/gold/zcta_hotspots.parquet with a Gi* z-score, an FDR-adjusted
p-value and a hot/cold/none label per ZCTA.

WHAT THIS SETTLES
The map shows an apparent band of badly-served areas across the San Bernardino
desert and another through central Los Angeles. Until now those were patterns a
reader noticed. Gi* tests whether they survive the null hypothesis that the same
scores were shuffled across the state at random, and the FDR correction stops
1,389 simultaneous tests from manufacturing roughly 70 significant results out
of noise.

A NOTE ON WHICH AREAS ARE INCLUDED
Low-reliability areas (small populations, thin death counts) are kept in the
test rather than filtered out. Removing them would punch holes in the spatial
structure the statistic depends on, and a hole is not a cold spot. Their noisier
scores can in principle create a spurious cluster, so the runner reports how many
significant areas carry the flag — if that share were far above the base rate,
the result would be suspect.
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

from lib.contracts import zcta_hotspots
from lib.validate import validate

GOLD = ROOT / "data" / "gold"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=8, help="nearest neighbours")
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--value", default="score_equal",
                    help="column to test for clustering")
    ap.add_argument("--skip-sweep", action="store_true")
    args = ap.parse_args()

    # This writes a published gold table, so a contract violation halts the
    # run rather than being logged and shipped. Override for exploration.
    os.environ.setdefault("MEDIVU_VALIDATE", "strict")
    data_root = Path(os.environ.get("MEDIVU_DATA",
                                    Path.home() / "Downloads" / "datasets"))

    from lib.hotspots import consensus_hotspots, hotspots, DEFAULT_KS, HOT, COLD, NONE
    from lib.spatial import build_tract_zcta, build_zcta_centroids

    comp = pd.read_parquet(GOLD / "zcta_composite.parquet")
    tract_zcta = build_tract_zcta(
        str(data_root / "tl_2025_us_zcta520/tl_2025_us_zcta520.shp"),
        str(data_root / "CenPop2020_Mean_TR.txt"),
    )
    cent = build_zcta_centroids(
        str(data_root / "CenPop2020_Mean_TR.txt"), tract_zcta
    ).rename(columns={"zcta": "geo_id"})

    df = comp.merge(cent[["geo_id", "longitude", "latitude"]],
                    on="geo_id", how="left")
    usable = df[args.value].notna() & df["longitude"].notna()
    print(f"testing {int(usable.sum()):,} of {len(df):,} ZCTAs "
          f"on {args.value}, k={args.k}, alpha={args.alpha}")

    res = consensus_hotspots(df, value_col=args.value, ks=DEFAULT_KS,
                             alpha=args.alpha)
    out = res.merge(comp[["geo_id", "population", "low_reliability",
                          "rank_equal"]], on="geo_id", how="left")

    GOLD.mkdir(parents=True, exist_ok=True)
    out = validate(out, zcta_hotspots, layer="gold", source="zcta_hotspots")
    out.to_parquet(GOLD / "zcta_hotspots.parquet", index=False)
    print(f"wrote {GOLD / 'zcta_hotspots.parquet'}")

    hot = out[out["consensus"] == HOT]
    cold = out[out["consensus"] == COLD]
    single_hot = int((out["cluster"] == HOT).sum())
    single_cold = int((out["cluster"] == COLD).sum())

    print(f"\nat k={args.k} alone:  {single_hot:,} hot, {single_cold:,} cold")
    print(f"unanimous across k={list(DEFAULT_KS)}:")
    print(f"  {len(hot):,} hot, {len(cold):,} cold, "
          f"{int((out['consensus'] == NONE).sum()):,} not significant")
    print(f"  (~{int(len(out) * args.alpha):,} areas would look significant at "
          f"alpha={args.alpha} from noise alone, before correction)")

    if len(out):
        base = out["low_reliability"].mean()
        n_flag = int(hot["low_reliability"].sum()) if len(hot) else 0
        share = hot["low_reliability"].mean() if len(hot) else 0.0
        expected = len(hot) * base
        print(f"\nlow-reliability share: {base:.1%} of all areas, "
              f"{share:.1%} of hot spots ({n_flag} of {len(hot)}, "
              f"~{expected:.1f} expected)")
        # A ratio alone is misleading at these counts: 3 of 86 against 1.5
        # expected doubles the rate while being a difference of one and a half
        # areas. Require the excess to be large enough to mean anything.
        if share > base * 2 and (n_flag - expected) >= 5:
            print("  NOTE: hot spots are disproportionately small-population "
                  "areas; treat the cluster as provisional")

    # Prefixes are a rough proxy for region and make the clusters legible
    # without needing place names in the pipeline.
    if len(hot):
        print("\nhot-spot ZCTAs by 3-digit prefix (top 8):")
        pref = hot["geo_id"].str[:3].value_counts().head(8)
        for p, n in pref.items():
            print(f"  {p}xx  {n:>4}")
        print("\nmost extreme hot spots:")
        print(hot.nlargest(10, "gi_star")[
            ["geo_id", "gi_star", "p_adjusted", "rank_equal", "population"]
        ].to_string(index=False, float_format=lambda v: f"{v:.3f}"))

    # How much the answer depends on the neighbourhood size, stated rather than
    # hidden. The consensus column exists precisely because this varies.
    if not args.skip_sweep:
        print("\nhow many neighbourhood sizes called each area hot:")
        for n in range(len(DEFAULT_KS), -1, -1):
            c = int((out["n_hot"] == n).sum())
            if c:
                tag = "  <- consensus hot" if n == len(DEFAULT_KS) else ""
                print(f"  {n}/{len(DEFAULT_KS)}: {c:>5,}{tag}")

    # Two independent routes to "this place has a problem": an area's own rank
    # interval, and whether its neighbourhood is collectively extreme. Where
    # they disagree is the interesting part, not a failure — a moderately
    # ranked town inside a badly served region is exactly what a rank map
    # cannot see and a cluster test can.
    unc_path = GOLD / "zcta_composite_uncertainty_full.parquet"
    if unc_path.exists() and len(hot):
        unc = pd.read_parquet(unc_path)[["geo_id", "prob_worst_decile",
                                         "rank_median"]]
        j = out.merge(unc, on="geo_id", how="left")
        reliable = j["prob_worst_decile"] >= 0.80
        is_hot = j["consensus"] == HOT
        both = int((reliable & is_hot).sum())
        print(f"\ncompared with the Monte Carlo worst-decile areas:")
        print(f"  reliably worst-decile:      {int(reliable.sum()):>4}")
        print(f"  consensus hot spots:        {int(is_hot.sum()):>4}")
        print(f"  both:                       {both:>4}")
        only_hot = j[is_hot & ~reliable].nlargest(5, "gi_star")
        if len(only_hot):
            print("\n  clustered but not individually extreme "
                  "(a rank map would miss these):")
            print(only_hot[["geo_id", "gi_star", "rank_median", "population"]]
                  .to_string(index=False, float_format=lambda v: f"{v:.1f}"))

    print("\nGi* tests against complete spatial randomness, and almost every")
    print("geographic variable is spatially autocorrelated, so 'is there any")
    print("clustering' was near-certain to be yes. What the test establishes is")
    print("WHERE the clusters are and how intense, not that they exist.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
