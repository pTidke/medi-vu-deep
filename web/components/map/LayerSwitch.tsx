'use client';

import { LAYERS, GROUPS, type LayerDef } from '@/lib/layers';
import s from './map.module.css';

/**
 * Seven layers presented as three decisions.
 *
 * Grouped because the choices are not peers: two ways of showing the composite,
 * four of the measurements underneath it, and one spatial test. Flat, the list
 * asked the reader to hold seven unrelated options at once.
 *
 * The description of a layer is shown only while that layer is selected. All
 * seven at once is a paragraph pretending to be a control.
 */
export default function LayerSwitch({
  active, onChange,
}: { active: LayerDef; onChange: (l: LayerDef) => void }) {
  return (
    <div>
      {GROUPS.map((g) => {
        const inGroup = LAYERS.filter((L) => L.group === g);
        if (!inGroup.length) return null;
        return (
          <div key={g}>
            <p className={s.groupLabel}>{g}</p>
            <div className={s.layers} role="group" aria-label={g}>
              {inGroup.map((L) => (
                <button
                  key={L.id}
                  type="button"
                  className={s.layer}
                  aria-pressed={L.id === active.id}
                  onClick={() => onChange(L)}
                >
                  <span className={s.tick} aria-hidden />
                  <span>
                    {L.name}
                    <span className={s.layerNote}><span>{L.note}</span></span>
                  </span>
                </button>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}
