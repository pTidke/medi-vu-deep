import RankInterval from './RankInterval';
import { n0, share } from '@/lib/format';
import s from './charts.module.css';

/**
 * One area, named, with the span its rank could plausibly occupy.
 *
 * Extracted because the analysis page was building this out of six nested
 * inline style objects — a flex row, a name at 14.5px, a ZIP at .86em, a meta
 * line at 12px — none of which came from the type scale and none of which
 * could be reused. It is the site's most characteristic figure and it was the
 * least componentised thing on it.
 *
 * The name leads and the ZIP follows, quieter and in the mono: a name is prose,
 * a ZIP is an identifier. Same rule as the selected-area panel, so an area
 * reads identically whether you met it on the map or in a list.
 */
export default function RankRow({
  label, geoId, population, prob, median, p05, p95, showScale = false,
}: {
  label?: string | null;
  geoId: string;
  population?: number | null;
  prob?: number | null;
  median?: number | null;
  p05?: number | null;
  p95?: number | null;
  /** End labels are drawn once per list, under the last row. */
  showScale?: boolean;
}) {
  return (
    <div className={s.rankRow}>
      <div className={s.rankHead}>
        <span className={s.rankName}>
          {label ?? geoId}
          {label && <span className="code-sub">{geoId}</span>}
        </span>
        <span className={s.rankMeta}>
          <span className="num">{n0(population)}</span> residents
          <span className={s.rankDot} aria-hidden>·</span>
          worst decile in <span className="num">{share(prob, 0)}</span> of runs
        </span>
      </div>
      {median != null && p05 != null && p95 != null && (
        <RankInterval median={median} p05={p05} p95={p95} height={18} scale={showScale} />
      )}
    </div>
  );
}
