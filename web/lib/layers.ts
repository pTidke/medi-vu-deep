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
 * Dark always means worse.
 */

/**
 * The vector-tile layer name inside medivu.pmtiles. Fixed by the tippecanoe
 * invocation in pipelines/run_tiles.py (`-l zcta`). Declared here rather than
 * discovered at runtime: reading it from the archive meant awaiting the
 * metadata before the map could be built, which is what made map startup racy.
 */
export const SOURCE_LAYER = 'zcta';

/**
 * Sequential, single hue (32° of ochre→rust), ordered by luminance. On a paper
 * background the light end recedes and the dark end advances, so a scan of the
 * map reads severity directly. These five values are the source of truth: the
 * legend gradient, the chart series colour and the CSS custom properties in
 * globals.css all mirror them, and changing one without the others breaks the
 * only rule the design has.
 */
export const RAMP = ['#FBEDD6', '#EFCE96', '#DDA353', '#C0762A', '#8E4715'] as const;

/**
 * Neutral, and deliberately not a step of the ramp: absence is not a value.
 * A step darker than the cluster layer's "no clustering" grey, because "we did
 * not measure this" and "we measured this and found nothing" are different
 * claims that must not land on the same colour.
 */
export const NO_DATA = '#DCDEDA';

/** The paper the map is drawn on, and the colour of the gaps between polygons. */
export const BASE = '#F6F6F3';

/** Chrome that sits on top of data: hover and selection outlines. Achromatic. */
export const INK = '#15191B';

export const N_ZCTA = 1389;
/** Rank-interval width above which a ZCTA is hatched as "cannot be placed". */
export const WIDE = 260;

export type LayerId =
  | 'prob_worst_decile'
  | 'rank_equal'
  | 'asmr_per_100k'
  | 'access_primary_care'
  | 'uninsured_pct'
  | 'no_vehicle_pct'
  | 'consensus';

/** Layers are grouped in the switch so seven options read as three decisions. */
export type LayerGroup = 'Uncertainty' | 'Indicators' | 'Spatial test';

interface BaseLayer {
  id: LayerId;
  name: string;
  /** Short enough for a control; the full sentence lives in `note`. */
  short: string;
  note: string;
  group: LayerGroup;
}

/** A measured quantity, shaded along the ramp. */
export interface ContinuousLayer extends BaseLayer {
  kind: 'continuous';
  /** Ascending, always. Five values, matching the five ramp steps. */
  stops: [number, number, number, number, number];
  /** Set when the LOW end of the domain is the bad outcome. */
  invert?: boolean;
  lo: string;
  hi: string;
  fmt: (v: number) => string;
}

/**
 * A classification rather than a measurement: hot spot, cold spot, or neither.
 *
 * This is the one place a second data hue appears, and the reason is that the
 * variable is genuinely DIVERGENT rather than sequential. A single-hue ramp
 * cannot express two opposite directions from a neutral middle. So the pair is
 * warm/cool with a neutral grey between them — rust for clusters of poor
 * service, slate blue for clusters of good service. The pair validates
 * all-pairs on this surface (CVD ΔE 20.0, normal-vision ΔE 25.5), which the
 * dark build's amber/teal pairing did not.
 */
export interface CategoricalLayer extends BaseLayer {
  kind: 'categorical';
  categories: { value: string; label: string; color: string }[];
  fmt: (v: string) => string;
}

export type LayerDef = ContinuousLayer | CategoricalLayer;

const int = (v: number) => Math.round(v).toLocaleString();
const pct1 = (v: number) => v.toFixed(1) + '%';

export const LAYERS: LayerDef[] = [
  {
    id: 'prob_worst_decile',
    group: 'Uncertainty',
    kind: 'continuous',
    name: 'Chance of being among the worst 10%',
    short: 'Chance of worst 10%',
    note: 'The share of simulations placing this area in the bottom decile. The default, because it is the claim the analysis can actually support.',
    stops: [0, 0.25, 0.5, 0.75, 1],
    lo: 'never', hi: 'every time',
    fmt: (v) => (v * 100).toFixed(0) + '%',
  },
  {
    id: 'rank_equal',
    group: 'Uncertainty',
    kind: 'continuous',
    name: 'Composite rank (single estimate)',
    short: 'Composite rank',
    note: 'One number per area, no uncertainty. Included so you can see how much more confident this looks than the evidence warrants.',
    stops: [1, 250, 600, 1000, 1389], invert: true,
    lo: 'best', hi: 'worst',
    fmt: (v) => '#' + int(v),
  },
  {
    id: 'asmr_per_100k',
    group: 'Indicators',
    kind: 'continuous',
    name: 'Deaths per 100,000, age-adjusted',
    short: 'Mortality',
    note: 'All causes, 2019–24, adjusted so an older population does not by itself look unhealthy.',
    stops: [400, 650, 800, 1000, 1400],
    lo: '400', hi: '1,400+',
    fmt: int,
  },
  {
    id: 'access_primary_care',
    group: 'Indicators',
    kind: 'continuous',
    name: 'Primary care within reach',
    short: 'Primary care supply',
    note: 'Providers per 100,000 people, weighted by distance and by competition from everyone else nearby.',
    stops: [40, 150, 230, 300, 400], invert: true,
    lo: 'plentiful', hi: 'scarce',
    fmt: int,
  },
  {
    id: 'uninsured_pct',
    group: 'Indicators',
    kind: 'continuous',
    name: 'Residents without health cover',
    short: 'Uninsured',
    note: 'Share of people with no health insurance.',
    stops: [1, 4, 7, 12, 25],
    lo: '1%', hi: '25%+',
    fmt: pct1,
  },
  {
    id: 'no_vehicle_pct',
    group: 'Indicators',
    kind: 'continuous',
    name: 'Households with no vehicle',
    short: 'No vehicle',
    note: 'Where care exists but getting to it is the obstacle.',
    stops: [1, 4, 8, 14, 30],
    lo: '1%', hi: '30%+',
    fmt: pct1,
  },
  {
    id: 'consensus',
    group: 'Spatial test',
    kind: 'categorical',
    name: 'Tested clusters',
    short: 'Tested clusters',
    note: 'Areas whose neighbourhood scores are more extreme than chance allows, at every neighbourhood size tested. Rust marks clusters of poor service, blue clusters of good service.',
    categories: [
      { value: 'hot', label: 'Cluster of poor service', color: '#B44A17' },
      { value: 'cold', label: 'Cluster of good service', color: '#2C6FA6' },
      { value: 'none', label: 'No reliable clustering', color: '#EDEEE9' },
    ],
    fmt: (v) => ({ hot: 'poorly served cluster',
                   cold: 'well served cluster',
                   none: 'no clustering' }[v] ?? 'not tested'),
  },
];

export const GROUPS: LayerGroup[] = ['Uncertainty', 'Indicators', 'Spatial test'];

/**
 * The cluster classes, for charts that live off the map.
 *
 * Derived from the layer definition rather than restated, so the stacked bar on
 * the analysis page cannot end up a different colour from the polygons it is
 * describing two clicks away.
 */
export const CLUSTER: Record<string, { label: string; color: string }> =
  Object.fromEntries(
    (LAYERS.find((L) => L.id === 'consensus') as CategoricalLayer).categories
      .map((c) => [c.value, { label: c.label, color: c.color }]),
  );

/** Guard the ascending invariant at module load rather than at paint time. */
for (const L of LAYERS) {
  if (L.kind !== 'continuous') continue;
  for (let i = 1; i < L.stops.length; i++) {
    if (L.stops[i] <= L.stops[i - 1]) {
      throw new Error(
        `layer "${L.id}" has a non-ascending domain at index ${i}. ` +
        `MapLibre requires ascending interpolate stops; use invert instead.`
      );
    }
  }
}

/** The ramp as the legend draws it: reversed for inverted layers, so the swatch
 *  under a label always matches the fill on the map. */
export function rampFor(L: LayerDef): readonly string[] {
  if (L.kind === 'categorical') return RAMP;
  return L.invert ? [...RAMP].reverse() : RAMP;
}

const hex = (c: string) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
const mix = (a: string, b: string, t: number) => {
  const [x, y] = [hex(a), hex(b)];
  const c = x.map((v, i) => Math.round(v + (y[i] - v) * t));
  return `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
};

/**
 * The colour the map would paint for a value, computed on the client.
 *
 * MapLibre resolves fill-color inside the GPU pipeline and will not hand the
 * result back, so a tooltip that wants to show the swatch beside the number has
 * to reproduce the expression. Same stops, same ramp, same order — which is why
 * both read from the definitions above rather than from a second copy.
 */
export function colorAt(L: LayerDef, raw: unknown): string {
  if (raw === null || raw === undefined || raw === '') return NO_DATA;
  if (L.kind === 'categorical') {
    return L.categories.find((c) => c.value === String(raw))?.color ?? NO_DATA;
  }
  const v = Number(raw);
  if (!Number.isFinite(v)) return NO_DATA;
  const ramp = rampFor(L);
  const st = L.stops;
  if (v <= st[0]) return ramp[0];
  for (let i = 1; i < st.length; i++) {
    if (v <= st[i]) return mix(ramp[i - 1], ramp[i], (v - st[i - 1]) / (st[i] - st[i - 1]));
  }
  return ramp[ramp.length - 1];
}

/** MapLibre fill-color expression for a layer. */
export function colorExpr(L: LayerDef): unknown[] {
  if (L.kind === 'categorical') {
    // `match` needs a string input and a fallback, which doubles as the
    // never-tested colour: an untested area is not an unremarkable one.
    const e: unknown[] = ['match', ['to-string', ['coalesce', ['get', L.id], '']]];
    L.categories.forEach((c) => e.push(c.value, c.color));
    e.push(NO_DATA);
    return e;
  }
  const ramp = rampFor(L);
  const e: unknown[] = ['interpolate', ['linear'], ['to-number', ['get', L.id]]];
  L.stops.forEach((s, i) => e.push(s, ramp[i]));
  // Absence reads as absence, not as a good result.
  return ['case',
    ['!', ['has', L.id]], NO_DATA,
    ['==', ['get', L.id], null], NO_DATA,
    e];
}
