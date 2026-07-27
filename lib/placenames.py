"""
Human-readable names for ZCTAs.

WHY THIS EXISTS
Every geography in this project is a five-digit number, because that is what
the death file, the ACS tables and the PLACES release are all keyed on. Nobody
thinks in ZIP codes. "96058" is unreadable; "Macdoel, Siskiyou County" is a
place you can picture and go and look at.

The cost of not having this was not only cosmetic. The spatial clustering
result was reported by three-digit ZIP prefix — "922xx, 935xx, 923xx" — which
is a finding nobody can act on or even locate on a map.

HOW A ZCTA GETS A NAME
By the place whose boundary contains its POPULATION-WEIGHTED centroid, not its
geometric one. A ZCTA covering half a desert should be named for the town where
the residents are, not for the empty half. That centroid is already computed
for the supply model (lib.spatial.build_zcta_centroids) and reused here.

WHAT A NAME IS NOT
It is a LABEL, never a key. Two ZCTAs can carry the same town name, a ZCTA can
span several towns, and TIGER place boundaries do not nest inside ZCTA
boundaries at all. Nothing downstream may join on it, group by it, or infer
that two rows sharing a name are the same place. geo_id remains the identity;
this is what gets printed next to it.

THREE CASES, EACH LABELLED HONESTLY
  inside      the centroid falls within a place boundary -> that place
  near        it falls outside every place, but one is close -> "near X"
  county      it is far from any place -> the county alone

The middle case is most of rural California: unincorporated land with a postal
address that names a town the ZCTA is not administratively part of. Calling it
"Weed" outright would assert something false about jurisdiction; "near Weed"
says what is actually known.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

#: Beyond this, a place is not what a resident would call their location, so
#: the ZCTA falls back to its county. Ten kilometres is roughly the distance
#: within which people still name the nearest town as where they live.
NEAR_KM = 10.0

EARTH_RADIUS_KM = 6371.0088

#: TIGER place classes worth naming a ZCTA after. C* are incorporated places
#: (cities, towns, villages); U* are census designated places, which is how
#: unincorporated communities get a name at all and is exactly what rural
#: California needs. Everything else — consolidated cities, economic
#: subdivisions — would produce a label a resident would not recognise.
PLACE_CLASSES = ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9",
                 "U1", "U2")


def _nearest(points_lonlat: np.ndarray, targets_lonlat: np.ndarray):
    """Index of, and great-circle distance to, the nearest target for each point."""
    from sklearn.neighbors import BallTree

    tree = BallTree(np.radians(targets_lonlat[:, ::-1]), metric="haversine")
    dist, idx = tree.query(np.radians(points_lonlat[:, ::-1]), k=1)
    return idx[:, 0], dist[:, 0] * EARTH_RADIUS_KM


def build_zcta_names(
    zcta_centroids: pd.DataFrame,
    places,
    counties,
    *,
    near_km: float = NEAR_KM,
) -> pd.DataFrame:
    """
    Name every ZCTA. Returns [geo_id, place, county, label, name_source].

    zcta_centroids : [zcta, longitude, latitude] population-weighted
    places         : GeoDataFrame of TIGER places (NAME, CLASSFP, geometry)
    counties       : GeoDataFrame of TIGER counties (NAME, STATEFP, geometry)

    `label` is the display string and is the only field the site prints.
    `name_source` records which of the three cases produced it, so a page can
    choose to show the qualification and a reader can tell an asserted name
    from an approximate one.
    """
    import geopandas as gpd
    from shapely.geometry import Point

    cent = zcta_centroids.rename(columns={"zcta": "geo_id"}).copy()
    cent["geo_id"] = cent["geo_id"].astype(str).str.zfill(5)
    cent = cent.dropna(subset=["longitude", "latitude"])

    pts = gpd.GeoDataFrame(
        cent[["geo_id", "longitude", "latitude"]],
        geometry=[Point(x, y) for x, y in
                  zip(cent["longitude"], cent["latitude"])],
        crs="EPSG:4326",
    )

    pl = places[places["CLASSFP"].isin(PLACE_CLASSES)].to_crs("EPSG:4326")
    co = counties[counties["STATEFP"] == "06"].to_crs("EPSG:4326")

    # County first: every ZCTA in California is inside exactly one, so this is
    # the fallback that always resolves.
    got = gpd.sjoin(pts, co[["NAME", "geometry"]], how="left", predicate="within")
    got = got.rename(columns={"NAME": "county"}).drop(columns="index_right")
    got = got[~got.index.duplicated(keep="first")]

    inside = gpd.sjoin(pts, pl[["NAME", "geometry"]], how="left", predicate="within")
    inside = inside.rename(columns={"NAME": "place"}).drop(columns="index_right")
    # A centroid can land in overlapping place polygons; take the first rather
    # than fanning the frame out into duplicate ZCTAs.
    inside = inside[~inside.index.duplicated(keep="first")]
    got["place"] = inside["place"]
    got["name_source"] = np.where(got["place"].notna(), "inside", None)

    # Outside every place: fall back to the nearest one, if it is close enough
    # to be what somebody would actually say.
    out = got["place"].isna()
    if out.any() and len(pl):
        anchors = np.column_stack([
            pd.to_numeric(pl["INTPTLON"], errors="coerce"),
            pd.to_numeric(pl["INTPTLAT"], errors="coerce"),
        ])
        ok = np.isfinite(anchors).all(axis=1)
        anchors, names = anchors[ok], pl["NAME"].to_numpy()[ok]

        idx, km = _nearest(
            got.loc[out, ["longitude", "latitude"]].to_numpy(float), anchors)
        near = km <= near_km
        got.loc[out, "place"] = np.where(near, names[idx], None)
        got.loc[out, "name_source"] = np.where(near, "near", "county")

    got["name_source"] = got["name_source"].fillna("county")

    # One spelling of absent. The spatial join leaves NaN where it found
    # nothing and the nearest-place fallback writes None, so a ZCTA with no
    # place could come back as either depending on which branch produced it.
    # NaN is also not valid JSON, and these columns are exported.
    # Built element-wise on purpose: Series.where(cond, None) puts NaN back on
    # an object column rather than None, so the obvious spelling silently
    # does nothing here.
    for c in ("place", "county"):
        got[c] = [None if pd.isna(v) else v for v in got[c]]

    got["label"] = [
        _label(p, c, src) for p, c, src
        in zip(got["place"], got["county"], got["name_source"])
    ]
    return got[["geo_id", "place", "county", "label", "name_source"]].reset_index(drop=True)


def _label(place, county, source: str) -> str:
    """
    The display string.

    County is always present, because "Weed" is ambiguous nationally and
    "Weed, Siskiyou County" is not — and because the county is the unit most
    readers can place without a map.
    """
    county_part = f"{county} County" if isinstance(county, str) and county else ""
    if source == "inside" and isinstance(place, str) and place:
        return f"{place}, {county_part}" if county_part else place
    if source == "near" and isinstance(place, str) and place:
        return f"near {place}, {county_part}" if county_part else f"near {place}"
    return county_part or "unnamed area"
