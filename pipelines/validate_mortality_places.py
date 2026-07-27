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

MEASURES = [
    ("diabetes_pct", "diabetes"),
    ("chd_pct", "coronary heart disease"),
    ("copd_pct", "COPD"),
]


def correlate_mortality_prevalence(mort: pd.DataFrame,
                                   places: pd.DataFrame) -> list[dict]:
    """
    Spearman of age-standardised mortality against each prevalence measure.

    THE ONE IMPLEMENTATION. This ran twice with two different sampling rules:
    here on a single set of ZCTAs, and again inside run_export_web.build_validation
    with a per-measure dropna. That gave three correlations computed on three
    different denominators while the site presented them as a comparable set.
    They agreed by luck — PLACES suppresses the same ZCTAs across all three
    measures — but the rules were never the same, and the next source that
    suppresses unevenly would have separated them silently.

    One common sample for all three, so the numbers are comparable to each
    other. Low-reliability ZCTAs are dropped, as everywhere else, and so is any
    ZCTA missing mortality or any prevalence measure.
    """
    merged = mort.merge(places, on="geo_id", how="inner")
    if "low_reliability" in merged:
        merged = merged[~merged["low_reliability"]]
    cols = ["asmr_per_100k"] + [c for c, _ in MEASURES]
    ok = merged.dropna(subset=[c for c in cols if c in merged])

    rows = []
    for col, label in MEASURES:
        if col not in ok:
            continue
        rho, p = spearmanr(ok["asmr_per_100k"], ok[col])
        rows.append({"measure": label, "spearman": float(rho),
                     "p": float(p), "n": int(len(ok))})
    return rows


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

    rows = correlate_mortality_prevalence(mort, places)
    if rows:
        print(f"\ncorrelating on {rows[0]['n']} reliable ZCTAs with prevalence:")
    for r in rows:
        print(f"  ASMR vs {r['measure']:24s} "
              f"rho={r['spearman']:+.3f}  p={r['p']:.2e}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())