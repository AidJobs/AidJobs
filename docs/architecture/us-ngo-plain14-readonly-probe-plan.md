# US NGO plain-page 14 — read-only probe plan

**Status:** **Phase 0 + probe Done**; **onboard Done** 7 December 2026 (IST) for ICBA + Amazima only (user onboard approve the same day). Live sources **66**. Package 4 in the onboard records PR.  
**Parent:** US NGO seed growth after discover/truth wave (PR #376 merge `e86df9b7`; Live sources were 64).  
**Scope:** the **14** `careers_url_no_ats` rows whose truth listing was `plain page with job links` only. Not the other 183 of the 197, not `needs_new_reader`, not zero-open Workable, not allowlist/cool-down ATS.

Phase 0 + read-only W-40 probes completed first; onboard of the two `ready_html` URLs followed under a separate user approve.

---

## 1. Goal

For each of the 14 URLs, decide whether the **existing general HTML reader** (W-40 `source_type: html`) can admit real job rows from a single listing read — without writing a source, crawl run, or job.

Outcome of this step: a dated results CSV and a short recommend list (ready / hold / drop / redirect-to-ATS), then stop for the user’s onboard approve if any are ready.

---

## 2. Cohort (exact)

| # | Org | Careers URL (truth) | Jobs seen (truth) | Pre-flag |
| --- | --- | --- | ---: | --- |
| 1 | African Population and Health Research Center | https://aphrc.org/career/ | 1 | — |
| 2 | Alliance for Medical Outreach and Relief | https://amorelief.org/jobs/ | 5 | — |
| 3 | Amazima Ministries International Education and Empowerment for East | https://amazima.org/jobs/ | 10 | — |
| 4 | Amideast | https://jobs.amideast.org/public/jobs/listing.htm | 11 | Own jobs host; confirm not an ATS behind the HTML |
| 5 | Anudip Foundation | https://anudip.org/jobs/ | 15 | — |
| 6 | Financial Services Volunteer Corps Inc | https://www.fsvc.org/careers/ | 2 | — |
| 7 | Handicap International | https://www.hi-us.org/en/work-with-us | 1 | Truth note: Workable single-job URL was **not a board** (`apply.workable.com/j/…`). Re-check whether the HI page is a catalogue or only a link-out |
| 8 | Heal Palestine Inc | https://www.healpalestine.org/careers/ | 6 | — |
| 9 | Hostage Aid Worldwide Inc. | https://hostageaid.org/jobs/social-media-marketing-intern/ | 3 | **Likely a single job page**, not a listing. Phase 0 must find a parent `/jobs` or `/careers` catalogue or mark **drop/hold** |
| 10 | Innovation Africa | https://innoafrica.org/careers/ | 1 | — |
| 11 | International Center for Biosaline Agriculture | https://www.biosaline.org/vacancies | 4 | — |
| 12 | International Youth Alliance for Family Planning | https://www.jobzilla.ng/company/international-youth-alliance-for-family-planning/jobs | 2 | **Third-party aggregator** (jobzilla.ng). Prefer employer-owned listing if one exists; otherwise **hold/drop** (do not onboard aggregator as the source) |
| 13 | Junior Achievement of Arizona | https://www.jaaz.org/about-us/jobs/ | 2 | Local chapter; thin board expected |
| 14 | Rahma Worldwide Aid and Development | https://rahmaww.org/careers | 1 | — |

Truth `jobs_seen_on_page` is a survey heuristic only. Probe admission counts are authoritative.

---

## 3. Non-goals (hard)

- No `POST /api/admin/sources` (pending), no Activate, no crawl, no job DB write, no search reindex.
- No new ATS readers, allowlist changes, or production cool-down of BambooHR/Jobvite/iCIMS/Workday cohorts.
- No browser automation that clicks Apply or submits forms.
- No expansion into the other 183 `careers_url_no_ats` or the 337 with no careers URL in this plan.
- Do not treat a single Workable/Greenhouse **job** deep-link as a board (same rule as HI’s dropped `apply.workable.com/j/…`).

---

## 4. Method

### 4.1 Preconditions (new chat first steps)

1. Main folder and every worktree up to date with `origin/main` (check before touching local changes).
2. Confirm Live sources still **64** (read-only admin or ledger); this plan does not change that.
3. Working branch: docs/results only until onboard (if any) needs Package 4 — prefer `docs/architecture/source-survey/` artefacts + a short ledger note after results.

### 4.2 Phase 0 — cool-down GETs (before admin probe)

For each org, **GET-only**, crawler identity `AidJobsBot/1.0 (+mailto:aidjobz@gmail.com)`, through the same outbound rules as production (robots before every hop; one request at a time per host; a few seconds between hosts).

Per org, in order:

1. **GET `https://{host}/robots.txt`** (or the careers host if different, e.g. `jobs.amideast.org`). Record Allow/Disallow for the careers path. If Disallow for that path → stop; status `robots_refused`.
2. **One GET of the truth careers URL** (or a better catalogue found only by reading that page’s HTML for an obvious “View all jobs / Vacancies / Current openings” same-site link — **one** follow max, still GET-only).
3. Record: final URL, HTTP status, soft-challenge signs (CF/WAF 202/403 with challenge body), whether the body looks like a listing vs a single job vs a marketing page, count of obvious job anchors, and any ATS board URL (`job-boards.greenhouse.io`, `apply.workable.com/{slug}/`, `jobs.lever.co/{slug}`, etc.) that is a **board**, not a `/j/` job id.
4. Save verbatim bodies under gitignored `raw-html/` (or the project’s usual cool-down folder); do not commit HTML.
5. Spacing: ≥5 s between hosts; stop the whole Phase 0 if a host challenges twice.

**Hostage Aid:** if the truth URL is a single posting, try one same-site parent (`/jobs`, `/careers`, `/join-us`) discovered from that page or the site home **only if** linked from the fetched page; do not invent paths by brute force.

**IYAFP / jobzilla:** Phase 0 records the aggregator page, then one search of the employer domain for an owned careers URL (read-only DDGS/Bing as in the truth scripts, capped). If none → `aggregator_only`.

### 4.3 Phase 1 — signed-in admin W-40 probe (read-only)

Only for orgs that passed Phase 0 with: robots allow, no challenge, and a **catalogue** URL (not a single job, not marketing-only, not aggregator-only).

For each remaining URL, signed-in admin **Check address** / `POST /api/admin/sources/probe` only:

- Record `ok`, `suggested_source_type`, `reader`, `strategy`, `count`, `expected`, `admitted`, `rejected`, `rejected_by_reason`, `complete`, `stop`, sample titles.
- Expect most survivors to be `html` / `general` (or a named HTML strategy). If probe resolves a **feed** reader (Workable/Greenhouse/Lever/…), record that and treat as redirect-to-ATS (better path than general HTML).
- **Do not** Add as pending / Activate.

If probe times out once, one retry after ≥30 s; then mark `probe_timeout`.

### 4.4 Classification (after Phase 0 + 1)

| Status | Rule |
| --- | --- |
| `ready_html` | Probe `ok`, `suggested_source_type` html (or api/rss if a real board), admitted ≥ 1, not all rejected as `root_careers_page` / membership / non-job |
| `ready_ats_redirect` | Phase 0 or probe found a real ATS **board** URL with open jobs → prefer that URL for a later feed onboard (existing reader), not general HTML |
| `hold_zero_or_reject` | Probe ok but admitted 0, or only rejected reasons |
| `hold_js_or_challenge` | Needs JS, soft-202/403 challenge, or incomplete with unusable page |
| `robots_refused` | robots Disallow or probe Refused robots |
| `drop_bad_url` | Single job page, aggregator-only, marketing, false ATS, university/hospital if any slipped in |
| `probe_timeout` / `fetch_failed` | No usable answer after retry |

### 4.5 Deliverables

1. `docs/architecture/source-survey/us-ngo-plain14-phase0.csv` — Phase 0 rows.  
2. `docs/architecture/source-survey/us-ngo-plain14-probe.csv` — admin probe rows (only those probed).  
3. `docs/architecture/source-survey/us-ngo-plain14-verdict.csv` — one row per org with final status + recommended catalogue URL.  
4. Short ledger note under production / next crawler (docs PR or with results).  
5. If any `ready_*`: a one-page onboard ask listing exact URLs, expected reader, and Package 4 note — **separate user approve**.

### 4.6 After this plan (not in this approve)

- User approves onboard for the ready subset only → W-40 pending → activate → first crawl → Package 4 `org_focus` + records PR.  
- `ready_ats_redirect` joins the next existing-reader wave (same process as discover/truth).  
- Holds stay in survey; no silent expansion to the other 183.

---

## 5. Safeguards

- AidJobsBot identity only; GET/HEAD only in Phase 0.  
- Admin probe writes nothing (W-40 contract).  
- Never print secrets or `.env`.  
- Never stage `diagnose_enrichment_bias.py` / `test_link_heuristics.py`.  
- On admin UI verification later: read-only browser guard; no destructive controls.  
- Stop Phase 0 for a host on challenge; do not hammer.

---

## 6. Order of work (single pass)

1. Plan approve (this document).  
2. New chat: sync main / worktrees; Phase 0 for all 14; write phase0 CSV.  
3. Same chat: signed-in probe for Phase 0 survivors; write probe + verdict CSVs.  
4. Hand results + recommend ready list; **stop**.  
5. Separate approve: onboard (and Package 4) if any ready.

---

## 7. Recommendation

Approve this plan as written. Run Phase 0 + read-only probes for these **14 only**. Expect several drops (Hostage Aid single-job URL, IYAFP aggregator, HI Workable deep-link class) and a small ready set — likely fewer than 14 — for a later onboard approve.

**Not recommended:** probing all 197, or Activate in the same approve as this plan.
