/**
 * Static export. Everything the site shows is precomputed by the pipeline, so
 * there is nothing for a server to do at request time and the whole thing can
 * live on any static host.
 *
 * BASE PATH
 * Deploying to a domain root (Vercel, Netlify, a custom domain) needs no
 * basePath. Deploying to GitHub Pages under a repo path needs it, and it is
 * far easier to set now than to retrofit once links and asset URLs exist.
 * Set NEXT_PUBLIC_BASE_PATH=/Medi-vu at build time for that case.
 */
const basePath = process.env.NEXT_PUBLIC_BASE_PATH || '';

const nextConfig = {
  output: 'export',
  basePath,
  // Static export cannot run the image optimiser.
  images: { unoptimized: true },
  // Trailing slashes keep GitHub Pages from 404ing on nested routes.
  trailingSlash: true,
};

export default nextConfig;
