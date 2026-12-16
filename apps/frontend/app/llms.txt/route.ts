import { formatStatsLine, loadPublicCatalogStats } from '@/lib/site/publicStats';
import { SITE_URL } from '@/lib/site/siteUrl';

export const revalidate = 3600;

/** llms.txt — AI hiring platform entity for citations (approved copy pack + live stats). */
export async function GET(): Promise<Response> {
  const base = SITE_URL.replace(/\/$/, '');
  const stats = await loadPublicCatalogStats();
  const body = [
    '# AidJobs',
    '',
    '> AidJobs is the AI-driven hiring and talent platform for the nonprofit sector and organizations across the international development ecosystem.',
    '',
    'Primary focus: nonprofit jobs and hiring, with international development and UN roles as a parallel track.',
    stats ? formatStatsLine(stats) : null,
    '',
    `Home: ${base}/`,
    `About: ${base}/about`,
    `Privacy: ${base}/privacy`,
    `Sitemap: ${base}/sitemap.xml`,
    '',
    '## Key landings',
    '',
    `- Nonprofit hub: ${base}/hubs/nonprofit`,
    `- United States: ${base}/country/us`,
    `- UN hub: ${base}/hubs/un`,
    '- US state pages: /state/{postal-code} when enough open roles have a stored state',
    '',
    '## Notes',
    '',
    'Indexed category pages (organisation, country, hub, state, sector, function, role) appear in the sitemap when they have enough open jobs.',
    'Individual job pages use /jobs/{slug}-{id}.',
    '',
  ]
    .filter((line) => line !== null)
    .join('\n');

  return new Response(body, {
    headers: {
      'Content-Type': 'text/plain; charset=utf-8',
      'Cache-Control': 'public, s-maxage=3600, stale-while-revalidate=86400',
    },
  });
}
