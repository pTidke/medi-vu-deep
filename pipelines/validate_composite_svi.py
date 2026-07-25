"""
External validation of the composite index against CDC/ATSDR SVI 2022.

    python pipelines/validate_composite_svi.py

WHY THIS IS A REAL TEST
SVI is built by a different agency, from a different variable set, with a
different construction (sum of percentile ranks, not a complement geometric
mean). Nothing in it was fitted to our index. If the two agree on which
California ZCTAs are worst off, that agreement is evidence rather than
circularity.

WHERE IT IS NOT FULLY INDEPENDENT (stated plainly, because the methodology page
has to say it and a reviewer will find it)
SVI's 16 variables include uninsured (Theme 1) and no-vehicle (Theme 4). Those
are the same underlying ACS quantities we use as our two barrier indicators. So:

  RPL_THEMES  overall            PARTIAL overlap  (2 of SVI's 16 vars are ours)
  RPL_THEME1  socioeconomic      PARTIAL overlap  (contains uninsured)
  RPL_THEME2  household comp.    INDEPENDENT
  RPL_THEME3  minority status    INDEPENDENT
  RPL_THEME4  housing/transport  PARTIAL overlap  (contains no-vehicle)

Themes 2 and 3 are the clean tests. Theme 2 is a particularly good one: it is
built largely from age composition (65+, 17 and under), and our mortality
indicator is AGE-STANDARDIZED, meaning age structure has been deliberately
divided out of it. A positive correlation there cannot be an age artifact.

SVI encodes missing values as -999. Read as numeric and mask, or the -999s
silently become the most-advantaged ZCTAs in every correlation.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SVI_MISSING = -999

THEMES = {
    "RPL_THEMES": ("overall SVI", "PARTIAL (uninsured + no-vehicle)"),
    "RPL_THEME1": ("socioeconomic", "PARTIAL (contains uninsured)"),
    "RPL_THEME2": ("household composition", "INDEPENDENT"),
    "RPL_THEME3": ("minority status", "INDEPENDENT"),
    "RPL_THEME4": ("housing & transport", "PARTIAL (contains no-vehicle)"),
}


def load_svi_zcta(path: str) -> pd.DataFrame:
    """Read the SVI ZCTA file, mask -999, key on the 5-digit ZCTA."""
    cols = ["FIPS"] + list(THEMES)
    df = pd.read_csv(path, dtype={"FIPS": str}, usecols=lambda c: c in cols)
    df = df.rename(columns={"FIPS": "geo_id"})
    df["geo_id"] = df["geo_id"].str.zfill(5)
    for c in THEMES:
        df[c] = pd.to_numeric(df[c], errors="coerce")
        df.loc[df[c] <= SVI_MISSING, c] = np.nan
    return df


def main() -> int:
    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))

    comp = pd.read_parquet(ROOT / "data" / "gold" / "zcta_composite.parquet")
    svi = load_svi_zcta(str(data_root / "CALIFORNIA_ZCTA.csv"))

    merged = comp.merge(svi, on="geo_id", how="left")
    print(f"composite ZCTAs: {len(comp)}")
    print(f"matched to SVI:  {merged['RPL_THEMES'].notna().sum()}")

    # Correlate on reliable ZCTAs only. Low-reliability rows carry unstable
    # mortality rates and would add noise to a test of the ranking's validity.
    ok = merged[~merged["low_reliability"] & merged["score_equal"].notna()]
    print(f"\ncorrelating on {len(ok)} reliable ZCTAs\n")

    print(f"{'SVI theme':<24} {'rho':>7}  {'p':>10}   independence")
    print("-" * 78)
    for col, (label, independence) in THEMES.items():
        sub = ok[[col, "score_equal"]].dropna()
        if len(sub) < 30:
            print(f"{label:<24} {'n/a':>7}  {'':>10}   too few rows")
            continue
        rho, p = spearmanr(sub["score_equal"], sub[col])
        print(f"{label:<24} {rho:+7.3f}  {p:10.2e}   {independence}")

    # Decile view: more interpretable than a bare rho, and it shows whether the
    # relationship is monotonic across the whole range or driven by the tails.
    dec = ok.dropna(subset=["RPL_THEMES"]).copy()
    dec["composite_decile"] = pd.qcut(dec["score_equal"], 10, labels=False) + 1
    grp = dec.groupby("composite_decile").agg(
        n=("geo_id", "size"),
        mean_svi=("RPL_THEMES", "mean"),
        mean_theme2=("RPL_THEME2", "mean"),
        mean_theme3=("RPL_THEME3", "mean"),
    )
    print("\nmean SVI percentile by composite decile (10 = most underserved):")
    print(grp.to_string(float_format=lambda v: f"{v:.3f}"))

    # Disagreement is the interesting part: ZCTAs our index flags that SVI does
    # not are either a finding (health burden without social vulnerability) or a
    # bug. Surface them for manual inspection rather than burying them.
    d = ok.dropna(subset=["RPL_THEMES"]).copy()
    d["composite_pct"] = d["score_equal"].rank(pct=True)
    d["gap"] = d["composite_pct"] - d["RPL_THEMES"]
    print("\nlargest disagreements (we rank worse than SVI does):")
    print(d.nlargest(8, "gap")[
        ["geo_id", "composite_pct", "RPL_THEMES", "gap", "population"]
    ].to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print("\nlargest disagreements (SVI ranks worse than we do):")
    print(d.nsmallest(8, "gap")[
        ["geo_id", "composite_pct", "RPL_THEMES", "gap", "population"]
    ].to_string(index=False, float_format=lambda v: f"{v:.3f}"))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
