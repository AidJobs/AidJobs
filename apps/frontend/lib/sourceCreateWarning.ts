/** T2-07 / D-8: soft warning when create/import returns existing org sources. */

export type SourceCreateResponse = {
  status?: string;
  message?: string;
  warning?: string;
  data?: {
    existing_sources?: unknown[];
    [key: string]: unknown;
  };
  error?: string;
};

/** Return a non-empty warning string from a successful create/import payload. */
export function warningFromCreateResponse(
  json: SourceCreateResponse | null | undefined
): string | null {
  const warning = json?.warning;
  if (typeof warning !== 'string') return null;
  const trimmed = warning.trim();
  return trimmed || null;
}
