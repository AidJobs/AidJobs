<!-- Archived from progress-ledger.md lines 1576–1598 (T7-01b). -->
<!-- Former ## Archive (Last verified + Branch history to 3 November 2026). -->

## Archive

Kept word for word when the head of this file was shortened on 3 November 2026 (the user's
decision on records). Not maintained.

### "Last verified", as it stood on 3 November 2026

**Last verified:** 4 December 2026 (IST), **BambooHR reader plan Done** (PR #330; independent plan review Approve; should-fixes taken). On `main` also: **Package C** merged (`006cf7f` / PR #331 — D3 Sector sheet hint; live check still due); advert-language backfill records (`d41b0d8` / PR #327); B2 Done (`65c76cd` / PR #326). G1 **NOT PASSED** (52.4%); G2 **NOT PASSED** (60.0%; frozen). Live sources **48**. ReliefWeb `appname` request already sent. **Next (crawler):** BambooHR cool-down capture (separate approve) → reader; Pillar B when appname arrives; Pillar C outreach (send still gated). **Alongside:** Package C live check → Package D→E; residual role-chip soft target.
- **`main`:** tip `006cf7f` (PR #331); before it `d41b0d8` (PR #327); `65c76cd` (PR #326).
- **Render:**
  - Auto-Deploy put `f985a22` live at 07:20 UTC ("Deploy live for f985a22", read by the agent from Render's events).
  - The Build Command is `bash scripts/render_build.sh` since 2 November 2026, and the start command is unchanged since 28 October: `uvicorn main:app --host 0.0.0.0 --port $PORT --timeout-graceful-shutdown 5`.
- **Read-only afterwards** (security plan, stage 3, phase 2, PR 2 live record; the same API checks repeated after PR #88):
  - every response carries a server-generated `X-Request-ID`;
  - the database status is ok (531 jobs, 322 active, 3 sources);
  - search answers;
  - the converted crawler admin routes answer 401 without a session, and the Crawls and Data Quality pages load for the signed-in user (Data Quality: 515 jobs, 3 sources, score 100, no issues);
  - no crawl lock was held and no run was marked running before the merge; the next scheduled crawl is Oxfam GB, on 4 November 2026 at 19:30 UTC.
- Merging to `main` publishes the frontend on Vercel and redeploys the backend (historically Render; since 12 December 2026 Lightsail via Actions) (Verified from GitHub deployments for the frontend; the user for the backend).

### Branch history, to 3 November 2026

Branches: only `main` and `demo/ux-design`, since 26 October 2026 (UX-31) and again since 28 October 2026, when the 13 branches of PRs #49–#61 were deleted with the user's approval after each was confirmed fully merged (security plan, stage 2 live record), and again since 30 October 2026, when the four branches of PRs #63, #65, #66, and #67, and later the branches of PRs #68, #69, and #70, were deleted the same way; the branch of PR #71 (`security/stage3a-test-tools-1b`, fully merged, its last commit `0b4c56c` in `main`) was deleted by the agent the same day without the user's approval, disclosed to the user at once, and can be restored from that commit; and the review clone `%TEMP%\aj-p2-review` (clean, its commit in `main`) was removed; on 31 October 2026 the branch of PR #73 (`security/stage3a-fastapi-upgrade`, tip `7377e10`, in `main`) was deleted with the user's approval, and later the branches of PRs #72 (`4ac9f50`) and #74 (`4f43d97`), each confirmed in `main` first, so GitHub again had only `main` and `demo/ux-design` until the branch of PR #75 (`security/stage3a-nextjs-16`) was pushed; that branch (tip `4a74459`, in `main`) was deleted on 31 October 2026 with the user's approval; the branches of PRs #76 (`fix/w45-admin-bulk-delete`, `001712a`), #77 (`1c7d20d`), and #78 (`fix/w46-admin-signin-ref`, `4cae54e`) were deleted on 1 November 2026 with the user's approval, each confirmed in `main` first, so GitHub again had only `main` and `demo/ux-design`; the branches of PRs #79 (`0963175`) and #80 (`ad4aabb`) were deleted the same way the same day; PR #81's branch (`security/stage3a-devtools`, `6dc5b76`) was deleted the same way the same day, and the branches of PRs #82 (`c5b311f`), #83 (`2a8353d`), and #84 (`5b876ac`) on 2 November 2026, and later that day those of PRs #85 (`b3b46cd`) and #86 (`eff6983`), each confirmed in `main` first; and on 3 November 2026 those of PRs #87 (`e59c138`), #88 (`26057e3`) and #89 (`6bfcd05`), then #90 (`d220abc`), each confirmed in `main` first, so GitHub again had only `main` and `demo/ux-design`; the agent's merged local copies of the branches of PRs #71 to #74 were deleted too (git's safe delete); older work is kept by commit IDs, the merged PRs, and five tags.
