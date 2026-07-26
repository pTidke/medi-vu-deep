import type { ReactNode } from 'react';

/**
 * Stat tiles.
 *
 * A figure whose story is one number is not a chart. These carry the four
 * facts a reader needs before the map means anything, and they are the only
 * place on the site where a number is set at display size.
 *
 * Values use the sans at proportional width, not the tabular mono used
 * everywhere else: at 27px, equal-width digits make something like 1,389 look
 * gap-toothed. Tabular figures earn their place in columns, not headlines.
 */
export function Tiles({
  children, columns = 4,
}: {
  children: ReactNode;
  /** Columns above 900px. Two below, always — four does not fit a phone. */
  columns?: 2 | 4;
}) {
  return (
    <div className="tiles" style={{ '--tile-cols': columns } as React.CSSProperties}>
      {children}
    </div>
  );
}

export function Stat({
  label, value, unit, foot,
}: {
  label: string;
  value: ReactNode;
  /** A short suffix set smaller beside the value: %, ×, "of 1,389". */
  unit?: string;
  foot?: ReactNode;
}) {
  return (
    <div className="tile">
      <p className="label">{label}</p>
      <span className="figure">
        {value}
        {unit && <span className="unit">{unit}</span>}
      </span>
      {foot && <p className="foot">{foot}</p>}
    </div>
  );
}
