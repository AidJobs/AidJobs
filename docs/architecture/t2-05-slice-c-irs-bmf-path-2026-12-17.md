# T2-05 Slice C — IRS EO BMF data path (17 December 2026)

**Purpose:** Document how Slice C obtains and filters the free IRS Exempt Organizations Business Master File (EO BMF) extract for EIN matching against AidJobs organisations (~140 names). Matcher scripts and `--apply` are out of scope for this note.

**Owner decision (T2-05 plan §7 #4):** IRS EO BMF first. Paid APIs are **not** used for this path.

---

## 1. Download URLs and refresh

Regional CSVs (filing-address `STATE` column), listed on the IRS EO BMF page and in `tools/survey/us_state_counts.py` as `EO_URLS`:

| Local name | URL |
|------------|-----|
| `irs_eo1.csv` | https://www.irs.gov/pub/irs-soi/eo1.csv |
| `irs_eo2.csv` | https://www.irs.gov/pub/irs-soi/eo2.csv |
| `irs_eo3.csv` | https://www.irs.gov/pub/irs-soi/eo3.csv |
| `irs_eo4.csv` | https://www.irs.gov/pub/irs-soi/eo4.csv |

IRS listing page (posting cadence; checked ~12/08/2026):  
https://www.irs.gov/charities-non-profits/exempt-organizations-business-master-file-extract-eo-bmf

**Refresh (reuse existing tool; do not invent a second downloader):**

```text
python tools/survey/us_state_counts.py download
```

That command writes under `tools/survey/raw/` and prints a short SHA-256 prefix per file. Prefer reusing an intact local cache; re-download only when a file is missing or corrupt.

**Codebook:** IRS Publication 5926 / EO BMF data dictionary for `STATUS`, `SUBSECTION`, `FOUNDATION`, and `NTEE_CD` meanings.

---

## 2. Local cache and gitignore hygiene

| Item | Value |
|------|--------|
| Cache directory | `tools/survey/raw/` |
| Expected files | `irs_eo1.csv` … `irs_eo4.csv` |
| Gitignore | `.gitignore` already has `/tools/survey/raw/` |

**Hygiene:** never commit the raw CSVs. Optional integrity note: after download, the script prints `sha256=` prefixes; P0 also recorded full SHA-256 values in `docs/architecture/source-survey/us-state-p0-manifest.json` for an earlier extract — recompute if a fresh download is taken for Slice C.

**Cache check (17 December 2026, Agent A):** all four files present locally (dated ~8 December 2026). **No refresh download was run** (reuse preferred).

---

## 3. Columns needed for Slice C matching

Confirmed against the **first line only** of local `tools/survey/raw/irs_eo1.csv` (17 December 2026). Full header (28 columns):

```text
EIN,NAME,ICO,STREET,CITY,STATE,ZIP,GROUP,SUBSECTION,AFFILIATION,CLASSIFICATION,RULING,DEDUCTIBILITY,FOUNDATION,ACTIVITY,ORGANIZATION,STATUS,TAX_PERIOD,ASSET_CD,INCOME_CD,FILING_REQ_CD,PF_FILING_REQ_CD,ACCT_PD,ASSET_AMT,INCOME_AMT,REVENUE_AMT,NTEE_CD,SORT_NAME
```

**Slice C matching / filter fields (must be present):**

| Column | Role |
|--------|------|
| `EIN` | Tax ID to store on match |
| `NAME` | Legal name for name matching |
| `STATUS` | Active-exemption filter |
| `SUBSECTION` | 501(c) class; `03` = 501(c)(3) |
| `FOUNDATION` | D-5 structural exclusions (school / hospital / etc.) |
| `NTEE_CD` | D-5 NTEE exclusions and classification |

Other header columns may be useful for ranking or admin display later; they are not required to open the BMF path.

---

## 4. Active STATUS and 501(c)(3)

Aligned with `tools/survey/us_state_counts.py` and Pub 5926 / EO info:

- **Active STATUS codes:** `01`, `02`, `25` (`ACTIVE_STATUS` in the survey script).
- **501(c)(3):** `SUBSECTION == '03'`.

Rows outside those STATUS codes, or with a non-`03` subsection, are not D-5 “verified nonprofit” candidates. In particular, 501(c)(5) and 501(c)(6) never pass the subsection gate.

---

## 5. D-5 exclusions (do not reinvent)

**Product rule (D-5 / T2-05 plan §7 #5):** nonprofit claim = stored EIN match to IRS 501(c)(3) charities, foundations, and humanitarian orgs. **Out of phase 1:** universities/schools, hospitals/health systems, 501(c)(6) trade associations, 501(c)(5) unions. Museums / media / institutes **in** if 501(c)(3) matched; universities / hospitals **out** even if 501(c)(3).

**Implementation already recorded — point at these, do not fork a second codebook for Slice C without owner approval:**

- Decision text: `docs/architecture/technical-debt-plan.md` (D-5); investigate / plan: `docs/architecture/t2-05-investigate-2026-12-17.md` §2.3 and §7.
- Survey patterns: `tools/survey/us_state_counts.py` — `exclusion_reason()`, foundation codes `10`–`14`, NTEE education (`B*`), hospital (`E20`/`E21`/`E22`/`E24`), congregation and unsuitable NTEE sets, plus school/hospital name heuristics when foundation/NTEE are thin.
- Strategy codebook: `docs/architecture/us-state-coverage-strategy.md` §4 / §11 (P0 applied the same active STATUS + c3 + exclusion stack).

Slice C should reuse that exclusion logic (or call the same helpers) so EIN matches do not mint “verified nonprofit” for D-5-excluded classes.

---

## 6. Paid APIs and insufficient BMF

- **Paid / commercial IRS or nonprofit APIs are not part of this path.** Owner chose free EO BMF for the ~140 organisation names first.
- If BMF name matching is **insufficient** (too many ambiguous / unmatched orgs after dry-run), **stop and ask the owner** before introducing another data source, a paid API, or a manual CSV override workflow.

---

## Related

- Investigate + plan: `docs/architecture/t2-05-investigate-2026-12-17.md` (Slice C)
- Downloader / filters: `tools/survey/us_state_counts.py`
- Prior P0 artefacts: `docs/architecture/source-survey/us-state-p0-manifest.json`
