"""
Extract supply counts by ZIP from HRSA and NPPES.

    python pipelines/run_supply_extract.py

The NPPES pass chunks through an 11.5GB file and takes several minutes. Both
outputs land in data/silver/ so the E2SFCA step can reuse them without redoing
the scan.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SILVER = ROOT / "data" / "silver"


def main() -> int:
    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))
    if not data_root.exists():
        print(f"data root not found: {data_root}")
        return 2

    from pipelines.ingest.load_supply import (
        load_health_centers, load_nppes_primary_care,
    )

    SILVER.mkdir(parents=True, exist_ok=True)

    print("loading HRSA health centers...")
    hc = load_health_centers(
        str(data_root / "Health_Center_Service_Delivery_and_LookAlike_Sites.csv")
    )
    hc.to_parquet(SILVER / "supply_health_centers.parquet", index=False)
    print(f"  ZIPs: {len(hc):,}   sites: {int(hc['capacity'].sum()):,}")

    nppes = (data_root / "NPPES_Data_Dissemination_July_2026_V2"
             / "npidata_pfile_20050523-20260712.csv")
    print(f"\nscanning NPPES ({nppes.stat().st_size / 1e9:.1f} GB), this takes a while...")
    npi, breakdown = load_nppes_primary_care(str(nppes), with_breakdown=True)
    npi.to_parquet(SILVER / "supply_primary_care.parquet", index=False)
    print(f"  ZIPs: {len(npi):,}   providers: {int(npi['capacity'].sum()):,}")
    print("\ntaxonomy breakdown:")
    print(breakdown.head(15).to_string(index=False))

    print("\nsanity: this definition includes physicians, NPs, PAs and OB/GYN, so")
    print("a six-figure count is expected. NPPES enumerates providers rather than")
    print("tracking practice, so ~30% overcount is inherent and documented.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())