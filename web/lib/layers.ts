/**
 * The one and only layer configuration.
 *
 * Shared by the map, the legend, and the methodology page, so a description
 * cannot drift from what the map actually draws. Adding a layer here adds it
 * everywhere.
 *
 * INVARIANT: `stops` must always ascend. MapLibre's `interpolate` rejects a
 * descending input domain, setPaintProperty throws, and the map silently keeps
 * whatever it drew last, which looks exactly like a broken switch. For measures
 * where a LOW value is the bad outcome (rank 1 is the worst area; few providers
 * means scarcity), set `invert` and the colour ramp reverses instead.
 * Bright always means worse.
 */
/**
 * The vector-tile layer name inside medivu.pmtiles. Fixed by the tippecanoe
 * invocation in pipelines/run_tiles.py (`-l zcta`). Declared here rather than
 * discovered at runtime: reading it from the archive meant awaiting the
 * metadata before the map could be built, which is what made map startup racy.
 */
export const SOURCE_LAYER = 'zcta';

export const RAMP = ['#1C262B', '#4A4433', '#7D6B3A', '#B79343', '#F0C86A'] as const;
export const NO_DATA = '#1A2226';

export const N_ZCTA = 1389;
/** Rank-interval width above which a ZCTA is hatched as "cannot be placed". */
export const WIDE = 260;

export type LayerId =
  | 'prob_worst_decile'
  | 'rank_equal'
  | 'asmr_per_100k'
  | 'access_primary_care'
  | 'uninsured_pct'
  | 'no_vehicle_pct';

export interface LayerDef {
  id: LayerId;
  name: string;
  note: string;
  /** Ascending, always. Five values, matching the five ramp steps. */
  stops: [number, number, number, number, number];
  /** Set when the LOW end of the domain is the bad outcome. */
  invert?: boolean;
  lo: string;
  hi: string;
  fmt: (v: number) => string;
}

const int = (v: number) => Math.round(v).toLocaleString();
const pct1 = (v: number) => v.toFixed(1) + '%';

export const LAYERS: LayerDef[] = [
  {
    id: 'prob_worst_decile',
    name: 'Chance of being among the worst 10%',
    note: 'The share of simulations placing this area in the bottom decile. The default, because it is the claim the analysis can actually support.',
    stops: [0, 0.25, 0.5, 0.75, 1],
    lo: 'never', hi: 'every time',
    fmt: (v) => (v * 100).toFixed(0) + '%',
  },
  {
    id: 'rank_equal',
    name: 'Composite rank (single estimate)',
    note: 'One number per area, no uncertainty. Included so you can see how much more confident this looks than the evidence warrants.',
    stops: [1, 250, 600, 1000, 1389], invert: true,
    lo: 'best', hi: 'worst',
    fmt: (v) => '#' + int(v),
  },
  {
    id: 'asmr_per_100k',
    name: 'Deaths per 100,000, age-adjusted',
    note: 'All causes, 2019–24, adjusted so an older population does not by itself look unhealthy.',
    stops: [400, 650, 800, 1000, 1400],
    lo: '400', hi: '1,400+',
    fmt: int,
  },
  {
    id: 'access_primary_care',
    name: 'Primary care within reach',
    note: 'Providers per 100,000 people, weighted by distance and by competition from everyone else nearby.',
    stops: [40, 150, 230, 300, 400], invert: true,
    lo: 'plentiful', hi: 'scarce',
    fmt: int,
  },
  {
    id: 'uninsured_pct',
    name: 'Residents without health cover',
    note: 'Share of people with no health insurance.',
    stops: [1, 4, 7, 12, 25],
    lo: '1%', hi: '25%+',
    fmt: pct1,
  },
  {
    id: 'no_vehicle_pct',
    name: 'Households with no vehicle',
    note: 'Where care exists but getting to it is the obstacle.',
    stops: [1, 4, 8, 14, 30],
    lo: '1%', hi: '30%+',
    fmt: pct1,
  },
];

/** Guard the ascending invariant at module load rather than at paint time. */
for (const L of LAYERS) {
  for (let i = 1; i < L.stops.length; i++) {
    if (L.stops[i] <= L.stops[i - 1]) {
      throw new Error(
        `layer "${L.id}" has a non-ascending domain at index ${i}. ` +
        `MapLibre requires ascending interpolate stops; use invert instead.`
      );
    }
  }
}

/** MapLibre fill-color expression for a layer. */
export function colorExpr(L: LayerDef): unknown[] {
  const ramp = L.invert ? [...RAMP].reverse() : [...RAMP];
  const e: unknown[] = ['interpolate', ['linear'], ['to-number', ['get', L.id]]];
  L.stops.forEach((s, i) => e.push(s, ramp[i]));
  // Absence reads as absence, not as a good result.
  return ['case',
    ['!', ['has', L.id]], NO_DATA,
    ['==', ['get', L.id], null], NO_DATA,
    e];
}