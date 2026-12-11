# USA state coverage strategy — record for implementation

**Status:** Strategy recorded 7 December 2026 (IST); amended same day (§10). **P0 counts Done** (§11). **P0b ATS ceiling Done** (§12). **CA-100 shortlist Done** 7 December 2026 — see §13. **CA-100 Batch 1 onboard Done** 7 December 2026 (18 net-new; +229 jobs) — see §13.1. **CA-100 Batch 2 Tier A partial Done** 7 December 2026 (+2 sources) — see §13.2. **California Excel prospects review recorded** 7 December 2026 — see §13.3. **DC Pack 1 onboard Done** 10 December 2026 — see §14. **DC Pack 2 W-40 Done** 10 December 2026 — see §14.4 (Refugees International, 350.org, and Luminate Foundation Live; Together for Girls held and not counted; DC Live **20**; records PR #476 merged as `ec801620`). **DC discover wave 3 investigate Done** 11 December 2026 — see §14.5 (plan approved 11 December 2026; ForGood Inc W-40 plan awaits approval; ForGood Inc and the Radio Free Asia host expand are not Done).  
**Supersedes (direction):** the 6 December national “2,000 US nonprofits ATS-first” *as the only north star*. Keep from that work: **skip-until-target**, **ATS discovery + feed readers where they exist**, **no Idealist/Devex scrape**, **one primary source per org**, **never bypass robots/challenges**. **Also keep:** finish / utilise the **prior survey first-wave / step F outcomes** (aid/INGO list) in parallel — survey work is not discarded (§10.4). North star for USA depth: **per-state usefulness**.

**Product reason (user, 7 December 2026):** AidJobs must be useful to someone living in a given state (e.g. California), not only to people near a few major-city / major-INGO concentrations. Coverage is **geographic and thorough**: top suitable nonprofits **per state**, careers crawled, jobs listed; if a link fails, take the **next in that state** until the state target is met.

---

## 1. Goal (as stated)

1. **Focus fully on the USA** (50 states; treat DC as a 51st unit for counts — recommend including DC).
2. Know **how many nonprofits per state**, after excluding:
   - educational institutions (schools, universities, and close relatives);
   - organisations **not suitable for AidJobs** (define in §4).
3. Prefer **maximum meaningful jobs from each state** over a random national sample.
4. Per state: onboard **at least 100 organisations** with working career/ATS links and jobs listed; skip failures within the state until the target is met.
5. Be **thorough, meticulous, deep** — and still **efficient** (ATS-first, ranked lists, measured funnels).

**Implied volume if 100 × 50:** **5,000** successful sources (plus DC → 5,100). That is ~90× today’s ~55 live sources. Recorded honestly below.

---

## 2. Agent assessment (7 December 2026)

### What is strong

- **User geography is the right product axis** for US domestic hiring. Country/org hubs alone under-serve “jobs near me.”
- **Per-state ranked skip-until-N** is clearer than “random 2,000 national boards.”
- Fits future **UX-25 state / metro landings** and composer `@` place pickers: pages and search need **jobs with a state**, not only orgs that happen to be famous.
- Forces **breadth across WY/VT/ND**, not only CA/NY/DC INGOs — which is exactly the fairness problem named.

### What must be precise or the strategy fails

1. **“Jobs in California” ≠ “orgs whose IRS filing address is California.”**  
   IRS EO BMF state is **headquarters / filing address**. A CA-HQ org may hire only in Kenya; a VA-HQ org may have 40 jobs in CA.  
   **Recommend dual attribution (both, not either/or):**
   - **Org-HQ track:** rank and onboard suitable nonprofits **filed in that state** (builds employer depth and brand coverage per state).
   - **Job-location track:** a state is “useful” when open jobs have **duty station / normalised location in that state** (or Remote open to that state — later).  
   **State success metric for users** should be dominated by **job-location depth**, with HQ onboard as the supply engine.

2. **Org counts per state are large; crawlable careers are the scarce resource.**  
   User correction (7 Dec): states have **≥ ~2,000** nonprofits and majors have tens of thousands — so the pool of *organisations* is not thin. What stays scarce is **public careers/ATS URLs that AidJobs can read and that yield jobs**. Target **100 onboarded per state** still stands; after P0b, sparse *board* pools may need a measured floor — not because the state lacks nonprofits, but because many never publish a crawlable board.

3. **Education exclusion is right for AidJobs; “unsuitable” needs a frozen codebook.** See §4 (foundations **in**; hospitals **out** by default — §10).

4. **Careers page vs ATS — both, in the right order (§10.3).**  
   Most large US nonprofit “careers pages” **are** an ATS (BambooHR, JazzHR, Paylocity, Greenhouse, …) or a thin HTML shell that links to one. Own-site HTML crawl is *possible* (general reader) but slower and flakier at 5,000-org scale than public feeds. **Efficient path:** find the careers URL (search / site / harvest) → **detect system** → use the **feed reader** when we have one; fall back to HTML only when there is no feed.

5. **Method:**  
   Per state: `IRS BMF → filter → rank by revenue/assets → resolve careers/ATS → probe → skip → next`.  
   Utilise survey step E/F guesses and confirmed URLs first where the org is in-state or hires in-state.

---

## 3. Counts we will produce (first data deliverable)

**Source of truth:** IRS EO BMF (public CSVs by state; filing-address state). Optional NCCS transformed BMF for cleaner NTEE fields.

For each state (+ DC), report at least:

| Column | Meaning |
| --- | --- |
| `state` | USPS code |
| `eo_total` | All EO rows in the state file |
| `c3_public_charity` | 501(c)(3) public charities (subsection as coded in BMF) |
| `c3_private_foundation` | 501(c)(3) private foundations |
| `after_edu_exclude` | After dropping education NTEE / school flags (§4) |
| `aidjobs_eligible` | After full unsuitable drop (§4) |
| `aidjobs_eligible_with_finance` | Eligible and reporting income/assets (for ranking) |
| `top_100_cutoff_revenue` | Revenue (or assets) of the 100th eligible org — or null if &lt;100 |

**No production crawl in the count step.** Read-only download + local filter scripts when build is approved.

Rough scale (Unverified third-party aggregates of BMF, order-of-magnitude only): CA ~166k public charities; small states still tens of thousands before exclusions. **Eligible-with-public-ATS** will be a thin slice of that — Phase 0 must measure it per state.

---

## 4. Eligibility codebook (draft for user freeze)

**In (default):** US 501(c)(3) public charities **and private foundations** (including **pure grantmaking foundations** — user, 7 Dec 2026). Mission delivery, community services, environment, international/aid, human services, civil rights, arts & culture employers, research institutes that are not degree-granting universities, foundations hiring programme/grants/ops staff, etc.

**Out — education (user):** NTEE major group **B** (Education), and explicit school/university keywords in the legal name where NTEE is blank (University, School District, PTA, PTO, Board of Education, College, Academy as school, etc.). Keep **education NGOs that are not schools** only if NTEE is not B and the name is clearly a program nonprofit (edge list reviewed once).

**Out — unsuitable for AidJobs (amended 7 Dec):**

| Class | Why |
| --- | --- |
| Churches / religious congregations as such (NTEE X20 and peers) | Usually no public board; keep **faith-based operating charities** |
| Homeowner / condo associations, sports clubs as such, fraternal lodges, cemetery cos. | Low AidJobs seeker value |
| **Hospital systems / pure clinical providers** | **Out by default** (§10.2) — state pools are large enough; clinical flood would redefine the product |
| Pure fundraising “Friends of …” with no staff **and** no careers URL | Skip when no board |
| Revoked / insolvent BMF flags | Skip |

**Foundations:** **include** grantmakers; skip only when probe finds no careers/ATS (same skip-until rule).

---

## 5. Per-state target mechanics

For each state `S`:

1. Build **ranked eligible list** (revenue, then assets, then name).
2. For each org in order: resolve ATS/careers catalogue (harvest join first; light confirm second); probe with an existing reader; on failure → next.
3. Stop when **100 sources** for `S` have successful first crawl with jobs stored **or** the eligible ATS pool is exhausted.
4. **Job-location backfill:** prefer onboarding multi-state employers whose feeds already show many jobs in `S`, even if HQ is elsewhere — credit those jobs to `S` for the usefulness metric; count the org once nationally (one primary).

**State dashboard metrics (success):**

- `orgs_live_hq_in_S`
- `orgs_live_with_any_job_in_S`
- `open_jobs_located_in_S`
- `open_jobs_remote_open_to_S` (later)
- Progress to 100 HQ (or adjusted floor)

---

## 6. Implementation phases (when user says go — still no code until approve)

| Phase | Deliverable |
| --- | --- |
| **P0 Counts** | BMF download; exclusion codebook v1; **50+DC tables** of counts; top-100 cutoff per state; note states with &lt;100 eligible-with-finance |
| **P0b ATS ceiling** | Harvest tenants (CC / owned methods); IRS name-match; **per-state estimate of onboardable boards** on current readers + BambooHR + JazzHR |
| **P1 Pilot** | Two large + two small states end-to-end (e.g. CA, TX, VT, WY): skip-until-100 or exhaustion; report real hit rates |
| **P2 Rollout** | Remaining states in waves; bulk probe/activate tooling; always-on Render when overdue |
| **P3 Product** | State landings / filters (align UX-25); default browse can stay aid-weighted |

Approvals stay as ledger rules: investigate (this record) → **plan approve** → build → merge names head. Per-state production onboard waves still need explicit onboard approve.

---

## 7. Decisions waiting on the user

| # | Decision | Agent recommendation |
| --- | --- | --- |
| 1 | 100 orgs = **per state**? | Yes, as stated; with **measured floor** for sparse states after P0b |
| 2 | Include **DC** (and later PR/territories)? | **DC yes** now; territories later |
| 3 | **Hospitals / health systems** | **Exclude** from the state-100 queue (user lean 7 Dec). Revisit only if a state cannot hit 100 without them |
| 4 | Private foundations / pure grantmakers | **Include** (user, 7 Dec) |
| 5 | Success metric | Prefer **`open_jobs_located_in_S`** + orgs live; not HQ count alone |
| 6 | Prior survey list | **Continue / utilise** step E/F and first-wave outcomes in parallel with state coverage |
| 7 | Careers HTML vs ATS feeds | **Resolve careers URL, prefer feed reader when detected**; HTML fallback when no feed |

---

## 8. Relation to prior ATS-first investigate (6 Dec)

Still true:

- Website-first on random careers URLs will not scale.
- Skip-until-target is the right failure mode.
- JazzHR + BambooHR scale matter more than Greenhouse for US domestic NP.
- Bulk onboard tooling and always-on hosting are required before thousands of sources.

Changed:

- North star is **per-state usefulness**, not a national 2,000 headline.
- Ranking and queues are **by state**, then by size within state.
- First milestone is **P0 state count tables + eligibility freeze**, not national board harvest alone.

---

## 9. Next step

**P0 + P0b + CA-100 shortlist + Batch 1 + Batch 2 partial + Excel prospects + §13.4 Step 1 + HTML canaries + Sandberg + BambooHR six + CA discovery waves 1–4 Done** (records; CA Live from this stream ~**51**; gap to 100 ≈ **49**). **DC Pack 2 W-40 Done** 10 Dec 2026 (DC Live **20**; gap ≈ **80**; records PR #476 merged). **DC discover wave 3 investigate Done** 11 Dec 2026. Wave 3 plan approved 11 Dec 2026. **Next (USA state):** approve `dc-wave3-forgood-w40-plan.md`. ForGood Inc is a later named W-40 and is not Done. Radio Free Asia is a later iCIMS host-expand and is not Done. JazzHR CA leftovers deferred. JazzHR Last Mile Health W-40 Done 10 December 2026 (Live sources **133**). Wave B Living Goods / TechSoup / BURN stays later.

---

## 10. User feedback and agent reply (7 December 2026)

### 10.1 Pure grantmaking foundations — **include** (user)

**Agree.** Recorded in §4. Many foundations hire programme officers, grants managers, finance, ops, communications. Same skip rule: no careers link → next. Ranking by assets still works well for foundations.

### 10.2 Hospitals — org pool vs job mix

**Agree that states are not thin on nonprofit *counts*.** The earlier “thin” point was about **crawlable boards + product fit**, not EIN counts. With ≥~2k nonprofits per state before education cuts, **100 orgs/state does not require hospitals.**

**If hospitals were ever included, which jobs?** Hospital boards are mostly:

| Keep (if ever) | Drop / deprioritise |
| --- | --- |
| Admin, HR, finance, fundraising / foundation arm, community benefit, IT, facilities ops, research admin, care coordination (non-licensed) | RN, CNA, MD/DO, allied clinical techs, pharmacy clinical, environmental services at ward scale |

**Recommendation:** **leave hospitals out** of the state-100 queue. AidJobs should not become a nurse job board by accident. If a rare hospital **foundation** or community-benefit nonprofit is a separate EIN with a non-clinical board, it can enter like any other foundation.

### 10.3 “Easier to crawl the careers page than via ATS?”

**Partly a false choice.** In practice for US nonprofits:

1. You still need the **careers URL** (site, search, or survey guess).
2. That page usually **is** BambooHR / JazzHR / Paylocity / Greenhouse / Workday / etc., or links to one.
3. **Reading the vendor feed** (one GET, structured jobs) is easier and more reliable than parsing every org’s custom HTML.
4. Pure own-site HTML (no ATS) is what feels like “just crawl the careers page” — doable with the general reader, but **slow and brittle at thousands of orgs** (JS boards, challenges, pagination). Own evidence: **569/607** US NGO seed careers tries found **no ATS**; only **5** were ready on current feed readers.

**Recommend:** careers-page **discovery** + ATS **ingestion** when present; HTML crawl only as fallback. Not “ATS instead of careers” — ATS *is* how most careers pages publish.

### 10.4 Prior survey (~first wave / step F) — **utilise**

**Strongly agree.** Do not throw away UNjobs / income / ECHO / network / step F confirmed boards. That list is the **aid/INGO spine** (global + US filers). **Parallel tracks:**

| Track | Purpose |
| --- | --- |
| **Survey continuum** | Onboard remaining confirmed / high-rank survey orgs (existing readers, cool-downs) |
| **State coverage** | IRS-ranked domestic depth per state to 100 |

Overlap is fine: one primary source per org; a survey org filed in CA also counts toward CA’s 100.

### 10.5 Combined stance

State geography + include foundations + exclude schools + exclude hospitals by default + keep survey pipeline + discover careers then prefer feeds = coherent.

---

## 11. P0 counts — Done 7 December 2026

**Method:** IRS EO BMF regional CSVs (`eo1`–`eo4`), posting date **2026-11-10**, unique EINs **1,984,891** (matches IRS page claim). Script `tools/survey/us_state_counts.py` + tests. Raw files git-ignored; SHA-256 in `us-state-p0-manifest.json`.

**Codebook applied:** active STATUS 01/02/25; 501(c)(3) only for eligibility; **foundations included**; education / hospital / church-congregation / HOA-sports-fraternal-cemetery / governmental foundation **excluded** as in §4.

**National (50 states + DC):**

| Measure | Count |
| --- | --- |
| EO rows (any subsection) | 1,979,831 |
| Active 501(c)(3) | 1,654,245 |
| AidJobs eligible | **1,018,015** |
| Eligible with finance (revenue/income/assets &gt; 0) | **442,014** |
| States with &lt;100 eligible | **none** |
| States with &lt;100 eligible-with-finance | **none** |

**Smallest eligible-with-finance:** ND 1,347 · AK 1,365 · WY 1,418 · SD 1,485 · RI 1,779.  
**Largest eligible:** CA 108,684 (finance 49,757) · TX 77,717 · NY 67,598 · FL 62,678 · PA 42,039.

**Top exclusion reasons (c3 drops):** church foundation 10 (292,876) · education NTEE B (165,654) · congregation NTEE X (54,601) · HOA/sports/fraternal/cemetery (53,714) · school name heuristic (30,962) · school foundation 11 (24,297) · hospital foundation 12 (5,778).

**Outputs:** `docs/architecture/source-survey/us-state-p0-counts.csv`, `us-state-p0-exclusions.csv`, `us-state-p0-manifest.json`.

**Implication for the 100/state target:** the **org pool is ample in every state** after exclusions. Success now hinges on **careers/ATS discoverability** (P0b), not on finding enough EINs.

---

## 12. P0b ATS / careers ceiling — Done 7 December 2026

**Method:** Join public ATS board inventory + prior survey boards to the P0 **eligible-with-finance** set (442,014 EINs). Script `tools/survey/us_state_p0b_ceiling.py` + tests. Match = unique EIN after compact legal name or **core name** (trailing INC/FOUNDATION/… stripped) or slug; no full-index substring scan. Raw IRS + `job-board-directory.csv` git-ignored; SHA-256 in manifest.

**Inputs considered (unique boards after dedupe: 12,974):**

| Source | Rows seen |
| --- | --- |
| job-board-directory (public address list) | 12,244 |
| step-e-tenants | 406 |
| step-f-confirmed | 231 |
| first-wave | 176 |
| us-ngo-discover | 38 |

**National join result:** **752** unique matched EINs (851 board hits before EIN×class collapse). Match kinds: core_name 629 · exact_name 222. Unmatched ready-family boards (Greenhouse/Workable/Lever/Personio/Teamtailor/BambooHR/JazzHR): **6,410** — mostly for-profit / non-c3 / ambiguous names, not IRS-eligible NP misses alone.

**Per-state “easy” ceiling** (ready_now readers + BambooHR + JazzHR; one EIN counted once):

| Measure | Result |
| --- | --- |
| States hitting ≥100 ready_now | **none** |
| States hitting ≥100 easy | **none** |
| States short of 100 easy | **all 51** |
| Best easy totals | CA **63** · NY **52** · DC **28** · MA **21** · CO/FL/TX/VA **12** |
| Zero easy (examples) | AK, ID, LA, MT, NE, NM, ND, VT (+ others with 0–1) |
| National easy sum (state HQ attribution) | **342** |
| National ready_now sum | **295** |

BambooHR / JazzHR inventory in the public directory is thin (directory has **no** JazzHR/BambooHR platform rows; survey/step-e supply almost all of those matches). Workday matched in several large states but is **not** in the easy class until a reader exists.

**Outputs:** `docs/architecture/source-survey/us-state-p0b-ceiling.csv`, `us-state-p0b-matches.csv`, `us-state-p0b-manifest.json`.

**Implication (decision 1 / measured floor):** known public ATS harvest + survey **cannot** fill 100 onboardable boards per state. The 100/state target still stands as product intent, but the **supply path must be careers-page discovery on the IRS-ranked queue** (then prefer a feed reader when an ATS is detected), not harvest-only. Ceiling here is an upper bound on *name-matched known boards*, not live probe success. **CA-100 (§13) proved the discovery path can hit 100 in California.**

---

## 13. CA-100 shortlist — Done 7 December 2026

**Scope:** California only (user: one state at a time). Target **100** verified employer careers/ATS URLs with open jobs. Feed preferred; **direct / own-site HTML allowed**. Aggregators (Indeed, Idealist, Builtin, publichealthcareers.org, …) excluded. No production crawl.

**Method:** `tools/survey/us_state_ca100.py` (+ tests).

1. **Queue** — 49,757 CA eligible-with-finance EINs ranked by IRS finance (`queue`; CSV regenerated locally, not committed).
2. **Verify** — live-probe the **103** CA P0b name-matched boards (robots + feed or page). **60** verified with jobs.
3. **Discover** — walk the IRS queue; resolve website via survey domains then DuckDuckGo careers/ATS search (ProPublica often omits websites); try `/careers` paths and follow ATS catalogue links; skip failures until **100**.

**Result:**

| Measure | Count |
| --- | --- |
| Shortlist (verified) | **100** |
| From P0b verify | 60 |
| From discover | 40 |
| Skips recorded | 224 |
| Live jobs seen on boards (sum) | ~3,656 |
| Aggregators remaining | 0 |

**Systems on shortlist (top):** Greenhouse 40 · own-site/direct 28 · Workable 9 · BambooHR 6 · Workday 4 · plus Lever, Recruitee, Avature, iCIMS, SuccessFactors, Dayforce, Jobvite, Paylocity, Personio, Oracle Recruiting Cloud.

**Outputs:** `docs/architecture/source-survey/us-state-ca100-shortlist.csv`, `us-state-ca100-skips.csv`, `us-state-ca100-manifest.json`.

**Notes / caveats for onboard:** some P0b name-matches may be company boards attached to a similarly named foundation EIN — spot-check before activate. A share of “own site” rows are general HTML (onboard as `html` / general reader). Health-plan / regional-center EINs that cleared the P0 codebook can still appear; drop at onboard if product-unfit. Vendor API throttles (Ashby, Workday) are cooled and skipped, not bypassed.

### 13.1 Batch 1 onboard — Done 7 December 2026

After shortlist spot-check (~49 false company/gov/aggregator rows dropped; realistic clean pool ~40–45), Batch 1 took **19** high-confidence Greenhouse / Workable / Lever boards. Signed-in admin probe → pending → activate → first crawl.

| Measure | Count |
| --- | --- |
| Probed | 19/19 ok (~261 jobs on boards) |
| Net-new sources activated | **18** (Street Child URL already live) |
| First crawls | 18/18 `ok`, listing complete, counted |
| Jobs inserted | **+229** |
| Live sources after | **84** (83 active, Oxfam GB paused) |

Package 4 `org_focus` for all 18 new `source_id`s in this PR. Artefact: `us-state-ca100-onboard-batch1.csv`.

### 13.2 Batch 2 Tier A partial — Done 7 December 2026

After quality re-discover of the remaining shortlist (`us-state-ca100-quality-*.csv`) and the user's Tier A onboard approval the same day: probe → pending → activate → first crawl for the cleared boards only.

| Measure | Count |
| --- | --- |
| Tier A proposed | 10 |
| Live-admitted / onboarded | **2** (1-StopAsia Workable +2 jobs; Trust for Public Land Catsone 0-insert canary) |
| Held | **8** (Sandberg Lever dotted-site regex; Agency Fund Ashby; HealthRight 360 / JWCH timeouts; Marin / Samueli / Daffy / Crystal Stairs html 0-admit) |
| Live sources after | **86** (85 active, Oxfam GB paused) |

Package 4 `org_focus` for both new `source_id`s. Artefacts: `us-state-ca100-onboard-batch2-candidates.csv`, quality classify / rediscover CSVs. Merged PR #389 as `6dfa9d75`.

**CA-100 stream progress toward the state target:** ~**21** California organisations from this stream are Live (18 Batch 1 net-new + Street Child already Live + 2 Batch 2). Global Live sources **86** is not the CA scoreboard.

### 13.3 California Excel prospects review — Recorded 7 December 2026

**Source (user):** desktop workbook `AidJobs_California_100_Prospects.xlsx` (not committed; research-stage outreach list). Sheets used: California Prospects (100 rows), Read Me, Verification Log, Careers Audit (25), Careers Audit – 75 Review (75). Primary directories cited in the workbook: Philanthropy.org CA international-development, Nonprofit Search CA NTEE Q, CDSS NGO/refugee directories, TaxExemptWorld CA international.

**What it is / is not:** a **separate** prospect universe from the IRS/P0b CA-100 shortlist. It is **not** 100 onboardable boards. Workbook itself warns: research-stage; websites candidate; careers blank until audited; duplicates and weak entities remain.

**Cross-check (read-only, 7 December 2026):** all 100 Excel rows read; careers pages live-checked for every “do now / later” candidate with a URL; matched against CA-100 shortlist, skips, quality classify, Batch 1/2 CSVs, and Live `org_focus`.

| Measure | Count |
| --- | --- |
| Excel rows | **100** |
| Unique after duplicate flags | **98** (Human Appeal / Human Appeal USA; Survival International / Survival International USA) |
| Rough overlap with CA-100 shortlist | **~5** (Street Child; Human Appeal; Global Fund for Women; plus thin name hits) |
| Combined unique researched (shortlist + Excel − overlap) | **~193** |
| Already Live from this Excel set | **1** (Street Child US Workable) |
| **Do now — ready ATS** | **2** (Kiva Greenhouse; NRDC iCIMS) — **both Live** 7–8 Dec 2026 |
| **Do now — HTML probe** (paid openings confirmed or strong) | **9** (Asia Foundation; IIBA / Immigration Institute of the Bay Area; ReSurge; Heal the Bay; Muso; Give2Asia; Fair Trade USA; World Relief Sacramento; Proximity Designs) |
| **Later** (allowlist / Workday / Deltek / Hurma / Jazz / Breezy / robots / prior hold) | **12** named in artefact (incl. Human Appeal + Global Fund for Women + Edify BambooHR) |
| **Not now** (no page / no openings / volunteer / aggregator / third-party / entity weak) | remainder of the 100 |

**Immigration Institute of the Bay Area** (chat list) = Excel **International Institute of the Bay Area** (careers page title uses “Immigration Institute”).

**Artefact:** `docs/architecture/source-survey/us-state-ca-excel-prospects-review.csv` (one row per Excel org; `bucket` = do_now_ats | do_now_html_probe | later_* | already_live | not_now_*).

**Scoreboard reminder:** researched/Excel rows **do not** count toward the state target until first crawl stores jobs. After Step 1 ATS pair: CA Live from this stream ~**23**; gap to **100 Live CA orgs** ≈ **77**.

### 13.4 Path to 100 Live California orgs (success)

Order (user-approved recording 7 December 2026; execution still needs per-batch onboard approval):

1. **Scoreboard** — track a **California-only Live count**; do not use global Live 88 as CA progress.
2. **Easy ATS wins** — Kiva **Done**; NRDC **Done**; Lever dotted-site + Sandberg **Done** (`241b4687`, +1 job; Live sources 92).
3. **HTML probe wave** — **Done** 8 Dec 2026 as Phase 0 + three 0-insert canaries (IIBA / Muso / Heal the Bay); six holds Cloudflare/robots (see §13.4a).
4. **Unlock supply** — BambooHR CA allowlist + W-40 six **Done** 8 Dec 2026 (+51 jobs; Live sources 98; Package 4 in PR #418; plan `bamboohr-ca-allowlist-plan.md`). Jobvite Earthjustice **Done** 9 Dec 2026 (`b822e608`, +14). Still later: zero-job BambooHR recheck; CLEAR/ActionAid Wave B. Do **not** block the CA-100 goal on Ashby / Workday description / Deltek / Hurma / Jazz / Breezy.
5. **Keep discovering** — clean shortlist pool alone (~40–45 after quality gates) cannot hit 100; continue IRS CA queue / careers discovery; use Excel do-now/later as a parallel fill, not a replacement for discovery. **Wave 1 onboard Done** 8 Dec 2026 (`ca-discovery-wave1-plan.md`; +19 jobs; four Tier A Live). **Wave 2 onboard Done** 9 Dec 2026 (`ca-discovery-wave2-plan.md`; +54 jobs; seven Tier A Live). **Wave 3 Done** 9 Dec 2026 (`ca-discovery-wave3-plan.md`; Tier A +104 then Earthjustice Jobvite +14): PATH / Lucas Museum / Code for America / SFMOMA / ACLU NC / California Association of Food Banks / Earthjustice; holds Arc Institute / Asian Health Services / Sierra Club entity / Cornerstone Packard / Paycom LifeMoves / Recruitee Baker Street / EDF robots / BambooHR zero-job.
6. **Quality every batch** — company/gov/aggregator/name↔slug gates; probe before activate; Package 4 `org_focus` on every new source; skip failures and take the next CA board until 100.

**Next (USA state stream):** continue **Washington DC maximize** (user decision 10 December 2026 — not TX/NY). Floor 100 Live orgs; keep discovering past 100. DC Live **20**; gap ≈ **80**. Wave 3 investigate Done 11 December 2026; plan `dc-discovery-wave3-plan.md` approved the same day. Recommended later named W-40 is ForGood Inc only, after `dc-wave3-forgood-w40-plan.md` is approved. CA JazzHR leftovers (Living Goods, TechSoup, …) deferred until JazzHR reader. CA discovery waves 1–4 Done; six HTML holds remain Cloudflare/robots.

### 13.4a HTML probe wave — canaries Live / six held (8 December 2026)

Phase 0 under AidJobsBot then Live W-40. User approved activate of the three Phase 0 survivors despite 0-admit probes.

| Org | Outcome |
| --- | --- |
| **IIBA** | Probe 0 admit; source `79897ade` / crawl `b5168fb3` `warn` 0/0; kept active canary. |
| **Muso** | Probe 0/7 `no_qualifying_family`; source `c0c9167c` / crawl `6fa792f8` `warn` 0/0 canary. |
| **Heal the Bay** | Probe 0/2; source `081589a7` / crawl `d34685e4` `warn` 0/0 canary. |
| **Held** | Asia Foundation, ReSurge, Give2Asia, Fair Trade USA (robots 403), World Relief Sacramento (CF; national Lever already Live), Proximity Designs. |

Live sources after: **91**. CA scoreboard unchanged (~**23**; +0 jobs). Artefacts: `us-state-ca100-html-wave-phase0.csv` / `us-state-ca100-html-wave-probe.csv` / `us-state-ca100-onboard-html-wave.csv`.

### 13.5 Step 1 ATS pair — Kiva + NRDC Done (7–8 December 2026)

User approved probe/onboard of Kiva (Greenhouse) + NRDC (iCIMS) on 7 December 2026. NRDC held for iCIMS host expand; onboarded 8 December 2026 after PR #408 Live.

| Org | Outcome |
| --- | --- |
| **Kiva** | Probe `api` / `greenhouse-feed` 4/4 complete → pending → activate → first crawl `34126487-3d30-45e6-9757-82f1b74c1610` at 16:14:23 UTC status `ok`, 4 found / 4 inserted; listing complete, counted true. Source `6c48cae2-7553-4298-a62f-7d40b7c55713` (`org_type` ingo, `source_type` api). Fill rates description/posted_on/locations/location_raw/advert_language 100%, country 50%, city 25%, contract_type/deadline/salary_range_text 0%. **+4** jobs. Package 4 in PR #405. |
| **NRDC** | Live probe on 7 December fell through to **`general`** (0 admit) while host was outside `ELIGIBLE_HOSTS`. **Host expand Done** 8 December 2026 ([PR #408](https://github.com/AidJobs/AidJobs/pull/408), `8fda52dc`): third host `careers-nrdc.icims.com`, Job Locations, two-page `pr=` walk. After Render Live + onboard approve: probe `html` / `icims` 20/20 (page 1) → pending → activate → first crawl `e5d436cc-0714-42a0-960e-2b40cdff576b` at ~09:37–09:40 UTC status `ok`, 23 found / 23 inserted; listing complete (2 pages, expected 23), counted true, stop `all jobs read`. Source `2d851ffc-c058-4105-9220-6682c5951ff7` (`org_type` ingo, `source_type` html). Fill rates description/posted_on/locations/location_raw/contract_type/advert_language/deadline/country 100%, city 65.2%, salary_range_text 0%. **+23** jobs. |

Live sources after NRDC: **88** (87 active, Oxfam GB paused). CA Live from this stream ~**23** (prior ~22 + NRDC). Gap to 100 ≈ **77**.

Package 4 `org_focus` for NRDC in the Step 1 records PR (Kiva already in #405). Artefact: `us-state-ca100-onboard-kiva-nrdc-step1.csv`.


---

## 14. DC maximize — investigate + Pack 1 onboard Done 10 December 2026

**User decision (10 Dec 2026):** next USA state unit = **Washington DC** (not TX/NY). Ambition = thorough clean sweep / maximize (floor **100** Live orgs, keep going). JazzHR CA leftovers deferred.

**Tooling:** `tools/survey/us_state_dc100.py` (+ quality / curated bind / cool-down helpers). Artefacts `us-state-dc100-*`. Queue local-only (**4,409** eligible-with-finance).

**Results (investigate):**

| Measure | Count |
| --- | --- |
| P0b DC matches verified with jobs | 26 |
| Shortlist after curated + targeted merge | **30** |
| Overflow (beyond 100) | **0** (still under floor) |
| Quality Tier A ready (existing readers) | **15** (~159 jobs on boards) |
| BambooHR gated holds | **6** |
| Company rejects (Engine/Celsius/Blockchain/Fernandez) | **4** |

Plan: `dc-discovery-wave1-plan.md` — Pack 1 Tier A; Pack 2 BambooHR; later JazzHR/Workday/Rippling.

### 14.1 Pack 1 Tier A onboard — Done 10 December 2026

Cool-down re-check kept **14/15** (Brookings iCIMS dropped — zero jobs). WCK and C4ADS already Live (create 409). Evidence Action create hit existing Live board (trailing-slash URL); new duplicate soft-deleted; kept `7a4f7997`.

**Net-new onboarded (11), first crawls listing-complete / counted:** CSIS Greenhouse 26; APHA 13; NPR 10; Democracy Forward 9; Aspira 6; Partnership for Public Service 6; ONE Campaign 4; American Flood Coalition 3; Reproductive Freedom for All 2; Global Fishing Watch 2; Just Vision Workable 1. **+82** jobs. Live sources after: ~**132** (Oxfam GB paused). DC Live from this stream ~**13** (11 + WCK + C4ADS). Artefact `us-state-dc100-onboard-discovery-wave1.csv`. Package 4 `org_focus` in the Pack 1 records PR.

**Next:** Pack 2 allowlist, Render Live, and named W-40 Done the same day (see §14.3–§14.4). Continue DC discover toward 100+.

### 14.2 Pack 2 investigate — Done 10 December 2026

Read-only. DC Live recount **17** (Pack 1 eleven + WCK + C4ADS + Evidence Action + ICCT + CIVIC + already-Live WRI). Gap to floor 100 ≈ **83**.

Pack 2 allowlist propose (jobs > 0, robots allowed, not already Live): Refugees International **1**; 350.org **1**; Together for Girls **2**; Luminate **1**. Hold Presidents Alliance (EIN unbound). ICCT / CIVIC remain Live and stay out of the new allowlist pack.

Discover `--limit 80` added **0** shortlist rows (still **30**; overflow **0**). Curated recool-down **20/62** ok. Targeted probes found no new ready Tier A. Brookings search listing **3** jobs — hold for later iCIMS host expand. New America JazzHR **1** — later JazzHR pack. Plan `dc-discovery-wave2-plan.md`. Allowlist code / W-40 / Package 4 not started.

**Next:** approve wave 2 plan; then Pack 2 allowlist code.

### 14.3 Pack 2 BambooHR allowlist — Done 10 December 2026

Plan approved for `refugeesinternational`, `350`, `togetherforgirls`, and `luminate` only. Phase 0 AidJobsBot cool-down kept all four (jobs **1** / **1** / **2** / **1**). Reader allowlist expanded by those four tenants only; fixtures and tests added. Merged PR #474 as `28b975c5`. Render Live confirmed on `28b975c`. ICCT/CIVIC, Presidents Alliance, Brookings, and New America stay out.

### 14.4 Pack 2 BambooHR W-40 — Done 10 December 2026

Named W-40 after Render Live. Cool-down re-check kept all four. Probe → pending → activate → first crawl, one board at a time.

| Organisation | Result | Jobs |
| --- | --- | --- |
| Refugees International | Live `195baa20`; crawl `a98cd206`; 1 found / 1 inserted; listing complete, counted | **+1** |
| 350.org | Live `d8755076`; crawl `0983d6dc`; 1 found / 1 inserted; listing complete, counted | **+1** |
| Together for Girls | Held: probe found 2, admit **0** (`no_qualifying_structured_evidence`) | **0** |
| Luminate Foundation | Live `5fb342ca`; crawl `3d75a301`; 1 found / 1 inserted; listing complete, counted | **+1** |

**+3** jobs. Live sources after: **137** (136 active, Oxfam GB paused). DC Live **20** (gap to floor 100 ≈ **80**). Package 4 `org_focus` for the three new source ids. Read-only coverage: `live_sources=137` `library_ids=137` `sources_missing_org_focus=0` `gate_coverage=PASS`. Artefact `us-state-dc100-onboard-pack2-bamboohr.csv`. Records PR #476 merged as `ec801620cde1521a61a9d5079f48e090d2975d41` at approved head `5ecc60d6e9295ecb503b21c67b4735a099f3947b`.

**Next:** continue DC discover toward 100+. Wave 3 investigate is recorded in §14.5.

### 14.5 DC discover wave 3 — investigate Done 11 December 2026

Read-only. DC Live recount **20**; gap to floor 100 ≈ **80**. Together for Girls stays held and is not counted.

Discover `--resume --target 250 --limit 80` ran two slices because the first added **6** shortlist rows. The second added **8**. Shortlist **44**; overflow **0**; skips **209**. Stop reason: recorded `--limit 80` after the second slice. Targeted/curated pass not run under that budget.

Quality gates kept earlier rejects. AidJobsBot cool-down proposed ForGood Inc Workable **1** for a later named W-40, and ranked Radio Free Asia iCIMS **15** as a later host-expand pack. Other new rows were aggregator, company, or name/entity mismatches. Plan `dc-discovery-wave3-plan.md`. Artefacts `us-state-dc100-discovery-wave3-*` and updated `us-state-dc100-live-recount.csv`. No allowlist code; no host expand; no W-40; no Package 4; no crawl; no DB write.

**Plan approved** 11 December 2026. Approval records the later named W-40 plan for ForGood Inc only and does not start the onboard.

**Next:** approve `dc-wave3-forgood-w40-plan.md`. Do not mark the later ForGood W-40 or the Radio Free Asia host expand Done.

