"""
Pandera contracts for every layer boundary: bronze sources on read, and each
gold table on write. A schema drift, a bad key, or an out-of-range value fails
loudly at the boundary instead of silently corrupting a downstream join or rate.

The gold contracts were added after an audit found the layer unguarded. Only
zcta_mortality had one; supply, composite, uncertainty and hotspots wrote
whatever they computed. That is how two zero-population ZCTAs reached the
published ranking at 4th worst in California — nothing between the maths and
the parquet file asked whether the numbers were possible.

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

# ---- supply (silver: provider and site counts by ZIP) -----------------------

#: Both supply loaders reduce to the same two columns, so they share a contract.
#: This boundary was previously unguarded — including the 11GB NPPES scan, the
#: most expensive and least re-runnable step in the pipeline, where a silent
#: upstream column rename would have surfaced as a quietly emptier supply layer
#: rather than as an error.
supply_by_zip = DataFrameSchema(
    {
        "zip5": Column(str, _zip5, nullable=False),
        # Capacity is a site or provider count: a positive integer. Zero would
        # mean the groupby emitted a row for a ZIP with nothing in it.
        "capacity": Column(
            float, Check.greater_than(0), nullable=False, coerce=True,
        ),
    },
    strict=False,
    unique=["zip5"],     # one row per ZIP, or a downstream join fans out
    name="supply_by_zip",
)


#: HCAI Primary Care Clinic Annual Utilization, reduced to what the supply
#: model needs. Unlike NPPES and HRSA this source carries its own coordinates,
#: so these rows are never placed at a ZCTA centroid — the accessibility model
#: routes from the clinic's actual location.
hcai_clinic = DataFrameSchema(
    {
        "fac_no": Column(str, nullable=False),
        "zip5": Column(str, _zip5, nullable=False),
        # California's bounding box. A transposed lat/lon pair, or a row where
        # the geocoder gave up and returned zeros, lands outside it — and a
        # clinic at (0, 0) would be routed from the Gulf of Guinea.
        "longitude": Column(float, Check.in_range(-125.0, -114.0), nullable=False),
        "latitude": Column(float, Check.in_range(32.0, 42.5), nullable=False),
        # Primary-care provider FTE: salaried + contract + volunteer.
        "capacity": Column(float, Check.greater_than(0), nullable=False),
        "encounters": Column(float, _nonneg, nullable=True),
        "fqhc": Column(bool, nullable=False),
    },
    strict=False,
    unique=["fac_no"],
    name="hcai_clinic",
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
        # A margin is a spread and cannot be negative. It can legitimately be
        # zero, on a fully controlled estimate, and the ACS sentinel codes for
        # "not computable" are turned into NaN before they reach here — read
        # as numbers they are large negative margins, and a negative margin
        # squared is a large positive variance that would dominate every
        # root-sum-square it entered.
        # coerce: the API returns whole-number margins, so pandas infers
        # int64. A margin is a float whether or not its published value
        # happens to be integral.
        "no_vehicle_moe": Column(float, _nonneg, nullable=True, coerce=True),
        "hh_denom_moe": Column(float, _nonneg, nullable=True, coerce=True),
    },
    strict=False,
    name="acs_no_vehicle",
)


zcta_barriers = DataFrameSchema(
    {
        "geo_id": Column(str, _zcta5, nullable=False),
        "uninsured_pct": Column(float, _pct_0_100, nullable=True),
        "no_vehicle_pct": Column(float, _pct_0_100, nullable=True),
        # Standard errors derived from the published 90% margins, in
        # percentage points. Bounded at 100 because that is the scale itself:
        # anything beyond it is arithmetic gone wrong, not a wide estimate.
        #
        # The bound started at 50 and immediately caught a legitimate value —
        # ZCTA 92136 has fifteen people in the coverage universe and a standard
        # error of 56.7 points, which is not a bug but a survey estimate on a
        # base of fifteen. The median across ZCTAs is 0.78 and the 99th
        # percentile 5.15; three areas make up the tail, and all three are
        # already flagged low-reliability on population grounds.
        "uninsured_pct_se": Column(float, Check.in_range(0, 100), nullable=True),
        "no_vehicle_pct_se": Column(float, Check.in_range(0, 100), nullable=True),
    },
    strict=False,
    unique=["geo_id"],
    name="zcta_barriers",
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
        # Nullable on purpose. A ZCTA with no resident population in any age
        # band has no rate, and the honest value is NaN. This column was
        # nullable=False, which forbade that and forced the degenerate case to
        # be written as 0.0 — the best mortality rate on the scale. Two
        # zero-population ZCTAs (an airport and a studio backlot) rode that
        # 0.0 into the published ranking at 4th worst in California.
        "asmr_per_100k": Column(float, _nonneg, nullable=True),
        "deaths_pooled": Column(float, _nonneg, nullable=False, coerce=True),
        "population": Column(float, _nonneg, nullable=False, coerce=True),
        "low_reliability": Column(bool, nullable=False),
    },
    strict=False,
    unique=["geo_id"],   # one row per ZCTA
    name="zcta_mortality",
)


# ---- gold outputs (the rest of the layer) -----------------------------------

zcta_supply = DataFrameSchema(
    {
        "geo_id": Column(str, _zcta5, nullable=False),
        # E2SFCA ratios: providers per person, so a small positive number.
        # Nullable because a ZCTA with no population has no demand to divide by.
        "access_primary_care": Column(float, _nonneg, nullable=True),
        "access_safety_net": Column(float, _nonneg, nullable=True),
    },
    strict=False,
    unique=["geo_id"],
    name="zcta_supply",
)


def _scores_and_ranks(*schemes: str) -> dict:
    """score_x in [0,1] and rank_x >= 1, for each weighting scheme."""
    cols = {}
    for s in schemes:
        cols[f"score_{s}"] = Column(float, _ratio_0_1, nullable=True)
        cols[f"rank_{s}"] = Column(float, Check.greater_than_or_equal_to(1),
                                   nullable=True, coerce=True)
    return cols


zcta_composite = DataFrameSchema(
    {
        "geo_id": Column(str, _zcta5, nullable=False),
        "population": Column(float, _nonneg, nullable=False, coerce=True),
        "low_reliability": Column(bool, nullable=False),
        **_scores_and_ranks("equal", "pca", "expert"),
    },
    strict=False,
    unique=["geo_id"],
    name="zcta_composite",
)


#: rank_p05 <= rank_median <= rank_p95, or the whole interval is absent.
#:
#: This is the one property the published figure actually promises: a median
#: sitting inside its own interval. Cheap to check, and it is the shape a
#: regression in the percentile maths would break first.
_interval_ordered = Check(
    lambda df: (
        df["rank_median"].isna()
        | ((df["rank_p05"] <= df["rank_median"]) & (df["rank_median"] <= df["rank_p95"]))
    ),
    name="rank_interval_ordered",
    error="rank_p05 <= rank_median <= rank_p95 is violated",
)

#: An interval that is present must be present in every column, and absent in
#: every column when it is absent. A row with a median but no bounds would
#: render as a confident point estimate, which is the claim this whole project
#: exists to avoid making.
_interval_complete = Check(
    lambda df: (
        df[["rank_median", "rank_p05", "rank_p95", "rank_width",
            "prob_worst_decile"]].isna().nunique(axis=1) == 1
    ),
    name="rank_interval_all_or_nothing",
    error="a ZCTA has some interval columns populated and others null",
)

zcta_uncertainty = DataFrameSchema(
    {
        "geo_id": Column(str, _zcta5, nullable=False),
        "rank_median": Column(float, Check.greater_than_or_equal_to(1), nullable=True),
        "rank_p05": Column(float, Check.greater_than_or_equal_to(1), nullable=True),
        "rank_p95": Column(float, Check.greater_than_or_equal_to(1), nullable=True),
        "rank_width": Column(float, _nonneg, nullable=True),
        "prob_worst_decile": Column(float, _ratio_0_1, nullable=True),
        "population": Column(float, _nonneg, nullable=False, coerce=True),
        "low_reliability": Column(bool, nullable=False),
    },
    checks=[_interval_ordered, _interval_complete],
    strict=False,
    unique=["geo_id"],
    name="zcta_uncertainty",
)


#: A ZCTA's human-readable label. Deliberately NOT unique: two ZCTAs in the same
#: town share a name, which is exactly why the name may never be used as a key.
#: geo_id stays the identity.
zcta_names = DataFrameSchema(
    {
        "geo_id": Column(str, _zcta5, nullable=False),
        "place": Column(str, nullable=True),
        "county": Column(str, nullable=True),
        "label": Column(str, Check.str_length(min_value=1), nullable=False),
        "name_source": Column(str, Check.isin(["inside", "near", "county"]),
                              nullable=False),
    },
    strict=False,
    unique=["geo_id"],
    name="zcta_names",
)


_CLUSTER_CLASSES = ["hot", "cold", "none"]

zcta_hotspots = DataFrameSchema(
    {
        "geo_id": Column(str, _zcta5, nullable=False),
        "gi_star": Column(float, nullable=False),
        "p_adjusted": Column(float, _ratio_0_1, nullable=False),
        # The single-k answer and the label that survived every k. Both are
        # classifications, so an unexpected string is a bug, not a new category.
        "cluster": Column(str, Check.isin(_CLUSTER_CLASSES), nullable=False),
        "consensus": Column(str, Check.isin(_CLUSTER_CLASSES), nullable=False),
        "n_hot": Column(int, _nonneg, nullable=False, coerce=True),
        "n_cold": Column(int, _nonneg, nullable=False, coerce=True),
    },
    strict=False,
    unique=["geo_id"],
    name="zcta_hotspots",
)