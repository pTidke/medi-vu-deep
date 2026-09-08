"""
The public CSV is a contract. These pin the parts of it a reader would rely
on without checking: one row per area, the rank interval intact and ordered,
access in the unit the site prints, and the guard refusing the table when any
of that fails.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from pipelines.run_export_web import TABLE_COLUMNS, build_table, check_table


def _frames():
    unc = pd.DataFrame({
        "geo_id": ["90001", "90002", "90003"],
        "rank_median": [2, 1, np.nan],
        "rank_p05": [1, 1, np.nan],
        "rank_p95": [3, 2, np.nan],
        "rank_width": [2, 1, np.nan],
        "prob_worst_decile": [0.4, 0.9, np.nan],
    })
    comp = pd.DataFrame({
        "geo_id": [90001, 90002, 90003],          # ints on purpose
        "population": [1000, 2000, 30],
        "low_reliability": [False, False, np.nan],
        "rank_equal": [2, 1, np.nan],
    })
    supply = pd.DataFrame({
        "geo_id": ["90001", "90002"],
        "access_primary_care": [0.0021234, 0.0010001],
        "access_safety_net": [0.0002755, 0.0000031],
    })
    places = pd.DataFrame({
        "geo_id": ["90001", "90002", "90003", "99999"],
        "copd_pct": [5.55, 6.0, 7.0, 1.0], "diabetes_pct": [10.0, 11.0, 12.0, 1.0],
        "chd_pct": [6.0, 6.5, 7.5, 1.0], "no_checkup_pct": [1, 2, 3, 4],
    })
    barriers = pd.DataFrame({
        "geo_id": ["90001", "90002", "90003"],
        "uninsured_pct": [5.0, 6.0, 7.0], "no_vehicle_pct": [3.0, 4.0, 5.0],
        "uninsured_pct_se": [1, 1, 1],
    })
    mort = pd.DataFrame({"geo_id": ["90001", "90002"], "asmr_per_100k": [700.04, 900.0]})
    hot = pd.DataFrame({"geo_id": ["90001", "90002"], "consensus": ["hot", None],
                        "cluster": ["hot", "hot"], "gi_star": [3.0, 1.0]})
    names = pd.DataFrame({"geo_id": ["90001", "90002", "90003"],
                          "label": ["A", "B", "C"], "county": ["X", "X", "Y"]})
    return comp, unc, supply, places, barriers, mort, hot, names


def test_one_row_per_area_in_published_column_order():
    t = build_table(*_frames())
    assert len(t) == 3
    assert t["geo_id"].tolist() == ["90002", "90001", "90003"]   # worst first, unscored last
    assert list(t.columns) == [c for c in TABLE_COLUMNS if c in t.columns]
    assert "no_checkup_pct" not in t.columns and "gi_star" not in t.columns
    assert "consensus" not in t.columns
    by_id = t.set_index("geo_id")["cluster"]
    assert by_id["90001"] == "hot" and pd.isna(by_id["90002"])   # untested stays empty
    check_table(t, n_expected=3)


def test_units_and_types_match_the_site():
    t = build_table(*_frames()).set_index("geo_id")
    assert t.loc["90001", "access_primary_care"] == pytest.approx(212.3)   # per 100k, 1 dp
    assert t.loc["90001", "access_safety_net"] == pytest.approx(27.55)
    assert t.loc["90001", "copd_pct"] == 5.6
    assert t["population"].dtype.name == "Int64"
    assert t["low_reliability"].dtype == bool
    assert bool(t.loc["90003", "low_reliability"]) is True          # unknown -> flagged
    assert pd.isna(t.loc["90003", "rank_median"])                   # unscored stays empty


def test_guard_refuses_a_table_that_is_not_the_table():
    t = build_table(*_frames())
    with pytest.raises(ValueError, match="rows"):
        check_table(t, n_expected=4)
    with pytest.raises(ValueError, match="duplicate"):
        check_table(pd.concat([t, t.iloc[:1]]), n_expected=4)
    with pytest.raises(ValueError, match="missing"):
        check_table(t.drop(columns=["rank_p05"]), n_expected=3)
    bad = t.copy()
    bad.loc[bad["geo_id"] == "90001", "prob_worst_decile"] = 1.2
    with pytest.raises(ValueError, match="prob_worst_decile"):
        check_table(bad, n_expected=3)
    bad = t.copy()
    bad.loc[bad["geo_id"] == "90001", "rank_p05"] = 3
    with pytest.raises(ValueError, match="ordered"):
        check_table(bad, n_expected=3)
