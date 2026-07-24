"""
Build the ACS barrier gold table at ZCTA: uninsured and no-vehicle share.

    python pipelines/run_barriers.py

ACS subject tables 400 at the ZCTA summary level, so we pull at TRACT (where
B-tables work) and roll up to ZCTA via the cached tract_zcta crosswalk,
re-deriving each rate from summed numerator/denominator counts. Averaging
tract percentages would be wrong; we sum counts then divide.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load_dotenv():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main() -> int:
    _load_dotenv()
    os.environ.setdefault("MEDIVU_VALIDATE", "strict")

    from pipelines.ingest.load_acs import load_uninsured, load_no_vehicle

    # pull at tract (ZCTA 400s for these tables)
    unins = load_uninsured("tract")
    noveh = load_no_vehicle("tract")

    xwalk = pd.read_parquet(ROOT / "data" / "silver" / "tract_zcta.parquet")
    xwalk["geoid"] = xwalk["geoid"].astype(str).str.zfill(11)

    def rollup(df, num_col, den_col, rate_name):
        d = df.rename(columns={"geo_id": "geoid"}).copy()
        d["geoid"] = d["geoid"].astype(str).str.zfill(11)
        d = d.merge(xwalk, on="geoid", how="left")
        agg = d.groupby("zcta", as_index=False)[[num_col, den_col]].sum()
        agg[rate_name] = (agg[num_col] / agg[den_col] * 100).where(agg[den_col] > 0)
        return agg.rename(columns={"zcta": "geo_id"})

    u = rollup(unins, "uninsured", "insured_denom", "uninsured_pct")
    v = rollup(noveh, "no_vehicle", "hh_denom", "no_vehicle_pct")
    df = u[["geo_id", "uninsured_pct"]].merge(
        v[["geo_id", "no_vehicle_pct"]], on="geo_id", how="outer")

    out_path = ROOT / "data" / "gold" / "zcta_barriers.parquet"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path, index=False)

    print(f"wrote {out_path}")
    print(f"ZCTAs: {len(df)}")
    for c in ["uninsured_pct", "no_vehicle_pct"]:
        print(f"  {c:16s} median {df[c].median():.1f}%  nulls {df[c].isna().sum()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())