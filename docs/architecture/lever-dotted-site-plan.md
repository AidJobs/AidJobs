# Lever dotted-site fix — Sandberg (`sgff.org`)

**Status:** **Done** 8 December 2026 (this PR).  
**Why:** CA-100 Batch 2 held Sandberg Goldberg Bernthal Family Foundation because Live `_LEVER_SITE` rejects site tokens with a `.`. Board `https://jobs.lever.co/sgff.org` is a real Lever site; public API `GET https://api.lever.co/v0/postings/sgff.org?mode=json` returns **1** open job (Verified read-only, 8 December 2026). Without the regex fix, W-40 probe cannot select `lever-feed` and Sandberg cannot store jobs toward the CA scoreboard.

**Hard rules (already decided):** honest crawler identity only; GET-only public Lever Postings API (existing reader); no production probe / Activate / crawl / jobs DB write in the code PR — Sandberg W-40 onboard stays a separate approve after Render Live on the tip.

**User decisions this plan needs (only these):**
1. **Approve this plan** — **Done** 8 December 2026 (covers the regex + tests + docs in one code PR; independent review and review fixes; not Render Live confirmation beyond naming it; not W-40 onboard).
2. **Merge approval naming the head** of the code PR.
3. **Separate approvals later:** Render Live on the tip; then W-40 Sandberg probe → pending → activate → first crawl + Package 4 in the onboard records PR. **Done** 8 December 2026 — Render Live on `9324361c`; source `241b4687-a4f2-4f7a-b91b-b530fdd4d5d2`; crawl `00d701db-fea3-4744-ac4b-e2bbdc9a81de` 1/1; Live sources **92**.

---

## 0. Investigation notes (8 December 2026)

| Claim | Evidence |
| --- | --- |
| Site parser rejects dots | `apps/backend/crawler_v2/ats_feeds.py` `_LEVER_SITE = ^/([A-Za-z0-9][A-Za-z0-9_-]*)(?:/.*)?$` — no `.` |
| Sandberg board URL | shortlist / Batch 2 Tier A: `https://jobs.lever.co/sgff.org` (foundation; 1 job) |
| API works with dotted site | WebFetch `api.lever.co/v0/postings/sgff.org?mode=json` → JSON array length 1; `hostedUrl` uses `jobs.lever.co/sgff.org/…` |
| Live hold reason | ledger Batch 2 (7 Dec 2026): “Sandberg Lever `sgff.org` blocked by Live `_LEVER_SITE` regex (API returns 1 job; dotted site not parsed)” |
| Existing Live Lever sites | hyphen/underscore only today (`wr`, `dnwest`, `cascade-climate`, …) — must keep working |

**Rejected alternatives**

| Option | Why reject |
| --- | --- |
| Onboard via `general` HTML on the Lever board page | Wrong reader; CA path needs `lever-feed` store; wastes a Live row if 0-admit |
| Hardcode `sgff.org` allowlist | Dotted sites are valid Lever sites; fix recognition once |
| Change board URL to a non-dotted alias | No alternate site slug published; API site **is** `sgff.org` |

---

## 1. Build sequence (one code PR after plan approve)

**Base tip:** current `origin/main` at build start (`e88ad386` or later).

1. **Code:** **Done** — `_LEVER_SITE` allows `.` (`[A-Za-z0-9_.-]*`). Host map / feed URL / admission / budget unchanged; still rejects `v0` / `postings`.
2. **Tests:** **Done** — `sgff.org` board + job-path parse; `first_request` API URL; hyphenated `cascade-climate`; `api.lever.co` path still None; EU/`wr` regressions kept.
3. **Docs in same PR:** **Done** — plan Status Done; ledger pointer (code only); strategy §13.4 Sandberg awaits Render + onboard.
4. **Out of this PR:** production probe, Activate, crawl, Package 4 for Sandberg; BambooHR allowlist; other Batch 2 holds (Ashby / timeouts / html 0-admit).

---

## 2. After merge (separate approves)

1. User confirms Render Live on the crawler tip.  
2. User approves W-40 Sandberg only: probe → pending → activate → first crawl (expect ~1 job) → Package 4 + records.  
3. Sign out after.

---

## 3. Safeguards

- No new network surface beyond existing Lever Postings GET.  
- No production write in the code PR.  
- Independent review of the regex change (must not loosen host recognition or admit `api.lever.co` paths as board sites — already gated by `_LEVER_BOARD_HOSTS`).
