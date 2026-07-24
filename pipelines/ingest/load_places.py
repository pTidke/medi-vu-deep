"""
CDC PLACES 2025 chronic-disease prevalence loader.

Already published at ZCTA, so no allocation. We keep the crude prevalence for
the measures that map to healthcare NEED, plus their CIs for later uncertainty
work. Model-based small-area estimates: fine for a need signal, not for
program evaluation (noted on the methodology page).

Measures kept (verified column names, 2025 GIS-friendly release):
  DIABETES_CrudePrev  diagnosed diabetes
  CHD_CrudePrev       coronary heart disease
  COPD_CrudePrev      COPD
  ACCESS2_CrudePrev   no health insurance (barrier cross-check)
  CHECKUP_CrudePrev   no routine checkup (access proxy)
"""
from __future__ import annotations

import pandas as pd

from lib.contracts import places_schema
from lib.validate import validate

MEASURES = {
    "DIABETES_CrudePrev": "diabetes_pct",
    "CHD_CrudePrev": "chd_pct",
    "COPD_CrudePrev": "copd_pct",
    "ACCESS2_CrudePrev": "no_insurance_pct",
    "CHECKUP_CrudePrev": "no_checkup_pct",
}


def load_places(path: str, grain: str = "zcta") -> pd.DataFrame:
    """
    Read a PLACES GIS-friendly CSV, validate, return tidy prevalence.
    grain 'zcta' keys on ZCTA5; 'tract' keys on TractFIPS.
    Returns geo_id + one column per kept measure (percentages).
    """
    key = "ZCTA5" if grain == "zcta" else "TractFIPS"
    usecols = [key] + list(MEASURES)
    df = pd.read_csv(path, dtype={key: str}, usecols=lambda c: c in usecols)

    # validate against the contract BEFORE renaming (contract uses source names)
    df = validate(df, places_schema(grain), layer="bronze", source=f"places_{grain}")

    if grain == "zcta":
        df = df[df[key].str.zfill(5).between("90001", "96162")]

    out = df.rename(columns={key: "geo_id", **MEASURES})
    out["geo_id"] = out["geo_id"].str.zfill(5) if grain == "zcta" else out["geo_id"]
    return out.reset_index(drop=True)