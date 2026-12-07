import InitialJobsClosingSoon from '@/components/site/InitialJobsClosingSoon';
import InitialJobsScript from '@/components/site/InitialJobsScript';
import InitialJobsSeoList from '@/components/site/InitialJobsSeoList';
import PublicSite from '@/components/site/PublicSite';
import { isOpen, normaliseJobs, utcDay, type RawJob } from '@/lib/site/jobs';
import { backendOrigin, loadOpenJobs, OPEN_JOBS_TIMEOUT_MS } from '@/lib/site/loadJobs';

/** Rebuilt in the background at most every 10 minutes; a failed rebuild keeps the last good page. */
export const revalidate = 600;
/** The free backend can take about a minute to wake. */
export const maxDuration = 60;

export default async function SitePage() {
  const building = process.env.NEXT_PHASE === 'phase-production-build';
  let jobs: RawJob[] | null = null;
  try {
    jobs = await loadOpenJobs({ origin: backendOrigin(), timeoutMs: building ? 40_000 : OPEN_JOBS_TIMEOUT_MS });
  } catch (error) {
    // Throwing during a background rebuild keeps the cached page. During a deploy there is no page to keep,
    // so the deploy ships the frame and the browser loads the jobs.
    if (!building) throw error;
    console.warn(`Building / without jobs: ${error instanceof Error ? error.message : String(error)}`);
  }
  // eslint-disable-next-line react-hooks/purity -- server render once per ISR rebuild
  const serverToday = utcDay(Date.now());
  const openCount =
    jobs !== null ? normaliseJobs(jobs, serverToday, utcDay).filter(isOpen).length : null;
  return (
    <>
      <PublicSite
        hasInitialJobs={jobs !== null}
        openCount={openCount}
        serverToday={serverToday}
        seoJobList={jobs !== null ? <InitialJobsSeoList jobs={jobs} serverToday={serverToday} /> : null}
        closingFallback={
          jobs !== null ? <InitialJobsClosingSoon jobs={jobs} serverToday={serverToday} /> : null
        }
      />
      {jobs !== null && <InitialJobsScript jobs={jobs} />}
    </>
  );
}