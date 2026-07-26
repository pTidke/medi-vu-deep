# Superseded prototype

The standalone map that came before the React app, kept only as a reference.

- `index.html` — single-file MapLibre + PMTiles map
- `serve.py` — static server with HTTP range support, which the built-in
  `python -m http.server` lacks; PMTiles needs ranges, and without them the map
  silently stays blank
- `check_browser.js` — puppeteer console capture, used while debugging map startup

Nothing here is part of the build. The live site is the Next.js app one level up.
