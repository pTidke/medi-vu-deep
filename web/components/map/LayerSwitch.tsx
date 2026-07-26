'use client';

import { LAYERS, type LayerDef } from '@/lib/layers';
import s from './map.module.css';

export default function LayerSwitch({
  active, onChange,
}: { active: LayerDef; onChange: (l: LayerDef) => void }) {
  return (
    <div className={s.layers}>
      {LAYERS.map((L) => (
        <button
          key={L.id}
          type="button"
          className={s.layer}
          aria-pressed={L.id === active.id}
          onClick={() => onChange(L)}
        >
          <span className={s.tick} aria-hidden>●</span>
          <span>
            {L.name}
            <small className={s.layerNote}>{L.note}</small>
          </span>
        </button>
      ))}
    </div>
  );
}
