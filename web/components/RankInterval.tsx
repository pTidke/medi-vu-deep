import { N_ZCTA } from '@/lib/layers';

/**
 * The project's signature figure: a rank shown as the span it could plausibly
 * occupy, laid out against the full field of areas.
 *
 * A number ("#16") implies a precision the analysis does not have. A span makes
 * the ~220-place uncertainty band physically visible, so the reader sees at a
 * glance how much room there is around the estimate.
 *
 * Worst ranks sit on the right, matching the map's ramp where bright means worse.
 */
export default function RankInterval({
  median, p05, p95, total = N_ZCTA, height = 30,
}: {
  median: number; p05: number; p95: number; total?: number; height?: number;
}) {
  // rank 1 is the worst, so invert to put it at the right edge
  const pos = (r: number) => ((total - r) / total) * 100;
  const left = pos(p95);
  const width = Math.max(pos(p05) - pos(p95), 0.8);
  const med = pos(median);

  return (
    <div>
      <div
        style={{
          position: 'relative', height, borderRadius: 3,
          background: '#111A1D', border: '1px solid var(--line)',
          overflow: 'hidden',
        }}
        role="img"
        aria-label={`Ranked ${median} of ${total}, plausibly between ${p05} and ${p95}`}
      >
        <div style={{
          position: 'absolute', top: 0, bottom: 0,
          left: `${left}%`, width: `${width}%`,
          background: 'var(--r3)', opacity: .36,
        }} />
        <div style={{
          position: 'absolute', top: -1, bottom: -1,
          left: `${med}%`, width: 2, background: 'var(--r4)',
        }} />
      </div>
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        fontFamily: 'var(--mono)', fontSize: 10.5,
        color: 'var(--dim)', marginTop: 5,
      }}>
        <span>best of {total.toLocaleString()}</span>
        <span>worst</span>
      </div>
    </div>
  );
}
