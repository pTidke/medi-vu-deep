"""
Geography spine for Medi-Vu.

Everything joins to this. The two working grains are:
  - tract  : 11-digit census tract GEOID (modeling grain for accessibility)
  - zcta   : 5-digit ZCTA (publication grain)

Death counts arrive at ZIP and are pushed down to tracts via the HUD
residential-ratio crosswalk, then rolled up to ZCTA for publication.

No pipeline step should hand-roll a geography join. Use these helpers so the
allocation logic lives in exactly one place and is unit-tested.
"""
from __future__ import annotations

import pandas as pd


# ----- canonical key construction -------------------------------------------

def tract_geoid(statefp, countyfp, tractce) -> str:
    """Build the 11-digit tract GEOID from its parts (as in CenPop centroids)."""
    return f"{int(statefp):02d}{int(countyfp):03d}{int(tractce):06d}"


def is_california_tract(geoid: str) -> bool:
    return str(geoid).startswith("06")


def is_california_zcta(zcta: str) -> bool:
    # CA ZCTAs run 900xx-961xx. Not perfectly contiguous, but a safe prefix gate.
    z = str(zcta).zfill(5)
    return "90001" <= z <= "96162"


# ----- ZIP -> tract allocation ----------------------------------------------

def allocate_zip_to_tract(
    zip_values: pd.DataFrame,
    crosswalk: pd.DataFrame,
    *,
    value_col: str,
    zip_col: str = "ZIP_Code",
    ratio_col: str = "res_ratio",
) -> pd.DataFrame:
    """
    Distribute a ZIP-level quantity down to tracts using residential ratios.

    zip_values : one row per ZIP (plus any grouping cols already applied upstream),
                 carrying a numeric `value_col`.
    crosswalk  : HUD ZIP-to-tract, columns [zip, geoid, res_ratio, ...].

    Returns one row per (original grouping) x tract, with `value_col` split by
    res_ratio. Rows whose ZIP is absent from the crosswalk are returned in a
    companion frame so they are never silently dropped.

    The caller decides how to aggregate afterward (e.g. sum to ZCTA). We do not
    round here; fractional deaths are fine as intermediate quantities.
    """
    zv = zip_values.copy()
    zv[zip_col] = zv[zip_col].astype(str).str.zfill(5)

    cw = crosswalk.copy()
    cw["zip"] = cw["zip"].astype(str).str.zfill(5)
    cw["geoid"] = cw["geoid"].astype(str).str.zfill(11)

    merged = zv.merge(cw[["zip", "geoid", ratio_col]],
                      left_on=zip_col, right_on="zip", how="left")

    unmatched = merged[merged["geoid"].isna()].drop(columns=["zip", "geoid", ratio_col])
    matched = merged[merged["geoid"].notna()].copy()
    matched[value_col] = matched[value_col] * matched[ratio_col]

    return matched, unmatched


def rollup_tract_to_zcta(
    tract_values: pd.DataFrame,
    zcta_crosswalk: pd.DataFrame,
    *,
    value_cols: list[str],
    geoid_col: str = "geoid",
) -> pd.DataFrame:
    """
    Aggregate tract-level quantities up to ZCTA.

    zcta_crosswalk : tract GEOID -> ZCTA mapping (from the Census ZCTA-to-tract
                     relationship file, or derived by spatial join). One tract
                     maps to exactly one ZCTA here (best-containment).
    """
    tv = tract_values.copy()
    tv[geoid_col] = tv[geoid_col].astype(str).str.zfill(11)
    cw = zcta_crosswalk.copy()
    cw[geoid_col] = cw[geoid_col].astype(str).str.zfill(11)

    merged = tv.merge(cw[[geoid_col, "zcta"]], on=geoid_col, how="left")
    return merged.groupby("zcta", as_index=False)[value_cols].sum()


# ----- centroid loading ------------------------------------------------------

def load_tract_centroids(path: str) -> pd.DataFrame:
    """
    Load CenPop2020_Mean_TR.txt, filter to California, build GEOID.
    Returns [geoid, population, latitude, longitude].
    """
    df = pd.read_csv(path, dtype={"STATEFP": str, "COUNTYFP": str, "TRACTCE": str})
    df = df[df["STATEFP"] == "06"].copy()
    df["geoid"] = (df["STATEFP"].str.zfill(2)
                   + df["COUNTYFP"].str.zfill(3)
                   + df["TRACTCE"].str.zfill(6))
    out = df.rename(columns={
        "POPULATION": "population",
        "LATITUDE": "latitude",
        "LONGITUDE": "longitude",
    })
    return out[["geoid", "population", "latitude", "longitude"]]
