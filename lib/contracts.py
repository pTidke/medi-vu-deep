"""
Pandera contracts for bronze sources. Each source is validated on read so a
schema drift, a bad key, or an out-of-range value fails loudly at the boundary
instead of silently corrupting a downstream join or rate.

Import style is pandera>=0.20 (the pandera.pandas namespace).

Convention: every contract is a DataFrameSchema. Call validate(df) and let it
raise SchemaError on violation. We prefer explicit, minimal column sets (the
columns the pipeline actually consumes) over exhaustive schemas, so an upstream
file adding a harmless column doesn't break the run. strict=False allows extra
columns; required columns and their checks are enforced.
"""
from __future__ import annotations

import pandera.pandas as pa
from pandera.pandas import Column, Check, DataFrameSchema

# ---- reusable checks --------------------------------------------------------

_zip5 = Check.str_matches(r"^\d{5}$")
_zcta5 = Check.str_matches(r"^\d{5}$")
_geoid11 = Check.str_matches(r"^\d{11}$")
_ca_geoid11 = Check.str_matches(r"^06\d{9}$")
_ratio_0_1 = Check.in_range(0.0, 1.0, include_min=True, include_max=True)
_pct_0_100 = Check.in_range(0.0, 100.0, include_min=True, include_max=True)
_nonneg = Check.greater_than_or_equal_to(0)


# ---- crosswalks -------------------------------------------------------------

zip_to_tract = DataFrameSchema(
    {
        "zip": Column(str, _zip5, nullable=False),
        "geoid": Column(str, _geoid11, nullable=False),
        "res_ratio": Column(float, _ratio_0_1, nullable=False),
    },
    strict=False,
    name="zip_to_tract",
)

hcai_facility = DataFrameSchema(
    {
        "HCAI_ID": Column(str, nullable=False),
        "FACNAME": Column(str, nullable=True),
        "FAC_TYPE_DESCRIPTION": Column(str, nullable=True),
        # CCN and NPI are frequently blank; presence, not completeness, is the check
        "CCN": Column(str, nullable=True),
        "NPI": Column(str, nullable=True),
    },
    strict=False,
    name="hcai_facility",
)


# ---- deaths (post-read, engineered columns present) -------------------------

deaths_raw = DataFrameSchema(
    {
        "Year": Column("Int64", Check.in_range(2019, 2024), nullable=False),
        "ZIP_Code": Column(str, _zip5, nullable=False),
        "Strata": Column(str, Check.isin(["Total Population", "Age", "Gender"])),
        "Strata_Name": Column(str, nullable=True),
        "Cause": Column(str, Check.isin(
            ["ALL", "ALZ", "CAN", "CLD", "DIA", "HOM", "HTD", "HYP",
             "INJ", "LIV", "NEP", "PAR", "PNF", "STK", "SUI"])),
        "count_raw": Column(float, _nonneg, nullable=True, coerce=True),
        "suppress_kind": Column(str, Check.isin(["", "small", "complementary"])),
        "count_imp": Column(float, _nonneg, nullable=True, coerce=True),  # NaN for unrecovered code-2
    },
    strict=False,
    name="deaths_raw",
)


# ---- ACS outputs ------------------------------------------------------------

acs_population = DataFrameSchema(
    {
        "geo_id": Column(str, nullable=False),
        "band": Column(str, nullable=False),
        "population": Column(float, _nonneg, nullable=False, coerce=True),
    },
    strict=False,
    name="acs_population",
)

acs_uninsured = DataFrameSchema(
    {
        "geo_id": Column(str, nullable=False),
        "uninsured_pct": Column(float, _pct_0_100, nullable=True),
    },
    strict=False,
    name="acs_uninsured",
)

acs_no_vehicle = DataFrameSchema(
    {
        "geo_id": Column(str, nullable=False),
        "no_vehicle_pct": Column(float, _pct_0_100, nullable=True),
    },
    strict=False,
    name="acs_no_vehicle",
)


# ---- PLACES -----------------------------------------------------------------

def places_schema(grain: str) -> DataFrameSchema:
    """grain 'zcta' keys on ZCTA5; 'tract' keys on TractFIPS."""
    key = "ZCTA5" if grain == "zcta" else "TractFIPS"
    return DataFrameSchema(
        {
            key: Column(str, nullable=False),
            # prevalence measures are percentages
            "DIABETES_CrudePrev": Column(float, _pct_0_100, nullable=True),
            "CHD_CrudePrev": Column(float, _pct_0_100, nullable=True),
            "COPD_CrudePrev": Column(float, _pct_0_100, nullable=True),
        },
        strict=False,
        name=f"places_{grain}",
    )


# ---- gold output (age-standardized mortality per ZCTA) ----------------------

zcta_mortality = DataFrameSchema(
    {
        "geo_id": Column(str, _zcta5, nullable=False),
        "asmr_per_100k": Column(float, _nonneg, nullable=False),
        "deaths_pooled": Column(float, _nonneg, nullable=False, coerce=True),
        "population": Column(float, _nonneg, nullable=False, coerce=True),
        "low_reliability": Column(bool, nullable=False),
    },
    strict=False,
    unique=["geo_id"],   # one row per ZCTA
    name="zcta_mortality",
)