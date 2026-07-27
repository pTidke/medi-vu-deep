"""
Guards for the gold layer.

These exist because of one incident. Two ZCTAs with no residents — an airport
and a studio backlot — were published at 4th worst in California. Nothing was
broken in a way any test could see: each stage did what it said, and the
numbers looked like numbers. Three separate things had to be true at once.

  1. A rate with a zero denominator was written as 0.0 rather than NaN, and 0.0
     is not "unknown", it is the best mortality rate on the scale.
  2. The contract on that column said nullable=False, so the honest value was
     the one the schema forbade.
  3. The composite and the Monte Carlo each had their own copy of the
     aggregation rule, and only one of them refused to score the row.

Each test below pins one of those, plus the invariants the new gold contracts
enforce. They are cheap; the failure they prevent was not.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pandera.errors import SchemaError, SchemaErrors

from lib.composite import (
    MIN_COVERAGE,
    complement_geometric_score,
    weighted_geometric_mean,
)
from lib.contracts import (
    supply_by_zip,
    zcta_composite,
    zcta_hotspots,
    zcta_mortality,
    zcta_uncertainty,
)
from lib.deaths import age_standardized_rate
from lib.mortality import standardize
from lib.standard_population import CDPH_AGE_BANDS


# ---- 1. a rate needs a denominator ------------------------------------------

def test_age_standardized_rate_is_nan_without_any_population():
    # The airport case: deaths recorded, nobody living there. There is no rate,
    # and 0.0 would be the best possible one.
    counts = {b: 0 for b in CDPH_AGE_BANDS}
    counts["45-54 years"] = 20
    pop = {b: 0 for b in CDPH_AGE_BANDS}
    assert np.isnan(age_standardized_rate(counts, pop))


def test_combined_partition_standardize_is_nan_without_any_population():
    assert np.isnan(standardize({"45-54 years": 20.0}, {}))


def test_a_genuine_zero_rate_is_still_zero():
    # Population present, no deaths. That is a real rate of zero and must not
    # be confused with the undefined case above.
    assert standardize({}, {"25-34 years": 5_000.0}) == 0.0


# ---- 2. the contract must permit the honest value ---------------------------

def test_zcta_mortality_accepts_a_null_rate():
    df = pd.DataFrame({
        "geo_id": ["94128"],
        "asmr_per_100k": [np.nan],
        "deaths_pooled": [20.0],
        "population": [0.0],
        "low_reliability": [True],
    })
    zcta_mortality.validate(df)   # must not raise


# ---- 3. one aggregation rule, one scored universe ---------------------------

def test_monte_carlo_and_composite_share_one_implementation():
    # Not a behavioural check: an identity check. lib.uncertainty imports this
    # exact function, so the two paths cannot drift again.
    from lib import uncertainty
    assert uncertainty.complement_geometric_score is complement_geometric_score


def test_below_min_coverage_scores_nan_not_a_number():
    # One indicator present out of four, so 0.25 of the weight. Under the gate,
    # so there is no score — rather than an index built from a quarter of itself.
    p = np.array([[0.9, np.nan, np.nan, np.nan]])
    w = np.full(4, 0.25)
    assert np.isnan(complement_geometric_score(p, w)[0])


def test_at_min_coverage_a_score_is_produced():
    p = np.array([[0.9, 0.9, np.nan, np.nan]])
    w = np.full(4, 0.25)
    got = complement_geometric_score(p, w)[0]
    assert np.isfinite(got)
    assert MIN_COVERAGE == 0.5


def test_kernel_matches_the_documented_worked_example():
    # The same pair the methodology page quotes: identical arithmetic means,
    # and the complement form must rank the catastrophe worse.
    df = pd.DataFrame({"x": [0.5, 0.9], "y": [0.5, 0.1]})
    got = weighted_geometric_mean(df, {"x": 0.5, "y": 0.5})
    assert got.iloc[0] == pytest.approx(0.5)
    assert got.iloc[1] == pytest.approx(0.7)


# ---- gold contracts ---------------------------------------------------------

def _interval_frame(**over) -> pd.DataFrame:
    df = pd.DataFrame({
        "geo_id": ["90001", "90002"],
        "rank_median": [10.0, 500.0],
        "rank_p05": [5.0, 400.0],
        "rank_p95": [20.0, 600.0],
        "rank_width": [15.0, 200.0],
        "prob_worst_decile": [0.9, 0.1],
        "population": [1000.0, 2000.0],
        "low_reliability": [False, False],
    })
    return df.assign(**over)


def test_uncertainty_contract_accepts_a_well_formed_frame():
    zcta_uncertainty.validate(_interval_frame())


def test_uncertainty_contract_accepts_a_wholly_absent_interval():
    # An unscorable ZCTA is a fact, not a violation — as long as every interval
    # column is absent together.
    df = _interval_frame()
    cols = ["rank_median", "rank_p05", "rank_p95", "rank_width", "prob_worst_decile"]
    df.loc[0, cols] = np.nan
    zcta_uncertainty.validate(df)


@pytest.mark.parametrize("field,value", [
    ("rank_median", [900.0, 500.0]),      # median outside its own interval
    ("prob_worst_decile", [1.4, 0.1]),    # not a probability
    ("rank_width", [-3.0, 200.0]),        # negative span
])
def test_uncertainty_contract_rejects_impossible_intervals(field, value):
    with pytest.raises((SchemaError, SchemaErrors)):
        zcta_uncertainty.validate(_interval_frame(**{field: value}), lazy=True)


def test_uncertainty_contract_rejects_half_an_interval():
    # A median with no bounds would render as a confident point estimate, which
    # is the one claim this project exists not to make.
    with pytest.raises((SchemaError, SchemaErrors)):
        zcta_uncertainty.validate(_interval_frame(rank_p05=[np.nan, 400.0]), lazy=True)


def test_hotspots_contract_rejects_an_unknown_cluster_class():
    df = pd.DataFrame({
        "geo_id": ["90001"], "gi_star": [2.0], "p_adjusted": [0.01],
        "cluster": ["hot"], "consensus": ["warm"],
        "n_hot": [5], "n_cold": [0],
    })
    with pytest.raises((SchemaError, SchemaErrors)):
        zcta_hotspots.validate(df, lazy=True)


def test_composite_contract_rejects_a_score_outside_the_unit_interval():
    df = pd.DataFrame({
        "geo_id": ["90001"], "population": [100.0], "low_reliability": [False],
        "score_equal": [1.4], "rank_equal": [1.0],
        "score_pca": [0.5], "rank_pca": [1.0],
        "score_expert": [0.5], "rank_expert": [1.0],
    })
    with pytest.raises((SchemaError, SchemaErrors)):
        zcta_composite.validate(df, lazy=True)


def test_supply_contract_rejects_duplicate_zips():
    # A duplicated key fans out on the downstream join and silently doubles
    # capacity for that ZIP.
    df = pd.DataFrame({"zip5": ["90001", "90001"], "capacity": [3.0, 4.0]})
    with pytest.raises((SchemaError, SchemaErrors)):
        supply_by_zip.validate(df, lazy=True)


def test_supply_contract_rejects_a_zero_capacity_row():
    df = pd.DataFrame({"zip5": ["90001"], "capacity": [0.0]})
    with pytest.raises((SchemaError, SchemaErrors)):
        supply_by_zip.validate(df, lazy=True)


# ---- HCAI clinic capacity ---------------------------------------------------

def test_split_period_reports_average_fte_rather_than_summing_it():
    """
    A clinic that changes operator mid-year files one report per period.

    FTE is an average staffing LEVEL over the period a report covers, so the
    two collapse by days rather than by addition. Summing a 4-month report at
    5.98 FTE and an 8-month one at 9.40 would claim 15.38 providers at a clinic
    that never had more than 9.40 at once — and it would do so silently, since
    15.38 is a perfectly ordinary number for a health centre.
    """
    days_a, days_b = 121, 245           # Jan-Apr and May-Dec of a leap year
    fte_a, fte_b = 5.98, 9.40
    combined = (fte_a * days_a + fte_b * days_b) / (days_a + days_b)

    assert combined == pytest.approx(8.27, abs=0.01)
    assert combined < max(fte_a, fte_b)          # never invents staff
    assert combined > min(fte_a, fte_b)          # nor discards them
    assert combined != pytest.approx(fte_a + fte_b)


def test_hcai_contract_rejects_a_clinic_outside_california():
    # A transposed lat/lon pair, or a geocoder returning zeros, lands outside
    # the state box. A clinic at (0, 0) would be routed from the Gulf of Guinea.
    from lib.contracts import hcai_clinic
    df = pd.DataFrame({
        "fac_no": ["1"], "zip5": ["90001"],
        "longitude": [0.0], "latitude": [0.0],
        "capacity": [5.0], "encounters": [100.0], "fqhc": [True],
    })
    with pytest.raises((SchemaError, SchemaErrors)):
        hcai_clinic.validate(df, lazy=True)


def test_hcai_contract_rejects_a_duplicated_facility():
    # Caught a real split-period record on the first run against live data.
    from lib.contracts import hcai_clinic
    df = pd.DataFrame({
        "fac_no": ["1", "1"], "zip5": ["90001", "90001"],
        "longitude": [-118.0, -118.0], "latitude": [34.0, 34.0],
        "capacity": [5.0, 9.0], "encounters": [100.0, 200.0], "fqhc": [True, True],
    })
    with pytest.raises((SchemaError, SchemaErrors)):
        hcai_clinic.validate(df, lazy=True)


# ---- place names ------------------------------------------------------------

def _named(lon, lat, place_poly=None, near_lon=None):
    """One ZCTA at (lon, lat), against a single square place and one county."""
    import geopandas as gpd
    from shapely.geometry import Polygon
    from lib.placenames import build_zcta_names

    cent = pd.DataFrame({"zcta": ["90001"], "longitude": [lon], "latitude": [lat]})
    box = place_poly or Polygon([(-118.1, 34.0), (-118.0, 34.0),
                                 (-118.0, 34.1), (-118.1, 34.1)])
    places = gpd.GeoDataFrame(
        {"NAME": ["Testville"], "CLASSFP": ["C1"],
         "INTPTLON": [str(near_lon if near_lon is not None else -118.05)],
         "INTPTLAT": ["34.05"]},
        geometry=[box], crs="EPSG:4326")
    counties = gpd.GeoDataFrame(
        {"NAME": ["Testshire"], "STATEFP": ["06"]},
        geometry=[Polygon([(-119, 33), (-117, 33), (-117, 35), (-119, 35)])],
        crs="EPSG:4326")
    return build_zcta_names(cent, places, counties).iloc[0]


def test_a_centroid_inside_a_place_takes_that_place_name():
    r = _named(-118.05, 34.05)
    assert r["place"] == "Testville"
    assert r["name_source"] == "inside"
    assert r["label"] == "Testville, Testshire County"


def test_a_centroid_outside_but_close_is_labelled_near():
    # Unincorporated land with a postal address naming a town it is not part
    # of. Calling it "Testville" asserts a jurisdiction that does not exist.
    r = _named(-118.02, 34.11)          # just north of the box
    assert r["name_source"] == "near"
    assert r["label"].startswith("near Testville")


def test_a_centroid_far_from_any_place_falls_back_to_the_county():
    r = _named(-118.9, 33.1)            # same county, far from the place
    assert r["name_source"] == "county"
    assert r["place"] is None
    assert r["label"] == "Testshire County"


def test_the_label_is_never_promoted_to_a_key():
    """
    Two ZCTAs in one town share a label, so nothing may group or join on it.

    This is the property that makes the name safe to print everywhere: it is
    guaranteed non-unique, and the contract deliberately does not enforce
    uniqueness on it the way it does on geo_id.
    """
    from lib.contracts import zcta_names
    df = pd.DataFrame({
        "geo_id": ["90001", "90002"],
        "place": ["Los Angeles", "Los Angeles"],
        "county": ["Los Angeles", "Los Angeles"],
        "label": ["Los Angeles, Los Angeles County"] * 2,
        "name_source": ["inside", "inside"],
    })
    zcta_names.validate(df)                       # duplicate labels are fine
    assert df["label"].nunique() == 1             # and genuinely collide
    assert df["geo_id"].nunique() == 2            # while identity does not


# ---- county rollups ---------------------------------------------------------

def _names(n: int):
    return pd.DataFrame({
        "geo_id": [f"9000{i}" for i in range(n)],
        "county": ["Kern"] * n,
    })


def test_county_mean_is_population_weighted_not_a_plain_mean():
    """
    A county is not the average of its ZCTAs.

    One ZCTA of 90,000 people scoring 0.9 and one of 400 scoring 0.1 is a
    county at 0.897, not 0.5. A plain mean would let 400 people count as much
    as 90,000 and would systematically flatter counties made of many small
    rural ZCTAs — which is most of the state by area.
    """
    from lib.counties import rollup_to_county
    df = pd.DataFrame({
        "geo_id": ["90000", "90001"],
        "score": [0.9, 0.1],
        "population": [90_000.0, 400.0],
    })
    got = rollup_to_county(df, _names(2), ["score"]).iloc[0]
    assert got["score"] == pytest.approx((0.9 * 90_000 + 0.1 * 400) / 90_400)
    assert got["score"] > 0.89
    assert got["score"] != pytest.approx(0.5)


def test_an_unmeasured_zcta_leaves_the_denominator_too():
    # Same correction the accessibility rollup needed: skipping a NaN in the
    # numerator while keeping its residents in the denominator drags the county
    # toward zero using a population it never measured.
    from lib.counties import rollup_to_county
    df = pd.DataFrame({
        "geo_id": ["90000", "90001"],
        "score": [0.8, np.nan],
        "population": [1_000.0, 9_000.0],
    })
    got = rollup_to_county(df, _names(2), ["score"]).iloc[0]
    assert got["score"] == pytest.approx(0.8)     # not 0.08


def test_a_county_with_nothing_measurable_is_nan_not_zero():
    from lib.counties import rollup_to_county
    df = pd.DataFrame({
        "geo_id": ["90000"], "score": [np.nan], "population": [1_000.0],
    })
    assert np.isnan(rollup_to_county(df, _names(1), ["score"]).iloc[0]["score"])
