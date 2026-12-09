/** Client-safe landing path helpers (no Node crypto). Matches backend landings.py. */

import { slugifyJobTitle } from './jobPath';

export const LANDING_KINDS = ['org', 'country', 'hub', 'sector', 'function', 'role', 'state'] as const;
export type LandingKind = (typeof LANDING_KINDS)[number];

export const HUBS: ReadonlyArray<{ slug: string; label: string }> = [
  { slug: 'un', label: 'UN' },
  { slug: 'ngo', label: 'NGO' },
  { slug: 'nonprofit', label: 'Nonprofit' },
  { slug: 'charity', label: 'Charity' },
  { slug: 'foundation', label: 'Foundation' },
  { slug: 'remote-nonprofit', label: 'Remote nonprofit' },
  { slug: 'humanitarian', label: 'Humanitarian' },
  { slug: 'international-development', label: 'International development' },
];

export function isLandingKind(value: string): value is LandingKind {
  return (LANDING_KINDS as readonly string[]).includes(value);
}

export function slugifyLabel(label: string): string {
  return slugifyJobTitle(label);
}

export function countryLandingSlug(iso: string): string {
  return iso.trim().toLowerCase();
}

/** Minimal SHA-1 hex (UTF-8) for org slug collision suffixes — matches hashlib.sha1. */
export function sha1Hex(message: string): string {
  const bytes = utf8Bytes(message);
  const words = bytesToWords(bytes);
  const bitLen = bytes.length * 8;
  words[bitLen >> 5] |= 0x80 << (24 - (bitLen % 32));
  words[(((bitLen + 64) >>> 9) << 4) + 15] = bitLen;

  let h0 = 0x67452301;
  let h1 = 0xefcdab89;
  let h2 = 0x98badcfe;
  let h3 = 0x10325476;
  let h4 = 0xc3d2e1f0;

  const w = new Array<number>(80);
  for (let i = 0; i < words.length; i += 16) {
    for (let t = 0; t < 16; t++) w[t] = words[i + t] | 0;
    for (let t = 16; t < 80; t++) {
      w[t] = rotl(w[t - 3] ^ w[t - 8] ^ w[t - 14] ^ w[t - 16], 1);
    }
    let a = h0;
    let b = h1;
    let c = h2;
    let d = h3;
    let e = h4;
    for (let t = 0; t < 80; t++) {
      const { f, k } = sha1Round(t, b, c, d);
      const temp = (rotl(a, 5) + f + e + k + w[t]) | 0;
      e = d;
      d = c;
      c = rotl(b, 30);
      b = a;
      a = temp;
    }
    h0 = (h0 + a) | 0;
    h1 = (h1 + b) | 0;
    h2 = (h2 + c) | 0;
    h3 = (h3 + d) | 0;
    h4 = (h4 + e) | 0;
  }
  return [h0, h1, h2, h3, h4].map(toHex8).join('');
}

function sha1Round(t: number, b: number, c: number, d: number): { f: number; k: number } {
  if (t < 20) return { f: (b & c) | (~b & d), k: 0x5a827999 };
  if (t < 40) return { f: b ^ c ^ d, k: 0x6ed9eba1 };
  if (t < 60) return { f: (b & c) | (b & d) | (c & d), k: 0x8f1bbcdc };
  return { f: b ^ c ^ d, k: 0xca62c1d6 };
}

function rotl(n: number, s: number): number {
  return (n << s) | (n >>> (32 - s));
}

function toHex8(n: number): string {
  return (n >>> 0).toString(16).padStart(8, '0');
}

function utf8Bytes(text: string): number[] {
  const out: number[] = [];
  for (let i = 0; i < text.length; i++) {
    let c = text.charCodeAt(i);
    if (c < 0x80) out.push(c);
    else if (c < 0x800) {
      out.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f));
    } else if (c >= 0xd800 && c <= 0xdbff && i + 1 < text.length) {
      const c2 = text.charCodeAt(++i);
      const cp = 0x10000 + ((c & 0x3ff) << 10) + (c2 & 0x3ff);
      out.push(0xf0 | (cp >> 18), 0x80 | ((cp >> 12) & 0x3f), 0x80 | ((cp >> 6) & 0x3f), 0x80 | (cp & 0x3f));
    } else {
      out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
    }
  }
  return out;
}

function bytesToWords(bytes: number[]): number[] {
  const words: number[] = [];
  for (let i = 0; i < bytes.length; i++) {
    words[i >> 2] |= bytes[i] << (24 - (i % 4) * 8);
  }
  return words;
}

/** Match backend `assign_org_slugs`. */
export function assignOrgSlugs(orgNames: Iterable<string>): Map<string, string> {
  const names = [...new Set([...orgNames].map((n) => n.trim()).filter(Boolean))].sort();
  const baseOwners = new Map<string, string[]>();
  for (const name of names) {
    const base = slugifyJobTitle(name);
    const group = baseOwners.get(base) ?? [];
    group.push(name);
    baseOwners.set(base, group);
  }
  const out = new Map<string, string>();
  for (const [base, group] of baseOwners) {
    if (group.length === 1) {
      out.set(group[0], base);
      continue;
    }
    for (const name of group) {
      out.set(name, `${base}-${sha1Hex(name).slice(0, 6)}`);
    }
  }
  return out;
}

export function pathFor(kind: LandingKind, slug: string): string {
  if (kind === 'hub') return `/hubs/${slug}`;
  return `/${kind}/${slug}`;
}

/** Display name for a US state postal slug (parity with backend US_STATE_LABELS). */
export const US_STATE_LABELS: Record<string, string> = {
  al: 'Alabama',
  ak: 'Alaska',
  az: 'Arizona',
  ar: 'Arkansas',
  ca: 'California',
  co: 'Colorado',
  ct: 'Connecticut',
  dc: 'District of Columbia',
  de: 'Delaware',
  fl: 'Florida',
  ga: 'Georgia',
  hi: 'Hawaii',
  id: 'Idaho',
  il: 'Illinois',
  in: 'Indiana',
  ia: 'Iowa',
  ks: 'Kansas',
  ky: 'Kentucky',
  la: 'Louisiana',
  me: 'Maine',
  md: 'Maryland',
  ma: 'Massachusetts',
  mi: 'Michigan',
  mn: 'Minnesota',
  ms: 'Mississippi',
  mo: 'Missouri',
  mt: 'Montana',
  ne: 'Nebraska',
  nv: 'Nevada',
  nh: 'New Hampshire',
  nj: 'New Jersey',
  nm: 'New Mexico',
  ny: 'New York',
  nc: 'North Carolina',
  nd: 'North Dakota',
  oh: 'Ohio',
  ok: 'Oklahoma',
  or: 'Oregon',
  pa: 'Pennsylvania',
  ri: 'Rhode Island',
  sc: 'South Carolina',
  sd: 'South Dakota',
  tn: 'Tennessee',
  tx: 'Texas',
  ut: 'Utah',
  vt: 'Vermont',
  va: 'Virginia',
  wa: 'Washington',
  wv: 'West Virginia',
  wi: 'Wisconsin',
  wy: 'Wyoming',
};

export function orgLandingPath(orgName: string, allOrgNames: Iterable<string>): string {
  const slugs = assignOrgSlugs(allOrgNames);
  const slug = slugs.get(orgName.trim());
  if (!slug) return pathFor('org', slugifyJobTitle(orgName));
  return pathFor('org', slug);
}
