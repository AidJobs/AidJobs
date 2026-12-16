"""T2-04 PR1: trap-safe read_us_state, held columns, writers skip until applied."""
from __future__ import annotations

import importlib.util
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pytest

from contracts.countries import read_us_state
from contracts.identity import algorithm_a
from contracts.persist import observation_link, observe_known, persist_candidate
from contracts.us_state import (
    reset_us_state_columns_ready_for_tests,
    set_us_state_columns_ready_for_tests,
)

REPO = Path(__file__).resolve().parents[3]
HELD_SQL = REPO / "infra" / "migrations" / "held" / "t204_us_state.sql"
ROLLBACK_SQL = REPO / "infra" / "migrations" / "held" / "t204_us_state_rollback.sql"
DRY_RUN = REPO / "apps" / "backend" / "scripts" / "us_state_dry_run.py"

TITLE = "Programme Officer"
URL = "https://example.org/jobs/1"
WHEN = datetime(2026, 12, 17, tzinfo=timezone.utc)


def test_read_us_state_traps():
    pair = read_us_state
    assert pair("GE", "Tbilisi, Georgia") == (None, None)
    assert pair("US", "Atlanta, GE") == (None, None)
    assert pair("US", "Atlanta, Georgia") == ("GA", "location_name")
    assert pair("US", "Atlanta, GA") == ("GA", "location_postal")
    assert pair("US", "Georgia") == ("GA", "location_name")

    assert pair("US", "Washington") == (None, None)
    assert pair("US", "Washington, DC") == ("DC", "location_postal")
    assert pair("US", "Washington, D.C.") == ("DC", "location_name")
    assert pair("US", "Washington DC") == ("DC", "location_name")
    assert pair("US", "District of Columbia") == ("DC", "location_name")
    assert pair("US", "Seattle, WA") == ("WA", "location_postal")
    assert pair("US", "Seattle, Washington") == ("WA", "location_name")

    assert pair("US", "Kansas City") == (None, None)
    assert pair("US", "Kansas City, MO") == ("MO", "location_postal")
    assert pair("US", "Kansas City, KS") == ("KS", "location_postal")
    assert pair("US", "Kansas City, Missouri") == ("MO", "location_name")

    assert pair("US", "Portland") == (None, None)
    assert pair("US", "Portland, OR") == ("OR", "location_postal")
    assert pair("US", "Portland, ME") == ("ME", "location_postal")
    assert pair("US", "Portland, Oregon") == ("OR", "location_name")
    assert pair("US", "Portland, Maine") == ("ME", "location_name")

    assert pair(None, "San Ramon, CA") == (None, None)
    assert pair("CA", "Ottawa, CA") == (None, None)
    assert pair("IN", "Noida, IN") == (None, None)
    assert pair("DE", "Berlin, DE") == (None, None)
    assert pair("ID", "Jakarta, ID") == (None, None)
    assert pair("US", "San Ramon, CA") == ("CA", "location_postal")
    assert pair("US", "Indianapolis, IN") == ("IN", "location_postal")
    assert pair("US", "Wilmington, DE") == ("DE", "location_postal")
    assert pair("US", "Boise, ID") == ("ID", "location_postal")
    assert pair("US", "Canada") == (None, None)
    assert pair("US", "India") == (None, None)
    assert pair("US", "California") == ("CA", "location_name")
    assert pair("US", "Indiana") == ("IN", "location_name")
    assert pair("US", "Delaware") == ("DE", "location_name")
    assert pair("US", "Idaho") == ("ID", "location_name")

    assert pair("US", "US-CA-Oakland") == ("CA", "location_postal")
    assert pair("CA", "US-CA-Oakland") == (None, None)

    assert pair("US", "Remote") == (None, None)
    assert pair("US", "Remote, United States") == (None, None)
    assert pair("US", "Remote - California") == ("CA", "location_name")
    assert pair("US", "Remote, CA") == ("CA", "location_postal")

    assert pair("US", "Oakland, CA; Sacramento, CA", multi_location=False) == (None, None)
    assert pair("US", "Oakland, CA", multi_location=True) == (None, None)
    assert pair("US", "New York, NY / Boston, MA") == (None, None)

    assert pair("US", "Oakland, CA", structured_region="NY") == ("NY", "employer_region")
    assert pair("US", "Austin, TX", structured_region="California") == (
        "CA",
        "employer_region",
    )
    assert pair("US", "Oakland, CA", structured_region="Ontario") == (None, None)
    assert pair("US", "Seattle, WA", structured_region="Washington") == (
        "WA",
        "employer_region",
    )
    assert pair(
        "US", "Oakland, CA", structured_region="NY", multi_location=True
    ) == (None, None)


def test_place_job_uses_structured_region_over_the_tail():
    from crawler_v2.simple_crawler import place_job

    job = {
        "location_raw": "Oakland, CA",
        "country": "United States",
        "country_iso": "US",
        "structured_region": "NY",
    }
    place_job(job)
    assert (job["us_state"], job["us_state_basis"]) == ("NY", "employer_region")
    assert job["country_iso"] == "US"


def test_jsonld_address_region_is_kept_before_flatten():
    from crawler_v2.simple_crawler import SimpleCrawler, place_job

    posting = SimpleCrawler("postgresql://example")._parse_job_posting(
        {
            "title": "Role",
            "url": "https://example.org/jobs/9",
            "jobLocation": {
                "address": {
                    "addressLocality": "Oakland",
                    "addressRegion": "NY",
                    "addressCountry": "United States",
                }
            },
        },
        "https://example.org/",
    )
    assert posting["structured_region"] == "NY"
    assert "NY" in posting["location_raw"]
    place_job(posting)
    assert (posting["us_state"], posting["us_state_basis"]) == ("NY", "employer_region")


def test_jsonld_several_places_do_not_keep_one_region():
    from crawler_v2.simple_crawler import SimpleCrawler

    posting = SimpleCrawler("postgresql://example")._parse_job_posting(
        {
            "title": "Role",
            "url": "https://example.org/jobs/10",
            "jobLocation": [
                {"address": {"addressLocality": "Oakland", "addressRegion": "CA"}},
                {"address": {"addressLocality": "Austin", "addressRegion": "TX"}},
            ],
        },
        "https://example.org/",
    )
    assert "structured_region" not in posting


def test_workable_region_is_kept_before_flatten_and_dropped_when_multi():
    from crawler_v2.ats_feeds import jobs_from_workable
    from crawler_v2.simple_crawler import place_job

    jobs = jobs_from_workable(
        {
            "jobs": [
                {
                    "shortcode": "ONE",
                    "title": "Officer",
                    "state": "CA",
                    "city": "Oakland",
                    "country": "United States",
                },
                {
                    "shortcode": "TWO",
                    "title": "Coordinator",
                    "locations": [
                        {"city": "Oakland", "region": "NY", "country": "United States"},
                        {"city": "Austin", "region": "TX", "country": "United States"},
                    ],
                },
            ]
        },
        "example",
    )
    by_ref = {job["reference"]: job for job in jobs}
    assert by_ref["ONE"]["structured_region"] == "CA"
    assert "structured_region" not in by_ref["TWO"]
    place_job(by_ref["ONE"])
    assert (by_ref["ONE"]["us_state"], by_ref["ONE"]["us_state_basis"]) == (
        "CA",
        "employer_region",
    )


def test_cornerstone_state_is_kept_before_flatten():
    from crawler_v2.cornerstone import cornerstone_apply_detail, cornerstone_job_from_row
    from crawler_v2.simple_crawler import place_job

    job = cornerstone_job_from_row(
        {
            "requisitionId": "39748",
            "displayJobTitle": "Officer",
            "locations": [
                {"city": "Oakland", "state": "NY", "country": "United States"}
            ],
        },
        "example.csod.com",
        {"cid": 2, "corp": "x", "cultureName": "en-US"},
    )
    assert job["structured_region"] == "NY"
    assert job["location_raw"] == "Oakland, NY, United States"
    place_job(job)
    assert (job["us_state"], job["us_state_basis"]) == ("NY", "employer_region")

    detail_job = {"title": "Officer", "apply_url": "https://example.csod.com/job"}
    cornerstone_apply_detail(
        detail_job,
        {
            "primaryLocation": {
                "city": "Austin",
                "state": "TX",
                "country": "United States",
            }
        },
    )
    assert detail_job["structured_region"] == "TX"
    place_job(detail_job)
    assert (detail_job["us_state"], detail_job["us_state_basis"]) == (
        "TX",
        "employer_region",
    )


def test_detail_reader_passes_address_region():
    from contracts.detail_reader import (
    apply_captured_fields,
    apply_detail_reading,
    read_detail_fields,
)
    from crawler_v2.simple_crawler import place_job

    html = """
    <script type="application/ld+json">
    {"@type": "JobPosting", "title": "Role",
     "jobLocation": {"address": {
        "addressLocality": "Oakland", "addressRegion": "NY",
        "addressCountry": "United States"}}}
    </script>
    """
    results, captured = read_detail_fields(html)
    assert captured[0]["region"] == "NY"
    job = apply_captured_fields(
        apply_detail_reading(
            {"title": "Role", "apply_url": "https://example.org/jobs/1"},
            results,
        ),
        captured,
    )
    assert job["structured_region"] == "NY"
    place_job(job)
    assert (job["us_state"], job["us_state_basis"]) == ("NY", "employer_region")


class _Cursor:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []
        self._sql = ""

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        self._sql = sql

    def fetchall(self):
        if self._sql.lstrip().upper().startswith("SELECT"):
            return list(self.rows)
        return []

    def fetchone(self):
        return None


def _stored(**overrides):
    from contracts.persist import LOAD_COLUMNS

    row = {name: None for name in LOAD_COLUMNS}
    row.update(
        id="row-1",
        canonical_hash=algorithm_a(TITLE, URL),
        title=TITLE,
        apply_url=URL,
        status="active",
        source_id="src-1",
        org_name="Example",
        country="United States",
        country_iso="US",
        location_raw="Oakland, CA",
        us_state="CA",
        us_state_basis="location_postal",
    )
    row.update(overrides)
    return row


def _writes(cursor):
    return [
        (sql, params)
        for sql, params in cursor.statements
        if not sql.lstrip().upper().startswith("SELECT")
    ]


def test_missing_columns_skip_the_pair_on_insert_and_update():
    set_us_state_columns_ready_for_tests(False)
    created = _Cursor([])
    assert persist_candidate(
        created,
        {
            "title": TITLE,
            "apply_url": URL,
            "admitted": True,
            "location_raw": "Oakland, CA",
            "country_iso": "US",
            "us_state": "CA",
            "us_state_basis": "location_postal",
        },
        observed_at=WHEN,
        heuristics=False,
    ) == "created"
    sql, _params = _writes(created)[0]
    assert "us_state" not in sql

    updated = _Cursor([_stored()])
    assert persist_candidate(
        updated,
        {
            "title": TITLE,
            "apply_url": URL,
            "admitted": True,
            "location_raw": "Austin, TX",
            "country_iso": "US",
            "us_state": "TX",
            "us_state_basis": "location_postal",
        },
        observed_at=WHEN,
        heuristics=False,
    ) == "updated"
    sql, params = _writes(updated)[0]
    assert "location_raw = %s" in sql
    assert "Austin, TX" in params
    assert "us_state" not in sql


def test_location_change_updates_the_pair_when_columns_exist():
    set_us_state_columns_ready_for_tests(True)
    cursor = _Cursor([_stored()])
    job = {
        "title": TITLE,
        "apply_url": URL,
        "admitted": True,
        "location_raw": "Austin, Texas",
        "country": "United States",
        "country_iso": "US",
    }
    from crawler_v2.simple_crawler import place_job

    place_job(job)
    assert job["us_state"] == "TX"
    assert persist_candidate(
        cursor, job, observed_at=WHEN, heuristics=False
    ) == "updated"
    sql, params = _writes(cursor)[0]
    assert "location_raw = %s" in sql
    assert "us_state = %s" in sql
    assert "us_state_basis = %s" in sql
    assert "TX" in params
    assert "location_name" in params


def test_observe_known_does_not_write_the_pair():
    stored = _stored()
    cursor = _Cursor([])
    link = observation_link(URL)
    outcome = observe_known(
        cursor,
        {"apply_url": URL, "us_state": "NY", "us_state_basis": "employer_region"},
        {link: [stored]},
        observed_at=WHEN,
        source_id="src-1",
    )
    assert outcome == "observed"
    sql = cursor.statements[-1][0]
    assert sql.startswith("UPDATE jobs SET last_seen_at")
    assert "us_state" not in sql


def test_held_sql_has_no_data_change_and_names_the_constraint():
    sql = HELD_SQL.read_text(encoding="utf-8")
    assert "UPDATE" not in sql.upper()
    assert "jobs_us_state_basis_ck" in sql
    assert "idx_jobs_us_state" in sql
    assert "employer_region" in sql
    assert "location_postal" in sql
    assert "location_name" in sql
    rollback = ROLLBACK_SQL.read_text(encoding="utf-8")
    assert "DROP COLUMN IF EXISTS us_state" in rollback
    assert "UPDATE" not in rollback.upper()


def _load_dry_run():
    spec = importlib.util.spec_from_file_location("us_state_dry_run", DRY_RUN)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dry_run_has_no_apply_flag_and_reports_ids_only():
    module = _load_dry_run()
    source = DRY_RUN.read_text(encoding="utf-8")
    assert "UPDATE " not in source.upper()
    with pytest.raises(SystemExit):
        module.main(["--apply"])
    lines = module.build_report(
        [
            ("job-ca", "US", "Oakland, CA", None),
            ("job-ga", "US", "Atlanta, Georgia", None),
            ("job-kc", "US", "Kansas City", None),
            ("job-remote", "US", "Remote", None),
            ("job-ke", "KE", "Nairobi, Kenya", None),
            ("job-in", "IN", "Noida, IN", None),
        ],
        samples=5,
    )
    text = "\n".join(lines)
    assert "Oakland" not in text
    assert "Atlanta" not in text
    assert "Nairobi" not in text
    assert "job-ga" in text
    assert "job-kc" in text
    assert "not_us_assigned=0" in text
    assert "open_not_us=2" in text
    assert any(line.startswith("  CA ") for line in lines)
    assert any(line.startswith("  GA ") for line in lines)


def _statements(sql: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    dollar = False
    for line in sql.splitlines():
        stripped = line.strip()
        if not dollar and stripped.upper() in {"BEGIN;", "COMMIT;"}:
            continue
        buf.append(line)
        for _marker in re.finditer(r"\$\$", line):
            dollar = not dollar
        if not dollar and stripped.endswith(";"):
            text = "\n".join(buf).strip()
            if text:
                parts.append(text)
            buf = []
    return parts


def _local_test_url() -> str:
    for name in ("TEST_ADMIN_DATABASE_URL", "TEST_DATABASE_URL"):
        value = os.environ.get(name, "").strip()
        if value:
            url = value
            break
    else:
        url = "postgresql://postgres@127.0.0.1:5432/aidjobs_test"
    parsed = urlparse(url)
    database = (parsed.path or "").lstrip("/")
    if (
        parsed.scheme not in ("postgresql", "postgres")
        or parsed.hostname not in ("localhost", "127.0.0.1")
        or not database.endswith("_test")
        or parsed.query
    ):
        pytest.skip("no local *_test database URL")
    return url


def test_held_sql_stores_the_pair_on_the_local_test_database():
    url = _local_test_url()
    pytest.importorskip("psycopg2")
    import psycopg2

    try:
        conn = psycopg2.connect(url, connect_timeout=3)
    except Exception:
        pytest.skip("local test database is not reachable")
    reset_us_state_columns_ready_for_tests()
    try:
        conn.autocommit = False
        cur = conn.cursor()
        cur.execute("SELECT to_regclass('public.jobs')")
        if cur.fetchone()[0] is None:
            pytest.skip("public.jobs is not in the local test database")
        for statement in _statements(HELD_SQL.read_text(encoding="utf-8")):
            cur.execute(statement)
        cur.execute(
            """
            INSERT INTO jobs (title, canonical_hash, us_state, us_state_basis)
            VALUES ('T2-04 probe', 't204-probe-hash', 'CA', 'location_postal')
            RETURNING us_state, us_state_basis
            """
        )
        assert cur.fetchone() == ("CA", "location_postal")
        with pytest.raises(psycopg2.Error):
            cur.execute(
                """
                INSERT INTO jobs (title, canonical_hash, us_state, us_state_basis)
                VALUES ('T2-04 bad', 't204-probe-bad', 'GE', 'location_postal')
                """
            )
        conn.rollback()
    finally:
        conn.close()
        reset_us_state_columns_ready_for_tests()
