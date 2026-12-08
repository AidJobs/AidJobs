import type { InitialJobsSeed } from '@/lib/site/initialJobsSeed';
import { INITIAL_JOBS_SCRIPT_ID, INITIAL_JOBS_WINDOW_KEY, jsonForScriptTag } from '@/lib/site/initialJobsSeed';

/** Embeds the first discovery page (+ facets / open count) once in HTML. */
export default function InitialJobsScript({ seed }: { seed: InitialJobsSeed }) {
  const json = jsonForScriptTag(seed);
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
