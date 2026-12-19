import InitialJobsClosingSoon from '@/components/site/InitialJobsClosingSoon';
import InitialJobsScript from '@/components/site/InitialJobsScript';
import InitialJobsSeoList from '@/components/site/InitialJobsSeoList';
import PublicSite from '@/components/site/PublicSite';
import { utcDay } from '@/lib/site/jobs';
import { backendOrigin, OPEN_JOBS_TIMEOUT_MS } from '@/lib/site/loadJobs';
import {
  DISCOVERY_PAGE_SIZE,
  searchDiscoveryPage,
  type DiscoveryPageResult,
} from '@/lib/site/discoverySearch';
import { slimSeedFacetsForEmbed, type InitialJobsSeed } from '@/lib/site/initialJobsSeed';
import { omitCachedLastSeenAt } from '@/lib/site/omitCachedLastSeen';

/** Rebuilt in the background at most every 6 hours; a failed rebuild keeps the last good page. */
export const revalidate = 21600;
/** The free backend can take about a minute to wake. */
export const maxDuration = 60;

/**
 * UX-11 PR 3: ISR seed is the first unfiltered discovery page (≤100 cards), not the full dump.
 * SEO list = that same first page (landings already cap at 100); PublicSite shows the island
 * until interactive load is ready (SSR/no-JS HTML keeps ~100 /jobs/… links; unmount after
 * ready for TBT). First ~25 JobRows paint first; the rest after idle/scroll.
 * Closing-soon panel uses a separate soon-deadline page fetch when available.
 */
export default async function SitePage() {
  const building = process.env.NEXT_PHASE === 'phase-production-build';
  const timeoutMs = building ? 40_000 : OPEN_JOBS_TIMEOUT_MS;
  const origin = backendOrigin();

  let seed: InitialJobsSeed | null = null;
  let closingJobs: DiscoveryPageResult['items'] | null = null;
  try {
    const [home, closing] = await Promise.all([
      searchDiscoveryPage({
        origin,
        timeoutMs,
        page: 1,
        size: DISCOVERY_PAGE_SIZE,
        filters: {
          discovery: true,
          sort: 'recommended',
          facets: true,
          includeOpenCount: true,
        },
      }),
      searchDiscoveryPage({
        origin,
        timeoutMs,
        page: 1,
        size: DISCOVERY_PAGE_SIZE,
        filters: {
          discovery: true,
          sort: 'closing',
          deadlines: ['soon'],
          facets: false,
        },
      }).catch(() => null),
    ]);
    seed = {
      jobs: home.items.map(omitCachedLastSeenAt),
      total: home.total,
      open_count: home.open_count ?? home.total,
      facets: slimSeedFacetsForEmbed(home.facets),
    };
    closingJobs = closing?.items.map(omitCachedLastSeenAt) ?? null;
  } catch (error) {
    // Production: throw so a failed ISR rebuild keeps the last good cached page.
    // Build and `next dev`: ship the frame; the browser loads jobs (or shows the failed state).
    const softFail = building || process.env.NODE_ENV === 'development';
    if (!softFail) throw error;
    console.warn(
      `${building ? 'Building' : 'Dev'} / without jobs: ${error instanceof Error ? error.message : String(error)}`,
    );
  }
  // eslint-disable-next-line react-hooks/purity -- server render once per ISR rebuild
  const serverToday = utcDay(Date.now());
  const openCount = seed?.open_count ?? null;
  return (
    <>
      <PublicSite
        hasInitialJobs={seed !== null}
        openCount={openCount}
        serverToday={serverToday}
        seoJobList={seed !== null ? <InitialJobsSeoList jobs={seed.jobs} serverToday={serverToday} /> : null}
        closingFallback={
          closingJobs !== null ? (
            <InitialJobsClosingSoon jobs={closingJobs} serverToday={serverToday} />
          ) : seed !== null ? (
            <InitialJobsClosingSoon jobs={seed.jobs} serverToday={serverToday} />
          ) : null
        }
      />
      {seed !== null && <InitialJobsScript seed={seed} />}
    </>
  );
}
