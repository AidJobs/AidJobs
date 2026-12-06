import type { RawJob } from '@/lib/site/jobs';
import { INITIAL_JOBS_SCRIPT_ID, jsonForScriptTag } from '@/lib/site/initialJobsSeed';

/** Embeds open jobs once in HTML; the client reads this instead of a giant RSC prop tree. */
export default function InitialJobsScript({ jobs }: { jobs: RawJob[] }) {
  return (
    <script
      id={INITIAL_JOBS_SCRIPT_ID}
      type="application/json"
      dangerouslySetInnerHTML={{ __html: jsonForScriptTag(jobs) }}
    />
  );
}