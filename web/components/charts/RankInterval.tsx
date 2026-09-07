import { N_ZCTA, WORST_DECILE_FRAC } from '@/lib/layers';
import s from './charts.module.css';

/** Where the worst decile starts, as a percentage across the track. Derived
 *  once here and handed to CSS, which shades the zone and rules its edge. */
const DECILE_EDGE = `${(1 - WORST_DECILE_FRAC) * 100}%`;

/**
 * The project's signature figure: a rank shown as the span it could plausibly
 * occupy, laid out against the full field of areas.
 *
 * A number ("#16") implies a precision the analysis does not have. A span makes
 * the ~220-place uncertainty band physically visible, so the reader sees at a
 * glance how much room there is around the estimate.
 *
 * Worst ranks sit on the right, and the hairline at 90% marks where the worst
 * decile begins — the threshold every claim on the site is stated against. It
 * is drawn in the interface neutral because it is a cut-off we chose, not
 * something measured.
 *
 * The band grows outward from the median rather than sliding in from an edge,
 * so the motion says "this is the estimate, and this is how far it could be
 * wrong" instead of implying a direction the data does not have.
 */
export default function RankInterval({
  median, p05, p95, total = N_ZCTA, height = 30, scale = true,
}: {
  median: number; p05: number; p95: number;
  total?: number; height?: number;
  /** Show the best/worst end labels. Off in dense lists. */
  scale?: boolean;
}) {
  // rank 1 is the worst, so invert to put it at the right edge
  const pos = (r: number) => ((total - r) / total) * 100;
  const left = pos(p95);
  const width = Math.max(pos(p05) - pos(p95), 0.8);
  const med = pos(median);
  // Where the median sits inside the band, so the growth starts there.
  const origin = Math.min(Math.max(((med - left) / width) * 100, 0), 100);

  return (
    <div>
      <div
        className={s.interval}
        style={{ height, '--decile-edge': DECILE_EDGE } as React.CSSProperties}
        role="img"
        aria-label={`Ranked ${median} of ${total}, plausibly between ${p05} and ${p95}`}
      >
        <div className={s.decile} aria-hidden />
        <div className={s.threshold} aria-hidden />
        <div
          className={s.band}
          style={{ left: `${left}%`, width: `${width}%`, transformOrigin: `${origin}% center` }}
        />
        <div className={s.median} style={{ left: `${med}%` }} />
      </div>
      {scale && (
        <div className={s.ends}>
          <span>best of {total.toLocaleString()}</span>
          <span>worst 10% →</span>
        </div>
      )}
    </div>
  );
}
