import { generateSitemaps } from '@/app/sitemap';
import { sitemapIndexXml } from '@/lib/site/sitemapIndexXml';
import { SITE_URL } from '@/lib/site/siteUrl';

export const revalidate = 3600;
/** Same budget as `app/sitemap.ts` (feed + landings). */
export const maxDuration = 60;

/**
 * Sitemap index for `/sitemap.xml` (via next.config rewrite).
 * Next `generateSitemaps` only emits `/sitemap/[id].xml` children — not the index.
 */
export async function GET(): Promise<Response> {
  const ids = await generateSitemaps();
  return new Response(sitemapIndexXml(ids, SITE_URL), {
    headers: {
      'Content-Type': 'application/xml; charset=utf-8',
      'Cache-Control': 'public, s-maxage=3600, stale-while-revalidate=86400',
    },
  });
}
