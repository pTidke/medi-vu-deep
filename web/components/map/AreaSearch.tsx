'use client';

import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { searchAreas, AREA_COUNT, type Area } from '@/lib/search';
import s from './map.module.css';

/**
 * Search the map by town, county or ZIP.
 *
 * A combobox, built to the ARIA pattern rather than as an input with a div
 * under it: the listbox is owned by the input via aria-controls, the highlighted
 * option is named by aria-activedescendant, and focus never leaves the input.
 * That is what makes the arrow keys work for everyone rather than only for
 * people using a mouse.
 *
 * Results are computed during render rather than in an effect. The matcher runs
 * over 1,395 short strings, which is well inside a frame, and an effect would
 * add a render where the query and the results disagree.
 */
export default function AreaSearch({ onPick }: { onPick: (id: string) => void }) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const listId = useId();

  const results = useMemo(() => searchAreas(query), [query]);

  // Clamp rather than reset: retyping a character should not throw away the
  // reader's position in a list that mostly did not change.
  useEffect(() => { setActive((i) => Math.min(i, Math.max(results.length - 1, 0))); },
    [results.length]);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', away);
    return () => document.removeEventListener('mousedown', away);
  }, [open]);

  const choose = (a: Area) => {
    onPick(a.id);
    setQuery(a.label);
    setOpen(false);
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { setOpen(false); return; }
    if (!results.length) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setOpen(true);
      setActive((i) => (i + 1) % results.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setOpen(true);
      setActive((i) => (i - 1 + results.length) % results.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      choose(results[active]);
    }
  };

  const showing = open && results.length > 0;
  const searched = query.trim().length >= 2;

  // What a sighted reader infers from the list's length, a screen reader is
  // told. Polite, so it never talks over the keystroke that caused it.
  const status = !open || !searched
    ? ''
    : results.length === 0
      ? 'No matches'
      : `${results.length} ${results.length === 1 ? 'match' : 'matches'}, use the arrow keys to choose`;

  return (
    <div className={s.search} ref={box}>
      <input
        className={s.searchInput}
        type="text"
        role="combobox"
        aria-expanded={showing}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showing ? `${listId}-${active}` : undefined}
        aria-label={`Search ${AREA_COUNT.toLocaleString()} areas by town, county or ZIP code`}
        placeholder="Search a town, county or ZIP"
        value={query}
        onChange={(e) => { setQuery(e.target.value); setOpen(true); setActive(0); }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKey}
        spellCheck={false}
        autoComplete="off"
      />

      <div className="sr-only" role="status" aria-live="polite">{status}</div>

      {query && (
        <button
          type="button"
          className={s.searchClear}
          aria-label="Clear search"
          onClick={() => { setQuery(''); setOpen(false); }}
        >
          ×
        </button>
      )}

      {showing && (
        <ul className={s.searchList} id={listId} role="listbox">
          {results.map((a, i) => (
            <li
              key={a.id}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              className={s.searchItem}
              data-active={i === active}
              // mousedown, not click: the input's blur would close the list
              // before a click ever landed.
              onMouseDown={(e) => { e.preventDefault(); choose(a); }}
              onMouseEnter={() => setActive(i)}
            >
              <span className={s.searchName}>{a.label}</span>
              <span className={s.searchZip}>{a.id}</span>
            </li>
          ))}
        </ul>
      )}

      {open && searched && results.length === 0 && (
        <div className={s.searchEmpty}>
          Nothing matches &ldquo;{query.trim()}&rdquo;
        </div>
      )}
    </div>
  );
}
