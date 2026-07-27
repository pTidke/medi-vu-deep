"""
Drive-time routing, tested without a routing server.

The OSRM client is exercised against a stub that answers like the real table
service, including the parts that are easy to get wrong and that return
plausible numbers when you do: nulls for unreachable pairs, the sources +
destinations budget, and the lon,lat coordinate order.

The point of these is not coverage. Every failure mode pinned here produces a
matrix full of finite, believable durations, which is precisely the kind of
wrong that survives review.
"""
from __future__ import annotations

import numpy as np
import pytest
from scipy import sparse

from lib.accessibility import (
    SIGMA_MINUTES,
    accessibility_from_travel,
    gaussian_decay,
    weights_from_travel,
)
from lib.routing import OSRM, duration_matrix_minutes


class StubOSRM(OSRM):
    """
    Answers like osrm-routed, in a straight line at a fixed speed.

    Records every block it was asked for, so the tests can assert on how the
    caller chunked the work rather than only on the final matrix.
    """

    def __init__(self, *, kmh: float = 60.0, unreachable=(), max_table: int = 50):
        self.kmh = kmh
        self.unreachable = set(unreachable)   # (source_lon, dest_lon) pairs
        self.max_table = max_table
        self.calls: list[tuple[int, int]] = []
        self.profile = "driving"
        self.base_url = "stub://"
        self.retries = 1
        self.timeout = 1.0

    def healthy(self) -> bool:
        return True

    def table(self, sources_lonlat, destinations_lonlat):
        n_s, n_d = len(sources_lonlat), len(destinations_lonlat)
        if n_s + n_d > self.max_table:
            raise ValueError("stub: table budget exceeded")
        self.calls.append((n_s, n_d))

        dur = np.empty((n_s, n_d), dtype=float)
        for i, (slon, slat) in enumerate(sources_lonlat):
            for j, (dlon, dlat) in enumerate(destinations_lonlat):
                if (round(slon, 4), round(dlon, 4)) in self.unreachable:
                    dur[i, j] = np.inf
                    continue
                km = np.hypot((dlon - slon) * 88.0, (dlat - slat) * 111.0)
                dur[i, j] = km / self.kmh * 60.0
        return dur, np.zeros(n_s), np.zeros(n_d)


def _grid(n: int, lon0: float = -121.0) -> np.ndarray:
    """n points marching east along a line, spaced 0.02 degrees."""
    return np.column_stack([lon0 + 0.02 * np.arange(n), np.full(n, 37.5)])


# ---- the matrix builder -----------------------------------------------------

def test_durations_are_minutes_not_seconds():
    # 0.02 degrees of longitude is ~1.76km here; at 60km/h that is ~1.76 minutes.
    # Seconds would give ~106, which is a perfectly plausible drive time and
    # would silently make every catchment 60x too generous.
    demand, supply = _grid(1), _grid(1, lon0=-120.98)
    D, _ = duration_matrix_minutes(demand, supply, client=StubOSRM(),
                                   candidate_km=50.0, progress=False)
    assert D.nnz == 1
    assert D.data[0] == pytest.approx(1.76, rel=0.05)


def test_unreachable_pairs_are_absent_not_zero():
    # A null duration read as 0.0 is "instant access", the best possible value.
    # It has to leave the sparsity pattern instead.
    demand, supply = _grid(1), _grid(2, lon0=-120.98)
    client = StubOSRM(unreachable={(round(demand[0][0], 4), round(supply[1][0], 4))})
    D, _ = duration_matrix_minutes(demand, supply, client=client,
                                   candidate_km=50.0, progress=False)
    assert D.nnz == 1
    assert D[0, 1] == 0.0        # structural zero: no entry stored
    assert D.toarray()[0, 0] > 0


def test_no_stored_zero_for_a_colocated_pair():
    # A genuine zero is indistinguishable from a structural zero in a sparse
    # matrix, so co-located points get a floor rather than 0.0.
    pt = _grid(1)
    D, _ = duration_matrix_minutes(pt, pt.copy(), client=StubOSRM(),
                                   candidate_km=50.0, progress=False)
    assert D.nnz == 1
    assert D.data[0] > 0


def test_candidate_radius_excludes_the_far_facility():
    demand = _grid(1)
    far = np.array([[-118.0, 37.5]])          # ~260km east
    near = np.array([[-120.98, 37.5]])
    supply = np.vstack([near, far])
    D, _ = duration_matrix_minutes(demand, supply, client=StubOSRM(),
                                   candidate_km=50.0, progress=False)
    assert D.nnz == 1
    assert D.toarray()[0, 0] > 0              # the near one survived
    assert D[0, 1] == 0.0                     # the far one was never routed


def test_blocking_respects_the_table_budget():
    # The budget counts sources PLUS destinations, not their product. A caller
    # that chunks on the product asks for a table the server will refuse.
    demand, supply = _grid(40), _grid(30, lon0=-120.9)
    client = StubOSRM(max_table=25)
    D, _ = duration_matrix_minutes(demand, supply, client=client,
                                   candidate_km=200.0, source_block=10,
                                   progress=False)
    assert client.calls, "no routing happened"
    for n_s, n_d in client.calls:
        assert n_s + n_d <= client.max_table
    assert D.nnz > 0


def test_rows_stay_aligned_after_spatial_reordering():
    # The builder sorts origins spatially to keep candidate sets small, then
    # has to scatter results back to the ORIGINAL row order. Getting this wrong
    # attributes one tract's drive times to another and is undetectable
    # downstream.
    rng = np.random.default_rng(0)
    demand = np.column_stack([
        rng.uniform(-122.0, -120.0, 60), rng.uniform(36.5, 38.5, 60)])
    supply = np.column_stack([
        rng.uniform(-122.0, -120.0, 12), rng.uniform(36.5, 38.5, 12)])

    D, _ = duration_matrix_minutes(demand, supply, client=StubOSRM(max_table=400),
                                   candidate_km=400.0, source_block=7,
                                   progress=False)
    got = D.toarray()
    for i in range(len(demand)):
        for j in range(len(supply)):
            km = np.hypot((supply[j, 0] - demand[i, 0]) * 88.0,
                          (supply[j, 1] - demand[i, 1]) * 111.0)
            assert got[i, j] == pytest.approx(max(km / 60.0 * 60.0, 0.1), rel=1e-6)


# ---- the unit change --------------------------------------------------------

def test_decay_is_one_half_at_thirty_minutes():
    # SIGMA_MINUTES is derived from this requirement rather than converted from
    # kilometres, so it is the thing worth pinning.
    assert gaussian_decay(np.array([30.0]), SIGMA_MINUTES)[0] == pytest.approx(0.5, abs=0.002)


def test_sigma_carries_the_matrix_unit():
    # Same numbers, different declared unit: the decay cannot tell, which is
    # exactly why the parameter must not be named sigma_km any more.
    D = sparse.csr_matrix(np.array([[26.0]]))
    assert (weights_from_travel(D, sigma=26.0).toarray()[0, 0]
            == pytest.approx(np.exp(-0.5)))


def test_accessibility_rejects_a_misaligned_travel_matrix():
    import pandas as pd
    demand = pd.DataFrame({"geoid": ["a", "b"], "population": [10.0, 20.0],
                           "longitude": [-121.0, -121.1], "latitude": [37.5, 37.6]})
    supply = pd.DataFrame({"capacity": [1.0], "longitude": [-121.05],
                           "latitude": [37.55]})
    wrong = sparse.csr_matrix(np.ones((3, 1)))     # 3 rows, 2 demand points
    with pytest.raises(ValueError, match="row alignment"):
        accessibility_from_travel(demand, supply, wrong)


def test_accessibility_drops_zero_capacity_before_checking_shape():
    # The travel matrix is built from the FILTERED frames, so the guard has to
    # filter the same way or every drive-time run fails on a shape mismatch.
    import pandas as pd
    demand = pd.DataFrame({"geoid": ["a"], "population": [10.0],
                           "longitude": [-121.0], "latitude": [37.5]})
    supply = pd.DataFrame({"capacity": [1.0, 0.0],          # second is dropped
                           "longitude": [-121.05, -121.2],
                           "latitude": [37.55, 37.6]})
    travel = sparse.csr_matrix(np.array([[5.0]]))           # 1 x 1 after filtering
    out = accessibility_from_travel(demand, supply, travel)
    assert len(out) == 1
    assert out["access"].iloc[0] > 0
