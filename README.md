# Medi-Vu

**Where in California is healthcare hardest to get, and how sure can we be?**

Medi-Vu scores all 1,389 ZIP code areas in California on how well served they
are by healthcare, and publishes each score with the uncertainty around it. Most
maps like this show a confident ranking. This one shows how much of that
confidence the evidence actually supports.

Live map: https://medi-vu-deep.vercel.app/

---

## What it found

**Two very different kinds of place come out worst, and they get there by
different routes.** Remote rural areas score badly because care is simply far
away. Dense urban neighbourhoods score badly despite being surrounded by
clinics, because health burden and access barriers are high. An index built only
on supply, or only on need, would surface one and hide the other.

**The rural penalty is large, and measuring travel properly made it larger.**
Areas with fewer than 6,000 residents land in the worst-served tenth of the
state about 31% of the time, against roughly 1.6% for larger areas — a
sixteen-fold difference. An earlier version of this project measured travel in
straight lines and put the gap at fifteen-fold, noting that straight lines
understate rural isolation and the finding was therefore conservative. Replacing
them with road drive times tested that claim and confirmed it. The gap holds up
after simulating death-count noise, suppressed records, modelled-prevalence
uncertainty and how far people will drive. Notably, the CDC's Social
Vulnerability Index largely misses this pattern, because it weights urban
poverty and demographic composition; remote communities carrying heavy health
burden don't register there.

**The ranking barely depends on the weights.** Three different weighting schemes
— equal, data-driven, and a documented expert scheme — agree with each other at
a rank correlation of 0.94 to 0.97. That matters, because "why did you pick
those weights?" is the first question anyone should ask about a composite index.
Here the answer is empirical: it wouldn't have mattered much if we'd picked
differently.

**But the uncertainty is wide, and honest accounting made it wider.** A typical
area's rank could plausibly sit anywhere within a band of about 300 places out
of 1,389, and only 85 areas are in the worst tenth reliably enough to say so.
That band was 222 before the CDC's credible intervals on modelled prevalence
and the Census margins of error were propagated instead of ignored — including
the margin on the population *denominator*, which is a survey estimate carrying
a typical margin of 15% and which every rate here is divided by. The band grew
35% and ten areas could no longer be placed. Every number moved in the
direction that costs the project its confident claims, which is the direction
that suggests they are right. The rural gap did not move: 19.0x to 19.1x.

---

## How to read the map

The map's default view is **not** the ranking. It's the *chance* an area lands
in the worst-served 10%, across thousands of simulations. That's the claim the
analysis can support; a single rank number would imply a precision it doesn't
have.

- **Brighter means worse served.** Well-served areas sink into the background.
- **Hatched areas** have a rank interval too wide to place them confidently.
- **Grey areas** have too few residents or recorded deaths to estimate anything.
- **Click any area** to see its rank as a *span* against the whole state, plus
  the measurements behind it. Areas are named — "near Dorris, Siskiyou County",
  not "96058" — because nobody thinks in ZIP codes. The name is a label and the
  ZIP remains the identity every table joins on.
- **Search by town, county or ZIP** to jump anywhere in the state. Results lead
  with the worst-served match, so "Kern" offers the places the map exists to
  talk about rather than the lowest ZIP code.

There's also a "composite rank (single estimate)" layer. It exists so you can
switch to it and watch the map become dramatically more confident-looking than
the evidence warrants. That contrast is the point of the project.

---

## How it works

Six indicators across three layers. A place can be underserved through any of
them, so leaving one out would systematically miss a kind of place.

| Layer | Indicator | Source |
|---|---|---|
| **Supply** | Primary care providers within a drive | NPPES |
| **Supply** | Safety-net clinic staffing within a drive | HCAI |
| **Need** | Age-adjusted death rate | CDPH |
| **Need** | Chronic disease prevalence (COPD, diabetes) | CDC PLACES |
| **Barrier** | Residents with no health insurance | ACS |
| **Barrier** | Households with no vehicle | ACS |

**Sign-align, then normalise.** Every indicator is flipped so that higher always
means worse, clipped at the 1st and 99th percentile so one extreme area can't
dominate, then converted to a percentile rank. Ranks are robust and unit-free.

**Prune redundancy.** Indicators correlating above 0.85 are dropped, because two
measures of the same thing quietly double the weight of whatever they share.
Survivors are picked by a documented priority: measured before modelled,
externally validated before not.

**Combine with a complement geometric mean.** The obvious approach is wrong
here, and the reason is worth stating. A plain geometric mean is pulled toward
the *minimum* of its inputs. The UN's Human Development Index exploits that: its
dimensions run higher-is-better, so pulling toward the minimum punishes being
bad at anything. Ours run the other way. Under a higher-is-worse orientation the
same formula would *reward* an area for being catastrophic on one dimension. So
we aggregate adequacy `(1 − p)` geometrically and subtract from one, which
restores the intended behaviour.

**Weight three ways and publish all three.** Equal weights, the first principal
component, and an argued expert scheme, with their agreement reported.

**Simulate the uncertainty.** Thousands of runs resample the death counts
(Poisson), the suppressed records (within their published bounds), how far
people will drive (lognormal around 25.5 minutes), the modelled prevalence
estimates (within the credible intervals CDC publishes with them), the survey
shares (within their published margins of error, combined in quadrature across
tracts and converted with the Census derived-proportion formula), the population
denominators those rates are divided by, and the weights themselves. Each area
gets a rank interval, not just a rank.

**Validate against data the index never saw.** The CDC's Social Vulnerability
Index and the federal shortage-area designations are held out entirely, so they
can check the result without circularity. Counties HRSA designates as primary
care shortage areas score 0.68 on the composite against 0.56 for the rest
(p = 9.6e-05) — two agencies, two methods, the same counties.

Full detail, with every figure generated from the pipeline rather than typed in,
lives on the site's methodology page.

---

## What it can't do

These are real limits, not disclaimers. Several of them cut against the
project's own headline findings.

- **It measures whether care is nearby, not whether people can actually use
  it.** An area ringed by clinics scores well on supply even where residents are
  excluded by cost, language, documentation status or discrimination. The
  barrier layer catches some of that. It does not catch all of it.

- **Travel is free-flow driving time, not lived travel time.** Accessibility is
  now measured over the road network with OSRM rather than in straight lines,
  which removed the largest systematic error in the index. What remains is that
  OSRM routes at speed limits: it knows no rush hour, no mountain weather, and
  no bus timetable. For the roughly 5% of California households with no vehicle
  it is the wrong measure entirely, which is why no-vehicle share is carried
  separately as a barrier indicator rather than folded into supply.

- **Half the supply picture is a headcount, not a measure of capacity.** The
  safety-net layer is weighted by clinic provider FTE from HCAI, so a forty-FTE
  health centre counts as forty times a one-FTE storefront rather than equally.
  The primary-care layer cannot do this: NPPES enumerates providers without
  hours, panel size or FTE, addresses go stale, and no public source fills the
  gap. That half remains provider density, not delivered care.

- **About a quarter of the death records are suppressed** to protect privacy in
  small areas. They're imputed within their published bounds and the resulting
  uncertainty is carried through, but imputed is not measured.

- **The published intervals are still a lower bound, but only just.** Seven
  sources of uncertainty are now propagated, including the CDC's credible
  intervals on modelled prevalence and the Census margins on both the survey
  indicators and the age-standardisation denominators. Together they widened
  the median band from 222 places to 300. One source remains outside:
  ZIP-to-tract allocation uncertainty in the residential ratios used to push
  ZIP-coded death counts onto tracts.

- **This is a research tool, not a clinical or policy instrument.** It's for
  finding places worth looking at more closely.

---

## Repository layout

```
lib/                  the load-bearing maths, unit tested
  standard_population   2000 US Standard Population, collapsed to CDPH bands
  geography             canonical keys, ZIP→tract allocation, ZCTA rollup
  spatial               tract↔ZCTA crosswalk, population-weighted centroids
  placenames            town and county names, by population-weighted centroid
  counties              population-weighted county rollups of a ZCTA index
  deaths                suppression-aware reader, age standardisation
  mortality             the full death→rate chain
  accessibility         E2SFCA spatial access over a travel-cost matrix
  routing               OSRM drive-time matrices, snapping and candidate filter
  composite             normalisation, weighting, aggregation
  uncertainty           Monte Carlo rank intervals
  acs_moe               ACS margin-of-error arithmetic, which is not the
                        obvious arithmetic
  hotspots              Getis-Ord Gi*, consensus across neighbourhood sizes
  contracts / validate  Pandera schemas enforced at every layer boundary,
                        bronze on read and every gold table on write

pipelines/
  ingest/               one loader per source
  run_*.py              one runner per output, each reproducible alone
  validate_*.py         external validation against held-out data

tests/                158 tests, mostly known-answer checks on the maths
config/sources.yaml   every dataset: URL, grain, vintage, ingestion notes
web/                  Next.js site (static export) + MapLibre map
data/                 generated, gitignored
```

The tests are worth a look if you're evaluating the code. The interesting ones
aren't coverage padding: they pin the direction of the aggregation, the
conservation identity of the accessibility model, the rule that a suppressed
death record must never be read as zero, and the rule that a rate with a zero
denominator is undefined rather than zero. That last one is there because
getting it wrong put an airport and a film studio backlot — neither with any
residents — into the published ranking at 4th worst in California.

---

## Running it

**You'll need** Python 3.12, a free [Census API
key](https://api.census.gov/data/key_signup.html) in a `.env` file, the source
data downloaded (see `config/sources.yaml` for every URL), and `tippecanoe` for
the map tiles.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

make test                                  # 158 tests, no data needed
export MEDIVU_DATA=~/Downloads/datasets

# Accessibility runs over road drive times, which needs a routing graph first.
# Build it once (~20 min), keep the server up while the matrices are computed.
brew install osrm-backend                  # or Docker; see the Makefile
make osrm-graph
make osrm-serve
make drivetime                             # caches the tract-facility matrices

make all                                   # the whole pipeline
```

`make all TRAVEL=haversine` skips the routing entirely and reproduces the
original straight-line model, which is kept runnable so the two can be
compared. Nothing falls back silently: if drive time is selected and no cached
matrix exists, the run stops rather than quietly changing what it measures.

`make help` lists the individual stages. Each runner is independently
reproducible, so you can rebuild one indicator without redoing the rest. The
NPPES step is the slow one: it scans an 11GB file, so its output is cached
separately and the accessibility model can be re-run without repeating it.

**The website:**

```bash
cd web && npm install && npm run dev
```

Every number on the site is read from JSON that the pipeline generates. Nothing
is typed into the pages, so rerunning the pipeline updates the prose. That's
deliberate: a site whose text contradicts its own data is worse than one that
quotes no numbers at all.

---

## Using the data

The full table — one row per ZIP code area, every indicator, the rank
interval, the worst-decile probability and the cluster classification — is
published as CSV at
[`/data/medivu_zcta.csv`](https://medi-vu-deep.vercel.app/data/medivu_zcta.csv),
with a data dictionary on the site's [Data page](https://medi-vu-deep.vercel.app/datasets/).
It is licensed CC BY 4.0; cite as

> Medi-Vu, California healthcare access index, data build *date* (from
> `summary.json`). https://github.com/pTidke/medi-vu-deep

An area or a map layer can be linked directly: the map keeps its state in the
URL, e.g. `/?area=96058&layer=rank_equal`.

---

## Data sources

All public. Full detail including grain, licence and known limitations is in
`config/sources.yaml` and on the site's data page.

CDPH death profiles by ZIP (2019–24) · CDC PLACES (2025) · HCAI primary care
clinic utilization (2024) · American Community
Survey (2020–24) · NPPES provider registry · HRSA health centres and shortage
designations · CDC/ATSDR Social Vulnerability Index (2022) · Census TIGER/Line
(2025) places, counties and ZCTAs, and Centers of Population (2020) · HUD
ZIP-to-tract crosswalk.

---

## Background

This rebuilds an earlier San Diego County student project. The original summed
five indicators with hand-picked weights and mapped crude death rates. Four
things were wrong with that, and fixing them is most of what this repository is:

1. **Crude death rates map where old people live.** Now age-standardised, so an
   older population doesn't by itself register as underserved.
2. **Counting facilities inside a boundary isn't access.** People cross ZIP lines
   for care. Now modelled as a floating catchment with distance decay and
   competition between areas for the same providers.
3. **Weights were asserted, not argued.** Now three schemes are published side by
   side, and their agreement is measured and reported.
4. **A single rank implies certainty nobody has.** Now every rank carries an
   interval from simulation, and the map shows which areas can't be placed
   confidently.

## Status

Working end to end: pipeline, drive-time routing, index, uncertainty, spatial
clustering, validation, tiles, site. Releases are listed in
[CHANGELOG.md](CHANGELOG.md).

Next piece of work, with the options written up:
[docs/next-allocation-uncertainty.md](docs/next-allocation-uncertainty.md) —
the one source of uncertainty not yet propagated into the published intervals.

## Licence

Code is MIT ([LICENSE](LICENSE)). The published data — everything under
`web/public/data/` and the tile archive — is CC BY 4.0
([DATA_LICENSE](DATA_LICENSE)), with OpenStreetMap's ODbL attribution carrying
through to anything derived from drive times.

Corrections and questions: [GitHub Issues](https://github.com/pTidke/medi-vu-deep/issues).
