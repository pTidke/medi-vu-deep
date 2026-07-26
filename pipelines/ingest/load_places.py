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

import numpy as np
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


#: Half-width of a 95% interval, in standard errors.
_Z95 = 1.959964


def _parse_ci(s: pd.Series) -> tuple[pd.Series, pd.Series]:
    """
    Split PLACES' "( 6.3,  8.3)" into low and high bounds.

    Whitespace inside the parentheses is part of the published format, not a
    quirk of one file, so the parse is anchored on the comma rather than on
    fixed offsets.
    """
    inner = s.astype(str).str.strip().str.strip("()")
    parts = inner.str.split(",", n=1, expand=True)
    lo = pd.to_numeric(parts[0].str.strip(), errors="coerce")
    hi = pd.to_numeric(parts[1].str.strip(), errors="coerce") if parts.shape[1] > 1 \
        else pd.Series(np.nan, index=s.index)
    return lo, hi


def load_places(path: str, grain: str = "zcta", *, with_ci: bool = False) -> pd.DataFrame:
    """
    Read a PLACES GIS-friendly CSV, validate, return tidy prevalence.

    grain 'zcta' keys on ZCTA5; 'tract' keys on TractFIPS.
    Returns geo_id + one column per kept measure (percentages).

    with_ci adds a `{measure}_se` column derived from the published 95%
    interval as (hi - lo) / 2z. These are model-based small-area estimates and
    the interval is the model's own credible interval, so propagating it is the
    difference between treating a modelled number as measured and treating it
    as modelled.

    ONE SIMPLIFICATION, STATED: the published intervals are mildly asymmetric
    (10.6 with bounds 9.3 and 12.1), because the model works on a transformed
    scale. Collapsing that to a single standard error discards the asymmetry.
    It keeps the width, which is the part that matters for a rank interval, and
    the alternative — a two-piece normal — would imply a precision about the
    tail shape that the published summary does not carry.
    """
    key = "ZCTA5" if grain == "zcta" else "TractFIPS"
    ci_cols = {m: m.replace("_CrudePrev", "_Crude95CI") for m in MEASURES}
    usecols = [key] + list(MEASURES) + (list(ci_cols.values()) if with_ci else [])
    df = pd.read_csv(path, dtype={key: str}, usecols=lambda c: c in usecols)

    # validate against the contract BEFORE renaming (contract uses source names)
    df = validate(df, places_schema(grain), layer="bronze", source=f"places_{grain}")

    if grain == "zcta":
        df = df[df[key].str.zfill(5).between("90001", "96162")]

    out = df.rename(columns={key: "geo_id", **MEASURES})
    out["geo_id"] = out["geo_id"].str.zfill(5) if grain == "zcta" else out["geo_id"]

    if with_ci:
        for src, name in MEASURES.items():
            col = ci_cols[src]
            if col not in df:
                continue
            lo, hi = _parse_ci(df[col])
            out[f"{name}_se"] = ((hi - lo) / (2 * _Z95)).to_numpy()
            out = out.drop(columns=[col], errors="ignore")

    return out.reset_index(drop=True)