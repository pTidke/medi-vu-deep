import { SUMMARY } from '@/lib/data';
import { n0, n1 } from '@/lib/format';

export const metadata = { title: 'Data — Medi-Vu' };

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
    grain: 'Tract, aggregated to ZCTA', licence: 'Public domain',
    caveat: 'Margins of error are large for small areas and are not yet propagated into the intervals.',
  },
  {
    name: 'NPPES provider registry',
    what: 'Primary care providers by practice ZIP.',
    grain: 'ZIP', licence: 'Public (FOIA)',
    caveat: 'Enumerated, not practising. Addresses go stale and there is no measure of hours or panel size.',
  },
  {
    name: 'HRSA Health Center Program sites',
    what: 'Federally qualified health centres and look-alikes.',
    grain: 'ZIP', licence: 'Public',
    caveat: 'Site counts only; no encounter volume, which lives in a separate release.',
  },
  {
    name: 'Census TIGER/Line 2025 and Centers of Population',
    what: 'ZCTA and tract boundaries, population-weighted centroids.',
    grain: 'Tract, ZCTA', licence: 'Public domain',
    caveat: 'ZCTA boundaries are 2020 vintage and are not the same objects as postal ZIP codes.',
  },
  {
    name: 'HUD USPS ZIP-to-tract crosswalk',
    what: 'Residential allocation ratios for pushing ZIP-coded counts to tracts.',
    grain: 'ZIP to tract', licence: 'HUD USER',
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
    <main className="prose-page">
      <article className="prose">
        <p className="eyebrow">Data</p>
        <h1>Where the numbers come from</h1>
        <p className="lede">
          Eight public sources, every one of them with a limitation worth stating
          before someone else finds it.
        </p>

        <table>
          <thead><tr><th>Source</th><th>Grain</th><th>Licence</th></tr></thead>
          <tbody>
            {SOURCES.map((s) => (
              <tr key={s.name}>
                <td>{s.name}</td>
                <td style={{ textAlign: 'left', fontFamily: 'var(--sans)' }}>{s.grain}</td>
                <td style={{ textAlign: 'left', fontFamily: 'var(--sans)' }}>{s.licence}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <h2>What each one is, and what it cannot do</h2>
        {SOURCES.map((s) => (
          <div key={s.name}>
            <h3>{s.name}</h3>
            <p>{s.what}</p>
            <p className="note caveat">{s.caveat}</p>
          </div>
        ))}

        <h2>Coverage</h2>
        <p>
          The index covers <span className="num">{n0(SUMMARY.n_zcta)}</span> ZIP
          code areas and{' '}
          <span className="num">{n0(SUMMARY.population_covered)}</span> residents.{' '}
          <span className="num">{n0(SUMMARY.n_low_reliability)}</span> areas are
          flagged as small-population and are shown but treated with caution.
          Statewide medians: age-adjusted mortality{' '}
          <span className="num">{n1(SUMMARY.asmr_median)}</span> per 100,000,
          primary care{' '}
          <span className="num">{n1(SUMMARY.access_primary_care_median_per_100k)}</span>{' '}
          providers per 100,000, uninsured{' '}
          <span className="num">{n1(SUMMARY.uninsured_median_pct)}%</span>.
        </p>
      </article>
    </main>
  );
}
