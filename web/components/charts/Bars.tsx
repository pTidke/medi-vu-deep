import s from './charts.module.css';

export interface BarRow {
  /** Row label. Kept short: it competes with the bar for width. */
  label: string;
  value: number;
  /** Secondary line under the label — a count, an n, a qualifier. */
  sub?: string;
  /** Formatted value shown at the tip. Defaults to the raw number. */
  display?: string;
}

/**
 * A single-series horizontal bar chart.
 *
 * One colour for every bar, on purpose. Shading each bar darker-where-bigger
 * would spend the only free channel restating the length, and a value ramp on
 * categories with no natural order is wrong twice over.
 *
 * Values sit in an aligned right-hand column rather than floating at each bar's
 * tip. That keeps the figures readable as a column and means the chart is its
 * own table view: nothing here is reachable only by hovering.
 */
export default function Bars({
  rows, max, color = 'var(--series)', caption,
}: {
  rows: BarRow[];
  /** Scale ceiling. Defaults to the largest value, so bars fill the frame. */
  max?: number;
  color?: string;
  caption?: string;
}) {
  const top = max ?? Math.max(...rows.map((r) => r.value), 0);
  // A zero ceiling would divide by zero; a flat set of zeros is still a valid
  // thing to render, as an empty frame.
  const scale = (v: number) => (top > 0 ? Math.max(v / top, 0) : 0);

  return (
    <div className={s.chart}>
      <div className={s.bars}>
        {rows.map((r, i) => (
          <div className={s.row} key={r.label}>
            <div className={s.label}>
              {r.label}
              {r.sub && <span className={s.sub}>{r.sub}</span>}
            </div>
            <div className={s.track}>
              <div
                className={s.fill}
                style={{
                  width: `${scale(r.value) * 100}%`,
                  background: color,
                  // Stagger, capped so a long list does not turn into a queue.
                  transitionDelay: `${Math.min(i, 9) * 45}ms`,
                }}
              />
            </div>
            <div className={s.value}>{r.display ?? r.value.toLocaleString()}</div>
          </div>
        ))}
      </div>
      {caption && <p className={s.caption}>{caption}</p>}
    </div>
  );
}
