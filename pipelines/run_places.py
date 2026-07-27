"""
Build the PLACES chronic-disease gold table at ZCTA.

    python pipelines/run_places.py

Reads the PLACES ZCTA file, keeps the need + barrier measures, writes
data/gold/zcta_places.parquet. Already at ZCTA, so no allocation or rollup.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    os.environ.setdefault("MEDIVU_VALIDATE", "strict")
    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))
    if not data_root.exists():
        print(f"data root not found: {data_root}")
        return 2

    from pipelines.ingest.load_places import load_places

    src = data_root / "PLACES__ZCTA_Data_(GIS_Friendly_Format),_2025_release_20260723.csv"
    # with_ci carries the model's own credible interval through to the gold
    # table as a standard error per measure, so the Monte Carlo can resample
    # prevalence instead of treating a modelled estimate as if it were measured.
    df = load_places(str(src), grain="zcta", with_ci=True)

    out_path = ROOT / "data" / "gold" / "zcta_places.parquet"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path, index=False)

    print(f"wrote {out_path}")
    print(f"ZCTAs: {len(df)}")
    for c in ["diabetes_pct", "chd_pct", "copd_pct", "no_insurance_pct", "no_checkup_pct"]:
        print(f"  {c:20s} median {df[c].median():.1f}%  nulls {df[c].isna().sum()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())