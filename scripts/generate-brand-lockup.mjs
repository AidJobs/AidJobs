/**
 * Generates horizontal lockup SVG (Lucide star + Manrope Bold wordmark paths),
 * lockup PNG as 600×600 (lockup centred, transparent), and square OG image.
 * Run from repo root:
 *   node scripts/generate-brand-lockup.mjs
 *
 * Star matches icon-512 / favicon: Lucide outline, sage-7 (#4e8f42), stroke
 * scales with size (no non-scaling-stroke). Star is 30% larger than the old
 * lockup target height. Wordmark is "aidjobs.co".
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import https from 'node:https';
import opentype from 'opentype.js';
import sharp from 'sharp';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const BRAND_DIR = path.join(ROOT, 'apps/frontend/public/brand');
const FONT_URL =
  'https://cdn.jsdelivr.net/fontsource/fonts/manrope@latest/latin-700-normal.ttf';
const FONT_LOCAL = path.join(BRAND_DIR, '_tmp/Manrope-Bold.ttf');

const INK = '#121512';
const SAGE_7 = '#4e8f42';
const SAGE_1 = '#eef5eb';

/** Same Lucide star path as favicon.svg / icon-512.png. */
const LUCIDE_STAR_D =
  'M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z';

/** Lucide default stroke in 24×24 viewBox — scales with transform (matches icon-512). */
const STAR_STROKE = 2;

function downloadFont(url, dest) {
  return new Promise((resolve, reject) => {
    https
      .get(url, (res) => {
        if (res.statusCode !== 200) {
          reject(new Error(`Font download failed: ${res.statusCode}`));
          return;
        }
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', async () => {
          await fs.mkdir(path.dirname(dest), { recursive: true });
          await fs.writeFile(dest, Buffer.concat(chunks));
          resolve();
        });
        res.on('error', reject);
      })
      .on('error', reject);
  });
}

async function loadFont() {
  try {
    await fs.access(FONT_LOCAL);
  } catch {
    console.log('Downloading Manrope Bold…');
    await downloadFont(FONT_URL, FONT_LOCAL);
  }
  const buf = await fs.readFile(FONT_LOCAL);
  return opentype.parse(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength));
}

/** Lucide star path bbox in 24×24 viewBox (stroke ignored). */
const STAR_BBOX = { minX: 2.16, maxX: 21.84, minY: 2.295, maxY: 21.01 };

function buildLockupMarkup(font) {
  // Previous lockup used starTargetH = 30; +30% → 39. Pad view so stroke isn't clipped.
  const starTargetH = 39;
  const strokePad = (STAR_STROKE / 2) * (starTargetH / (STAR_BBOX.maxY - STAR_BBOX.minY));
  const viewH = Math.ceil(starTargetH + strokePad * 2 + 4);
  const gap = 12;
  const padX = 4;

  const starScale = starTargetH / (STAR_BBOX.maxY - STAR_BBOX.minY);
  const starW = (STAR_BBOX.maxX - STAR_BBOX.minX) * starScale;

  const fontSize = 26;
  const text = 'aidjobs.co';
  const probe = font.getPath(text, 0, 0, fontSize);
  const bb = probe.getBoundingBox();
  const textW = bb.x2 - bb.x1;

  const viewW = Math.ceil(padX * 2 + starW + gap + textW + strokePad);
  const centerY = viewH / 2;

  const starTx = padX + strokePad - STAR_BBOX.minX * starScale;
  const starTy =
    centerY - (STAR_BBOX.minY + (STAR_BBOX.maxY - STAR_BBOX.minY) / 2) * starScale;
  const starTransform = `translate(${starTx} ${starTy}) scale(${starScale})`;

  const textX = padX + strokePad + starW + gap - bb.x1;
  const textY = centerY - (bb.y1 + bb.y2) / 2;
  const wordmarkD = font.getPath(text, textX, textY, fontSize).toPathData(2);

  // Stroke scales with the star (same as icon-512) — do not use non-scaling-stroke.
  const starEl = `<g transform="${starTransform}"><path fill="none" stroke="${SAGE_7}" stroke-width="${STAR_STROKE}" stroke-linecap="round" stroke-linejoin="round" d="${LUCIDE_STAR_D}"/></g>`;
  const wordmarkEl = `<path fill="${INK}" d="${wordmarkD}"/>`;

  return { viewW, viewH, starEl, wordmarkEl };
}

function wrapLockupSvg({ viewW, viewH, starEl, wordmarkEl }) {
  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${viewW} ${viewH}" role="img" aria-label="aidjobs.co">
  ${starEl}
  ${wordmarkEl}
</svg>
`;
}

function buildOgSvg(markup) {
  const ogSize = 1200;
  const lockupScale = Math.min((ogSize * 0.72) / markup.viewW, (ogSize * 0.22) / markup.viewH);
  const scaledW = markup.viewW * lockupScale;
  const scaledH = markup.viewH * lockupScale;
  const tx = (ogSize - scaledW) / 2;
  const ty = (ogSize - scaledH) / 2;

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${ogSize}" height="${ogSize}" viewBox="0 0 ${ogSize} ${ogSize}">
  <rect width="${ogSize}" height="${ogSize}" fill="${SAGE_1}"/>
  <g transform="translate(${tx} ${ty}) scale(${lockupScale})">
    ${markup.starEl}
    ${markup.wordmarkEl}
  </g>
</svg>
`;
}

async function main() {
  const font = await loadFont();
  const markup = buildLockupMarkup(font);
  const lockupSvg = wrapLockupSvg(markup);
  const ogSvg = buildOgSvg(markup);

  await fs.mkdir(BRAND_DIR, { recursive: true });
  const lockupSvgPath = path.join(BRAND_DIR, 'aidjobs-lockup.svg');
  await fs.writeFile(lockupSvgPath, lockupSvg, 'utf8');

  // 600×600 square: horizontal lockup centred on transparent canvas.
  const pngSize = 600;
  const pad = 0.08;
  const fitW = pngSize * (1 - pad * 2);
  const fitH = pngSize * (1 - pad * 2);
  const lockupScale = Math.min(fitW / markup.viewW, fitH / markup.viewH);
  const scaledW = markup.viewW * lockupScale;
  const scaledH = markup.viewH * lockupScale;
  const squareSvg = `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${pngSize}" height="${pngSize}" viewBox="0 0 ${pngSize} ${pngSize}">
  <g transform="translate(${(pngSize - scaledW) / 2} ${(pngSize - scaledH) / 2}) scale(${lockupScale})">
    ${markup.starEl}
    ${markup.wordmarkEl}
  </g>
</svg>
`;
  const lockupPngPath = path.join(BRAND_DIR, 'aidjobs-lockup.png');
  await sharp(Buffer.from(squareSvg)).png().toFile(lockupPngPath);

  const ogPngPath = path.join(BRAND_DIR, 'og-image.png');
  await sharp(Buffer.from(ogSvg)).png().toFile(ogPngPath);

  console.log('Wrote', lockupSvgPath, `(viewBox ${markup.viewW}×${markup.viewH})`);
  console.log('Wrote', lockupPngPath, `(${pngSize}×${pngSize})`);
  console.log('Wrote', ogPngPath, '(1200×1200)');
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
