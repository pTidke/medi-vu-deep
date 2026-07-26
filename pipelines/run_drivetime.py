"""
Build the tract -> facility DRIVE TIME matrices, once, and cache them.

    python pipelines/run_drivetime.py            # both supply layers
    python pipelines/run_drivetime.py --layer primary_care

Requires a local OSRM server (see `make osrm-serve`). Writes
data/silver/drivetime_{layer}.npz plus a manifest recording exactly which
inputs produced it.

WHY THIS IS ITS OWN STAGE
Routing the full origin-destination set takes minutes to hours. The
accessibility model on top of it has to run once per sigma in the sensitivity
sweep and once per draw in the Monte Carlo — hundreds of times. Those two facts
cannot live in the same step. So the expensive, deterministic part is cached
here and every cheap re-weighting reads it, exactly as the haversine path
already separated distance_matrix from the decay.

WHY THE MANIFEST
A cached matrix is only valid for the demand and supply rows it was built
from. If a tract is added, a facility file is refreshed, or the candidate radius
changes, row i stops meaning what it meant and the accessibility numbers become
confidently wrong with nothing to show for it. The manifest records the row
count, the coordinate checksum and the parameters, and run_supply refuses a
matrix whose manifest does not match the frames it is holding.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib.accessibility import CANDIDATE_KM

SILVER = ROOT / "data" / "silver"

LAYERS = {
    "primary_care": "supply_primary_care.parquet",
    "safety_net": "supply_health_centers.parquet",
}


def coord_fingerprint(lonlat: np.ndarray) -> str:
    """
    Stable hash of a coordinate set, to six decimals.

    Six decimals is about 10cm, far below any routing consequence, and rounding
    first means a float representation change cannot invalidate a cache that is
    otherwise fine.
    """
    q = np.round(np.asarray(lonlat, dtype=float), 6)
    return hashlib.sha256(q.tobytes()).hexdigest()[:16]


def manifest_for(demand_xy: np.ndarray, supply_xy: np.ndarray,
                 *, layer: str, candidate_km: float) -> dict:
    return {
        "layer": layer,
        "n_demand": int(len(demand_xy)),
        "n_supply": int(len(supply_xy)),
        "demand_fingerprint": coord_fingerprint(demand_xy),
        "supply_fingerprint": coord_fingerprint(supply_xy),
        "candidate_km": float(candidate_km),
        "unit": "minutes",
        "profile": "driving",
    }


def matrix_path(layer: str) -> Path:
    return SILVER / f"drivetime_{layer}.npz"


def manifest_path(layer: str) -> Path:
    return SILVER / f"drivetime_{layer}.json"


def load_cached(layer: str, demand_xy: np.ndarray, supply_xy: np.ndarray,
                *, candidate_km: float = CANDIDATE_KM):
    """
    The cached matrix, or None when there is no valid one.

    Returns None rather than raising for a plain cache miss, and raises for a
    cache that exists but does not describe these inputs — the second is a
    correctness problem the caller must not paper over.
    """
    mp, xp = matrix_path(layer), manifest_path(layer)
    if not (mp.exists() and xp.exists()):
        return None

    want = manifest_for(demand_xy, supply_xy, layer=layer, candidate_km=candidate_km)
    got = json.loads(xp.read_text())
    drift = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
    if drift:
        raise ValueError(
            f"cached drive-time matrix for '{layer}' does not match these "
            f"inputs: {drift}. Row alignment would be wrong. Rebuild with "
            f"`make drivetime`."
        )
    return sparse.load_npz(mp)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--layer", choices=sorted(LAYERS), default=None,
                    help="default: every layer")
    ap.add_argument("--osrm", default=os.environ.get("OSRM_URL", "http://127.0.0.1:5111"))
    ap.add_argument("--max-table", type=int, default=2000)
    ap.add_argument("--candidate-km", type=float, default=CANDIDATE_KM)
    ap.add_argument("--force", action="store_true", help="rebuild even if cached")
    args = ap.parse_args()

    from lib.geography import load_tract_centroids
    from lib.routing import OSRM, OSRMUnavailable, duration_matrix_minutes
    from lib.spatial import build_tract_zcta, build_zcta_centroids
    from pipelines.ingest.load_supply import place_at_zcta_centroids

    data_root = Path(os.environ.get("MEDIVU_DATA",
                                    Path.home() / "Downloads" / "datasets"))

    client = OSRM(base_url=args.osrm, max_table=args.max_table)
    if not client.healthy():
        print(f"no OSRM server at {args.osrm}.\n"
              f"  start one with:  make osrm-serve\n"
              f"  it needs the graph built first:  make osrm-graph")
        return 2
    print(f"OSRM at {args.osrm} is answering")

    demand = load_tract_centroids(str(data_root / "CenPop2020_Mean_TR.txt"))
    demand = demand.dropna(subset=["longitude", "latitude"])
    demand_xy = demand[["longitude", "latitude"]].to_numpy(float)

    tract_zcta = build_tract_zcta(
        str(data_root / "tl_2025_us_zcta520/tl_2025_us_zcta520.shp"),
        str(data_root / "CenPop2020_Mean_TR.txt"),
    )
    zcta_cent = build_zcta_centroids(
        str(data_root / "CenPop2020_Mean_TR.txt"), tract_zcta)

    for layer in ([args.layer] if args.layer else sorted(LAYERS)):
        placed = place_at_zcta_centroids(
            pd.read_parquet(SILVER / LAYERS[layer]), zcta_cent)
        placed = placed.dropna(subset=["longitude", "latitude", "capacity"])
        placed = placed[placed["capacity"] > 0]
        supply_xy = placed[["longitude", "latitude"]].to_numpy(float)

        if not args.force:
            try:
                if load_cached(layer, demand_xy, supply_xy,
                               candidate_km=args.candidate_km) is not None:
                    print(f"{layer}: cached matrix is current, skipping")
                    continue
            except ValueError as e:
                print(f"{layer}: {e}")
                return 3

        print(f"\n{layer}: routing {len(demand_xy):,} tracts x "
              f"{len(supply_xy):,} facilities "
              f"(candidates within {args.candidate_km:.0f}km)")
        try:
            D, snap = duration_matrix_minutes(
                demand_xy, supply_xy, client=client,
                candidate_km=args.candidate_km)
        except OSRMUnavailable as e:
            print(f"routing failed: {e}")
            return 4

        SILVER.mkdir(parents=True, exist_ok=True)
        sparse.save_npz(matrix_path(layer), D.tocsr())
        manifest_path(layer).write_text(json.dumps(
            manifest_for(demand_xy, supply_xy, layer=layer,
                         candidate_km=args.candidate_km)
            | {"nnz": int(D.nnz),
               "minutes_median": float(np.median(D.data)) if D.nnz else None,
               "minutes_p95": float(np.percentile(D.data, 95)) if D.nnz else None,
               "snap": snap.__dict__},
            indent=2))

        density = D.nnz / (D.shape[0] * D.shape[1]) if D.shape[1] else 0
        print(f"  {D.nnz:,} routed pairs ({density:.1%} of the full matrix)")
        if D.nnz:
            print(f"  drive time: median {np.median(D.data):.1f} min, "
                  f"p95 {np.percentile(D.data, 95):.1f} min, "
                  f"max {D.data.max():.1f} min")
        print(f"  {snap.describe()}")
        print(f"  wrote {matrix_path(layer).relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
