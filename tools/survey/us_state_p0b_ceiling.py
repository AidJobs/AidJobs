"""P0b: per-state careers/ATS onboardable ceiling for USA state coverage.

Read-only. Joins public ATS board inventories + survey-confirmed boards to the
P0 AidJobs-eligible IRS EO BMF set (with finance), then tallies unique EINs by
state and reader class.

  python tools/survey/us_state_p0b_ceiling.py build

Inputs (raw, git-ignored):
  tools/survey/raw/irs_eo{1-4}.csv
  tools/survey/raw/job-board-directory.csv   # public board addresses (terms: free address list)

Inputs (committed survey):
  step-e-tenants.csv, step-f-confirmed.csv, us-ngo-discover-results.csv,
  first-wave.csv, organisations.csv (optional website stems)

Outputs:
  docs/architecture/source-survey/us-state-p0b-ceiling.csv
  docs/architecture/source-survey/us-state-p0b-matches.csv  (audit sample / full matches)
  docs/architecture/source-survey/us-state-p0b-manifest.json
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from us_state_counts import (  # noqa: E402
    ACTIVE_STATUS,
    EO_URLS,
    OUT,
    RAW,
    STATES_P0,
    classify_c3,
    money,
    sha256_file,
)

SURVEY = OUT

# Reader classes for the state-coverage funnel (strategy §6 P0b).
READY_NOW = frozenset({"Greenhouse", "Workable", "Lever", "Personio", "Teamtailor"})
BAMBOO = frozenset({"BambooHR"})
JAZZ = frozenset({"JazzHR"})
WORKDAY = frozenset({"Workday"})

PLATFORM_MAP = {
    "greenhouse": "Greenhouse",
    "workable": "Workable",
    "lever": "Lever",
    "personio": "Personio",
    "teamtailor": "Teamtailor",
    "bamboohr": "BambooHR",
    "jazzhr": "JazzHR",
    "workday": "Workday",
    "ashby": "Ashby",
    "recruitee": "Recruitee",
    "rippling": "Rippling",
}

# Trailing legal/org tokens stripped for O(1) core-name joins (no full-index scan).
LEGAL_TRAIL = (
    "INCORPORATED", "CORPORATION", "FOUNDATION", "ASSOCIATION", "ORGANIZATION",
    "ORGANISATION", "COMPANY", "LIMITED", "CHARITIES", "CHARITY", "SOCIETY",
    "TRUST", "FUND", "INC", "LLC", "LTD", "CORP", "CO", "ORG", "NFP", "USA", "US",
)

SLUG_SPLIT = re.compile(r"[^a-z0-9]+", re.IGNORECASE)


def compact(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def core_key(key: str) -> str:
    """Strip trailing legal suffixes from a compact key (GIVEDIRECTLYINC → GIVEDIRECTLY)."""
    out = key or ""
    changed = True
    while changed and len(out) >= 5:
        changed = False
        for suffix in LEGAL_TRAIL:
            if out.endswith(suffix) and len(out) - len(suffix) >= 5:
                out = out[: -len(suffix)]
                changed = True
                break
    return out


def slug_variants(slug: str) -> set[str]:
    """Compact keys derived from an ATS account / directory company slug."""
    raw = (slug or "").strip().lower()
    if not raw or raw.isdigit():
        return set()
    parts = [p for p in SLUG_SPLIT.split(raw) if p]
    variants = {compact(raw), compact(" ".join(parts))}
    if parts:
        variants.add(compact("".join(parts)))
    return {v for v in variants if len(v) >= 5}


def reader_class(system: str) -> str:
    if system in READY_NOW:
        return "ready_now"
    if system in BAMBOO:
        return "bamboohr"
    if system in JAZZ:
        return "jazzhr"
    if system in WORKDAY:
        return "workday"
    if system:
        return "other_ats"
    return "unknown"


def load_eligible() -> tuple[
    dict[str, list[dict]], dict[str, list[dict]], dict[str, list[dict]], int
]:
    """Build indexes: compact_name → orgs; core_name → orgs; by-state for top-N.

    Returns (by_compact, by_core, by_state_sorted, eligible_with_finance_count).
    """
    by_compact: dict[str, list[dict]] = defaultdict(list)
    by_core: dict[str, list[dict]] = defaultdict(list)
    by_state: dict[str, list[dict]] = defaultdict(list)
    seen: set[str] = set()
    finance_n = 0

    for name in EO_URLS:
        path = RAW / name
        if not path.exists():
            raise FileNotFoundError(f"Missing {path}; run us_state_counts.py download")
        with path.open(encoding="latin-1", newline="") as handle:
            for row in csv.DictReader(handle):
                ein = (row.get("EIN") or "").strip()
                if not ein or ein in seen:
                    continue
                seen.add(ein)
                state = (row.get("STATE") or "").strip().upper()
                if state not in STATES_P0:
                    continue
                if (row.get("STATUS") or "").strip() not in ACTIVE_STATUS:
                    continue
                if (row.get("SUBSECTION") or "").strip() != "03":
                    continue
                classified = classify_c3(row)
                if not classified["eligible"] or not classified["has_finance"]:
                    continue
                finance_n += 1
                amount = classified["rank_amount"]
                key = compact(classified["name"])
                org = {
                    "ein": ein,
                    "name": classified["name"],
                    "state": state,
                    "amount": amount,
                    "compact": key,
                }
                if key:
                    by_compact[key].append(org)
                    core = core_key(key)
                    if core and core != key:
                        by_core[core].append(org)
                    elif core:
                        by_core[core].append(org)
                by_state[state].append(org)

    for state in by_state:
        by_state[state].sort(key=lambda o: o["amount"], reverse=True)
    return by_compact, by_core, by_state, finance_n


def pick_unique(cands: list[dict]) -> dict | None:
    if not cands:
        return None
    eins = {c["ein"] for c in cands}
    if len(eins) == 1:
        return cands[0]
    # Same EIN duplicates only
    return None


def _lookup(
    by_compact: dict[str, list[dict]],
    by_core: dict[str, list[dict]],
    key: str,
) -> tuple[dict | None, str | None]:
    """O(1) exact then core lookup. Returns (org, kind_suffix) or (None, None)."""
    if not key or len(key) < 5:
        return None, None
    if key in by_compact:
        org = pick_unique(by_compact[key])
        if org:
            return org, "exact"
    core = core_key(key)
    for candidate in ({key, core} if core else {key}):
        if candidate in by_core:
            org = pick_unique(by_core[candidate])
            if org:
                return org, "core"
        if candidate in by_compact:
            org = pick_unique(by_compact[candidate])
            if org:
                return org, "exact"
    return None, None


def match_org(
    by_compact: dict[str, list[dict]],
    name: str = "",
    slug: str = "",
    by_core: dict[str, list[dict]] | None = None,
) -> tuple[dict | None, str]:
    """Return (org, match_kind) or (None, reason). O(1) — no full-index scan."""
    core_index = by_core or {}

    if name:
        key = compact(name)
        org, how = _lookup(by_compact, core_index, key)
        if org:
            return org, f"{how}_name"

    for variant in slug_variants(slug):
        org, how = _lookup(by_compact, core_index, variant)
        if org:
            return org, f"{how}_slug"
    return None, "unmatched"


def iter_board_candidates():
    """Yield dicts: system, slug, company_name, board_url, open_roles, source."""
    directory = RAW / "job-board-directory.csv"
    if directory.exists():
        with directory.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                platform = (row.get("platform") or "").strip().lower()
                system = PLATFORM_MAP.get(platform, "")
                if not system:
                    continue
                company = (row.get("company") or "").strip()
                token = (row.get("token") or "").strip()
                slug = company or token.split("/")[-1]
                yield {
                    "system": system,
                    "slug": slug,
                    "company_name": company.replace("-", " ") if company and not company.isdigit() else "",
                    "board_url": (row.get("board_url") or "").strip(),
                    "open_roles": money(row.get("open_roles")) or 0,
                    "source": "job-board-directory",
                }

    tenants = SURVEY / "step-e-tenants.csv"
    if tenants.exists():
        with tenants.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                system = (row.get("system") or "").strip()
                tenant = (row.get("tenant") or "").strip()
                if not system or not tenant:
                    continue
                yield {
                    "system": system,
                    "slug": tenant,
                    "company_name": tenant.replace("-", " "),
                    "board_url": (row.get("example") or "").strip(),
                    "open_roles": 0,
                    "source": "step-e-tenants",
                }

    confirmed = SURVEY / "step-f-confirmed.csv"
    if confirmed.exists():
        with confirmed.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                system = (row.get("system") or "").strip()
                if system.startswith("own site"):
                    system = "OwnSite"
                url = (row.get("careers_page") or "").strip()
                name = (row.get("name") or "").strip()
                if not name:
                    continue
                yield {
                    "system": system or "Unknown",
                    "slug": "",
                    "company_name": name,
                    "board_url": url,
                    "open_roles": money(row.get("jobs_seen")) or 0,
                    "source": "step-f-confirmed",
                }

    discover = SURVEY / "us-ngo-discover-results.csv"
    if discover.exists():
        with discover.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                system = (row.get("system") or "").strip()
                if not system:
                    continue
                yield {
                    "system": system,
                    "slug": "",
                    "company_name": (row.get("org_name") or "").strip(),
                    "board_url": (row.get("catalogue_url") or row.get("best_page") or "").strip(),
                    "open_roles": money(row.get("feed_jobs")) or money(row.get("jobs_seen_on_page")) or 0,
                    "source": "us-ngo-discover",
                }

    # first-wave with step_e_guess URLs (name-strong)
    first_wave = SURVEY / "first-wave.csv"
    if first_wave.exists():
        with first_wave.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                guess = (row.get("step_e_guess") or "").strip()
                name = (row.get("name") or "").strip()
                if not guess or not name:
                    continue
                system = ""
                low = guess.lower()
                if "greenhouse" in low:
                    system = "Greenhouse"
                elif "workable" in low:
                    system = "Workable"
                elif "lever.co" in low:
                    system = "Lever"
                elif "bamboohr" in low:
                    system = "BambooHR"
                elif "applytojob" in low or "jazz" in low:
                    system = "JazzHR"
                elif "personio" in low:
                    system = "Personio"
                elif "teamtailor" in low:
                    system = "Teamtailor"
                elif "myworkdayjobs" in low:
                    system = "Workday"
                yield {
                    "system": system or "Unknown",
                    "slug": "",
                    "company_name": name,
                    "board_url": guess,
                    "open_roles": money(row.get("unjobs_jobs")) or 0,
                    "source": "first-wave",
                }


def build(_args: argparse.Namespace) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    by_compact, by_core, by_state, finance_n = load_eligible()
    print(f"Eligible-with-finance orgs indexed: {finance_n:,}", flush=True)

    # Deduplicate boards by (system, board_url or slug)
    seen_board: set[str] = set()
    matches = []
    match_kinds = Counter()
    source_counts = Counter()
    system_counts = Counter()
    unmatched_ready = 0
    board_n = 0

    for board in iter_board_candidates():
        source_counts[board["source"]] += 1
        system_counts[board["system"]] += 1
        key = f"{board['system']}|{(board['board_url'] or board['slug']).lower()}"
        if key in seen_board:
            continue
        seen_board.add(key)
        board_n += 1

        org, kind = match_org(
            by_compact,
            name=board["company_name"],
            slug=board["slug"],
            by_core=by_core,
        )
        if not org:
            if reader_class(board["system"]) in {"ready_now", "bamboohr", "jazzhr"}:
                unmatched_ready += 1
            continue
        match_kinds[kind] += 1
        rclass = reader_class(board["system"])
        matches.append({
            "ein": org["ein"],
            "irs_name": org["name"],
            "state": org["state"],
            "irs_amount": org["amount"],
            "system": board["system"],
            "reader_class": rclass,
            "board_url": board["board_url"],
            "board_slug": board["slug"],
            "board_company": board["company_name"],
            "open_roles_hint": board["open_roles"],
            "match_kind": kind,
            "source": board["source"],
        })

    print(f"Unique boards considered: {board_n:,}; matches: {len(matches):,}", flush=True)

    # Unique EIN per state × reader_class (one board per org — keep highest open_roles then amount)
    best: dict[tuple[str, str], dict] = {}
    for row in matches:
        key = (row["ein"], row["reader_class"])
        prev = best.get(key)
        if prev is None or (row["open_roles_hint"], row["irs_amount"]) > (
            prev["open_roles_hint"], prev["irs_amount"]
        ):
            best[key] = row

    # Also unique EIN overall best class priority: ready_now > bamboohr > jazzhr > workday > other
    class_rank = {"ready_now": 0, "bamboohr": 1, "jazzhr": 2, "workday": 3, "other_ats": 4, "unknown": 5}
    best_ein: dict[str, dict] = {}
    for row in best.values():
        prev = best_ein.get(row["ein"])
        if prev is None or class_rank.get(row["reader_class"], 9) < class_rank.get(prev["reader_class"], 9):
            best_ein[row["ein"]] = row

    # Per-state tallies
    ceiling_rows = []
    states_short_easy = []
    states_short_ready = []
    for state in STATES_P0:
        in_state = [r for r in best_ein.values() if r["state"] == state]
        by_class = Counter(r["reader_class"] for r in in_state)
        ready = by_class.get("ready_now", 0)
        bamboo = by_class.get("bamboohr", 0)
        jazz = by_class.get("jazzhr", 0)
        workday = by_class.get("workday", 0)
        other = by_class.get("other_ats", 0) + by_class.get("unknown", 0)
        easy = ready + bamboo + jazz
        # Top-200 eligible: how many matched any easy class?
        top200 = {o["ein"] for o in by_state[state][:200]}
        top200_easy = sum(
            1 for r in in_state
            if r["ein"] in top200 and r["reader_class"] in {"ready_now", "bamboohr", "jazzhr"}
        )
        top200_ready = sum(
            1 for r in in_state
            if r["ein"] in top200 and r["reader_class"] == "ready_now"
        )
        if ready < 100:
            states_short_ready.append(state)
        if easy < 100:
            states_short_easy.append(state)
        ceiling_rows.append({
            "state": state,
            "eligible_with_finance": len(by_state[state]),
            "matched_ready_now": ready,
            "matched_bamboohr": bamboo,
            "matched_jazzhr": jazz,
            "matched_workday": workday,
            "matched_other_ats": other,
            "matched_easy_total": easy,
            "top200_matched_ready_now": top200_ready,
            "top200_matched_easy": top200_easy,
            "hits_100_ready_now": "yes" if ready >= 100 else "",
            "hits_100_easy": "yes" if easy >= 100 else "",
        })

    ceiling_path = OUT / "us-state-p0b-ceiling.csv"
    fields = list(ceiling_rows[0].keys())
    with ceiling_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(ceiling_rows)

    matches_path = OUT / "us-state-p0b-matches.csv"
    match_fields = [
        "ein", "irs_name", "state", "irs_amount", "system", "reader_class",
        "board_url", "board_slug", "board_company", "open_roles_hint",
        "match_kind", "source",
    ]
    # Prefer one row per EIN (best_ein)
    with matches_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=match_fields)
        writer.writeheader()
        for row in sorted(best_ein.values(), key=lambda r: (-r["irs_amount"], r["state"], r["irs_name"])):
            writer.writerow({k: row.get(k, "") for k in match_fields})

    files_meta = []
    for name in list(EO_URLS) + ["job-board-directory.csv"]:
        path = RAW / name
        if path.exists():
            files_meta.append({"file": name, "bytes": path.stat().st_size, "sha256": sha256_file(path)})

    manifest = {
        "built_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "eligible_with_finance": finance_n,
        "unique_matched_eins": len(best_ein),
        "match_kinds": dict(match_kinds.most_common()),
        "board_sources_seen": dict(source_counts.most_common()),
        "board_systems_seen": dict(system_counts.most_common()),
        "unmatched_ready_family_boards": unmatched_ready,
        "states_below_100_ready_now": states_short_ready,
        "states_below_100_easy": states_short_easy,
        "states_hitting_100_ready_now": [r["state"] for r in ceiling_rows if r["hits_100_ready_now"]],
        "states_hitting_100_easy": [r["state"] for r in ceiling_rows if r["hits_100_easy"]],
        "reader_classes": {
            "ready_now": sorted(READY_NOW),
            "bamboohr": sorted(BAMBOO),
            "jazzhr": sorted(JAZZ),
            "workday": sorted(WORKDAY),
        },
        "notes": [
            "Match requires unique EIN after compact-name / core-name / slug join to P0 eligible-with-finance.",
            "Core-name strips trailing legal tokens (INC, FOUNDATION, …) for O(1) joins; no full-index substring scan.",
            "job-board-directory company fields are often slugs; slug matches require unique EIN (len>=5).",
            "JazzHR / BambooHR inventory outside step-e + survey is thin in the public directory (no JazzHR/BambooHR rows there).",
            "Ceiling is an upper bound on name-matched boards, not live probe success.",
            "Directory terms: public address list stated free to pull; AidJobs still self-probes before onboard.",
        ],
        "source_files": files_meta,
        "outputs": {
            "ceiling": str(ceiling_path.relative_to(HERE.parents[1])).replace("\\", "/"),
            "matches": str(matches_path.relative_to(HERE.parents[1])).replace("\\", "/"),
        },
    }
    manifest_path = OUT / "us-state-p0b-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {ceiling_path}")
    print(f"Wrote {matches_path} ({len(best_ein):,} unique EINs)")
    print(f"Wrote {manifest_path}")
    print(f"States hitting 100 ready_now: {manifest['states_hitting_100_ready_now'] or 'none'}")
    print(f"States hitting 100 easy (ready+bamboo+jazz): {manifest['states_hitting_100_easy'] or 'none'}")
    print(f"States short of 100 easy: {len(states_short_easy)}")
    print("Match kinds:", match_kinds.most_common())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build").set_defaults(func=build)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
