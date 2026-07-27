# Next: ZIP-to-tract allocation uncertainty

The last entry in `not_propagated`. This document is the handoff — it should be
enough to pick the work up cold.

---

## Where things stand

Seven sources of uncertainty are propagated into the published rank intervals.
One is not:

```
propagated:
  Poisson sampling variation in death counts
  Suppression interval on imputed death cells (1-10 per cell)
  Catchment size (lognormal around a 25.5-minute drive)
  Weight-scheme choice (Dirichlet around the base scheme)
  PLACES model credible intervals on chronic-disease prevalence
  ACS margins of error on the barrier shares
  ACS margins of error on the age-standardisation denominators

not_propagated:
  ZIP-to-tract allocation uncertainty          <- this
```

Adding the six above moved the median rank interval from **222 places to 302**
and cut the areas that can be placed confidently from 95 to 85. Every one of
them made the published claims weaker, which is the direction that suggests
they were right to add.

## What the allocation actually does

CDPH publishes deaths by **ZIP**. Everything else in the index is keyed on
**ZCTA**, via tracts. So death counts are pushed from ZIP to tract using HUD's
crosswalk, then rolled up:

```
lib/geography.py:44   allocate_zip_to_tract(..., ratio_col="res_ratio")
lib/mortality.py:76   step 5 of the death -> rate chain
lib/uncertainty.py:102 the same allocation inside the Monte Carlo
```

`res_ratio` is the share of a ZIP's **residential addresses** that fall in a
given tract. A ZIP with 40% of its addresses in tract A gets 40% of its deaths
assigned there.

## Why this one is harder than the other six

Every source already propagated came with a published measure of its own error:

| source | what shipped with it |
|---|---|
| ACS | margins of error, per variable |
| PLACES | 95% credible intervals, per measure |
| death counts | a count, so Poisson is derivable |
| suppression | published bounds (1–10) |
| catchment | a parameter we chose, so a prior is ours to state |

HUD publishes **none**. The crosswalk file has exactly four numeric columns and
not one of them is an uncertainty:

```
zip  geoid  city  state  res_ratio  bus_ratio  oth_ratio  tot_ratio
```

There are no address counts, no margins, no vintage-to-vintage variance. So
this cannot be *propagated* the way the others were — it has to be **modelled**,
and the model is a claim the project would then be making on its own behalf.

That is the real decision here, and it is worth taking deliberately rather than
picking whichever distribution is easiest to code.

## Three approaches, with the honest objection to each

### 1. Dirichlet around the published ratios

Treat each ZIP's allocation vector as a Dirichlet draw centred on `res_ratio`,
with a concentration parameter α controlling how much it can move.

- **For:** it is the natural distribution over a simplex, guarantees the
  allocations still sum to 1, and matches how the weight-scheme uncertainty is
  already handled (`lib/uncertainty.draw_weights`) — so there is a pattern in
  the codebase to follow.
- **Against:** α has to come from somewhere. The honest version ties it to the
  number of addresses behind each ratio, and **HUD does not publish that**.
  Picking α by feel means the interval width is set by a number nobody can
  defend.

### 2. Vintage-to-vintage variance

HUD reissues the crosswalk quarterly. Download several vintages, measure how
much `res_ratio` actually moves for the same (zip, tract) pair, and use that
empirical spread as the error.

- **For:** it is *measured* rather than assumed, which is the standard this
  project holds everything else to. It also captures something real: address
  churn, and HUD's own methodology changes.
- **Against:** it measures instability over time, not error at a point in time.
  A ratio that is stable across quarters can still be systematically wrong. It
  is a lower bound on the error, and should be described as one.
- **Cost:** a few more downloads, each a ~40 MB xlsx.

### 3. State it and stop

Leave it unpropagated, and say clearly on the methodology page that the
intervals exclude it and in which direction that biases them.

- **For:** intervals are already described as a lower bound; this is
  consistent, costs nothing, and invents nothing.
- **Against:** it is the last item on the list, and closing it would let the
  project say every source it knows about is accounted for.

**Recommendation: (2), falling back to (3).** Measured beats assumed, and if the
vintages turn out to move so little that the effect is invisible, that is itself
a publishable result — "we checked, and it does not matter" is a finding.
Reaching for (1) with a hand-picked α would be the one place in this pipeline
where an interval width came from taste.

## Where the code goes

Follow the shape of the PLACES work, which is the closest precedent
(commit `746ce97`-ish era, `draw_prevalence`):

1. **`lib/uncertainty.py`** — add `draw_allocation(...)` beside `draw_asmr`,
   `draw_prevalence`, `draw_sigma`. Returns per-draw allocation ratios.
2. **`lib/uncertainty.build_zcta_band_table`** (line ~102) is where `res_ratio`
   multiplies the deaths. This is the point that has to vary per draw, and it
   is currently *outside* the draw loop — the band table is built once. Moving
   it inside is the main structural change, and it will be the expensive part:
   check the runtime before and after, because this loop already runs 500 times.
3. **`pipelines/run_uncertainty_full.py`** — wire it in beside the other draws,
   and print a one-line summary the way the others do
   (`denominator margin: median 15.5% ...`).
4. **`pipelines/run_export_web.py`** — move the string from `not_propagated`
   to `propagated` in `build_uncertainty()`. The methodology page renders both
   lists straight from that JSON, so no page edit is needed.
5. **Tests** — `tests/test_gold_contracts.py` has the pattern. Pin that
   allocations still sum to 1 per ZIP after resampling; that is the invariant
   the whole method rests on.

## How to know it worked

```bash
make uncertainty && make web
python -c "
import json; u=json.load(open('web/public/data/uncertainty.json'))
print('propagated:', len(u['propagated']), ' not:', len(u['not_propagated']))
print('median width should be >= 302:', json.load(open('web/public/data/summary.json'))['rank_width_median'])
"
```

Expect the median rank width to **rise** from 302 and the confidently-placed
count to **fall** from 85. If either moves the other way, something is wrong —
adding a source of uncertainty cannot make the index more certain.

## Two traps this pipeline has already been bitten by

- **Do not let it silently do nothing.** `draw_prevalence` holds a ZCTA's point
  estimate fixed when no standard error is published, which is correct but
  invisible. Print how many ZIPs actually got resampled, or a run with a broken
  join will look identical to a run that worked.
- **Do not build a second allocator.** `allocate_zip_to_tract` in
  `lib/geography.py` and the inline multiply in `lib/uncertainty.py:105` are
  already two places that apply `res_ratio`. Two implementations of one rule is
  exactly what put a zero-population airport into the published ranking at 4th
  worst in California (see `tests/test_gold_contracts.py`, which opens with
  that story). If the deterministic path and the Monte Carlo path are going to
  allocate, they should call the same function.

## Context you will want

- `README.md` — "What it can't do" lists the current limitations verbatim.
- `tests/test_gold_contracts.py` — the module docstring explains the failure
  mode this codebase is most careful about, and why the contracts exist.
- `lib/uncertainty.py` — `draw_asmr`, `draw_prevalence`, `draw_sigma` are the
  three existing draws; each docstring states what it does *not* model.
- `make test` — 168 tests, no data needed.
