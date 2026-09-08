import type { MetadataRoute } from 'next';
import { SITE_URL, SUMMARY } from '@/lib/data';

export const dynamic = 'force-static';

/* Five pages. lastModified is the data build date rather than the deploy
   date: it is the one the content actually changes on. */
export default function sitemap(): MetadataRoute.Sitemap {
  const lastModified = SUMMARY.generated ? new Date(SUMMARY.generated) : undefined;
  const pages: [string, number][] = [
    ['/', 1],
    ['/analysis/', 0.8],
    ['/methodology/', 0.8],
    ['/datasets/', 0.8],
    ['/about/', 0.5],
  ];
  return pages.map(([path, priority]) => ({
    url: `${SITE_URL}${path}`,
    lastModified,
    changeFrequency: 'monthly',
    priority,
  }));
}
