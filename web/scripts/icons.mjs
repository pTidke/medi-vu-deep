/**
 * Rasterise app/icon.svg into the PNG sizes that cannot be SVG.
 *
 *   node scripts/icons.mjs
 *
 * Writes app/apple-icon.png (180×180). Next picks the file up by name and
 * emits the <link rel="apple-touch-icon"> itself. sharp is already installed
 * as a dependency of Next's image pipeline, so nothing new to add.
 *
 * Rerun only when icon.svg changes; the output is committed.
 */
import { readFile } from 'node:fs/promises';
import sharp from 'sharp';

const svg = await readFile(new URL('../app/icon.svg', import.meta.url));

await sharp(svg, { density: 384 })
  .resize(180, 180)
  .png()
  .toFile(new URL('../app/apple-icon.png', import.meta.url).pathname);

console.log('wrote app/apple-icon.png');
