'use client';

import { useEffect, useState } from 'react';
import RankInterval from '@/components/charts/RankInterval';
import { n0, n1, DASH } from '@/lib/format';
import { CSV_PATH } from '@/lib/data';
import s from './map.module.css';

/** Feature properties arrive from vector tiles as loosely typed values. */
export type Props = Record<string, string | number | boolean | null | undefined>;

const num = (p: Props, k: string): number | null => {
  const v = p[k];
  if (v === null || v === undefined || v === '') return null;
  const f = Number(v);
  return Number.isFinite(f) ? f : null;
};

const ROWS: [string, string, (v: number) => string][] = [
  ['Deaths per 100k, age-adjusted', 'asmr_per_100k', n0],
  ['Primary care per 100k', 'access_primary_care', n0],
  ['Clinic staff FTE per 100k', 'access_safety_net', n1],
  ['No health cover', 'uninsured_pct', (v) => n1(v) + '%'],
  ['No vehicle', 'no_vehicle_pct', (v) => n1(v) + '%'],
  ['COPD', 'copd_pct', (v) => n1(v) + '%'],
  ['Diabetes', 'diabetes_pct', (v) => n1(v) + '%'],
];

/**
 * Put the current URL on the clipboard. The URL already carries the selected
 * area and layer (see lib/urlState.ts), so "copy link" is exactly that and
 * needs no serialising of its own. Where the clipboard API is unavailable —
 * plain http, an old browser — a prompt shows the URL selected, which is the
 * one fallback that works everywhere and stays keyboard-reachable.
 */
function CopyLink() {
  const [done, setDone] = useState(false);
  useEffect(() => {
    if (!done) return;
    const t = setTimeout(() => setDone(false), 1600);
    return () => clearTimeout(t);
  }, [done]);

  const copy = async () => {
    const url = window.location.href;
    try {
      await navigator.clipboard.writeText(url);
      setDone(true);
    } catch {
      window.prompt('Copy this link', url);
    }
  };

  return (
    <button type="button" className={s.action} onClick={copy} aria-live="polite">
      {done ? 'Copied' : 'Copy link'}
    </button>
  );
}

export default function AreaDetail({
  p, onClear,
}: {
  p: Props | null;
  onClear: () => void;
}) {
  if (!p) {
    return (
      <>
        <p className="eyebrow">Selected area</p>
        <p className={s.empty}>
          Click any area on the map — or any row in the shortlist below — to see
          its rank, the range that rank could plausibly take, and the
          measurements behind it.
        </p>
      </>
    );
  }

  const pop = num(p, 'population');
  const prob = num(p, 'prob_worst_decile');
  const med = num(p, 'rank_median');
  const p05 = num(p, 'rank_p05');
  const p95 = num(p, 'rank_p95');
  const width = num(p, 'rank_width');

  // The name leads and the ZIP follows in the sub-line. The ZIP is the
  // identity every table joins on, so it stays visible, but "near Dorris,
  // Siskiyou County" is the thing a reader can actually place.
  const label = typeof p.label === 'string' && p.label ? p.label : null;
  const head = (
    <>
      <div className={s.detailHead}>
        <p className="eyebrow">Selected area</p>
        <div className={s.actions}>
          <CopyLink />
          <button type="button" className={s.action} onClick={onClear}>
            Clear
          </button>
        </div>
      </div>
      <p className={label ? s.placeName : s.place}>
        {label ?? String(p.geo_id ?? DASH)}
      </p>
      <p className={s.placeSub}>
        {label && <span className="num">{String(p.geo_id ?? DASH)}</span>}
        {label && ' · '}
        {pop == null ? DASH : n0(pop)} residents
      </p>
    </>
  );

  // No composite score is a fact about the area, not a rendering failure, so
  // say which fact it is.
  if (prob == null || med == null || p05 == null || p95 == null) {
    return (
      <div className={s.enter} key={String(p.geo_id)}>
        {head}
        <p className={s.verdict}>
          No composite score. Either too few residents or too few recorded
          deaths to estimate a rate that would mean anything.
        </p>
      </div>
    );
  }

  const pc = (prob * 100).toFixed(0);
  const verdict =
    prob >= 0.8
      ? <>Reliably among the worst-served: it lands in the bottom decile in <b>{pc}%</b> of simulations.</>
      : prob <= 0.05
        ? <>Consistently outside the worst decile, in <b>{pc}%</b> of simulations.</>
        : <>Uncertain. It reaches the bottom decile in <b>{pc}%</b> of simulations, so its position cannot be stated with confidence.</>;

  return (
    // Keyed on the area, so picking a new one replays the entrance rather than
    // silently swapping numbers under the reader's eyes.
    <div className={s.enter} key={String(p.geo_id)}>
      {head}
      <div className={s.bandWrap}>
        <RankInterval median={med} p05={p05} p95={p95} />
      </div>
      <p className={s.verdict}>
        Ranked <b>#{n0(med)}</b>, but anywhere from <b>#{n0(p05)}</b> to{' '}
        <b>#{n0(p95)}</b> is consistent with the data
        {width != null && <> — a span of {n0(width)} places</>}. {verdict}
      </p>
      {String(p.low_reliability) === 'true' && (
        <p className={s.flagRow}>
          <span className="flag">Small population — treat with care</span>
        </p>
      )}
      <table className={s.rows}>
        <tbody>
          {ROWS.map(([label, key, fmt]) => {
            const v = num(p, key);
            if (v == null) return null;
            return (
              <tr key={key}>
                <th scope="row">{label}</th>
                <td>{fmt(v)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className={s.csvLink}>
        <a href={CSV_PATH}>Every area, every column, as CSV</a>
      </p>
    </div>
  );
}
