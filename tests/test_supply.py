"""Tests for the supply loaders: taxonomy classification, filters, ZIP handling."""
import pandas as pd
import pytest

from pipelines.ingest.load_supply import (
    is_primary_care, zip5, load_health_centers,
    _taxonomy_columns, place_at_zcta_centroids,
)


def test_internal_medicine_subspecialties_are_not_primary_care():
    """The distinction that keeps supply from being inflated in hospital areas."""
    assert is_primary_care("207R00000X")       # general internal medicine
    assert not is_primary_care("207RC0000X")   # cardiology
    assert not is_primary_care("207RG0100X")   # gastroenterology


def test_family_medicine_subtypes_are_primary_care():
    assert is_primary_care("207Q00000X")
    assert is_primary_care("207QA0505X")       # adult medicine


def test_pediatric_subspecialties_are_excluded():
    assert is_primary_care("208000000X")       # general pediatrics
    assert not is_primary_care("2080P0006X")   # pediatric hematology/oncology


def test_np_and_pa_whitelist_excludes_non_primary_subtypes():
    assert is_primary_care("363L00000X")     # general NP
    assert is_primary_care("363LF0000X")     # family NP
    assert is_primary_care("363A00000X")     # general PA
    assert not is_primary_care("363LA2100X")  # acute care NP
    assert not is_primary_care("363LN0000X")  # neonatal NP
    assert not is_primary_care("363LP0808X")  # psych/mental health NP
    assert not is_primary_care("363AS0400X")  # surgical PA


def test_non_clinical_taxonomies_rejected():
    assert not is_primary_care("332B00000X")   # DME supplier
    assert not is_primary_care("")
    assert not is_primary_care(None)


def test_zip5_truncates_plus_four():
    s = pd.Series(["93021-1298", "90040-1501", "90019"])
    assert list(zip5(s)) == ["93021", "90040", "90019"]


def test_taxonomy_columns_detected_and_ordered():
    cols = ([f"Healthcare Provider Taxonomy Code_{i}" for i in [1, 2, 10]]
            + [f"Healthcare Provider Primary Taxonomy Switch_{i}" for i in [1, 2, 10]]
            + ["NPI"])
    codes, switches = _taxonomy_columns(cols)
    assert codes[-1].endswith("_10")           # numeric, not lexicographic
    assert len(codes) == len(switches) == 3


def test_taxonomy_columns_raise_when_absent():
    with pytest.raises(ValueError, match="no NPPES taxonomy"):
        _taxonomy_columns(["NPI", "Entity Type Code"])


def test_health_center_filters(tmp_path):
    p = tmp_path / "hc.csv"
    pd.DataFrame({
        "Site State Abbreviation": ["CA", "CA", "NV", "CA"],
        "Site Status Description": ["Active", "Inactive", "Active", "Active"],
        "Health Center Type": ["Federally Qualified Health Center (FQHC)"] * 3
                              + ["Federally Qualified Health Center (FQHC) Look-Alike"],
        "Site Postal Code": ["90001-1234", "90001", "89101", "90002-9999"],
    }).to_csv(p, index=False)

    out = load_health_centers(str(p)).set_index("zip5")
    assert "89101" not in out.index          # out of state
    assert out.loc["90001", "capacity"] == 1  # inactive dropped
    assert "90002" in out.index               # look-alike kept by default

    strict = load_health_centers(str(p), include_lookalikes=False)
    assert "90002" not in set(strict["zip5"])


def test_place_at_centroids_drops_unmatched_zips(capsys):
    supply = pd.DataFrame({"zip5": ["90001", "99999"], "capacity": [5, 3]})
    cents = pd.DataFrame({"zcta": ["90001"], "longitude": [-118.2],
                          "latitude": [33.97]})
    out = place_at_zcta_centroids(supply, cents)
    assert len(out) == 1
    assert out.iloc[0]["zip5"] == "90001"
    assert "no ZCTA centroid" in capsys.readouterr().out
