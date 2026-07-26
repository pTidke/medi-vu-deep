import { RANKINGS, SUMMARY, UNCERTAINTY, ruralEnrichment } from '@/lib/data';
import RankInterval from '@/components/RankInterval';
import { n0, n1, share, DASH } from '@/lib/format';

export const metadata = { title: 'Analysis — Medi-Vu' };

export default function Analysis() {
  const top = RANKINGS.most_underserved ?? [];
  const rural = UNCERTAINTY.rural_finding;
  const enrich = ruralEnrichment();

  return (
    <main className="prose-page">
      <article className="prose">
        <p className="eyebrow">Analysis</p>
        <h1>What the index found</h1>
        <p className="lede">
          Two kinds of place come out worst, and they get there by different
          routes. One of the two is a pattern a general vulnerability index
          misses entirely.
        </p>

        <h2>Underservice has two shapes</h2>
        <p>
          Remote areas score badly because care is far away. Dense urban areas
          score badly despite being surrounded by providers, because health
          burden and barriers are high. Both are real, and an index built only on
          supply or only on need would surface one and hide the other.
        </p>

        {rural && (
          <>
            <h2>The rural penalty</h2>
            <p>
              Areas under 6,000 residents land in the worst decile{' '}
              <span className="num">{share(rural.small_under_6k.share)}</span> of
              the time, against{' '}
              <span className="num">{share(rural.large_6k_plus.share)}</span> for
              larger ones
              {enrich && <>, an enrichment of <span className="num">{n1(enrich)}×</span></>}.
            </p>
            <p>
              This survives the full uncertainty treatment, which matters because
              small places are exactly where a rate is least stable. It is also
              the pattern that a social vulnerability index tends to miss: those
              indices weight urban poverty and demographic composition, so remote
              communities with heavy health burden do not register.
            </p>
            <p className="note">
              Straight-line distance <em>understates</em> travel cost in
              mountainous terrain, so if anything this finding is conservative.
            </p>
          </>
        )}

        {top.length > 0 && (
          <>
            <h2>The most underserved areas</h2>
            <p>
              Ranked by the median across simulations, with the span each rank
              could plausibly occupy. The spans are wide on purpose: they are the
              honest width of the estimate.
            </p>
            {top.slice(0, 12).map((r) => (
              <div key={r.geo_id} style={{ margin: '26px 0' }}>
                <div style={{
                  display: 'flex', justifyContent: 'space-between',
                  alignItems: 'baseline', marginBottom: 7,
                }}>
                  <span className="num" style={{ fontSize: 17 }}>{r.geo_id}</span>
                  <span style={{ fontSize: 12.5, color: 'var(--muted)' }}>
                    <span className="num">{n0(r.population)}</span> residents ·
                    worst decile in{' '}
                    <span className="num">{share(r.prob_worst_decile, 0)}</span> of runs
                  </span>
                </div>
                {r.rank_median != null && r.rank_p05 != null && r.rank_p95 != null && (
                  <RankInterval
                    median={r.rank_median} p05={r.rank_p05} p95={r.rank_p95}
                    height={22}
                  />
                )}
              </div>
            ))}
          </>
        )}

        <h2>Where the index is least sure</h2>
        <p>
          The median rank interval spans{' '}
          <span className="num">{n0(SUMMARY.rank_width_median)}</span> places out
          of <span className="num">{n0(SUMMARY.n_zcta)}</span>. Only{' '}
          <span className="num">{n0(SUMMARY.n_reliably_worst_decile)}</span> areas
          reach the worst decile in at least 80% of simulations. Everything else
          should be read as a region of the ranking rather than a position in it.
        </p>
        {(RANKINGS.widest_intervals ?? []).length > 0 && (
          <table>
            <thead>
              <tr><th>Area</th><th>Median</th><th>Range</th><th>Residents</th></tr>
            </thead>
            <tbody>
              {RANKINGS.widest_intervals!.slice(0, 8).map((r) => (
                <tr key={r.geo_id}>
                  <td>{r.geo_id}</td>
                  <td className="num">{n0(r.rank_median)}</td>
                  <td className="num">{n0(r.rank_p05)}{DASH}{n0(r.rank_p95)}</td>
                  <td className="num">{n0(r.population)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </article>
    </main>
  );
}
