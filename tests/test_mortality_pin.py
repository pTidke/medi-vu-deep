"""
Pin test for the mortality chain shape and the person-years correctness guard.

These do NOT require the real data files (CI has none). They lock the two
things most likely to silently regress:
  1. the reliability flag fires on thin denominators
  2. person-years scaling divides a pooled death sum by n_years, so doubling
     n_years halves the rate

A separate, real-data smoke test (test_statewide_median_in_plausible_band,
skipped unless MEDIVU_DATA is set) asserts the statewide median lands in the
plausible band. That is the test that would have caught the 6x bug.
"""
import os
from pathlib import Path

import pandas as pd
import pytest

from lib.mortality import build_zcta_mortality, COMBINED_BANDS

os.environ.setdefault("MEDIVU_VALIDATE", "lazy")


def _synthetic(deaths_per_band, pop_per_band, zip_="90001",
               geoid="06037200100", zcta="90001"):
    import tempfile
    rows = []
    for b in ["Under 1 year", "1-4 years"] + COMBINED_BANDS[1:]:
        rows.append(dict(Year=2019, ZIP_Code=zip_, Geography_Type="Residence",
                         Strata="Age", Strata_Name=b, Cause="ALL",
                         Cause_Desc="All", ICD_Revision="ICD-10",
                         Count=str(deaths_per_band), Annotation_Code="",
                         Annotation_Desc="", Data_Revision_Date="2026"))
    dpath = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False).name
    pd.DataFrame(rows).to_csv(dpath, index=False)
    zip_tract = pd.DataFrame({"zip": [zip_], "geoid": [geoid], "res_ratio": [1.0]})
    acs = pd.DataFrame([dict(geo_id=geoid, band=b, population=pop_per_band)
                        for b in COMBINED_BANDS])
    tract_zcta = pd.DataFrame({"geoid": [geoid], "zcta": [zcta]})
    return dpath, zip_tract, acs, tract_zcta


def test_reliability_flag_fires_on_thin_denominator():
    dpath, zt, acs, tz = _synthetic(deaths_per_band=1, pop_per_band=30)
    res = build_zcta_mortality(dpath, zt, acs, tz)
    os.unlink(dpath)
    assert res.iloc[0]["low_reliability"] == True


def test_reliability_flag_off_for_healthy_zcta():
    dpath, zt, acs, tz = _synthetic(deaths_per_band=30, pop_per_band=4000)
    res = build_zcta_mortality(dpath, zt, acs, tz)
    os.unlink(dpath)
    assert res.iloc[0]["low_reliability"] == False


def test_person_years_scaling_halves_rate_when_years_double():
    dpath, zt, acs, tz = _synthetic(deaths_per_band=30, pop_per_band=4000)
    r6 = build_zcta_mortality(dpath, zt, acs, tz, n_years=6).iloc[0]["asmr_per_100k"]
    r12 = build_zcta_mortality(dpath, zt, acs, tz, n_years=12).iloc[0]["asmr_per_100k"]
    os.unlink(dpath)
    assert r12 == pytest.approx(r6 / 2, rel=1e-9)


# ---- real-data smoke test (skipped unless files present) --------------------

_DATA = Path(os.environ["MEDIVU_DATA"]) if os.environ.get("MEDIVU_DATA") else None


@pytest.mark.skipif(_DATA is None or not _DATA.exists(),
                    reason="set MEDIVU_DATA to the datasets folder to run")
def test_statewide_median_in_plausible_band():
    """The guard that would have caught the 6x person-years bug."""
    from pipelines.ingest.load_acs import load_population_by_age
    from lib.mortality import COMBINE_MAP
    from lib.spatial import build_tract_zcta

    deaths = _DATA / "death-profiles-by-zip-code-jjohw8ja/2019-2024-final-deaths-by-year-by-zip-code.csv"
    pop = load_population_by_age("tract")
    pop["band"] = pop["band"].replace(COMBINE_MAP)
    pop = pop.groupby(["geo_id", "band"], as_index=False)["population"].sum()
    zip_tract = pd.read_excel(_DATA / "ZIP-TRACT_032026.xlsx")
    zip_tract = zip_tract.rename(columns={c: c.lower() for c in zip_tract.columns})
    tract_zcta = build_tract_zcta(
        str(_DATA / "tl_2025_us_zcta520/tl_2025_us_zcta520.shp"),
        str(_DATA / "CenPop2020_Mean_TR.txt"),
    )
    res = build_zcta_mortality(str(deaths), zip_tract, pop, tract_zcta)
    median = res["asmr_per_100k"].median()
    assert 600 <= median <= 900, f"median {median:.0f} outside plausible band"