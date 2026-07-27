"""
Attach a human-readable name to every ZCTA.

    python pipelines/run_placenames.py

Writes data/gold/zcta_names.parquet: [geo_id, place, county, label, name_source].

WHY THIS IS A PIPELINE STAGE AND NOT A LOOKUP TABLE
The name depends on the population-weighted centroid, which depends on the
tract-to-ZCTA crosswalk and the Centers of Population file. If either changes,
the names have to change with them. Hand-maintaining a ZIP-to-town CSV would
drift silently the first time a boundary moved, and a wrong town name is the
kind of error a reader spots before any of the statistics.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib.contracts import zcta_names
from lib.validate import validate

GOLD = ROOT / "data" / "gold"


def main() -> int:
    os.environ.setdefault("MEDIVU_VALIDATE", "strict")
    data_root = Path(os.environ.get("MEDIVU_DATA",
                                    Path.home() / "Downloads" / "datasets"))

    import geopandas as gpd
    from lib.placenames import build_zcta_names
    from lib.spatial import build_tract_zcta, build_zcta_centroids

    place_shp = data_root / "tl_2025_06_place" / "tl_2025_06_place.shp"
    if not place_shp.exists():
        print(f"missing {place_shp}\n"
              f"  download TIGER places for California:\n"
              f"  https://www2.census.gov/geo/tiger/TIGER2025/PLACE/tl_2025_06_place.zip")
        return 2

    tract_zcta = build_tract_zcta(
        str(data_root / "tl_2025_us_zcta520/tl_2025_us_zcta520.shp"),
        str(data_root / "CenPop2020_Mean_TR.txt"),
    )
    centroids = build_zcta_centroids(
        str(data_root / "CenPop2020_Mean_TR.txt"), tract_zcta)

    print("naming ZCTAs by the place containing their population-weighted centroid...")
    names = build_zcta_names(
        centroids,
        gpd.read_file(place_shp),
        gpd.read_file(data_root / "tl_2025_us_county" / "tl_2025_us_county.shp"),
    )
    names = validate(names, zcta_names, layer="gold", source="zcta_names")

    GOLD.mkdir(parents=True, exist_ok=True)
    out = GOLD / "zcta_names.parquet"
    names.to_parquet(out, index=False)

    counts = names["name_source"].value_counts().to_dict()
    print(f"\nwrote {out}  ({len(names):,} ZCTAs)")
    print(f"  inside a place  {counts.get('inside', 0):>5}")
    print(f"  near a place    {counts.get('near', 0):>5}   "
          f"(unincorporated; labelled 'near X')")
    print(f"  county only     {counts.get('county', 0):>5}   "
          f"(no place within 10km)")
    print(f"  distinct counties {names['county'].nunique()}")
    print("\nsamples:")
    for _, r in names.sample(6, random_state=0).iterrows():
        print(f"  {r.geo_id}  {r.label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
