# Jobvite listing reader plan

**Status:** plan approved + merged (PR #319 / `67e76ce` at head `ca80f09`); Prosper cool-down capture Done 3 December 2026; reader merged PR #322 (`e9e56ba` / head `a6166a4`); **Wave A Prosper W-40 onboard Done** 3 December 2026 (source `071b6651` / crawl `ae1ff994`; +30 jobs; mercycorps / IREX not onboarded).  

**Growth §7 step 6 reader order:** after Workday / SuccessFactors / iCIMS start — **Jobvite** (step-f-systems: 2 orgs, ~250 UNjobs jobs benchmark).  
**Base tip when written:** `origin/main` = `b1c9061` (PR #313). Plan merged from `67e76ce`.  
**Capture (P1, Verified):** robots `https://jobs.jobvite.com/robots.txt` → HTTP 404 (allowed); Prosper `…/prosperglobal/job/` → 200, title “Prosper Global Careers”, `jv-job-list`, **30** same-account job links, no stated total / no `search?p=` next; mercycorps alias → 200 at `…/mercycorps/job/`, same Prosper title (not onboarded). Saved under gitignored `raw-html/jobvite-cooldown-2026-12-03/`.

**Path choice:** `docs/architecture/jobvite-reader-plan.md` (same class as `coverage-unlock-plan.md` / `location-coverage-plan.md`), not a ledger appendix. One named file holds the full build sequence, Wave A list, capture gates, and rejected alternatives; the ledger stays the tracker (How to resume + Done lines); growth §7 gets a short pointer. An appendix would bury the sequence under production notes.

**Hard rules (already decided):** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no UA spoof, challenge solve, IP rotate, or `AidJobsSurvey` as crawl identity; GET-only public listing paths unless a later contract §9 decision is approved; UNjobs counts = benchmark only. No production probe / Activate / crawl / jobs DB write without a separate explicit approval that names that step.

**User decisions this plan still needs (only these):**
1. **Approve this plan** (covers building the reader + independent review + review fixes as sequenced below; not capture GETs, not Render Live confirmation beyond naming it, not W-40 onboard, not production crawl).
2. **Merge approval naming the head** of this docs PR (and later of the reader code PR).
3. **Separate approvals later:** Prosper cool-down capture (robots-only then listing GET); Render Live on the reader tip; W-40 Prosper onboard (probe → pending → activate → first crawl); any Wave B confirm/onboard; any production re-crawl.

---

## 0. Investigation notes (3 December 2026)

### Starting state (Verified)

| Claim | Evidence |
| --- | --- |
| `origin/main` tip `b1c9061` (PR #313) after `git fetch origin main` | git |
| Main folder on `docs/filter-advert-language-b2-plan` with local edits + untracked `.cursor/*` — left alone; local `main` ref updated to `origin/main` without checkout | git status / update-ref |
| Open PRs: #318 Package B2 plan; #317 Package B records; draft demos #96 / #22 — not disturbed | `gh pr list` |
| Leftover unlocked folders `AidJobsGit-pillar-d`, `AidJobsGit-records-workday-a` (not registered worktrees) deleted | directory probe + remove |
| Coverage unlock Pillar A/D Done on main; ReliefWeb Pillar B waits on appname; Pillar C send gated — out of this chat | ledger / growth §7 |
| Batch 4 general-HTML probe (28 Nov): Prosper Global **0/40** admitted — held pending a platform reader | ledger production note |

### Survey cohort (Repository + Verified survey CSVs)

| Organisation | Survey status | Board / note | Wave |
| --- | --- | --- | --- |
| **Prosper Global (formerly Mercy Corps)** | step F **confirmed** | `https://jobs.jobvite.com/prosperglobal/job/` — plain page with job links; **23** postings seen (UNjobs benchmark **234**) | **Wave A canary (only)** |
| IREX International | step F **blocked** | `jobs.jobvite.com/irex` → bad/support redirect to `www.jobvite.com` (Pantheon refuse). **Not a canary.** | Skip |
| Partners In Health | step F **blocked** | Guess `jobs.jobvite.com/pih` redirected to `www.pih.org/employment` (Cloudflare). Acronym match only in step E. | Skip |
| Heifer International | step E medium (`jobs.jobvite.com/heifer`); **not** step F confirmed | Batch 2 / later confirm | Hold for optional Wave B after Prosper Live |
| Ashoka | step E medium (`jobs.jobvite.com/ashoka`, 1 capture); **not** step F confirmed | Low evidence | Hold; confirm before any onboard |
| The Commonwealth | step E high (`jobs.jobvite.com/commonwealthcareers`); **not** step F confirmed | Batch 2 | Hold for optional Wave B confirm |
| WRI `jobs.jobvite.com/wri` | step E low (acronym; “earlier system”) | WRI is live on **Workday** today | Reject dual-primary |
| Growth sample historically | `jobs.jobvite.com/mercycorps` titled “Prosper Global Careers” | Same employer as Prosper; **one primary board** = `prosperglobal` | Alias check in capture only |

`step-f-systems.csv`: Jobvite **2** orgs, **250** UNjobs jobs, shapes `plain page with job links 1; blocked 1` — Prosper + IREX only in the confirmed first-batch systems table.

### Robots posture (committed survey + local archive; no new host fetch in investigate)

| Source | Finding |
| --- | --- |
| `step-f-robots-recheck.csv` seed:8 / `jobs.jobvite.com` | **allowed → allowed** (unchanged) |
| Role-survey R0 archive `robots/jobs.jobvite.com.json` | HTTP **404**, empty body |
| `contracts/robots.py` `robots_verdict` | Other **4xx** (including 404) → **allowed** (RFC 9309 “not there”); 401/403/429 refuse; 5xx unreachable |

**Plan ops step (separate approval):** one-host robots-only cool-down under **AidJobsBot** for `https://jobs.jobvite.com/robots.txt` before any listing capture. Do not treat the survey identity result as crawler Live proof.

### Listing shape (docs + survey + industry notes — not a live Prosper fetch)

| Topic | Finding | Plan consequence |
| --- | --- | --- |
| Public host | Employer boards on `jobs.jobvite.com/{account}/…` | Recognise that host only for this reader |
| Prosper primary URL | Step F confirmed `…/prosperglobal/job/` (trailing slash as stored) | Store that URL as Wave A source; do not invent a second Prosper source |
| Legacy Mercy Corps slug | Growth sample + Common Crawl still show `…/mercycorps/job/…` detail URLs; CDX also has `…/careers/prosperglobal/jobs?…` | Capture may GET the legacy listing once to see redirect/empty/alias; **never onboard `mercycorps` and `prosperglobal` as two primaries**; never onboard `mercycorps-internal` |
| Request class | No documented public Jobvite JSON feed / API key path in AidJobs survey; third-party write-ups agree boards are **HTML GET** | **GET-only HTML reader** — same class as iCIMS / Workable board HTML path. **No contract §9** unless capture somehow proves only an undocumented POST works (then stop and ask) |
| Pagination | Step F: Prosper one plain page, 23 links. Industry notes: some boards need `GET …/search?p=` (0-indexed, ~50/page) because `/jobs` or short listing paths can be partial; `?p=` ignored on some `/jobs/alljobs` shells | Capture decides: if Prosper’s stored URL lists every job with a clear total / no next control → single-page complete (iCIMS-style). If a stated total exceeds on-page cards → follow **GET** `search?p=` only. Fail closed incomplete when unclear |
| Parse fields | Cards typically expose title + job link + location (and sometimes department). Listing HTML often has **no** posted date; JSON-LD / description live on **job pages** when present | Listing: `title`, `apply_url`, `location_raw` (+ department only if clearly labelled). Deadline / contract / description left for existing job-page enrich within caps — not a second parser in the listing PR |
| Apply URL host | Same-account paths `/{account}/job/{id}` on `jobs.jobvite.com` | Reject off-account hosts; strip `/apply` when building the canonical vacancy URL; ignore marketing `www.jobvite.com` |

### Repository pattern to mirror (Verified)

| Piece | Pattern |
| --- | --- |
| W-35 interface | `Reader` / `ListingResult` / `html_readers()` order; probe → `simulate_html` → `admit_batch` |
| Closest sibling | **iCIMS** PR #261: GET-only plain-page `_WalkReader`, tight eligibility gate, fixtures from cool-down, **no onboard in the reader PR**, W-39 fail-closed completeness |
| Registration | New `JobviteReader` in `html_readers()` **after `IcimsReader`, before `GeneralReader`**; walk method on `SimpleCrawler`; parse module under `crawler/plugins/jobvite.py` |
| Host budget | Shared host `jobs.jobvite.com` → set `budget_group = "jobvite"` and `HOST_GROUP_LIMITS["jobvite"] = (12, 60.0)` (same class as Workable/Greenhouse shared hosts). iCIMS left budget unset because each tenant has its own host |
| Admission | Existing `admit_batch`; canary via `marks()` weaker than claim |
| Fixtures / tests | Verbatim Prosper capture under `tests/fixtures/jobvite/`; unit tests mirror `test_icims.py` (eligible URL, parse rows, completeness, marks, reader order, no network) |

### Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| Scrape Jobvite marketing / support (`www.jobvite.com`) | Not an employer listing; IREX already bounced there |
| Treat IREX blocked URL as a source / canary | Pantheon refuse; step F blocked |
| Dual-primary Prosper: Jobvite + own-site careers, or `mercycorps` + `prosperglobal` | Contract / growth: one primary board; Batch 4 own-site Prosper already 0-admit |
| Dual-primary WRI Jobvite + live Workday | WRI already onboarded on Workday; Jobvite guess was low-confidence legacy |
| Invent POST / private API scope without §9 | Hard rule; stop and escalate if capture finds only that |
| Wave A = Heifer / Ashoka / Commonwealth without step F confirm | Unconfirmed; confirm after Prosper Live if volume justifies |
| Build reader in the investigate chat | Operating conventions: plan approval first |

### Out of scope (this plan’s build stream)

BambooHR, Taleo, Oracle, Cornerstone; Workday Pillar C outreach; ReliefWeb Pillar B; own-site 0-insert detail-field cure; expanding JS iCIMS tenants; frontend; production crawl of any Jobvite board without a later named approval.

---

## 1. Recognition and request shape

### 1.1 Recognition (never by organisation name)

1. Host gate: `(hostname or "").lower() == "jobs.jobvite.com"`.
2. Account allowlist for the **first reader PR:** `prosperglobal` only. Expanding the allowlist is a follow-on after a confirmed cool-down for that account (Wave B).
3. Listing path shapes accepted for the stored `careers_url` (normalised): `/{account}`, `/{account}/`, `/{account}/job`, `/{account}/job/`, `/{account}/jobs`, `/{account}/search` (optional `?p=`). Reject `/apply`, job-detail `/{account}/job/{id}`, `mercycorps-internal`, and non-allowlisted accounts.
4. **Claim** the page only when the parser finds ≥1 same-account vacancy link `/{account}/job/{id}` with a non-empty title. Otherwise return `([], None)` so General/other readers may try.
5. **`marks()`** (canary, weaker than claim): Jobvite board markers such as `jv-job-list`, `jobs.jobvite.com`, or equivalent board chrome — never the bare word “jobvite” alone on an unrelated page.

### 1.2 Requests (GET only)

| Step | Request | Notes |
| --- | --- | --- |
| Robots | `GET https://jobs.jobvite.com/robots.txt` | Shared fetch policy; AidJobsBot |
| Listing page 1 | `GET` the source’s stored careers URL | Prefer Prosper’s confirmed `/prosperglobal/job/` |
| Later pages (only if capture proves needed) | `GET https://jobs.jobvite.com/{account}/search?p={n}` with **0-based** `p` | Cap pages (recommend 20). Stop on empty page, repeated ids, or jobs ≥ stated total. Never POST |
| Job detail | Existing enrich path only, within crawl caps | Not invent a Jobvite-only detail API |

If capture shows the only complete catalogue is an undocumented POST or authenticated API: **stop**, record evidence, recommend a contract §9 decision — do not invent POST scope in the reader PR.

### 1.3 Parse fields (listing)

| Field | Rule |
| --- | --- |
| `title` | Card / row title text (not the site name) |
| `apply_url` | Absolute `https://jobs.jobvite.com/{account}/job/{id}` (no `/apply`, no tracking query required) |
| `location_raw` | Location segment when labelled or unambiguously placed; else unset |
| `employment_type` / `deadline` / `posted_on` / `description` | Unset on listing unless clearly present as labelled text; do not invent from department |
| Completeness | See §2 |

---

## 2. Pagination and W-39 completeness

| Situation after capture | Completeness |
| --- | --- |
| Single page; every job-shaped link became a candidate; no next control; no higher stated total | **complete** (stop e.g. `all jobs read`) |
| Stated total `N` (e.g. `1–50 of N`) and GET paging followed until `len(jobs) == N` with no skips | **complete** |
| Next control or `page of` / `of N` present but paging not followed | **incomplete**; keep jobs already read; stop names the reason |
| Stated total missing and board looks truncated | **incomplete** |
| Skipped / unparseable job-shaped links | **incomplete** (`read k of m`) |

Absence expiry counts only when `listing_complete is True` (unchanged contract §6 / W-39).

---

## 3. Host-group budget

Add `jobvite`: **12 requests / 60 seconds** in `HOST_GROUP_LIMITS`, with `JobviteReader.budget_group = "jobvite"`. Rationale: every Jobvite employer shares one host (unlike iCIMS per-tenant hosts); matches documented-feed shared-host budgets. Tighten later only if Live shows 429 pressure (Workday-class), as its own small PR.

Per-host spacing and robots Crawl-delay still apply through the shared fetch policy.

---

## 4. Fixtures, tests, canary, probe

1. **Capture (ops, separate approval)** before coding against live HTML:
   - Robots-only GET for `jobs.jobvite.com` under AidJobsBot.
   - One GET of `https://jobs.jobvite.com/prosperglobal/job/` (and, if useful for alias proof only, one GET of `https://jobs.jobvite.com/mercycorps/job/` — record redirect final URL; do not save as a second source).
   - Save verbatim HTML outside git (`raw-html/` / survey archive); commit a redacted/fixture copy under `apps/backend/tests/fixtures/jobvite/` in the reader PR (same practice as iCIMS cool-down fixtures).
2. **Tests:** eligible URL / allowlist; parse Prosper fixture row counts and sample titles/links; completeness true/false cases; marks weaker than claim; `html_readers` order; host-group constant; **no network**.
3. **Canary:** `marks()` true on Jobvite chrome when claim fails or admission drops all rows → existing canary path warns.
4. **Probe / Simulate:** no new admin UI; HTML probe already runs `html_readers` → Jobvite claims Prosper when Live. Probe remains first-page-only (`simulate.py`).

---

## 5. PR split and sequence

| # | Deliverable | Approvals |
| --- | --- | --- |
| **P0** | This plan (docs) | Plan approve + merge naming head. Independent **plan** review (large plan rule). Docs-only CI = Secrets. |
| **P1** | Cool-down capture (ops; no code) | Explicit capture approval. Fail closed on refuse/challenge. |
| **P2** | Reader code PR (`JobviteReader` + plugin + fixtures + host budget + tests + ledger/growth Done notes) | Covered by plan approve; independent **code** review (platform reader); merge naming head; then user confirms **Render Live**. **No W-40 onboard in P2.** |
| **P3** | W-40 Wave A onboard Prosper only | Separate onboard approval after Render Live; signed-in admin probe → pending → activate → first crawl → review. Records in next docs PR. |
| **P4** (optional later) | Confirm Heifer / Commonwealth (and Ashoka only if reconfirmed); allowlist expand + onboard | Own investigate/confirm + approvals |

**Default after P0 merges:** start the **build in a new chat** (plan is large enough; handover = ledger + this file). Same chat only if the user explicitly asks to continue immediately after merge.

**Recommended Wave A onboard list:** **Prosper Global only** — `https://jobs.jobvite.com/prosperglobal/job/`, `org_type` `ingo`, `source_type` `html`. No second Wave A board.

---

## 6. Live success criteria (after P3, not this PR)

| Check | Pass |
| --- | --- |
| Probe | `html` / `jobvite`; admitted > 0; reader not `general` |
| First crawl | `ok` or designed `warn` with clear stop; **0** fetch-policy refusals solved |
| Listing | Prefer `listing_complete` true when board ≤ one page or paging finished; else incomplete with honest stop |
| Inserts | Found ≈ admitted inserts (benchmark 23 seen / 234 UNjobs — live count will differ) |
| Alias | Only one Prosper source row; no `mercycorps` duplicate; no IREX |

---

## 7. Ledger and growth updates

| When | Update |
| --- | --- |
| This plan PR | Ledger “Last verified” / How to resume: Jobvite plan drafted, awaiting approve; growth §7 Jobvite bullet points at this file |
| Reader PR merge | Done line for Jobvite reader; growth §7 marks reader Done, onboard pending |
| After onboard | Records PR: Live sources +1, job counts, crawl ids — **this PR** (Prosper `071b6651` / `ae1ff994`, +30, org_focus) |

---

## 8. Recommendations (decided in this plan)

1. **Ship a GET-only HTML `JobviteReader`**, not an API reader and not a §9 POST — evidence class matches iCIMS / plain-page boards.
2. **Wave A = Prosper only** at `https://jobs.jobvite.com/prosperglobal/job/`; treat historical `mercycorps` as alias-check only.
3. **Allowlist `prosperglobal` in the first code PR**; expand after confirmed cool-downs.
4. **Host group `jobvite` 12/60s** because the host is shared.
5. **Split reader PR from W-40 onboard** (same as Workday #260 / iCIMS #261).
6. **Build in a new chat after this plan merges.**

No other product decisions are handed back: BambooHR/Taleo/Oracle stay later in growth §7 order; ReliefWeb/Workday outreach stay on their own gates.
