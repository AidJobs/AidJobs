/**
 * Panel Overview: decision blurb for whether to open the job leaf.
 * Not a truncated JD prefix — salary (when known) + a purpose line after
 * skipping organisation boilerplate. Never meant to restate chips already shown.
 */

const PURPOSE_MAX = 280;

const BOILERPLATE_START =
  /^(about\s+us|who\s+we\s+are|our\s+(?:mission|vision|story|organisation|organization|values)|we\s+are\s+(?:an?|the)\b|founded\s+in\b)/i;

const PURPOSE_SIGNAL =
  /\b(you\s+will|the\s+role|this\s+(?:role|position|job)|responsibilit|duties|key\s+tasks|what\s+you(?:'ll| will)|purpose\s+of|objective|accountabilit)/i;

export type DecisionBlurbJob = {
  title: string;
  org: string;
  location?: string | null;
  is_remote?: boolean | null;
  description?: string | null;
  salary_range_text?: string | null;
};

function collapseWs(s: string): string {
  return s.replace(/\s+/g, ' ').trim();
}

function orgNamePrefix(org: string): RegExp {
  const escaped = org.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+');
  return new RegExp(`^${escaped}\\b`, 'i');
}

/** True when a paragraph is org marketing / about-us, not role purpose. */
export function isOrgBoilerplate(paragraph: string, org: string): boolean {
  const p = collapseWs(paragraph);
  if (!p || p.length < 40) return true;
  if (BOILERPLATE_START.test(p)) return true;
  if (org.trim() && orgNamePrefix(org).test(p)) {
    // Org-name openers that only pitch the employer, not the vacancy.
    if (
      /\b(is\s+an?\s+|are\s+an?\s+|works?\s+to\s+|committed\s+to\s+|strives?\s+to\s+|mission\s+is\b|international\s+(?:non[- ]?profit|ngo|organisation|organization))\b/i.test(
        p,
      )
    ) {
      return true;
    }
  }
  return false;
}

function cutSentenceAware(text: string, maxChars: number): string {
  const raw = collapseWs(text);
  if (raw.length <= maxChars) return raw;
  const slice = raw.slice(0, maxChars);
  const lastStop = Math.max(slice.lastIndexOf('. '), slice.lastIndexOf('? '), slice.lastIndexOf('! '));
  if (lastStop >= Math.min(24, Math.floor(maxChars * 0.25))) {
    return slice.slice(0, lastStop + 1).trim();
  }
  const lastSpace = slice.lastIndexOf(' ');
  const cut = lastSpace > 40 ? slice.slice(0, lastSpace) : slice;
  return `${cut.trim()}…`;
}

/** First substantive purpose paragraph from a stored description. */
export function purposeFromDescription(description: string | null | undefined, org: string): string | null {
  const raw = (description ?? '').trim();
  if (!raw) return null;

  const paragraphs = raw
    .split(/\n{2,}|\r\n{2,}/)
    .map((p) => collapseWs(p))
    .filter(Boolean);

  const candidates = paragraphs.length > 0 ? paragraphs : [collapseWs(raw)];
  const nonBoiler = candidates.filter((p) => !isOrgBoilerplate(p, org));
  const pool = nonBoiler.length > 0 ? nonBoiler : candidates;

  const scored =
    pool.find((p) => PURPOSE_SIGNAL.test(p)) ??
    pool.find((p) => p.length >= 60) ??
    pool[0];

  if (!scored) return null;
  // Drop a leading org-name clause if the rest is still useful.
  let text = scored;
  if (org.trim() && orgNamePrefix(org).test(text)) {
    const after = text.replace(orgNamePrefix(org), '').replace(/^[\s,.:;—–-]+/, '');
    if (after.length >= 40 && !isOrgBoilerplate(after, org)) text = after;
  }
  return cutSentenceAware(text, PURPOSE_MAX);
}

/**
 * Build overview lines for the panel. Salary first when present, then purpose.
 * Does not echo title/org/place (those sit above the overview).
 */
export function roleDecisionBlurb(
  job: DecisionBlurbJob,
  fallback: string,
): string {
  const lines: string[] = [];
  const salary = collapseWs(job.salary_range_text ?? '');
  if (salary) lines.push(salary);

  const purpose = purposeFromDescription(job.description, job.org);
  if (purpose) lines.push(purpose);

  if (lines.length === 0) {
    return collapseWs(fallback) || 'See the full vacancy on AidJobs for details.';
  }
  return lines.join('\n\n');
}
