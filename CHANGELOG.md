# Changelog

Site and data releases. Data builds are identified by the `generated` date in
`web/public/data/summary.json`, which the site prints in its footer.

## 2026-09 — public release

Data build: 2026-07-27.

- The map is shareable: the selected area and layer live in the URL
  (`/?area=96058&layer=rank_equal`), and a Copy link button puts it on the
  clipboard.
- An area can be deselected: click empty map, press Escape, or use Clear.
- A first-visit "How to read this map" note in the rail.
- Full table of all 1,389 areas as CSV, with a data dictionary on the Data page.
- Site footer with the data build date, source vintages, licences,
  OpenStreetMap attribution, and a link for corrections.
- Favicon, social preview image, robots.txt and sitemap.
- 404 page and error boundary.
- Continuous integration: pipeline tests and a site build on every push.
- Licences: MIT for code, CC BY 4.0 for the published data.
- Methodology page no longer describes the superseded straight-line
  accessibility model.

## 2026-07 — drive time, names, search

- Accessibility measured over the road network with OSRM instead of straight
  lines.
- Every area named after its town or county; search by town, county or ZIP.
- Safety-net supply weighted by staffed FTE.
- ACS margins of error propagated through the barrier layer and the
  age-standardisation denominators.
- HPSA validation turned from inconclusive into a result.
- Light dashboard redesign; hue reserved for data.
