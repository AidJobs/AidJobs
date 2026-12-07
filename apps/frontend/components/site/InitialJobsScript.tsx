import type { RawJob } from '@/lib/site/jobs';
import { INITIAL_JOBS_SCRIPT_ID, INITIAL_JOBS_WINDOW_KEY, jsonForScriptTag } from '@/lib/site/initialJobsSeed';

/** Embeds open jobs once in HTML; the client reads this instead of a giant RSC prop tree. */
export default function InitialJobsScript({ jobs }: { jobs: RawJob[] }) {
  const json = jsonForScriptTag(jobs);
  const bootstrap = `try{window.${INITIAL_JOBS_WINDOW_KEY}=JSON.parse(document.getElementById(${JSON.stringify(INITIAL_JOBS_SCRIPT_ID)}).textContent)}catch(e){}`;
  return (
    <>
      <script
        id={INITIAL_JOBS_SCRIPT_ID}
        type="application/json"
        dangerouslySetInnerHTML={{ __html: json }}
      />
      <script dangerouslySetInnerHTML={{ __html: bootstrap }} />
    </>
  );
}