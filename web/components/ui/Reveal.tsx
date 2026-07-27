'use client';

import { usePathname } from 'next/navigation';
import { useEffect } from 'react';

/**
 * The site's only entrance animation, installed once for the whole document.
 *
 * Pages are server components and stay that way: they mark an element with
 * `data-reveal` and this flips `data-shown` when it first scrolls into view.
 * The alternative — wrapping sections in a client component — would push the
 * client boundary up through every page for a 10px translate.
 *
 * The CSS hides `[data-reveal]` until shown, so a script failure would hide
 * content. Two guards against that: elements already on screen are shown in the
 * same tick the observer is created, and anything still hidden after the first
 * frame with no observer is force-shown.
 */
export default function Reveal() {
  const path = usePathname();

  useEffect(() => {
    const nodes = Array.from(
      document.querySelectorAll<HTMLElement>('[data-reveal]:not([data-shown])'),
    );
    if (!nodes.length) return;

    const show = (el: HTMLElement) => { el.dataset.shown = 'true'; };

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced || typeof IntersectionObserver === 'undefined') {
      nodes.forEach(show);
      return;
    }

    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (!e.isIntersecting) continue;
          show(e.target as HTMLElement);
          io.unobserve(e.target);
        }
      },
      // Start a little before the element reaches the viewport, so the fade has
      // finished by the time it is properly in view rather than during.
      { rootMargin: '0px 0px -8% 0px', threshold: 0.01 },
    );

    nodes.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [path]);

  return null;
}
