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
