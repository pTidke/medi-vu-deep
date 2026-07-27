"""
Drive-time matrices from a local OSRM server.

WHY THIS EXISTS
The accessibility model decays supply with distance, and until now that distance
was a straight line. Thirty minutes of travel is roughly 12km in city traffic
and 45km on a rural highway, so no single kilometre catchment is correct
statewide and the error runs in OPPOSITE directions for urban and rural areas.
That is a systematic error, not a random one: the Monte Carlo resamples the
catchment parameter, which widens the intervals but cannot remove a bias. The
project's own uncertainty analysis names this as the largest single source of
rank uncertainty and the only one resampling does not address. Routing is the
fix.

WHAT THIS RETURNS
A sparse (n_demand, n_supply) matrix of driving durations in MINUTES, shaped
exactly like lib.accessibility.distance_matrix so the rest of the model is
unchanged: weights_from_distances applies the decay to `.data` regardless of
what unit that data is in. The unit moves from kilometres to minutes and the
decay parameter has to move with it — see accessibility.duration_matrix.

FOUR TRAPS, ALL OF WHICH RETURN PLAUSIBLE NUMBERS WHEN YOU GET THEM WRONG

  1. Coordinate order. OSRM URLs are lon,lat. sklearn's haversine metric wants
     lat,lon in radians. Both accept the other silently and return a matrix that
     looks like a matrix. Conversion happens in one place here, as it does in
     accessibility.distance_matrix.

  2. Unreachable pairs come back as JSON null. Read as 0.0 that is "instant
     access"; read as absent it is "no route", which is what it means. Islands
     and gated facilities depend on this.

  3. --max-table-size counts SOURCES PLUS DESTINATIONS in one request, not their
     product. A server started at the default 100 will refuse anything useful,
     and the failure is an HTTP 400 with a body that has to be read to know why.

  4. Snapping. A population-weighted tract centroid can land in a reservoir or a
     national park, and OSRM will happily snap it to the nearest road, which may
     be many kilometres away. That distance is recorded and reported rather than
     hidden, because a badly snapped origin produces confident, wrong drive
     times for everyone in that tract.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import sparse

EARTH_RADIUS_KM = 6371.0088

#: Durations OSRM could not compute. Kept out of the sparse matrix entirely.
UNREACHABLE = np.inf


#: An origin that has to move further than this to reach a road is not being
#: routed from where its residents live. Catalina Island's tract centroid snaps
#: 40km onto the mainland, which would have handed 3,322 islanders the drive
#: times of a Los Angeles suburb when what they actually have is a ferry. Five
#: kilometres is generous for a genuine rural driveway and far short of the
#: distances that indicate the point is across water.
MAX_SNAP_KM = 5.0


@dataclass
class SnapReport:
    """How far each origin/destination moved to reach the road network."""
    max_km: float
    p99_km: float
    median_km: float
    n_beyond_2km: int
    n_total: int
    #: Origin row indices skipped because they snapped beyond max_snap_km.
    unroutable_origins: tuple = ()

    def describe(self) -> str:
        base = (f"snap distance: median {self.median_km:.2f}km, "
                f"p99 {self.p99_km:.2f}km, max {self.max_km:.2f}km; "
                f"{self.n_beyond_2km} of {self.n_total} beyond 2km")
        if self.unroutable_origins:
            base += (f"; {len(self.unroutable_origins)} origins left unrouted "
                     f"as off-network")
        return base


class OSRMUnavailable(RuntimeError):
    """The routing server is not answering. Raised rather than falling back."""


@dataclass
class OSRM:
    """
    Thin client for the OSRM table service.

    No fallback to haversine on failure, on purpose. A silent downgrade would
    produce a supply layer that is drive-time in some runs and straight-line in
    others, with nothing in the output saying which — the exact class of bug the
    contracts elsewhere in this repo exist to prevent.
    """
    base_url: str = "http://127.0.0.1:5111"
    profile: str = "driving"
    #: Must not exceed the server's --max-table-size. Sources + destinations.
    max_table: int = 2000
    timeout: float = 600.0
    retries: int = 3
    _session: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        import requests
        self.base_url = self.base_url.rstrip("/")
        self._session = requests.Session()

    def healthy(self) -> bool:
        """One trivial route against a known-good coordinate pair in California."""
        try:
            self._get(f"{self.base_url}/table/v1/{self.profile}/"
                      "-122.4194,37.7749;-122.2712,37.8044",
                      params={"annotations": "duration"})
            return True
        except Exception:
            return False

    def _get(self, url: str, params: dict) -> dict:
        import requests
        last = None
        for attempt in range(self.retries):
            try:
                r = self._session.get(url, params=params, timeout=self.timeout)
                if r.status_code == 400:
                    # OSRM explains itself in the body; the status alone does not.
                    raise OSRMUnavailable(f"OSRM rejected the request: {r.text[:400]}")
                r.raise_for_status()
                payload = r.json()
                if payload.get("code") != "Ok":
                    raise OSRMUnavailable(
                        f"OSRM returned {payload.get('code')}: "
                        f"{payload.get('message', '')}")
                return payload
            except OSRMUnavailable:
                raise
            except requests.RequestException as e:      # transport, not protocol
                last = e
        raise OSRMUnavailable(
            f"no answer from {self.base_url} after {self.retries} attempts: {last}"
        )

    def table(
        self,
        sources_lonlat: np.ndarray,
        destinations_lonlat: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Durations in minutes for one source block against one destination block.

        Returns (durations, source_snap_km, destination_snap_km). Unreachable
        pairs are inf.
        """
        n_s, n_d = len(sources_lonlat), len(destinations_lonlat)
        if n_s == 0 or n_d == 0:
            return np.zeros((n_s, n_d)), np.zeros(n_s), np.zeros(n_d)
        if n_s + n_d > self.max_table:
            raise ValueError(
                f"{n_s} sources + {n_d} destinations exceeds max_table="
                f"{self.max_table}; the caller is responsible for blocking"
            )

        coords = np.vstack([sources_lonlat, destinations_lonlat])
        path = ";".join(f"{lon:.6f},{lat:.6f}" for lon, lat in coords)
        payload = self._get(
            f"{self.base_url}/table/v1/{self.profile}/{path}",
            params={
                "sources": ";".join(str(i) for i in range(n_s)),
                "destinations": ";".join(str(n_s + i) for i in range(n_d)),
                "annotations": "duration",
            },
        )

        # null -> unreachable, never 0.0
        raw = payload["durations"]
        dur = np.array(
            [[np.inf if v is None else float(v) for v in row] for row in raw],
            dtype=float,
        ) / 60.0

        def snaps(key: str, n: int) -> np.ndarray:
            wps = payload.get(key) or []
            return np.array(
                [(w or {}).get("distance", 0.0) / 1000.0 for w in wps[:n]]
                + [0.0] * max(0, n - len(wps)),
                dtype=float,
            )

        return dur, snaps("sources", n_s), snaps("destinations", n_d)


def _spatial_order(lonlat: np.ndarray, cell_deg: float = 0.25) -> np.ndarray:
    """
    Row order that keeps a block of origins geographically together.

    Blocks are routed against the union of their candidate destinations, so a
    block spread across the state pulls in the whole supply set and the request
    degenerates to the full cross product. Sorting by coarse latitude band and
    then longitude keeps each block regional, which is what makes the candidate
    union small. Cheap stand-in for a space-filling curve; the ordering only has
    to be local, not optimal.
    """
    band = np.floor(lonlat[:, 1] / cell_deg).astype(int)
    return np.lexsort((lonlat[:, 0], band))


def duration_matrix_minutes(
    demand_lonlat: np.ndarray,
    supply_lonlat: np.ndarray,
    *,
    client: OSRM,
    candidate_km: float = 90.0,
    source_block: int = 180,
    max_snap_km: float = MAX_SNAP_KM,
    progress: bool = True,
) -> tuple[sparse.csr_matrix, SnapReport]:
    """
    Sparse (n_demand, n_supply) driving durations in minutes.

    A haversine prefilter picks the candidate destinations for each origin
    before any routing happens. This is not an approximation of the routing: a
    facility 90km away as the crow flies cannot be inside any plausible
    drive-time catchment, and routing it would cost a table entry to compute a
    weight that rounds to zero. It turns roughly 22 million origin-destination
    pairs into a few hundred thousand.

    Durations that come back unreachable are dropped rather than stored, so the
    sparsity pattern means "no route or too far", and a stored value is always a
    real route.
    """
    from sklearn.neighbors import BallTree

    n_d, n_s = len(demand_lonlat), len(supply_lonlat)
    if n_s == 0 or n_d == 0:
        return sparse.csr_matrix((n_d, n_s)), SnapReport(0, 0, 0, 0, 0)

    tree = BallTree(np.radians(supply_lonlat[:, ::-1]), metric="haversine")
    radius = candidate_km / EARTH_RADIUS_KM
    order = _spatial_order(demand_lonlat)

    rows, cols, vals = [], [], []
    snap_src, snap_dst = [], []
    unroutable: set[int] = set()
    n_blocks = int(np.ceil(len(order) / source_block))

    for b in range(n_blocks):
        idx = order[b * source_block:(b + 1) * source_block]
        if len(idx) == 0:
            continue

        cand = tree.query_radius(np.radians(demand_lonlat[idx][:, ::-1]), r=radius)
        dest = np.unique(np.concatenate([c for c in cand if len(c)])) if any(
            len(c) for c in cand) else np.array([], dtype=int)
        if len(dest) == 0:
            continue

        # Destinations may still overflow the table budget in a dense metro, so
        # they are split and the block is routed once per destination chunk.
        budget = max(1, client.max_table - len(idx))
        for d0 in range(0, len(dest), budget):
            dchunk = dest[d0:d0 + budget]
            dur, ssnap, dsnap = client.table(
                demand_lonlat[idx], supply_lonlat[dchunk])
            snap_src.append(ssnap)
            snap_dst.append(dsnap)

            # An origin that had to travel further than max_snap_km to reach a
            # road is not on the network its residents use. Routing it anyway
            # returns finite, confident durations measured from somewhere the
            # population does not live, which is worse than returning nothing.
            off = ssnap > max_snap_km
            if off.any():
                unroutable.update(idx[off].tolist())
                dur[off, :] = np.inf

            keep = np.isfinite(dur)
            if not keep.any():
                continue
            ri, ci = np.nonzero(keep)
            rows.append(idx[ri])
            cols.append(dchunk[ci])
            # A stored zero is indistinguishable from a structural zero in a
            # sparse matrix, so co-located points get six seconds rather than 0.
            vals.append(np.maximum(dur[ri, ci], 0.1))

        if progress and (b % 10 == 0 or b == n_blocks - 1):
            print(f"  routed block {b + 1}/{n_blocks} "
                  f"({len(dest)} candidate destinations)", flush=True)

    allsnap = np.concatenate(snap_src + snap_dst) if (snap_src or snap_dst) else np.zeros(1)
    report = SnapReport(
        max_km=float(allsnap.max()),
        p99_km=float(np.percentile(allsnap, 99)),
        median_km=float(np.median(allsnap)),
        n_beyond_2km=int((allsnap > 2.0).sum()),
        n_total=int(allsnap.size),
        unroutable_origins=tuple(sorted(unroutable)),
    )

    if not rows:
        return sparse.csr_matrix((n_d, n_s)), report

    D = sparse.csr_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
        shape=(n_d, n_s),
    )
    D.sum_duplicates()
    return D, report
