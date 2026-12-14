/**
 * The one way to put JSON inside an HTML `<script>` element (technical-debt plan, T8-01).
 *
 * Plain `JSON.stringify` is not safe there: employer text such as a job title can contain
 * `</script>`, which ends the element early and lets the rest run as page markup. This helper
 * writes `<`, `>` and `&` as JSON `\uXXXX` escapes (still valid JSON, so `JSON.parse` returns the
 * same value) and does the same for U+2028 and U+2029, which older script parsers treat as line
 * ends. Every `dangerouslySetInnerHTML` that carries JSON must go through this file; ESLint and
 * `lib/__tests__/safeJson.test.ts` enforce it.
 */
export function jsonForScriptTag(value: unknown): string {
  const json = JSON.stringify(value);
  // `JSON.stringify(undefined)` and functions give `undefined`; an empty body is a clear failure.
  if (typeof json !== 'string') return 'null';
  return json
    .replace(/</g, '\\u003c')
    .replace(/>/g, '\\u003e')
    .replace(/&/g, '\\u0026')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029');
}
