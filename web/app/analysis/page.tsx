import { RANKINGS, SUMMARY, UNCERTAINTY, HOTSPOTS, ruralEnrichment } from '@/lib/data';
import { CLUSTER } from '@/lib/layers';
import RankInterval from '@/components/charts/RankInterval';
import Bars from '@/components/charts/Bars';
import StackedBar from '@/components/charts/StackedBar';
import Toc from '@/components/ui/Toc';
import { Tiles, Stat } from '@/components/ui/Stat';
import { n0, n1, share, compact, DASH } from '@/lib/format';

export const metadata = { title: 'Analysis' };

const SECTIONS = [
  { id: 'shapes', label: 'Two shapes' },
  { id: 'rural', label: 'The rural penalty' },
  { id: 'worst', label: 'Most underserved' },
  { id: 'clusters', label: 'Clusters, tested' },
  { id: 'unsure', label: 'Least sure' },
];

export default function Analysis() {
  const top = RANKINGS.most_underserved ?? [];
  const rural = UNCERTAINTY.rural_finding;
  const enrich = ruralEnrichment();
  const con = HOTSPOTS.consensus;
  const cross = HOTSPOTS.cross_method;
  const widths = UNCERTAINTY.width_by_population_quartile ?? [];

  // A section is only offered in the contents if the data behind it exists.
  const toc = SECTIONS.filter((x) =>
    (x.id !== 'rural' || rural)
    && (x.id !== 'worst' || top.length > 0)
    && (x.id !== 'clusters' || (con && !HOTSPOTS.error)));

  return (
    <main className="page">
      <div className="doc">
        <div className="doc-main">
          <header className="page-head" data-reveal>
            <p className="eyebrow">Analysis</p>
            <h1>What the index found</h1>
            <p className="lede">
              Two kinds of place come out worst, and they get there by different
              routes. One of the two is a pattern a general vulnerability index
              misses entirely.
            </p>
          </header>

          <div data-reveal style={{ marginBottom: 44 }}>
            <Tiles>
              <Stat
                label="Rural enrichment"
                value={enrich ? n1(enrich) : DASH}
                unit="×"
                foot="How much likelier a small area is to land in the worst decile"
              />
              <Stat
                label="Tested clusters"
                value={n0(con?.hot)}
                foot="Clustered by poor service at every neighbourhood size"
              />
              <Stat
                label="Placed confidently"
                value={n0(SUMMARY.n_reliably_worst_decile)}
                foot="Areas whose worst-decile position survives resampling"
              />
              <Stat
                label="Median rank span"
                value={n0(SUMMARY.rank_width_median)}
                unit={`/ ${n0(SUMMARY.n_zcta)}`}
                foot="The honest width of a typical estimate"
              />
            </Tiles>
          </div>

          <article className="prose">
            <h2 id="shapes" data-reveal>Underservice has two shapes</h2>
            <p data-reveal>
              Remote areas score badly because care is far away. Dense urban areas
              score badly despite being surrounded by providers, because health
              burden and barriers are high. Both are real, and an index built only on
              supply or only on need would surface one and hide the other.
            </p>

            {rural && (
              <>
                <h2 id="rural" data-reveal>The rural penalty</h2>
                <p data-reveal>
                  Areas under 6,000 residents land in the worst decile{' '}
                  <span className="num">{share(rural.small_under_6k.share)}</span> of
                  the time, against{' '}
                  <span className="num">{share(rural.large_6k_plus.share)}</span> for
                  larger ones
                  {enrich && <>, an enrichment of <span className="num">{n1(enrich)}×</span></>}.
                </p>

                <div className="card" data-reveal>
                  <div className="card-head">
                    <h3>Share of areas reliably in the worst decile</h3>
                    <span className="meta">by population</span>
                  </div>
                  <Bars
                    max={0.35}
                    rows={[
                      {
                        label: 'Under 6,000 residents',
                        sub: `${n0(rural.small_under_6k.n_reliably_worst)} of ${n0(rural.small_under_6k.n)} areas`,
                        value: rural.small_under_6k.share,
                        display: share(rural.small_under_6k.share),
                      },
                      {
                        label: '6,000 or more',
                        sub: `${n0(rural.large_6k_plus.n_reliably_worst)} of ${n0(rural.large_6k_plus.n)} areas`,
                        value: rural.large_6k_plus.share,
                        display: share(rural.large_6k_plus.share),
                      },
                    ]}
                    caption="Reliably means the area reaches the bottom decile in at least 80% of simulations."
                  />
                </div>

                <p data-reveal>
                  This survives the full uncertainty treatment, which matters because
                  small places are exactly where a rate is least stable. It is also
                  the pattern that a social vulnerability index tends to miss: those
                  indices weight urban poverty and demographic composition, so remote
                  communities with heavy health burden do not register.
                </p>
                <p className="note" data-reveal>
                  This number has been pushed in both directions by measuring
                  better. Replacing straight-line distance with road drive times
                  raised it, confirming that straight lines understate rural
                  isolation. Weighting safety-net clinics by their staffing
                  rather than counting their doors lowered it again, because the
                  safety net is sited where need is highest and crediting a large
                  health centre properly narrows the gap it exists to close.
                </p>
              </>
            )}

            {top.length > 0 && (
              <>
                <h2 id="worst" data-reveal>The most underserved areas</h2>
                <p data-reveal>
                  Ranked by the median across simulations, with the span each rank
                  could plausibly occupy. The spans are wide on purpose: they are the
                  honest width of the estimate, and the hairline near the right edge
                  is where the worst decile begins.
                </p>

                <div className="card" data-reveal>
                  {top.slice(0, 12).map((r, i) => (
                    <div key={r.geo_id} style={{ margin: i ? '15px 0 0' : 0 }}>
                      <div style={{
                        display: 'flex', justifyContent: 'space-between',
                        alignItems: 'baseline', gap: 16, marginBottom: 7,
                      }}>
                        <span style={{ fontSize: 14.5, fontWeight: 600, letterSpacing: '-.01em' }}>
                          {r.label ?? r.geo_id}
                          {r.label && (
                            <span className="num" style={{ color: 'var(--ink-4)', marginLeft: 8, fontWeight: 400, fontSize: '.86em' }}>
                              {r.geo_id}
                            </span>
                          )}
                        </span>
                        <span style={{ fontSize: 12, color: 'var(--ink-3)' }}>
                          <span className="num">{n0(r.population)}</span> residents ·
                          worst decile in{' '}
                          <span className="num">{share(r.prob_worst_decile, 0)}</span> of runs
                        </span>
                      </div>
                      {r.rank_median != null && r.rank_p05 != null && r.rank_p95 != null && (
                        <RankInterval
                          median={r.rank_median} p05={r.rank_p05} p95={r.rank_p95}
                          height={18} scale={i === top.slice(0, 12).length - 1}
                        />
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}

            {con && !HOTSPOTS.error && (
              <>
                <h2 id="clusters" data-reveal>The clusters, tested</h2>
                <p data-reveal>
                  A pattern on a map means nothing until it has been tested. The eye
                  finds clusters in random noise reliably, so every area was checked
                  against the null hypothesis that the same scores were scattered
                  across the state at random.
                </p>
                <p data-reveal>
                  The test needs a definition of &ldquo;neighbourhood&rdquo;, and the
                  answer moves with it: at a single setting of{' '}
                  <span className="num">{n0(HOTSPOTS.single_k?.k)}</span> neighbours
                  the test returns{' '}
                  <span className="num">{n0(HOTSPOTS.single_k?.hot)}</span> hot areas,
                  roughly triple what survives every setting. So only areas that came
                  back clustered at <em>every</em> definition are reported.
                </p>

                <div className="card" data-reveal>
                  <div className="card-head">
                    <h3>Consensus classification</h3>
                    <span className="meta">
                      k = {(HOTSPOTS.neighbourhood_sizes ?? []).join(', ')}
                    </span>
                  </div>
                  <StackedBar
                    segments={[
                      { label: CLUSTER.hot.label, value: con.hot ?? 0, color: CLUSTER.hot.color },
                      { label: CLUSTER.none.label, value: con.none ?? 0, color: CLUSTER.none.color },
                      { label: CLUSTER.cold.label, value: con.cold ?? 0, color: CLUSTER.cold.color },
                    ]}
                    caption="Every area, classified only where all five neighbourhood sizes agree."
                  />
                </div>

                {(HOTSPOTS.hot_by_region ?? []).length > 0 && (
                  <>
                    <div className="card" data-reveal>
                      <div className="card-head">
                        <h3>Poor-service clusters by county</h3>
                        <span className="meta">top 8</span>
                      </div>
                      <Bars
                        color="var(--hot)"
                        rows={HOTSPOTS.hot_by_region!.slice(0, 8).map((r) => ({
                          label: r.region,
                          value: r.n,
                          display: n0(r.n),
                        }))}
                      />
                    </div>
                    <p data-reveal>
                      Inland and northern California, rather than one contiguous
                      block. Testing at a single neighbourhood size had made the
                      pattern look far more concentrated than it holds up as.
                    </p>
                  </>
                )}

                {cross && (
                  <>
                    <h3 data-reveal>What a ranking cannot see</h3>
                    <p data-reveal>
                      Of{' '}
                      <span className="num">{n0(cross.consensus_hot)}</span>{' '}
                      clustered areas, <span className="num">{n0(cross.both)}</span>{' '}
                      also rank in the worst tenth reliably on their own. The other{' '}
                      <span className="num">{n0(cross.clustered_only)}</span>{' '}
                      are the interesting ones: places that are unremarkable by their
                      own numbers but sit inside a badly served region.
                    </p>
                  </>
                )}

                {(HOTSPOTS.clustered_not_extreme ?? []).length > 0 && (
                  <>
                    <div className="table-wrap" data-reveal>
                      <table>
                        <caption className="sr-only">
                          Clustered areas that do not rank badly on their own
                        </caption>
                        <thead>
                          <tr>
                            <th scope="col">Area</th>
                            <th scope="col">Rank</th>
                            <th scope="col">Gi*</th>
                            <th scope="col">Residents</th>
                          </tr>
                        </thead>
                        <tbody>
                          {HOTSPOTS.clustered_not_extreme!.map((r) => (
                            <tr key={r.geo_id}>
                              <td>
                                {r.label ?? r.geo_id}
                                {r.label && (
                                  <span className="num" style={{ color: 'var(--ink-4)', marginLeft: 8, fontSize: '.9em' }}>
                                    {r.geo_id}
                                  </span>
                                )}
                              </td>
                              <td className="num">{n0(r.rank_median)}</td>
                              <td className="num">{n1(r.gi_star)}</td>
                              <td className="num">{n0(r.population)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <p data-reveal>
                      This is the case for running both tests. The worst-ranked areas
                      in the state are almost all tiny, a few thousand residents at
                      most. These are mid-ranked towns of tens of thousands, and they
                      only look like a problem once you account for the fact that
                      everywhere around them is short of care too. A ranking treats
                      each area as an island. A region is not an island.
                    </p>
                  </>
                )}

                {HOTSPOTS.caveat && (
                  <p className="note caveat" data-reveal>{HOTSPOTS.caveat}</p>
                )}
              </>
            )}

            <h2 id="unsure" data-reveal>Where the index is least sure</h2>
            <p data-reveal>
              The median rank interval spans{' '}
              <span className="num">{n0(SUMMARY.rank_width_median)}</span> places out
              of <span className="num">{n0(SUMMARY.n_zcta)}</span>. Only{' '}
              <span className="num">{n0(SUMMARY.n_reliably_worst_decile)}</span> areas
              reach the worst decile in at least 80% of simulations. Everything else
              should be read as a region of the ranking rather than a position in it.
            </p>

            {widths.length > 0 && (
              <div className="card" data-reveal>
                <div className="card-head">
                  <h3>Median interval width by population quartile</h3>
                  <span className="meta">places, of {n0(SUMMARY.n_zcta)}</span>
                </div>
                <Bars
                  max={Math.max(...widths.map((w) => w.median_width ?? 0)) * 1.15}
                  rows={widths.map((w) => ({
                    label: w.quartile,
                    sub: `${n0(w.n)} areas`,
                    value: w.median_width ?? 0,
                    display: n0(w.median_width),
                  }))}
                  caption="Flat across population size: once catchment distance is resampled, that term dominates, and it applies to every area equally."
                />
              </div>
            )}

            {(RANKINGS.widest_intervals ?? []).length > 0 && (
              <div className="table-wrap" data-reveal>
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Area</th>
                      <th scope="col">Median</th>
                      <th scope="col">Range</th>
                      <th scope="col">Residents</th>
                    </tr>
                  </thead>
                  <tbody>
                    {RANKINGS.widest_intervals!.slice(0, 8).map((r) => (
                      <tr key={r.geo_id}>
                        <td>
                          {r.label ?? r.geo_id}
                          {r.label && (
                            <span className="num" style={{ color: 'var(--ink-4)', marginLeft: 8, fontSize: '.9em' }}>
                              {r.geo_id}
                            </span>
                          )}
                        </td>
                        <td className="num">{n0(r.rank_median)}</td>
                        <td className="num">{n0(r.rank_p05)}–{n0(r.rank_p95)}</td>
                        <td className="num">{compact(r.population)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>
        </div>

        <Toc items={toc} />
      </div>
    </main>
  );
}
