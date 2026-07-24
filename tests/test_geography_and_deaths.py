"""
Known-answer tests for the load-bearing math. These are the calculations that,
when wrong, produce numbers that look reasonable and are quietly incorrect.
"""
import numpy as np
import pandas as pd
import pytest

from lib.standard_population import (
    STANDARD_POPULATION_2000,
    STANDARD_POPULATION_TOTAL,
    STANDARD_WEIGHTS,
    CDPH_AGE_BANDS,
)
from lib.deaths import (
    age_standardized_rate,
    SUPPRESSED_MIDPOINT,
)
from lib.geography import (
    tract_geoid,
    is_california_tract,
    allocate_zip_to_tract,
)


# ----- standard population ---------------------------------------------------

def test_standard_population_sums_to_published_total():
    # The whole age-standardization chain is anchored to this number.
    assert sum(STANDARD_POPULATION_2000.values()) == STANDARD_POPULATION_TOTAL


def test_standard_population_has_eleven_bands():
    assert len(STANDARD_POPULATION_2000) == 11
    assert CDPH_AGE_BANDS == list(STANDARD_POPULATION_2000.keys())


def test_standard_weights_sum_to_one():
    assert sum(STANDARD_WEIGHTS.values()) == pytest.approx(1.0, abs=1e-12)


# ----- age standardization ---------------------------------------------------

def test_age_standardization_uniform_rate_recovers_that_rate():
    # If every band has the same crude rate r, the standardized rate must be r,
    # regardless of the age distribution. This is the definitional check.
    r_per_100k = 850.0
    pop = {b: 10_000 for b in CDPH_AGE_BANDS}
    counts = {b: pop[b] * r_per_100k / 100_000 for b in CDPH_AGE_BANDS}
    assert age_standardized_rate(counts, pop) == pytest.approx(r_per_100k)


def test_age_standardization_reweights_toward_standard():
    # A population that is entirely elderly with deaths only in the 85+ band
    # should yield a standardized rate far below its crude rate, because the
    # standard population weights 85+ at ~1.6%.
    pop = {b: 0 for b in CDPH_AGE_BANDS}
    pop["85 years and over"] = 1_000
    counts = {b: 0 for b in CDPH_AGE_BANDS}
    counts["85 years and over"] = 100  # crude rate 10,000 per 100k in that band
    std = age_standardized_rate(counts, pop)
    # standardized = band_rate * weight(85+) = 10000/100k * 0.0155 * 100k
    expected = (100 / 1000) * STANDARD_WEIGHTS["85 years and over"] * 100_000
    assert std == pytest.approx(expected)
    assert std < 10_000  # far below the crude rate


def test_age_standardization_ignores_zero_population_bands():
    pop = {"65-74 years": 500}
    counts = {"65-74 years": 25}
    # only one contributing band; no divide-by-zero from the empty ones
    expected = (25 / 500) * STANDARD_WEIGHTS["65-74 years"] * 100_000
    assert age_standardized_rate(counts, pop) == pytest.approx(expected)


# ----- suppression handling --------------------------------------------------

def _fake_death_frame():
    # Mimics the real column layout with the three Count states.
    return pd.DataFrame({
        "Year": pd.array([2019, 2019, 2019], dtype="Int64"),
        "ZIP_Code": ["90001", "90001", "90001"],
        "Strata": ["Age", "Age", "Age"],
        "Strata_Name": ["Under 1 year", "1-4 years", "5-14 years"],
        "Cause": ["ALL", "ALL", "ALL"],
        "Count": ["", "0", "275"],
        "Annotation_Code": ["1", "", ""],
    })


def test_suppressed_cell_is_not_zero():
    from lib.deaths import read_deaths
    import tempfile, os
    df = _fake_death_frame()
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
        # write the columns read_deaths expects
        full = df.copy()
        for col in ["Geography_Type", "Cause_Desc", "ICD_Revision",
                    "Annotation_Desc", "Data_Revision_Date"]:
            full[col] = ""
        full.to_csv(f.name, index=False)
        path = f.name
    out = read_deaths(path)
    os.unlink(path)

    row_sup = out[out["Strata_Name"] == "Under 1 year"].iloc[0]
    row_zero = out[out["Strata_Name"] == "1-4 years"].iloc[0]
    row_real = out[out["Strata_Name"] == "5-14 years"].iloc[0]

    assert row_sup["suppressed"] == True
    assert row_sup["count_imp"] == SUPPRESSED_MIDPOINT   # 5, not 0
    assert row_zero["suppressed"] == False
    assert row_zero["count_imp"] == 0                    # genuine zero preserved
    assert row_real["count_imp"] == 275


# ----- geography -------------------------------------------------------------

def test_tract_geoid_construction():
    assert tract_geoid("6", "1", "400100") == "06001400100"
    assert tract_geoid(6, 1, 400200) == "06001400200"
    assert is_california_tract("06001400100")
    assert not is_california_tract("36001000100")


def test_zip_allocation_splits_by_res_ratio_and_conserves_mass():
    zip_values = pd.DataFrame({"ZIP_Code": ["90001"], "deaths": [100.0]})
    crosswalk = pd.DataFrame({
        "zip": ["90001", "90001"],
        "geoid": ["06037200100", "06037200200"],
        "res_ratio": [0.7, 0.3],
    })
    matched, unmatched = allocate_zip_to_tract(
        zip_values, crosswalk, value_col="deaths"
    )
    assert len(unmatched) == 0
    assert matched["deaths"].sum() == pytest.approx(100.0)  # mass conserved
    assert set(matched["deaths"].round(1)) == {70.0, 30.0}


def test_zip_allocation_flags_unmatched_zip():
    zip_values = pd.DataFrame({"ZIP_Code": ["99999"], "deaths": [50.0]})
    crosswalk = pd.DataFrame({
        "zip": ["90001"], "geoid": ["06037200100"], "res_ratio": [1.0],
    })
    matched, unmatched = allocate_zip_to_tract(
        zip_values, crosswalk, value_col="deaths"
    )
    assert len(matched) == 0
    assert len(unmatched) == 1        # never silently dropped
    assert unmatched.iloc[0]["ZIP_Code"] == "99999"


# ----- three-code suppression ------------------------------------------------

def _write_deaths(rows: pd.DataFrame) -> str:
    import tempfile
    for col in ["Geography_Type", "Cause_Desc", "ICD_Revision",
                "Annotation_Desc", "Data_Revision_Date"]:
        if col not in rows:
            rows[col] = ""
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
    rows.to_csv(f.name, index=False)
    return f.name


def test_three_annotation_codes_classified():
    from lib.deaths import read_deaths
    import os
    rows = pd.DataFrame({
        "Year": pd.array([2024, 2024, 2024, 2024], dtype="Int64"),
        "ZIP_Code": ["90001"] * 4,
        "Strata": ["Age"] * 4,
        "Strata_Name": ["5-14 years", "15-24 years", "25-34 years", "35-44 years"],
        "Cause": ["ALL"] * 4,
        "Count": ["", "", "", "42"],
        "Annotation_Code": ["1", "S", "2", ""],
    })
    path = _write_deaths(rows)
    out = read_deaths(path)
    os.unlink(path)
    kind = dict(zip(out["Strata_Name"], out["suppress_kind"]))
    imp = dict(zip(out["Strata_Name"], out["count_imp"]))
    assert kind["5-14 years"] == "small"          # code 1
    assert kind["15-24 years"] == "small"         # code S
    assert kind["25-34 years"] == "complementary" # code 2
    assert kind["35-44 years"] == ""
    assert imp["5-14 years"] == SUPPRESSED_MIDPOINT
    assert imp["15-24 years"] == SUPPRESSED_MIDPOINT
    assert pd.isna(imp["25-34 years"])            # code 2 NOT midpoint-imputed
    assert imp["35-44 years"] == 42


def test_complementary_reconstruction_recovers_single_unknown():
    from lib.deaths import read_deaths, reconstruct_complementary
    import os
    # Total = 100. Two age cells visible (30, 45), one small-number (imp 5),
    # one complementary. Recoverable = 100 - 30 - 45 - 5 = 20.
    rows = pd.DataFrame({
        "Year": pd.array([2024] * 5, dtype="Int64"),
        "ZIP_Code": ["90001"] * 5,
        "Strata": ["Total Population", "Age", "Age", "Age", "Age"],
        "Strata_Name": ["Total Population", "5-14 years", "15-24 years",
                        "25-34 years", "35-44 years"],
        "Cause": ["ALL"] * 5,
        "Count": ["100", "30", "45", "", ""],
        "Annotation_Code": ["", "", "", "1", "2"],
    })
    path = _write_deaths(rows)
    out = reconstruct_complementary(read_deaths(path))
    os.unlink(path)
    comp = out[out["Strata_Name"] == "35-44 years"].iloc[0]
    assert comp["reconstructed"] == True
    assert comp["count_imp"] == 20     # 100 - 30 - 45 - 5


def test_combined_band_weights_sum_to_one():
    from lib.mortality import STANDARD_WEIGHTS_COMBINED, COMBINED_BANDS
    assert len(COMBINED_BANDS) == 10
    assert sum(STANDARD_WEIGHTS_COMBINED.values()) == pytest.approx(1.0, abs=1e-12)


def test_combined_infant_weight_equals_sum_of_parts():
    from lib.mortality import STANDARD_WEIGHTS_COMBINED
    from lib.standard_population import STANDARD_POPULATION_2000, STANDARD_POPULATION_TOTAL
    expected = (STANDARD_POPULATION_2000["Under 1 year"]
                + STANDARD_POPULATION_2000["1-4 years"]) / STANDARD_POPULATION_TOTAL
    assert STANDARD_WEIGHTS_COMBINED["0-4 years"] == pytest.approx(expected)
