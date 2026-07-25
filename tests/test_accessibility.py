"""
Known-answer tests for E2SFCA accessibility.

The load-bearing one is test_conservation_identity. E2SFCA guarantees that
total access-weighted population equals total reachable supply, for any decay
function. Any error in the two-step arithmetic breaks it, and unlike a plausible
-looking access surface, a broken invariant is impossible to miss.
"""
import numpy as np
import pandas as pd
import pytest
from scipy import sparse

from lib.accessibility import (
    gaussian_decay,
    exponential_decay,
    stepped_decay,
    weight_matrix,
    e2sfca,
    accessibility_frame,
    rollup_access_to_zcta,
    EARTH_RADIUS_KM,
)


# ---- decay functions --------------------------------------------------------

def test_gaussian_decay_is_one_at_zero_and_falls_monotonically():
    d = np.array([0.0, 5.0, 15.0, 45.0])
    w = gaussian_decay(d, sigma_km=15.0)
    assert w[0] == pytest.approx(1.0)
    assert np.all(np.diff(w) < 0)
    # at 3 sigma the weight is exp(-4.5) = 0.0111: not zero, but negligible
    assert w[-1] == pytest.approx(np.exp(-4.5), rel=1e-6)
    assert w[-1] < 0.02


def test_exponential_decay_has_a_heavier_tail_than_gaussian():
    d = np.array([40.0])
    assert exponential_decay(d, 15.0)[0] > gaussian_decay(d, 15.0)[0]


def test_stepped_decay_matches_its_zones():
    zones = [(10.0, 1.0), (20.0, 0.68), (30.0, 0.22)]
    d = np.array([0.0, 5.0, 15.0, 25.0, 40.0])
    w = stepped_decay(d, zones)
    assert list(w) == [1.0, 1.0, 0.68, 0.22, 0.0]


# ---- weight matrix ----------------------------------------------------------

def _km_apart(km):
    """Two points separated by roughly `km` along a meridian."""
    dlat = km / 111.195
    return np.array([[-120.0, 36.0]]), np.array([[-120.0, 36.0 + dlat]])


def test_weight_matrix_recovers_a_known_distance():
    demand, supply = _km_apart(20.0)
    W = weight_matrix(demand, supply, sigma_km=15.0, cutoff_km=100.0)
    expected = gaussian_decay(np.array([20.0]), 15.0)[0]
    assert W[0, 0] == pytest.approx(expected, rel=0.01)


def test_cutoff_excludes_distant_facilities():
    demand, supply = _km_apart(80.0)
    W = weight_matrix(demand, supply, sigma_km=15.0, cutoff_km=50.0)
    assert W.nnz == 0


def test_weight_matrix_handles_empty_supply():
    demand = np.array([[-120.0, 36.0]])
    W = weight_matrix(demand, np.empty((0, 2)), cutoff_km=50.0)
    assert W.shape == (1, 0)


def test_coordinate_order_is_not_transposed():
    """
    A lon/lat vs lat/lon slip produces a plausible but wrong surface. Two points
    0.1 degrees apart in latitude are ~11.1km apart; 0.1 degrees apart in
    longitude at 36N are ~9.0km. The matrix must distinguish them.
    """
    origin = np.array([[-120.0, 36.0]])
    north = np.array([[-120.0, 36.1]])
    east = np.array([[-119.9, 36.0]])
    w_north = weight_matrix(origin, north, sigma_km=15.0, cutoff_km=100.0)[0, 0]
    w_east = weight_matrix(origin, east, sigma_km=15.0, cutoff_km=100.0)[0, 0]
    # east is closer in km, so its weight must be higher
    assert w_east > w_north


# ---- E2SFCA core ------------------------------------------------------------

def test_single_facility_single_population_is_capacity_per_person():
    W = sparse.csr_matrix(np.array([[1.0]]))
    a = e2sfca(np.array([1000.0]), np.array([10.0]), W)
    assert a[0] == pytest.approx(10.0 / 1000.0)


def test_two_equidistant_populations_split_the_supply():
    W = sparse.csr_matrix(np.array([[1.0], [1.0]]))
    a = e2sfca(np.array([1000.0, 1000.0]), np.array([10.0]), W)
    assert a[0] == pytest.approx(10.0 / 2000.0)
    assert a[1] == pytest.approx(a[0])


def test_doubling_supply_doubles_access():
    W = sparse.csr_matrix(np.array([[1.0], [1.0]]))
    pop = np.array([500.0, 1500.0])
    a1 = e2sfca(pop, np.array([10.0]), W)
    a2 = e2sfca(pop, np.array([20.0]), W)
    assert np.allclose(a2, 2 * a1)


def test_doubling_population_halves_access():
    W = sparse.csr_matrix(np.array([[1.0], [1.0]]))
    cap = np.array([10.0])
    a1 = e2sfca(np.array([500.0, 500.0]), cap, W)
    a2 = e2sfca(np.array([1000.0, 1000.0]), cap, W)
    assert np.allclose(a2, a1 / 2)


def test_competition_from_a_neighbour_reduces_access():
    """A second population competing for the same facility must lower the first."""
    alone = e2sfca(np.array([1000.0]), np.array([10.0]),
                   sparse.csr_matrix(np.array([[1.0]])))
    shared = e2sfca(np.array([1000.0, 4000.0]), np.array([10.0]),
                    sparse.csr_matrix(np.array([[1.0], [1.0]])))
    assert shared[0] < alone[0]


def test_unreachable_point_gets_zero_access():
    W = sparse.csr_matrix(np.array([[1.0], [0.0]]))
    a = e2sfca(np.array([1000.0, 1000.0]), np.array([10.0]), W)
    assert a[1] == 0.0


def test_facility_with_no_population_in_reach_does_not_divide_by_zero():
    # second facility is reachable by nobody
    W = sparse.csr_matrix(np.array([[1.0, 0.0]]))
    a = e2sfca(np.array([1000.0]), np.array([10.0, 999.0]), W)
    assert np.isfinite(a).all()
    assert a[0] == pytest.approx(10.0 / 1000.0)


def test_mismatched_shapes_raise():
    W = sparse.csr_matrix(np.zeros((2, 3)))
    with pytest.raises(ValueError, match="does not match"):
        e2sfca(np.array([1.0, 2.0]), np.array([1.0, 2.0]), W)


# ---- THE invariant ----------------------------------------------------------

def test_conservation_identity():
    """
    sum_i P_i * A_i == sum_j S_j, exactly, for any decay, provided every facility
    has some population within reach. This is E2SFCA's defining invariant.
    """
    rng = np.random.default_rng(0)
    n_d, n_s = 60, 12
    # dense-ish weights so every facility is reachable by someone
    Wd = rng.uniform(0.05, 1.0, size=(n_d, n_s))
    W = sparse.csr_matrix(Wd)
    pop = rng.uniform(200, 20_000, n_d)
    cap = rng.uniform(1, 50, n_s)

    a = e2sfca(pop, cap, W)
    assert (pop * a).sum() == pytest.approx(cap.sum(), rel=1e-9)


def test_conservation_holds_under_a_different_decay():
    rng = np.random.default_rng(1)
    n_d, n_s = 40, 8
    d_km = rng.uniform(0, 40, size=(n_d, n_s))
    W = sparse.csr_matrix(exponential_decay(d_km, 15.0))
    pop = rng.uniform(500, 5_000, n_d)
    cap = rng.uniform(1, 20, n_s)
    a = e2sfca(pop, cap, W)
    assert (pop * a).sum() == pytest.approx(cap.sum(), rel=1e-9)


def test_unreachable_supply_drops_out_of_conservation():
    """Capacity nobody can reach is not accessible supply, and must not count."""
    W = sparse.csr_matrix(np.array([[1.0, 0.0]]))
    pop = np.array([1000.0])
    cap = np.array([10.0, 500.0])
    a = e2sfca(pop, cap, W)
    assert (pop * a).sum() == pytest.approx(10.0)      # not 510


# ---- frame wrapper and rollup ----------------------------------------------

def test_accessibility_frame_end_to_end():
    demand = pd.DataFrame({
        "geoid": ["06001000100", "06001000200"],
        "population": [1000.0, 2000.0],
        "longitude": [-122.27, -122.28],
        "latitude": [37.80, 37.81],
    })
    supply = pd.DataFrame({
        "capacity": [5.0],
        "longitude": [-122.275],
        "latitude": [37.805],
    })
    out = accessibility_frame(demand, supply, sigma_km=10.0, cutoff_km=50.0)
    assert list(out.columns) == ["geoid", "access"]
    assert (out["access"] > 0).all()


def test_accessibility_frame_rejects_missing_columns():
    demand = pd.DataFrame({"geoid": ["a"], "population": [1.0]})
    supply = pd.DataFrame({"capacity": [1.0], "longitude": [0.0], "latitude": [0.0]})
    with pytest.raises(ValueError, match="demand frame missing"):
        accessibility_frame(demand, supply)


def test_zcta_rollup_is_population_weighted_not_a_plain_mean():
    tract_access = pd.DataFrame({
        "geoid": ["06001000100", "06001000200"],
        "access": [0.001, 0.100],
    })
    tract_pop = pd.DataFrame({
        "geoid": ["06001000100", "06001000200"],
        "population": [19_000.0, 1_000.0],
    })
    tract_zcta = pd.DataFrame({
        "geoid": ["06001000100", "06001000200"],
        "zcta": ["94601", "94601"],
    })
    out = rollup_access_to_zcta(tract_access, tract_pop, tract_zcta)
    expected = (0.001 * 19_000 + 0.100 * 1_000) / 20_000
    assert out.iloc[0]["access"] == pytest.approx(expected)
    # a plain mean would have been 0.0505, five times higher
    assert out.iloc[0]["access"] < 0.0505
