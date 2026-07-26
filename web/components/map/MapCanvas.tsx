'use client';

import { useEffect, useRef, useState } from 'react';
import maplibregl, { type Map as MLMap } from 'maplibre-gl';
import { Protocol } from 'pmtiles';
import { colorExpr, WIDE, SOURCE_LAYER, type LayerDef } from '@/lib/layers';
import type { Props } from './AreaDetail';
import s from './map.module.css';
import 'maplibre-gl/dist/maplibre-gl.css';

/*
  DESIGN NOTE, learned the hard way.

  This effect is deliberately SYNCHRONOUS. An earlier version awaited the
  PMTiles header and metadata before constructing the map, to discover the
  layer name and fit to the archive's own bounds. That read well and was
  fragile: under React StrictMode a cold mount runs effect -> cleanup -> effect,
  so two async chains raced each other against a `cancelled` flag and a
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

/** Diagonal hatch, generated rather than shipped as an asset. */
function hatch(): ImageData {
  const size = 8;
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const x = c.getContext('2d')!;
  x.strokeStyle = 'rgba(15,22,25,.62)';
  x.lineWidth = 2.4;
  x.beginPath();
  x.moveTo(-size, size); x.lineTo(size, -size);
  x.moveTo(0, size * 2); x.lineTo(size * 2, 0);
  x.stroke();
  return x.getImageData(0, 0, size, size);
}

interface Tip { x: number; y: number; label: string }

export default function MapCanvas({
  layer, onSelect,
}: { layer: LayerDef; onSelect: (p: Props | null) => void }) {
  const holder = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const layerRef = useRef(layer);
  const [tip, setTip] = useState<Tip | null>(null);
  const [boot, setBoot] = useState<{ title: string; detail: string } | null>({
    title: 'Loading the map', detail: 'Fetching tiles.',
  });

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
        layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#0F1619' } }],
      },
      center: CENTER, zoom: ZOOM, minZoom: 3, maxZoom: 12,
      attributionControl: {
        compact: true,
        customAttribution: 'Medi-Vu · CDPH, CDC, Census, HRSA, NPPES',
      },
    });
    map.current = m;
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');

    m.on('load', () => {
      m.addImage('hatch', hatch(), { pixelRatio: 2 });
      m.addSource('zcta', { type: 'vector', url: 'pmtiles://' + url });

      m.addLayer({
        id: 'fill', type: 'fill', source: 'zcta', 'source-layer': SOURCE_LAYER,
        paint: { 'fill-color': colorExpr(layerRef.current) as never, 'fill-opacity': 0.94 },
      });

      // Uncertainty is drawn, not annotated: wide-interval areas get screened
      // back so confidence is legible across the whole map at once.
      m.addLayer({
        id: 'uncertain', type: 'fill', source: 'zcta', 'source-layer': SOURCE_LAYER,
        filter: ['>', ['coalesce', ['get', 'rank_width'], 0], WIDE],
        paint: { 'fill-pattern': 'hatch', 'fill-opacity': 0.85 },
      });

      m.addLayer({
        id: 'edge', type: 'line', source: 'zcta', 'source-layer': SOURCE_LAYER,
        paint: {
          'line-color': '#0F1619',
          'line-width': ['interpolate', ['linear'], ['zoom'], 5, 0.2, 12, 0.9],
          'line-opacity': 0.55,
        },
      });

      m.addLayer({
        id: 'sel', type: 'line', source: 'zcta', 'source-layer': SOURCE_LAYER,
        filter: ['==', ['get', 'geo_id'], ''],
        paint: { 'line-color': '#4FB3A5', 'line-width': 2.1 },
      });

      m.on('mousemove', 'fill', (e) => {
        m.getCanvas().style.cursor = 'pointer';
        const p = e.features?.[0]?.properties as Props | undefined;
        if (!p) return;
        const L = layerRef.current;
        const raw = p[L.id];
        const label = raw == null || raw === ''
          ? `${p.geo_id}  no data`
          : `${p.geo_id}  ${L.fmt(Number(raw))}`;
        setTip({ x: e.point.x, y: e.point.y, label });
      });
      m.on('mouseleave', 'fill', () => {
        m.getCanvas().style.cursor = '';
        setTip(null);
      });
      m.on('click', 'fill', (e) => {
        const p = e.features?.[0]?.properties as Props | undefined;
        if (!p) return;
        m.setFilter('sel', ['==', ['get', 'geo_id'], p.geo_id as string]);
        onSelect(p);
      });
    });

    /* Clear the overlay when the source reports itself loaded. This is a fact
       MapLibre states directly, rather than something inferred from counting
       rendered features — which produced two false failures and hid a working
       map behind an error message. */
    m.on('sourcedata', (e) => {
      if (e.sourceId === 'zcta' && e.isSourceLoaded) setBoot(null);
    });
    m.on('idle', () => setBoot(null));

    m.on('error', (ev) => {
      const msg = ev?.error?.message ?? String(ev?.error);
      console.error('[medivu] maplibre:', msg, ev);
      if (/tile|source|fetch|404|range|pmtiles/i.test(msg)) {
        setBoot({ title: 'The tiles will not load', detail: msg });
      }
    });

    // MapLibre watches window resize, not its container.
    const ro = new ResizeObserver(() => m.resize());
    ro.observe(el);

    return () => {
      ro.disconnect();
      m.remove();
      map.current = null;
      maplibregl.removeProtocol('pmtiles');
    };
    // Mount once. Layer changes are handled by the effect below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Repaint on layer change.
  useEffect(() => {
    const m = map.current;
    if (!m || !m.getLayer('fill')) return;
    try {
      m.setPaintProperty('fill', 'fill-color', colorExpr(layer) as never);
    } catch (err) {
      // MapLibre rejects a descending interpolate domain and silently keeps its
      // previous paint, which looks exactly like a dead control. lib/layers.ts
      // guards the invariant, so reaching here means it drifted.
      console.error(`layer "${layer.id}" paint expression rejected:`, err);
    }
  }, [layer]);

  return (
    <div className={s.canvasWrap}>
      <div ref={holder} className={s.canvas} />
      {tip && (
        <div className={s.tip} style={{ left: tip.x, top: tip.y }}>
          {tip.label}
        </div>
      )}
      {boot && (
        <div className={s.boot}>
          <div className={s.bootInner}>
            <h2>{boot.title}</h2>
            <p>{boot.detail}</p>
          </div>
        </div>
      )}
    </div>
  );
}