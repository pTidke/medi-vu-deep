'use client';

import { useState } from 'react';
import dynamic from 'next/dynamic';
import { LAYERS, type LayerDef } from '@/lib/layers';
import { RANKINGS, SUMMARY } from '@/lib/data';
import { compact, n0 } from '@/lib/format';
import { Tiles, Stat } from '@/components/ui/Stat';
import RankInterval from '@/components/charts/RankInterval';
import LayerSwitch from './LayerSwitch';
import Legend from './Legend';
import AreaDetail, { type Props } from './AreaDetail';
import AreaSearch from './AreaSearch';
import s from './map.module.css';

/* MapLibre touches window and document on import, so it cannot be server
   rendered. Loading it client-side only keeps the static export working. */
const MapCanvas = dynamic(() => import('./MapCanvas'), {
  ssr: false,
  loading: () => <div className={s.canvasWrap} />,
});

const SHORTLIST = (RANKINGS.most_underserved ?? []).slice(0, 8);

export default function MapView() {
  const [layer, setLayer] = useState<LayerDef>(LAYERS[0]);
  const [selected, setSelected] = useState<Props | null>(null);
  // A token rather than a plain id, so picking the same area twice still moves
  // the camera back to it.
  const [flyTo, setFlyTo] = useState<{ id: string; k: number } | null>(null);

  const selectedId = selected ? String(selected.geo_id ?? '') : null;

  /**
   * Ask the map to go to an area. It selects it too.
   *
   * This used to also set `selected` from the ranking row, casting a RankRow
   * into the tile's open Props shape. Two shapes describing the same area, one
   * of them a subset — so a shortlist pick showed fewer measurements than the
   * same area clicked on the map. MapCanvas now sources the properties from
   * the tile in both cases and the cast is gone.
   *
   * The token increments from the previous value rather than the one captured
   * in this render, so asking for the same area twice still counts as a new
   * request.
   */
  const goTo = (id: string) =>
    setFlyTo((prev) => ({ id, k: (prev?.k ?? 0) + 1 }));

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

        {/* The four numbers that frame everything below them. Anything that
            needs a sentence is not a tile; it is on the analysis page. */}
        <div className={`${s.pad} ${s.section}`}>
          <Tiles columns={2}>
            <Stat
              label="Areas scored"
              value={n0(SUMMARY.n_scored)}
              foot={<>of {n0(SUMMARY.n_zcta)} ZIP code areas</>}
            />
            <Stat
              label="Residents covered"
              value={compact(SUMMARY.population_covered)}
              foot="Nearly all of California"
            />
            <Stat
              label="Reliably worst decile"
              value={n0(SUMMARY.n_reliably_worst_decile)}
              foot="In the bottom 10% in ≥80% of simulations"
            />
            <Stat
              label="Median rank span"
              value={n0(SUMMARY.rank_width_median)}
              unit="places"
              foot="How wide a typical area's interval is"
            />
          </Tiles>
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

        {SHORTLIST.length > 0 && (
          <div className={`${s.pad} ${s.section}`}>
            <p className="eyebrow">Worst served</p>
            <div className={s.shortlist}>
              {SHORTLIST.map((r) => (
                <button
                  key={r.geo_id}
                  type="button"
                  className={s.pick}
                  aria-current={selectedId === r.geo_id}
                  onClick={() => goTo(r.geo_id)}
                >
                  <span className={s.pickName}>
                    {r.label ?? r.geo_id}
                  </span>
                  <span className={s.pickBar}>
                    {r.rank_median != null && r.rank_p05 != null && r.rank_p95 != null && (
                      <RankInterval
                        median={r.rank_median} p05={r.rank_p05} p95={r.rank_p95}
                        height={12} scale={false}
                      />
                    )}
                  </span>
                </button>
              ))}
            </div>
            <p className={`${s.sub} ${s.shortlistNote}`}>
              Ranked by the median across simulations. The bar behind each is the
              span that rank could plausibly take.
            </p>
          </div>
        )}

        <footer className={s.foot}>
          Deaths CDPH 2019–24 · Prevalence CDC PLACES 2025 · Population and
          coverage ACS 2020–24 · Providers NPPES · Clinic staffing HCAI 2024 ·
          Boundaries and place names TIGER 2025. Access is driving time over the
          road network, routed with OSRM at free-flow speeds, so it knows no
          rush hour and no bus timetable.
        </footer>
      </aside>

      {/* The pane owns the search overlay; MapCanvas owns the canvas and
          everything anchored to the map itself. */}
      <div className={s.mapPane}>
        <AreaSearch onPick={goTo} />
        <MapCanvas
          layer={layer}
          selectedId={selectedId}
          flyTo={flyTo}
          onSelect={setSelected}
        />
      </div>
    </div>
  );
}
