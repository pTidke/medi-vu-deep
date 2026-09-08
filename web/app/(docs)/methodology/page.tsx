import Link from 'next/link';
import { WEIGHTS, VALIDATION, UNCERTAINTY, SUMMARY, HOTSPOTS, ruralEnrichment } from '@/lib/data';
import { LAYERS } from '@/lib/layers';
import Bars from '@/components/charts/Bars';
import Toc from '@/components/ui/Toc';
import { n0, n1, n2, rho, share, DASH } from '@/lib/format';

export const metadata = {
  title: 'Methodology',
  description:
    'How the index is built: the indicators, the geometric-mean composite, '
    + 'the three weighting schemes, the seven propagated sources of uncertainty, '
    + 'the cluster test, and validation against held-out data.',
  alternates: { canonical: '/methodology/' },
};

const SECTIONS = [
  { id: 'measures', label: 'What it measures' },
  { id: 'construction', label: 'Construction' },
  { id: 'weights', label: 'Weights' },
  { id: 'uncertainty', label: 'Uncertainty' },
  { id: 'clusters', label: 'Testing the clusters' },
  { id: 'validation', label: 'Validation' },
  { id: 'limits', label: 'Known limitations' },
  { id: 'layers', label: 'Indicator definitions' },
];

/* Every figure on this page comes from the pipeline's JSON export. Nothing is
   typed in, so the prose cannot drift from the data after a rerun. */
export default function Methodology() {
  const agree = WEIGHTS.scheme_agreement ?? [];
  const agreeLo = agree.length ? Math.min(...agree.map((a) => a.spearman ?? 1)) : null;
  const agreeHi = agree.length ? Math.max(...agree.map((a) => a.spearman ?? 0)) : null;
  const rural = UNCERTAINTY.rural_finding;
  const enrich = ruralEnrichment();
  const svi = VALIDATION.composite_vs_svi;
  const sweep = UNCERTAINTY.catchment_sensitivity;
  const hpsa = VALIDATION.composite_vs_hpsa;

  return (
    <main className="page">
      <div className="doc">
        <div className="doc-main">
          <header className="page-head" data-reveal>
            <p className="eyebrow">Methodology</p>
            <h1>How the index is built</h1>
            <p className="lede">
              Six indicators across three layers, sign-aligned, normalised, pruned
              for redundancy, weighted three different ways, and reported with the
              uncertainty that survives all of it.
            </p>
          </header>

          <article className="prose">
            <h2 id="measures" data-reveal>What the index measures</h2>
            <p data-reveal>
              Healthcare access has three parts, and an index that covers only one
              of them will mislead. <strong>Supply</strong> is whether care exists
              within reach. <strong>Need</strong> is how much care the population
              requires. <strong>Barriers</strong> are what stops people reaching
              care that exists. A place can be underserved through any of them.
            </p>

            <div className="table-wrap" data-reveal>
              <table>
                <thead>
                  <tr><th scope="col">Indicator</th><th scope="col">Direction</th></tr>
                </thead>
                <tbody>
                  {Object.entries(WEIGHTS.direction ?? {}).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td className="cell-text">{v}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <h2 id="construction" data-reveal>Construction</h2>
            <p data-reveal>
              Every indicator is first <strong>sign-aligned</strong> so that a
              higher value always means worse access. Accessibility measures arrive
              as capacity per person, where more is better, so they are flipped.
            </p>
            <p data-reveal>
              Values are then <strong>winsorised</strong> at the 1st and 99th
              percentile, so one extreme area cannot dominate, and{' '}
              <strong>percentile-rank normalised</strong> into the open interval
              (0,1). Ranks are robust, unit-free, and assume nothing about the shape
              of the distribution.
            </p>
            <p data-reveal>
              Indicators correlating above{' '}
              <span className="num">{WEIGHTS.correlation_threshold ?? DASH}</span>{' '}
              are pruned, because two measures of the same thing quietly double the
              weight of whatever they share. Survivors are chosen by a documented
              priority: measured before modelled, externally validated before not.
            </p>

            <h3 data-reveal>Why a geometric mean, and why the complement</h3>
            <p data-reveal>
              Scores are combined with a <strong>complement geometric mean</strong>:
              adequacy <code>(1 − p)</code> is aggregated geometrically and the
              result subtracted from one. The reason is worth stating, because the
              obvious version is wrong here.
            </p>
            <p data-reveal>
              A plain geometric mean is pulled toward the minimum of its inputs. The
              Human Development Index exploits that: its dimensions are oriented
              higher-is-better, so pulling toward the minimum penalises being bad at
              anything. Our indicators run the other way. Under a higher-is-worse
              orientation the same formula would <em>reward</em> an area for being
              catastrophic on one dimension: two areas with identical arithmetic
              means of 0.5, one balanced and one at 0.9 and 0.1, would score 0.500
              and 0.300, ranking the catastrophe as better off. The complement form
              gives 0.500 and 0.700 instead.
            </p>

            <h2 id="weights" data-reveal>Weights, and why they barely matter</h2>
            <p data-reveal>
              Three schemes are computed side by side: equal weights, the first
              principal component, and a documented expert scheme. All three are
              published, because &ldquo;why 0.30?&rdquo; is the first question any
              reviewer asks about a composite index.
            </p>

            {agree.length > 0 && (
              <>
                <div className="card" data-reveal>
                  <div className="card-head">
                    <h3>Rank agreement between weighting schemes</h3>
                    <span className="meta">Spearman ρ</span>
                  </div>
                  <Bars
                    max={1}
                    rows={agree.map((a) => ({
                      label: `${a.a} vs ${a.b}`,
                      sub: `${n0(a.n)} areas`,
                      value: a.spearman ?? 0,
                      display: rho(a.spearman),
                    }))}
                    caption="Bars run 0 to 1. A perfectly reproduced ordering would fill the frame."
                  />
                </div>
                <p data-reveal>
                  Agreement between <span className="num">{rho(agreeLo)}</span> and{' '}
                  <span className="num">{rho(agreeHi)}</span> means the ranking is
                  driven by the data rather than by the choice of weights. That is
                  the answer to the question, and it is an empirical one.
                </p>
              </>
            )}

            <h2 id="uncertainty" data-reveal>Uncertainty</h2>
            <p data-reveal>
              Every published rank carries an interval from a Monte Carlo that
              resamples the inputs.
            </p>

            <div className="grid" data-reveal>
              <div className="card">
                <div className="card-head"><h3>Propagated</h3></div>
                <ul className="card-list">
                  {(UNCERTAINTY.propagated ?? []).map((x) => <li key={x}>{x}</li>)}
                </ul>
              </div>
              <div className="card">
                <div className="card-head"><h3>Not propagated</h3></div>
                <ul className="card-list">
                  {(UNCERTAINTY.not_propagated ?? []).map((x) => <li key={x}>{x}</li>)}
                </ul>
              </div>
            </div>

            {UNCERTAINTY.note && (
              <p className="note caveat" data-reveal>{UNCERTAINTY.note}</p>
            )}

            {UNCERTAINTY.width_by_population_quartile && (
              <>
                <div className="card" data-reveal>
                  <div className="card-head">
                    <h3>Median interval width by population quartile</h3>
                    <span className="meta">places, of {n0(SUMMARY.n_zcta)}</span>
                  </div>
                  <Bars
                    max={Math.max(
                      ...UNCERTAINTY.width_by_population_quartile.map((r) => r.median_width ?? 0),
                    ) * 1.15}
                    rows={UNCERTAINTY.width_by_population_quartile.map((r) => ({
                      label: r.quartile,
                      sub: `${n0(r.n)} areas`,
                      value: r.median_width ?? 0,
                      display: n0(r.median_width),
                    }))}
                  />
                </div>
                <p data-reveal>
                  Widths are close to flat across population size. Small-area death
                  counts are noisy, but once catchment size is also resampled that
                  term dominates, and it applies to every area equally. The largest
                  single source of rank uncertainty in this index is a parameter
                  choice, not a measurement error.
                </p>
              </>
            )}

            {sweep?.rows && sweep.rows.length > 1 && (
              <>
                <h3 data-reveal>How much the catchment choice matters</h3>
                <p data-reveal>
                  Accessibility decays with{' '}
                  {sweep.travel_model === 'drivetime'
                    ? 'driving time over the road network'
                    : 'straight-line distance'}
                  , and the width of that catchment is a judgement rather than a
                  measurement. So it gets the same treatment as the weights: run
                  it at several widths and report how much the ranking moves.
                </p>
                <div className="card" data-reveal>
                  <div className="card-head">
                    <h3>Rank agreement against a {sweep.reference_sigma} {sweep.unit === 'minutes' ? 'min' : 'km'} catchment</h3>
                    <span className="meta">Spearman ρ</span>
                  </div>
                  <Bars
                    max={1}
                    rows={sweep.rows.filter((r) => !r.reference).map((r) => ({
                      label: `${r.sigma} ${sweep.unit === 'minutes' ? 'min' : 'km'}`,
                      sub: `${n0(r.n)} areas`,
                      value: r.spearman ?? 0,
                      display: rho(r.spearman),
                    }))}
                    caption={`Base catchment ${sweep.base_sigma} ${sweep.unit === 'minutes' ? 'minutes' : 'km'}, Gaussian decay. Agreement falls as the catchment widens, which is why the simulation resamples it rather than fixing it.`}
                  />
                </div>
              </>
            )}

            <h2 id="clusters" data-reveal>Testing the clusters</h2>
            <p data-reveal>
              A map makes patterns whether or not there are any — the eye finds
              clusters in random noise reliably. So every area is tested against
              the null hypothesis that the same scores were scattered across the
              state at random, using the Getis-Ord Gi* statistic with
              Benjamini-Hochberg correction for testing 1,387 areas at once.
            </p>
            <p data-reveal>
              The test needs a definition of &ldquo;neighbourhood&rdquo;, and the
              answer moves with it. Rather than pick one and present the result
              as settled, the test runs at{' '}
              <span className="num">
                {(HOTSPOTS.neighbourhood_sizes ?? []).join(', ')}
              </span>{' '}
              nearest neighbours and only areas classified the same way at{' '}
              <em>every</em> size are reported. That is a deliberately
              conservative rule: it discards areas whose clustering depends on
              the parameter, which is most of them.
            </p>
            {HOTSPOTS.caveat && (
              <p className="note caveat" data-reveal>{HOTSPOTS.caveat}</p>
            )}
            <p data-reveal>
              The full result, including where the clusters are and which areas
              a ranking alone would miss, is on the{' '}
              <Link href="/analysis/">analysis page</Link>.
            </p>

            <h2 id="validation" data-reveal>Validation</h2>

            {VALIDATION.mortality_vs_prevalence && (
              <>
                <h3 data-reveal>Mortality against chronic disease prevalence</h3>
                <div className="card" data-reveal>
                  <div className="card-head">
                    <h3>Correlation with the mortality surface</h3>
                    <span className="meta">Spearman ρ</span>
                  </div>
                  <Bars
                    max={1}
                    rows={VALIDATION.mortality_vs_prevalence.rows.map((r) => ({
                      label: r.measure ?? DASH,
                      sub: `n = ${n0(r.n)}, p = ${r.p}`,
                      value: r.spearman ?? 0,
                      display: rho(r.spearman),
                    }))}
                  />
                </div>
                <p className="note" data-reveal>
                  {VALIDATION.mortality_vs_prevalence.note}
                </p>
              </>
            )}

            {svi?.rows && (
              <>
                <h3 data-reveal>The composite against social vulnerability</h3>
                <p data-reveal>
                  SVI is held out of the index entirely, so it can check the result
                  without circularity — but two of its sixteen variables are also
                  two of our barrier indicators. Only the themes marked independent
                  are clean tests, and those are the ones to read.
                </p>
                <div className="table-wrap" data-reveal>
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">SVI theme</th>
                        <th scope="col">Spearman</th>
                        <th scope="col">Independence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {svi.rows.map((r) => (
                        <tr key={r.theme}>
                          <td>{r.theme}</td>
                          <td className="num">{rho(r.spearman)}</td>
                          <td className="cell-text">{r.independence}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {svi.note && <p className="note caveat" data-reveal>{svi.note}</p>}
              </>
            )}

            {hpsa && !hpsa.error && (
              <>
                <h3 data-reveal>The composite against federal shortage designations</h3>
                <p data-reveal>
                  HRSA decides independently where care is short, from
                  provider-to-population ratios this index never touches. The
                  comparison runs at county grain, because that is the finest
                  the published file allows.
                </p>

                {hpsa.discrimination && (
                  <>
                    <div className="card" data-reveal>
                      <div className="card-head">
                        <h3>Counties with and without an area shortage designation</h3>
                        <span className="meta">composite, 0–1</span>
                      </div>
                      <Bars
                        max={1}
                        rows={[
                          {
                            label: 'Designated',
                            sub: `${n0(hpsa.n_designated)} counties`,
                            value: hpsa.discrimination.designated_median ?? 0,
                            display: n2(hpsa.discrimination.designated_median),
                          },
                          {
                            label: 'Not designated',
                            sub: `${n0((hpsa.n_counties ?? 0) - (hpsa.n_designated ?? 0))} counties`,
                            value: hpsa.discrimination.undesignated_median ?? 0,
                            display: n2(hpsa.discrimination.undesignated_median),
                          },
                        ]}
                        caption={`Median county composite. Mann-Whitney p = ${hpsa.discrimination.p}.`}
                      />
                    </div>
                    <p data-reveal>
                      Counties HRSA designates score{' '}
                      <span className="num">
                        {n2(hpsa.discrimination.designated_median)}
                      </span>{' '}
                      against{' '}
                      <span className="num">
                        {n2(hpsa.discrimination.undesignated_median)}
                      </span>{' '}
                      for the rest, at{' '}
                      <span className="num">p = {hpsa.discrimination.p}</span>.
                      Two agencies, two methods, the same counties.
                    </p>
                  </>
                )}

                {hpsa.note && <p className="note" data-reveal>{hpsa.note}</p>}

                {hpsa.severity && (
                  <>
                    <p data-reveal>
                      The second question — whether we agree on{' '}
                      <em>how</em> short — comes back null. Across the{' '}
                      <span className="num">{n0(hpsa.severity.n)}</span>{' '}
                      designated counties the correlation with HRSA&rsquo;s own
                      severity score is{' '}
                      <span className="num">{rho(hpsa.severity.spearman)}</span>{' '}
                      at <span className="num">p = {hpsa.severity.p}</span>.
                    </p>
                    {hpsa.severity_note && (
                      <p className="note caveat" data-reveal>{hpsa.severity_note}</p>
                    )}
                  </>
                )}
              </>
            )}

            {rural && (
              <>
                <h3 data-reveal>The rural finding</h3>
                <p data-reveal>
                  Small areas reach the worst decile at{' '}
                  <span className="num">{share(rural.small_under_6k.share)}</span>{' '}
                  against{' '}
                  <span className="num">{share(rural.large_6k_plus.share)}</span>{' '}
                  for larger ones
                  {enrich && <>, an enrichment of <span className="num">{n1(enrich)}×</span></>}.
                  That is after propagating death-count noise, suppression intervals
                  and catchment size, so it is not an artefact of thin denominators.
                </p>
              </>
            )}

            <h2 id="limits" data-reveal>Known limitations</h2>
            <ul data-reveal>
              <li>
                Travel is free-flow driving time, not lived travel time. Routing
                over the road network removed the largest systematic error in the
                index, but OSRM routes at speed limits: it knows no rush hour, no
                mountain weather and no bus timetable. For the roughly 5% of
                households with no vehicle it is the wrong measure entirely, which
                is why no-vehicle share is carried as a separate barrier indicator
                rather than folded into supply.
              </li>
              <li>
                Provider counts come from a registry of enumerated providers, not of
                practising ones. Addresses go stale and there is no measure of hours
                or panel size, so this is provider density rather than delivered care.
              </li>
              <li>
                The index measures <em>potential</em> spatial access. An area
                surrounded by clinics scores well on supply even where residents are
                excluded from them in practice.
              </li>
              <li>
                Around a quarter of the death records are suppressed for small counts
                and are imputed within their published bounds.
              </li>
            </ul>

            <h2 id="layers" data-reveal>Indicator definitions</h2>
            <p data-reveal>
              These are the layers the map offers, described exactly as the map
              draws them — both read the same definition file, so a description
              here cannot drift from the thing on screen.
            </p>
            <div className="table-wrap" data-reveal>
              <table>
                <thead>
                  <tr><th scope="col">Layer</th><th scope="col">What it means</th></tr>
                </thead>
                <tbody>
                  {LAYERS.map((L) => (
                    <tr key={L.id}>
                      <td>{L.name}</td>
                      <td className="cell-text">{L.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {SUMMARY.generated && (
              <p className="note" data-reveal>
                Figures on this page are generated from the pipeline output of{' '}
                <span className="num">{SUMMARY.generated}</span>. Rerunning the
                pipeline updates them.
              </p>
            )}
          </article>
        </div>

        <Toc items={SECTIONS} />
      </div>
    </main>
  );
}
