"""
Assemble the map layer: join every gold table to ZCTA geometry, write GeoJSON.

    python pipelines/run_tiles.py
    tippecanoe -o data/tiles/medivu.pmtiles \\
        -l zcta -Z4 -z12 \\
        --detect-shared-borders --simplification=4 \\
        --drop-densest-as-needed \\
        data/tiles/zcta.geojson

WHAT THE DEFAULT LAYER SHOWS, AND WHY
The map's primary fill is prob_worst_decile, not the point rank. The Monte Carlo
put a ~220-rank uncertainty band on most ZCTAs, so a choropleth of point ranks
would display a precision the analysis does not support. prob_worst_decile is the
quantity that actually survived scrutiny: the share of draws in which a ZCTA lands
in the worst 10%. Point rank and the individual indicators stay available as
toggles, but they are not the default view.

ZCTAs with no composite score are kept in the output with null values rather than
dropped, so the map can render them explicitly as "no data" instead of showing
holes a reader would mistake for water or for good outcomes.

Access is converted to per-100k here rather than in the frontend. 0.0023
providers per person is unreadable; 230 per 100k is not.

ON SIMPLIFICATION
No geometry simplification is done in Python. geopandas .simplify() is not
topology-aware, so adjacent ZCTAs drift apart and the choropleth develops hairline
gaps along every shared border. tippecanoe's --detect-shared-borders simplifies
shared edges identically on both sides, which is what you want. The intermediate
GeoJSON is therefore large; that is fine, it is a build artifact.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

GOLD = ROOT / "data" / "gold"
TILES = ROOT / "data" / "tiles"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--simplify", type=float, default=0.0,
                    help="degrees; leave at 0 and let tippecanoe do it")
    args = ap.parse_args()

    import geopandas as gpd

    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))

    # ---- geometry ----------------------------------------------------------
    shp = data_root / "tl_2025_us_zcta520" / "tl_2025_us_zcta520.shp"
    print(f"reading {shp.name}...")
    gdf = gpd.read_file(shp)
    key = "ZCTA5CE20" if "ZCTA5CE20" in gdf.columns else "ZCTA5CE10"
    gdf = gdf[[key, "geometry"]].rename(columns={key: "geo_id"})
    gdf["geo_id"] = gdf["geo_id"].astype(str).str.zfill(5)
    gdf = gdf[gdf["geo_id"].between("90001", "96162")].copy()
    print(f"  California ZCTA polygons: {len(gdf):,}")

    if args.simplify > 0:
        gdf["geometry"] = gdf.geometry.simplify(args.simplify, preserve_topology=True)
        print(f"  simplified at {args.simplify} degrees")

    # ---- attributes --------------------------------------------------------
    def read(name):
        p = GOLD / name
        if not p.exists():
            print(f"  missing {name}, skipping")
            return None
        return pd.read_parquet(p)

    comp = read("zcta_composite.parquet")
    unc = read("zcta_composite_uncertainty_full.parquet")
    supply = read("zcta_supply.parquet")
    places = read("zcta_places.parquet")
    barriers = read("zcta_barriers.parquet")
    mort = read("zcta_mortality.parquet")
    hot = read("zcta_hotspots.parquet")
    names = read("zcta_names.parquet")

    # EVERY COLUMN HERE IS READ BY THE SITE. The list is exactly what
    # web/lib/layers.ts paints and what web/components/map/AreaDetail.tsx puts
    # in the selected-area table, and nothing else.
    #
    # It used to carry seven more: score_equal, score_pca, score_expert,
    # chd_pct, gi_star, cluster and n_hot. Nothing read any of them. They rode
    # in the archive that every visitor downloads, and because a tile field is
    # invisible until something queries it, there was no way to notice. If a
    # layer needs one back, add it here and rerun `make tiles` — cheaper than
    # shipping the whole gold layer to a browser on the chance it gets used.
    df = gdf[["geo_id"]].copy()
    for src, cols in [
        (comp, ["rank_equal", "population", "low_reliability"]),
        (unc, ["rank_median", "rank_p05", "rank_p95", "rank_width",
               "prob_worst_decile"]),
        (supply, ["access_primary_care", "access_safety_net"]),
        (places, ["copd_pct", "diabetes_pct"]),
        (barriers, ["uninsured_pct", "no_vehicle_pct"]),
        (mort, ["asmr_per_100k"]),
        # The label that survived every neighbourhood size. The single-k answer
        # (`cluster`) stays out: the map only ever draws the consensus.
        (hot, ["consensus"]),
        # The label is what the tooltip and the selected-area panel print.
        # A ZIP code identifies an area; it does not tell anyone where it is.
        (names, ["label"]),
    ]:
        if src is None:
            continue
        have = [c for c in cols if c in src.columns]
        df = df.merge(src[["geo_id"] + have], on="geo_id", how="left")

    # access is a per-person ratio; per-100k is the readable unit
    for c in ["access_primary_care", "access_safety_net"]:
        if c in df.columns:
            df[c] = df[c] * 1e5

    # ---- round, to keep tiles small ---------------------------------------
    rounding = {
        "prob_worst_decile": 3,
        "asmr_per_100k": 1, "access_primary_care": 1, "access_safety_net": 2,
        "uninsured_pct": 1, "no_vehicle_pct": 1,
        "copd_pct": 1, "diabetes_pct": 1,
    }
    for c, nd in rounding.items():
        if c in df.columns:
            df[c] = df[c].astype(float).round(nd)
    for c in ["rank_equal", "rank_median", "rank_p05", "rank_p95",
              "rank_width", "population"]:
        if c in df.columns:
            df[c] = df[c].round(0).astype("Int64")
    if "low_reliability" in df.columns:
        df["low_reliability"] = df["low_reliability"].fillna(True).astype(bool)

    # explicit no-data flag so the frontend never has to guess
    df["has_data"] = df["prob_worst_decile"].notna() if "prob_worst_decile" in df else False
    # An area that was never tested is not the same as one tested and found
    # unremarkable, so leave it null rather than filling with "none".
    if "consensus" in df.columns:
        df["consensus"] = df["consensus"].where(df["consensus"].notna(), None)

    out = gdf.merge(df, on="geo_id", how="left")

    # ---- diagnostics -------------------------------------------------------
    n_data = int(out["has_data"].sum())
    print(f"\nZCTAs with composite data: {n_data:,} of {len(out):,} "
          f"({len(out) - n_data:,} rendered as no-data)")
    if "prob_worst_decile" in out.columns:
        p = out["prob_worst_decile"].dropna()
        print(f"prob_worst_decile: {int((p >= 0.8).sum()):,} ZCTAs at >=0.80, "
              f"{int((p == 0).sum()):,} at exactly 0")
    if "low_reliability" in out.columns:
        print(f"low_reliability flagged: {int(out['low_reliability'].sum()):,}")

    invalid = int((~out.geometry.is_valid).sum())
    if invalid:
        print(f"repairing {invalid} invalid geometries...")
        out["geometry"] = out.geometry.buffer(0)

    # ---- write -------------------------------------------------------------
    TILES.mkdir(parents=True, exist_ok=True)
    geojson = TILES / "zcta.geojson"
    out = out.to_crs("EPSG:4326")
    out.to_file(geojson, driver="GeoJSON")
    size_mb = geojson.stat().st_size / 1e6
    print(f"\nwrote {geojson}  ({size_mb:.0f} MB)")

    # a small metadata file the frontend can read for legend breaks
    meta = {
        "default_layer": "prob_worst_decile",
        "n_zcta": len(out),
        "n_with_data": n_data,
        "fields": {c: str(out[c].dtype) for c in df.columns if c != "geo_id"},
    }
    for c in ["prob_worst_decile", "asmr_per_100k", "access_primary_care"]:
        if c in out.columns:
            s = out[c].dropna()
            if len(s):
                meta.setdefault("quantiles", {})[c] = [
                    round(float(s.quantile(q)), 4)
                    for q in [0, 0.2, 0.4, 0.6, 0.8, 1.0]
                ]
    (TILES / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"wrote {TILES / 'meta.json'}")

    print("\nnext:")
    print("  tippecanoe -o data/tiles/medivu.pmtiles -l zcta -Z4 -z12 \\")
    print("      --detect-shared-borders --simplification=4 \\")
    print("      --drop-densest-as-needed data/tiles/zcta.geojson")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
