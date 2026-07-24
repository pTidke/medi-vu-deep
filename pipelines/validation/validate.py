import os
os.environ["MEDIVU_VALIDATE"] = "lazy"   # exploration: see issues, don't halt

import sys
sys.path.insert(0, "/Users/shadowclone/Documents/medi-vu-deep")

import pandas as pd
from lib.mortality import build_zcta_mortality, COMBINE_MAP
from lib.spatial import build_tract_zcta
from pipelines.ingest.load_acs import load_population_by_age

DATA = "/Users/shadowclone/Downloads/datasets"
DEATHS = f"{DATA}/death-profiles-by-zip-code-jjohw8ja/2019-2024-final-deaths-by-year-by-zip-code.csv"

# 1. ACS population at tract, collapsed to the combined bands
pop = load_population_by_age("tract")
pop["band"] = pop["band"].replace(COMBINE_MAP)
pop = pop.groupby(["geo_id", "band"], as_index=False)["population"].sum()

# 2. crosswalks
zip_tract = pd.read_excel(f"{DATA}/ZIP-TRACT_032026.xlsx")
zip_tract = zip_tract.rename(columns={c: c.lower() for c in zip_tract.columns})
# HUD sheet cols are already zip, geoid, res_ratio, ...

tract_zcta = build_tract_zcta(
    f"{DATA}/tl_2025_us_zcta520/tl_2025_us_zcta520.shp",
    f"{DATA}/CenPop2020_Mean_TR.txt",
)  # uses cache

# 3. run the chain
result = build_zcta_mortality(
    deaths_path=DEATHS,
    zip_tract_crosswalk=zip_tract,
    acs_pop_tract=pop,
    tract_zcta_crosswalk=tract_zcta,
)

# 4. sanity checks
print("ZCTAs with a mortality rate:", len(result))
print(result["asmr_per_100k"].describe())
print("\nhighest 10:")
print(result.nlargest(10, "asmr_per_100k")[["geo_id", "asmr_per_100k", "population"]])
print("\nlowest 10:")
print(result.nsmallest(10, "asmr_per_100k")[["geo_id", "asmr_per_100k", "population"]])

result.to_parquet("/Users/shadowclone/Documents/medi-vu-deep/data/gold/zcta_mortality.parquet", index=False)