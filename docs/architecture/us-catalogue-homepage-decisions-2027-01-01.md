# US catalogue and homepage working direction (1 January 2027)

**Status:** Agreed for now by the owner on 1 January 2027. Recorded by a docs-only pull request. This record changes no code, no production data, no crawl, no reindex and no live UI. It does not amend the contract. Each later build and merge still needs its own approval.

**Does not yet replace D-1 or D-6.** D-1 still says international development and UN jobs stay, later in a separate tab. D-6 still says keep existing international crawls and stop new international onboard. Today's live catalogue stays mixed until a later approved build.

**Live facts from the 1 January 2027 discussion** (read-only; they help the later steps):

- About 2,403 open jobs.
- 756 of those have country US.
- The Country filter still lists other countries.
- 18 state landings cover 163 jobs.

**Background:** D-1, D-4 and D-6 are in `technical-debt-plan.md` and `decisions.md`. The 30 December 2026 undated-newest-first decision stays in `job-freshness-decisions-2026-12-30.md` and `public-ux-direction.md`. Live homepage strings stay as recorded in `brand-positioning.md` until the later copy step. The 15 December 2026 homepage-copy condition (interest-registration tab) is in `technical-debt-plan.md` Addendum C.

## 1. Catalogue

AidJobs is for the US job market. The mixed many-country catalogue was the earlier idea.

- Jobs that do not fit the US job market leave the public US list.
- UN and international-development jobs stay only when a US citizen is eligible to apply, including jobs stationed elsewhere.
- Hide those jobs from the public US list first.
- Delete stored jobs only after a named count, a backup, and a separate production approval.

This working direction does not yet replace D-1 or D-6. Today's live catalogue stays mixed until a later approved build.

## 2. Homepage

- Recommended is newest first, using the earlier of the employer's posted date and the day AidJobs first saw the job.
- Desktop tabs match the phone: **All jobs**; **Closing in 7 days**; **UN & global**.
- **All jobs** is the US-market list.
- **UN & global** is only jobs a US citizen can apply for.
- Closing soon is a tab. The desktop right pane is reused for the open job.
- Paid employer jobs stay in their own labelled featured section.
- Recommended stays the same for every visitor.
- Hold #673: it still puts soonest-deadline jobs first and still serves the mixed catalogue.

The 30 December 2026 decision that undated jobs are sorted newest first stays recorded. Live homepage order, tabs and panes stay as they are until a later approved build.

## 3. Homepage copy (intended, not live)

Ship this copy only after the public list matches it. The live title, H1 and subhead stay until that later approved step. About, `llms.txt` and landing lines change in that same later copy step.

| Surface | Intended copy |
| --- | --- |
| Title | Nonprofit Jobs & AI Hiring Platform \| AidJobs |
| Meta description | Explore verified US nonprofit jobs at 501(c)(3) charities and foundations, or post jobs using AI job descriptions trained on real nonprofit postings. |
| Single H1 | Nonprofit Jobs & AI-Driven Hiring Platform |
| Hero | Browse verified nonprofit jobs across US 501(c)(3) charities and foundations, or post roles in minutes with AI job descriptions trained on nonprofit hiring data. |

- Use "verified" only when the public US list is the EIN-matched 501(c)(3) set.
- Keep the AI posting claim only when the interest-registration tab exists, the condition recorded on 15 December 2026.

## 4. Search

- The main place filter becomes **US State**, covering states in the D-4 phases.
- Keep **Remote in the US**, and **United States** for US jobs with no stored state.
- Remove countries that are not a fit for AidJobs from that search.
- **UN & global** keeps a duty-station place filter.
- State pages such as `/state/ca` stay.
- Do not switch the live Country filter in this docs PR.

## Recommended order

1. Record this working direction (this docs PR).
2. Later: match the public catalogue to the US-market list (hide first; live catalogue stays mixed until that approved build).
3. Later: switch the main place filter to US State.
4. Later: ship the intended homepage copy, after the public list matches it.
5. Later: delete stored jobs that left the public list, with a named count, a backup and its own production approval.

City flip remains the next build after this record. The tech-debt merge queue of 31 December 2026 is unchanged. Open PR #673 stays open and unmerged.
