import Link from 'next/link';
import SiteFooter from '@/components/SiteFooter';

export const metadata = { title: 'Not found' };

/* Static export writes this as 404.html, which Vercel serves for any path the
   export does not contain. Same document shell as every other page so it
   does not read as a different site. */
export default function NotFound() {
  return (
    <>
      <main className="page">
        <div className="doc solo">
          <div className="doc-main">
            <header className="page-head">
              <p className="eyebrow">404</p>
              <h1>Nothing at this address</h1>
              <p className="lede">
                The page may have moved, or the link was mistyped. Everything on
                the site is reachable from these five places.
              </p>
            </header>
            <article className="prose">
              <ul>
                <li><Link href="/">The map</Link> — every area, with search by town, county or ZIP</li>
                <li><Link href="/analysis/">Analysis</Link> — what the index found</li>
                <li><Link href="/methodology/">Methodology</Link> — how it is built and validated</li>
                <li><Link href="/datasets/">Data</Link> — sources, the full table as CSV, and the dictionary</li>
                <li><Link href="/about/">About</Link> — why it exists and what it is not</li>
              </ul>
            </article>
          </div>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
