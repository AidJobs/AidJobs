"""Open-job parity, step 1, against real PostgreSQL (technical-debt plan T2-01; ledger W-63).

The SQL half of tests/test_open_job_parity.py: the same fixture rows are inserted into the test
database and the shared SQL predicates (title facts, landings, and the canonical text that
search, the orchestrator and the crawlers repeat, which the other file pins as text) are run
over them, under three database time zones, next to the Python copies given the database's own
day. Runs where
tests/test_crawl_ownership.py runs, in the same pytest process and with the same guards,
imported from it: only a local database whose name ends in _test, no production variable, Python
sockets to loopback only. Tests only; nothing in the application changes.
"""

from datetime import datetime, timedelta, timezone

import psycopg2
import pytest

from app import landings, public_job, title_facts_cache
from app import public_search_index as psi
from contracts import expiry, persist

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import ADMIN_URL, db, schema  # noqa: F401
from tests.test_open_job_parity import (
    CANONICAL_SQL,
    CASES,
    VISITOR_SHIFTS,
    _normalise,
)

# The database's day follows its time zone. +14 and -11 are the two extremes, so at any moment at
# least one of them is on a different calendar day from UTC.
TIME_ZONES = ("UTC", "Pacific/Kiritimati", "Pacific/Pago_Pago")


def _load(tz):
    """Insert every fixture row with deadlines counted from the database's own CURRENT_DATE in
    this time zone. Returns that day and the open transaction's connection."""
    # One transaction, never committed: CURRENT_DATE is fixed for its whole life (so a midnight
    # in the zone cannot fall between the inserts and the queries) and closing the connection
    # rolls everything back, leaving no rows behind.
    conn = psycopg2.connect(ADMIN_URL)
    cur = conn.cursor()
    cur.execute("SET LOCAL timezone = %s", (tz,))
    cur.execute("TRUNCATE jobs, crawl_logs, crawl_locks, sources CASCADE")
    for case in CASES:
        cur.execute(
            """
            INSERT INTO jobs (id, title, org_name, canonical_hash, status, deleted_at, deadline)
            VALUES (
                gen_random_uuid(), %s, 'Parity Org', %s, %s,
                CASE WHEN %s THEN now() - interval '30 days' END,
                CASE WHEN %s::int IS NULL THEN NULL ELSE CURRENT_DATE + %s::int END
            )
            """,
            (
                f"Parity {case['id']}",
                f"parity-{case['id']}",
                case["status"],
                case["hidden"],
                case["deadline_offset_days"],
                case["deadline_offset_days"],
            ),
        )
    cur.execute("SELECT CURRENT_DATE")
    return cur.fetchone()[0], conn


def _ids(conn, where):
    cur = conn.cursor()
    cur.execute(f"SELECT substring(title FROM 8)::int FROM jobs j WHERE {where}")
    return {row[0] for row in cur.fetchall()}


def _expected(predicate):
    return {c["id"] for c in CASES if predicate(c)}


@pytest.mark.parametrize("tz", TIME_ZONES)
def test_every_sql_copy_returns_the_rule(db, tz):  # noqa: F811
    day, conn = _load(tz)
    try:
        rule = _expected(lambda c: c["open"])
        sql_copies = {
            "title_facts_cache.OPEN_JOBS_SQL": title_facts_cache.OPEN_JOBS_SQL,
            "landings._OPEN_JOBS_PRED": landings._OPEN_JOBS_PRED,
            "canonical text (search.py, orchestrator, simple_crawler, apply_link_probe)": (
                CANONICAL_SQL
            ),
        }
        for name, where in sql_copies.items():
            assert _ids(conn, where) == rule, name
        assert _normalise(landings._OPEN_JOBS_PRED) == CANONICAL_SQL
    finally:
        conn.close()


@pytest.mark.parametrize("tz", TIME_ZONES)
def test_every_python_copy_agrees_with_sql_when_given_the_databases_day(db, tz):  # noqa: F811
    day, conn = _load(tz)
    try:
        sql_open = _ids(conn, CANONICAL_SQL)
        in_open_set = _ids(conn, "status = 'active' AND deleted_at IS NULL")
        for case in CASES:
            deadline = None
            if case["deadline_offset_days"] is not None:
                deadline = day + timedelta(days=case["deadline_offset_days"])
            job = {
                "status": case["status"],
                "deleted_at": datetime(2026, 1, 1, tzinfo=timezone.utc) if case["hidden"] else None,
                "deadline": deadline.isoformat() if deadline else None,
            }
            want = case["id"] in sql_open
            if case["status"] in ("ACTIVE", "Active") and not case["hidden"]:
                # Known difference 1 (see test_open_job_parity.py): the job page lower-cases the
                # status, so it follows the deadline alone for these rows.
                assert public_job.is_open_job(job, today=day) == case["open_by_deadline"], case
            else:
                assert public_job.is_open_job(job, today=day) == want, case
            prior = {
                "id": "j",
                "source_id": "s",
                "status": case["status"],
                "deleted_at": job["deleted_at"],
                "deadline": deadline,
            }
            seen, not_open = [], []
            persist._note_seen(seen, not_open, prior, "s", day)
            assert bool(seen) == want, case
            if case["id"] in in_open_set:
                index_row = {"_deadline_date": deadline}
                assert psi.is_still_open(index_row, server_today=day) == want, case
                for shift in VISITOR_SHIFTS:
                    visitor_day = day + timedelta(days=shift)
                    assert (
                        psi.is_open_for_visitor(
                            index_row, visitor_today=visitor_day, server_today=day
                        )
                        == case["open_for_visitor"][str(shift)]
                    ), (case, shift)
    finally:
        conn.close()


@pytest.mark.parametrize("tz", TIME_ZONES)
def test_the_deadline_pass_and_the_open_set_partition_the_active_rows(db, tz):  # noqa: F811
    """Every active, shown row is either open or due for the daily pass, never both, never
    neither (the pass also takes hidden rows, by the amendment of 11 November 2026)."""
    day, conn = _load(tz)
    try:
        shown_active = _ids(conn, "status = 'active' AND deleted_at IS NULL")
        open_ids = _ids(conn, CANONICAL_SQL)
        due = _ids(conn, expiry.DEADLINE_WHERE)
        assert open_ids | (due & shown_active) == shown_active
        assert not (open_ids & due)
        assert due == _expected(
            lambda c: (
                c["status"] == "active"
                and c["deadline_offset_days"] is not None
                and c["deadline_offset_days"] < 0
            )
        )
    finally:
        conn.close()


def test_the_sql_day_is_the_databases_day_not_the_utc_day(db):  # noqa: F811
    """Known difference 2 (the clock): SQL's CURRENT_DATE follows the database's time zone; the
    search index and the website read the UTC day. Production's database and host are UTC (read-
    only check, 14 December 2026), so the two agree there; if either were not UTC, a job whose
    deadline is today or yesterday would be open in one place and closed in the other for
    hours each day. Step 2 gives the rule one day source."""
    utc_day = psi._server_today()
    differing = None
    for tz in TIME_ZONES[1:]:
        day, conn = _load(tz)
        try:
            if day != utc_day:
                differing = (tz, day, _ids(conn, CANONICAL_SQL))
        finally:
            conn.close()
    assert differing, "one of the two extreme zones is always on another day than UTC"
    tz, day, sql_open = differing
    wrong = []
    for case in CASES:
        offset = case["deadline_offset_days"]
        if case["status"] != "active" or case["hidden"] or offset is None:
            continue
        # The same stored date, judged on the UTC day instead of the database's day.
        stored = day + timedelta(days=offset)
        if (stored >= utc_day) != (case["id"] in sql_open):
            wrong.append(case["id"])
    assert wrong, f"{tz} should have shown the two day sources disagreeing"
