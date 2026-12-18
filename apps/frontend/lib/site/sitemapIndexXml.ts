/**
 * Build a sitemap index XML body listing child `/sitemap/{id}.xml` URLs.
 * Next.js `generateSitemaps` serves children only; it does not emit `/sitemap.xml`.
 */
export function sitemapIndexXml(
  ids: Array<{ id: number | string }>,
  baseUrl: string,
): string {
  const origin = baseUrl.replace(/\/+$/, '');
  const items = ids
    .map(
      ({ id }) =>
        `  <sitemap>\n    <loc>${origin}/sitemap/${id}.xml</loc>\n  </sitemap>`,
    )
    .join('\n');
  return (
    `<?xml version="1.0" encoding="UTF-8"?>\n` +
    `<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n` +
    `${items}\n` +
    `</sitemapindex>\n`
  );
}
