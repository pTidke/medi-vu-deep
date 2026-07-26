'use client';

import { useState } from 'react';
import dynamic from 'next/dynamic';
import { LAYERS, type LayerDef } from '@/lib/layers';
import LayerSwitch from './LayerSwitch';
import Legend from './Legend';
import AreaDetail, { type Props } from './AreaDetail';
import s from './map.module.css';

/* MapLibre touches window and document on import, so it cannot be server
   rendered. Loading it client-side only keeps the static export working. */
const MapCanvas = dynamic(() => import('./MapCanvas'), {
  ssr: false,
  loading: () => <div className={s.canvasWrap} />,
});

export default function MapView() {
  const [layer, setLayer] = useState<LayerDef>(LAYERS[0]);
  const [selected, setSelected] = useState<Props | null>(null);

  return (
    <div className={s.shell}>
      <aside className={s.rail}>
        <div className={`${s.pad} ${s.section}`}>
          <h1 className={s.headline}>
            Where California<br />runs <em>short</em> of care
          </h1>
          <p className={s.sub}>
            A composite index across 1,389 ZIP code areas, combining healthcare
            supply, health burden and access barriers. Shown with its
            uncertainty, not without it.
          </p>
        </div>

        <div className={`${s.pad} ${s.section}`}>
          <p className="eyebrow">Showing</p>
          <LayerSwitch active={layer} onChange={setLayer} />
        </div>

        <div className={`${s.pad} ${s.section}`}>
          <Legend layer={layer} />
        </div>

        <div className={`${s.pad} ${s.section}`}>
          <AreaDetail p={selected} />
        </div>

        <footer className={s.foot}>
          Deaths CDPH 2019–24 · Prevalence CDC PLACES 2025 · Population and
          coverage ACS 2020–24 · Providers NPPES · Health centres HRSA ·
          Boundaries TIGER 2025. Access uses straight-line distance, so travel
          time is understated in mountainous and coastal areas.
        </footer>
      </aside>

      <MapCanvas layer={layer} onSelect={setSelected} />
    </div>
  );
}
