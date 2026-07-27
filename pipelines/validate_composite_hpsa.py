"""
External validation of the composite against HRSA primary care HPSA designations.

    python pipelines/validate_composite_hpsa.py

WHAT THIS TEST IS
HPSA designation is the federal government's own answer to "where is healthcare
supply short?" It is produced by a different agency, on a different schedule,
from provider-to-population ratios we never touch. If our index agrees, that is
independent corroboration on the SUPPLY side, complementing the SVI check which
corroborates on the need/vulnerability side.

WHY THIS USED TO REPORT "INCONCLUSIVE", AND WHY IT NO LONGER DOES
The earlier version asked whether a county carries a designated primary care
HPSA. Every one of California's 58 does, so the variable could not discriminate
and the honest answer was no answer.

That question was too blunt in a specific way. HRSA designates three different
things and only one of them describes an AREA:

  Geographic Area   this place is short of care          <- comparable to us
  Population Group  this subgroup within a place is      <- not an area claim
  Facility          this one site serves a shortage      <- not an area claim

Only 26 of 58 counties carry a Geographic Area designation, so that variable
discriminates perfectly well. Mixing the three is what flattened the signal:
a wealthy county with a correctional-facility HPSA scores high on the pooled
measure while saying nothing about whether the county is underserved.

WHAT THIS TEST CANNOT DO (stated up front, because the grain still matters)
HPSA_DASHBOARD.csv carries County and a facility ZIP, but no census-tract
identifiers, so the comparison runs at COUNTY grain: 58 counties against 1,389
ZCTAs. Every ZCTA in a county inherits the same designation, which attenuates
any correlation and cannot see within-county variation. Read the result as
"does the index broadly agree with federal shortage designations", not as a
precise spatial validation. A finer test needs the geographic HPSA shapefile
from data.hrsa.gov, a separate download.

A SECOND, SHARPER TEST
The SVI comparison surfaced a rural pattern: our index flags small remote
communities that SVI ranks as low-vulnerability. HPSA carries a Rural Status
flag, so we can check that pattern directly against HRSA's own rural
classification rather than inferring it from ZCTA names.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr, mannwhitneyu

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def zcta_to_county(data_root: Path) -> pd.DataFrame:
    """
    DEPRECATED. Use the gold names table, which is the single answer now.

    Kept only so an old invocation does not break. Deriving the county here as
    well as in lib.placenames meant two answers to "which county is this ZCTA
    in", which is the same failure mode that put a zero-population airport into
    the published ranking.
    """
    xw = pd.read_parquet(ROOT / "data" / "silver" / "tract_zcta.parquet")
    xw["geoid"] = xw["geoid"].astype(str).str.zfill(11)

    cents = pd.read_csv(
        data_root / "CenPop2020_Mean_TR.txt",
        dtype={"STATEFP": str, "COUNTYFP": str, "TRACTCE": str},
    )
    cents = cents[cents["STATEFP"] == "06"].copy()
    cents["geoid"] = (cents["STATEFP"].str.zfill(2)
                      + cents["COUNTYFP"].str.zfill(3)
                      + cents["TRACTCE"].str.zfill(6))
    cents = cents[["geoid", "POPULATION"]].rename(columns={"POPULATION": "pop"})

    m = xw.merge(cents, on="geoid", how="left")
    m["county_fips"] = m["geoid"].str[:5]
    agg = m.groupby(["zcta", "county_fips"], as_index=False)["pop"].sum()
    idx = agg.groupby("zcta")["pop"].idxmax()
    out = agg.loc[idx, ["zcta", "county_fips"]].rename(columns={"zcta": "geo_id"})
    return out.reset_index(drop=True)


def county_name_to_fips(data_root: Path) -> dict[str, str]:
    """Map California county NAME -> 5-digit FIPS using the TIGER county file."""
    import geopandas as gpd

    shp = data_root / "tl_2025_us_county" / "tl_2025_us_county.shp"
    gdf = gpd.read_file(shp, columns=["STATEFP", "GEOID", "NAME"])
    ca = gdf[gdf["STATEFP"] == "06"]
    return {str(n).strip().lower(): str(g) for n, g in zip(ca["NAME"], ca["GEOID"])}


def load_hpsa(path: str, name2fips: dict[str, str]) -> pd.DataFrame:
    """
    Primary care HPSAs in California, currently designated, aggregated to county.

    Returns county_fips, hpsa_score_max, hpsa_score_mean, n_designations,
    any_rural.
    """
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df.columns = [c.strip() for c in df.columns]

    df = df[df["State"].str.strip().str.lower().eq("california")]
    df = df[df["Discipline"].str.strip().str.lower().str.contains("primary care",
                                                                  na=False)]
    # Keep live designations only. Withdrawn/proposed rows would otherwise
    # inflate counts with shortages that no longer exist.
    status = df["HPSA Status"].str.strip().str.lower()
    df = df[status.str.contains("designated", na=False)]

    df["score"] = pd.to_numeric(df["HPSA Score"], errors="coerce")
    df["county_key"] = df["County"].astype(str).str.strip().str.lower()
    df["county_fips"] = df["county_key"].map(name2fips)

    unmatched = df["county_fips"].isna().sum()
    if unmatched:
        print(f"  note: {unmatched} HPSA rows had an unmatched county name")

    df = df.dropna(subset=["county_fips"])
    # Careful: HRSA's values include "Rural", "Non-Rural" and "Partially Rural".
    # A naive .contains("rural") matches "Non-Rural" too, which silently inverts
    # this flag for every urban county.
    rural = df["Rural Status"].astype(str).str.strip().str.lower()
    df["is_rural"] = rural.str.contains("rural", na=False) & ~rural.str.startswith("non")

    return df.groupby("county_fips").agg(
        hpsa_score_max=("score", "max"),
        hpsa_score_mean=("score", "mean"),
        n_designations=("HPSA ID", "nunique"),
        any_rural=("is_rural", "any"),
    ).reset_index()


def main() -> int:
    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))

    comp = pd.read_parquet(ROOT / "data" / "gold" / "zcta_composite.parquet")
    print(f"composite ZCTAs: {len(comp)}")

    zc = zcta_to_county(data_root)
    name2fips = county_name_to_fips(data_root)
    hpsa = load_hpsa(str(data_root / "HPSA_DASHBOARD.csv"), name2fips)
    print(f"CA counties with a designated primary care HPSA: {len(hpsa)} of {len(name2fips)}")

    df = (comp.merge(zc, on="geo_id", how="left")
              .merge(hpsa, on="county_fips", how="left"))
    df["n_designations"] = df["n_designations"].fillna(0)
    df["any_rural"] = df["any_rural"].fillna(False)

    ok = df[~df["low_reliability"] & df["score_equal"].notna()].copy()
    print(f"testing on {len(ok)} reliable ZCTAs\n")

    # ---- county-grain correlation (attenuated by design) --------------------
    print("ZCTA composite vs county HPSA metrics (COUNTY grain, attenuated):")
    for col, label in [("hpsa_score_max", "max HPSA score in county"),
                       ("hpsa_score_mean", "mean HPSA score in county"),
                       ("n_designations", "number of designations")]:
        sub = ok[[col, "score_equal"]].dropna()
        if len(sub) < 30:
            print(f"  {label:32s} too few rows")
            continue
        rho, p = spearmanr(sub["score_equal"], sub[col])
        print(f"  {label:32s} rho={rho:+.3f}  p={p:.2e}  n={len(sub)}")

    # Collapsing to county removes the grain mismatch and is the fairer test of
    # whether the two instruments agree, at the cost of only ~58 data points.
    cty = (ok.groupby("county_fips")
             .agg(composite=("score_equal", "mean"),
                  hpsa_score_max=("hpsa_score_max", "first"),
                  n_zcta=("geo_id", "size"))
             .dropna(subset=["hpsa_score_max"]))
    if len(cty) >= 10:
        rho, p = spearmanr(cty["composite"], cty["hpsa_score_max"])
        print(f"\ncounty-mean composite vs county max HPSA score: "
              f"rho={rho:+.3f}  p={p:.2e}  n={len(cty)} counties")

    # ---- the rural question -------------------------------------------------
    # SVI under-flags remote communities; HRSA classifies rurality directly.
    # If our top-decile ZCTAs sit disproportionately in rural-HPSA counties,
    # that supports the rural-burden reading of the SVI disagreement.
    ok["decile"] = pd.qcut(ok["score_equal"], 10, labels=False) + 1
    top = ok[ok["decile"] == 10]
    bottom = ok[ok["decile"] == 1]
    print("\nrural share of ZCTAs by composite decile:")
    print(f"  most underserved  (decile 10): {top['any_rural'].mean():.1%}  n={len(top)}")
    print(f"  least underserved (decile 1):  {bottom['any_rural'].mean():.1%}  n={len(bottom)}")

    rural = ok[ok["any_rural"]]["score_equal"]
    urban = ok[~ok["any_rural"]]["score_equal"]
    if len(rural) > 20 and len(urban) > 20:
        u, p = mannwhitneyu(rural, urban, alternative="greater")
        print(f"\ncomposite score, rural-HPSA counties vs others:")
        print(f"  rural median  {rural.median():.3f}  n={len(rural)}")
        print(f"  other median  {urban.median():.3f}  n={len(urban)}")
        print(f"  Mann-Whitney U p={p:.2e} (H1: rural scores higher)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# ---- the sharpened test, callable from the exporter -------------------------

#: HRSA designates three different things. Only one of them is a claim about an
#: AREA, which is the only kind comparable to an area-based index.
AREA_TYPE = "Geographic Area"


def load_area_hpsa(path: str) -> pd.DataFrame:
    """
    California primary-care GEOGRAPHIC AREA designations, by county.

    Returns [county, hpsa_score, n_designations].

    County names are normalised to TIGER's NAME field, which is the bare
    "Modoc" rather than HRSA's "Modoc County, CA". Both suffixes are stripped
    here rather than at the join, because a name join that silently matches
    nothing looks exactly like a dataset with no designations in it — which is
    what the first run of this reported.
    """
    df = pd.read_csv(path, dtype=str, low_memory=False)
    col = "Proper County Name and State Abbreviation"

    df = df[df[col].astype(str).str.endswith(", CA")]
    df = df[df["Discipline"].astype(str)
              .str.contains("primary care", case=False, na=False)]
    df = df[df["HPSA Status"].astype(str).str.strip().str.lower().eq("designated")]
    df = df[df["HPSA Type (Category)"].astype(str).str.strip().eq(AREA_TYPE)]

    df = df.assign(
        county=(df[col].str.replace(", CA", "", regex=False)
                       .str.replace(r"\s+County$", "", regex=True)
                       .str.strip()),
        score=pd.to_numeric(df["HPSA Score"], errors="coerce"),
    )
    return (df.groupby("county", as_index=False)
              .agg(hpsa_score=("score", "mean"),
                   n_designations=("score", "size")))


def compare_composite_to_hpsa(comp: pd.DataFrame, names: pd.DataFrame,
                              hpsa_path: str) -> dict:
    """
    Two tests at county grain, reported together.

    1. DISCRIMINATION. Do counties carrying a geographic-area designation score
       worse on our index than counties that do not? This is the test the old
       version could not run, because it asked about designations of any type
       and every county has one of those.

    2. SEVERITY. Among designated counties, does HRSA's own severity score
       track our composite? Weaker by construction — 26 points, and the score
       is capped at 25 so it compresses at the top — but it is a different
       question from the first and worth reporting separately.

    Returns a dict of results, or {"error": ...} rather than raising: a missing
    optional input should not take the other five exports down with it.
    """
    from lib.counties import rollup_to_county

    try:
        hpsa = load_area_hpsa(hpsa_path)
    except Exception as e:                       # noqa: BLE001 - reported, not raised
        return {"error": f"could not read HPSA dashboard: {e}"}

    scored = comp[~comp["low_reliability"] & comp["score_equal"].notna()]
    by_county = rollup_to_county(scored, names, ["score_equal"])
    if len(by_county) < 10:
        return {"error": f"only {len(by_county)} counties rolled up"}

    j = by_county.merge(hpsa, on="county", how="left")
    j["designated"] = j["hpsa_score"].notna()

    # A name join that matches nothing is indistinguishable from a source with
    # no designations in it, and the second reads as a finding. Say which.
    if not j["designated"].any():
        return {"error": "no county names matched between HPSA and the names "
                         "table; check the suffix normalisation"}

    yes = j.loc[j["designated"], "score_equal"]
    no = j.loc[~j["designated"], "score_equal"]

    out = {
        "grain": "county",
        "designation_type": AREA_TYPE,
        "n_counties": int(len(j)),
        "n_designated": int(j["designated"].sum()),
    }

    if len(yes) > 3 and len(no) > 3:
        u, p = mannwhitneyu(yes, no, alternative="greater")
        out["discrimination"] = {
            "designated_median": round(float(yes.median()), 4),
            "undesignated_median": round(float(no.median()), 4),
            "p": f"{p:.2e}",
            "agrees": bool(p < 0.05),
        }

    sub = j[j["designated"]].dropna(subset=["hpsa_score", "score_equal"])
    if len(sub) > 10:
        rho, p = spearmanr(sub["score_equal"], sub["hpsa_score"])
        out["severity"] = {
            "spearman": round(float(rho), 3),
            "p": f"{p:.2e}",
            "n": int(len(sub)),
        }

    return out
