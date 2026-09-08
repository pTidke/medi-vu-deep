'use client';

import { useEffect } from 'react';
import Link from 'next/link';
import { ISSUES_URL } from '@/lib/data';

/* Client-side error boundary. Everything on the site is static, so the only
   way to land here is a script failing after the page rendered — most likely
   in the map. Say so plainly, offer the two things that help, and put the
   message in the console where a bug report can find it. */
export default function ErrorPage({
  error, reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => { console.error('[medivu]', error); }, [error]);

  return (
    <main className="page">
      <div className="doc solo">
        <div className="doc-main">
          <header className="page-head">
            <p className="eyebrow">Error</p>
            <h1>Something broke rendering this page</h1>
            <p className="lede">
              The data is fine; a script on this page is not. Reloading usually
              clears it. If it does not, the message below is what to report.
            </p>
          </header>
          <article className="prose">
            <p>
              <button type="button" className="button" onClick={reset}>Try again</button>
              {' '}
              <Link href="/">Back to the map</Link>
              {' · '}
              <a href={ISSUES_URL}>Report it</a>
            </p>
            <pre><code>{error.message}{error.digest ? `\n${error.digest}` : ''}</code></pre>
          </article>
        </div>
      </div>
    </main>
  );
}
