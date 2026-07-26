const puppeteer = require('puppeteer');

(async () => {
  const browser = await puppeteer.launch({ headless: 'new' });
  const page = await browser.newPage();
  await page.setViewport({ width: 1280, height: 800 });
  
  const logs = [];
  page.on('console', msg => logs.push(`[${msg.type()}] ${msg.text()}`));
  page.on('pageerror', err => logs.push(`[pageerror] ${err.toString()}`));

  try {
    await page.goto('http://localhost:3000', { waitUntil: 'networkidle2', timeout: 15000 });
    console.log('Page loaded, waiting 8 seconds for tiles...');
    await new Promise(r => setTimeout(r, 8000));

    // Check dimensions of key elements
    const info = await page.evaluate(() => {
      const shell = document.querySelector('[class*="shell"]');
      const canvasWrap = document.querySelector('[class*="canvasWrap"]');
      const canvas = document.querySelector('[class*="canvas"]');
      const maplibreCanvas = document.querySelector('.maplibregl-canvas');
      const maplibreContainer = document.querySelector('.maplibregl-map');
      
      const rect = (el) => {
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { width: r.width, height: r.height, top: r.top, left: r.left,
                 display: window.getComputedStyle(el).display,
                 visibility: window.getComputedStyle(el).visibility,
                 opacity: window.getComputedStyle(el).opacity,
                 position: window.getComputedStyle(el).position,
                 overflow: window.getComputedStyle(el).overflow };
      };
      
      return {
        shell: rect(shell),
        canvasWrap: rect(canvasWrap),
        canvas: rect(canvas),
        maplibreCanvas: rect(maplibreCanvas),
        maplibreContainer: rect(maplibreContainer),
        bodyDimensions: { width: document.body.clientWidth, height: document.body.clientHeight },
        maplibreExists: !!maplibreContainer,
        canvasExists: !!maplibreCanvas,
        numMaplibreElements: document.querySelectorAll('.maplibregl-map').length,
        allCanvasElements: document.querySelectorAll('canvas').length,
      };
    });
    
    console.log('\n=== ELEMENT DIMENSIONS ===');
    console.log('Body:', JSON.stringify(info.bodyDimensions));
    console.log('Shell:', JSON.stringify(info.shell));
    console.log('canvasWrap:', JSON.stringify(info.canvasWrap));
    console.log('canvas div:', JSON.stringify(info.canvas));
    console.log('maplibregl-map:', JSON.stringify(info.maplibreContainer));
    console.log('maplibregl-canvas:', JSON.stringify(info.maplibreCanvas));
    console.log('MapLibre exists?', info.maplibreExists);
    console.log('Canvas exists?', info.canvasExists);
    console.log('# maplibre maps:', info.numMaplibreElements);
    console.log('# canvas elements:', info.allCanvasElements);

    // Check if zcta source exists and has data
    const mapState = await page.evaluate(() => {
      const mapEl = document.querySelector('.maplibregl-map');
      if (!mapEl || !mapEl.__mlMap) return { hasMap: false };
      // Try internal access
      return { hasMap: true };
    });
    console.log('\nMap state:', JSON.stringify(mapState));
    
    console.log('\n=== CONSOLE LOGS ===');
    logs.forEach(l => console.log(l));
    
    await page.screenshot({ path: 'screenshot2.png', fullPage: true });
    console.log('\nScreenshot saved to screenshot2.png');
  } catch (err) {
    console.error(`Error: ${err}`);
    logs.forEach(l => console.log(l));
  } finally {
    await browser.close();
  }
})();
