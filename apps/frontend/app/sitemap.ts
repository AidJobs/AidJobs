import type { MetadataRoute } from 'next';
import { jobPath } from '@/lib/site/jobPath';
import { loadLandingsCatalog } from '@/lib/site/landings';
import { backendOrigin, loadOpenJobs, OPEN_JOBS_TIMEOUT_MS } from '@/lib/site/loadJobs';
import { HOME_PATH, SITE_URL } from '@/lib/site/siteUrl';

export const revalidate = 600;

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const entries: MetadataRoute.Sitemap = [
    { url: `${SITE_URL}${HOME_PATH}`, changeFrequency: 'hourly', priority: 1 },
    { url: `${SITE_URL}/about`, changeFrequency: 'monthly', priority: 0.5 },
    { url: `${SITE_URL}/privacy`, changeFrequency: 'monthly', priority: 0.4 },
  ];

  const building = process.env.NEXT_PHASE === 'phase-production-build';
  const origin = backendOrigin();
  const timeoutMs = building ? 40_000 : OPEN_JOBS_TIMEOUT_MS;

  try {
    // From the backend's in-memory index: a sitemap build reads nothing from the database (W-57).
    const jobs = await loadOpenJobs({ origin, timeoutMs, discovery: true });
    for (const job of jobs) {
      const lastMod = job.last_seen_at ? new Date(job.last_seen_at) : undefined;
      entries.push({
        url: `${SITE_URL}${jobPath(job.title, job.id)}`,
        lastModified: lastMod && !Number.isNaN(lastMod.getTime()) ? lastMod : undefined,
        changeFrequency: 'daily',
        priority: 0.8,
      });
    }
  } catch (error) {
    console.warn(`sitemap: open jobs unavailable: ${error instanceof Error ? error.message : String(error)}`);
  }

  try {
    const { items } = await loadLandingsCatalog({ origin, timeoutMs });
    for (const item of items) {
      if (!item.indexable) continue;
      const lastMod = item.last_seen_at ? new Date(item.last_seen_at) : undefined;
      entries.push({
        url: `${SITE_URL}${item.path}`,
        lastModified: lastMod && !Number.isNaN(lastMod.getTime()) ? lastMod : undefined,
        changeFrequency: 'daily',
        priority: 0.7,
      });
    }
  } catch (error) {
    console.warn(`sitemap: landings unavailable: ${error instanceof Error ? error.message : String(error)}`);
  }

  return entries;
}
