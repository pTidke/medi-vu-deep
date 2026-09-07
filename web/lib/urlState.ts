/**
 * The map's shareable state, in the URL.
 *
 *   /?area=96058&layer=rank_equal
 *
 * Two keys, both optional. The URL is read once on mount and rewritten with
 * `history.replaceState` whenever the state changes, so the back button is
 * never polluted with every click on the map. Defaults are omitted rather
 * than written, so the plain site URL stays plain.
 *
 * This deliberately does not use `useSearchParams`: under `output: 'export'`
 * that hook forces the whole page into a client-side Suspense bailout, and the
 * map page is already a client component that can read `window` itself.
 */
import { LAYERS, type LayerDef } from './layers';

export interface MapState {
  /** Five-digit ZCTA, or null for nothing selected. */
  area: string | null;
  layer: LayerDef;
}

const AREA_RE = /^\d{5}$/;

/** Parse the current URL. Unknown layers and malformed areas fall back. */
export function readMapState(): MapState {
  const q = new URLSearchParams(window.location.search);
  const area = q.get('area');
  const layerId = q.get('layer');
  return {
    area: area && AREA_RE.test(area) ? area : null,
    layer: LAYERS.find((l) => l.id === layerId) ?? LAYERS[0],
  };
}

/** Rewrite the URL in place. No history entry, hash preserved. */
export function writeMapState(state: MapState): void {
  const q = new URLSearchParams();
  if (state.area) q.set('area', state.area);
  if (state.layer.id !== LAYERS[0].id) q.set('layer', state.layer.id);
  const search = q.toString();
  const next = window.location.pathname + (search ? `?${search}` : '') + window.location.hash;
  const here = window.location.pathname + window.location.search + window.location.hash;
  if (next !== here) window.history.replaceState(window.history.state, '', next);
}
