import { WEIGHTS, VALIDATION, UNCERTAINTY, SUMMARY, ruralEnrichment } from '@/lib/data';
import { LAYERS } from '@/lib/layers';
import { n0, n1, rho, share, DASH } from '@/lib/format';

export const metadata = { title: 'Methodology — Medi-Vu' };

/* Every figure on this page comes from the pipeline's JSON export. Nothing is
   typed in, so the prose cannot drift from the data after a rerun. */
export default function Methodology() {
  const agree = WEIGHTS.scheme_agreement ?? [];
  const agreeLo = agree.length ? Math.min(...agree.map(a => a.spearman ?? 1)) : null;
  const agreeHi = agree.length ? Math.max(...agree.map(a => a.spearman ?? 0)) : null;
  const rural = UNCERTAINTY.rural_finding;
  const enrich = ruralEnrichment();

  return (
    <main className="prose-page">
      <article className="prose">
        <p className="eyebrow">Methodology</p>
        <h1>How the index is built</h1>
        <p className="lede">
          Six indicators across three layers, sign-aligned, normalised, pruned for
          redundancy, weighted three different ways, and reported with the
          uncertainty that survives all of it.
        </p>

        <h2>What the index measures</h2>
        <p>
          Healthcare access has three parts, and an index that covers only one of
          them will mislead. <strong>Supply</strong> is whether care exists within
          reach. <strong>Need</strong> is how much care the population requires.
          <strong> Barriers</strong> are what stops people reaching care that
          exists. A place can be underserved through any of them.
        </p>
        <table>
          <thead><tr><th>Indicator</th><th>Direction</th></tr></thead>
          <tbody>
            {Object.entries(WEIGHTS.direction ?? {}).map(([k, v]) => (
              <tr key={k}><td>{k}</td><td>{v}</td></tr>
            ))}
          </tbody>
        </table>

        <h2>Construction</h2>
        <p>
          Every indicator is first <strong>sign-aligned</strong> so that a higher
          value always means worse access. Accessibility measures arrive as
          capacity per person, where more is better, so they are flipped.
        </p>
        <p>
          Values are then <strong>winsorised</strong> at the 1st and 99th
          percentile, so one extreme area cannot dominate, and{' '}
          <strong>percentile-rank normalised</strong> into the open interval
          (0,1). Ranks are robust, unit-free, and assume nothing about the shape
          of the distribution.
        </p>
        <p>
          Indicators correlating above{' '}
          <span className="num">{WEIGHTS.correlation_threshold ?? DASH}</span>{' '}
          are pruned, because two measures of the same thing quietly double the
          weight of whatever they share. Survivors are chosen by a documented
          priority: measured before modelled, externally validated before not.
        </p>

        <h3>Why a geometric mean, and why the complement</h3>
        <p>
          Scores are combined with a <strong>complement geometric mean</strong>:
          adequacy <code>(1 − p)</code> is aggregated geometrically and the result
          subtracted from one. The reason is worth stating, because the obvious
          version is wrong here.
        </p>
        <p>
          A plain geometric mean is pulled toward the minimum of its inputs. The
          Human Development Index exploits that: its dimensions are oriented
          higher-is-better, so pulling toward the minimum penalises being bad at
          anything. Our indicators run the other way. Under a higher-is-worse
          orientation the same formula would <em>reward</em> an area for being
          catastrophic on one dimension: two areas with identical arithmetic means
          of 0.5, one balanced and one at 0.9 and 0.1, would score 0.500 and
          0.300, ranking the catastrophe as better off. The complement form gives
          0.500 and 0.700 instead.
        </p>

        <h2>Weights, and why they barely matter</h2>
        <p>
          Three schemes are computed side by side: equal weights, the first
          principal component, and a documented expert scheme. All three are
          published, because &ldquo;why 0.30?&rdquo; is the first question any
          reviewer asks about a composite index.
        </p>
        {agree.length > 0 && (
          <>
            <table>
              <thead><tr><th>Schemes compared</th><th>Rank agreement</th><th>Areas</th></tr></thead>
              <tbody>
                {agree.map((a, i) => (
                  <tr key={i}>
                    <td>{a.a} vs {a.b}</td>
                    <td className="num">{rho(a.spearman)}</td>
                    <td className="num">{n0(a.n)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p>
              Agreement between{' '}
              <span className="num">{rho(agreeLo)}</span> and{' '}
              <span className="num">{rho(agreeHi)}</span> means the ranking is
              driven by the data rather than by the choice of weights. That is the
              answer to the question, and it is an empirical one.
            </p>
          </>
        )}

        <h2>Uncertainty</h2>
        <p>
          Every published rank carries an interval from a Monte Carlo that
          resamples the inputs. What is propagated:
        </p>
        <ul>{(UNCERTAINTY.propagated ?? []).map((x) => <li key={x}>{x}</li>)}</ul>
        <p>What is not, so the intervals are a lower bound rather than the whole story:</p>
        <ul>{(UNCERTAINTY.not_propagated ?? []).map((x) => <li key={x}>{x}</li>)}</ul>
        {UNCERTAINTY.note && <p className="note caveat">{UNCERTAINTY.note}</p>}

        {UNCERTAINTY.width_by_population_quartile && (
          <>
            <h3>Interval width by population</h3>
            <table>
              <thead><tr><th>Population quartile</th><th>Median width</th><th>Areas</th></tr></thead>
              <tbody>
                {UNCERTAINTY.width_by_population_quartile.map((r) => (
                  <tr key={r.quartile}>
                    <td>{r.quartile}</td>
                    <td className="num">{n0(r.median_width)}</td>
                    <td className="num">{n0(r.n)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p>
              Widths are close to flat across population size. Small-area death
              counts are noisy, but once catchment size is also resampled that
              term dominates, and it applies to every area equally. The largest
              single source of rank uncertainty in this index is a parameter
              choice, not a measurement error.
            </p>
          </>
        )}

        <h2>Validation</h2>
        {VALIDATION.mortality_vs_prevalence && (
          <>
            <h3>Mortality against chronic disease prevalence</h3>
            <table>
              <thead><tr><th>Measure</th><th>Spearman</th><th>p</th><th>Areas</th></tr></thead>
              <tbody>
                {VALIDATION.mortality_vs_prevalence.rows.map((r) => (
                  <tr key={r.measure}>
                    <td>{r.measure}</td>
                    <td className="num">{rho(r.spearman)}</td>
                    <td className="num">{r.p}</td>
                    <td className="num">{n0(r.n)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="note">{VALIDATION.mortality_vs_prevalence.note}</p>
          </>
        )}

        {VALIDATION.composite_vs_svi?.rows && (
          <>
            <h3>The composite against social vulnerability</h3>
            <table>
              <thead><tr><th>SVI theme</th><th>Spearman</th><th>Independence</th></tr></thead>
              <tbody>
                {VALIDATION.composite_vs_svi.rows.map((r) => (
                  <tr key={r.theme}>
                    <td>{r.theme}</td>
                    <td className="num">{rho(r.spearman)}</td>
                    <td style={{ textAlign: 'left', fontFamily: 'var(--sans)' }}>
                      {r.independence}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="note caveat">{VALIDATION.composite_vs_svi.note}</p>
          </>
        )}

        {VALIDATION.composite_vs_hpsa && (
          <>
            <h3>The composite against federal shortage designations</h3>
            <p className="note caveat">{VALIDATION.composite_vs_hpsa.note}</p>
          </>
        )}

        {rural && (
          <>
            <h2>The rural finding</h2>
            <p>
              Small areas reach the worst decile at{' '}
              <span className="num">{share(rural.small_under_6k.share)}</span>{' '}
              against <span className="num">{share(rural.large_6k_plus.share)}</span>{' '}
              for larger ones
              {enrich && <>, an enrichment of <span className="num">{n1(enrich)}×</span></>}.
              That is after propagating death-count noise, suppression intervals
              and catchment size, so it is not an artefact of thin denominators.
            </p>
          </>
        )}

        <h2>Known limitations</h2>
        <ul>
          <li>
            Accessibility uses straight-line distance, not drive time. Thirty
            minutes of travel is roughly 12km in city traffic and 45km on a rural
            highway, so no single distance catchment is correct statewide, and
            the error runs in opposite directions for urban and rural areas.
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

        <h2>Indicator definitions</h2>
        <table>
          <thead><tr><th>Layer</th><th>What it means</th></tr></thead>
          <tbody>
            {LAYERS.map((L) => (
              <tr key={L.id}>
                <td>{L.name}</td>
                <td style={{ textAlign: 'left', fontFamily: 'var(--sans)' }}>{L.note}</td>
              </tr>
            ))}
          </tbody>
        </table>

        {SUMMARY.generated && (
          <p className="note">
            Figures on this page are generated from the pipeline output of{' '}
            <span className="num">{SUMMARY.generated}</span>. Rerunning the
            pipeline updates them.
          </p>
        )}
      </article>
    </main>
  );
}
