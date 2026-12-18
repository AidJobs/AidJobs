/**
 * Build docs/architecture/ledger-w-index.md from W-IDs found under docs/architecture.
 * Prefer archive file hits for historical essays; note active-ledger cites.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const archRoot = path.join(root, 'docs', 'architecture');
const outPath = path.join(archRoot, 'ledger-w-index.md');

const W_RE = /\bW-(\d+)\b/g;

/** @param {string} dir */
function walk(dir) {
  /** @type {string[]} */
  const files = [];
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, ent.name);
    if (ent.isDirectory()) {
      if (ent.name === 'node_modules') continue;
      files.push(...walk(p));
    } else if (ent.name.endsWith('.md')) {
      files.push(p);
    }
  }
  return files;
}

/** @type {Map<string, {file: string, status: string}>} */
const first = new Map();

const files = walk(archRoot).sort((a, b) => {
  // Prefer ledger-archive for the canonical essay location.
  const aArch = a.includes(`${path.sep}ledger-archive${path.sep}`) ? 0 : 1;
  const bArch = b.includes(`${path.sep}ledger-archive${path.sep}`) ? 0 : 1;
  if (aArch !== bArch) return aArch - bArch;
  return a.localeCompare(b);
});

for (const file of files) {
  if (file.endsWith('ledger-w-index.md')) continue;
  const text = fs.readFileSync(file, 'utf8');
  const rel = path.relative(archRoot, file).split(path.sep).join('/');
  let m;
  W_RE.lastIndex = 0;
  while ((m = W_RE.exec(text))) {
    const id = `W-${m[1]}`;
    if (first.has(id)) continue;
    const inArchive = rel.startsWith('ledger-archive/');
    first.set(id, {
      file: rel,
      status: inArchive ? 'archived' : 'active-cite',
    });
  }
}

const ids = [...first.keys()].sort((a, b) => Number(a.slice(2)) - Number(b.slice(2)));

const lines = [
  '# Ledger W-index',
  '',
  'Machine-friendly map of `W-nn` → file. Built for T7-01b so every W cited in the active ledger, AGENTS, or current-state still resolves after the archive split.',
  '',
  'Regenerate: `node scripts/build_ledger_w_index.mjs`',
  '',
  '| W-ID | Status | File |',
  '| --- | --- | --- |',
];

for (const id of ids) {
  const row = first.get(id);
  lines.push(`| ${id} | ${row.status} | \`${row.file}\` |`);
}

lines.push('');
fs.writeFileSync(outPath, lines.join('\n'), 'utf8');
console.log(`wrote ${outPath} (${ids.length} W-IDs)`);
