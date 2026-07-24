# Medi-Vu

California healthcare access composite index. A reproducible pipeline that maps
where healthcare supply falls short of need across the state, published at ZCTA
and modeled at census tract.

This is a ground-up rebuild of an earlier San Diego County project. The rebuild
fixes the methodology first: proper spatial accessibility instead of
point-in-polygon counts, age-standardized mortality instead of crude rates,
sign-aligned and normalized indicators instead of a raw weighted sum, and two
independent external validators.

## Why the earlier version needed rebuilding

- Ranking summed indicators with inconsistent directionality and unnormalized
  scales. Fixed with sign-alignment, winsorizing, percentile-rank normalization.
- Mortality was crude by ZIP, so it mostly mapped where old people live. Fixed
  with direct age standardization to the 2000 US Standard Population.
- Access was containment (facilities inside a polygon), ignoring that people
  cross ZIP lines for care. Replaced with E2SFCA over drive-time.
- Hotspots were drawn by hand. Replaced with Getis-Ord Gi* + FDR correction.
- No external validation. Added HRSA HPSA (supply side) and SVI (need side),
  neither of which shares inputs with the index.

## Architecture

DuckDB + dbt-duckdb medallion. Runs free on a laptop and on GitHub Actions.

```
config/sources.yaml     every dataset: url, grain, vintage, ingestion notes
lib/                    the load-bearing math (unit tested)
  standard_population   2000 US standard weights, collapsed to CDPH bands
  geography             canonical keys, ZIP->tract allocation, ZCTA rollup
  deaths                suppression-aware death reader + age standardization
  indicators            E2SFCA, normalization  (phase 3)
  composite             weighting, geometric mean, monte carlo  (phase 3)
pipelines/
  ingest/land_bronze    hash + land each source immutably
  dbt_project/          bronze -> silver -> gold models
  routing/              OSRM setup + tract-to-facility drive times (phase 4)
tests/                  known-answer tests for the math
data/{bronze,silver,gold}
```

Grains: **tract** (11-digit GEOID) for modeling, **zcta** (5-digit) for
publication. Death counts land at ZIP and are allocated to tracts via the HUD
residential-ratio crosswalk, then rolled up to ZCTA.

## Methodology (summary)

Indicators, all sign-aligned so higher = worse:

| Layer | Indicator | Source |
|---|---|---|
| Supply | E2SFCA primary care | NPPES + HCAI crosswalk |
| Supply | E2SFCA staffed beds | HCAI hospital utilization |
| Supply | Nursing hours per patient day | HCAI financial |
| Supply | E2SFCA safety-net access | HRSA health centers + HCAI clinics |
| Need | Age-standardized all-cause mortality | CDPH deaths + ACS |
| Need | Chronic disease burden | CDC PLACES |
| Barrier | Uninsured rate | ACS |
| Barrier | No-vehicle households | ACS |

Construction: winsorize (1/99) -> percentile-rank -> correlation prune (r>0.85)
-> three weight schemes (equal, PCA, expert) -> geometric-mean aggregation ->
Monte Carlo rank intervals -> Getis-Ord Gi* hotspots -> validate against HRSA
and SVI.

Population density is deliberately excluded: it is already inside every supply
denominator, so weighting it again double-counts.

## Two hard data constraints (baked into code)

1. **CDPH deaths cross age with cause only for all-causes.** No age-standardized
   cause-specific mortality at ZIP. Cause-specific need comes from PLACES instead.
2. **Suppressed death cells (Annotation_Code=1) mean the true count is 1-10, not
   zero.** `lib/deaths.read_deaths` imputes the interval midpoint and flags it;
   it never zero-fills. See `tests/test_geography_and_deaths.py`.

## Validators are held out, not used as inputs

SVI variables (uninsured, no-vehicle) are NOT index inputs even though they are
convenient. Barriers are built from ACS instead, so the SVI composite can serve
as an independent need-side validator without circularity. HRSA HPSA is the
independent supply-side validator.

## Run

```
pip install -e ".[dev]"
pytest                                   # verify the math
python pipelines/ingest/land_bronze.py --uploads /path/to/downloads
```

## Phase plan

1. Geography spine + crosswalks + one source end to end   <- current
2. All sources into bronze/silver with Pandera contracts
3. Indicators, composite, uncertainty, validation (distance-decay gravity first)
4. OSRM drive times, upgrade gravity to E2SFCA
5. PMTiles + Next.js/MapLibre frontend, methodology page
```
