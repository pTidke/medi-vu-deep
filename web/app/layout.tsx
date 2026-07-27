import type { Metadata, Viewport } from 'next';
import { Fraunces, IBM_Plex_Sans, IBM_Plex_Mono } from 'next/font/google';
import Nav from '@/components/Nav';
import Reveal from '@/components/ui/Reveal';
import './globals.css';

/* Self-hosted via next/font: no render-blocking request to Google, no layout
   shift, and the site keeps working offline.

   Three faces, each with one job. Fraunces sets the page title and the wordmark
   and appears nowhere else — one editorial note per page, so the site does not
   read as a template. Plex Sans carries every heading below h1, all interface
   text and the stat-tile figures. Plex Mono carries every number that sits in a
   column. */
const fraunces = Fraunces({
  subsets: ['latin'], weight: ['600'], style: ['normal', 'italic'],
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
  title: {
    default: 'Medi-Vu — where California runs short of care',
    template: '%s — Medi-Vu',
  },
  description:
    'A composite healthcare access index across 1,389 California ZIP code areas, '
    + 'combining supply, health burden and access barriers, shown with its uncertainty.',
};

export const viewport: Viewport = {
  themeColor: '#F6F6F3',
  colorScheme: 'light',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${fraunces.variable} ${plexSans.variable} ${plexMono.variable}`}>
      <body>
        {/* The entrance animation hides its elements until observed, so without
            scripting they must be shown unconditionally. */}
        <noscript>
          <style>{'[data-reveal]{opacity:1!important;transform:none!important}'}</style>
        </noscript>
        <Nav />
        {children}
        <Reveal />
      </body>
    </html>
  );
}
