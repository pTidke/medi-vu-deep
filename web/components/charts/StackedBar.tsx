import s from './charts.module.css';

export interface Segment {
  label: string;
  value: number;
  color: string;
}

/** Relative luminance, so a label inside a segment picks the side of the fill
 *  that actually clears contrast rather than assuming light text always works. */
function inkOn(hex: string): string {
  const h = hex.replace('#', '');
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(h.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.42 ? 'var(--ink)' : '#FFFFFF';
}

/**
 * Part-to-whole across a handful of classes.
 *
 * A bar rather than a donut: the segments here are not close in size, and a
 * bar reads at a glance without asking anyone to compare angles. Segments are
 * separated by a 2px gap in the surface colour, never by a stroke.
 *
 * Inner labels are rendered only where the text demonstrably fits. Below that
 * the count lives in the legend, which is always present — no value is
 * reachable only by hovering.
 */
export default function StackedBar({
  segments, caption,
}: { segments: Segment[]; caption?: string }) {
  const total = segments.reduce((a, x) => a + x.value, 0) || 1;

  return (
    <div className={s.chart}>
      <div className={s.stack} role="img"
        aria-label={segments.map((x) => `${x.label}: ${x.value}`).join(', ')}>
        {segments.map((x, i) => {
          const share = x.value / total;
          return (
            <div
              key={x.label}
              className={s.seg}
              title={`${x.label} — ${x.value.toLocaleString()} (${(share * 100).toFixed(1)}%)`}
              style={{
                flex: `${x.value} 0 0`,
                background: x.color,
                transitionDelay: `${i * 70}ms`,
              }}
            >
              {share >= 0.12 && (
                <span className={s.segLabel} style={{ color: inkOn(x.color) }}>
                  {x.value.toLocaleString()}
                </span>
              )}
            </div>
          );
        })}
      </div>

      <div className="legend-row">
        {segments.map((x) => (
          <span className="k" key={x.label}>
            <i style={{ background: x.color, boxShadow: 'inset 0 0 0 1px var(--line)' }} />
            {x.label}
            <span className="num" style={{ color: 'var(--ink-2)' }}>
              {x.value.toLocaleString()}
            </span>
          </span>
        ))}
      </div>

      {caption && <p className={s.caption}>{caption}</p>}
    </div>
  );
}
