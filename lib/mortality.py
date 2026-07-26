"""
Death-to-mortality transform. The first real end-to-end slice.

Chain:
  1. read 2019-2024 deaths, suppression-aware (lib.deaths.read_deaths)
  2. reconstruct complementary cells where arithmetic allows
  3. keep Cause=ALL, Strata=Age  (all-cause; cause-specific age-std invalid here)
  4. combine "Under 1" + "1-4" -> "0-4" to match ACS B01001's <5 bracket
  5. allocate ZIP-band death counts down to tracts via HUD res_ratio
  6. join ACS population by the same (combined) bands at tract level
  7. direct age-standardize per tract to the 2000 US Standard Population
  8. roll tract deaths+population up to ZCTA, standardize at ZCTA for publication

Output grain is ZCTA (publication). Tract-level standardized rates are also
returned for the accessibility model to consume.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lib.contracts import zcta_mortality
from lib.validate import validate

from lib.deaths import read_deaths, reconstruct_complementary
from lib.geography import allocate_zip_to_tract, rollup_tract_to_zcta
from lib.standard_population import STANDARD_POPULATION_2000, STANDARD_POPULATION_TOTAL

# Combined age partition that both deaths and ACS B01001 can support.
# "0-4" merges CDPH's "Under 1 year" + "1-4 years" because ACS's youngest
# bracket is <5 and cannot be split.
COMBINE_MAP = {
    "Under 1 year": "0-4 years",
    "1-4 years": "0-4 years",
}
COMBINED_BANDS = [
    "0-4 years", "5-14 years", "15-24 years", "25-34 years", "35-44 years",
    "45-54 years", "55-64 years", "65-74 years", "75-84 years",
    "85 years and over",
]

# Standard-population weights on the combined partition.
_std_combined = dict(STANDARD_POPULATION_2000)
_std_combined["0-4 years"] = (
    _std_combined.pop("Under 1 year") + _std_combined.pop("1-4 years")
)
STANDARD_WEIGHTS_COMBINED = {
    b: _std_combined[b] / STANDARD_POPULATION_TOTAL for b in COMBINED_BANDS
}


def _combine_bands(df: pd.DataFrame, band_col: str) -> pd.DataFrame:
    df = df.copy()
    df[band_col] = df[band_col].replace(COMBINE_MAP)
    return df


def prepare_deaths(path: str) -> pd.DataFrame:
    """
    Steps 1-4: read, reconstruct, filter to all-cause age strata, combine bands.
    Returns one row per (Year, ZIP_Code, band) with imputed count.
    """
    df = read_deaths(path)
    df = reconstruct_complementary(df)
    age = df[(df["Cause"] == "ALL") & (df["Strata"] == "Age")].copy()
    age = age.rename(columns={"Strata_Name": "band"})
    age = _combine_bands(age, "band")
    # pool across years 2019-2024 for a stable 6-year rate, and sum the two
    # infant bands that now share the "0-4 years" label
    pooled = age.groupby(["ZIP_Code", "band"], as_index=False)["count_imp"].sum()
    return pooled.rename(columns={"count_imp": "deaths"})


def deaths_to_tract(deaths_by_zip_band: pd.DataFrame,
                    crosswalk: pd.DataFrame) -> pd.DataFrame:
    """
    Step 5: allocate each (ZIP, band) death count to tracts by res_ratio.
    Returns tract x band deaths, plus the unmatched-ZIP report.
    """
    matched, unmatched = allocate_zip_to_tract(
        deaths_by_zip_band, crosswalk,
        value_col="deaths", zip_col="ZIP_Code",
    )
    tract_band = (matched.groupby(["geoid", "band"], as_index=False)["deaths"].sum())
    return tract_band, unmatched


def standardize(deaths_by_band: dict[str, float],
                pop_by_band: dict[str, float],
                per: int = 100_000) -> float:
    """
    Direct standardization on the COMBINED partition.

    Returns NaN when no band carries any population: with a zero denominator
    there is no rate, and reporting 0.0 would claim the best mortality in the
    state. See lib/deaths.age_standardized_rate for the same rule and the two
    ZCTAs that made it necessary.
    """
    rate = 0.0
    covered = 0.0
    for band in COMBINED_BANDS:
        pop = pop_by_band.get(band, 0)
        if pop and pop > 0:
            rate += (deaths_by_band.get(band, 0) / pop) * STANDARD_WEIGHTS_COMBINED[band]
            covered += STANDARD_WEIGHTS_COMBINED[band]
    if covered == 0.0:
        return float(np.nan)
    return rate * per


def build_zcta_mortality(
    deaths_path: str,
    zip_tract_crosswalk: pd.DataFrame,
    acs_pop_tract: pd.DataFrame,        # columns: geo_id, band, population (combined bands)
    tract_zcta_crosswalk: pd.DataFrame, # columns: geoid, zcta
    *,
    n_years: int = 6,                   # deaths pooled over 2019-2024
    min_population: int = 1_000,        # below this, rate is low-reliability
    min_deaths: int = 20,               # below this pooled count, low-reliability
) -> pd.DataFrame:
    """
    Full chain -> age-standardized all-cause mortality per ZCTA (per 100k).
    Returns geo_id (zcta), asmr, plus death and population totals for QA.
    """
    deaths_zip = prepare_deaths(deaths_path)
    tract_deaths, _unmatched = deaths_to_tract(deaths_zip, zip_tract_crosswalk)

    pop = acs_pop_tract.rename(columns={"geo_id": "geoid"})

    # roll deaths and population to ZCTA, standardize there
    deaths_wide = tract_deaths.merge(
        tract_zcta_crosswalk, on="geoid", how="left"
    )
    pop_wide = pop.merge(tract_zcta_crosswalk, on="geoid", how="left")

    zcta_deaths = deaths_wide.groupby(["zcta", "band"], as_index=False)["deaths"].sum()
    zcta_pop = pop_wide.groupby(["zcta", "band"], as_index=False)["population"].sum()

    out = []
    for zcta, dgrp in zcta_deaths.groupby("zcta"):
        pgrp = zcta_pop[zcta_pop["zcta"] == zcta]
        d = dict(zip(dgrp["band"], dgrp["deaths"]))
        # person-years: one year of ACS population x the pooled-year count,
        # so a 6-year death sum is divided by 6 years of exposure.
        p = {b: v * n_years for b, v in zip(pgrp["band"], pgrp["population"])}
        asmr = standardize(d, p)
        deaths_total = sum(d.values())
        pop_single = sum(pgrp["population"])   # single-year population for flags
        out.append({
            "geo_id": zcta,
            "asmr_per_100k": asmr,
            "deaths_pooled": deaths_total,
            "population": pop_single,
        })
    res = pd.DataFrame(out)

    # Reliability flag: small denominators and thin death counts make a rate
    # unstable. We flag rather than drop, so the map and composite can mute or
    # down-weight these without hiding that the ZCTA exists.
    res["low_reliability"] = (
        (res["population"] < min_population)
        | (res["deaths_pooled"] < min_deaths)
    )
    return validate(res, zcta_mortality, layer="gold", source="zcta_mortality")
