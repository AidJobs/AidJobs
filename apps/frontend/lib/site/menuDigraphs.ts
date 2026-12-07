/** Collapsed side-menu digraphs (see docs/architecture/side-menu-digraph-plan.md). */
export const MENU_DIGRAPHS = {
  allOpenJobs: 'AJ',
  saved: 'SV',
  contract: 'CT',
  level: 'LV',
  openTo: 'OT',
  workStyle: 'WS',
  advertLanguage: 'LG',
} as const;

export type MenuDigraph = (typeof MENU_DIGRAPHS)[keyof typeof MENU_DIGRAPHS];

/** Advert-language option marks (option rows; section rail stays LG). */
export const LANGUAGE_MARKS: Record<string, string> = {
  English: 'En',
  French: 'Fr',
  Spanish: 'Es',
  Portuguese: 'Pt',
  Arabic: 'Ar',
  Swahili: 'Sw',
  Amharic: 'Am',
  German: 'De',
};

export function languageMark(name: string): string | null {
  return LANGUAGE_MARKS[name] ?? null;
}
