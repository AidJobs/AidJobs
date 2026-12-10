# Free-tier memory efficiency — plan

**Status:** Plan approved 10 December 2026 — built; independent review approved after generation guard, scheduler wait, and pending-pass retry
**Branch:** `fix/free-tier-memory-efficiency` from `origin/main`  
**Out of scope:** Render plan change; second worker; storing facts on jobs; changing search match rules; production crawl on demand.

## 1. Problem

Render Free (`aidjobs-backend`, 512 MB) OOMed three times on 10 December 2026. After each successful crawl, title-facts, landings, and the search index rebuilt in parallel; landings and search each loaded the open catalogue; title-facts held every open description at once; the scheduler started before startup caches filled; up to three crawls ran together.

## 2. Goal

Cut peak RAM and duplicate rebuild work, keep search/facts/landings/crawl quality, trial on Free, and upgrade to `1c-2g` only if OOMs continue.

## 3. Build

Coordinator `app/catalogue_rebuild.py`: coalesce (~2.5 s), serialize title-facts → landings → search index, one catalogue load per pass. Batch title-facts reads with a server-side cursor (`fetchmany` 100). Start the scheduler after startup caches, and wait until the search index is ready or 90 s. A later search rebuild wins over an older in-flight snapshot. `AIDJOBS_CRAWL_CONCURRENCY` default 1, clamp 1–3.

## 4. Acceptance

CI backend green. After merge and Render Live: health 200; discovery `source=index` when ready; startup rebuild logs before scheduler due crawls; one coalesced rebuild after crawl finish. Pass on Free: no new OOM for 24 hours of scheduled crawls. Fail: any new OOM → recommend `1c-2g` and concurrency 3.
