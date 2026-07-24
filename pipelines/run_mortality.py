"""
Reproduce the age-standardized mortality gold table with one command.

    python pipelines/run_mortality.py

Reads dataset paths relative to a data root (default: the MEDIVU_DATA env var,
else ~/Downloads/datasets). Loads CENSUS_API_KEY from .env if present. Writes
data/gold/zcta_mortality.parquet and prints a sanity summary.

Exit code is non-zero if the statewide median falls outside the plausible band,
so this doubles as a smoke check in a scripted run.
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
    os.environ.setdefault("MEDIVU_VALIDATE", "strict")  # this is a production run

    data_root = Path(os.environ.get("MEDIVU_DATA", Path.home() / "Downloads" / "datasets"))
    if not data_root.exists():
        print(f"data root not found: {data_root}\nset MEDIVU_DATA to your datasets folder")
        return 2

    from pipelines.ingest.load_acs import load_population_by_age
    from lib.mortality import build_zcta_mortality, COMBINE_MAP
    from lib.spatial import build_tract_zcta

    deaths = data_root / "death-profiles-by-zip-code-jjohw8ja/2019-2024-final-deaths-by-year-by-zip-code.csv"

    print("loading ACS population (tract)...")
    pop = load_population_by_age("tract")
    pop["band"] = pop["band"].replace(COMBINE_MAP)
    pop = pop.groupby(["geo_id", "band"], as_index=False)["population"].sum()

    print("loading crosswalks...")
    zip_tract = pd.read_excel(data_root / "ZIP-TRACT_032026.xlsx")
    zip_tract = zip_tract.rename(columns={c: c.lower() for c in zip_tract.columns})
    tract_zcta = build_tract_zcta(
        str(data_root / "tl_2025_us_zcta520/tl_2025_us_zcta520.shp"),
        str(data_root / "CenPop2020_Mean_TR.txt"),
    )

    print("building mortality surface...")
    res = build_zcta_mortality(str(deaths), zip_tract, pop, tract_zcta)

    out_path = ROOT / "data" / "gold" / "zcta_mortality.parquet"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    res.to_parquet(out_path, index=False)

    median = res["asmr_per_100k"].median()
    reliable = res[~res["low_reliability"]]
    print()
    print(f"wrote {out_path}")
    print(f"ZCTAs: {len(res)}  (reliable: {len(reliable)}, "
          f"low-reliability: {res['low_reliability'].sum()})")
    print(f"median ASMR/100k: {median:.1f}  (reliable-only: "
          f"{reliable['asmr_per_100k'].median():.1f})")
    print(f"IQR: {res['asmr_per_100k'].quantile(0.25):.0f} - "
          f"{res['asmr_per_100k'].quantile(0.75):.0f}")

    if not (600 <= median <= 900):
        print(f"\nWARNING: median {median:.0f} outside plausible 600-900 band")
        return 1
    print("\nmedian in plausible band. OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())