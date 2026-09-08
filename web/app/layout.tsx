import type { Metadata, Viewport } from 'next';
import { Archivo, Spline_Sans_Mono } from 'next/font/google';
import Nav from '@/components/Nav';
import Reveal from '@/components/ui/Reveal';
import { SITE_URL } from '@/lib/data';
import './globals.css';

/* Self-hosted via next/font: no render-blocking request to Google, no layout
   shift, and the site keeps working offline.

   TWO FAMILIES, SPLIT ON WHAT A GLYPH IS RATHER THAN ON WHERE IT SITS.

   Words are Archivo. Measured quantities are Spline Sans Mono. That is the
   whole rule, and it is the type system's argument: this is a project about
   numbers and how much they can be trusted, so a reader should be able to tell
   a measurement from a sentence without reading either. A rank, a ZIP, a
   percentage and a correlation are set in the mono at tabular width; a heading,
   a label and a paragraph are not. Nothing is mono because it "looks
   technical".

   Archivo (Omnibus-Type) is a grotesque drawn from Roman No.1 and the American
   newspaper and signage grotesques, built for small-size setting under load. Its
   squared shoulders and tight apertures read as engineered rather than
   editorial, and the variable weight axis spans 100-900 — enough contrast for a
   display heading and a 11px label out of one family, which is why there is no
   separate display face. The previous build used a high-contrast display serif
   for h1 and the wordmark; that is a magazine's move, and this is not a
   magazine.

   Both are variable fonts, so `weight` is omitted deliberately: that ships the
   full axis rather than pinning discrete cuts. */
const archivo = Archivo({
  subsets: ['latin'], style: ['normal', 'italic'],
  variable: '--font-sans', display: 'swap',
});
const mono = Spline_Sans_Mono({
  subsets: ['latin'],
  variable: '--font-mono', display: 'swap',
});

const OG_ALT =
  'Medi-Vu — where California runs short of care, and how sure we can be';

const DESCRIPTION =
  'A composite healthcare access index across 1,389 California ZIP code areas, '
  + 'combining supply, health burden and access barriers, shown with its uncertainty.';

export const metadata: Metadata = {
  // Absolute URLs for the social card and canonical link come from here. One
  // env var away from a custom domain; see lib/data.ts.
  metadataBase: new URL(SITE_URL),
  title: {
    default: 'Medi-Vu — where California runs short of care',
    template: '%s — Medi-Vu',
  },
  description: DESCRIPTION,
  openGraph: {
    type: 'website',
    siteName: 'Medi-Vu',
    locale: 'en_US',
    title: 'Medi-Vu — where California runs short of care',
    description: DESCRIPTION,
    // Named explicitly rather than through the opengraph-image file
    // convention: that writes an extensionless file, and a static host can
    // serve it with no image content type, which the crawlers that build
    // link previews check. See app/og.png/route.tsx.
    images: [{ url: '/og.png', width: 1200, height: 630, alt: OG_ALT }],
  },
  twitter: { card: 'summary_large_image', images: ['/og.png'] },
  robots: { index: true, follow: true },
};

export const viewport: Viewport = {
  themeColor: '#F3F3F3',
  colorScheme: 'light',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${archivo.variable} ${mono.variable}`}>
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
