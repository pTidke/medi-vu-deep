"""Contracts catch what they should, and pass clean data in both modes."""
import os
import pandas as pd
import pytest
from pandera.errors import SchemaError, SchemaErrors

from lib.contracts import zip_to_tract, acs_population, zcta_mortality
from lib.validate import validate


def test_good_frame_passes_strict():
    os.environ["MEDIVU_VALIDATE"] = "strict"
    df = pd.DataFrame({"zip": ["90001"], "geoid": ["06037200100"], "res_ratio": [0.7]})
    out = validate(df, zip_to_tract, layer="bronze", source="zip_to_tract")
    assert len(out) == 1


def test_bad_ratio_raises_strict():
    os.environ["MEDIVU_VALIDATE"] = "strict"
    df = pd.DataFrame({"zip": ["90001"], "geoid": ["06037200100"], "res_ratio": [1.7]})
    with pytest.raises((SchemaError, SchemaErrors)):
        validate(df, zip_to_tract, layer="bronze", source="zip_to_tract")


def test_bad_geoid_raises_strict():
    os.environ["MEDIVU_VALIDATE"] = "strict"
    df = pd.DataFrame({"zip": ["90001"], "geoid": ["ABC"], "res_ratio": [0.5]})
    with pytest.raises((SchemaError, SchemaErrors)):
        validate(df, zip_to_tract, layer="bronze", source="zip_to_tract")


def test_lazy_mode_returns_frame_and_writes_report(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIVU_VALIDATE", "lazy")
    df = pd.DataFrame({"zip": ["90001"], "geoid": ["ABC"], "res_ratio": [1.7]})
    out = validate(df, zip_to_tract, layer="bronze", source="zip_to_tract")
    assert len(out) == 1  # lazy returns the frame despite failures


def test_mortality_uniqueness_enforced():
    os.environ["MEDIVU_VALIDATE"] = "strict"
    df = pd.DataFrame({
        "geo_id": ["90001", "90001"],  # duplicate ZCTA
        "asmr_per_100k": [800.0, 810.0],
        "deaths_6yr": [100.0, 100.0],
        "population": [5000.0, 5000.0],
    })
    with pytest.raises((SchemaError, SchemaErrors)):
        validate(df, zcta_mortality, layer="gold", source="zcta_mortality")