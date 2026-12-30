# Per-job check trial and plan (30 December 2026)

**Status: approved by the owner on 31 December 2026, with changes.** This file records the findings of the trial for decisions 2 and 3 in `job-freshness-decisions-2026-12-30.md`, the contract amendment and the build plan. Sections 7 and 8 are approved with the changes listed at the top of each, and all six decisions in section 10 are accepted. Of section 9, only the contract text is approved; the rest is a proposed design. The amendment is applied in `aidjobs-migration-contract.md`, effective when that record merges. Today's D-7 rules stay in force until switch-on. Sections 1 to 6, 11 and 12 are the trial record of 30 December, unchanged apart from two dated notes in sections 2 and 5; the 22 January date in section 1 is replaced by the schedule in section 8.

Investigation for the owner's decisions 2 and 3 of 30 December 2026 (evening). No code changes and no database writes. Code read from `main` at `72ca124c` (C-7). Database snapshot 15:16 UTC; fetches 15:24–15:40 UTC.

## 1. Summary

- **The per-job check works for most systems.** A generic classifier written before any fetch called none of 84 known-open jobs closed and recognised 37 of 51 known-closed jobs. Today's probe called 32 of those 51 "ok".
- With four added rules, 48 of 51 known-closed jobs were recognised and 1 was called open. Those rules were fitted on the same sample, so that figure is optimistic.
- Of 39 long-unseen open jobs, 14 are still open (all British Red Cross), 18 are closed and 7 can't be told. Of the 8 hidden jobs outside iCIMS, 7 are closed and 1 can't be told. Global Energy Monitor's hidden job and both stale ICARDA jobs are closed.
- UN Careers (427 open jobs, all with deadlines) cannot be checked per job. Its jobs follow the can't-tell path.
- **Recommendation:** build it, keep 7 / 14 / 30 days, add one column and one small daily log table, cap at 200 checks a day, brake at 40 removals a day or 80 in seven days, and switch on 22 January 2027.
- Jobs on hosts that keep refusing us, or that allow only a few checks a day, count as can't tell from the third such day. Jobs skipped by the ordinary cap are never hidden.
- An emergency stop puts the rule on hold. If switch-on slips, D-7 keeps running, with a checkpoint on 15 January.
- Section 7.1 lists every point where the plan goes beyond decision 2.
- Expected load is 5–30 checks a day now and 50–300 at 25,000 jobs, with occasional bursts.
- **Requests used: 255 of 400.** Nothing was left on the server.

## 2. Current state

| Measure (15:16 UTC) | Count |
|---|---|
| Open jobs | 2,383 (915 with a deadline, 1,468 without) in 118 sources |
| Open jobs unseen over 7 days | 37 (11 without a deadline) |
| Open jobs unseen over 14 days | 20 |
| Jobs hidden by D-7 | 60 (52 iCIMS with deadlines, 8 others without) |
| Other suppression on active rows | 16 admin (UNICEF), 15 "Source deleted" |
| Sources with no counting crawl in 14 days | 8 sources, 546 open jobs |
| Rows with `last_checked_at` or `link_status` set | 0 of 5,999 |

A recount at 15:50 UTC gave 2,388 open jobs; the unseen and hidden counts were unchanged.

### The mail's still-hidden count

The claim is **true in the code and affects no rows today**.

- `DAY_COUNTS_SQL` in `contracts/d7.py` computes `unread_suppressed_open` from `deleted_at`, `deleted_by = 'system'` and `deletion_reason = 'D-7 unread source'`, with no `status` filter. `format_d7_mail_lines` prints it as "Unread-source suppress (still hidden)".
- `DEADLINE_WHERE` in `contracts/expiry.py` covers hidden rows, and `EXPIRE_BY_DEADLINE_SQL` leaves `deleted_at` in place. A hidden job whose deadline passes therefore stays in the count. (`EXPIRE_SHELF_GONE_SQL` does clear the marker.)
- Now: 60 counted, 60 still active, 0 expired. The first affected row will be SOS Children's Villages' "FACE -TO - FACE FUNDRAISING OFFICER" (deadline 2 January 2027), counted wrongly from the 3 January pass. It is the only hidden job with a deadline before February.
- `UNSUPPRESS_SOURCE_SQL` also has no status filter, so a later successful read would clear the marker on such expired rows and report them as updated.
- Recommendation: add `AND status = 'active'` to that count in its own small PR on 4 January.
- 31 December 2026: this fix is folded into build PR 4 (section 8, "Approved changes").

## 3. Sources by hiring system and sampling

Grouped by the source's careers address, then by the shape of its apply URLs. "Closed 21d" counts jobs expired by absence in the last 21 days and not seen since.

| System | Sources | Open | Hidden | Closed 21d | Sampled sources |
|---|---|---|---|---|---|
| Greenhouse | 51 | 687 | 2 | 229 | AbilityPath, Climate Cabinet, Democracy Forward Foundation |
| UN Careers | 1 | 427 | 0 | 0 | United Nations |
| Workable | 23 | 282 | 1 | 74 | 1-StopAsia Fund, Cuso International, The Halo Trust |
| Sites engine | 2 | 211 | 0 | 22 | UNICEF, World Vision Australia |
| SuccessFactors | 6 | 194 | 0 | 25 | British Council, CEB, EBRD |
| Lever | 13 | 133 | 2 | 47 | Donor Network West, Lucas Museum, Mission Graduates |
| Workday | 2 | 101 | 0 | 81 | Nature Conservancy, World Resources Institute |
| BambooHR | 13 | 89 | 3 | 16 | East-West Center, ICCT, Textile Exchange |
| Teamtailor | 2 | 67 | 0 | 0 | CDP Worldwide, IMPACT Initiatives |
| Jobvite | 2 | 57 | 0 | 13 | Earthjustice, Prosper Global |
| Cornerstone | 2 | 53 | 0 | 7 | Première Urgence Internationale, Project Hope |
| Eploy | 1 | 28 | 0 | 0 | British Red Cross |
| JazzHR | 1 | 22 | 0 | 6 | Last Mile Health |
| Taleo | 1 | 10 | 0 | 0 | Vital Strategies |
| Personio | 1 | 10 | 0 | 2 | Technopolis Group |
| Ashby | 1 | 6 | 0 | 3 | The Agency Fund |
| Breezy | 1 | 3 | 0 | 0 | MAP International |
| Other HTML | 2 | 3 | 0 | 0 | Amazima Ministries, ICBA |
| iCIMS | 3 (paused) | 0 | 52 | 5 | Not sampled (offline) |

Oracle (AGRA) has no open or absence-closed jobs. Oxfam GB is paused with no open jobs and was skipped.

Sampling rules:
- **Known-open:** seen in the source's latest crawl, within 4 days, deadline after 31 December. Picked by a hash of the id, spread over at most 3 sources per system.
- **Known-closed:** expired during a counting crawl that expired jobs, before any deadline, and not seen since. Newest first. 29 whose URL and 27 whose title matched a live job were left out. The sampled closures date from 12 to 28 December.
- **Sites engine:** 4 samples planned for UNICEF and 2 for World Vision Australia, because the firewall challenges after a few requests. World Vision Australia is read by the general reader but runs the same engine, so it is grouped here. Both of its known-open samples were skipped.
- **Greenhouse:** 3 page fetches and 2 single-job API fetches per sample. The API is the request the reader already makes.
- **Cornerstone:** the reader's detail GET, after one GET of the listing page for its anonymous token. The token was not stored.
- **Workday:** the public apply URL. The reader makes no detail request.
- **ICARDA:** its two stale jobs were 6.9 days unseen and were included because the owner named ICARDA.

## 4. Fetching

| Item | Count |
|---|---|
| HTTP requests in total | **255** (run 1: 248, run 2: 7) |
| robots.txt | 33 |
| Redirect hops | 32 |
| Cornerstone listing pages for the token | 2 |
| Items fetched | 188 of 193 planned |
| Hosts | 31 |

All requests were GETs through `contracts.outbound.fetch_url`, one at a time, with the crawler's robots check, 5-second host spacing, shared host-group budgets and a further 1-second gap. Every hop was counted at `outbound._hop`. The script was piped over ssh, ran under `nice -n 15` and streamed compressed pages back.

Hosts stopped after a refusal:
- `wri.wd501.myworkdayjobs.com`: HTTP 429 with a Cloudflare challenge on the third page.
- `jobs.unicef.org` and `careers.worldvision.com.au`: HTTP 202 AWS WAF challenge on the fourth page. The crawler had read World Vision 37 minutes earlier.

Five planned samples were skipped as a result. Run 2 replaced the three unfetched WRI closed samples with Nature Conservancy jobs and added one more open job there. That gives six Workday open fetches, of which five returned a page.

## 5. Classifier

### Generic (written and frozen before fetching)

1. 404 or 410 is closed. Refusals, challenges, 5xx, other statuses and fetch errors are can't tell.
2. A redirect to an error address is closed. A redirect to a listing or home page that drops the job id is closed. A redirect to login or maintenance is can't tell. Any other redirect is open only with a single matching JSON-LD job.
3. Closed phrases in English, French and Spanish are searched across the whole visible text and take priority over a title match.
4. Open requires the stored title, loosely matched, in JSON-LD, the page title, `og:title`, `h1`, the first three subheadings, or a JSON title field.
5. Anything else is can't tell, including pages under 400 characters.

Reading the whole page matters: 158 of 188 responses exceeded 8,000 bytes, and the five closed phrases found sat between characters 23,000 and 42,000.

### Added rules (fitted on run 1)

- **Cornerstone:** `requisitionStatusId` 3 or 4 is closed; 2 with a matching title is open; anything else is can't tell. `allowApply` was true even on closed jobs.
- **Workday:** `postingAvailable: false` with no JSON-LD job is closed.
- **Lever:** a page that looks open but carries `noindex` is can't tell.
- **Superseded duplicate (all systems):** if another open row of the same source has the same employer job id or the page's canonical URL and was seen later, the older row is closed.

### Results

Each cell is open / closed / can't tell.

| System | Generic, known-open | Generic, known-closed | With rules, known-open | With rules, known-closed |
|---|---|---|---|---|
| Greenhouse | 5 / 0 / 0 | 0 / 5 / 0 | 5 / 0 / 0 | 0 / 5 / 0 |
| UN Careers | 0 / 0 / 5 | – | 0 / 0 / 5 | – |
| Workable | 5 / 0 / 0 | 0 / 5 / 0 | 5 / 0 / 0 | 0 / 5 / 0 |
| Sites engine | 2 / 0 / 0 | 0 / 1 / 1 | 2 / 0 / 0 | 0 / 1 / 1 |
| SuccessFactors | 5 / 0 / 0 | 0 / 4 / 1 | 5 / 0 / 0 | 0 / 5 / 0 |
| Lever | 5 / 0 / 0 | 1 / 4 / 0 | 5 / 0 / 0 | 0 / 4 / 1 |
| Workday | 5 / 0 / 1 | 0 / 0 / 5 | 5 / 0 / 1 | 0 / 5 / 0 |
| BambooHR | 5 / 0 / 0 | 0 / 5 / 0 | 5 / 0 / 0 | 0 / 5 / 0 |
| Teamtailor | 5 / 0 / 0 | – | 5 / 0 / 0 | – |
| Jobvite | 5 / 0 / 0 | 0 / 5 / 0 | 5 / 0 / 0 | 0 / 5 / 0 |
| Cornerstone | 5 / 0 / 0 | 5 / 0 / 0 | 5 / 0 / 0 | 1 / 4 / 0 |
| Eploy | 5 / 0 / 0 | – | 5 / 0 / 0 | – |
| JazzHR | 5 / 0 / 0 | 1 / 4 / 0 | 5 / 0 / 0 | 0 / 5 / 0 |
| Taleo | 5 / 0 / 0 | – | 5 / 0 / 0 | – |
| Personio | 5 / 0 / 0 | 0 / 2 / 0 | 5 / 0 / 0 | 0 / 2 / 0 |
| Ashby | 5 / 0 / 0 | 0 / 2 / 0 | 5 / 0 / 0 | 0 / 2 / 0 |
| Breezy | 3 / 0 / 0 | – | 3 / 0 / 0 | – |
| Other HTML | 3 / 0 / 0 | – | 3 / 0 / 0 | – |
| **Total** | **78 / 0 / 6** | **7 / 37 / 7** | **78 / 0 / 6** | **1 / 48 / 2** |

Today's `classify_probe` on the same responses: 83 of 84 open jobs "ok" and 1 inconclusive; of 51 closed jobs, 18 `hard_404`, 32 "ok" and 1 inconclusive. It missed every closed Workable, SuccessFactors, Workday, BambooHR, Jobvite and Cornerstone sample.

### How each system shows a closed job

| System | Open evidence | Closed evidence |
|---|---|---|
| Greenhouse | Heading or API title | Redirect to `?error=true`; API 404 |
| Workable | Heading | Redirect to `/{account}/?not_found=true` |
| Sites engine | JSON-LD | 404 |
| SuccessFactors | Heading | "Sorry, this position has been filled." |
| Lever | JSON-LD | 404 |
| Workday | JSON-LD | `postingAvailable: false` |
| BambooHR | `og:title` (body is empty) | Redirect to `/careers` |
| Teamtailor | JSON-LD | 410, or "This position is no longer active" (from unseen jobs) |
| Jobvite | JSON-LD | Redirect to `/careers/{account}/jobs?error=404` |
| Cornerstone | Status 2 and title | Status 3 or 4 |
| Eploy | JSON-LD | Redirect to `/vacancies/vacancy-not-found.aspx` (from unseen jobs) |
| JazzHR | JSON-LD or heading | 410 |
| Personio, Ashby | JSON-LD | 404 |
| Taleo, Breezy, Other | JSON-LD or heading | Not observed |

### Every wrong or undecided answer

Wrong answers (the opposite verdict):

| # | System, job | Label | Generic | With rules | Which looks wrong |
|---|---|---|---|---|---|
| 1 | Cornerstone, Project Hope, "Supply Chain Officer - Logistics" | closed | open | closed | Generic classifier. The API still returns the title; status 4. |
| 2 | Cornerstone, Première Urgence, "Stagiaire Communication Création graphique et audiovisuelle" | closed | open | closed | Generic classifier (status 3). |
| 3 | Cornerstone, Première Urgence, "Human Resources Coordinator" | closed | open | closed | Generic classifier (status 3). |
| 4 | Cornerstone, Première Urgence, "Assistant.e Voyages" | closed | open | closed | Generic classifier (status 3). |
| 5 | Cornerstone, Première Urgence, "Référent EHA" (req 1876) | closed | open | open | Probably the classifier, unresolved. Status 2, but 12 complete crawls since 18 December omitted it. Likely withdrawn from the careers site while the requisition stays open. |
| 6 | JazzHR, Last Mile Health, "MERL Specialist" | closed | open | closed | Label. The vacancy is open under the new title "MERL Specialist (Ghana or USA)", stored as a newer row. |
| 7 | Lever, Donor Network West, "Organ Preservation Coordinator I" | closed | open | can't tell | Ambiguous. The page is complete with an Apply button but marked `noindex`, and it left the listing. It looks like an unlisted posting. |

Can't-tell answers:

| System, job | Label | Generic | With rules | Cause |
|---|---|---|---|---|
| SuccessFactors, CEB, "Monitoring Manager/ Responsable Suivi des Projets" | closed | can't tell | closed | Label. Retitled "… Responsable de Suivi", same job id, newer row. |
| Workday, Nature Conservancy: "Principal Gifts Officer", "Regional Lead, High Seas, Micronesia", "Senior Finance Analyst", "Senior HR Manager", "Magazine Designer" | closed | can't tell | closed | Generic classifier cannot read the empty shell. |
| Workday, WRI, "Waste Data Digitalization and Interoperability Coordinator" | open | can't tell | can't tell | Refused (429). Correct handling. |
| Sites engine, UNICEF, "National Consultant – Engineering Technical Assistance … #597515" | closed | can't tell | can't tell | Challenged. Correct handling. |
| UN Careers: "LOGISTICS ASSISTANT", "Evaluation Specialist", "Programme Officer, Partnerships", "Child Protection Officer", "French Interpreters … Vienna - IN1" | open | can't tell | can't tell | Empty application shell. Correct handling. |

### Overfitting and limits

- The generic results are the fair estimate. Its phrase list was written from general knowledge and the existing probe's markers.
- All four added rules were fitted after seeing run 1. The Cornerstone, Lever and duplicate rules have no independent test.
- The Workday rule was frozen before run 2 and held on 3 more closed jobs and 1 open job, all from the same employer. Every closed Workday sample is from Nature Conservancy.
- The two closed Ashby rows share one URL, so there are 50 distinct closed pages.
- Six systems had no closed sample. Teamtailor and Eploy closures were seen only among unseen jobs. UN Careers, Taleo, Breezy and other HTML sites remain unobserved, as do Oracle and iCIMS, which were not sampled.
- At most three employers per system were sampled. Zero false closures in 84 open jobs is still compatible with a true rate of a few percent.
- Sampling kept to five per system, with no separate holdout set. The report-only week supplies one.

### Exploratory endpoints (each would need approval)

Owner decision, 31 December 2026: neither endpoint is used.

- **BambooHR** `/{id}/detail`: 5 of 5 correct. Not needed, because the apply page already works.
- **UN Careers** `/api/public/opening/jo/{id}/en`: returned the job, its status and end date, with the message "Updated the view count successfully." The trial stopped after one request because each call changes the UN's counter. `careers.un.org/robots.txt` serves the application shell, so there are no robots rules. Recommendation: do not use it.

## 6. Unseen and hidden jobs

Counts are open / closed / can't tell with the added rules.

| Source | System | Why unseen | Result |
|---|---|---|---|
| British Red Cross | Eploy | Only the first listing page is read | 14 / 2 / 0. All 14 open jobs close by 6 January, 7 of them on 31 December. |
| IMPACT Initiatives | Teamtailor | RSS feed never counts | 0 / 8 / 0 |
| United Nations | UN Careers | Feed never counts | 0 / 0 / 6 |
| World Vision Australia | Sites engine | Listing has no recognised total | 0 / 3 / 1. One closure is a superseded duplicate. The undecided page was challenged; it returned 404 in the 29 December probe. |
| American Flood Coalition | Greenhouse | Half-match lock since 19 December | 0 / 2 / 0 |
| ICARDA | Workable | Empty listing, then half-match lock | 0 / 2 / 0 |
| Recidiviz | Greenhouse | One counting crawl since; custom 7-day interval | 0 / 1 / 0 |
| **Unseen total (39)** | | | **14 / 18 / 7** (generic 15 / 17 / 7) |
| Common Future | Lever | Empty listing | 0 / 1 / 1 |
| C4ADS, News Revenue Hub | Greenhouse | Empty listing | 0 / 2 / 0 |
| Greenbelt Alliance | Workable | Empty listing | 0 / 1 / 0 |
| Luminate, Global Fund for Women | BambooHR | Empty listing | 0 / 2 / 0 |
| Global Energy Monitor | BambooHR | Only an unadmitted row remains | 0 / 1 / 0 |
| **Hidden total (8)** | | | **0 / 7 / 1** (generic 1 / 7 / 0) |

The undecided Common Future job, "Chief Financial and Operating Officer", is another unlisted Lever page.

**Global Energy Monitor:** "Researcher (Chinese/English fluency) - Remote" (`/careers/124`) is **closed**. The page redirects to `/careers` and the exploratory detail request returned 404. It was last seen 18 December and hidden 26 December. Since 22 December the listing holds one row the crawler does not admit, so no crawl counts as a successful read.

**ICARDA:** "Terbol Research Station & Beirut Office Administrator" (`334DFE26EC`) and "(Research Associate) Feed System Innovation" (`84A6C3BC07`) are both **closed**, redirecting to `/icarda/?not_found=true`. Both were last seen 23 December. The listing was empty on 25 and 26 December. From 29 December it holds one new job, which matches fewer than half of the active jobs, so absence expiry is locked. The per-job check would clear both on day 7.

Applied to today's snapshot, the trial's rules would remove 25 jobs and hide 3. The narrower duplicate rule in 8.3 removes 24.

## 7. Contract section 6 amendment (approved 31 December 2026)

**Approved changes and notes (31 December 2026).** The owner's approval of that day is the separate written decision contract section 6 requires.

- The recommendations in 7.1 are accepted. 7, 14 and 30 days stay.
- 7.2, 7.3 and 7.4 are applied to `aidjobs-migration-contract.md` word for word, changing only the decision date to 31 December 2026. The quoted text below is kept as drafted, with 30 December 2026; the applied text carries 31 December 2026.
- The two search-order edits quoted in section 9 are applied in the same amendment, with the same date change, so the later search-order build needs no contract edit.
- The same amendment corrects the Workday example in contract §9: the words " and Church World Service's" were removed from "(`/recruiting/{tenant}/{site}`; for example WFP's and Church World Service's)".
- The related edits in 7.5 are made in the same pull request. The date in the 7.5 text is changed to 31 December 2026.

### 7.1 Beyond decision 2

Each row adds to or narrows the owner's wording, or did so in the first draft. The text in 7.2–7.4 follows the recommendation.

| # | Addition or narrowing | Recommendation and reason |
|---|---|---|
| 1 | UN Careers jobs are can't tell without a fetch, outside the cap | **Keep, for UN Careers only.** Every UN page tried was an empty shell. If the feed breaks, up to 427 jobs reach day 14 together and trip the brake; 249 of them run over 14 days. |
| 2 | Jobs on refusing or tightly capped hosts wait two days, then count as can't tell without a fetch from the third | **Keep** (8.4). Without it those jobs could stay visible indefinitely. |
| 3 | Expiring a never-hidden job directly at 30 days | **Dropped.** It is hidden first, as 2c reads, and expires on the next day's check. |
| 4 | Hiding and expiry wait for that day's verdict | **Keep**, so cap-skipped jobs are safe. An extra check on day 30 removes the delay. |
| 5 | Expiry clears this rule's own hiding | **Keep.** Otherwise a returning job stays hidden. The job shows the usual 30-day closed page. |
| 6 | `URL_UPDATED` when a hidden job returns | **Keep.** D-7 restores already send it. |
| 7 | D-7 returns automatically when the rule is stopped | **Dropped.** `hold` replaces it; returning to D-7 needs an approved PR. |
| 8 | Later adjustment of 7, 14 and 30 days | **Dropped.** The values are fixed here; a later change is a new amendment. |
| 9 | The brake counts hides, stops all removals, also looks back 7 days, and can be released by a dated allowance | **Keep** (8.5). |
| 10 | Outage gate and a per-job requirement for a recent crawl attempt | **Keep** (8.6). |
| 11 | Superseded copies count as closed | **Keep**, narrowed to identifiers defined per system. |
| 12 | Up to 3 control fetches a day and, in the report-only week, up to 40 validation fetches a day of jobs that are not due | **Keep.** They prove the network is up and test the rules. |
| 13 | "3 days" in the mail means 78 hours and includes paused sources | **Keep** (8.11). |
| 14 | Unvalidated systems close a job only on 404 or 410 | **Keep** until each system is validated. |

### 7.2 Mark the D-7 block and amend the search-engine bullet

In section 6, immediately after the D-7 opening paragraph ending "Implementation is its own approved build (not this documents-only change).", insert:

> **Superseded on switch-on.** The three bullets below ("Working end (no deadline)", "Re-check at working end", "Unread source (N days)") and the amendment of 17 December 2026 stay in force until the per-job confirmation rule below is switched on. From that moment they are replaced by it, also while that rule is on hold. The definition of a successful read is kept for crawl restore, outage detection and reporting. They apply again only through a separately approved change.

In the "Search engines" bullet, replace "when a job is expired or D-7-suppressed, the finish / daily path schedules **`URL_DELETED`** (same notify path as today's expiry)." with "when a job is expired, D-7-suppressed or hidden by the per-job rule, the finish / daily path schedules **`URL_DELETED`** (same notify path as today's expiry); when a hidden job returns, it schedules **`URL_UPDATED`**."

### 7.3 Insert the new rule

Immediately after the bullet "- **Unchanged:** existing absence (≥2 counting runs / 24 hours) and deadline rules; expiry still never hard-deletes a row." and before "Gate 6 without that approval…", insert:

> **Amendment (per-job confirmation), decided by the user on 30 December 2026, effective when the user explicitly approves merging this record.** This is the separate written decision this section requires; the 14 and 30 days below serve as its consecutive-missing threshold. It sits beside the absence and deadline rules above, which are unchanged, and replaces D-7's working end, its re-check and its unread-source suppression from the day it is switched on. It takes up the scheduled apply-link check and expiry on soft-404 pages for unconfirmed jobs only, apart from the control and validation fetches named here.
>
> - **No age limit:** a job without a deadline is never expired or hidden because of its age. No working end date is used.
> - **Confirmation:** a job is confirmed when a crawl sees it (`last_seen_at`) or when a per-job check confirms it open. Its last confirmation is the later of the two. A per-job confirmation is stored separately and never changes `last_seen_at`. Days are UTC calendar days.
> - **Scope:** every open job, with or without a deadline, whose last confirmation is at least **7 days** old is checked on its own, whatever the cause (an unreadable or paused source, an empty or partial listing, the half-match rule). Jobs suppressed by an administrator or for any other reason, and jobs of deleted sources, are never touched.
> - **The check:** one GET through the fetch policy (§9) of the job's apply URL, or of the per-job detail GET its reader already makes, with the one listing GET that Cornerstone needs for its token or that confirms a Greenhouse board still exists. Any other address needs its own fetch approval. The whole response is read. The check writes no job content and admits no job.
> - **Verdicts:** *open* only with evidence of that job in the response's posting data, page title or main heading; HTTP 200 alone is never open. *Closed* on HTTP 404 or 410 and, for a validated system, on a redirect to an error, listing or home page that drops the job, a closed notice, or the system's own closed status. Everything else is *can't tell*. A validated system is one listed in code after its closed pages have been observed and tested. UN Careers, whose pages are empty shells, is can't tell without a fetch; adding another system to that list needs the user's recorded decision.
> - **Superseded copy:** on a validated system or UN Careers, when another open, visible job of the same source has the same employer job identifier, as defined for that system in code, and was seen later and within the last 7 days, the older copy counts as closed. This is tested before any fetch.
> - **Open:** the job stays visible, or returns if hidden, and is checked again after 7 days without confirmation.
> - **Closed:** the job expires.
> - **Can't tell:** the job stays visible and is retried daily. A can't-tell verdict at least **14 days** after the last confirmation hides it with the existing reversible system suppression.
> - **Hidden jobs:** checked weekly, and also on the first run after their hiding that falls on or after day 30. They return when confirmed open. A can't-tell verdict on a hidden job at least **30 days** after the last confirmation expires it.
> - **Expiry and return:** expiry sets `status` and `expired_at` and clears this rule's own suppression, and only that. The job returns to active when a later crawl sees it, unless its stored deadline has passed.
> - **Crawl restore:** a counting crawl or successful read restores only the hidden jobs it saw. The observation path may match a job hidden by this rule when no visible job matches. Administrative suppression is never cleared.
> - **Only after a check:** no job is hidden or expired under this rule without a verdict recorded in the same UTC day's run. A job not checked because of the daily cap, the per-source cap, the time limit, our own fetch budget or a failure of the run keeps its state.
> - **Limited hosts:** when a host refuses or challenges us, or its source's latest listing crawl failed with a refusal, its due jobs wait; from the third refusal day without a clean day between, they count as can't tell without a fetch. On a host with its own fixed daily limit, a job held back by that limit counts as can't tell without a fetch from its third held-back day until it is next fetched or confirmed.
> - **Cap and brake:** checks are capped at 200 a day or 5% of open jobs, and 50 per source or a quarter of that cap, with smaller fixed limits for hosts that challenge repeated requests and a time limit that ends before the daily mail. If the jobs to expire or hide exceed 40 or 1.5% of open jobs in a day, or 80 or 3% over seven days, none is expired or hidden that day and the user is alerted. In each pair the larger applies. The user may approve an allowance for named dates, at most seven days long and at most 25% of open jobs a day.
> - **Our own outages:** the rule hides and expires nothing while the crawler or its network appears to be down, judged by recent successful reads (including recently auto-paused sources), the number and failure rate of crawls, overdue sources, connection failures during checks, and up to three control fetches of recently seen jobs. A job is hidden, or expired at 30 days, only if its source, active or paused, had a recent listing crawl attempt after the job was last seen.
> - **Reporting:** the daily mail leads with any alert, then each active or paused source with no successful read for 3 days and 6 hours, giving its open jobs at risk and its hidden jobs. It then gives totals, including jobs checked, kept, removed and hidden, and source-level problems, with no per-job review list.
> - **Hold:** the rule may be put on hold. Hold makes no checks, hides or expiries, keeps crawl restore and leaves D-7 off.
> - **Order:** build under its own approval, one week in report-only mode that changes no job, then switch-on under its own approval. In that week up to 40 further jobs a day, known open or recently closed, may be fetched to test the rules, never on hosts with a fixed limit. Jobs already hidden by D-7 become hidden jobs under this rule and keep their dates.

### 7.4 Related lines

- **§6 Observation.** After "A job expired by a passed deadline is not matched." insert: "From the switch-on of the per-job confirmation rule, when no such job matches, a job hidden only by that rule may be matched."
- **§8 Case C.** After the bullet "- the crawl must not restore or unsuppress the row" add a paragraph: "A job hidden only by the per-job confirmation rule (§6) is not administratively suppressed; the finish of a successful crawl that saw it restores it."
- **§12.** After "A failed or partial CrawlRun updates source health and failure counters as today’s useful backoff does. It does not expire jobs." insert: "The per-job confirmation rule (§6) runs in the daily task and is not part of any CrawlRun."
- **§2 and the roster bullet** change with the search order (section 9).

§16 ("failed, partial, zero-job, and untrusted crawls do not expire jobs") and §18 rules 4, 7 and 8 need no change; no verdict depends on absence from a listing. The daily log holds counts, ids and verdicts only, so it is not a shadow job store.

### 7.5 Interactions

- **D-9 (keep 404):** unchanged. An employer's 410 is evidence for us only. A hidden job answers 404 at once, as under D-7. A job expired by this rule, hidden before or not, gets the usual 30-day closed page and then 404.
- **Crawler completion plan:** principle 4 and "Failed or partial crawls cannot expire or delete jobs." still hold. Append to the bullet ending "the expiry policy is the one recorded in contract §6 on that date, not a redesign." and, as a new bullet, after "Rows with any other rejection are not opened, since no page can change it.": "Amended on 31 December 2026: the per-job confirmation check in contract §6 is a further allowed fetch, outside `admit_batch`, that reads a verdict only. Its expiry is the policy recorded in contract §6. The Known jobs observation path also matches jobs hidden only by that rule."
- **Growth plan:** add the same exception to 4.1 item 4 ("Job pages opened only for new jobs") and to 4.3 "Observation rule". Under "Hidden jobs", note that the stated reason no longer holds for these jobs and that they stay outside absence expiry and the half-match test because this rule handles them. For 4.5, the brake of 40 fits Google's quota of 200 notices a day at today's size; at 25,000 jobs the brake is 375, so notices above the quota must be queued or dropped.
- **Other records:** mark the parked apply-link schedule and soft-404 expiry rows as taken up for unconfirmed jobs only. Update `job-freshness-decisions-2026-12-30.md`, D-7 and D-3 in `decisions.md` and the tech-debt plan, and the debt register rows on unseen jobs and D-7 probe limits.

## 8. Build plan (approved 31 December 2026)

### Approved changes (31 December 2026)

The owner gave the separate approval of this build plan on 31 December 2026. Building starts only after the amendment has merged. The approval covers no merge: each merge needs its own approval. Where the list below differs from 8.1–8.17, which are kept as drafted, this list applies.

**Schedule and order** (replaces the table in 8.14, the order in 8.3 and the dates in 8.7 and section 9)

- Build now. The five build PRs, the migration and the start of the report-only week are targeted by 4 January 2027. Switch-on is about 13 January 2027, with its own approval.
- The 15 January checkpoint and keeping D-7 if switch-on slips (8.15) stay.
- The search order, lasting pause and city flip may be built during the report-only week, after the build PRs have merged.
- iCIMS no longer blocks later work. The three sources stay unchanged and the automatic retries run; the standing daily recovery approval is declined. From 6 January each execution run checks their DNS read-only, and the control room proposes recovery if iCIMS is back and a source is still paused. Validating an iCIMS check follows its return.
- The day-one estimate in 8.7 was made for 22 January. The iCIMS jobs pass 30 days on 15–16 January (8.3), after the new switch-on target; the report-only week projects the removals. If iCIMS is still down, the switch-on approval should consider an allowance covering 15–16 January.

**Stacked pull requests.** Draft PRs 3 to 7 of 8.14 are built as a stack: each branch starts from the one below and its PR targets that branch, so CI and review cover only its own changes. Interfaces are fixed first so independent pieces can be built in parallel. Tests first, an independent review of each PR, and a re-review when fixes change logic. New test files go in both CI lists.

| Build PR | Draft PR (8.14) | Content |
|---|---|---|
| 1 | 3 | Classifier and fetch plans (8.3), with no callers |
| 2 | 4 | Held migration, daily run and modes (8.1, 8.2, 8.4–8.7, 8.13) |
| 3 | 5 | Crawl restore and observation (8.8) |
| 4 | 6 | Catalogue, mail and D-3 script (8.9–8.11), plus the still-hidden count fix from section 2 (draft PR 2) |
| 5 | 7 | Promote the migration, with the grants and test updates in 8.1; marked as needing production approval (after a backup) |

Draft PR 1 is the amendment pull request of 31 December 2026. Fixes from the week (draft PR 8), switch-on (draft PR 9) and the later docs catch-up and D-7 code removal (draft PR 11) are outside this build approval.

**Changes and clarifications**

- **Mode (8.7, 8.14):** the code constant is `report`, so the rule stays off until the migration is applied and the report-only week starts with the promote. No allowance is set. (Any allowance for switch-on stays with that approval.)
- **Fetching (8.5, 8.12):** one check at a time. Parallel hosts are left for later growth.
- **Endpoints (8.3):** the UN Careers and BambooHR exploratory endpoints are not used.
- **Mail already sent (8.2):** decide whether today's mail has already gone from the stored `crawl_health_mail` claim, because `_daily_probe_until` is set again after a restart. A run first started after that day's mail waits for the next day.
- **Report-only (8.13):** validation fetches stop after the first seven report-only days. The ids of the trial's sampled jobs are stored so they are excluded. Switch-on removals are projected for three days ahead, per source.
- **Public end date (build PR 4):** in every mode, in the two public job responses, each response keeps the keys it has today (`/api/jobs/{id}` has only `working_end_at`), but `valid_through` comes only from the employer's deadline and `working_end_at` is null. The stored column and its writer are unchanged. The contract goldens are updated.
- **Runbook:** add `docs/runbooks/per-job-check.md`: the override setting and how to set it on both units, what each alert means, how to release the brake, the read-only queries that judge the report-only week, and the undo statement of 8.17 tested locally. The pre-apply checks and rollback steps go in `infra/migrations/held/README.md`.
- **Fixtures (8.16):** the trial's saved pages are copied from `%TEMP%\aj34\trial` to the git-ignored `raw-html/per-job-trial-2026-12-30/` in the main folder. Only small excerpts without tokens or personal data are committed. The new classifier is replayed over all saved trial pages and the result reported per system. Only if those pages are missing, up to 60 GETs may be made from the server through the fetch policy, one at a time, skipping Sites, WRI, UN Careers, iCIMS and Oxfam GB and stopping on a host after a refusal.
- **Before handover:** run the selection query and the outage gate read-only against production and report how many jobs would be due and whether the gate would pass.
- **Limits:** if the build needs anything the amended contract does not allow, stop that point and report it.

### 8.1 Storage

**Recommendation: one migration adding a nullable `jobs.last_confirmed_at timestamptz` and a small `job_check_days` table, and reusing `last_checked_at` and `link_status`.**

- `last_confirmed_at` holds the time of the last check that confirmed the job open. The effective date is `GREATEST(COALESCE(last_seen_at, created_at), last_confirmed_at)`. No backfill. The writer clears it with the other two columns when the apply URL changes.
- `last_checked_at` and `link_status` record the latest attempt (`ok`, `hard_404`, `soft_404`, `inconclusive`) and drive scheduling only. The admin probe also writes them.
- `job_check_days`, one row per UTC day: `day` (key), `mode`, `state` (running, applied, braked, skipped), `started_at`, `finished_at`, `checks_used`, and JSONB columns `counts`, `per_source`, `hosts` (refusals and held-back jobs), `pending` (id, verdict, URL, time), `applied` (id, action, prior state) and `simulation`. Kept 90 days; the run deletes older rows.
- Grants are in the migration. The promote PR updates `infra/roles/02_grants.sql`, `tests/sql/role_stub_tables.sql`, `tests/test_db_roles.py` and the CI table count.
- Hidden jobs keep the marker `deleted_by = 'system'`, `deletion_reason = 'D-7 unread source'`, which C-8 already counts. `working_end_at` is still written and is unused, so a return to D-7 works.

Rejected: advancing `last_seen_at` changes absence expiry; `last_checked_at` alone loses the confirmation; `raw_metadata` is untyped; `job_deletion_audit` has no application grant; a `crawl_logs` row would be counted by C-8.

### 8.2 Where it runs

In C-7's `daily_loop` under `_daily_may_probe`, in new modules `contracts/job_check.py` and `contracts/job_check_run.py`.

1. Deadline expiry runs first. In `live` and `hold`, `_daily_pass_prepare` skips `suppress_unread_sources` and the shelf step is not called. In `report` both D-7 steps run and the new run follows them.
2. Check the outage gate, select due jobs joined to `sources` (excluding deleted sources, whose hidden rows keep the D-7 marker), and fetch.
3. Store each verdict in `pending` at once. A run resumed the same day reuses stored verdicts.
4. Stop fetching at the time limit or five minutes before `_daily_probe_until`, then apply the brake to what was checked, so results reach the mail. A day has one such run. If `_daily_probe_until` is unset (the mail has gone or its deadline has passed), no more due jobs are fetched; verdicts already stored that day go through the control fetches and the brake and are written, and a run not yet started is recorded as skipped.
5. Write in one transaction. Each write re-tests that the job is due, its URL and marker are unchanged and its source is not deleted. Locked rows are retried once, then counted as waiting.
6. Send one `daily_pass` signal carrying expired and hidden ids in `expired_ids` and restored ids in `updated_ids`. Widen the `shelf_ids` condition in `daily_pass_once` and extend `daily_pass_changed_catalogue` and `_daily_made_progress`.

### 8.3 Checks per system

- **Validated at the start:** the 14 systems with an observed closure in section 5. Taleo, Breezy, Oracle, iCIMS and other HTML sites start unvalidated: open evidence counts, only 404 and 410 close. A system graduates by a reviewed PR with fixtures from at least two closed and three open jobs. The control room proposes one when an unvalidated system or the UN has 10 or more can't-tell jobs in a week.
- **Greenhouse:** the single-job API, which also covers 152 jobs on employer domains. A 404 closes only if the board is known to exist, from a successful read in the last 4 days or one GET of the board's job list that day.
- **Oracle:** the reader's detail GET. The item with a matching title is open; a missing item is can't tell until validated.
- **UN Careers:** can't tell without a fetch, after the superseded-copy test. Counted apart from "checked".
- **Cornerstone:** status 2 with a matching title is open. About one in five closed Cornerstone jobs may then stay visible, but the verdict does not depend on absence from listings. A failed token fetch gives that source's due jobs the outcome the same failure would give one job.
- **Lever:** `noindex` is can't tell. The employer has withdrawn the page from search and from its listing, so the title alone is weak evidence; a visible job then leaves at 14 days.
- **Superseded copies:** identifiers for Greenhouse, Workable, Lever, Workday, SuccessFactors, JazzHR, Eploy, Cornerstone and UN Careers. No fallback to the URL path and no canonical matching, so the World Vision case in section 6 stays open.
- **Hardening:** open evidence only from JSON-LD, the page title, `og:title`, `h1` or the API title (no trial verdict relied on a subheading); redirect markers matched on whole segments; a closed phrase beside a live Apply control is can't tell.

**iCIMS.** iCIMS took all its products offline on 17 December and expects to be back between about 6 and 20 January. The separate investigation recommends keeping the three sources. Their 51 remaining hidden jobs pass 30 days on 15–16 January.

- Back before switch-on: D-7 restores every hidden job of the source. Unseen ones normally expire by absence; any left by a half-match lock are checked on day one.
- Still down at switch-on: the checks fail to connect, and those jobs expire under the day-one allowance. They return when a later crawl sees them, which works because the sources are kept.
- The iCIMS fix that follows switch-on must add and validate an iCIMS check. Until then iCIMS is fetched as an unvalidated system.

### 8.4 Refusing and tightly capped hosts

- **Refusal** is a 403, 429, challenge, `robots.txt refused the crawler` or `robots.txt asks for too long a delay` on a check, which stops that host for the day, or a source whose latest listing crawl has status `fail`/`failed` with refusal class in `classify_failure_class`. Refusal wording in a `warn` message does not count. `robots.txt forbids this address` concerns one job, which is can't tell at once; the host continues.
- A refusal day is a day with at least one refusal on the host, even if other checks there succeeded. On refusal days 1 and 2 the refused job is can't tell and the host's other due jobs wait. From day 3, one probe is fetched (none after a refused listing crawl) and all other due jobs are can't tell without a fetch; if that probe succeeds, checking continues within the limits. Only a clean day ends the streak: at least one check on the host succeeded and none was refused. For a streak caused by a refused listing crawl, a later successful read of that source also ends it. Days with no check or refusal on the host neither add to the streak nor end it.
- **Fixed host limits:** 3 a day per Sites engine host and 10 per Workday host. Jobs confirmed open before go first. From the third day a job is held back, it is can't tell without a fetch on each due day it is held back. The count resets only when the job is fetched or confirmed.
- These verdicts use no cap and count toward the brake. If the daily cap, per-source cap or time limit has already ended, the job is an ordinary skip.
- **UNICEF and World Vision Australia:** a new lock helper, since `_acquire_enrich` accepts only UNICEF, takes the source's `crawl_locks` row without a `crawl_logs` row and deletes it after the checks; one left by a crash expires through `_take_over`. It requires the one-hour quiet window (`SITES_WAF_ENRICH_QUIET_SECONDS`) after the source's latest `crawl_logs` row. The time and outcome of the checks are stored in `job_check_days.hosts`. `_acquire_enrich` also waits an hour after them, and `_enrich_autopilot_refuse_wait` also waits 24 hours after a refused check. When checks are due, the autopilot stands down from 23:00 UTC until that day's checks of the source are done. A blocked day counts as held back.

The cost: in a backlog beyond 21 UNICEF or 70 Workday jobs, some open jobs are hidden without being read. They return on their next sighting or successful weekly check.

### 8.5 Cap and brake

| Limit (the larger applies) | Value | Now | At 25,000 |
|---|---|---|---|
| Checks per day | 200 or 5% of open jobs | 200 | 1,250 |
| Checks per source per day | 50 or a quarter of the cap | 50 | 312 |
| Time per day | 45 minutes | 45 minutes | 45 minutes, 4 hosts in parallel |
| Daily brake | 40 removals or 1.5% of open jobs | 40 | 375 |
| Seven-day brake | 80 removals or 3% of open jobs | 80 | 750 |

- The per-source cap binds for the ten sources with more than 50 jobs. Order: never-checked first, then oldest attempt, taking turns across sources and interleaving hosts.
- **A job skipped by the daily cap, per-source cap or time limit is never hidden or expired.**
- A removal is an expiry or a hide. The busiest ordinary day had 10 new candidates. The daily brake stops a loss such as iCIMS (51) or the UN. The loss of one source of up to 40 jobs passes it, and so can a larger source whose removals are spread over days; the seven-day brake stops a series of such losses.
- While braked, confirmations and restorations still apply and the next day re-evaluates. The alert leads the mail and its subject.
- An allowance is a dated constant (dates, maximum, optional sources) set by an approved PR. Removals under it are left out of later seven-day totals.

### 8.6 When our crawler or network is down

- **Before checking,** skip the day if any holds: under 75% of sources with jobs had a successful read in 96 hours, counting active sources and those auto-paused in the last 14 days (normally 97–100%); listing crawls in 24 hours number under 15% of active sources (about 20; normally over 50); half or more of them failed; over 20% of active sources are more than 6 hours overdue.
- **Network failures** are `robots.txt unreachable`, DNS errors, raw `httpcore` and connection errors, `timeout`, `time limit` and 5xx. If they are more than half of the fetched checks and span three or more hiring systems, discard the day's removals. Counting systems keeps one vendor's outage, such as iCIMS, from blocking the rest.
- **Control fetches:** before writing removals, check three jobs seen in the last day on three validated hosts outside Sites and Workday. Fewer than two open discards the removals. This works on small days.
- **Our own limits** (`host busy`, `shared host budget wait`, `request budget used up`, `time budget used up`) are skips.
- **Per job:** hiding and 30-day expiry need a finished listing crawl attempt (no `run_kind`, not `interrupted`) more than 10 minutes after `last_seen_at` and within 4 days. The window is 10 days when the source is paused or its latest attempt auto-paused it, to span the weekly retry. The later "lasting pause" work must say how its sources are treated.
- The gate reopens by itself. Skipped days and guarded jobs are reported at the top of the mail.

### 8.7 Day one

**Recommendation: no reset of dates, and a one-time allowance approved with the switch-on.**

- Every due job gets a verdict first. Jobs hidden by D-7 return, expire or stay hidden. Visible jobs past 14 days with can't tell are hidden, and those past 30 expire the next day.
- On 22 January all 59 remaining hidden jobs and 19 unseen jobs will be past 30 days. Expect about 26 removals if iCIMS is back and up to 77 if it is not.
- The switch-on PR sets an allowance for three days equal to the report-only estimate for that date plus 10%.

### 8.8 Restoring on a crawl

`_close_run` passes `run.not_open` (which covers RSS and API) to `_record_expiry`. When the run counted or was a successful read, clear the marker only for those ids, where the row is active and its deadline has not passed. `observable_jobs` and `observe_known` fall back to a row hidden by this rule only when no visible row matches. Absence expiry runs first, as today. `RETURN_ON_SIGHT_SQL` already returns expired jobs. Retire `scripts/unsuppress_d7_unread.py` in the same PR.

### 8.9 Public "last confirmed" label

**Recommendation: serve the effective date in the existing public `last_seen_at` field and keep the wording.** In `live` and `hold` the catalogue loaders and the job-by-id query select it. The standalone job page omits the field, so the label shows only in the live list. Sitemap `lastmod` and landing-card order move when a job is confirmed, which is rare.

### 8.10 R-3 digest and D-3

- **R-3:** keep the three check columns out of `DIGEST_COLUMNS`. Selecting the effective date as `last_seen_at` in `OPEN_JOB_COLUMNS_SQL`, `load_open_landing_jobs` and `digest_rows_sql` reuses the re-seen path. Update `tests/test_catalogue_incremental.py` for `last_confirmed_at` and `created_at`. A confirmation alone sends no signal; the label refreshes within about seven hours.
- **D-3:** "seen recently" is undefined and `measure_us_nonprofit_share.py` has no recency or roster filter. Define it as confirmed within 14 days, matching hiding, and exclude roster-like titles.

### 8.11 Daily mail

- **Alerts first:** brake, outage or hold, also in the subject.
- **"Sources not read for 3 days":** every active or paused source with open or hidden jobs and no successful read for 78 hours. C-8 schedules at most 72 hours ahead for 91 of 125 sources, so six hours absorbs normal lateness. Pre-C-8 logs (0–9 sources a day) do not predict this; the report-only week measures it.
- Each line gives days unread, **jobs at risk** (its open jobs, which become due for checks from day 7), hidden jobs, and the next due date. Up to ten sources with only hidden jobs appear daily at first, seven if iCIMS is back.
- **Totals:** checked, kept, removed, hidden, restored, can't tell, can't tell without fetch, waiting, still hidden. Then waiting counts for every affected source on one line, and a line per source with 5 or more can't-tell jobs.
- Both `compose_message` and `compose_split_message` change.

### 8.12 Estimated daily checks

In 21 days, 118 jobs crossed 7 days unseen: 53 iCIMS, 6 UN and 59 others (2.8 a day). Of the 65 outside iCIMS, 23 were undated. The window misses bursts such as 90 UNICEF jobs in November and jobs seen again later, so the estimate uses 3–6 a day.

- Cost per job: closed 1; open with a deadline 2–3; can't tell 6 on average with a deadline and 11 without (days 7–14, 21, 28, 30).
- Mix from 60% closed, 35% open, 5% can't tell (1.6 checks) to 50%, 25%, 25% (3.75 checks): 5–23 a day.
- Long-lived undated jobs kept open: none seen in the trial. If 2% of candidates last a year, about 44 build up, adding 6 a day.

| | Now (2,383) | 25,000 jobs |
|---|---|---|
| Typical checks a day | 5–30 | 50–300 |
| Burst day | 50–100 | 500–1,000 |
| Typical fetch time at 5 s each | under 3 minutes | 5–25 minutes in series |

Greenhouse is 29% of jobs on one API host at 12 requests a minute. At the 1,250 cap that is about 360 checks and 30 minutes, so growth needs parallel hosts and, beyond that, an earlier start.

For comparison, 173 jobs fall due for D-7's re-check on 27 January, handled in batches of 100, and 1,092 by 10 February. Keep 7, 14 and 30 days: in 45 days of logs one gap between successful reads exceeded 7 days.

### 8.13 Report-only week

- D-7 stays in force. The run writes only `job_check_days`, keeping simulated state per job so simulated removals are not rechecked and the admin dead-link filter stays empty. Live mode starts fresh.
- The mail adds a report-only block with what would have happened and the removals projected for the planned switch-on date.
- Validation: up to 20 known-open and 20 recently closed jobs a day, excluding trial samples, Sites and Workday hosts, and including Greenhouse jobs on employer domains.
- **Pass:** at least six complete days of seven; no known-open job called closed in at least 80; at least 90% of at least 60 known-closed jobs on validated systems called closed; no refusal caused by checks on a host without a fixed limit; the owner has reviewed per-source totals for switch-on day.
- **On failure:** if one system's rule is at fault, that system drops to unvalidated and the week can still pass. Otherwise fix the cause and run three more report-only days.

### 8.14 Pull requests and schedule

The table and the paragraph after it are the draft of 30 December, kept as history. "Approved changes" above replaces them. The paragraph on modes applies.

| PR | Content | Target merge |
|---|---|---|
| 1 | Docs: amendment and related records | Mon 4 Jan |
| 2 | Still-hidden count fix | Mon 4 Jan |
| 3 | Classifier and fetch plans; no callers | Wed 6 Jan |
| 4 | Held migration, daily run, modes | Thu 7 Jan |
| 5 | Crawl restore and observation | Fri 8 Jan |
| 6 | Catalogue, mail, D-3 script | Mon 11 Jan |
| 7 | Promote the migration (production approval, after a backup) | Tue 12 Jan |
| – | Report-only week | 13–19 Jan |
| 8 | Fixes from the week, if any | Wed 20 Jan |
| 9 | Switch on, with the allowance | Fri 22 Jan |
| – | iCIMS fix, including its check | After 22 Jan |
| 10 | Search order, roster fixes and their contract text | After the iCIMS fix |
| 11 | Docs catch-up; D-7 code removed no earlier than 30 days after switch-on | Late February |

The dates assume C-8, the end-date removal and P-1, which come first in the owner's order, are done by 4 January.

The mode (`off`, `report`, `live`, `hold`) is a constant in code. An environment override, set on both `aidjobs-backend` and `aidjobs-crawler`, turns `live` into `hold` and `report` into `off`. Without the migration, `report` acts as `off`. With `live` or `hold`, a missing migration or a failed lookup of it stops that daily pass with an error, which is retried, and never runs D-7.

### 8.15 If switch-on slips

**Recommendation: keep D-7 fully in force until switch-on, as decision 2i says.** On the jobs that matter, the old probe found 17 of the 25 closed unseen and hidden jobs and 7 of the 8 unseen jobs due on 27 January. The cost is at most about 190 fetches a day through 10 February, and most only extend a date.

**Checkpoint Friday 15 January:** if the report-only week has not started, switch-on will probably miss 27 January. The control room tells the owner that day, with the cause and a new date. D-7 continues either way, including if the build has not started.

Not recommended: a pause of D-7's shelf re-check. It would need this extra clause in the amendment, a decision on 22 January, and would leave dead jobs visible: "If switch-on will be later than 27 January 2027, the user may approve pausing the re-check at working end once, for at most 14 days. Unread-source suppression continues. The re-check resumes automatically when the pause ends."

### 8.16 Tests

- Classifier tests on small excerpts for every system and verdict, without tokens or personal data; a closed phrase beyond 8,000 characters; HTTP 200 without a title; a matching subheading only; each redirect kind; superseded copies, including distinct Taleo `rid` values.
- Fetching: GET only, host groups, refusal streak, host limits, UNICEF lock and quiet window, Greenhouse board 404, Cornerstone token failure, no UN fetch.
- Lifecycle on PostgreSQL: days 6, 7, 13, 14, 29, 30; hide before expiry; each verdict; return on sight; passed deadline; admin and deleted-source rows untouched, including a change during the run; restore only seen ids; visible row preferred.
- Safety: cap skips; both brakes; allowance bounds; resume after restart or lease loss; finish before the mail; locked rows; each outage condition, including `robots.txt unreachable`, small days and auto-paused sources.
- Modes: `off` equals today; `report` writes no job; `live` and `hold` never call `suppress_unread_sources`, even when the migration lookup fails; override mapping.
- Second catalogue signal, R-3 incremental equals full rebuild, both mail layouts, migration apply and rollback. New files go in both CI lists.

### 8.17 Undo

1. Put the rule on `hold` with the override on both units, or by PR.
2. To reverse a bad day, an approved one-off statement returns each id in `applied` to its prior state if it is still as the run left it and its deadline has not passed.
3. Returning to D-7, including by reverting code, needs its own approved PR. The column and table can stay; a held rollback file drops them later.

## 9. Search order (decision 3; contract text approved 31 December 2026, design proposed)

**Status, 31 December 2026.** The owner approved the two contract edits quoted below, and they are applied in `aidjobs-migration-contract.md` with the date 31 December 2026 (the quote keeps 30 December as drafted). `public-ux-direction.md` is updated. The search order may be built during the report-only week, after the per-job build PRs have merged; the timing in the next paragraph and in 8.14 no longer applies. The rest of this section is the proposed design for that later build. It is not one of the six decisions in section 10, and the build needs its own approval.

Built after switch-on and the iCIMS fix. Today `sort_by_deadline` puts undated jobs after all 915 dated ones, alphabetically.

**Order:** dated jobs as now; then undated vacancies newest first; then undated roster-like jobs newest first; then jobs unconfirmed over 30 days. The two-in-a-row organisation limit applies inside each group. Two consequences for the owner: the 12 dated roster jobs stay among dated vacancies, and a real vacancy unconfirmed over 30 days sits below roster jobs. "Soonest deadline" is unchanged.

**Date: the earlier of `posted_on` and the first-seen day** (`first_seen_at`, else `created_at`), with id breaking ties.

- `posted_on` exists for 1,222 of 1,468 undated jobs. 907 were first seen on their source's first day, and the median gap from posting to first seen is 20 days.
- The earlier date stops a refreshed posting date from jumping the queue (8 jobs today).
- Workday, BambooHR, JazzHR, Taleo and Ashby supply no `posted_on`, and Cornerstone lacks it for 16 of its 48 undated jobs. Jobs without it use first seen and make up 40 of the top 100. Capturing those dates is a worthwhile later step.
- 64 undated jobs are under 8 days old, 639 are 8–30, 438 are 31–90, 239 are 91–365 and 88 are older.

**Plumbing:** add both dates to `OPEN_JOB_COLUMNS_SQL`, `load_open_landing_jobs`, the job-by-id query and `digest_rows_sql`, and include them in `DigestRow.key()`. Compute `listed_on` and `roster_like` in `enrich_index_row`, which both rebuild paths use, and add the roster pattern to `_rules_key`. Expose both on cards, in the public job payload, in `toRawJob.ts` and in the `rememberJob` call in `PublicSite.tsx`, so `jobs.ts` matches. Update the contract fixtures. No migration.

**Contract text for that PR:** in §2, after "(rule 15; direction in `public-ux-direction.md`)." add the paragraph "Amended by the user on 30 December 2026: in the Recommended order, jobs without a deadline are listed newest first by posting or first-seen date, with roster-like titles below the others. The order stays the same for every visitor." In the §6 roster bullet replace "**excluded from the 3,000 count only**" with "**excluded from the 3,000 count** and, without a deadline, **listed below other such jobs in the Recommended order**". Update `public-ux-direction.md`.

**Roster matches:** `contracts/roster.py` matches 50 open titles, 38 undated, 23 of those from CIMMYT. It currently has no caller outside tests.

| Title | Organisation |
|---|---|
| RP26 Roster - Finance Analyst | CIMMYT |
| Roster de posiciones de seguridad - Texcoco | CIMMYT |
| Expert Roster: Energy Access Consultants | Prosper Global |
| General Application - E-Volunteering | Cuso International |
| Attorney - General Application | Pacific Legal Foundation |
| Join our Talent Network! | Granum Foundation |
| Future Opportunities at Educate! | Educate! |
| General Expression of Interest | METR |
| Talent Pool - Laboratory Manager | IITA |
| Investigations Officer - (Roster Recruitment) (dated) | United Nations |

- **False matches:** none clear among open jobs. Among 17 distinct expired titles (21 rows), two are real IITA consultancies beginning "Call for Expression of Interest (EOI)". Borderline: "Instructor General Application", "Talent Pool - Laboratory Manager" and several CIMMYT "RP26 Roster - <role>" titles.
- **Missed:** "General Interest" (2), "Spontaneous application" (2), "Application Générale" (2), "Bolsa de Talento CIMMYT - Postulación General", "Initiativbewerbungen", "International Consultant Pool…", "Pitch a Role / General Opportunities", "Interested in working at…?", and four dated UN "Global Language Register" posts.
- **Recommendation:** narrow expression-of-interest matching to general or speculative wording, and add the missed patterns (15 more open jobs, 11 undated). Keep the Python and SQL patterns in step. These changes also move the 3,000 count. Leave on-call and substitute roles alone.

## 10. Decisions for the owner (all six accepted 31 December 2026)

The owner accepted all six recommendations on 31 December 2026. For item 3 the schedule is the revised one in "Approved changes" (section 8).

1. Approve the amendment in section 7 with the recommendations in the "Beyond decision 2" table (7.1). Recommended: yes.
2. Jobs on refusing or tightly capped hosts count as can't tell from the third such day (8.4). Recommended: yes. The alternative leaves them visible until a crawl sees them.
3. Approve the migration, caps, brakes and schedule (8.1, 8.5, 8.14). Recommended: as written.
4. Keep D-7 running if switch-on slips, with a checkpoint on 15 January (8.15). Recommended: yes. The alternative is a 14-day pause clause.
5. Mail lists active and paused sources after 78 hours unread (8.11). Recommended: yes.
6. Define D-3 "seen recently" as 14 days. Recommended: yes.

## 11. Review

Revised after an independent review, with no further fetches. The first review failed the draft on five high findings. The re-review found all five resolved and passed with eight smaller points, all applied: a refusal streak that ends only on a clean day, a defined held-back count, a lock helper for UNICEF and World Vision Australia, no fallback to D-7 when the migration lookup fails, the next-day check after a late hiding, the four mail totals in the contract text, stored verdicts after the mail deadline, and one more place that copies job fields.

- **Outages (H1):** `robots.txt unreachable` and raw network errors count; control fetches, minimum crawl volume and overdue share added; auto-paused sources included; the per-job guard is stricter and in the contract.
- **Refusals (H2):** a 3-day bound for refusing and capped hosts; UNICEF's quiet window and lock extended to checks.
- **Stop and slip (H3, H4):** `hold` mode; D-7 keeps running if switch-on slips.
- **Scope (H5):** the "Beyond decision 2" table; contract and plan aligned; hide before expiry; a check on day 30.
- **Medium findings:** seven-day brake and defined allowances; stored pending verdicts; four integration points; no-fetch limited to the UN, with Oracle and iCIMS handled; wider mail trigger; narrower duplicate rule; firmer report-only criteria; search order moved behind the iCIMS fix; build split; Cornerstone status 2 accepted; search plumbing and estimates corrected.
- **Low findings and figures** corrected throughout.

## 12. Housekeeping

255 of 400 requests used. No files were created on the server; a final check found no temporary path and no leftover process. All database sessions were read-only.
