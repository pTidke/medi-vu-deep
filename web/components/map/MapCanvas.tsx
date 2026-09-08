'use client';

import { useEffect, useRef, useState } from 'react';
import maplibregl, { type Map as MLMap, type LngLatBoundsLike } from 'maplibre-gl';
import { Protocol } from 'pmtiles';
import {
  colorExpr, colorAt, WIDE, SOURCE_LAYER, BASE, INK, type LayerDef,
} from '@/lib/layers';
import type { Props } from './AreaDetail';
import s from './map.module.css';
import 'maplibre-gl/dist/maplibre-gl.css';

/*
  DESIGN NOTE, learned the hard way.

  The construction effect is deliberately SYNCHRONOUS. An earlier version
  awaited the PMTiles header and metadata before constructing the map, to
  discover the layer name and fit to the archive's own bounds. That read well
  and was fragile: under React StrictMode a cold mount runs effect -> cleanup ->
  effect, so two async chains raced each other against a `cancelled` flag and a
  globally registered protocol, while a hot reload remounts once and never
  races. The result was a map that worked after every code edit and never on a
  fresh load — which is exactly the symptom that took three attempts to pin down.

  Neither await bought anything real. The layer name is fixed by the tippecanoe
  invocation (`-l zcta`), and California does not move, so a constant centre and
  zoom is strictly more robust than fitting to bounds: it points somewhere real
  no matter what size the container happens to be at construction.
*/

/** California, near enough to frame the state at any sensible viewport size. */
const CENTER: [number, number] = [-119.4, 37.2];
const ZOOM = 5.5;

/**
 * The state's bounding box, as a constant.
 *
 * The note above rules out awaiting the archive's own bounds, and it still
 * does — but a hard-coded box is not an await, and a single zoom cannot frame
 * both a 1030px desktop pane and a 430px phone. So the map is still built at a
 * fixed centre and zoom (which points somewhere real whatever size the
 * container is at construction), and then fitted to this box the first time the
 * container reports a non-zero size.
 */
const CA: [[number, number], [number, number]] = [[-124.55, 32.45], [-114.05, 42.05]];
const FIT = { padding: 26, maxZoom: 8 } as const;

/**
 * Diagonal hatch for wide-interval areas, generated rather than shipped.
 *
 * Neutral ink at low alpha rather than a lighter or darker version of the fill:
 * the ramp already spends lightness on severity, so a screen that changed the
 * apparent value would say the area is better or worse than it is. This only
 * says "qualified".
 */
function hatch(): ImageData {
  const size = 8;
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const x = c.getContext('2d')!;
  // Neutral ink at low alpha, matching --ink. Mirrors the swatch in
  // map.module.css (.swatchHatch); the two are drawn by different engines and
  // have to be kept in step by hand.
  x.strokeStyle = 'rgba(24,24,24,.32)';
  x.lineWidth = 1.3;
  x.beginPath();
  x.moveTo(-size, size); x.lineTo(size, -size);
  x.moveTo(0, size * 2); x.lineTo(size * 2, 0);
  x.stroke();
  return x.getImageData(0, 0, size, size);
}

type Box = [number, number, number, number];   // w, s, e, n

/** Bounding box of a GeoJSON geometry's coordinates, at any nesting depth. */
function bboxOf(geoms: GeoJSON.Geometry[]): Box | null {
  let w = 180, s = 90, e = -180, n = -90, seen = false;
  const walk = (a: unknown): void => {
    if (!Array.isArray(a)) return;
    if (typeof a[0] === 'number' && typeof a[1] === 'number') {
      const [lng, lat] = a as [number, number];
      w = Math.min(w, lng); e = Math.max(e, lng);
      s = Math.min(s, lat); n = Math.max(n, lat);
      seen = true;
      return;
    }
    a.forEach(walk);
  };
  for (const g of geoms) if ('coordinates' in g) walk(g.coordinates);
  return seen ? [w, s, e, n] : null;
}

const union = (a: Box, b: Box): Box =>
  [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];

const toBounds = (b: Box): LngLatBoundsLike => [[b[0], b[1]], [b[2], b[3]]];

interface Tip { x: number; y: number; id: string; label: string | null; value: string; color: string }

export default function MapCanvas({
  layer, selectedId, flyTo, onSelect,
}: {
  layer: LayerDef;
  selectedId: string | null;
  /** Bumped token so asking for the same area twice still moves the camera. */
  flyTo: { id: string; k: number } | null;
  onSelect: (p: Props | null) => void;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const layerRef = useRef(layer);
  const hovered = useRef<string>('');
  /** The framing the map settled on once it had a size — what "reset" returns
   *  to, and what "has the user moved?" is measured against. */
  const home = useRef<{ center: [number, number]; zoom: number } | null>(null);
  /**
   * geo_id → bounding box, harvested from whatever tiles are loaded.
   *
   * This cache is the whole reason picking a second area from the shortlist
   * works. querySourceFeatures only sees tiles loaded for the CURRENT camera,
   * so once the first pick has zoomed into one corner of the state, every other
   * area is unloaded and unqueryable — the second pick found nothing and the
   * camera sat still. Harvesting on every idle means the statewide view that
   * the map opens on populates all 1,389 boxes before anyone can click.
   *
   * Tiles clip polygons at their edges, so a box arrives in pieces and the
   * pieces are unioned. A union only ever grows toward the true extent, which
   * is exactly the direction a camera target can afford to be wrong in.
   */
  const boxes = useRef(new Map<string, Box>());
  /**
   * geo_id -> tile properties, harvested alongside the boxes.
   *
   * Search knows a geo_id and nothing else; the selected-area panel needs
   * every measurement. Rather than duplicate those numbers into the search
   * index — two copies that could disagree after a partial rebuild — the
   * properties are taken from the tile that already carries them.
   */
  const propsById = useRef(new Map<string, Props>());
  const [tip, setTip] = useState<Tip | null>(null);
  const [moved, setMoved] = useState(false);
  const [boot, setBoot] = useState<
    { title: string; detail: string; raw?: string } | null
  >({ title: 'Loading the map', detail: 'Fetching 1,389 ZIP code areas.' });

  // Handlers bind once, so they read the current layer through a ref rather
  // than closing over a stale value.
  layerRef.current = layer;

  useEffect(() => {
    if (!holder.current || map.current) return;
    const el = holder.current;

    const protocol = new Protocol();
    maplibregl.addProtocol('pmtiles', protocol.tile);

    const base = process.env.NEXT_PUBLIC_BASE_PATH ?? '';
    const url = new URL(`${base}/medivu.pmtiles`, window.location.origin).href;

    const m = new maplibregl.Map({
      container: el,
      style: {
        version: 8, sources: {},
        layers: [{ id: 'bg', type: 'background', paint: { 'background-color': BASE } }],
      },
      center: CENTER, zoom: ZOOM, minZoom: 3, maxZoom: 12,
      attributionControl: {
        compact: true,
        // OSM is credited because every drive-time figure in the tiles is
        // derived from its road network, and the ODbL asks for exactly this.
        customAttribution:
          'Medi-Vu · CDPH, CDC, Census, HRSA, NPPES · '
          + '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>',
      },
    });
    map.current = m;
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');

    m.on('load', () => {
      m.addImage('hatch', hatch(), { pixelRatio: 2 });
      m.addSource('zcta', { type: 'vector', url: 'pmtiles://' + url });

      m.addLayer({
        id: 'fill', type: 'fill', source: 'zcta', 'source-layer': SOURCE_LAYER,
        paint: { 'fill-color': colorExpr(layerRef.current) as never, 'fill-opacity': 1 },
      });

      // Uncertainty is drawn, not annotated: wide-interval areas get screened
      // back so confidence is legible across the whole map at once.
      m.addLayer({
        id: 'uncertain', type: 'fill', source: 'zcta', 'source-layer': SOURCE_LAYER,
        filter: ['>', ['coalesce', ['get', 'rank_width'], 0], WIDE],
        // Held well below full strength. Most areas carry a wide interval, so
        // at map scale a strong hatch stops reading as a qualifier and starts
        // reading as a texture over the whole state, muddying the ramp
        // underneath it — which is the thing the hatch exists to qualify.
        paint: { 'fill-pattern': 'hatch', 'fill-opacity': 0.5 },
      });

      // Boundaries are drawn in the map plane's own colour, so the gap between
      // two areas is the same white that separates every other pair of marks on
      // the site — a surface gap, never a stroke.
      m.addLayer({
        id: 'edge', type: 'line', source: 'zcta', 'source-layer': SOURCE_LAYER,
        paint: {
          'line-color': BASE,
          'line-width': ['interpolate', ['linear'], ['zoom'], 5, 0.25, 12, 1.2],
          'line-opacity': 0.7,
        },
      });

      // Hover and selection are chrome, so they are ink. Nothing on this map
      // that carries a hue is anything other than a measurement.
      m.addLayer({
        id: 'hover', type: 'line', source: 'zcta', 'source-layer': SOURCE_LAYER,
        filter: ['==', ['get', 'geo_id'], ''],
        paint: { 'line-color': INK, 'line-width': 1.2, 'line-opacity': 0.5 },
      });

      // A white casing under the selection outline, so it stays legible over
      // the dark end of the ramp as well as the light end.
      m.addLayer({
        id: 'sel-halo', type: 'line', source: 'zcta', 'source-layer': SOURCE_LAYER,
        filter: ['==', ['get', 'geo_id'], ''],
        paint: { 'line-color': BASE, 'line-width': 4, 'line-opacity': 0.9 },
      });
      m.addLayer({
        id: 'sel', type: 'line', source: 'zcta', 'source-layer': SOURCE_LAYER,
        filter: ['==', ['get', 'geo_id'], ''],
        paint: { 'line-color': INK, 'line-width': 1.8 },
      });

      m.on('mousemove', 'fill', (e) => {
        m.getCanvas().style.cursor = 'pointer';
        const p = e.features?.[0]?.properties as Props | undefined;
        if (!p) return;
        const id = String(p.geo_id ?? '');
        if (id !== hovered.current) {
          hovered.current = id;
          m.setFilter('hover', ['==', ['get', 'geo_id'], id]);
        }
        const L = layerRef.current;
        const raw = p[L.id];
        // The discriminated union pays off here: a categorical layer's
        // formatter takes the class name, not a coerced number.
        const value = raw == null || raw === ''
          ? 'no data'
          : L.kind === 'categorical' ? L.fmt(String(raw)) : L.fmt(Number(raw));
        const label = typeof p.label === 'string' && p.label ? p.label : null;
        setTip({ x: e.point.x, y: e.point.y, id, label, value, color: colorAt(L, raw) });
      });

      m.on('mouseleave', 'fill', () => {
        m.getCanvas().style.cursor = '';
        hovered.current = '';
        m.setFilter('hover', ['==', ['get', 'geo_id'], '']);
        setTip(null);
      });

      // Bound to the map, not the fill layer, so a click on empty map is a
      // deselect rather than a no-op. Clicking away is the most common way
      // people try to close a panel, and for a long time it did nothing here.
      m.on('click', (e) => {
        const hit = m.queryRenderedFeatures(e.point, { layers: ['fill'] })[0];
        onSelect((hit?.properties as Props | undefined) ?? null);
      });
    });

    /* Clear the overlay when the source reports itself loaded. This is a fact
       MapLibre states directly, rather than something inferred from counting
       rendered features — which produced two false failures and hid a working
       map behind an error message. */
    m.on('sourcedata', (e) => {
      if (e.sourceId === 'zcta' && e.isSourceLoaded) setBoot(null);
    });

    m.on('idle', () => {
      setBoot(null);
      if (!m.getLayer('fill')) return;
      try {
        for (const f of m.querySourceFeatures('zcta', { sourceLayer: SOURCE_LAYER })) {
          const id = String(f.properties?.geo_id ?? '');
          const b = id && bboxOf([f.geometry]);
          if (!b) continue;
          const prev = boxes.current.get(id);
          boxes.current.set(id, prev ? union(prev, b) : b);
          if (!propsById.current.has(id) && f.properties) {
            propsById.current.set(id, f.properties as Props);
          }
        }
      } catch {
        // The source can report idle mid-teardown. A cache miss just means the
        // camera stays put, so there is nothing to recover from here.
      }
    });

    m.on('moveend', () => {
      const start = home.current;
      if (!start) return;
      const c = m.getCenter();
      setMoved(
        Math.abs(c.lng - start.center[0]) > 0.05
        || Math.abs(c.lat - start.center[1]) > 0.05
        || Math.abs(m.getZoom() - start.zoom) > 0.05,
      );
    });

    m.on('error', (ev) => {
      const msg = ev?.error?.message ?? String(ev?.error);
      console.error('[medivu] maplibre:', msg, ev);
      if (/tile|source|fetch|404|range|pmtiles/i.test(msg)) {
        setBoot({
          title: 'The tiles will not load',
          detail: 'medivu.pmtiles could not be read. Rebuild it with `make tiles`, '
            + 'or check that the host serves HTTP range requests.',
          raw: msg,
        });
      }
    });

    // MapLibre watches window resize, not its container. The first callback
    // that reports a real size is also where the state gets framed: at
    // construction the container is often still 0×0, and fitting to nothing
    // puts the camera somewhere useless.
    const ro = new ResizeObserver(() => {
      m.resize();
      if (home.current || !el.clientWidth || !el.clientHeight) return;
      m.fitBounds(CA, { ...FIT, animate: false });
      home.current = { center: m.getCenter().toArray() as [number, number], zoom: m.getZoom() };
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      m.remove();
      map.current = null;
      maplibregl.removeProtocol('pmtiles');
    };
    // Mount once. Layer, selection and camera changes are handled below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Repaint on layer change.
  useEffect(() => {
    const m = map.current;
    if (!m || !m.getLayer('fill')) return;
    // The uncertainty hatch describes the rank interval, which has no bearing
    // on the cluster classification, so hide it there rather than implying it
    // qualifies something it does not.
    if (m.getLayer('uncertain')) {
      m.setLayoutProperty('uncertain', 'visibility',
        layer.kind === 'categorical' ? 'none' : 'visible');
    }
    try {
      m.setPaintProperty('fill', 'fill-color', colorExpr(layer) as never);
    } catch (err) {
      // MapLibre rejects a descending interpolate domain and silently keeps its
      // previous paint, which looks exactly like a dead control. lib/layers.ts
      // guards the invariant, so reaching here means it drifted.
      console.error(`layer "${layer.id}" paint expression rejected:`, err);
    }
  }, [layer]);

  // The selected outline follows state, not the click handler, so an area
  // picked from the shortlist is outlined the same way one clicked on the map is.
  useEffect(() => {
    const m = map.current;
    if (!m || !m.getLayer('sel')) return;
    const f = ['==', ['get', 'geo_id'], selectedId ?? ''] as never;
    m.setFilter('sel', f);
    m.setFilter('sel-halo', f);
  }, [selectedId]);

  // Move the camera to an area picked from the rail, or named in the URL.
  useEffect(() => {
    const m = map.current;
    if (!m || !flyTo) return;

    const go = () => {
      // The style's layers arrive with the load event. Bailing out of the
      // whole effect here would drop the request permanently, which is what a
      // deep-linked ?area= hits: it is asked for before the map has a style,
      // and flyTo never changes again to trigger a second attempt. So this is
      // a "not yet", handled by the retry below, not a "no".
      if (!m.getLayer('fill')) return false;

      // The cache first, because it survives the camera having moved away.
      // A live query only helps for an area that happens to be on screen.
      let box = boxes.current.get(flyTo.id);
      if (!box) {
        try {
          box = bboxOf(m.querySourceFeatures('zcta', {
            sourceLayer: SOURCE_LAYER,
            filter: ['==', ['get', 'geo_id'], flyTo.id],
          }).map((f) => f.geometry)) ?? undefined;
        } catch { /* source not ready */ }
      }
      // Missing entirely is not an error — the camera simply stays put.
      if (!box) return false;
      m.fitBounds(toBounds(box), { padding: 120, maxZoom: 9.5, duration: 900 });

      // Select as well as move. Every caller that asks for a camera move wants
      // the area's numbers on screen too, and sourcing them here means one
      // path — search, shortlist and map click all end up with the same tile
      // properties rather than three near-identical shapes.
      const found = propsById.current.get(flyTo.id);
      if (found) onSelect(found);
      return true;
    };

    if (go()) return;
    // Tiles may still be arriving on a cold load; try once more when they land.
    const retry = () => { if (go()) m.off('idle', retry); };
    m.on('idle', retry);
    return () => { m.off('idle', retry); };
  }, [flyTo]);

  const reset = () => {
    map.current?.fitBounds(CA, { ...FIT, duration: 700 });
  };

  return (
    <div className={s.canvasWrap}>
      <div ref={holder} className={s.canvas} />

      {moved && (
        <button type="button" className={s.reset} onClick={reset}>
          Reset view
        </button>
      )}

      {tip && (
        <div className={s.tip} style={{ left: tip.x, top: tip.y }}>
          <div className={s.tipId}>{tip.label ?? tip.id}</div>
          {tip.label && <div className={s.tipZip}>{tip.id}</div>}
          <div className={s.tipVal}>
            <span className={s.tipChip} style={{ background: tip.color }} aria-hidden />
            {layer.short}
            <b>{tip.value}</b>
          </div>
        </div>
      )}

      {boot && (
        <div className={`${s.boot} ${boot.raw ? s.bootError : ''}`}>
          <div className={s.bootInner}>
            <div className={s.bootBar} aria-hidden />
            <h2>{boot.title}</h2>
            <p>{boot.detail}</p>
            {boot.raw && <code>{boot.raw}</code>}
          </div>
        </div>
      )}
    </div>
  );
}
