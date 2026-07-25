"""
Tract-to-ZCTA assignment by population-weighted centroid containment.

Each census tract is assigned to the single ZCTA whose polygon contains the
tract's population-weighted centroid (from CenPop2020_Mean_TR). This beats
areal-overlap allocation because a tract that clips several ZCTAs at its edges
should still land where its people are, not be split by geometry.

Output is the tract_zcta crosswalk the mortality rollup consumes:
    columns [geoid, zcta]  (11-digit tract GEOID -> 5-digit ZCTA)

Cached to data/silver/tract_zcta.parquet so the join runs once.
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point

from lib.geography import load_tract_centroids

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "silver" / "tract_zcta.parquet"

# NAD83 (what TIGER ships) for the containment test; centroids are lon/lat NAD83.
TIGER_CRS = "EPSG:4269"


def build_tract_zcta(
    zcta_shp: str,
    centroids_txt: str,
    *,
    use_cache: bool = True,
) -> pd.DataFrame:
    """
    zcta_shp      : path to tl_2025_us_zcta520.shp (unzipped)
    centroids_txt : path to CenPop2020_Mean_TR.txt
    Returns [geoid, zcta]; caches to parquet.
    """
    if use_cache and CACHE.exists():
        return pd.read_parquet(CACHE)

    cents = load_tract_centroids(centroids_txt)  # geoid, population, lat, lon (CA only)
    pts = gpd.GeoDataFrame(
        cents,
        geometry=[Point(xy) for xy in zip(cents["longitude"], cents["latitude"])],
        crs="EPSG:4269",
    )

    zctas = gpd.read_file(zcta_shp)
    zcta_key = "ZCTA5CE20" if "ZCTA5CE20" in zctas.columns else "ZCTA5CE10"
    zctas = zctas[[zcta_key, "geometry"]].rename(columns={zcta_key: "zcta"})
    zctas = zctas.to_crs("EPSG:4269")

    # Clip the national ZCTA layer to CA ZCTAs before the join for speed.
    zctas = zctas[zctas["zcta"].between("90001", "96162")]

    joined = gpd.sjoin(pts, zctas, how="left", predicate="within")
    out = joined[["geoid", "zcta"]].copy()

    orphans = out[out["zcta"].isna()]
    if len(orphans):
        # Nearest-ZCTA fallback for centroids that miss (coastline/water gaps).
        # sjoin_nearest needs a PROJECTED crs; NAD83 is geographic. Use CA Albers.
        miss_pts = pts[pts["geoid"].isin(orphans["geoid"])].to_crs("EPSG:3310")
        zctas_proj = zctas.to_crs("EPSG:3310")
        near = gpd.sjoin_nearest(miss_pts, zctas_proj, how="left")
        # a distance tie can yield >1 row per geoid; keep the first
        fix = (near[["geoid", "zcta"]]
               .drop_duplicates("geoid")
               .set_index("geoid")["zcta"])
        mask = out["zcta"].isna()
        out.loc[mask, "zcta"] = out.loc[mask, "geoid"].map(fix)

    # Every CA tract must now resolve to exactly one ZCTA.
    assert out["geoid"].is_unique, "a tract mapped to multiple ZCTAs"
    assert out["zcta"].notna().all(), "tracts still unmapped after nearest fallback"

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(CACHE, index=False)
    return out

# ---- ZCTA centroids (for placing supply that only carries a ZIP) ------------

ZCTA_CENTROID_CACHE = ROOT / "data" / "silver" / "zcta_centroids.parquet"


def build_zcta_centroids(
    centroids_txt: str,
    tract_zcta: pd.DataFrame,
    *,
    use_cache: bool = True,
) -> pd.DataFrame:
    """
    Population-weighted ZCTA centroids, derived from tract centroids.

    Needed because several supply sources (HRSA health centers, NPPES providers)
    carry a practice ZIP but no coordinates. Geocoding tens of thousands of
    addresses is its own project; placing a facility at the population-weighted
    centre of its ZCTA is the standard alternative and is consistent with the
    precision straight-line distance already implies.

    Population-weighted, not geometric: a ZCTA covering half a desert should
    place its facilities where the residents are, not in the empty half.

    Returns [zcta, longitude, latitude, population].
    """
    if use_cache and ZCTA_CENTROID_CACHE.exists():
        return pd.read_parquet(ZCTA_CENTROID_CACHE)

    cents = load_tract_centroids(centroids_txt)
    tz = tract_zcta.copy()
    tz["geoid"] = tz["geoid"].astype(str).str.zfill(11)
    cents["geoid"] = cents["geoid"].astype(str).str.zfill(11)

    df = cents.merge(tz, on="geoid", how="inner")
    df["wlon"] = df["longitude"] * df["population"]
    df["wlat"] = df["latitude"] * df["population"]

    g = df.groupby("zcta", as_index=False).agg(
        wlon=("wlon", "sum"), wlat=("wlat", "sum"), population=("population", "sum")
    )
    # A ZCTA whose tracts all report zero population falls back to the unweighted
    # mean rather than producing a divide-by-zero.
    fallback = df.groupby("zcta", as_index=False)[["longitude", "latitude"]].mean()
    g = g.merge(fallback, on="zcta", how="left")
    g["longitude"] = np.where(g["population"] > 0, g["wlon"] / g["population"],
                              g["longitude"])
    g["latitude"] = np.where(g["population"] > 0, g["wlat"] / g["population"],
                             g["latitude"])

    out = g[["zcta", "longitude", "latitude", "population"]]
    ZCTA_CENTROID_CACHE.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(ZCTA_CENTROID_CACHE, index=False)
    return out