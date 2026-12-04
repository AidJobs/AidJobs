# BambooHR listing reader plan

**Status:** plan **Done** (merged PR #330, 4 December 2026); Wave A cool-down capture **Done** 4 December 2026 (ops); reader **Done** (merged PR #334 `a16565b`; Render Live confirmed); **P3 W-40 Wave A onboard Done** 4 December 2026 (East-West Center + CIVIC + ICCT; +27 jobs; Live sources 51; Package 4 org_focus in the records PR). Independent plan review Approve (should-fixes taken). Wave B still needs its own cool-down/approve.  

**Growth §7 step 6 reader order:** after Jobvite — **BambooHR** (step-f-systems: **12** orgs, **~117** UNjobs jobs benchmark). Next after BambooHR: Taleo, then Oracle / Cornerstone.  
**Base tip when written:** `origin/main` = `d41b0d8` (PR #327 advert-language backfill records). Reader base tip: `origin/main` = `5db10d3` (PR #333).  
**Capture:** **Done** 4 December 2026 under AidJobsBot + care@aidjobs.co. Verbatim gitignored `raw-html/bamboohr-cooldown-2026-12-04/` (eastwestcenter / civilians / icct robots Allow; GET `/careers/list` 200 JSON meta/result; counts 10/10, 12/12, 5/5; stopped null; no challenge). Shape matches plan §0 — proceed with GET-only feed reader.

**Path choice:** `docs/architecture/bamboohr-reader-plan.md` (same class as `jobvite-reader-plan.md` / `coverage-unlock-plan.md`), not a ledger appendix. One named file holds the full build sequence, Wave A list, capture gates, and rejected alternatives; the ledger stays the tracker (How to resume + Done lines); growth §7 gets a short pointer.

**Hard rules (already decided):** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no UA spoof, challenge solve, IP rotate, or `AidJobsSurvey` as crawl identity; GET-only public listing paths unless a later contract §9 decision is approved; UNjobs counts = benchmark only. No production probe / Activate / crawl / jobs DB write without a separate explicit approval that names that step.

**User decisions this plan still needs (only these):**
1. **Approve this plan** (covers building the reader + independent review + review fixes as sequenced below; not capture GETs, not Render Live confirmation beyond naming it, not W-40 onboard, not production crawl).
2. **Merge approval naming the head** of this docs PR (and later of the reader code PR).
3. **Separate approvals later:** Wave A cool-down capture (robots-only then listing GETs); Render Live on the reader tip; W-40 Wave A onboard (probe → pending → activate → first crawl); any Wave B confirm/onboard; any production re-crawl.

---

## 0. Investigation notes (4 December 2026)

### Starting state (Verified)

| Claim | Evidence |
| --- | --- |
| `origin/main` tip `d41b0d8` (PR #327) after `git fetch origin main` | git |
| Main folder on `brand/aidjobs-logo` with untracked `.cursor/*` — left alone; BambooHR work in new worktree `AidJobsGit-bamboohr` on `docs/bamboohr-reader-plan` from `origin/main` | git status / worktree list |
| Open PRs: draft demos #96 / #22 only — not disturbed. PR #327 already merged (was “open” in the handover prompt) | `gh pr list` |
| Other worktrees left alone: `AidJobsGit-package-c` (Package C, on tip), `AidJobsGit-job-leaf`, demos | worktree list |
| Removed empty leftover folder `AidJobsGit-ux25-landings` (no `.git`, 0 items). Left in place (not safe to delete): `AidJobsGit-ux24` (no `.git`, partial tree with `apps/` / `node_modules` / lockfile — treat as orphaned unlocked copy; do not use for this step) | directory probe |
| Jobvite Wave A Prosper Done; optional Jobvite Wave B held — out of this chat | ledger |
| Live sources **48** (47 active, Oxfam GB paused). No BambooHR source live | ledger |
| Coverage unlock Pillar B waits on ReliefWeb `appname`; Pillar C send gated — out of this chat | ledger / growth §7 |

### Survey cohort (Repository + Verified survey CSVs)

`step-f-systems.csv`: BambooHR **12** orgs, **0** jobs_seen in step F (SPA / sign-in), **117** UNjobs jobs, shapes `a sign-in page 6; needs JavaScript 4; the system's own site (the account seems closed) 1; links to its listing on BambooHR 1`. Examples named: IDinsight; CLEAR Global; Precision Development.

UNjobs benchmark sum for the ten non-zero rows = **117** (IDinsight 18 + CLEAR Global 17 + Precision Development 15 + Triggerise 13 + East-West Center 11 + ICCT 11 + Search for Common Ground 11 + Near East Foundation 10 + CIVIC 10 + Mission East 1). Human Appeal and ActionAid make the org count 12 with **0** UNjobs contribution in that table.

| Organisation | Survey status | Board / note | Confidence | Robots (step-f-robots-recheck) | Wave |
| --- | --- | --- | --- | --- | --- |
| **East-West Center** | step F **answers; needs JavaScript** | `https://eastwestcenter.bamboohr.com/careers` | **high** (web search) | `eastwestcenter.bamboohr.com` **allowed → allowed** | **Wave A canary** |
| **Center for Civilians in Conflict (CIVIC)** | step F **answers; needs JavaScript** | `https://civilians.bamboohr.com/careers` | **high** | `civilians.bamboohr.com` **allowed → allowed** | **Wave A canary** |
| **International Council on Clean Transportation (ICCT)** | step F **answers; needs JavaScript** | `https://icct.bamboohr.com/careers` | **high** (web search confirmed; step E was low acronym) | `icct.bamboohr.com` **allowed → allowed** | **Wave A canary** |
| CLEAR Global | step F **answers; needs JavaScript** | `https://clear.bamboohr.com/careers` | **medium** | `clear.bamboohr.com` **allowed → allowed** | Hold Wave B (medium) |
| ActionAid | step F **links to BambooHR** from own-site | Own `https://actionaid.org/jobs` → `actionaidinternational.bamboohr.com` (1 link). Store the BambooHR careers URL after capture, not the linker | **high** (link evidence) | BambooHR tenant not in robots-recheck seed (own-site host checked for linker) | Hold Wave B until `/careers` cool-down |
| IDinsight | step F **sign-in** at root | `https://idinsight.bamboohr.com/` → `login.php`. Likely public board at `/careers` (industry pattern); **not** proven in step F | **high** guess, wrong page | allowed → allowed | Hold; capture may GET `/careers` once after Wave A Live |
| Precision Development | step F **sign-in** | root → `login.php` | medium | allowed | Hold |
| Triggerise | step F **sign-in** | root → `login.php` | high | allowed | Hold |
| Near East Foundation | step F **sign-in** | root → `login.php` | medium | allowed | Hold |
| Mission East | step F **sign-in** | root → `login.php` | high | allowed | Hold |
| Human Appeal | step F **sign-in** | root → `login.php` | medium | allowed | Hold |
| Search for Common Ground | step F **account not found** | Guess `sfcg.bamboohr.com` redirected to `www.bamboohr.com` (closed) | medium | seed allowed; final host marketing | **Skip** (closed account) |

**Batch 2 / first-wave / step-E tenants (not step F confirmed):** dozens of Common Crawl `*.bamboohr.com` accounts (Greenpeace, Hivos, Access Now, Refugees International, Wateraid America, Evidence Action, …). Treat as **out of Wave A**. Confirm only after Wave A Live if volume justifies.

### Dual-primary / alias risks (reject)

| Risk | Why reject |
| --- | --- |
| **Evidence Action** BambooHR (`evidenceaction.bamboohr.com`, step E **low**, “possibly an earlier system”) | Already live on **Workable** (`apply.workable.com/evidence-action/`, 60 jobs). One primary board. |
| **Wateraid America Inc.** BambooHR (`wateraidamerica.bamboohr.com`, first-wave / step E **high**, `irs:300181674`) | Distinct national member, not the same org row as live **WaterAid** Workable. Hold pending an **explicit user decision** that this board is a separate primary (or confirm it is the same hiring stream). Do not auto-onboard as dual-primary. |
| **World Vision** BambooHR tenant (`BambooHR:worldvision`, step E **reject-tenant** `irs:951922279`) | Rejected because which World Vision office (if any) owns the tenant is unknown — not because WV Australia is live. Separately: WV Australia is already live on own-site; WVI’s step F primary is Workday. Still do not onboard this ambiguous BambooHR slug. |
| SFCG closed → marketing host | Not an employer listing (same class as Jobvite IREX bounce). |
| Own-site ActionAid **and** `actionaidinternational` as two sources | One primary = the BambooHR careers board after confirm. |

No BambooHR employer is already live on AidJobs today (Verified from Live sources table).

### Robots posture (committed survey; no new host fetch in investigate)

| Source | Finding |
| --- | --- |
| `step-f-robots-recheck.csv` for every step-F BambooHR tenant host above | **allowed → allowed** (unchanged) |
| Closed SFCG redirect | Final host `www.bamboohr.com` also recorded allowed; still not a listing |
| Role-survey | BambooHR public listing is **not** a documented vendor API (review-4 N3; role-survey domestic note) |

**Plan ops step (separate approval):** robots-only cool-down under **AidJobsBot** for each Wave A tenant host (`{tenant}.bamboohr.com/robots.txt`) before any listing capture. Do not treat the survey identity result as crawler Live proof. Fail closed on refuse / challenge / unreachable.

### Listing shape (survey + industry notes — not a live employer fetch)

| Topic | Finding | Plan consequence |
| --- | --- | --- |
| Public host | Employer boards on `{tenant}.bamboohr.com` (subdomain = account) | Recognise `*.bamboohr.com` only; never `www.bamboohr.com` marketing |
| Careers path | Step F confirmed boards use `/careers` (and `/careers/{id}` detail links in search snippets). Root often redirects to `login.php` | Store `https://{tenant}.bamboohr.com/careers` as `careers_url`; never onboard bare root that only signs in |
| Request class | Survey: “needs JavaScript” = HTML shell without job links. Industry (multiple independent write-ups, 2026): the careers widget loads **`GET https://{tenant}.bamboohr.com/careers/list`** returning JSON `{ meta: { totalCount }, result: [ … ] }` with **no pagination**. Not BambooHR’s documented Open API; same GET the public page makes | **GET-only feed-style reader** via `first_request` (Workable/Greenhouse class). **No contract §9** — method stays GET. If capture proves only POST / auth works: **stop and ask** |
| Accept header | Write-ups: without `Accept: application/json` some tenants negotiate HTML | Capture must send JSON Accept on `/careers/list`; reader `Request(..., accept="application/json")` |
| Closed / fake slug | Missing tenant often **302 → www.bamboohr.com** (not 404). Following the redirect yields marketing HTML | Fail closed unless final URL stays on the same `{tenant}.bamboohr.com` and body has a `result` array envelope |
| List fields | Typical: `id`, `jobOpeningName`, `departmentLabel`, `employmentStatusLabel`, `location` / `atsLocation`, `isRemote`, `locationType`. **No** description, **no** posted date on the list | Listing: `title`, `apply_url` (`/careers/{id}`), `location_raw` (+ employment type when labelled). Do not invent remote from null `isRemote` |
| Detail | Optional `GET /careers/{id}/detail` (JSON) or HTML job page; description / date / pay live there | First reader PR: listing complete from `/careers/list` only; detail via **existing** job-page enrich within caps. If HTML detail is an empty SPA shell, a follow-on may add GET detail JSON — still GET-only, own small PR after capture evidence |
| Pagination | Industry notes: none; `meta.totalCount` should match `len(result)` in one response. **Provisional until cool-down** | Completeness: complete when `result` parsed and `len(jobs) == totalCount` (or totalCount absent and every row parsed). Incomplete if rows skipped or total mismatches. **Capture fallback:** if `/careers/list` is not a single-response `meta`/`result` JSON envelope (HTML despite JSON Accept, paging params required, or auth), **stop and revise the plan before coding** — do not invent POST or a second undocumented path in the reader PR |

### Repository pattern to mirror (Verified)

| Piece | Pattern |
| --- | --- |
| W-35 interface | `Reader` / `ListingResult` / `first_request` / `api_readers()`; probe → feed fetch → `admit_batch` |
| Closest sibling | **WorkableFeedReader** (board URL → GET JSON `first_request`, `source_type` `api`, marks weaker than claim, W-39 completeness from feed report) **plus Jobvite allowlist discipline** for Wave A tenants. Not an HTML `_WalkReader` (Jobvite/iCIMS): step F “needs JavaScript” means a plain HTML walk would admit 0 |
| Registration | New `BambooHRFeedReader` in `api_readers()` **after `WorkdayReader`, before `JsonApiReader`** (platform feed before generic JSON). Parse helpers under `crawler/plugins/bamboohr.py` (or next to other feed parsers) |
| Host budget | Each employer has its **own** subdomain (iCIMS-like). **Recommend no `budget_group` in the first reader PR** (per-host spacing + robots Crawl-delay only). Add `bamboohr` group later only if Live shows shared-edge 429s (own small PR) |
| Admission | Existing `admit_batch`; canary via `marks()` weaker than claim |
| Fixtures / tests | Verbatim Wave A `/careers/list` JSON under `tests/fixtures/bamboohr/`; unit tests mirror `test_ats_feed_readers.py` / Workable cases (eligible URL, allowlist, parse rows, completeness, marks, `api_readers` order, redirect-to-marketing refuse, **no network**) |
| Allowlist | First code PR: Wave A tenants only (`eastwestcenter`, `civilians`, `icct`). Expanding allowlist = follow-on after confirmed cool-down |

### Rejected alternatives

| Alternative | Why rejected |
| --- | --- |
| HTML-only Jobvite-style walk of `/careers` | Step F already classed these as needs-JS; General/Batch-4 style would 0-admit |
| Treat BambooHR as a W-38 “documented public job feed” | Role-survey N3: not a documented API. Still GET-only; recognition is host/path of the public widget, not a vendor OpenAPI claim |
| Invent POST / Open API key scope without §9 | Hard rule; stop and escalate if capture finds only that |
| Wave A = CLEAR Global (medium) or sign-in roots without `/careers` proof | Unconfirmed public listing shape |
| Dual-primary Evidence Action / WaterAid America / World Vision | Live other primaries or rejected tenants |
| Onboard SFCG or `www.bamboohr.com` | Closed / marketing |
| Build reader in the investigate chat | Operating conventions: plan approval first |
| Optional Jobvite Wave B in this stream | Held; out of scope |

### Out of scope (this plan’s build stream)

Taleo, Oracle, Cornerstone; Jobvite Wave B; Workday Pillar B/C; ReliefWeb Pillar B; own-site 0-insert detail-field cure; expanding step-E-only BambooHR tenants; frontend; production crawl of any BambooHR board without a later named approval.

---

## 1. Recognition and request shape

### 1.1 Recognition (never by organisation name)

1. Host gate: hostname matches `{tenant}.bamboohr.com` with `tenant` non-empty and **not** `www`.
2. Account allowlist for the **first reader PR:** `eastwestcenter`, `civilians`, `icct` only. Expanding the allowlist is a follow-on after a confirmed cool-down for that account (Wave B).
3. Listing path shapes accepted for the stored `careers_url` (normalised): `/careers`, `/careers/`. Reject `/login.php`, bare `/` that only signs in, job-detail `/careers/{id}`, `/careers/{id}/detail`, and non-allowlisted tenants.
4. **`first_request`:** `GET https://{tenant}.bamboohr.com/careers/list` with `Accept: application/json`.
5. **Claim** only when the body parses as JSON with a `result` array (empty array = recognised zero jobs — do not fall through to `JsonApiReader`). Marketing HTML after a cross-host redirect → no claim / fail closed.
6. **`marks()`** (canary, weaker than claim): BambooHR careers markers such as `"jobOpeningName"`, `bamboohr.com/careers`, or a `meta.totalCount` + `result` envelope — never the bare word “bamboohr” alone on an unrelated page.

### 1.2 Requests (GET only)

| Step | Request | Notes |
| --- | --- | --- |
| Robots | `GET https://{tenant}.bamboohr.com/robots.txt` | Shared fetch policy; AidJobsBot |
| Listing | `GET https://{tenant}.bamboohr.com/careers/list` | Via `first_request`; JSON Accept |
| Job detail | Existing enrich path on `https://{tenant}.bamboohr.com/careers/{id}` within crawl caps | Optional later: GET `/careers/{id}/detail` if capture shows HTML shell empty — still GET; own PR |

If capture shows the only complete catalogue is an undocumented POST or authenticated API: **stop**, record evidence, recommend a contract §9 decision — do not invent POST scope in the reader PR.

### 1.3 Parse fields (listing)

| Field | Rule |
| --- | --- |
| `title` | `jobOpeningName` trimmed |
| `apply_url` | Absolute `https://{tenant}.bamboohr.com/careers/{id}` |
| `location_raw` | From `location` / `atsLocation` city/state/country when present; else unset |
| `employment_type` | `employmentStatusLabel` when clearly an employment label; else unset |
| `is_remote` / modality | Do **not** trust null `isRemote` or opaque `locationType` alone; leave for enrich / modality rules |
| `deadline` / `posted_on` / `description` / pay | Unset on listing (not in list payload) |
| Completeness | See §2 |

---

## 2. Pagination and W-39 completeness

| Situation after capture | Completeness |
| --- | --- |
| `result` fully parsed; `meta.totalCount` present and `len(jobs) == totalCount` | **complete** (stop e.g. `all jobs read`) |
| `totalCount` absent; every `result` row became a candidate; no skip | **complete** |
| Some rows unparseable / skipped | **incomplete** (`read k of m`) |
| Body not the BambooHR envelope (marketing HTML, login page, empty non-JSON) | No claim / refuse — do not mark complete |
| Redirect final host ≠ source tenant host | Fail closed |

Absence expiry counts only when `listing_complete is True` (unchanged contract §6 / W-39).

---

## 3. Host-group budget

**First reader PR: no `budget_group`.** Each tenant is a distinct host (`{tenant}.bamboohr.com`), matching iCIMS. Per-host spacing and robots Crawl-delay still apply through the shared fetch policy.

Tighten later with `HOST_GROUP_LIMITS["bamboohr"] = (12, 60.0)` only if Live shows shared-infrastructure 429 pressure — own small PR.

---

## 4. Fixtures, tests, canary, probe

1. **Capture (ops, separate approval)** before coding against live JSON:
   - Robots-only GET for each Wave A host under AidJobsBot.
   - One GET of each Wave A `…/careers/list` with JSON Accept (and, optionally, one GET of `/careers` HTML to confirm the shell — not required for the feed fixture).
   - Optional alias/safety: one GET of a known-closed pattern is **not** required; do not hammer `www.bamboohr.com`.
   - Save verbatim JSON outside git (`raw-html/` / survey archive); commit fixture copies under `apps/backend/tests/fixtures/bamboohr/` in the reader PR.
   - If any Wave A list response is not the expected `meta`/`result` envelope, **stop** (see §0 listing-shape capture fallback); do not proceed to P2 against a different shape.
2. **Tests:** eligible URL / allowlist; parse fixtures (row counts, sample titles/links, totalCount completeness); empty `result`; marketing/non-JSON refuse; marks weaker than claim; `api_readers` order; **no network**.
3. **Canary:** `marks()` true on BambooHR envelope chrome when claim fails or admission drops all rows → existing canary path warns.
4. **Probe / Simulate:** no new admin UI; API probe already resolves `first_request` readers. Onboard with `source_type` **`api`**. Probe remains first-page-only (single list response is the whole catalogue).

---

## 5. PR split and sequence

| # | Deliverable | Approvals |
| --- | --- | --- |
| **P0** | This plan (docs) + ledger “Last verified” / How to resume + growth §7 BambooHR pointer | Plan approve + merge naming head. Independent **plan** review (large plan rule). Docs-only CI = Secrets. |
| **P1** | Cool-down capture for Wave A tenants (ops; no code) | Explicit capture approval. Fail closed on refuse/challenge. |
| **P2** | Reader code PR (`BambooHRFeedReader` + parse module + fixtures + tests + ledger/growth Done notes) | Covered by plan approve; independent **code** review (platform reader); merge naming head; then user confirms **Render Live**. **No W-40 onboard in P2.** |
| **P3** | W-40 Wave A onboard: East-West Center + CIVIC + ICCT | **Done** 4 December 2026 after Render Live on `a16565b` and onboard approval. Sources `d132ba58` / `b13cc73b` / `620c845d`; crawls `99f32631` / `db5c0c00` / `cc9f7f12`; +27 jobs; Package 4 `org_focus` in the records PR. |
| **P4** (optional later) | Confirm CLEAR Global / ActionAid BambooHR URL / sign-in→`/careers` unlocks; allowlist expand + onboard | Own investigate/confirm + approvals |

**Default after P0 merges:** start the **build in a new chat** (plan is large enough; handover = ledger + this file). Same chat only if the user explicitly asks to continue immediately after merge.

**Recommended Wave A onboard list (after P2 Live):**

| Organisation | `careers_url` | `org_type` | `source_type` |
| --- | --- | --- | --- |
| East-West Center | `https://eastwestcenter.bamboohr.com/careers` | `ingo` | `api` |
| Center for Civilians in Conflict | `https://civilians.bamboohr.com/careers` | `ingo` | `api` |
| International Council on Clean Transportation | `https://icct.bamboohr.com/careers` | `ingo` | `api` |

No fourth Wave A board. CLEAR Global / ActionAid / sign-in unlocks wait for Wave B.

---

## 6. Live success criteria (after P3, not this PR)

| Check | Pass |
| --- | --- |
| Probe | `api` / `bamboohr-feed` (or chosen reader name); admitted > 0 when the board has openings |
| First crawl | `ok` or designed `warn` with clear stop; **0** fetch-policy refusals solved |
| Listing | Prefer `listing_complete` true when `totalCount` matches; else incomplete with honest stop |
| Inserts | Found ≈ admitted inserts (UNjobs benchmark 10–11 per canary — live count will differ; empty board is a valid complete zero) |
| Dual-primary | No Evidence Action / WaterAid America / World Vision BambooHR source; no SFCG |

---

## 7. Ledger and growth updates

| When | Update |
| --- | --- |
| This plan PR | Ledger “Last verified” / How to resume: BambooHR plan drafted, awaiting approve; tip reconciled to `d41b0d8`; growth §7 BambooHR bullet points at this file |
| Reader PR merge | Done line for BambooHR reader; growth §7 marks reader Done, onboard pending |
| After onboard | Records PR: Live sources 51, +27 jobs, crawl ids, Package 4 org_focus (this PR) |

---

## 8. Recommendations (decided in this plan)

1. **Ship a GET-only `BambooHRFeedReader`** that maps stored `/careers` → `GET /careers/list` JSON — **not** an HTML walk, **not** a §9 POST, **not** claimed as a documented W-38 vendor feed.
2. **Wave A = East-West Center + CIVIC + ICCT** at their confirmed `/careers` URLs; allowlist those three tenants in the first code PR.
3. **Hold** CLEAR Global (medium), ActionAid (confirm BambooHR careers URL), and all sign-in-root orgs until after Wave A Live; **skip** SFCG.
4. **Reject dual-primaries** (Evidence Action Workable, WaterAid network, World Vision).
5. **No host-group budget** in the first PR (per-tenant hosts); add later only if 429s appear.
6. **Split reader PR from W-40 onboard** (same as Workday #260 / iCIMS #261 / Jobvite #322).
7. **Build in a new chat after this plan merges.**

No other product decisions are handed back: Taleo/Oracle/Cornerstone stay later in growth §7 order; ReliefWeb/Workday outreach stay on their own gates.
