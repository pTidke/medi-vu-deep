import type { Metadata } from 'next';
import { Fraunces, IBM_Plex_Sans, IBM_Plex_Mono } from 'next/font/google';
import Nav from '@/components/Nav';
import './globals.css';

/* Self-hosted via next/font: no render-blocking request to Google, no layout
   shift, and the site keeps working offline. */
const fraunces = Fraunces({
  subsets: ['latin'], weight: ['400', '600'],
  variable: '--font-fraunces', display: 'swap',
});
const plexSans = IBM_Plex_Sans({
  subsets: ['latin'], weight: ['400', '500', '600'],
  variable: '--font-plex-sans', display: 'swap',
});
const plexMono = IBM_Plex_Mono({
  subsets: ['latin'], weight: ['400', '500'],
  variable: '--font-plex-mono', display: 'swap',
});

export const metadata: Metadata = {
  title: 'Medi-Vu — where California runs short of care',
  description:
    'A composite healthcare access index across 1,389 California ZIP code areas, '
    + 'combining supply, health burden and access barriers, shown with its uncertainty.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${fraunces.variable} ${plexSans.variable} ${plexMono.variable}`}>
      <body>
        <Nav />
        {children}
      </body>
    </html>
  );
}
