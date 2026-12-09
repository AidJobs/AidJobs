/**
 * Composer / discovery free-text match — word-boundary + light spelling fold.
 * Keep in lockstep with apps/backend/app/text_match.py (same vectors in tests).
 */

/** Spelling pairs → canonical form (both sides fold here). */
const SPELLING_CANON: Record<string, string> = {
  programme: 'program',
  programmes: 'program',
  organization: 'organisation',
  organizations: 'organisation',
  // US spelling already maps via organisation key below after fold of -ize
  organize: 'organise',
};

const WORD_RE = /[0-9A-Za-z\u00C0-\u024F]+(?:['’][0-9A-Za-z\u00C0-\u024F]+)*/g;

export function foldToken(raw: string): string {
  let t = raw.trim().toLowerCase();
  if (!t) return t;
  t = t.replace(/’/g, "'");
  if (SPELLING_CANON[t]) return SPELLING_CANON[t];
  // Only the organisation/organization pair — never every *zation (civilization).
  if (t === 'organization' || t === 'organizations') return 'organisation';
  return t;
}

/** Strip one trailing s / ing when stem length ≥ 4 (Partnerships → partnership; Monitoring → monitor). */
export function lightStem(token: string): string {
  const t = foldToken(token);
  if (t.length >= 6 && t.endsWith('ing')) {
    return t.slice(0, -3);
  }
  if (t.length >= 5 && t.endsWith('s') && !t.endsWith('ss')) {
    return t.slice(0, -1);
  }
  return t;
}

function tokenVariants(token: string): Set<string> {
  const folded = foldToken(token);
  const stemmed = lightStem(folded);
  const out = new Set<string>([folded, stemmed]);
  if (!folded.endsWith('s') && folded.length >= 4) out.add(`${folded}s`);
  return out;
}

/** Punctuation-only / connector glyphs between words — ignore in queries (Climate & Resilience). */
function isIgnorableQueryToken(raw: string): boolean {
  return !/[0-9A-Za-z\u00C0-\u024F]/.test(raw);
}

/** True if every whitespace-separated query token matches as a whole word (with light fold). */
export function matchesTextQuery(haystack: string, query: string): boolean {
  const q = (query || '').trim().toLowerCase();
  if (!q) return true;
  const hay = (haystack || '').toLowerCase().replace(/’/g, "'");
  const hayTokens: string[] = [];
  for (const m of hay.matchAll(WORD_RE)) {
    hayTokens.push(m[0]);
  }
  const hayFolded = new Set<string>();
  for (const w of hayTokens) {
    const f = foldToken(w);
    hayFolded.add(f);
    hayFolded.add(lightStem(f));
  }
  for (const raw of q.split(/\s+/)) {
    if (!raw || isIgnorableQueryToken(raw)) continue;
    const variants = tokenVariants(raw);
    let ok = false;
    for (const v of variants) {
      if (hayFolded.has(v) || hayFolded.has(lightStem(v))) {
        ok = true;
        break;
      }
    }
    // Hyphenated query token: also require contiguous match in raw hay with boundaries
    if (!ok && raw.includes('-')) {
      const escaped = raw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      if (new RegExp(`(?:^|[^0-9a-z\\u00c0-\\u024f])${escaped}(?=$|[^0-9a-z\\u00c0-\\u024f])`, 'i').test(hay)) {
        ok = true;
      }
    }
    if (!ok) return false;
  }
  return true;
}
