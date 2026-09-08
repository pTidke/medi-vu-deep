import { ImageResponse } from 'next/og';
import { SUMMARY } from '@/lib/data';

/* The social card, at /og.png.
   Generated at build time, so it is a static PNG in the export like everything
   else. A route handler rather than the opengraph-image file convention: that
   convention writes an extensionless file, which a static host may serve with
   no image content type, and the crawlers that build link previews check the
   type. The layout's metadata points at this path explicitly.

   Same argument as the site: the wordmark, the one-line claim, and the
   signature figure — a rank drawn as the span it could plausibly occupy.
   Satori supports a subset of CSS, hence the inline flex. */

export const dynamic = 'force-static';

export const SIZE = { width: 1200, height: 630 };

const INK = '#181818';
const INK_2 = '#4A4A4A';
const INK_3 = '#6B6B6B';
const GROUND = '#F3F3F3';
const RULE = '#D6D6D6';
const SPAN = '#8C8C8C';

export function GET() {
  const areas = (SUMMARY.n_zcta ?? 1389).toLocaleString('en-US');
  const built = SUMMARY.generated ? `Data build ${SUMMARY.generated}` : '';

  return new ImageResponse(
    (
      <div
        style={{
          width: '100%', height: '100%',
          display: 'flex', flexDirection: 'column', justifyContent: 'space-between',
          padding: '72px 80px 64px',
          background: GROUND, color: INK,
          fontFamily: 'sans-serif',
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          <div style={{ fontSize: 30, fontWeight: 700, letterSpacing: -0.5 }}>Medi‑Vu</div>
          <div style={{ fontSize: 76, fontWeight: 700, lineHeight: 1.04, letterSpacing: -2, marginTop: 36, maxWidth: 980 }}>
            Where California runs short of care
          </div>
          <div style={{ fontSize: 34, color: INK_2, marginTop: 22, lineHeight: 1.3 }}>
            and how sure we can be.
          </div>
        </div>

        {/* The rank-interval figure: track, plausible span, median tick. */}
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          <div style={{ position: 'relative', display: 'flex', alignItems: 'center', height: 40, width: 1040 }}>
            <div style={{ position: 'absolute', left: 0, right: 0, top: 17, height: 6, borderRadius: 3, background: RULE }} />
            <div style={{ position: 'absolute', left: 240, width: 380, top: 14, height: 12, borderRadius: 6, background: SPAN }} />
            <div style={{ position: 'absolute', left: 402, width: 6, top: 4, height: 32, borderRadius: 3, background: INK }} />
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 22, fontSize: 24, color: INK_3 }}>
            {/* One string each: Satori counts an expression and its neighbouring
                text as separate children and then demands display:flex. */}
            <div>{`${areas} ZIP code areas · every score with its uncertainty`}</div>
            <div>{built}</div>
          </div>
        </div>
      </div>
    ),
    { ...SIZE },
  );
}
