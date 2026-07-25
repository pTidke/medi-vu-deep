"""
Spatial accessibility by the enhanced two-step floating catchment area (E2SFCA).

WHY THIS REPLACES CONTAINMENT
The original project counted facilities inside a polygon. That treats a ZIP
boundary as a wall: someone in El Cajon who drives twelve minutes into the next
ZIP for care is recorded as having no access, and a hospital one block over the
line contributes nothing. E2SFCA instead lets catchments float across
boundaries and weights every facility by how far away it actually is.

THE METHOD

  Step 1, supply side. For each facility j, work out how much demand competes
  for it, then divide its capacity by that demand:

      R_j = S_j / SUM_k ( P_k * W(d_kj) )

  Step 2, demand side. For each population point i, add up the ratios of every
  facility it can reach, again distance-weighted:

      A_i = SUM_j ( R_j * W(d_ij) )

  S_j is capacity (providers, staffed beds, encounters), P_k is population, and
  W is a distance-decay weight. A_i comes out in capacity-per-person, so HIGHER
  IS BETTER ACCESS. It is the first indicator in this project whose sign has to
  be flipped before entering the composite.

WHY DISTANCE AND NOT DRIVE TIME (for now)
This uses haversine great-circle distance. Real drive time is better, and OSRM
is the planned upgrade, but building the whole supply layer on straight-line
distance first means the architecture, the tests, and the composite integration
are all proven before any routing infrastructure exists. Swapping in a drive-time
matrix later changes the numbers, not the shape of any of this.

Straight-line distance understates travel cost, and it understates it unevenly:
mountain and coastal geography inflate real travel far more than the grid of a
flat city does. So this version is optimistic about rural access specifically.
That is worth stating on the methodology page, because the rural finding is one
of the project's headline results and this bias runs against it.

THE CONSERVATION PROPERTY
E2SFCA has an exact invariant that makes it genuinely testable:

    SUM_i ( P_i * A_i ) = SUM_j S_j

Total access-weighted population equals total supply, for any decay function, as
long as every facility has some demand in reach. Any bug in the two-step
arithmetic breaks it, which is why it is the load-bearing test in this module.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import sparse

EARTH_RADIUS_KM = 6371.0088


# ---- distance decay ---------------------------------------------------------

def gaussian_decay(d_km: np.ndarray, sigma_km: float) -> np.ndarray:
    """
    exp(-d^2 / (2 sigma^2)). Smooth, no cliff edge, and the usual choice in the
    E2SFCA literature once the classic stepped zones are relaxed.
    """
    return np.exp(-(d_km ** 2) / (2.0 * sigma_km ** 2))


def exponential_decay(d_km: np.ndarray, sigma_km: float) -> np.ndarray:
    """exp(-d / sigma). Heavier tail than Gaussian: more generous at distance."""
    return np.exp(-d_km / sigma_km)


def stepped_decay(d_km: np.ndarray, zones: list[tuple[float, float]]) -> np.ndarray:
    """
    Classic E2SFCA travel zones, e.g. [(10, 1.0), (20, 0.68), (30, 0.22)].
    Each tuple is (outer edge in km, weight). Beyond the last zone, weight 0.
    """
    w = np.zeros_like(d_km, dtype=float)
    prev = 0.0
    for edge, weight in zones:
        m = (d_km > prev) & (d_km <= edge)
        w[m] = weight
        prev = edge
    w[d_km == 0] = zones[0][1]
    return w


DECAYS = {
    "gaussian": gaussian_decay,
    "exponential": exponential_decay,
}


# ---- weight matrix ----------------------------------------------------------

def distance_matrix(
    demand_lonlat: np.ndarray,
    supply_lonlat: np.ndarray,
    *,
    cutoff_km: float = 60.0,
    chunk: int = 2000,
) -> sparse.csr_matrix:
    """
    Sparse (n_demand, n_supply) matrix of great-circle DISTANCES in km.

    Split out from weight_matrix because the BallTree query is the expensive
    step and the distances do not depend on the decay parameters. Computing them
    once at the widest cutoff you care about, then re-deriving weights for many
    sigma values, is what makes a Monte Carlo over the catchment parameter
    tractable: the query costs seconds, and each re-weighting costs milliseconds.

    Coordinates are (lon, lat) in degrees. sklearn's haversine metric wants
    (lat, lon) in radians, a transposition that silently returns plausible-looking
    garbage if you get it wrong, so it is done in exactly one place.

    Stored distances are strictly positive: an exact zero would be
    indistinguishable from a structural zero in a sparse matrix, so co-located
    points are floored at a metre.
    """
    from sklearn.neighbors import BallTree

    if len(supply_lonlat) == 0:
        return sparse.csr_matrix((len(demand_lonlat), 0))

    supply_rad = np.radians(supply_lonlat[:, ::-1])   # -> (lat, lon)
    demand_rad = np.radians(demand_lonlat[:, ::-1])
    tree = BallTree(supply_rad, metric="haversine")
    radius = cutoff_km / EARTH_RADIUS_KM

    rows, cols, vals = [], [], []
    for start in range(0, len(demand_rad), chunk):
        block = demand_rad[start:start + chunk]
        idx, dist = tree.query_radius(block, r=radius, return_distance=True)
        for local_i, (js, ds) in enumerate(zip(idx, dist)):
            if len(js) == 0:
                continue
            km = np.maximum(ds * EARTH_RADIUS_KM, 1e-3)
            rows.append(np.full(len(js), start + local_i))
            cols.append(js)
            vals.append(km)

    if not rows:
        return sparse.csr_matrix((len(demand_lonlat), len(supply_lonlat)))

    return sparse.csr_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
        shape=(len(demand_lonlat), len(supply_lonlat)),
    )


def weights_from_distances(
    D: sparse.csr_matrix,
    *,
    decay: str = "gaussian",
    sigma_km: float = 15.0,
) -> sparse.csr_matrix:
    """
    Apply a decay function to a stored distance matrix, preserving sparsity.

    Operates on D.data directly, so this is a vectorised pass over the nonzeros
    rather than a rebuild. Cheap enough to call thousands of times.
    """
    W = D.copy()
    W.data = DECAYS[decay](D.data, sigma_km)
    W.eliminate_zeros()
    return W


def weight_matrix(
    demand_lonlat: np.ndarray,
    supply_lonlat: np.ndarray,
    *,
    decay: str = "gaussian",
    sigma_km: float = 15.0,
    cutoff_km: float = 60.0,
    chunk: int = 2000,
) -> sparse.csr_matrix:
    """
    Sparse (n_demand, n_supply) matrix of distance-decay weights.

    Thin wrapper: distances then decay. Use distance_matrix +
    weights_from_distances directly when sweeping or resampling sigma.
    """
    D = distance_matrix(demand_lonlat, supply_lonlat,
                        cutoff_km=cutoff_km, chunk=chunk)
    return weights_from_distances(D, decay=decay, sigma_km=sigma_km)


# ---- the two steps ----------------------------------------------------------

def e2sfca(
    demand_pop: np.ndarray,
    supply_capacity: np.ndarray,
    W: sparse.csr_matrix,
) -> np.ndarray:
    """
    Return per-demand-point accessibility (capacity per person). Higher is better.

    Facilities with no population in reach get ratio 0 rather than a divide-by-
    zero. Their capacity then drops out of the conservation identity, which is
    correct: capacity nobody can reach is not accessible supply.
    """
    if W.shape != (len(demand_pop), len(supply_capacity)):
        raise ValueError(
            f"W shape {W.shape} does not match "
            f"({len(demand_pop)}, {len(supply_capacity)})"
        )

    # Step 1: demand competing for each facility, then its supply-to-demand ratio
    demand_at_facility = W.T @ demand_pop
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(demand_at_facility > 0,
                         supply_capacity / demand_at_facility, 0.0)

    # Step 2: sum the reachable ratios at each demand point
    return W @ ratio


def accessibility_frame(
    demand: pd.DataFrame,
    supply: pd.DataFrame,
    *,
    demand_id: str = "geoid",
    pop_col: str = "population",
    capacity_col: str = "capacity",
    decay: str = "gaussian",
    sigma_km: float = 15.0,
    cutoff_km: float = 60.0,
) -> pd.DataFrame:
    """
    Convenience wrapper over the arrays.

    demand needs [demand_id, pop_col, longitude, latitude];
    supply needs [capacity_col, longitude, latitude].
    Returns [demand_id, access].
    """
    for frame, cols, name in [
        (demand, [demand_id, pop_col, "longitude", "latitude"], "demand"),
        (supply, [capacity_col, "longitude", "latitude"], "supply"),
    ]:
        missing = [c for c in cols if c not in frame.columns]
        if missing:
            raise ValueError(f"{name} frame missing columns: {missing}")

    d = demand.dropna(subset=["longitude", "latitude"]).copy()
    s = supply.dropna(subset=["longitude", "latitude", capacity_col]).copy()
    s = s[s[capacity_col] > 0]

    W = weight_matrix(
        d[["longitude", "latitude"]].to_numpy(float),
        s[["longitude", "latitude"]].to_numpy(float),
        decay=decay, sigma_km=sigma_km, cutoff_km=cutoff_km,
    )
    access = e2sfca(d[pop_col].to_numpy(float),
                    s[capacity_col].to_numpy(float), W)
    return pd.DataFrame({demand_id: d[demand_id].to_numpy(), "access": access})


def rollup_access_to_zcta(
    tract_access: pd.DataFrame,
    tract_pop: pd.DataFrame,
    tract_zcta: pd.DataFrame,
    *,
    access_col: str = "access",
) -> pd.DataFrame:
    """
    Population-weighted mean of tract accessibility within each ZCTA.

    Weighted, never a plain mean: a ZCTA made of a 20,000-person tract with poor
    access and a 200-person tract with good access is not "average" access. This
    is the same rule as the barrier rollup, for the same reason.
    """
    df = (tract_access.merge(tract_pop, on="geoid", how="left")
                      .merge(tract_zcta, on="geoid", how="left"))
    df["wsum"] = df[access_col] * df["population"]
    g = df.groupby("zcta", as_index=False).agg(
        wsum=("wsum", "sum"), pop=("population", "sum")
    )
    g["access"] = np.where(g["pop"] > 0, g["wsum"] / g["pop"], np.nan)
    return g.rename(columns={"zcta": "geo_id"})[["geo_id", "access"]]
