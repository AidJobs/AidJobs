# DC wave 3 — named W-40 plan for ForGood Inc only

**Status:** Plan written 11 December 2026 after wave 3 plan approval. Not approved. Named W-40 not started. No production probe, pending, Activate, crawl, jobs database write, search reindex, or Package 4. Independent review: Approve with changes; the recommendation wording and the later Package 4 strategy pointers were taken.
**Why:** User decision 10 December 2026 — Washington DC maximize, floor **100** Live DC organisations, then keep going. Wave 3 ranked ForGood Inc as the one ready Tier A board. DC Live remains **20**; gap to 100 is about **80**.

**Hard rules (already decided):** AidJobsBot (`identity="crawler"`, User-Agent AidJobsBot/1.0) for the cool-down re-check; robots and refusals fail closed; no UA spoof / challenge solve / IP rotate; one primary source per organisation; do not invent an EIN; store the board URL, not a job URL; hold a board that would admit 0; the agent does not sign into admin. The user signs in for the named W-40 and signs out afterwards.

**User decisions this plan needs (only these):**
1. **Approve this plan** — covers the later named W-40 of ForGood Inc only, after Render Live confirmation and a separate named W-40 approval. Does **not** itself run the production probe, pending, Activate, crawl, or Package 4. Does **not** cover allowlist code, iCIMS host expand, Brookings, New America, Presidents Alliance, Results for America, Together for Girls, or any other board onboard.
2. **Later separate approvals:** Render Live confirmation on the tip that will run the probe; named W-40 for ForGood Inc only; Package 4 records after that onboard; merge approval naming each records head.

**Recommendation:** onboard **ForGood Inc** only, Workable board `https://apply.workable.com/for-good-daf/`, existing `workable-feed` reader, `source_type` `api`. Do not add Radio Free Asia, Brookings, or any other board to this pack.

---

## 1. Board

| Field | Value |
| --- | --- |
| Organisation | ForGood Inc (Workable account name ForGood, Inc.) |
| EIN | `680480736`, bound to the DC eligible-with-finance queue. Not invented. |
| Store URL | `https://apply.workable.com/for-good-daf/` |
| Do not store | `https://apply.workable.com/for-good-daf/j/5EB1D49100` (discover job URL) |
| Reader | existing `workable-feed`; account `for-good-daf` |
| Investigate cool-down | 11 December 2026; robots 200 allowed; feed HTTP 200; jobs **1**; sample title Chief Executive Officer |
| Already Live | No. Do not add a second source if create later returns 409 for this board. |
| `org_type` | Confirm at onboard. Recommend `foundation` if the organisation is a grantmaker or donor-advised fund; otherwise `ingo` if it is a nonprofit operator. Hold if the probe shows a company board. |
| `source_type` | `api` |

Evidence: `docs/architecture/source-survey/us-state-dc100-discovery-wave3-candidates.csv` and `us-state-dc100-discovery-wave3-cooldown.csv`.

The Workable reader is already on `main`. No allowlist or reader code is required for this board.

---

## 2. Sequence after this plan is approved

Do these in order. Stop at the first hold.

1. Merge the plan-approval records only after merge approval names that head. Do not start the named W-40 from an unmerged plan.
2. User confirms Render Live on the tip that includes the Workable reader and the merged plan records. The agent does not confirm Render Live by signing into Render.
3. User approves named W-40 for ForGood Inc only.
4. User signs into admin. Use the read-only browser guard for any agent view of admin pages, and never trigger a destructive control during verification.
5. AidJobsBot cool-down re-check: GET robots for `apply.workable.com`, then the public widget feed `https://apply.workable.com/api/v1/widget/accounts/for-good-daf` only. Do not request job-application pages. Fail closed on robots refusal, challenge, non-GET requirement, identity mismatch, or jobs **0**. If the re-check fails, hold the board and do not probe.
6. If the re-check still shows jobs greater than 0 and the account is still ForGood, Inc., probe the stored board URL. If the probe reader is not `workable-feed`, stop and hold. If admit is 0, hold; do not add pending; do not Activate; do not crawl.
7. If admit is greater than 0, add pending, Activate, and queue the first crawl for ForGood Inc only.
8. Record source id, crawl id, status, found/inserted, listing completeness, counted flag, probe reader, admit/reject, stored URL, and job delta. If create returns 409 because the board is already Live, do not add a second source.
9. Sign out after the admin work.
10. Package 4: add `org_focus` for the new source id only, update `EXPECTED_LIVE_SOURCE_IDS`, write `docs/architecture/source-survey/us-state-dc100-onboard-wave3-forgood.csv`, and update the ledger, strategy section 14, strategy section 9, and the strategy section 13.4 next pointer. Run the read-only sector coverage check. Open a records pull request. Do not merge it until merge approval names that head.
11. After a successful onboard, DC Live becomes **21** if ForGood Inc is net-new. Do not count it if it was held.
12. Continue DC discover toward and past 100 only after that later step is approved. Radio Free Asia stays a later iCIMS host-expand plan. Brookings host expand stays later.

---

## 3. Out of this plan

- Radio Free Asia iCIMS host expand, and Brookings host expand.
- New America JazzHR, California JazzHR leftovers, Presidents Alliance, Results for America, Together for Girls re-probe.
- ICCT or CIVIC re-allowlist, a second World Resources Institute source, or a second source for any organisation already Live.
- Allowlist code, host-expand code, Oracle AGRA, Render Live confirmation as part of plan approval, search reindex, or one giant W-40.

---

## 4. Rejected alternatives

| Option | Why reject |
| --- | --- |
| One giant W-40 | Approval hygiene; this pack is ForGood Inc only. |
| Store the `/j/` job URL | The source URL is the board root. |
| Onboard before this plan is approved | Named W-40 needs its own plan approval, Render Live confirmation, and named W-40 approval. |
| Probe if the cool-down re-check fails | Fail closed. |
| Keep a board that admits 0 | A board that would admit 0 stays held. |
| Invent an EIN or skip the bound EIN | The EIN is already bound; do not replace it. |
| Add Radio Free Asia to this pack | That board needs a later host expand first. |

---

## 5. Copy-ready approval lines

**Plan approve (next user decision):**

> Approve DC wave 3 ForGood Inc named W-40 plan `docs/architecture/dc-wave3-forgood-w40-plan.md`. This covers the later named W-40 of ForGood Inc only (`https://apply.workable.com/for-good-daf/`), after Render Live confirmation and a separate named W-40 approval. It does not cover the production probe, pending, Activate, crawl, Package 4, allowlist code, iCIMS host expand, Brookings, New America, Presidents Alliance, Results for America, Together for Girls, or any other board onboard.

**Named W-40 (later, after this plan is approved and Render Live is confirmed):**

> Approve named W-40 for ForGood Inc only — probe → pending → activate → first crawl; then Package 4 records PR.

**Merge approve (later):**

> Approve merge of the DC wave 3 plan-approval records PR at head `<SHA>`.
