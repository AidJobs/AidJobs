# P-1 synthetic scale test

A rerunnable, local-only measurement of how the website backend behaves with 3,000, 10,000
and 25,000 open jobs (plan item P-1 in `docs/architecture/td-closeout-plan-2026-12-26.md`).
It fills a throwaway local PostgreSQL database with synthetic jobs and drives the real
backend code against it.

This folder is outside every CI and deploy path filter. Nothing here runs in CI, and
changing it does not restart the backend.

## Run it

You need the backend's Python environment (3.11) and an empty local PostgreSQL 17 database
whose name ends in `_test`. The user must own the database.

```sh
createdb -h 127.0.0.1 -U postgres aidjobs_scale_test

# Self-check: no database, a few seconds.
python tools/scale-test/selfcheck.py

# Full run: 2,383 jobs (calibration), then 3,000, 10,000 and 25,000.
python tools/scale-test/run.py \
  --db postgresql://postgres@127.0.0.1:5432/aidjobs_scale_test \
  --facts-cache /tmp/p1-facts --out /tmp/p1-results
```

Use the Python of the backend's virtual environment. `--db` may also come from
`SCALE_TEST_DB_URL`. The harness creates the schema itself from `infra/schema_baseline.sql`
and the active migrations, and marks it with a `scale_test_owner` table. It refuses any
database that already has tables but no such mark, and clears its own rows at the start of
each run. Drop the database when you are done.

Expect 30 to 90 minutes for a first full run. Most of that is computing facts for 25,000
jobs. `--facts-cache` keeps them, so later runs on the same day (UTC) with the same seed,
backend code and dependencies are much shorter. On a later day the deadlines move, so facts
for the roughly 38% of jobs that have one are computed again. Close other heavy work first:
the timings are wall-clock.

| Option | Default | Meaning |
|---|---|---|
| `--sizes` | `3000,10000,25000` | Catalogue sizes to measure (1,000 or more) |
| `--no-calibration` | off | Skip the run at production's size (no projection, no verdict) |
| `--seed` | `20261230` | Generator seed |
| `--repeats` | `3` | Repeats of warm restarts and change-only passes |
| `--full-repeats` | `2` | Repeats of the full rebuild |
| `--queries`, `--query-repeats` | `40`, `2` | Search queries and repeats of each |
| `--batch` | `37` | Jobs changed before the pass the verdict judges |
| `--cache-entries` | `256` | Search cache entries to fill; fewer are scaled up to 256 in the peak |
| `--cold` | `auto` | `auto`, `full`, `sample` or `skip` for the cold restart |
| `--cold-budget` | `1200` | `auto` measures a full cold restart only if it is expected to fit |
| `--cold-sample` | `120` | Seconds measured when a cold restart is extrapolated |
| `--prepare-workers` | up to 6 | Processes that compute facts ahead of the warm restarts |
| `--facts-cache` | none | Folder that keeps computed facts between runs |
| `--no-recheck` | off | Skip measuring production's size again at the end |
| `--out` | a temp folder | Where `results.json`, `results.md` and `workers.log` go |
| `--report results.json` | | Rebuild the report from an earlier run |

The report is rewritten after each size, so a stopped run keeps what it finished. A run must
not cross midnight UTC, because some deadlines fall on the current day.

## What is measured

Each measurement runs in a fresh process that imports `apps/backend/main.py` with the `web`
role. Requests go through the real ASGI application in-process, so routing, middleware and
JSON encoding are included and network time is not. Pass times cover the same span as the
`[catalogue_rebuild] pass done` log line.

- **Warm restart:** `catalogue_rebuild.run_startup_pass()` with a saved facts file.
- **Cold restart:** the same without saved facts. When it would exceed `--cold-budget`, the
  real pass runs for `--cold-sample` seconds and the total is extrapolated from the measured
  time per job. The report labels such figures.
- **Change-only pass:** a batch of changes is written, then `catalogue_rebuild._after_sleep`
  runs. The harness fails unless the pass was incremental and saw exactly those changes.
  "Incl. hook targets" adds the work after the logged pass, which picks the pages to refresh.
  The report also splits a pass into its stages ("load" includes computing and saving facts).
  Stages cover the logged pass only; the refresh-target work after it is shown separately.
- **Full rebuild while serving:** the same path with the previous state forgotten, so the
  whole index and all landings are rebuilt while the old ones are still held.
- **NULL and backfilled digests:** change-only passes are measured twice, once with
  `jobs.content_digest` NULL on every row (production before the backfill) and once filled.
  Full rebuilds, the 84-job batch and search run in the NULL case only.
- **Search:** `/api/search/query` as the website calls it (100 cards, recommended order),
  over a fixed mix of browsing, free text and filters. Each query keeps its best repeat.
- **Facets:** there is no separate facets route any more. The harness reports the search
  with `facets=true` and, separately, `public_search_index.build_facets`, which is the facet
  counting that search performs.
- **Sitemap:** the count and pages of `/api/sitemap/jobs` (5,000 a page, 10,000 a file) and
  `/api/public/landings`, plus writing simple XML. The website's own TypeScript is not run.
- **Memory:** the highest point seen during each phase, after the application is imported.
  The overall peak includes a full 256-entry search cache followed by a full rebuild.
  Linux uses resident memory and Windows the working set. If Windows trimmed the working
  set, the report says by how much and adds it back to the overall peak.

A change batch clusters on a few employers. A quarter of it is replaced (one new job per
expired job) and the rest is updated, so three quarters of the jobs need new facts. Other
jobs of the same employers get a new `last_seen_at`. Three sizes are used: 3 jobs
(production's median), 37 (its 99th percentile in a 5-minute window, used for the verdict)
and, at the largest catalogue, 84 (its maximum in a week).

## Calibration and verdict

`calibrate.PRODUCTION` holds production's readings of 30 December 2026. Update it before
relying on a later run.

- **Machine speed:** a fixed piece of work (`speed.py`) is timed before and after every pass.
  A single reading is noisy, so the harness takes the median for each measuring process. If
  that differs from the calibration run by more than 15%, the process's times are restated
  at the calibration speed. This corrects only large shifts. The projection also shows the
  judged pass time without correction. `results.json` keeps the raw times and each pass's
  CPU time. Production's size is measured again at the end to show what drift is left.
- **Time:** the harness runs at production's size and compares. The factor for the verdict
  is the largest ratio, over the changed, unchanged and warm passes, of production's slowest
  observed pass to the fastest local one. It multiplies the local median at each size.
- **Central estimate:** for information only. It scales the facts part of a pass by the
  cold-restart ratio and the rest by the mean of the unchanged and warm ratios, median
  against median. The report shows how well it reproduces production's typical pass.
- **Memory:** production's measured peak includes the whole web process. It is matched to
  the local peak of what production did (a warm restart and 3-job passes). The projection
  adds the growth from there to the worst case measured locally at the larger size. If
  production uses more than the local run at the same size, the growth is scaled up by that
  ratio. Two lower readings are shown beside it.
- **Verdict:** at 25,000 jobs, projected memory under 800 MB and a change-only pass under
  5 seconds, with NULL digests and a batch of 37 jobs. The report also gives PASS or FAIL
  for each size measured.

## Synthetic data

`shape.py` holds aggregates read from production: counts, shares and percentiles. It has no
real titles, descriptions, employer names or rows. `generator.py` builds blocks of 2,383 jobs
over 118 employers, so growth means more employers (about 1,300 at 25,000 jobs). Text is
assembled from `vocab.py` and made-up words, and every description is unique. Each synthetic
employer gets a focus profile inside the measuring process only. The results file records
the mix of derived facts that the text produced.

## Safety

- Only a `127.0.0.1` database named `*_test` is accepted. URL options, ports 6432 and 15432,
  managed servers, databases the harness did not build and databases holding jobs or sources
  it did not write are refused. Every
  `psycopg2` connection is checked again.
- The harness refuses to start on the production host.
- Sockets and name lookups outside loopback are blocked, and any attempt fails the run.
- The environment is rebuilt from a short allow-list and `.env` loading is disabled.
- The revalidate hook and the Google and IndexNow notices are replaced by counters.
- `AIDJOBS_DATA_DIR` is a temporary folder that is removed afterwards.

The self-check is named `selfcheck.py` on purpose: `test_ci_test_lists.py` requires every
`test_*.py` file to be run by CI.
