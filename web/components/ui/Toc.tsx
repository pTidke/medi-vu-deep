'use client';

import { useEffect, useState } from 'react';

export interface TocItem { id: string; label: string }

/**
 * Contents rail for the long documents, with scroll-spy.
 *
 * Shown only above 1080px (see globals.css). Below that it is hidden rather
 * than stacked: a table of contents sitting above the content it indexes is
 * furniture, not navigation, and on a phone it pushes the article down a
 * screen for no benefit.
 */
export default function Toc({ items }: { items: TocItem[] }) {
  const [active, setActive] = useState(items[0]?.id);

  useEffect(() => {
    const heads = items
      .map((i) => document.getElementById(i.id))
      .filter((el): el is HTMLElement => !!el);
    if (!heads.length) return;

    // The band is the top third of the viewport: a heading counts as current
    // once it reaches the reading position, not when it first appears at the
    // bottom of the screen.
    const io = new IntersectionObserver(
      (entries) => {
        const hit = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (hit) setActive(hit.target.id);
      },
      { rootMargin: '-12% 0px -66% 0px', threshold: 0 },
    );
    heads.forEach((h) => io.observe(h));
    return () => io.disconnect();
  }, [items]);

  return (
    <nav className="toc" aria-label="On this page">
      {items.map((i) => (
        <a key={i.id} href={`#${i.id}`} data-active={active === i.id}>
          {i.label}
        </a>
      ))}
    </nav>
  );
}
