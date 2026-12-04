/**
 * Split a stored job description into body lines and heading lines
 * so the leaf can bold section subheads consistently for every job.
 */

const SECTION_HEAD =
  /^(?:(?:the\s+)?(?:role|job|position)|about\s+(?:the\s+)?(?:role|job|position|organisation|organization)|responsibilities?|requirements?|qualifications?|how\s+to\s+apply|what\s+you\s+(?:will|'ll)|what\s+we\s+offer|duties|skills|experience|education|benefits|competenc(?:e|ies|y)?|key\s+(?:tasks|accountabilities|responsibilities|information)|overview|summary|background|purpose|objectives?|deliverables|reporting(?:\s+line)?|location(?:\s+of\s+(?:the\s+)?(?:role|job|post))?|duty\s+station|contract(?:\s+(?:type|details|length|duration))?|application(?:\s+(?:process|deadline|closing\s+date))?|apply\s+by(?:\s+date)?|closing\s+date|close\s+date|deadline|equal\s+opportunit(?:y|ies)|diversity|inclusion|safeguarding(?:\s+statements?)?|child\s+safeguarding|safeguarding\s+(?:policy|statement|statements)|we\s+offer|you\s+(?:bring|have|are)|essential(?:\s+(?:information|criteria|requirements?|skills|experience))?|desirable(?:\s+(?:criteria|requirements?|skills))?|nice\s+to\s+have|person\s+specification|job\s+description|important\s+information|package|remuneration|salary(?:\s+(?:and\s+benefits|range))?|equality(?:\s+and\s+diversity)?)(?:\s*:)?$/i;

/** Small words allowed lowercase inside a Title Case label. */
const SMALL = new Set(['a', 'an', 'the', 'and', 'or', 'of', 'for', 'to', 'in', 'on', 'at', 'by', 'with', 'vs']);

export type DescriptionBlock =
  | { kind: 'heading'; text: string }
  | { kind: 'para'; text: string };

/** Short Title Case / sentence-label lines that ATS boards use as subheads. */
function isTitleCaseLabel(t: string): boolean {
  const words = t.split(/\s+/);
  if (words.length < 1 || words.length > 8 || t.length > 70) return false;
  if (/[.!?]"?$/.test(t)) return false;
  let capped = 0;
  for (const w of words) {
    const core = w.replace(/[^A-Za-z]/g, '');
    if (!core) continue;
    if (SMALL.has(core.toLowerCase()) && core === core.toLowerCase()) continue;
    if (/^[A-Z]/.test(core)) {
      capped += 1;
      continue;
    }
    return false;
  }
  return capped >= 1;
}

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
  if (isTitleCaseLabel(t)) return true;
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
