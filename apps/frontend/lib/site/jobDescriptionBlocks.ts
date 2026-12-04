/**
 * Split a stored job description into body lines and heading lines
 * so the leaf can bold section subheads consistently for every job.
 */

const SECTION_HEAD =
  /^(responsibilities?|requirements?|qualifications?|about\s+(the\s+)?(role|job|position|organisation|organization)|how\s+to\s+apply|what\s+you\s+(will|'ll)|duties|skills|experience|education|benefits|competenc(?:e|ies|y)?|key\s+(tasks|accountabilities|responsibilities)|overview|summary|background|purpose|objectives?|deliverables|reporting|location|contract|application|equal\s+opportunit(?:y|ies)|diversity|safeguarding|child\s+safeguarding|we\s+offer|you\s+(bring|have|are)|essential|desirable|nice\s+to\s+have)(?:\s*:)?$/i;

export type DescriptionBlock =
  | { kind: 'heading'; text: string }
  | { kind: 'para'; text: string };

/** True when a single line should render as a bold subheading. */
export function isDescriptionHeading(line: string): boolean {
  const t = line.replace(/\s+/g, ' ').trim();
  if (!t || t.length > 90) return false;
  // Full sentences are body, not heads.
  if (/[.!?]"?$/.test(t) && t.length > 48) return false;
  if (t.endsWith(':')) return true;
  if (SECTION_HEAD.test(t)) return true;
  // Short ALL-CAPS labels (common in ATS pastes).
  const letters = t.replace(/[^A-Za-z]/g, '');
  if (
    letters.length >= 3 &&
    letters.length <= 60 &&
    letters === letters.toUpperCase() &&
    t.split(/\s+/).length <= 10
  ) {
    return true;
  }
  return false;
}

/** Split description text into heading / paragraph blocks for the leaf. */
export function descriptionBlocks(raw: string): DescriptionBlock[] {
  const text = raw.replace(/\r\n/g, '\n').trim();
  if (!text) return [];

  const lines = text.split('\n');
  const out: DescriptionBlock[] = [];
  let para: string[] = [];

  const flushPara = () => {
    const joined = para.join('\n').replace(/\s+$/g, '').replace(/^\s+/g, '');
    para = [];
    if (!joined.trim()) return;
    out.push({ kind: 'para', text: joined });
  };

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) {
      flushPara();
      continue;
    }
    if (isDescriptionHeading(trimmed)) {
      flushPara();
      out.push({ kind: 'heading', text: trimmed.replace(/:$/, '') });
      continue;
    }
    para.push(line);
  }
  flushPara();
  return out;
}
