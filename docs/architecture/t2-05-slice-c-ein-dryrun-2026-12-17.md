# T2-05 Slice C — EIN match production dry-run (17 December 2026)

**Purpose:** Record the read-only production dry-run of IRS EO BMF name matching against live `organisations` (~142). No `--apply`. No jobs writes. Tunnel closed after the run.

**PR:** [#562](https://github.com/AidJobs/AidJobs/pull/562) (branch `td/t2-05-slice-c-ein-match`). Matcher: `apps/backend/contracts/ein_match.py`, CLI `apps/backend/scripts/match_organisation_eins.py`. BMF path: `docs/architecture/t2-05-slice-c-irs-bmf-path-2026-12-17.md`.

**Method:** SSH tunnel → `scripts/with-readonly-db.ps1` → `aidjobs_readonly`. Proved `transaction_read_only: on` and `role: aidjobs_readonly`. Local BMF cache `tools/survey/raw/irs_eo{1-4}.csv` (1,990,059 rows loaded; no refresh download). Default dry-run (no `--apply`).

---

## Tallies

| Bucket | Count |
|--------|------:|
| Scanned organisations | **142** |
| Matched (exact normalized NAME, one active EIN) | **59** |
| … of which eligible (no `excluded_reason`) | **59** |
| … of which excluded by D-5 / non-c3 | **0** |
| Ambiguous (exact NAME hits ≥2 active EINs; no auto-write) | **2** |
| Unmatched | **81** |
| Would change on `--apply` | **140** (59 matched + 81 unmatched; ambiguous skipped) |

D-5 university / hospital / 501(c)(5) / 501(c)(6) exclusions fired on **zero** exact matches in this cohort (exact-name hits that passed were all subsection `03` without school/hospital foundation or name heuristics).

---

## Session proof (verbatim)

```text
mode: dry-run
transaction_read_only: on
role: aidjobs_readonly
scanned organisations: 142
matched: 59
  eligible (no excluded_reason): 59
  excluded (D-5 / non-c3): 0
ambiguous: 2
unmatched: 81
would_change on apply: 140
```

---

## Ambiguous (owner must resolve before any write for these rows)

| Organisation name | Candidate EINs (BMF) |
|-------------------|----------------------|
| Edify | 270892545, 824466245 |
| Project Hope | 204902489, 365043074 |

Recommendation: leave both unmatched until the owner picks one EIN (or confirms neither). Do not invent a pick in apply.

---

## Matched (59) — sample for owner review

All listed below would write `ein`, `irs_subsection=03`, `ein_match_basis=irs_bmf_name`, `ein_matched_at=now()`, `excluded_reason=NULL` on `--apply`.

| Name | EIN | Notes for owner |
|------|-----|-----------------|
| 350.org | 261150699 | |
| AbilityPath | 941156502 | |
| AGRA | 980513530 | |
| AI Alignment Foundation | 933967552 | |
| Amazima Ministries International Education and Empowerment for East | 611555718 | Truncated display name vs legal BMF NAME — still exact on stored `organisations.name` |
| California Academy of Sciences | 941156258 | Museum; not D-5 university/hospital — keep unless owner wants a museum carve-out later |
| California Association of Food Banks | 680392816 | |
| Center for Civilians in Conflict | 753130860 | |
| Center for Elders Independence | 943123446 | |
| Code for America Labs | 271067272 | |
| Common Future | 201544255 | |
| Cuso International | 300545486 | |
| Democracy Forward Foundation | 821007988 | |
| Donor Network West | 943062436 | |
| Earthjustice | 941730465 | |
| East-West Center | 680219690 | |
| Educate! | 841648607 | |
| Esalen Institute | 946114235 | |
| GLIDE Foundation | 941156481 | |
| Global Energy Monitor | 822723327 | |
| Granum Foundation | 853789001 | |
| Harriett Buhai Center for Family Law | 953943493 | |
| Heal the Bay | 954031055 | |
| Hively | 942379571 | |
| Imagine Worldwide | 820990106 | |
| International Center for Biosaline Agriculture | 981337190 | |
| International Council on Clean Transportation | 203076690 | |
| Larkin Street Youth Services | 942917999 | |
| Last Mile Health | 261401736 | |
| Lucas Museum of Narrative Art | 455600818 | Museum (same as Academy note) |
| Luminate Foundation | 413021147 | |
| MAP International | 362586390 | |
| Mercy for Animals | 542076145 | |
| MidPen Housing Corporation | 237089977 | |
| Mission Bit | 460945785 | |
| Mission Graduates | 237172909 | |
| Mozilla Foundation | 200097189 | |
| Nature Conservancy | 530242652 | |
| One Acre Fund | 203668110 | |
| ONE Campaign | 010593565 | |
| Pacific Legal Foundation | 942197343 | |
| People Assisting the Homeless | 953950196 | |
| Prosper Global | 911148123 | **Owner call:** confirm this EIN is the intended entity (exact NAME hit only) |
| Refugees International | 521224516 | |
| Reproductive Freedom for All Foundation | 521100361 | |
| Sandberg Goldberg Bernthal Family Foundation | 461194887 | |
| San Francisco Museum of Modern Art | 941156300 | Museum |
| Save the Redwoods League | 940843915 | |
| Textile Exchange | 331034726 | |
| The Agency Fund | 932219314 | |
| Thorn | 270943677 | |
| Tipping Point Community | 202121739 | |
| Trust for Public Land | 237222333 | |
| Unitary Fund | 831592799 | |
| **United Nations** | **990486994** | **Strong owner call — reject recommended:** BMF has an exact NAME `UNITED NATIONS` that is almost certainly **not** the UN system entity used on AidJobs; do not treat as verified nonprofit for cohort purposes without a separate decision |
| UpStart Bay Area | 263094076 | |
| VillageReach | 912083484 | |
| Westcoast Childrens Clinic | 942553319 | Spelling as stored (no apostrophe) |
| World Resources Institute | 521257057 | |

---

## Unmatched (81) — full list

On `--apply` these would set `ein_match_basis=unmatched` (and leave EIN null) so “say nothing” labelling can rely on verified rows only. Many are expected: foreign charities, IGOs, DBA vs legal name, consulting, or names that do not equal BMF `NAME` exactly.

1-StopAsia Fund; Access Services; ACLU Foundation of Northern California; ACTED; Acumen Fund; American Flood Coalition; American Public Health Association; Aspira Association; Blue Star Families; British Council; British Red Cross; C4ADS; Cascade Climate; CDP Worldwide; Center for Strategic and International Studies; Chan Zuckerberg Initiative; Church World Service; CIMMYT (International Maize and Wheat Improvement Center); Climate Cabinet; Clinton Foundation; Council of Europe Development Bank; Destiny Rescue; Disability Rights Fund; Ekō (SumOfUs); Enveritas; European Bank for Reconstruction and Development; Evidence Action; Fondazione AVSI; GiveDirectly; GiveWell; Global Fishing Watch; Global Fund for Women; Greenbelt Alliance; Habitat for Humanity Greater San Francisco; Helvetas; Human Appeal; Human Rights Watch; ICRC (or International Committee of the Red Cross); iDE Global; IMPACT Initiatives; International Center for Agricultural Research in the Dry Areas; International Institute of the Bay Area; International Institute of Tropical Agriculture (IITA); Islamic Development Bank; Just Vision; Kiva; Medair; Médecins du Monde; Médecins Sans Frontières USA (MSF USA); METR; MicroSave Consulting; Muso; National Public Radio; Natural Resources Defense Council; News Revenue Hub; Omidyar Network; Oxfam GB; Pacific Environment; Partnership for Public Service; Plan International; Plan International Canada Inc.; Première Urgence Internationale; Recidiviz; Resolve to Save Lives; SOS Children's Villages; Street Child; Technopolis Group; The Halo Trust; Tilting Futures; Trócaire; UNICEF; Vital Strategies; WaterAid; Water.org; Winrock International; World Bank Group; World Central Kitchen; WorldFish; World Relief; World Vision Australia; YLabs.

**Recommendation (fuzzy / next pass, not this apply):** several unmatched look like legal-name drift (e.g. Clinton Foundation → William J. Clinton Foundation / Bill, Hillary & Chelsea Clinton Foundation; ACLU of Northern California; Human Rights Watch; GiveDirectly). Secondary-key or alias matching is **out of this dry-run’s auto-write rules**. A later owner-approved alias table is the clean fix; do not loosen exact match in Slice C apply.

Consulting (e.g. MicroSave Consulting, Technopolis Group) correctly stay unmatched until proven nonprofit — leave them unmatched.

---

## Apply gate (do not run until the named phrase)

`--apply` is **not** approved by this report. When the owner is ready (after reviewing the United Nations row and the two ambiguous names at minimum):

1. Take / confirm a recent backup that includes `organisations`.
2. Merge #562 if not already on `main` (or run the merged script from tip).
3. Run apply only after saying the exact phrase below (tunnel + `aidjobs_app`; tax fields only).

**Exact apply phrase for the owner to use later:**

> Apply T2-05 Slice C EIN match now: run `match_organisation_eins.py --apply` as `aidjobs_app` for organisation tax fields only; exclude United Nations from the write; leave Edify and Project Hope unmatched until separately resolved.

(Adjust the exclude list in that phrase if the owner decides otherwise when approving.)

---

## Out of scope (unchanged)

Gate 8 FK apply; cohort / hub behaviour; crawl; reindex; inventing EINs; paid name APIs.
