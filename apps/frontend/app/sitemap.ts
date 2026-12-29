import type { MetadataRoute } from 'next';
import { jobPath } from '@/lib/site/jobPath';
import { loadLandingsCatalog } from '@/lib/site/landings';
import { backendOrigin } from '@/lib/site/loadJobs';
import {
  loadSitemapJobCount,
  loadSitemapJobsRange,
  SITEMAP_FEED_TIMEOUT_MS,
  sitemapIdList,
  type LoadSitemapOptions,
} from '@/lib/site/loadSitemapJobs';
import { alertSitemapZeroJobs } from '@/lib/site/sitemapAlert';
import { HOME_PATH, SITE_URL } from '@/lib/site/siteUrl';

export const revalidate = 3600;
/** Feed + landings under Vercel hobby/pro limits. */
export const maxDuration = 60;

function softFailMode(): boolean {
  const building = process.env.NEXT_PHASE === 'phase-production-build';
  return building || process.env.NODE_ENV === 'development';
}

function timeoutMsForEnv(): number {
  return process.env.NEXT_PHASE === 'phase-production-build' ? 40_000 : SITEMAP_FEED_TIMEOUT_MS;
}

function isReadyZero(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error);
  return message.includes('ready with zero');
}

async function fromFeedOrThrow<T>(
  origin: string,
  load: (options: LoadSitemapOptions) => Promise<T>,
  fallback: T,
): Promise<T> {
  try {
    return await load({ origin, timeoutMs: timeoutMsForEnv() });
  } catch (error) {
    if (isReadyZero(error)) {
      await alertSitemapZeroJobs({ origin, reason: 'ready_zero' });
    }
    if (softFailMode()) {
      console.warn(
        `sitemap: open jobs unavailable (${process.env.NEXT_PHASE === 'phase-production-build' ? 'build' : 'dev'}): ${
          error instanceof Error ? error.message : String(error)
        }`,
      );
      return fallback;
    }
    // Production: throw so Next keeps the last good cached sitemap (index + children).
    throw error;
  }
}

export async function generateSitemaps(): Promise<Array<{ id: number }>> {
  const origin = backendOrigin();
  const count = await fromFeedOrThrow(origin, loadSitemapJobCount, 0);
  if (count === 0 && softFailMode()) {
    return [{ id: 0 }];
  }
  if (count === 0) {
    // Defensive: production empty without throw should not publish a job-less index.
    throw new Error('sitemap feed ready with zero open jobs');
  }
  return sitemapIdList(count);
}

export default async function sitemap(props: {
  id: Promise<string>;
}): Promise<MetadataRoute.Sitemap> {
  const idRaw = await props.id;
  const id = Number(idRaw);
  if (!Number.isSafeInteger(id) || id < 0) {
    throw new Error(`invalid sitemap id: ${idRaw}`);
  }

  const origin = backendOrigin();

  if (id === 0) {
    const entries: MetadataRoute.Sitemap = [
      { url: `${SITE_URL}${HOME_PATH}`, changeFrequency: 'hourly', priority: 1 },
      { url: `${SITE_URL}/about`, changeFrequency: 'monthly', priority: 0.5 },
      { url: `${SITE_URL}/privacy`, changeFrequency: 'monthly', priority: 0.4 },
    ];
    try {
      const { items } = await loadLandingsCatalog({
        origin,
        timeoutMs: timeoutMsForEnv(),
      });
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
      if (softFailMode()) {
        console.warn(
          `sitemap: landings unavailable (${process.env.NEXT_PHASE === 'phase-production-build' ? 'build' : 'dev'}): ${
            error instanceof Error ? error.message : String(error)
          }`,
        );
        return entries;
      }
      throw error;
    }
    return entries;
  }

  // Fixed ranges: a child that emptied since the list was made is empty (a ready-zero feed
  // has already thrown), and jobs past this child's end belong to the next child.
  const chunk = await fromFeedOrThrow(origin, (options) => loadSitemapJobsRange(id, options), []);
  return chunk.map((job) => {
    const lastMod = job.last_seen_at ? new Date(job.last_seen_at) : undefined;
    return {
      url: `${SITE_URL}${jobPath(job.title, job.id)}`,
      lastModified: lastMod && !Number.isNaN(lastMod.getTime()) ? lastMod : undefined,
      changeFrequency: 'daily' as const,
      priority: 0.8,
    };
  });
}
