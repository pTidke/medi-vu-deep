# Deploying the site

The website is a **static export**. Nothing runs at request time: every figure
it shows was computed by the pipeline and committed as JSON, and the map is a
single vector-tile archive served as a file. That means the deploy has no
database, no API routes, no serverless functions, and no build-time access to
the source data.

Everything the site needs is already in the repository:

```
web/public/medivu.pmtiles      9.9 MB   the map
web/public/data/*.json         ~80 KB   every number on every page
```

You do **not** need Python, the 11 GB NPPES file, the OSRM graph, or a Census
API key to deploy. Those are for regenerating the data, not for serving it.

---

## Vercel, first deploy

The repository root is a Python project and the site lives in `web/`, so the
only setting that matters is the root directory.

1. **New Project → Import** `pTidke/medi-vu-deep`.
2. **Root Directory: `web`.** Click Edit next to it and pick the folder. This
   is the whole trick — pointed at the repository root, Vercel finds a
   `pyproject.toml` and no framework, and the build fails.
3. **Framework Preset:** Next.js. It should be detected once the root directory
   is right.
4. **Build and Output:** leave every field on its default. `next.config.mjs`
   sets `output: 'export'`, so Next writes a static site to `web/out/` and
   Vercel serves it. If the deploy succeeds but every route 404s, set **Output
   Directory** to `out` explicitly and redeploy.
5. **Environment Variables:** none required. In particular do **not** set
   `NEXT_PUBLIC_BASE_PATH` — that exists for GitHub Pages, where the site lives
   under a repository path. On Vercel the site is at the domain root, and a
   base path there breaks every asset URL including the map.

   The one optional variable is `NEXT_PUBLIC_SITE_URL`. It is the canonical
   origin printed into the sitemap, the canonical links, the social-card URL
   and the citation string, and it defaults to `https://medi-vu-deep.vercel.app`
   (see `lib/data.ts`). When the site moves to a custom domain, set it to that
   origin, with no trailing slash, and redeploy. Nothing else changes.
6. **Production branch: `main`.** Vercel deploys the production branch on
   every push; feature branches get preview URLs. Work is merged to `main`,
   never deployed from a branch.
7. **Deploy.**

## Checking it actually worked

The page can render perfectly while the map is broken, so check the map
specifically:

- **The map draws California in colour.** If you get the paper background and
  the "tiles will not load" panel, open the browser network tab and look at the
  request for `medivu.pmtiles`. It should return **206 Partial Content**, not
  200.
- **Why 206 matters.** PMTiles reads a small header and then fetches individual
  tiles by byte offset, using HTTP range requests. A host that ignores `Range`
  answers every one of those with the entire 9.9 MB file. Vercel supports
  ranges, so this should just work — but it is the first thing to check on any
  other host. For local testing of the export use `npx serve out` (Python's
  built-in `http.server` does **not** support ranges and shows a blank map).
- **Search returns results.** Type `kern` into the box on the map. If the box
  is there but nothing matches, `public/data/places.json` did not ship.
- **A link restores its state.** Open `/?area=96058&layer=rank_equal`: the map
  should frame the area near Dorris with the composite-rank layer active.
- **The public surface is there.** `/robots.txt`, `/sitemap.xml`,
  `/opengraph-image` (a 1200×630 PNG) and `/data/medivu_zcta.csv` (served as
  `text/csv`, 1,389 data rows) all return 200. A missing one means the export
  was built from the wrong directory.
- **A bad path gets the 404 page**, not Vercel's default.

## Redeploying after a pipeline run

Rerunning the pipeline changes files that are committed to the repository:

```bash
make all                     # regenerates the JSON, the CSV and the tiles
git add web/public
git commit -m "chore: refresh site data"
git push
```

Vercel rebuilds on push. The site's prose reads its numbers from those JSON
files, so the pages update themselves — that is the point of exporting every
figure rather than typing any of them into a component. The "Data build" date
in the footer and sitemap is the gold layer's modification date, not the
export date, so it moves only when the pipeline actually reran.

Add a dated entry to `CHANGELOG.md` at the repository root for every data
refresh: the public CSV is cited by build date, and the changelog is where a
reader finds out what changed between two of them.

## A note on the tile archive

`medivu.pmtiles` is 9.9 MB and is committed. That is deliberate: it makes the
deploy a pure static push with no external storage to configure or pay for, and
9.9 MB is comfortably inside every limit that applies.

The cost is that each pipeline run adds another ~10 MB blob to git history. The
repository is around 59 MB today, which is fine. If that becomes annoying, the
fix is to move the archive to object storage (R2, S3) and point
`MapCanvas.tsx` at its URL — the code already builds the URL from a base path,
so it is a one-line change plus a CORS rule. Do not reach for git-lfs on
Vercel; LFS objects are not fetched during the build by default and the map
would silently 404.

## Other hosts

The export is a plain directory of files, so anything that serves static files
and honours `Range` will work: Netlify, Cloudflare Pages, S3 + CloudFront.

For **GitHub Pages** only, the site lives under `/<repo>`, so build with:

```bash
NEXT_PUBLIC_BASE_PATH=/medi-vu-deep npm run build
```
