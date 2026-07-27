"""
County-level views of a ZCTA-level index.

WHY THIS EXISTS
Some things are only published by county. HRSA's shortage designations are the
important one: the file names a county and nothing finer, so any comparison
against them has to meet the data where it is.

WHY IT IS SHARED
The county each ZCTA belongs to was being derived in two places — here, and
inside the HPSA validator, which rebuilt it from tract populations every run.
Two answers to "which county is this" is the same failure mode as two answers
to "which ZCTAs are scorable", and that one put an airport into the published
ranking. The names table computed by run_placenames is now the single answer.

A COUNTY MEAN IS POPULATION-WEIGHTED, ALWAYS
A county is not the average of its ZCTAs. Los Angeles County contains ZCTAs of
90,000 people and ZCTAs of 400; a plain mean would let the 400 count as much as
the 90,000 and would systematically flatter counties with many small rural
ZCTAs. Every rollup here weights by population, which is the same rule the
tract-to-ZCTA rollup uses for the same reason.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rollup_to_county(
    df: pd.DataFrame,
    names: pd.DataFrame,
    value_cols: list[str],
    *,
    weight_col: str = "population",
    min_zcta: int = 1,
) -> pd.DataFrame:
    """
    Population-weighted county means of the given columns.

    df     : ZCTA-level, keyed on geo_id, carrying value_cols and weight_col
    names  : the gold names table, supplying geo_id -> county

    Returns [county, n_zcta, population, <value_cols>].

    A ZCTA missing a value leaves BOTH the numerator and the denominator for
    that column, so a county's mean is over the ZCTAs it could actually measure
    rather than diluted toward zero by the ones it could not. That is the same
    correction the accessibility rollup needed.
    """
    j = df.merge(names[["geo_id", "county"]], on="geo_id", how="left")
    j = j[j["county"].notna()]

    out = []
    for county, g in j.groupby("county", observed=True):
        w = g[weight_col].to_numpy(float)
        row = {"county": county, "n_zcta": int(len(g)),
               "population": float(np.nansum(w))}
        for c in value_cols:
            v = g[c].to_numpy(float)
            ok = np.isfinite(v) & np.isfinite(w) & (w > 0)
            row[c] = float((v[ok] * w[ok]).sum() / w[ok].sum()) if ok.any() else np.nan
        out.append(row)

    res = pd.DataFrame(out)
    return res[res["n_zcta"] >= min_zcta].sort_values("county").reset_index(drop=True)
