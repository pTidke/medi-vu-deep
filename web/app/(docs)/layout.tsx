import SiteFooter from '@/components/SiteFooter';

/* The four document pages share a footer; the map page does not, because its
   two-pane shell owns the full viewport and puts the same provenance in its
   rail. A route group keeps the URLs as they were. */
export default function DocsLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      {children}
      <SiteFooter />
    </>
  );
}
