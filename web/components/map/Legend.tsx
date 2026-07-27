'use client';

import { rampFor, type LayerDef } from '@/lib/layers';
import s from './map.module.css';

/**
 * The key for whatever the map is currently drawing.
 *
 * Five discrete blocks rather than a smooth gradient, because the map
 * interpolates between exactly five stops and a continuous bar would promise a
 * resolution the classification does not have. For an inverted layer the blocks
 * are reversed, so the swatch under a label always matches the fill.
 *
 * The `key` on the wrapper is the layer id: switching layers replaces the
 * element rather than mutating it, which re-runs the step animation. That is
 * the whole feedback that the control did something.
 */
export default function Legend({ layer }: { layer: LayerDef }) {
  return (
    <div key={layer.id} className={s.detail}>
      <p className={s.legendHead}>{layer.name}</p>

      {layer.kind === 'categorical' ? (
        // A classification has no scale to show, so name each class instead.
        layer.categories.map((c) => (
          <div className={s.key} key={c.value}>
            <span className={s.swatch} style={{ background: c.color }} aria-hidden />
            <span>{c.label}</span>
          </div>
        ))
      ) : (
        <>
          <div className={s.ramp} aria-hidden>
            {rampFor(layer).map((c, i) => (
              <span
                key={c}
                className={s.rampStep}
                style={{ background: c, animationDelay: `${i * 35}ms` }}
              />
            ))}
          </div>
          <div className={s.ends}>
            <span>{layer.lo}</span>
            <span>{layer.hi}</span>
          </div>
        </>
      )}

      {layer.kind !== 'categorical' && (
        <div className={s.key}>
          <span className={`${s.swatch} ${s.swatchHatch}`} aria-hidden />
          <span>Hatched: rank interval too wide to place this area confidently</span>
        </div>
      )}

      <div className={s.key}>
        <span className={`${s.swatch} ${s.swatchNoData}`} aria-hidden />
        <span>
          {layer.kind === 'categorical'
            ? 'Not tested: too few residents or deaths to estimate'
            : 'No data: too few residents or deaths to estimate'}
        </span>
      </div>
    </div>
  );
}
