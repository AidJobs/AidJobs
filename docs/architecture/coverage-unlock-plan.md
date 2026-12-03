# Coverage unlock plan

**Status:** plan approved 3 December 2026 (PR #310). **Pillar A Done** (PR #311 `8d0e29b` Live; Nature/WRI re-crawl Verified the same day: Nature 69/69 complete +50; WRI 22/22 complete +2; records PR #314). **Pillar D criteria + probe hook** shipping in this PR (full Workday HTML fallback reader still follow-on). ReliefWeb `appname` request **already sent**. Pillars B/C still open (C send gated; B waits on appname).  
**Growth §7 step 6 / decision 11 / W-41 part 2.**  
**Base tip when written:** `origin/main` = `4635659` (PR #309 records; after handover tip `25eb29f` / PR #308).  
**Hard rules (already decided):** honest crawler identity only (`AidJobsBot` + `care@aidjobs.co`); robots and refusals fail closed; no AidJobsSurvey crawl identity, no challenge solve, no IP rotate; direct-from-employer only; UNjobs = benchmark only. No production crawl, no jobs DB write, no employer email sent until separately approved.

**Path choice:** this file (`docs/architecture/coverage-unlock-plan.md`), not a ledger appendix. Same pattern as `location-coverage-plan.md` and `sector-coverage-plan.md`: a multi-pillar, multi-PR stream with its own approval gates. The ledger stays the tracker (one Done line + short W-notes); growth §7 gets a pointer when this plan merges. An appendix would bury the build sequence and force every later chat to dig through the ledger.

**User decisions this plan still needs (only these):**
1. Approve this plan (covers investigation record + building A/B/D as sequenced below; not outreach send, not live re-crawl, not merge of later code PRs).
2. Request the ReliefWeb `appname` from an official org email (Pillar B blocker).
3. Approve outreach text + recipient list before any send (Pillar C).
4. Merge approvals naming each head commit.
5. Explicit approval for Nature/WRI re-crawl after Pillar A is Live on Render.

---

## 0. Investigation notes (3 December 2026)

### Verified

| Claim | Evidence |
| --- | --- |
| `main` / `origin/main` at `4635659` (PR #309) after fetch; worktrees: main folder, `AidJobsGit-docs-g2-freeze` (open PR #307), employer-demo, ux-demo | `git fetch`; `git worktree list`; `gh pr list` |
| Leftover local branches `pr-299-head` and `records/pr253-sector-classifier` deleted; remote `records/pr253-sector-classifier` deleted (PR #254 was CLOSED, content superseded) | git / gh |
| `AidJobsGit-ux24` still has a full tree and is **not** a registered worktree — left alone | directory listing; no `.git` worktree link |
| Untracked `.cursor/*` investigation files present — left alone | `git status -sb` |
| Live Workday Wave A onboard (1 Dec): Nature Conservancy `f9c7b2f3` crawl `e52a005d` stop `total changed from 67 to 0` (20 found); WRI `6f6fcfe8` crawl `ed6eda6f` stop `total changed from 23 to 0` (20 found) | ledger Live sources; production notes |
| Workday Wave B MSF + PATH skipped: probe `Refused: robots.txt refused the crawler` | ledger |
| Contract §9 Workday POST: `*.myworkdayjobs.com` `/wday/cxs/{tenant}/{site}/jobs` only; body keys `limit`/`offset`/`searchText`/`appliedFacets`; `WORKDAY_POST_MAX_LIMIT = 20` in `contracts/outbound.py` | contract + Repository |
| W-41 part 1 (UN careers feed) Done; part 2 (ReliefWeb) still needs `appname` | ledger W-41 |
| Growth decision 11: ReliefWeb API v2 for discovery + feed only for orgs not crawled directly; one primary source; duplicate report; Apply → original advert | `growth-and-seo-plan.md` |
| ReliefWeb API requires approved `appname` on every URL; terms cover reuse; form needs official org email | `apidoc.reliefweb.int` (fetched 3 Dec 2026); survey |
| Unlock onboard Done (PR #305 / records); 47 live sources | ledger |
| User rejected identity workarounds (AidJobsSurvey for crawl, challenge solve, IP rotate) | handover + ledger Workday robots notes |

### Repository

| Claim | Evidence |
| --- | --- |
| `WorkdayReader.read` ( `crawler_v2/readers.py` ) keeps page-1 `expected`, then on later pages **stops** when `page_total != expected` — including when page 2 returns `total: 0` while still carrying jobs | lines ~763–765 |
| Page size fixed at `WORKDAY_PAGE_LIMIT = 20`; page cap 50; fixtures `page1.json`/`page2.json` both carry matching `total: 3` (happy path only) | `workday.py`, `tests/fixtures/workday/` |
| No test today for “page 2 total 0 with jobs still arriving” | `tests/test_workday.py` |
| Host group `workday` = 4 requests / 120 s | `HOST_GROUP_LIMITS` |
| Own-site 0-insert unlock cluster (ACTED, AVSI, Helvetas, MdM, Medair, MicroSave) kept active; detail-field follow-on recorded, not expanded here | ledger Production 3 Dec |

### Not verified (this chat — no production query / no live Workday POST)

| Claim | Note |
| --- | --- |
| Handover: Nature last crawl failed robots.txt HTTP 429; live jobs Nature 20 / WRI 23 (43 active) | Plausible given Wave A partial inserts + robots volatility; confirm on signed-in admin / read-only DB before Pillar A live re-crawl |
| Whether Nature/WRI page-2 bodies actually contain `jobPostings` with `total: 0` | Industry measurement (below) + Wave A stop messages strongly imply it; confirm with fixtures from saved capture or one approved robots-first POST after plan approval if capture missing |
| Current open counts on IRC / MSF / PATH / etc. boards | Survey UNjobs counts are benchmark only; real upside needs a later robots-allowed canary |

### Industry note (external, 2026 measurements — treat as design input, not AidJobs Verified)

Independent Workday CXS write-ups (voiddo, nexus-tools, Adderley Data, cleanfeeds, JobSweep; measured Sep–Nov 2026) agree: **`limit` max 20** (21+ → HTTP 400); **`total` is reliable on the first page**; **later pages often return `total: 0` while still returning `jobPostings`**; stop on empty / no-new / first-page expected / ~2000 cap — **do not treat later-page `total` as a catalogue change**. Raising `limit` or expanding the POST body is out of contract §9.

**Root cause of Nature/WRI partial crawls (Repository + industry note):** the reader's safety stop at `page_total != expected` fires on the designed Workday quirk (`0` on page 2), not on a real catalogue shrink. Fix: keep page-1 expected; ignore later-page total when jobs still arrive.

---

## 1. Pillar A — Workday pagination fix (code)

### 1.1 Goal

Complete Workday listings when page 1 states `total = N` and later pages return jobs with `total = 0` (or omit a trustworthy later total), without weakening real empty / refusal / cap stops.

### 1.2 In scope

1. Change only `WorkdayReader` paging logic (and Workday-specific tests/fixtures). Prefer not to change UNICEF/Sites “total changed” behaviour — that stop remains correct for HTML catalogues where every page restates the live total.
2. Keep `limit = 20` / `WORKDAY_POST_MAX_LIMIT = 20`. No UA change, no cookie/CSRF, no `appliedFacets` / `searchText` non-empty, no facet-split for the 2000 cap in this PR (record as follow-on if a tenant ever exceeds 2000 — none of the current aid cohort does in survey ranks).
3. Stop rules after the fix:

| Condition | Action |
| --- | --- |
| Page 1: `total` missing | Partial; stop `no stated total` (unchanged) |
| Page 1: `total == 0` and no jobs | Complete empty catalogue (unchanged) |
| Page 1: jobs ≥ expected | Complete (unchanged) |
| Later page: HTTP 401/403/429 or refusal/challenge | Stop; keep jobs so far; fail closed (unchanged) |
| Later page: unparsed body | Stop (unchanged) |
| Later page: `page_total` differs from page-1 expected **and** `jobPostings` empty / no new jobs | Stop; treat as true end or anomaly — prefer stop text that names empty/no-new, not “total changed … to 0” when the industry quirk is the cause |
| Later page: `page_total` is 0 or differs **but** new jobs arrive | **Continue**; keep page-1 `expected`; do **not** rewrite expected from later pages |
| Later page: empty `jobPostings` while `len(jobs) < expected` | Stop `empty page at offset …` (partial) |
| Later page: no new ids | Stop `no new jobs at offset …` |
| `len(jobs) >= expected` | Complete |
| Page cap 50 hit short of expected | Partial `page cap 50` |
| Mid-walk real shrink (later page returns fewer new jobs than needed and then empty) | Partial; never expire on incomplete (existing W-39 / contract) |

**Recommended stop-text change:** replace the Wave A message `total changed from N to 0` with continuing the walk; keep a `total changed from N to M` stop only when `M` is a **positive** integer different from `N` **and** the page adds no new jobs (or is empty) — so a genuine mid-walk shrink still fails closed without treating Workday’s `0` quirk as shrink.

### 1.3 Tests

1. New fixture `page2_total0.json`: shape of page 2 with `"total": 0` and ≥1 `jobPostings` (synthesised from existing PATH-shaped rows; no live fetch required to write the test).
2. Regression: page 1 total 23 / 67 style → page 2 total 0 with jobs → continues → complete when jobs cover expected (WRI-sized and Nature-sized cases).
3. Still stop on 429 mid-walk; empty page; no-new; unparsed; page cap.
4. Positive `total` change with empty page still stops (shrink / anomaly).
5. Existing `page1.json`/`page2.json` happy path stays green.
6. Optional: if `raw-html/workday-capture-2026-12-01` is present on the machine, derive a second fixture from Nature/WRI page-2 bodies; otherwise synthesised fixtures are enough for merge (live re-crawl is the production proof).

### 1.4 Out of scope (Pillar A)

- Changing crawler UA / contact / identity.
- Solving Cloudflare / robots 429.
- Raising POST `limit` or adding body keys (§9).
- Facet-splitting past 2000.
- Onboarding new Workday tenants (that is Pillar C success + robots allow + separate W-40 approval).
- Job-detail enrichment fill rates (list rows still thin on description/deadline until a later detail plan).

### 1.5 PR shape and approvals

| Gate | Who |
| --- | --- |
| Plan approve | User (this document) |
| Build branch | `crawler/workday-pagination-total0` in a new worktree from then-current `origin/main` |
| Independent review | Self-review + tests that fail on old code / pass on new (ledger: small low-risk). Escalade to short isolated review only if the diff touches `contracts/outbound.py` (it should not) |
| Merge | User names head SHA |
| Render Live | User confirms |
| Re-crawl Nature + WRI only | **Separate** explicit user approval after Live; signed-in admin; read-only guard for agent verification; no other sources |
| Records | Next docs PR after live check (ledger Live sources + W-41/Workday note) |

### 1.6 Live success criteria (Nature / WRI)

After approved re-crawl:

- Status `ok` (or `warn` only for unrelated canary notes), **not** stop `total changed from N to 0`.
- Found ≥ page-1 expected (within 1–2 if a job closed mid-walk); `listing_complete` true when found covers expected; `counted` per W-39 rules.
- No crawl lock left; 0 unexpected rejections spike.
- Upside estimate: Nature ~47 more list rows (67−20); WRI ~3 (23−20) — exact totals from that day’s page 1.

If robots 429 on Nature (or either tenant): stop; do not retry with another identity; record and hold that tenant for Pillar C / D.

---

## 2. Pillar B — ReliefWeb `appname` path (W-41 part 2)

### 2.1 Blocker (user action)

Request an `appname` via the form linked from [ReliefWeb API docs](https://apidoc.reliefweb.int/) using an **official organisation email** (not Gmail). Store the approved value as env/setting (`RELIEFWEB_APPNAME` or admin setting — pick one in the settings PR; **never commit**). Prefer Render env for production (same class as `AIDJOBS_CONTACT_EMAIL`). Local `.env` for survey step C and reader canaries.

**Recommended request copy (user sends):** organisation AidJobs; purpose “discovery of humanitarian job sources and a secondary job feed for organisations we do not crawl on their own careers sites”; preferred appname e.g. `aidjobs-reader`; website `https://www.aidjobs.co`; contact `care@aidjobs.co`.

Until the `appname` exists: **no ReliefWeb reader code that calls the network in CI**, and no production source. Docs/settings scaffolding may land first (below).

### 2.2 Design (growth decision 11 — unchanged)

1. **Discovery:** API v2 sources / job facets → which orgs post, how many (also unblocks survey step C).
2. **Feed:** only for organisations **not** already crawled as a primary AidJobs source.
3. **One primary source per organisation** — if the employer is later onboarded direct, ReliefWeb rows for that org are not the primary; duplicate report covers overlap; **nothing merged automatically**.
4. **Apply URL:** parse original advert from ReliefWeb `how_to_apply` (and documented link fields); use `reliefweb.int` URL **only** when that is the only public apply path.
5. **No HTML scrape of `reliefweb.int`** (AWS WAF challenge; terms). API host only, through the shared fetch policy (GET), honest identity.
6. Terms: re-check ReliefWeb Terms & Conditions in the reader PR body (content may belong to original sources; `appname` always sent).

### 2.3 Reader plan (when `appname` ready)

| Item | Choice |
| --- | --- |
| Recognition | Fixed API base `api.reliefweb.int` + configured appname; source `source_type` `api`; not by org name |
| Endpoints | `/v2/jobs` (feed) and discovery calls as documented; appname query param on every request |
| Host budget | New group `reliefweb` — start conservative (e.g. 2/60s); adjust only with evidence |
| Completeness | Prefer incomplete / not counted unless the API states a trustworthy closed total for the query; never expire on a partial ReliefWeb walk |
| Canary | `marks` on ReliefWeb JSON shape; warn if body loses jobs array / appname refused |
| Fixtures | Sanitised committed JSON under `tests/fixtures/reliefweb/` (no secrets, no personal contacts) |
| Duplicate report | Read-only admin or script listing RW apply URLs / titles that match an existing primary source’s org — report only |
| Onboard | Separate W-40 approval after Render Live; start with orgs that have RW jobs and **no** live AidJobs source |

### 2.4 PR split (recommended)

| PR | Contents | Depends |
| --- | --- | --- |
| B0 docs/settings | Setting name, placeholder docs, survey step C note that appname is still user-held; **no network reader** | Plan approved |
| B1 reader | `ReliefWebReader` + fixtures + tests + host budget + canary | Appname issued; B0 merged or same stream after |
| B2 onboard | Ops: probe → pending → activate → first crawl for a small canary set | B1 Live + user onboard approval |

If the user prefers one code PR after the appname arrives, skip B0 as a separate merge and put settings + reader together — **recommendation: B0 soon** so the setting name and “never commit appname” rule are fixed while waiting on ReliefWeb’s email.

### 2.5 Out of scope

- HTML crawl of reliefweb.int.
- Auto-merging duplicates.
- Using RW as primary when a direct employer source exists.
- Publishing **to** ReliefWeb (needs API key; not this product path).

---

## 3. Pillar C — Top-10 employer outreach (ops, not code)

### 3.1 Ranking method

Rank by **survey UNjobs count × blocked** (cannot complete a direct crawl today). UNjobs is benchmark only. Adjust with evidence: onboarded / partial / robots-gated.

**step-f-confirmed.csv Workday cohort (Repository), UNjobs count column:**

| Rank | Organisation | Board / careers URL | UNjobs (benchmark) | Status (Verified / Repository) | Expected upside |
| --- | --- | --- | --- | --- | --- |
| 1 | International Rescue Committee | `https://theirc.wd1.myworkdayjobs.com/External_Careers` | 671 | Blocked class: Workday robots 429 volatility (cool-down 30 Nov: many tenants 429; IRC not in the 4 allowed that day) | Very high if robots allow + Pillar A |
| 2 | Médecins Sans Frontières | `https://msf.wd3.myworkdayjobs.com/work-with-msf-ocg-hq-lhs` | 197 | Wave B skipped 1 Dec: robots refused | High |
| 3 | Room to Read | `https://osv-rtr.wd5.myworkdayjobs.com/RoomToRead` | 80 | Not onboarded; robots-gated class | Medium–high |
| 4 | FHI 360 | `https://fhi.wd1.myworkdayjobs.com/FHI_360_External_Career_Portal` | 57 | Not onboarded; robots-gated class | Medium |
| 5 | PATH | `https://path.wd1.myworkdayjobs.com/External` | 38 | Wave B skipped 1 Dec: robots refused | Medium |
| 6 | Bill & Melinda Gates Foundation | `https://gatesfoundation.wd1.myworkdayjobs.com/…` (from careers link) | 19 | Not onboarded; robots-gated class | Lower count, high profile |
| 7 | RAND Corporation | `https://rand.wd5.myworkdayjobs.com/External_Career_Site` | 24 | Not onboarded | Lower |
| 8 | The Global Fund | `https://theglobalfund.wd1.myworkdayjobs.com/External` | 18 | Not onboarded | Lower |
| 9 | Pew Charitable Trusts | `https://pewtrusts.wd5.myworkdayjobs.com/TrustsExternal` | 19 | Not onboarded | Lower |
| 10 | International Monetary Fund | `https://imf.wd5.myworkdayjobs.com/IMF` | 10 | Historically robots 429 under AidJobsBot | Lower count; keep for allowlist ask |

**Adjusted off the top-10 send list (recommendation):** Nature Conservancy and WRI — already live (partial until Pillar A). Ipas / Wellcome / NPA — next wave after top 10 if outreach works. **Do not substitute UNjobs HTML scrape** for counts.

**Also note:** MSF USA Greenhouse source is already live (`msfcareers`) — outreach for `msf.wd3` is the OCG/HQ Workday board, a different catalogue; say so in the email so they are not confused.

### 3.2 Draft email (from `care@aidjobs.co`)

**Subject:** Allowlisting AidJobsBot for your public careers site  

**Body (draft — do not send until user approves text + recipients):**

> Hello,[Name / Careers team]  
>  
> AidJobs ([https://www.aidjobs.co](https://www.aidjobs.co)) is a jobs index for international aid and development. We only read public vacancy listings that employers publish themselves, with an honest crawler identity:  
>  
> `AidJobsBot/1.0 (+mailto:care@aidjobs.co)`  
>  
> We honour `robots.txt` and stop on challenges or rate limits. We do not disguise the bot, solve bot challenges, or rotate IPs.  
>  
> Your organisation appears often in the sector’s hiring landscape, but our crawler is currently refused when it fetches `robots.txt` or the public Workday job search for:  
> `{board URL}`  
>  
> Could you either:  
> 1. Allowlist `AidJobsBot` (and our crawler IPs if you use a WAF allowlist — we can send the current egress details on request), or  
> 2. Point us to a documented public job feed or CSV you already publish for partners?  
>  
> We would list roles with a link back to your own advert (Apply goes to you). Happy to answer any questions.  
>  
> Thank you,  
> AidJobs  
> care@aidjobs.co  

### 3.3 Cadence and success criteria

| Step | Cadence |
| --- | --- |
| Batch 1 send | IRC, MSF (Workday), PATH — after user approves text + list |
| Wait | 10 business days |
| Batch 2 | Room to Read, FHI 360, Gates — if Batch 1 unreplied or partial |
| Batch 3 | RAND, Global Fund, Pew, IMF |
| One polite follow-up | +7 business days after each batch; then stop |

**Success (per employer):** written allowlist / feed URL / or robots starts allowing AidJobsBot on a spaced cool-down check → then **separate** W-40 probe → onboard approval (not implied by a reply alone).

**Failure:** no reply or explicit refusal → hold; optional Pillar D only if public HTML/JSON-LD is robots-allowed without solving challenges.

### 3.4 Approvals

- Plan approve includes **preparing** this list and draft (done here).
- **Sending** needs explicit user approval of final text + recipients (and confirmation Zoho/`care@aidjobs.co` is ready).
- Agent does not send mail; user sends (or asks the agent to open a draft only if a later chat is approved for that).

---

## 4. Pillar D — HTML / structured-data fallback criteria

**Status (this PR):** **criteria locked** + thin detection helper + Workday admin-probe hook. **Not in this PR:** a full Workday board HTML / JSON-LD listing reader, Activate of any fallback source, or production capture.

### 4.1 When it applies

CXS/ATS JSON (or Workday POST) is **refused** (robots 401/403/429, challenge, or policy stop), **but** a public careers HTML page or embedded `JobPosting` JSON-LD on the employer’s own host (or the Workday board HTML) is reachable with GET under AidJobsBot and robots allow that path.

### 4.2 Dual-path rules (locked)

1. **Prefer the structured platform reader** (Workday POST, Greenhouse feed, etc.) whenever it is allowed.
2. **Fallback path** only when the primary path is refused **and** all of:
   - robots explicitly allow the HTML (or JSON-LD) URL under AidJobsBot;
   - response is real HTML/JSON-LD, not a challenge body;
   - extraction yields vacancy-shaped rows with apply URLs on an allowed host;
   - one primary source per employer still holds (do not run RW feed + HTML fallback + Workday in parallel as three primaries).
3. **Hold (do not fallback)** when:
   - robots disallow HTML too;
   - only a browser challenge unlocks content;
   - the only apply path requires login;
   - JSON-LD is absent and general HTML admit rate is below a canary floor (hold if probe admits 0 of expected board count).
4. **Never** escalate to Playwright challenge solve, cookie farming, or alternate UA.
5. **Workday-specific:** board HTML / JSON-LD fallback is a **separate small reader or general+structured path**, still GET-only; it does not extend §9 POST. If HTML lists only the first page of cards, report incomplete; do not POST `/refreshFacet/`.
6. **Other failed/held sites** (Oxfam GB WAF, SmartRecruiters robots-forbid, Dayforce, etc.): same criteria; each host still needs its own W-40 probe approval before activate.
7. **Probe behaviour (this PR):** when a Workday board URL’s CXS/POST probe is refused, the admin probe may issue **one** GET of the same board URL (still through the fetch policy / robots / challenge refusal). It appends a plain-language **Fallback note** to the refuse message: JobPosting JSON-LD count / Workday board HTML marks / challenge / also-refused. A positive note is **not** permission to Activate — it only flags a candidate for the later HTML fallback reader + a fresh W-40 approval.
8. **Canary floor for a future reader:** Activate a fallback source only after a robots-allowed HTML capture shows JobPosting JSON-LD (or an approved dedicated GET reader) admitting ≥1 vacancy-shaped row with an allowed-host apply URL; SPA card marks alone without JSON-LD stay **hold**.

### 4.3 Relation to own-site 0-insert cluster

ACTED / AVSI / Helvetas / MdM / Medair / MicroSave detail-field follow-on stays a **referenced** follow-on (ledger). Do not expand it inside Pillar D unless a build chat finds the same dual-path rules unblock those hosts; default remains “job-page field cure” under the existing general reader.

### 4.4 Code shipped here / follow-on

| Piece | This PR | Later |
| --- | --- | --- |
| Criteria (4.1–4.2) | Done | — |
| `crawler_v2/fallback_detect.py` (JobPosting JSON-LD count, Workday board HTML marks, probe note) | Done | — |
| Admin probe hook on Workday CXS refuse → one board GET + Fallback note | Done | — |
| Full Workday board HTML / JSON-LD listing reader | No | After one robots-allowed HTML capture + separate build approval |
| Live Activate of MSF/PATH/IRC (or any) via fallback | No | Robots allow (or outreach) + W-40; prefer CXS when allowed |

**Shipped as D follow-on after A** (preferred shape from the plan).

---

## 5. Ordered build sequence (after plan approval)

| Order | Work | Type | Depends |
| --- | --- | --- | --- |
| 0 | User approves this plan | Gate | — |
| 1 | **Pillar A** code PR (pagination) | Code | 0 |
| 2 | Merge A → Render Live → **user-approved** Nature/WRI re-crawl → records | Ops + docs | 1 |
| 3 | **Pillar D** criteria (+ thin detection helper + Workday probe hook) — **this PR**; full HTML fallback reader only if a held Workday tenant has robots-allowed HTML | Docs/code | 0; after A (preferred) |
| 4 | User requests ReliefWeb `appname` (can start in parallel with 1) | Ops | 0 |
| 5 | **Pillar B0** settings/docs (optional early); **B1** reader when appname arrives | Code | 4 |
| 6 | **Pillar C** — user approves email → send batches; onboard only after allow/feed + W-40 | Ops | 0; stronger after 2 so IRC/etc. pagination is ready |
| 7 | Update ledger + growth §7 status when **this plan PR** merges; again after each pillar Done | Docs | each merge |

**Parallelism:** at most two code streams (ledger). Recommendation while A builds: user sends ReliefWeb appname request; agent may draft B0 docs-only in the second stream **or** keep the second stream free for public-filter Packages B–E if the user prioritises UX — **recommend A first for immediate Nature/WRI job upside**, B0 docs-only only if appname request is in flight.

**Not in this sequence without new approval:** production crawl of new tenants; facet-split Workday; Oracle POST; Jobvite/BambooHR/Taleo readers; own-site detail-field mega-PR.

---

## 6. Approval gates checklist (every scenario)

| Scenario | Allowed only when |
| --- | --- |
| Investigate (this chat) | User already approved |
| Merge this plan PR | User names head commit |
| Build Pillar A / D / B code | Plan approved |
| Merge any code PR | User names that head |
| Nature/WRI re-crawl | Pillar A Live + explicit crawl approval |
| New Workday Activate | Robots allow on the day + W-40 probe + onboard approval |
| ReliefWeb network calls in prod | Appname set on Render + reader Live + onboard approval |
| Employer email send | User approves final text + recipients |
| Challenge solve / UA spoof / IP rotate | **Never** |
| Commit `appname` or secrets | **Never** |

---

## 7. Ledger / growth updates when this plan merges

In the same docs PR as this file:

1. Ledger “How to resume” / open work: Coverage unlock plan **awaiting approval** → after merge **plan recorded**; next build = Pillar A.
2. Short W-41 note: part 2 path specified in `coverage-unlock-plan.md`; still blocked on `appname`.
3. Growth §7 step 6 bullet: pointer to this plan; Nature/WRI pagination follow-on named.
4. No code Done lines until A/B/D merge.

---

## 8. Rejected alternatives (recorded)

| Idea | Why rejected |
| --- | --- |
| Crawl as `AidJobsSurvey` | User rejected; W-34 honest identity |
| Solve Cloudflare / rotate IP | User rejected; fail closed |
| Raise Workday `limit` above 20 | §9 + measured HTTP 400 |
| Non-empty `appliedFacets` / facet-split in Pillar A | Useful later for 2000 cap; not needed for Nature/WRI; would widen §9 body interpretation |
| ReliefWeb HTML scrape | Challenge + terms; decision 11 is API |
| Auto-merge RW with employer sources | Identity rules; decision 11 duplicate report only |
| Put full plan only in ledger appendix | Too large; wrong tool for multi-PR sequencing |
| UNjobs as a crawl source | Terms; benchmark only |

---

## 9. Stop line for this docs PR

Investigation complete; plan written. **No code. No crawl. No email.**  
Ask the user to approve the plan, then (separately) merge this docs PR naming the head commit. After plan approval, open Pillar A in a new chat/worktree from updated `origin/main`.
