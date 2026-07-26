'use client';

import type { LayerDef } from '@/lib/layers';
import s from './map.module.css';

export default function Legend({ layer }: { layer: LayerDef }) {
  return (
    <>
      <p className="eyebrow">{layer.name}</p>
      {/* The gradient mirrors the map: for inverted layers the ramp is drawn
          reversed so the swatch under a label always matches the fill. */}
      <div className={`${s.ramp} ${layer.invert ? s.rampInvert : ''}`} />
      <div className={s.ends}>
        <span>{layer.lo}</span>
        <span>{layer.hi}</span>
      </div>
      <div className={s.key}>
        <span className={`${s.swatch} ${s.swatchHatch}`} aria-hidden />
        <span>Hatched: rank interval too wide to place this area confidently</span>
      </div>
      <div className={s.key}>
        <span className={`${s.swatch} ${s.swatchNoData}`} aria-hidden />
        <span>No data: too few residents or deaths to estimate</span>
      </div>
    </>
  );
}
