"""
Cross-validate the mortality surface against PLACES chronic-disease prevalence.

Independent corroboration: age-standardized mortality (CDPH deaths + ACS) and
modeled chronic-disease prevalence (CDC PLACES / BRFSS) come from different
agencies and different source data. If they agree on where burden concentrates,
that is evidence the mortality signal is real. We report Spearman (rank) rather
than Pearson because both surfaces have skewed tails.

Run: python pipelines/validate_mortality_places.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    os.environ.setdefault("MEDIVU_VALIDATE", "lazy")
    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))

    from pipelines.ingest.load_places import load_places

    mort = pd.read_parquet(ROOT / "data" / "gold" / "zcta_mortality.parquet")
    places = load_places(
        str(data_root / "PLACES__ZCTA_Data_(GIS_Friendly_Format),_2025_release_20260723.csv"),
        grain="zcta",
    )

    merged = mort.merge(places, on="geo_id", how="left")

    # coverage checks
    # unmatched = merged["diabetes_pct"].isna() & ~mort.set_index("geo_id")["geo_id"].isna().reindex(merged["geo_id"]).values
    n_missing = merged["diabetes_pct"].isna().sum()
    print(f"mortality ZCTAs: {len(mort)}")
    print(f"matched to PLACES: {len(merged) - n_missing}")
    print(f"missing prevalence (PLACES-suppressed): {n_missing}")

    # correlate on reliable ZCTAs with prevalence present
    ok = merged[~merged["low_reliability"] & merged["diabetes_pct"].notna()]
    print(f"\ncorrelating on {len(ok)} reliable ZCTAs with prevalence:")
    for col, label in [("diabetes_pct", "diabetes"),
                       ("chd_pct", "coronary heart disease"),
                       ("copd_pct", "COPD")]:
        rho, p = spearmanr(ok["asmr_per_100k"], ok[col])
        print(f"  ASMR vs {label:24s} rho={rho:+.3f}  p={p:.2e}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())