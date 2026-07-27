import { SUMMARY } from '@/lib/data';
import { Tiles, Stat } from '@/components/ui/Stat';
import { n0, n1, compact } from '@/lib/format';

export const metadata = { title: 'Data' };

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
    caveat: 'Margins of error are large for small areas. They are propagated \u2014 through the barrier shares and through the population denominators every rate divides by \u2014 which is most of why the published intervals are as wide as they are.',
  },
  {
    name: 'NPPES provider registry',
    what: 'Primary care providers by practice ZIP.',
    grain: 'ZIP', licence: 'Public (FOIA)',
    caveat: 'Enumerated, not practising. Addresses go stale and there is no measure of hours or panel size.',
  },
  {
    name: 'HCAI Primary Care Clinic Annual Utilization (2024 final)',
    what: 'California community and free clinics: primary-care provider FTE, encounters, and each clinic\u2019s own coordinates.',
    grain: 'Clinic', licence: 'CHHS Terms of Use',
    caveat: 'Capacity is staffed FTE, not encounters. Encounters would be circular here \u2014 a clinic logs more of them partly because more people live near it, and the accessibility model already divides supply by demand.',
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

export default function Datasets() {
  return (
    <main className="page">
      <div className="doc solo">
        <div className="doc-main">
          <header className="page-head" data-reveal>
            <p className="eyebrow">Data</p>
            <h1>Where the numbers come from</h1>
            <p className="lede">
              Nine public sources, every one of them with a limitation worth
              stating before someone else finds it.
            </p>
          </header>

          <div data-reveal style={{ marginBottom: 40 }}>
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
            <h2 data-reveal>The sources</h2>
            <p data-reveal>
              Each card names what the source provides and what it cannot do. The
              second half is the part that matters: an index is only as honest as
              its weakest input, and every one of these has a boundary.
            </p>

            {/* One card per source rather than a heading-and-note stack. The
                caveat is the point of the page, so it is given equal weight to
                the description instead of being demoted to a footnote. */}
            <div className="grid" data-reveal style={{ margin: '26px 0 34px' }}>
              {SOURCES.map((x) => (
                <div className="card" key={x.name}>
                  <div className="card-head">
                    <h3>{x.name}</h3>
                  </div>
                  <p style={{ fontSize: 13.5, lineHeight: 1.55, color: 'var(--ink-2)', margin: 0 }}>
                    {x.what}
                  </p>
                  <p className="note caveat" style={{ margin: '14px 0 0', fontSize: 12.5 }}>
                    {x.caveat}
                  </p>
                  <div className="legend-row card-foot">
                    <span className="k">Grain <b style={{ color: 'var(--ink-2)', fontWeight: 500 }}>{x.grain}</b></span>
                    <span className="k">Licence <b style={{ color: 'var(--ink-2)', fontWeight: 500 }}>{x.licence}</b></span>
                  </div>
                </div>
              ))}
            </div>

            <h2 data-reveal>Coverage</h2>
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
              ingestion notes — lives in <code>config/sources.yaml</code> in the
              repository, which is what the loaders read.
            </p>
          </article>
        </div>
      </div>
    </main>
  );
}
