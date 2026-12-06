"""P0: per-state IRS EO BMF counts for the USA state-coverage strategy.

Read-only. Downloads stay under tools/survey/raw/ (git-ignored). Committed outputs:
  docs/architecture/source-survey/us-state-p0-counts.csv
  docs/architecture/source-survey/us-state-p0-exclusions.csv
  docs/architecture/source-survey/us-state-p0-manifest.json

Codebook: docs/architecture/us-state-coverage-strategy.md §4 (amended 7 Dec 2026).

  python tools/survey/us_state_counts.py download
  python tools/survey/us_state_counts.py build
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW = HERE / "raw"
OUT = ROOT / "docs" / "architecture" / "source-survey"
STRATEGY = ROOT / "docs" / "architecture" / "us-state-coverage-strategy.md"

# Regional extracts (filing-address STATE column). Posted 11/10/2026 on IRS page.
EO_URLS = {
    "irs_eo1.csv": "https://www.irs.gov/pub/irs-soi/eo1.csv",
    "irs_eo2.csv": "https://www.irs.gov/pub/irs-soi/eo2.csv",
    "irs_eo3.csv": "https://www.irs.gov/pub/irs-soi/eo3.csv",
    "irs_eo4.csv": "https://www.irs.gov/pub/irs-soi/eo4.csv",
}

# 50 states + DC (P0 scope). Territories counted in manifest extras only.
STATES_P0 = (
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO",
    "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA",
    "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
)

# Active exemption statuses present in the public EO BMF extract (Pub 5926 / eo-info).
ACTIVE_STATUS = frozenset({"01", "02", "25"})

# Foundation codes (eo-info.pdf): school / hospital / church / governmental.
FOUNDATION_CHURCH = "10"
FOUNDATION_SCHOOL = "11"
FOUNDATION_HOSPITAL = "12"
FOUNDATION_COLLEGE_GOV = "13"  # benefit of college/uni owned by governmental unit
FOUNDATION_GOVERNMENTAL = "14"

# Private foundation / operating foundation codes — INCLUDED (user 7 Dec 2026).
FOUNDATION_PRIVATE = frozenset({"02", "03", "04", "09"})

# NTEE major / specific codes to drop (Urban Institute NTEE-CC).
NTEE_EDUCATION_MAJOR = "B"
NTEE_HOSPITAL = frozenset({"E20", "E21", "E22", "E24"})  # general / community / specialty hospitals
# Congregations (not faith-based operating charities coded elsewhere).
NTEE_CONGREGATION = frozenset({
    "X20", "X21", "X22", "X30", "X40", "X50", "X70",  # Christian, Jewish, Islamic, Buddhist, Hindu, etc.
})
# HOA, recreational/sports clubs, fraternal, cemeteries (c3 rows that still appear).
NTEE_UNSUITABLE = frozenset({
    "L50",  # homeowners / condo associations
    "N40", "N50", "N52", "N60", "N61", "N62", "N63", "N64", "N6A",  # recreation / sports clubs
    "Y40", "Y41", "Y42", "Y43", "Y44",  # fraternal beneficiary / lodges
    "Y50",  # cemeteries
})

# Strong school-name signals when NTEE is blank and foundation is not already school.
# Avoid bare "ACADEMY" / "INSTITUTE" (too many false positives).
SCHOOL_NAME_RE = re.compile(
    r"\b("
    r"SCHOOL\s+DISTRICT|BOARD\s+OF\s+EDUCATION|PUBLIC\s+SCHOOLS|"
    r"COMMUNITY\s+COLLEGE|JUNIOR\s+COLLEGE|STATE\s+UNIVERSITY|"
    r"UNIVERSITY\s+OF\b|\bUNIVERSITY\b|"
    r"\bCOLLEGE\b|"
    r"PARENT[- ]TEACHER|^\s*PTA\b|\bPTA\s|\bPTO\s|"
    r"HIGH\s+SCHOOL|MIDDLE\s+SCHOOL|ELEMENTARY\s+SCHOOL|"
    r"CHARTER\s+SCHOOL|INDEPENDENT\s+SCHOOL"
    r")\b",
    re.IGNORECASE,
)

# Hospital-name signals when NTEE blank / foundation not 12 (catch systems miscoded).
HOSPITAL_NAME_RE = re.compile(
    r"\b("
    r"HOSPITAL|MEDICAL\s+CENTER|HEALTH\s+SYSTEM|HEALTHCARE\s+SYSTEM|"
    r"HEALTH\s+CARE\s+SYSTEM|REGIONAL\s+MEDICAL|CHILDREN'?S\s+HOSPITAL"
    r")\b",
    re.IGNORECASE,
)

COUNTS_FIELDS = [
    "state",
    "eo_total",
    "eo_active",
    "c3_total",
    "c3_public_charity",
    "c3_private_foundation",
    "after_edu_exclude",
    "aidjobs_eligible",
    "aidjobs_eligible_with_finance",
    "top_100_cutoff_revenue",
    "top_100_cutoff_basis",
    "states_below_100_eligible",
    "states_below_100_with_finance",
]


def money(value: str | None) -> int | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def ntee_prefix(ntee: str) -> str:
    return (ntee or "").strip().upper()


def is_public_charity_foundation(code: str) -> bool:
    """501(c)(3) public-charity foundation codes (not private foundation)."""
    return code in {
        "10", "11", "12", "13", "14", "15", "16", "17", "18",
        "21", "22", "23", "24",
    }


def rank_amount(row: dict) -> tuple[int, str]:
    """Best financial figure for ranking: revenue, else income, else assets."""
    for key, label in (
        ("REVENUE_AMT", "revenue"),
        ("INCOME_AMT", "income"),
        ("ASSET_AMT", "assets"),
    ):
        amount = money(row.get(key))
        if amount is not None and amount > 0:
            return amount, label
    return 0, "none"


def exclusion_reason(row: dict) -> str | None:
    """Return the first codebook reason to drop a 501(c)(3), or None if eligible.

    Order is intentional: status/subsection handled before call; then structural
    foundation codes; then NTEE; then name heuristics for miscoded rows.
    """
    foundation = (row.get("FOUNDATION") or "").strip()
    ntee = ntee_prefix(row.get("NTEE_CD") or "")
    name = row.get("NAME") or ""

    if foundation == FOUNDATION_CHURCH:
        return "church_foundation_10"
    if foundation == FOUNDATION_SCHOOL:
        return "school_foundation_11"
    if foundation == FOUNDATION_HOSPITAL:
        return "hospital_foundation_12"
    if foundation == FOUNDATION_COLLEGE_GOV:
        return "college_gov_foundation_13"
    if foundation == FOUNDATION_GOVERNMENTAL:
        return "governmental_foundation_14"

    if ntee.startswith(NTEE_EDUCATION_MAJOR):
        return "education_ntee_B"
    if ntee[:3] in NTEE_HOSPITAL:
        return "hospital_ntee_E"
    if ntee[:3] in NTEE_CONGREGATION:
        return "congregation_ntee_X"
    if any(ntee.startswith(code) for code in NTEE_UNSUITABLE):
        return "unsuitable_ntee_hoa_sports_fraternal_cemetery"

    # Name heuristics only when foundation/NTEE did not already classify.
    if SCHOOL_NAME_RE.search(name):
        return "school_name_heuristic"
    if HOSPITAL_NAME_RE.search(name):
        return "hospital_name_heuristic"

    return None


def classify_c3(row: dict) -> dict:
    """Classify one active 501(c)(3) row."""
    foundation = (row.get("FOUNDATION") or "").strip()
    reason = exclusion_reason(row)
    amount, basis = rank_amount(row)
    public = is_public_charity_foundation(foundation) and foundation not in FOUNDATION_PRIVATE
    private = foundation in FOUNDATION_PRIVATE
    # Some c3 rows have foundation 00 or blank in edge cases — treat as public-charity unknown.
    if not public and not private:
        public = True
    return {
        "ein": (row.get("EIN") or "").strip(),
        "name": row.get("NAME") or "",
        "state": (row.get("STATE") or "").strip().upper(),
        "foundation": foundation,
        "ntee": ntee_prefix(row.get("NTEE_CD") or ""),
        "is_public_charity": public,
        "is_private_foundation": private,
        "excluded": reason is not None,
        "exclusion_reason": reason or "",
        "after_edu": reason not in {
            "school_foundation_11",
            "college_gov_foundation_13",
            "education_ntee_B",
            "school_name_heuristic",
        } if reason else True,
        "eligible": reason is None,
        "rank_amount": amount,
        "rank_basis": basis,
        "has_finance": amount > 0,
    }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(_args: argparse.Namespace) -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, url in EO_URLS.items():
        dest = RAW / name
        print(f"GET {url} -> {dest}")
        request = Request(url, headers={"User-Agent": "AidJobsP0Counts/1.0 (care@aidjobs.co)"})
        with urlopen(request, timeout=600) as response, dest.open("wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        print(f"  {dest.stat().st_size:,} bytes  sha256={sha256_file(dest)[:16]}…")
    return 0


def build(_args: argparse.Namespace) -> int:
    OUT.mkdir(parents=True, exist_ok=True)

    eo_total = Counter()
    eo_active = Counter()
    c3_total = Counter()
    c3_public = Counter()
    c3_private = Counter()
    after_edu = Counter()
    eligible = Counter()
    eligible_finance = Counter()
    exclusion_counts = Counter()
    exclusion_by_state: dict[str, Counter] = defaultdict(Counter)
    eligible_amounts: dict[str, list[tuple[int, str]]] = defaultdict(list)

    files_meta = []
    for name in EO_URLS:
        path = RAW / name
        files_meta.append({
            "file": name,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })

    total_rows = 0
    duplicate_skipped = 0
    seen: set[str] = set()
    other_geo = Counter()

    for source, row in _iter_unique(seen):
        total_rows += 1
        state = (row.get("STATE") or "").strip().upper()
        if state not in STATES_P0:
            other_geo[state or "(blank)"] += 1
            # Still count only P0 states in the main table; extras go to manifest.
            continue

        eo_total[state] += 1
        status = (row.get("STATUS") or "").strip()
        if status not in ACTIVE_STATUS:
            continue
        eo_active[state] += 1

        subsection = (row.get("SUBSECTION") or "").strip()
        if subsection != "03":
            continue
        c3_total[state] += 1

        classified = classify_c3(row)
        if classified["is_private_foundation"]:
            c3_private[state] += 1
        if classified["is_public_charity"]:
            c3_public[state] += 1

        # after_edu = still in after education-only drops (may still be hospital/church/etc.).
        edu_reasons = {
            "school_foundation_11",
            "college_gov_foundation_13",
            "education_ntee_B",
            "school_name_heuristic",
        }
        if classified["exclusion_reason"] not in edu_reasons:
            after_edu[state] += 1

        if classified["excluded"]:
            reason = classified["exclusion_reason"]
            exclusion_counts[reason] += 1
            exclusion_by_state[state][reason] += 1
            continue

        eligible[state] += 1
        eligible_amounts[state].append((classified["rank_amount"], classified["rank_basis"]))
        if classified["has_finance"]:
            eligible_finance[state] += 1

    below_100_eligible = []
    below_100_finance = []
    count_rows = []
    for state in STATES_P0:
        amounts = sorted(eligible_amounts[state], key=lambda item: item[0], reverse=True)
        cutoff = ""
        cutoff_basis = ""
        if len(amounts) >= 100:
            cutoff = str(amounts[99][0])
            cutoff_basis = amounts[99][1]
        if eligible[state] < 100:
            below_100_eligible.append(state)
        if eligible_finance[state] < 100:
            below_100_finance.append(state)
        count_rows.append({
            "state": state,
            "eo_total": eo_total[state],
            "eo_active": eo_active[state],
            "c3_total": c3_total[state],
            "c3_public_charity": c3_public[state],
            "c3_private_foundation": c3_private[state],
            "after_edu_exclude": after_edu[state],
            "aidjobs_eligible": eligible[state],
            "aidjobs_eligible_with_finance": eligible_finance[state],
            "top_100_cutoff_revenue": cutoff,
            "top_100_cutoff_basis": cutoff_basis,
            "states_below_100_eligible": "yes" if state in below_100_eligible else "",
            "states_below_100_with_finance": "yes" if state in below_100_finance else "",
        })

    counts_path = OUT / "us-state-p0-counts.csv"
    with counts_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COUNTS_FIELDS)
        writer.writeheader()
        writer.writerows(count_rows)

    excl_path = OUT / "us-state-p0-exclusions.csv"
    excl_fields = ["exclusion_reason", "national_count"] + list(STATES_P0)
    with excl_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=excl_fields)
        writer.writeheader()
        for reason, national in exclusion_counts.most_common():
            row = {"exclusion_reason": reason, "national_count": national}
            for state in STATES_P0:
                row[state] = exclusion_by_state[state].get(reason, 0)
            writer.writerow(row)

    manifest = {
        "built_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "irs_page_posting_date": "2026-11-10",
        "irs_page_record_count_claimed": 1_984_891,
        "source_files": files_meta,
        "unique_eins_scanned_all_geographies": None,  # filled below
        "p0_states": list(STATES_P0),
        "rows_in_p0_states_eo_total": sum(eo_total.values()),
        "c3_in_p0_states": sum(c3_total.values()),
        "aidjobs_eligible_p0": sum(eligible.values()),
        "aidjobs_eligible_with_finance_p0": sum(eligible_finance.values()),
        "states_below_100_eligible": below_100_eligible,
        "states_below_100_with_finance": below_100_finance,
        "exclusion_totals": dict(exclusion_counts.most_common()),
        "other_geography_counts": dict(other_geo.most_common()),
        "codebook": {
            "include": "501(c)(3) public charities and private foundations; active STATUS 01/02/25",
            "exclude_education": "FOUNDATION 11/13; NTEE B*; school-name heuristic",
            "exclude_hospital": "FOUNDATION 12; NTEE E20/E21/E22/E24; hospital-name heuristic",
            "exclude_church": "FOUNDATION 10; congregation NTEE X20–X70",
            "exclude_other": "FOUNDATION 14; HOA/sports/fraternal/cemetery NTEE",
            "foundations": "included (user 2026-12-07)",
            "hospitals": "excluded by default (user lean 2026-12-07)",
            "strategy_doc": str(STRATEGY.relative_to(ROOT)).replace("\\", "/"),
        },
        "outputs": {
            "counts": str(counts_path.relative_to(ROOT)).replace("\\", "/"),
            "exclusions": str(excl_path.relative_to(ROOT)).replace("\\", "/"),
        },
    }

    # Full unique EIN scan size (including non-P0 geo) for cross-check vs IRS 1,984,891.
    all_unique = len(seen)
    # `seen` only has P0? No — _iter_unique adds all EINs before geo filter.
    # Fix: track all eins in _iter_unique properly.
    manifest["unique_eins_scanned_all_geographies"] = all_unique
    manifest["note"] = (
        "eo_total is all EO rows in the state (any subsection). "
        "c3_* and eligibility are STATUS-active 501(c)(3) only. "
        "top_100_cutoff uses revenue, else income, else assets among aidjobs_eligible."
    )

    manifest_path = OUT / "us-state-p0-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {counts_path}")
    print(f"Wrote {excl_path}")
    print(f"Wrote {manifest_path}")
    print(f"P0 EO rows: {sum(eo_total.values()):,}")
    print(f"P0 c3: {sum(c3_total.values()):,}")
    print(f"P0 eligible: {sum(eligible.values()):,}")
    print(f"P0 eligible with finance: {sum(eligible_finance.values()):,}")
    print(f"States <100 eligible: {below_100_eligible or 'none'}")
    print(f"States <100 with finance: {below_100_finance or 'none'}")
    print("Top exclusion reasons:")
    for reason, count in exclusion_counts.most_common(8):
        print(f"  {reason}: {count:,}")
    return 0


def _iter_unique(seen: set[str]):
    for name in EO_URLS:
        path = RAW / name
        with path.open(encoding="latin-1", newline="") as handle:
            for row in csv.DictReader(handle):
                ein = (row.get("EIN") or "").strip()
                if not ein:
                    continue
                if ein in seen:
                    continue
                seen.add(ein)
                yield name, row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("download").set_defaults(func=download)
    commands.add_parser("build").set_defaults(func=build)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
