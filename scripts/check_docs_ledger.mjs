/**
 * T7-01b docs checker (plan §3.3):
 * 1. Every W-\d+ in active progress-ledger / AGENTS / current-state appears in ledger-w-index.md
 * 2. current-state.md has required headings: Production, Search, Database, Tip
 * 3. Active progress-ledger.md ≤ 100 KB hard fail; warn at 80 KB
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const HARD_MAX = 100 * 1024;
const SOFT_MAX = 80 * 1024;

const W_RE = /\bW-(\d+)\b/g;

function read(rel) {
  return fs.readFileSync(path.join(root, rel), 'utf8');
}

function wIds(text) {
  const set = new Set();
  let m;
  W_RE.lastIndex = 0;
  while ((m = W_RE.exec(text))) set.add(`W-${m[1]}`);
  return set;
}

/** @type {string[]} */
const errors = [];
/** @type {string[]} */
const warnings = [];

const ledgerRel = 'docs/architecture/progress-ledger.md';
const ledgerPath = path.join(root, ledgerRel);
const ledgerSize = fs.statSync(ledgerPath).size;
if (ledgerSize > HARD_MAX) {
  errors.push(`${ledgerRel} is ${ledgerSize} bytes (hard max ${HARD_MAX})`);
} else if (ledgerSize > SOFT_MAX) {
  warnings.push(`${ledgerRel} is ${ledgerSize} bytes (soft warn ${SOFT_MAX}; hard max ${HARD_MAX})`);
}

const currentState = read('docs/architecture/current-state.md');
for (const heading of ['## Tip', '## Production', '## Database', '## Search']) {
  if (!currentState.includes(heading)) {
    errors.push(`docs/architecture/current-state.md missing required heading ${heading}`);
  }
}

const indexText = read('docs/architecture/ledger-w-index.md');
const indexed = wIds(indexText);

const citeFiles = [
  'docs/architecture/progress-ledger.md',
  'AGENTS.md',
  'docs/architecture/current-state.md',
];
/** @type {Set<string>} */
const cited = new Set();
for (const rel of citeFiles) {
  for (const id of wIds(read(rel))) cited.add(id);
}

const missing = [...cited].filter((id) => !indexed.has(id)).sort((a, b) => Number(a.slice(2)) - Number(b.slice(2)));
if (missing.length) {
  errors.push(`W-IDs cited but missing from ledger-w-index.md: ${missing.join(', ')}`);
}

for (const w of warnings) console.warn(`warn: ${w}`);
if (errors.length) {
  for (const e of errors) console.error(`error: ${e}`);
  process.exit(1);
}

console.log(
  `docs ledger check ok (active ledger ${ledgerSize} bytes; ${cited.size} W cites; ${indexed.size} indexed)`,
);
