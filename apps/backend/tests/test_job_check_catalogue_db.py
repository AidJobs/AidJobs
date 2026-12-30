"""The per-job confirmation rule's public side against real PostgreSQL: the served
last_seen_at, the change-only pass, the public end date, the still-hidden count and the D-3
script. Runs where tests/test_crawl_ownership.py runs."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import pytest
from psycopg2.extras import RealDictCursor

import app.search as search
from app import catalogue_incremental as inc
from app import landings as landings_mod
from app import public_search_index as psi
from contracts import d7, job_check_mode
from scripts import measure_us_nonprofit_share as measure
from tests.test_catalogue_incremental_db import (  # noqa: F401
    _assert_equals_full,
    _digest,
    _insert,
    _org,
    _pass,
    connecting,
)

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import TEST_URL, _add_source, _sql, db, schema  # noqa: F401

MIGRATIONS = Path(__file__).resolve().parents[3] / "infra" / "migrations"
FORWARD = next(p for p in (MIGRATIONS / "held" / "pjc_job_check.sql",
                           MIGRATIONS / "pjc_job_check.sql") if p.is_file())
ROLLBACK = MIGRATIONS / "held" / "pjc_job_check_rollback.sql"
SEEN = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
CREATED = SEEN - timedelta(days=30)
LATER = SEEN + timedelta(days=8)
HIDE = ("UPDATE jobs SET deleted_at = now(), deleted_by = 'system',"
        f" deletion_reason = '{job_check_mode.HIDDEN_REASON}' WHERE id = %s")
SHOW = ("UPDATE jobs SET deleted_at = NULL, deleted_by = NULL, deletion_reason = NULL"
        " WHERE id = %s")


def _migrated():
    return _sql("SELECT to_regclass('public.job_check_days') IS NOT NULL")[0][0]


@pytest.fixture
def bare(connecting):  # noqa: F811
    """The schema without the per-job migration."""
    was = _migrated()
    _sql(ROLLBACK.read_text(encoding="utf-8"))
    job_check_mode.set_schema_ready_for_tests(None)
    d7.reset_d7_columns_ready_for_tests()
    yield
    if was:
        _sql(FORWARD.read_text(encoding="utf-8"))


@pytest.fixture
def migrated(connecting):  # noqa: F811
    was = _migrated()
    _sql(FORWARD.read_text(encoding="utf-8"))
    job_check_mode.set_schema_ready_for_tests(None)
    d7.reset_d7_columns_ready_for_tests()
    yield
    if not was:
        _sql(ROLLBACK.read_text(encoding="utf-8"))


def _job(source, n, **over):
    return _insert(source, n, **{"last_seen_at": SEEN, "created_at": CREATED, **over})


def _service():
    service = search.SearchService.__new__(search.SearchService)
    service.db_enabled = True
    return service


def _at(value):
    return None if value is None else datetime.fromisoformat(value)


def _served(job_id):
    """The last_seen_at every public reader gives for this job."""
    full = {r["id"]: r["last_seen_at"] for r in landings_mod.load_open_landing_jobs()}
    with inc._snapshot() as snap:
        digest = snap.digest_rows()[job_id].last_seen_at
        changed = snap.landing_rows([job_id])[0]["last_seen_at"]
        whole = {r["id"]: r["last_seen_at"] for r in snap.landing_rows()}[job_id]
    service = _service()
    return {full[job_id], digest, changed, whole,
            _at(service._get_job_by_id_sync(job_id)["data"]["last_seen_at"]),
            _at(service._get_public_job_by_id_sync(job_id)["data"]["last_seen_at"])}


def _in_memory(job_id):
    index = {j["id"]: j["last_seen_at"] for j in psi.get_cached_index()}
    feed = {j["id"]: j["last_seen_at"] for j in psi.query_sitemap_jobs()["items"]}
    assert index[job_id] == feed[job_id]
    return _at(index[job_id])


@pytest.mark.parametrize("mode", ["live", "hold"])
def test_every_reader_serves_the_effective_date(migrated, monkeypatch, mode):
    monkeypatch.setattr(job_check_mode, "MODE", mode)
    source = _add_source("Served")
    cases = [
        ({}, SEEN),
        ({"last_confirmed_at": LATER}, LATER),
        ({"last_confirmed_at": SEEN - timedelta(days=1)}, SEEN),
        ({"last_seen_at": None}, CREATED),
        ({"last_seen_at": None, "last_confirmed_at": SEEN}, SEEN),
    ]
    for n, (over, expected) in enumerate(cases):
        job = _job(source, n, **over)
        assert _served(job) == {expected}, over
    assert _pass() == "full"
    assert _in_memory(job) == SEEN
    # The stored sighting is untouched.
    assert _sql("SELECT count(*) FROM jobs WHERE last_seen_at = %s", (SEEN,))[0][0] == 3


@pytest.mark.parametrize("mode", ["off", "report"])
def test_off_and_report_serve_the_sighting(migrated, monkeypatch, mode):
    monkeypatch.setattr(job_check_mode, "MODE", mode)
    job = _job(_add_source("Plain"), 1, last_confirmed_at=LATER)
    assert _served(job) == {SEEN}
    assert _pass() == "full"
    assert _in_memory(job) == SEEN


def test_report_without_the_migration_works(bare, monkeypatch):
    monkeypatch.setattr(job_check_mode, "MODE", "report")
    job = _job(_add_source("Bare"), 1)
    assert _served(job) == {SEEN}
    assert _pass() == "full"


def test_the_check_columns_leave_the_digest_alone(migrated):
    job = _job(_add_source("Digest"), 1)
    before = _digest(job)
    _sql("UPDATE jobs SET last_confirmed_at = now(), last_checked_at = now(),"
         " link_status = 'ok' WHERE id = %s", (job,), url=TEST_URL)
    assert _digest(job) == before


@pytest.mark.parametrize("mode", ["live", "hold"])
def test_incremental_passes_equal_a_full_rebuild(migrated, monkeypatch, mode):
    monkeypatch.setattr(job_check_mode, "MODE", mode)
    a, b = _add_source("Alpha"), _add_source("Beta")
    org = _org()
    ids = [_job(a if n % 2 else b, n, organisation_id=org if n % 3 == 0 else None,
                last_seen_at=None if n == 5 else SEEN + timedelta(minutes=n),
                last_confirmed_at=LATER if n == 7 else None) for n in range(24)]
    assert _pass() == "full"
    assert _in_memory(ids[7]) == LATER and _in_memory(ids[5]) == CREATED
    _assert_equals_full()

    confirm = ("UPDATE jobs SET last_confirmed_at = %s, last_checked_at = %s,"
               " link_status = 'ok' WHERE id = %s")
    newest = LATER + timedelta(days=1)
    # A confirmation alone: R-1 keeps memory, and the next swap carries it.
    _sql(confirm, (newest, newest, ids[1]), url=TEST_URL)
    _sql(confirm, (newest, newest, ids[5]), url=TEST_URL)
    assert _pass() == "incremental"
    _sql("UPDATE jobs SET title = 'Logistics Officer' WHERE id = %s", (ids[2],))
    assert _pass() == "incremental"
    assert _in_memory(ids[1]) == _in_memory(ids[5]) == newest
    _assert_equals_full()

    steps = [
        (HIDE, (ids[3],)),
        (HIDE, (ids[4],)),
        # Restored with a confirmation, in one transaction as the run writes it.
        (f"{confirm}; {SHOW}", (newest, newest, ids[3], ids[3])),
        ("UPDATE jobs SET status = 'expired', expired_at = now(), deleted_at = NULL,"
         " deleted_by = NULL, deletion_reason = NULL WHERE id = %s", (ids[4],)),
        ("UPDATE jobs SET status = 'active', expired_at = NULL, last_seen_at = %s"
         " WHERE id = %s", (newest, ids[4])),
        ("UPDATE jobs SET apply_url = 'https://example.org/moved', last_confirmed_at = NULL"
         " WHERE id = %s", (ids[7],)),
        ("UPDATE jobs SET title = 'Finance Lead', last_confirmed_at = %s WHERE id = %s",
         (newest, ids[8])),
        ("UPDATE jobs SET last_seen_at = %s WHERE id = %s;"
         " UPDATE sources SET org_type = 'un' WHERE id = %s", (newest, ids[9], b["id"])),
        ("UPDATE jobs SET deadline = CURRENT_DATE - 1 WHERE id = %s", (ids[10],)),
    ]
    for sql, params in steps:
        _sql(sql, params, url=TEST_URL)
        assert _pass() == "incremental", sql
        _assert_equals_full()
    assert _in_memory(ids[3]) == newest
    assert _in_memory(ids[7]) == SEEN + timedelta(minutes=7)


@pytest.mark.parametrize("mode", ["off", "report", "live", "hold"])
def test_the_public_end_date_is_the_deadline_only(migrated, monkeypatch, mode):
    monkeypatch.setattr(job_check_mode, "MODE", mode)
    source = _add_source("Dates")
    undated = _job(source, 1, first_seen_at=CREATED, working_end_at=date(2099, 1, 1))
    dated = _job(source, 2, first_seen_at=CREATED, deadline=date(2099, 2, 3))
    service = _service()
    for job, expected in ((undated, None), (dated, "2099-02-03")):
        page = service._get_public_job_by_id_sync(job)["data"]
        assert page["valid_through"] == expected and page["working_end_at"] is None
        one = service._get_job_by_id_sync(job)["data"]
        assert one["working_end_at"] is None and "valid_through" not in one
        assert "last_confirmed_at" not in one
    stored = _sql("SELECT working_end_at FROM jobs WHERE id = %s", (undated,))[0][0]
    assert stored == date(2099, 1, 1)


def test_the_still_hidden_count_leaves_out_expired_rows(bare):
    source = _add_source("Count")
    kept, expired, other = (_job(source, n) for n in range(3))
    _sql(HIDE, (kept,))
    _sql(HIDE, (expired,))
    _sql("UPDATE jobs SET status = 'expired', expired_at = now() WHERE id = %s", (expired,))
    _sql("UPDATE jobs SET deleted_at = now(), deleted_by = 'admin' WHERE id = %s", (other,))
    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            counts = d7.day_counts(cur)
    finally:
        conn.close()
    assert counts == {"expired_today": 1, "unread_suppressed_today": 2,
                      "unread_suppressed_open": 1}


def _measure(monkeypatch, capsys):
    monkeypatch.setenv("AIDJOBS_READONLY_DB_URL", TEST_URL)
    assert measure.main() == 0
    return capsys.readouterr().out


def _us_jobs():
    source, org = _add_source("Hope"), _org()
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=20)
    us = {"organisation_id": org, "country_iso": "US", "location_raw": "Austin, TX"}
    _job(source, 1, last_seen_at=now, **us)
    stale = _job(source, 2, last_seen_at=old, **us)
    _job(source, 3, last_seen_at=now, title="Talent Pool", **us)
    _job(source, 4, last_seen_at=None, created_at=now, **us)
    return stale, now


def test_the_d3_script_without_the_column(bare, monkeypatch, capsys):
    _us_jobs()
    out = _measure(monkeypatch, capsys)
    assert "us_domestic_nonprofit=4 " in out
    assert "gate_excluded_not_recent=1 gate_excluded_roster=1" in out
    assert "gate_count_raw=2" in out


def test_the_d3_script_with_the_column(migrated, monkeypatch, capsys):
    stale, now = _us_jobs()
    assert "gate_count_raw=2" in _measure(monkeypatch, capsys)
    _sql("UPDATE jobs SET last_confirmed_at = %s WHERE id = %s", (now, stale))
    out = _measure(monkeypatch, capsys)
    assert "gate_excluded_not_recent=0 gate_excluded_roster=1" in out
    assert "gate_count_raw=3" in out
