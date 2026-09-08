import { SUMMARY, CSV_PATH, SITE_URL, REPO_URL } from '@/lib/data';
import { LAYERS } from '@/lib/layers';
import { Tiles, Stat } from '@/components/ui/Stat';
import { n0, n1, compact } from '@/lib/format';

export const metadata = {
  title: 'Data',
  description:
    'Download the full table of 1,389 California ZIP code areas as CSV, with a '
    + 'data dictionary, the licence, and every source with its vintage and grain.',
  alternates: { canonical: '/datasets/' },
};

const SOURCES = [
  {
    name: 'CDPH Death Profiles by ZIP Code',
    what: 'All-cause and cause-specific deaths, 2019–24, by ZIP and age band.',
    grain: 'ZIP', licence: 'CHHS Terms of Use',
    caveat: 'Age is crossed with cause only for all-causes, so cause-specific rates cannot be age-standardised at this grain. Counts under 11 are suppressed.',
  },
  {
    name: 'CDC PLACES, 2025 release',
    what: 'Model-based chronic disease prevalence by ZCTA.',
    grain: 'ZCTA', licence: 'Public domain',
    caveat: 'Small-area estimates modelled from survey data, not direct measurements. Not for programme evaluation.',
  },
  {
    name: 'American Community Survey 2020–24',
    what: 'Population by age, insurance coverage, vehicle availability.',
    grain: 'Tract → ZCTA', licence: 'Public domain',
    caveat: 'Margins of error are large for small areas. They are propagated — through the barrier shares and through the population denominators every rate divides by — which is most of why the published intervals are as wide as they are.',
  },
  {
    name: 'NPPES provider registry',
    what: 'Primary care providers by practice ZIP.',
    grain: 'ZIP', licence: 'Public (FOIA)',
    caveat: 'Enumerated, not practising. Addresses go stale and there is no measure of hours or panel size.',
  },
  {
    name: 'HCAI Primary Care Clinic Annual Utilization (2024 final)',
    what: 'California community and free clinics: primary-care provider FTE, encounters, and each clinic’s own coordinates.',
    grain: 'Clinic', licence: 'CHHS Terms of Use',
    caveat: 'Capacity is staffed FTE, not encounters. Encounters would be circular here — a clinic logs more of them partly because more people live near it, and the accessibility model already divides supply by demand.',
  },
  {
    name: 'HRSA Health Center Program sites',
    what: 'Federally qualified health centres and look-alikes, used to cross-check which clinics are federally qualified.',
    grain: 'ZIP', licence: 'Public',
    caveat: 'Site counts only, so it can say where the safety net is but not how big each part of it is. Superseded as a capacity measure by HCAI.',
  },
  {
    name: 'Census TIGER/Line 2025 and Centers of Population',
    what: 'ZCTA, tract, place and county boundaries, plus population-weighted centroids. Places and counties are what turn a ZIP code into a town name.',
    grain: 'Tract, ZCTA, place, county', licence: 'Public domain',
    caveat: 'ZCTA boundaries are 2020 vintage and are not the same objects as postal ZIP codes. Place boundaries do not nest inside them either, so a name is a label for an area, never a claim that the area is that town.',
  },
  {
    name: 'OpenStreetMap, California extract',
    what: 'The road network every drive time is routed over, with OSRM at free-flow speeds.',
    grain: 'Road segment', licence: 'ODbL, attribution required',
    caveat: 'Speed limits, not traffic. The routing knows no rush hour, no mountain weather and no bus timetable, which is why no-vehicle share is carried as a separate barrier.',
  },
  {
    name: 'HUD USPS ZIP-to-tract crosswalk',
    what: 'Residential allocation ratios for pushing ZIP-coded counts to tracts.',
    grain: 'ZIP → tract', licence: 'HUD USER',
    caveat: 'Allocation uncertainty is not propagated into the intervals.',
  },
  {
    name: 'CDC/ATSDR SVI 2022 and HRSA shortage designations',
    what: 'Held out as external validators, never used as index inputs.',
    grain: 'ZCTA, county', licence: 'Public domain',
    caveat: 'Feeding either into the index and then validating against it would be circular.',
  },
];

/* The dictionary for medivu_zcta.csv. Indicator rows take their wording from
   the layer definitions in lib/layers.ts, which are also what the map legend
   and the methodology table print, so a column can only be described one way.
   The rank and probability rows are defined here because no layer draws them
   all. Column ORDER is the exporter's (TABLE_COLUMNS in run_export_web.py). */
const layer = (id: string) => LAYERS.find((l) => l.id === id);
const DICTIONARY: { col: string; meaning: string; unit: string }[] = [
  { col: 'geo_id', meaning: 'ZIP Code Tabulation Area, 2020 vintage. The join key.', unit: 'five digits, as text' },
  { col: 'label', meaning: 'Town or county name for the area. A label, not a claim that the area is that town.', unit: 'text' },
  { col: 'county', meaning: 'County containing the area’s population-weighted centre.', unit: 'text' },
  { col: 'population', meaning: 'Residents, ACS 2020–24.', unit: 'people' },
  { col: 'low_reliability', meaning: 'Too few residents or recorded deaths for a stable rate. Shown on the map with hatching; excluded from headline statistics.', unit: 'true / false' },
  { col: 'rank_median', meaning: 'Median composite rank across simulations. 1 is the worst-served area in California.', unit: 'rank, 1 = worst' },
  { col: 'rank_p05', meaning: 'Lower end of the 90% rank interval: the best the area plausibly is.', unit: 'rank' },
  { col: 'rank_p95', meaning: 'Upper end of the 90% rank interval: the worst it plausibly is.', unit: 'rank' },
  { col: 'rank_width', meaning: 'rank_p95 minus rank_p05. How far the evidence lets the rank move.', unit: 'places' },
  { col: 'prob_worst_decile', meaning: layer('prob_worst_decile')?.note ?? 'Share of simulations placing the area in the bottom decile.', unit: '0 to 1' },
  { col: 'rank_equal', meaning: layer('rank_equal')?.note ?? 'Single-estimate composite rank, no uncertainty.', unit: 'rank, 1 = worst' },
  { col: 'asmr_per_100k', meaning: layer('asmr_per_100k')?.note ?? 'Age-standardised all-cause mortality.', unit: 'deaths per 100,000 per year' },
  { col: 'access_primary_care', meaning: layer('access_primary_care')?.note ?? 'Primary care within reach.', unit: 'providers per 100,000' },
  { col: 'access_safety_net', meaning: 'Community and free clinic capacity within reach, weighted by distance and competition. Capacity is staffed primary-care FTE from HCAI.', unit: 'FTE per 100,000' },
  { col: 'uninsured_pct', meaning: layer('uninsured_pct')?.note ?? 'Share of people with no health insurance.', unit: 'percent' },
  { col: 'no_vehicle_pct', meaning: layer('no_vehicle_pct')?.note ?? 'Households with no vehicle.', unit: 'percent' },
  { col: 'copd_pct', meaning: 'Adults with COPD, CDC PLACES model-based estimate.', unit: 'percent' },
  { col: 'diabetes_pct', meaning: 'Adults with diagnosed diabetes, CDC PLACES model-based estimate.', unit: 'percent' },
  { col: 'chd_pct', meaning: 'Adults with coronary heart disease, CDC PLACES model-based estimate.', unit: 'percent' },
  { col: 'cluster', meaning: layer('consensus')?.note ?? 'Spatial cluster classification at consensus across neighbourhood sizes.', unit: 'hot / cold / none; empty if not tested' },
];

export default function Datasets() {
  const rows = SUMMARY.n_zcta;
  return (
    <main className="page">
      <div className="doc solo">
        <div className="doc-main">
          <header className="page-head" data-reveal>
            <p className="eyebrow">Data</p>
            <h1>Where the numbers come from</h1>
            <p className="lede">
              The full table for download, a dictionary for every column, and
              ten public sources, each with a limitation worth stating before
              someone else finds it.
            </p>
          </header>

          <div data-reveal className="tiles-block">
            <Tiles>
              <Stat
                label="Areas"
                value={n0(SUMMARY.n_zcta)}
                foot={<>{n0(SUMMARY.n_scored)} carry a composite score</>}
              />
              <Stat
                label="Residents"
                value={compact(SUMMARY.population_covered)}
                foot="Covered by the boundaries used"
              />
              <Stat
                label="Small-population flags"
                value={n0(SUMMARY.n_low_reliability)}
                foot="Shown, but excluded from the headline statistics"
              />
              <Stat
                label="Median mortality"
                value={n0(SUMMARY.asmr_median)}
                foot={<>per 100k, age-adjusted · IQR {n0(SUMMARY.asmr_p25)}–{n0(SUMMARY.asmr_p75)}</>}
              />
            </Tiles>
          </div>

          <article className="prose">
            <h2 id="download" data-reveal>Download</h2>
            <p data-reveal>
              Everything the map knows about every area, as one CSV:{' '}
              {rows != null && <><span className="num">{n0(rows)}</span> rows, </>}
              one per ZIP code area, {DICTIONARY.length} columns, sorted
              worst-served first. Unscored areas are kept with their rank fields
              empty, so <em>not scored</em> is distinguishable from{' '}
              <em>not in California</em>.
            </p>
            <div className="card download" data-reveal>
              <div className="card-head">
                <h3><a href={CSV_PATH} download="medivu_zcta.csv">medivu_zcta.csv</a></h3>
              </div>
              <p className="card-body">
                Data build {SUMMARY.generated ?? '—'}. Licensed{' '}
                <a href={`${REPO_URL}/blob/main/DATA_LICENSE`}>CC BY 4.0</a>; drive-time
                derived columns carry{' '}
                <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>&rsquo;s
                ODbL attribution. Cite as:
              </p>
              <pre><code>{`Medi-Vu, California healthcare access index, data build ${SUMMARY.generated ?? 'YYYY-MM-DD'}. ${SITE_URL}`}</code></pre>
            </div>

            <h2 id="dictionary" data-reveal>Data dictionary</h2>
            <p data-reveal>
              Column meanings are the same sentences the map legend and the
              methodology page use, because they are read from the same
              definition. Ranks run from 1, the worst-served area, to{' '}
              <span className="num">{n0(rows)}</span>. The interval is the 5th
              to 95th percentile of an area&rsquo;s rank across the simulations.
            </p>
            <div className="table-wrap" data-reveal>
              <table>
                <thead>
                  <tr><th>Column</th><th>Meaning</th><th>Unit</th></tr>
                </thead>
                <tbody>
                  {DICTIONARY.map((d) => (
                    <tr key={d.col}>
                      <th scope="row"><code>{d.col}</code></th>
                      <td>{d.meaning}</td>
                      <td>{d.unit}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <h2 id="sources" data-reveal>The sources</h2>
            <p data-reveal>
              Each card names what the source provides and what it cannot do. The
              second half is the part that matters: an index is only as honest as
              its weakest input, and every one of these has a boundary.
            </p>

            {/* One card per source rather than a heading-and-note stack. The
                caveat is the point of the page, so it is given equal weight to
                the description instead of being demoted to a footnote. */}
            <div className="grid" data-reveal>
              {SOURCES.map((x) => (
                <div className="card" key={x.name}>
                  <div className="card-head">
                    <h3>{x.name}</h3>
                  </div>
                  <p className="card-body">{x.what}</p>
                  <p className="note caveat">{x.caveat}</p>
                  <div className="legend-row card-foot">
                    <span className="k">Grain <b>{x.grain}</b></span>
                    <span className="k">Licence <b>{x.licence}</b></span>
                  </div>
                </div>
              ))}
            </div>

            <h2 id="coverage" data-reveal>Coverage</h2>
            <p data-reveal>
              The index covers <span className="num">{n0(SUMMARY.n_zcta)}</span> ZIP
              code areas and{' '}
              <span className="num">{n0(SUMMARY.population_covered)}</span>{' '}
              residents. <span className="num">{n0(SUMMARY.n_low_reliability)}</span>{' '}
              areas are flagged as small-population and are shown but treated with
              caution. Statewide medians: age-adjusted mortality{' '}
              <span className="num">{n1(SUMMARY.asmr_median)}</span> per 100,000,
              primary care{' '}
              <span className="num">{n1(SUMMARY.access_primary_care_median_per_100k)}</span>{' '}
              providers per 100,000, uninsured{' '}
              <span className="num">{n1(SUMMARY.uninsured_median_pct)}%</span>,
              no vehicle{' '}
              <span className="num">{n1(SUMMARY.no_vehicle_median_pct)}%</span>.
            </p>
            <p className="note" data-reveal>
              Full detail for every dataset — URL, vintage, grain, licence and
              ingestion notes — lives in <code>config/sources.yaml</code> in the{' '}
              <a href={REPO_URL}>repository</a>, which is what the loaders read.
            </p>
          </article>
        </div>
      </div>
    </main>
  );
}
