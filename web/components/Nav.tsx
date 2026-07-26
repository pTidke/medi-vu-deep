'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const LINKS = [
  { href: '/', label: 'Map' },
  { href: '/methodology', label: 'Methodology' },
  { href: '/analysis', label: 'Analysis' },
  { href: '/datasets', label: 'Data' },
  { href: '/about', label: 'About' },
];

export default function Nav() {
  const path = usePathname();
  // Trailing slashes are on, so normalise before comparing.
  const here = path.replace(/\/+$/, '') || '/';

  return (
    <header className="nav">
      <Link href="/" className="wordmark">Medi-Vu</Link>
      <nav>
        {LINKS.map(({ href, label }) => (
          <Link
            key={href}
            href={href}
            aria-current={here === href ? 'page' : undefined}
          >
            {label}
          </Link>
        ))}
      </nav>
    </header>
  );
}
