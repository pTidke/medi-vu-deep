'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { SUMMARY } from '@/lib/data';

const LINKS = [
  { href: '/', label: 'Map' },
  { href: '/analysis', label: 'Analysis' },
  { href: '/methodology', label: 'Methodology' },
  { href: '/datasets', label: 'Data' },
  { href: '/about', label: 'About' },
];

export default function Nav() {
  const path = usePathname();
  // Trailing slashes are on, so normalise before comparing.
  const here = path.replace(/\/+$/, '') || '/';

  const list = useRef<HTMLElement>(null);
  // scaleX against a 1px base, so the slide is one transform and never a
  // layout pass. Hidden until measured, otherwise it flashes at x=0 on load.
  const [marker, setMarker] = useState<{ x: number; w: number } | null>(null);

  const measure = useCallback(() => {
    const el = list.current;
    const active = el?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!el || !active) return setMarker(null);
    // offsetLeft is measured against this container, and the marker lives
    // inside it, so the two scroll together and no scroll correction applies.
    setMarker({ x: active.offsetLeft, w: active.offsetWidth });
  }, []);

  useLayoutEffect(measure, [measure, here]);

  useEffect(() => {
    const el = list.current;
    if (!el) return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    // Web fonts land after first paint and change the link widths under it.
    document.fonts?.ready.then(measure).catch(() => { });
    return () => ro.disconnect();
  }, [measure]);

  return (
    <header className="nav">
      <Link href="/" className="wordmark">Medi&#8209;Vu</Link>

      <nav className="links" ref={list} aria-label="Sections">
        {LINKS.map(({ href, label }) => (
          <Link
            key={href}
            href={href}
            aria-current={here === href ? 'page' : undefined}
          >
            {label}
          </Link>
        ))}
        <span
          className="marker"
          aria-hidden
          style={{
            opacity: marker ? 1 : 0,
            transform: marker
              ? `translateX(${marker.x}px) scaleX(${marker.w})`
              : 'scaleX(0)',
          }}
        />
      </nav>

      {/* {SUMMARY.generated && (
        <span className="stamp" title="Date of the pipeline run these figures come from">
          Built {SUMMARY.generated}
        </span>
      )} */}
    </header>
  );
}
