"""
Run the Monte Carlo and produce rank intervals for the composite.

    python pipelines/run_uncertainty.py [--draws 1000]

Writes data/gold/zcta_composite_uncertainty.parquet and reports:
  - which ZCTAs are RELIABLY in the worst decile (high probability across draws)
  - which merely have a high point estimate but a rank interval too wide to claim
  - whether the rural finding survives once uncertainty is propagated

That last one is the point. The rural result rests on ZCTAs of 1,000-5,500
people, and until now there was no way to tell a genuinely underserved small
community from small-denominator noise.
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
    ap.add_argument("--draws", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    _load_dotenv()
    os.environ.setdefault("MEDIVU_VALIDATE", "lazy")
    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))

    from lib.uncertainty import build_zcta_band_table, pivot_bands, draw_asmr, monte_carlo_ranks
    from lib.mortality import COMBINE_MAP
    from lib.spatial import build_tract_zcta
    from pipelines.ingest.load_acs import load_population_by_age

    rng = np.random.default_rng(args.seed)

    print("rebuilding ZCTA x band table with suppression counts...")
    pop = load_population_by_age("tract")
    pop["band"] = pop["band"].replace(COMBINE_MAP)
    pop = pop.groupby(["geo_id", "band"], as_index=False)["population"].sum()

    zip_tract = pd.read_excel(data_root / "ZIP-TRACT_032026.xlsx")
    zip_tract = zip_tract.rename(columns={c: c.lower() for c in zip_tract.columns})
    tract_zcta = build_tract_zcta(
        str(data_root / "tl_2025_us_zcta520/tl_2025_us_zcta520.shp"),
        str(data_root / "CenPop2020_Mean_TR.txt"),
    )
    deaths_path = data_root / "death-profiles-by-zip-code-jjohw8ja/2019-2024-final-deaths-by-year-by-zip-code.csv"

    band_table = build_zcta_band_table(str(deaths_path), zip_tract, pop, tract_zcta)
    geo_ids, D, S, P = pivot_bands(band_table)
    sup_share = S.sum() * 5 / max(D.sum(), 1)
    print(f"  {len(geo_ids)} ZCTAs; ~{sup_share:.1%} of pooled deaths come from imputed cells")

    # restrict to the ZCTAs the composite actually scored
    comp = pd.read_parquet(GOLD / "zcta_composite.parquet").set_index("geo_id")
    places = pd.read_parquet(GOLD / "zcta_places.parquet").set_index("geo_id")
    barriers = pd.read_parquet(GOLD / "zcta_barriers.parquet").set_index("geo_id")

    keep = [i for i, g in enumerate(geo_ids) if g in comp.index]
    ids = [geo_ids[i] for i in keep]
    D, S, P = D[keep], S[keep], P[keep]

    print(f"drawing {args.draws} ASMR realisations...")
    draws = draw_asmr(D, S, P, n_draws=args.draws, rng=rng)

    ind = pd.DataFrame(index=pd.Index(ids, name="geo_id"))
    ind["asmr_per_100k"] = draws.mean(axis=0)
    ind["uninsured_pct"] = barriers["uninsured_pct"].reindex(ids).to_numpy()
    ind["no_vehicle_pct"] = barriers["no_vehicle_pct"].reindex(ids).to_numpy()
    ind["copd_pct"] = places["copd_pct"].reindex(ids).to_numpy()
    ind["diabetes_pct"] = places["diabetes_pct"].reindex(ids).to_numpy()

    base_weights = {c: 1 / 5 for c in ind.columns}   # equal, matching the headline scheme

    print("recomputing the composite per draw...")
    res = monte_carlo_ranks(ind, draws, base_weights, rng=rng)
    res = res.merge(
        comp[["population", "low_reliability", "score_equal", "rank_equal"]].reset_index(),
        on="geo_id", how="left",
    )

    out_path = GOLD / "zcta_composite_uncertainty.parquet"
    res.to_parquet(out_path, index=False)
    print(f"\nwrote {out_path}")

    rel = res[~res["low_reliability"]].copy()
    n_worst = max(1, int(round(len(res) * 0.10)))

    print(f"\nrank interval width (90% band), by population quartile:")
    rel["popq"] = pd.qcut(rel["population"], 4,
                          labels=["smallest", "small", "large", "largest"])
    print(rel.groupby("popq", observed=True)["rank_width"]
             .agg(["mean", "median", "size"])
             .to_string(float_format=lambda v: f"{v:.0f}"))

    print(f"\nRELIABLY worst-decile (prob >= 0.80), reliable ZCTAs:")
    solid = rel[rel["prob_worst_decile"] >= 0.80].nlargest(12, "prob_worst_decile")
    print(solid[["geo_id", "rank_median", "rank_p05", "rank_p95",
                 "prob_worst_decile", "population"]]
          .to_string(index=False, float_format=lambda v: f"{v:.2f}"))
    print(f"  total reliably worst-decile: {(rel['prob_worst_decile'] >= 0.80).sum()}")

    print(f"\nHIGH POINT ESTIMATE BUT UNCERTAIN (point rank in worst decile,"
          f" prob < 0.50):")
    shaky = rel[(rel["rank_equal"] <= n_worst) & (rel["prob_worst_decile"] < 0.50)]
    if len(shaky):
        print(shaky.nsmallest(10, "rank_equal")[
            ["geo_id", "rank_equal", "rank_median", "rank_p05", "rank_p95",
             "prob_worst_decile", "population"]
        ].to_string(index=False, float_format=lambda v: f"{v:.2f}"))
    else:
        print("  none: every point-estimate worst-decile ZCTA holds up")
    print(f"  count: {len(shaky)}")

    # Does the rural finding survive? Compare small vs large populations among
    # ZCTAs that are reliably worst-decile.
    print("\ndoes the rural/small-population finding survive uncertainty?")
    small = rel[rel["population"] < 6_000]
    large = rel[rel["population"] >= 6_000]
    for label, grp in [("population < 6k", small), ("population >= 6k", large)]:
        if len(grp):
            print(f"  {label:18s} n={len(grp):4d}  "
                  f"reliably worst-decile: {(grp['prob_worst_decile'] >= 0.80).sum():3d}"
                  f"  ({(grp['prob_worst_decile'] >= 0.80).mean():.1%})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
