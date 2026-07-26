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

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lib.acs_moe import moe_of_proportion, proportion_fell_back, se_from_moe
from lib.contracts import zcta_barriers
from lib.validate import validate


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
        """
        Sum the counts across a ZCTA's tracts, then derive the percentage.

        Counts first, ratio second — never the mean of the tract percentages,
        which would weight a 200-person tract like a 20,000-person one.

        The margins travel the same route but by different arithmetic. Summing
        a ZCTA's tract counts means combining their margins in quadrature; the
        percentage that follows is a DERIVED proportion and needs the Census
        formula, which subtracts rather than adds because the numerator is a
        subset of the denominator. See lib/acs_moe.py, including what happens
        when that subtraction goes negative.
        """
        d = df.rename(columns={"geo_id": "geoid"}).copy()
        d["geoid"] = d["geoid"].astype(str).str.zfill(11)
        d = d.merge(xwalk, on="geoid", how="left")

        num_moe, den_moe = f"{num_col}_moe", f"{den_col}_moe"
        # Variances add across tracts; margins do not. Sum the squares, then
        # take the root once, per ZCTA.
        d["_num_var"] = d[num_moe] ** 2
        d["_den_var"] = d[den_moe] ** 2

        agg = d.groupby("zcta", as_index=False)[
            [num_col, den_col, "_num_var", "_den_var"]].sum()
        agg[rate_name] = (agg[num_col] / agg[den_col] * 100).where(agg[den_col] > 0)

        moe_pct = moe_of_proportion(
            agg[num_col], agg[den_col],
            np.sqrt(agg["_num_var"]), np.sqrt(agg["_den_var"]))
        agg[f"{rate_name}_se"] = se_from_moe(moe_pct)

        # A margin that spans the whole scale is not a wide estimate, it is no
        # estimate. ACS margins have a floor for very small counts, so on a
        # base of a handful of households the derived margin comes out above
        # 100 percentage points — the published interval then covers every
        # value the percentage could possibly take. Carrying that forward as a
        # huge error bar would be worse than carrying nothing: the composite's
        # coverage gate already knows what to do with a missing indicator, and
        # nothing sensible can be done with an infinitely wide one.
        useless = moe_pct >= 100.0
        agg.loc[useless, [rate_name, f"{rate_name}_se"]] = np.nan

        fell_back = proportion_fell_back(
            agg[num_col], agg[den_col],
            np.sqrt(agg["_num_var"]), np.sqrt(agg["_den_var"]))
        print(f"  {rate_name}: median margin {np.nanmedian(moe_pct):.2f} pp, "
              f"p99 {np.nanpercentile(moe_pct, 99):.2f} pp")
        print(f"    {int(np.nansum(fell_back))} of {len(agg)} ZCTAs needed the "
              f"ratio fallback; {int(useless.sum())} dropped as uninformative")

        return agg.rename(columns={"zcta": "geo_id"})

    u = rollup(unins, "uninsured", "insured_denom", "uninsured_pct")
    v = rollup(noveh, "no_vehicle", "hh_denom", "no_vehicle_pct")
    df = u[["geo_id", "uninsured_pct", "uninsured_pct_se"]].merge(
        v[["geo_id", "no_vehicle_pct", "no_vehicle_pct_se"]],
        on="geo_id", how="outer")

    out_path = ROOT / "data" / "gold" / "zcta_barriers.parquet"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df = validate(df, zcta_barriers, layer="gold", source="zcta_barriers")
    df.to_parquet(out_path, index=False)

    print(f"wrote {out_path}")
    print(f"ZCTAs: {len(df)}")
    for c in ["uninsured_pct", "no_vehicle_pct"]:
        print(f"  {c:16s} median {df[c].median():.1f}%  nulls {df[c].isna().sum()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())