/** Shared formatters. A missing value renders as an em dash, never as zero. */
export const DASH = '—';

export const n0 = (v?: number | null) =>
  v == null || !isFinite(v) ? DASH : Math.round(v).toLocaleString();

export const n1 = (v?: number | null) =>
  v == null || !isFinite(v) ? DASH : v.toFixed(1);

export const n2 = (v?: number | null) =>
  v == null || !isFinite(v) ? DASH : v.toFixed(2);

export const pct = (v?: number | null, dp = 1) =>
  v == null || !isFinite(v) ? DASH : v.toFixed(dp) + '%';

/** A 0–1 proportion shown as a percentage. */
export const share = (v?: number | null, dp = 1) =>
  v == null || !isFinite(v) ? DASH : (v * 100).toFixed(dp) + '%';

/**
 * Compact form for display-size figures: 39,284,090 becomes 39.3M.
 *
 * Only for stat tiles, where the exact digit count is noise and the magnitude
 * is the point. Tables and prose keep the full number.
 */
export const compact = (v?: number | null) => {
  if (v == null || !isFinite(v)) return DASH;
  const a = Math.abs(v);
  if (a >= 1e6) return (v / 1e6).toFixed(1).replace(/\.0$/, '') + 'M';
  if (a >= 1e4) return Math.round(v / 1e3) + 'k';
  return Math.round(v).toLocaleString();
};

/** Correlations always carry a sign, so +0.51 and −0.08 align in a column. */
export const rho = (v?: number | null) =>
  v == null || !isFinite(v) ? DASH : (v >= 0 ? '+' : '−') + Math.abs(v).toFixed(3);
