"""Open-job parity, step 1 (technical-debt plan T2-01; ledger W-63): tests only, no change.

"Is this job open?" is written many times: SQL in the search, facets, landing and title-facts
queries, Python in the job page, the in-memory search index and the crawler's writer, and
TypeScript on the website. This file runs one fixture set through every copy and fails when a
copy differs from the rule, or when a new copy appears that this file does not know about.

The rule (contract section 6, growth plan 4.3): a job is open when its status is exactly
'active', it is not hidden (deleted_at is empty), and it has no deadline or its deadline is on
or after the day being asked about. Three clocks exist today and are tested separately:
the database's day (SQL CURRENT_DATE), the server's UTC day (the index) and the visitor's day.

Known disagreements are recorded in KNOWN_DIFFERENCES and in the *_known_* tests below: each
asserts that the disagreement still exists, so fixing one without updating this file fails the
suite. T2-01 step 2 (the single module) removes them. The database-backed half is
tests/test_open_job_parity_db.py.

The fixture file tests/fixtures/open_job_parity.json is shared with the website's own test
(apps/frontend, chat 2): `open_by_deadline` is the answer for rows that are already in the open
set, which is all the website and the index ever see.
"""

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import public_job, title_facts_cache
from app import public_search_index as psi
from contracts import persist

BACKEND = Path(__file__).resolve().parents[1]
FIXTURE_FILE = Path(__file__).parent / "fixtures" / "open_job_parity.json"
FRONTEND_JOBS = BACKEND.parent / "frontend" / "lib" / "site" / "jobs.ts"

# The day the Python copies are asked about. Fixture deadlines are offsets from it.
DAY = date(2026, 12, 15)

STATUSES = ("active", "expired", "paused", "", None, "ACTIVE", "Active", " active")
HIDDEN = (False, True)
DEADLINE_OFFSETS = (None, -400, -1, 0, 1, 400)
VISITOR_SHIFTS = (-1, 0, 1)  # the visitor's calendar day minus the UTC day


def rule_open(status, hidden, offset):
    """The rule, written once."""
    return status == "active" and not hidden and (offset is None or offset >= 0)


def open_for_visitor(offset, shift):
    """Open in the index's set, and not past on the visitor's own calendar (UX-08)."""
    return offset is None or offset >= max(0, shift)


def build_cases():
    cases = []
    for status in STATUSES:
        for hidden in HIDDEN:
            for offset in DEADLINE_OFFSETS:
                cases.append(
                    {
                        "id": len(cases) + 1,
                        "status": status,
                        "hidden": hidden,
                        "deadline_offset_days": offset,
                        "open": rule_open(status, hidden, offset),
                        # Rows already in the open set: only the deadline decides.
                        "open_by_deadline": offset is None or offset >= 0,
                        "open_for_visitor": {
                            str(s): open_for_visitor(offset, s) for s in VISITOR_SHIFTS
                        },
                    }
                )
    return cases


CASES = build_cases()
IN_OPEN_SET = [c for c in CASES if c["status"] == "active" and not c["hidden"]]


def _id(case):
    return (
        f"{case['status']!r}-{'hidden' if case['hidden'] else 'shown'}-"
        f"{case['deadline_offset_days']}"
    )


def _deadline(case, day=DAY):
    offset = case["deadline_offset_days"]
    return None if offset is None else day + timedelta(days=offset)


def _job_dict(case, day=DAY):
    deadline = _deadline(case, day)
    return {
        "status": case["status"],
        "deleted_at": datetime(2026, 1, 1, tzinfo=timezone.utc) if case["hidden"] else None,
        "deadline": deadline.isoformat() if deadline else None,
    }


# ---------------------------------------------------------------------------
# The fixture file is the rule, and the rule is what the contract says.
# ---------------------------------------------------------------------------


def test_fixture_file_is_the_rule():
    assert json.loads(FIXTURE_FILE.read_text(encoding="utf-8")) == {
        "rule": (
            "open = status is exactly 'active' AND not hidden AND (no deadline OR deadline "
            ">= the day asked about). open_by_deadline is for rows already in the open set. "
            "open_for_visitor is keyed by the visitor's day minus the UTC day."
        ),
        "cases": CASES,
    }


def test_the_matrix_covers_every_edge():
    assert len(CASES) == len(STATUSES) * len(HIDDEN) * len(DEADLINE_OFFSETS)
    assert sum(c["open"] for c in CASES) == 4  # active, shown: no deadline, today, +1, +400
    assert {c["deadline_offset_days"] for c in CASES} >= {None, -1, 0, 1}


# ---------------------------------------------------------------------------
# Python copies.
# ---------------------------------------------------------------------------


def _public_job_differs(case):
    """Known disagreement 1: public_job.is_open_job lower-cases the status, so 'ACTIVE' and
    'Active' count as open where SQL and the writer (exact 'active') say closed. Production
    writes only lowercase today and the column has no CHECK, so this is latent. It shows only
    for rows that are otherwise open."""
    return (
        case["status"] in ("ACTIVE", "Active") and case["open_by_deadline"] and not case["hidden"]
    )


@pytest.mark.parametrize("case", CASES, ids=_id)
def test_public_job_is_open_job(case):
    got = public_job.is_open_job(_job_dict(case), today=DAY)
    if _public_job_differs(case):
        assert (got, case["open"]) == (True, False), (
            "the status-case difference is fixed: remove _public_job_differs"
        )
    else:
        assert got == case["open"]


@pytest.mark.parametrize("case", CASES, ids=_id)
def test_public_job_lifecycle_open_matches_is_open_job(case):
    now = datetime(DAY.year, DAY.month, DAY.day, 12, tzinfo=timezone.utc)
    job = _job_dict(case)
    assert (public_job.public_job_lifecycle(job, now=now) == "open") == public_job.is_open_job(
        job, today=DAY
    )


@pytest.mark.parametrize("case", IN_OPEN_SET, ids=_id)
def test_index_open_set_gate(case):
    job = {"_deadline_date": _deadline(case)}
    assert psi.is_still_open(job, server_today=DAY) == case["open_by_deadline"]


@pytest.mark.parametrize("shift", VISITOR_SHIFTS)
@pytest.mark.parametrize("case", IN_OPEN_SET, ids=_id)
def test_index_visitor_gate(case, shift):
    job = {"_deadline_date": _deadline(case)}
    got = psi.is_open_for_visitor(job, visitor_today=DAY + timedelta(days=shift), server_today=DAY)
    assert got == case["open_for_visitor"][str(shift)]


@pytest.mark.parametrize("case", CASES, ids=_id)
def test_writer_counts_the_same_jobs_as_open(case):
    """contracts/persist.py decides which stored jobs a run's start counted as open."""
    deadline = _deadline(case)
    prior = {
        "id": "job-1",
        "source_id": "src-1",
        "status": case["status"],
        "deleted_at": datetime(2026, 1, 1, tzinfo=timezone.utc) if case["hidden"] else None,
        "deadline": deadline,
    }
    seen, not_open = [], []
    persist._note_seen(seen, not_open, prior, "src-1", DAY)
    assert bool(seen) == case["open"]
    assert bool(not_open) == (not case["open"])


def test_the_index_never_looks_at_status_or_hidden():
    """By design its rows come from the open-set SQL (landings.load_open_landing_jobs); this pins
    that, so a change in either place is noticed."""
    source = (BACKEND / "app" / "public_search_index.py").read_text(encoding="utf-8")
    body = source[source.index("def is_still_open") : source.index("def facet_value")]
    assert "deadline" in body, "the slice no longer holds is_still_open: fix this test"
    assert "status" not in body and "deleted_at" not in body
    catalogue = (BACKEND / "app" / "catalogue_rebuild.py").read_text(encoding="utf-8")
    assert "load_open_landing_jobs()" in catalogue


# ---------------------------------------------------------------------------
# Known disagreement: which day is "today".
# ---------------------------------------------------------------------------


def test_is_open_job_without_a_day_uses_the_servers_local_day_not_the_utc_day(monkeypatch):
    """public_job.is_open_job(job) with no day reads date.today(), the server's local day;
    the lifecycle, the index and the website read the UTC day. They differ when the server's
    time zone is not UTC. Production's host and database are UTC (read-only check, 14 December
    2026), so this is a latent difference, recorded here until step 2 removes it."""

    class AheadOfUtc(date):
        @classmethod
        def today(cls):
            return date(2026, 12, 16)  # the local day, one ahead of the UTC day

    monkeypatch.setattr(public_job, "date", AheadOfUtc)
    job = {"status": "active", "deleted_at": None, "deadline": "2026-12-15"}
    assert public_job.is_open_job(job) is False  # local day says closed
    assert public_job.is_open_job(job, today=DAY) is True  # the UTC day says open
    source = (BACKEND / "app" / "search.py").read_text(encoding="utf-8")
    assert re.search(r"is_open_job\(job\)", source), (
        "search.py now passes a day to is_open_job: remove this known difference"
    )


# ---------------------------------------------------------------------------
# SQL copies: every one in the code must be the canonical text, or be named here.
# ---------------------------------------------------------------------------

CANONICAL_SQL = (
    "status = 'active' AND deleted_at IS NULL AND (deadline IS NULL OR deadline >= CURRENT_DATE)"
)

SCAN_DIRS = ("app", "core", "contracts", "crawler_v2", "crawler", "pipeline", "security", "config")
SCAN_FILES = ("orchestrator.py", "main.py")


def _normalise(text):
    text = re.sub(r"\bj\.", "", text)  # table alias
    return re.sub(r"\s+", " ", text).strip()


def _scanned_files(directories=SCAN_DIRS, names=SCAN_FILES):
    files = [BACKEND / name for name in names]
    for directory in directories:
        files.extend(sorted((BACKEND / directory).rglob("*.py")))
    return files


def scan_status_active(directories=SCAN_DIRS, names=SCAN_FILES):
    """{file: {'canonical': n, 'other_open': n, 'status_only': n}} for every  status = 'active'
    in the backend's non-test source. Adjacent string literals are joined first."""
    found = {}
    files = _scanned_files(directories, names)
    for path in files:
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"""(["'])\s*\n\s*f?\1""", "", text)
        for match in re.finditer(r"""\b(?:j\.)?status\s*=\s*'active'""", text):
            segment = text[match.start() : match.start() + 260]
            if _normalise(segment).startswith(CANONICAL_SQL):
                kind = "canonical"
            elif re.search(r"deadline", segment) and re.search(
                r"CURRENT_DATE|today_str|open_on", segment
            ):
                kind = "other_open"
            else:
                kind = "status_only"
            counts = found.setdefault(path.relative_to(BACKEND).as_posix(), {})
            counts[kind] = counts.get(kind, 0) + 1
    return found


# Copies of the canonical text: file -> how many. A new copy, or one gone, fails the test, so
# nobody adds a tenth copy without this file hearing about it. Step 2 replaces them all.
CANONICAL_COPIES = {
    "app/landings.py": 1,
    "app/search.py": 9,
    "app/title_facts_cache.py": 1,
    "contracts/d7.py": 1,
    "contracts/expiry.py": 1,
    "core/apply_link_probe.py": 1,
    "crawler_v2/simple_crawler.py": 1,
    "orchestrator.py": 3,
}

# Open-set tests that are not the canonical text, each with the reason it is allowed to differ.
OTHER_OPEN_COPIES = {
    "app/search.py": (
        3,
        "two Meilisearch filters (dead path, key unset in production) that have no hidden test, "
        "and the SQL search's WHERE list, whose three items are tested below",
    ),
    "contracts/d7.py": (
        1,
        "SHELF_DUE_WHERE also allows D-7 unread-suppressed rows (deleted_at set) so shelf "
        "can still expire or extend them; not the public open set",
    ),
    "contracts/expiry.py": (
        2,
        "DEADLINE_WHERE (the passed-deadline half, tested as the complement in the database "
        "file) and RETURN_ON_SIGHT_SQL (sets status = 'active' again)",
    ),
}

# 'status = active' without a deadline test: counts and stats, admin lists, source status.
# These are not copies of the open-set rule; the count per file is pinned so a new one is seen.
STATUS_ONLY = {
    "app/crawler_admin.py": 3,
    "app/data_quality.py": 2,
    "app/enrichment_consistency.py": 2,
    "app/enrichment_dashboard.py": 4,
    "app/job_management.py": 2,
    "app/pipeline_api.py": 3,
    "app/source_health.py": 1,
    "app/sources.py": 1,
    "app/landings.py": 1,  # the drift guard that looks for the text in the shared predicate
    "contracts/d7.py": 2,  # expire/extend shelf UPDATE … status = 'active' guards
    "core/coverage_monitor.py": 1,
    "orchestrator.py": 3,  # due sources, a boolean in a select, sources.status
}


def test_every_open_set_sql_copy_in_the_code_is_known():
    found = scan_status_active()
    canonical = {f: c["canonical"] for f, c in found.items() if c.get("canonical")}
    other = {f: c["other_open"] for f, c in found.items() if c.get("other_open")}
    status_only = {f: c["status_only"] for f, c in found.items() if c.get("status_only")}
    assert canonical == CANONICAL_COPIES
    assert other == {f: n for f, (n, _why) in OTHER_OPEN_COPIES.items()}
    assert status_only == STATUS_ONLY


# Hand-run scripts that carry their own copy of the canonical text. They are not part of the
# running service, so only copies of the open rule are pinned here (their status-only counts are
# not). Step 2 either points them at the one module or retires them (TD-03).
SCRIPT_COPIES = {
    "scripts/check_apply_links.py": 1,
    "scripts/evaluate_sector_classifier.py": 1,
    "scripts/evaluate_sector_coverage.py": 1,
    "scripts/measure_us_nonprofit_share.py": 1,
    "scripts/set_source_org_types.py": 1,
}


def test_the_scripts_hold_only_the_known_copies_of_the_open_rule():
    found = scan_status_active(directories=("scripts",), names=())
    open_copies = {
        f: c.get("canonical", 0) + c.get("other_open", 0)
        for f, c in found.items()
        if c.get("canonical") or c.get("other_open")
    }
    assert open_copies == SCRIPT_COPIES


# A second net, for a copy written in a form the status scan does not recognise: every place
# the code compares a deadline with the day, per file (running service only). It catches a new
# copy whatever its status test looks like (status IN (...), LOWER(status), a parameter).
DEADLINE_COMPARISONS = {
    "app/landings.py": 1,
    "app/public_search_index.py": 1,
    "app/search.py": 12,
    "app/title_facts_cache.py": 1,
    "contracts/d7.py": 1,  # suppress only open/future-deadline jobs
    "contracts/expiry.py": 4,
    "core/apply_link_probe.py": 1,
    "crawler_v2/simple_crawler.py": 1,
    "orchestrator.py": 3,
}


def test_every_comparison_of_a_deadline_with_the_day_is_known():
    pattern = re.compile(r"deadline\s*(?:>=|<=|<|>)\s*(?:CURRENT_DATE|now\(\)|today)", re.I)
    found = {}
    for path in _scanned_files():
        count = len(pattern.findall(path.read_text(encoding="utf-8")))
        if count:
            found[path.relative_to(BACKEND).as_posix()] = count
    assert found == DEADLINE_COMPARISONS


def test_the_search_where_list_joins_to_the_canonical_text():
    """search.py builds its WHERE clause from a list; its three open-set items, joined with AND,
    are the canonical text."""
    source = (BACKEND / "app" / "search.py").read_text(encoding="utf-8")
    match = re.search(
        r'where_conditions = \[\s*"(status = \'active\')",\s*"(deleted_at IS NULL)",[^\n]*\n\s*'
        r'"(\(deadline IS NULL OR deadline >= CURRENT_DATE\))"',
        source,
    )
    assert match, "the SQL search's where_conditions list changed"
    assert " AND ".join(match.groups()) == CANONICAL_SQL


def test_title_facts_cache_and_landings_use_the_canonical_text():
    from app import landings

    assert _normalise(title_facts_cache.OPEN_JOBS_SQL) == CANONICAL_SQL
    assert title_facts_cache.open_jobs_sql_predicate() == title_facts_cache.OPEN_JOBS_SQL
    assert _normalise(landings._OPEN_JOBS_PRED) == CANONICAL_SQL


def test_the_deadline_pass_text_is_the_complement_of_the_deadline_part():
    """expiry.DEADLINE_WHERE is the other half of the deadline test; the database-backed file
    proves the two partition the active rows."""
    from contracts import expiry

    assert expiry.DEADLINE_WHERE == (
        "status = 'active' AND deadline IS NOT NULL AND deadline < CURRENT_DATE"
    )


# ---------------------------------------------------------------------------
# The website's copy (apps/frontend/lib/site/jobs.ts). Executed by its own Jest test from the
# same fixture file (chat 2); here its text is pinned so a change to it is noticed.
# ---------------------------------------------------------------------------

FRONTEND_PINNED = {
    "daysUntil": (
        "export function daysUntil(deadline: string | null, today: number): number | null { "
        "if (!deadline) return null; "
        "const t = Date.parse(`${deadline}T00:00:00Z`); "
        "if (Number.isNaN(t)) return null; "
        "return Math.round((t - today) / DAY_MS); }"
    ),
    "isOpen": (
        "export function isOpen(job: Job): boolean { "
        "return job.daysLeft === null || job.daysLeft >= 0; }"
    ),
}


def _ts_function(source, name):
    match = re.search(rf"export function {name}\(.*?\n\}}\n", source, re.S)
    assert match, f"{name} not found in jobs.ts"
    return re.sub(r"\s+", " ", match.group(0)).strip()


@pytest.mark.parametrize("name", sorted(FRONTEND_PINNED))
def test_frontend_open_rule_text_is_unchanged(name):
    source = FRONTEND_JOBS.read_text(encoding="utf-8")
    assert _ts_function(source, name) == FRONTEND_PINNED[name], (
        f"lib/site/jobs.ts {name} changed: update the shared fixture, the website's Jest test "
        "and this pin together"
    )


def test_frontend_rule_equals_the_fixture_for_rows_in_the_open_set():
    """The website's rule re-stated: daysLeft = round((deadline - today) / day); open when null or
    >= 0. For every row already in the open set it must give open_by_deadline. This is a
    restatement, not an execution of the TypeScript; the real check is chat 2's Jest test over
    the same fixture, and the text pin above fails when the function changes."""
    for case in IN_OPEN_SET:
        offset = case["deadline_offset_days"]
        days_left = None if offset is None else offset
        assert (days_left is None or days_left >= 0) == case["open_by_deadline"]
