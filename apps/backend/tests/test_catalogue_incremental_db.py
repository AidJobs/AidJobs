"""R-3 against real PostgreSQL: the [active] content-digest migration and the change-only pass.

Runs where tests/test_crawl_ownership.py runs, in the same pytest process and with the same
guards, imported from it. Its schema fixture applies R-3 as the deploy does. In CI the
catalogue pass and the crawler's save connect as aidjobs_app.
"""
import uuid
from datetime import datetime, timezone

import psycopg2
import psycopg2.extensions
import pytest

from app import catalogue_fingerprint as fp
from app import catalogue_incremental as inc
from app import catalogue_rebuild as rebuild
from app import landings as landings_mod
from app import public_search_index as psi
from app import title_facts_cache as facts_cache
from app.db_config import db_config
from contracts import persist

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    ADMIN_URL,
    R3_DIGEST_MIGRATION,
    R3_DIGEST_ROLLBACK,
    TEST_URL,
    _add_source,
    _migrate_runner,
    _sql,
    db,
    schema,
)

FORWARD = R3_DIGEST_MIGRATION
ROLLBACK = R3_DIGEST_ROLLBACK
WHEN = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)


def _apply(path):
    """Run a migration file in one session; the files carry their own BEGIN and COMMIT."""
    _sql(path.read_text(encoding="utf-8"))


def _apply_forward():
    _apply(FORWARD)
    if ADMIN_URL != TEST_URL:
        _sql("REVOKE EXECUTE ON FUNCTION public.jobs_content_digest_update() FROM PUBLIC")


def _has_column():
    return bool(_sql(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'"
        " AND table_name = 'jobs' AND column_name = 'content_digest'"))


def _forget():
    rebuild.reset_for_tests()
    facts_cache._reset_cache_for_tests()
    with landings_mod._lock:
        landings_mod._catalog = None
        landings_mod._rebuilding = False
        landings_mod._rebuild_pending = False
    with psi._cv:
        psi._index = []
        psi._built = False
        psi._tombstones = set()
        psi._rebuilding = False
        psi._rebuild_pending = False
    psi._last_failed_at = None
    psi.clear_result_cache()


@pytest.fixture
def connecting(db, monkeypatch):  # noqa: F811
    """The schema after the deploy, R-3 applied, with the code connecting as the test login."""
    assert _has_column()
    _sql("DELETE FROM organisations")
    params = psycopg2.extensions.parse_dsn(TEST_URL)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: dict(params))
    for name in ("AIDJOBS_DATA_DIR", "AIDJOBS_GIT_SHA", "AIDJOBS_PROCESS_ROLE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("app.catalogue_revalidate.notify_frontend_catalogue_revalidate",
                        lambda *, targets=None: True)
    _forget()
    yield
    _forget()
    _apply(ROLLBACK)
    _sql("TRUNCATE jobs CASCADE")
    _sql("DELETE FROM organisations")
    _apply_forward()


@pytest.fixture
def plain(connecting):
    """Production's jobs columns before R-3 (or after its rollback)."""
    _apply(ROLLBACK)
    yield


@pytest.fixture
def r3(connecting):
    yield


def _org(name="Hope Org", ein="12-3456789"):
    return str(_sql(
        "INSERT INTO organisations (name, slug, ein) VALUES (%s, %s, %s) RETURNING id",
        (name, name.lower().replace(" ", "-"), ein))[0][0])


def _insert(source, n, org=None, **over):
    us = n % 3 == 0
    row = {
        "id": str(uuid.UUID(int=n + 1)),
        "source_id": source["id"],
        "organisation_id": org,
        "org_name": source["org_name"],
        "title": f"Programme Officer {n}",
        "apply_url": f"https://example.org/jobs/{n}",
        "canonical_hash": f"r3-{n}",
        "location_raw": "Austin, TX" if us else "Nairobi, Kenya",
        "country_iso": "US" if us else "KE",
        "us_state": "TX" if us else None,
        "us_state_basis": "location_postal" if us else None,
        "is_remote": n % 2 == 0,
        "description": f"Lead health programme {n}.",
        "advert_language": "en",
        "status": "active",
        "last_seen_at": WHEN,
    }
    row.update(over)
    cols = ", ".join(row)
    marks = ", ".join(["%s"] * len(row))
    _sql(f"INSERT INTO jobs ({cols}) VALUES ({marks})", tuple(row.values()))
    return row["id"]


def _digest(job_id):
    return _sql("SELECT content_digest FROM jobs WHERE id = %s", (job_id,))[0][0]


def _expected(job_id):
    return _sql(f"SELECT {inc.digest_sql('j')} FROM jobs j WHERE id = %s", (job_id,))[0][0]


def _pass():
    assert rebuild._rebuild_pass_keep_previous_on_error() is True
    return inc.last_mode()


def _assert_equals_full():
    catalog = landings_mod.get_cached_catalog()
    index = psi.get_cached_index()
    fingerprint = rebuild._swapped.fingerprint
    facts, digests = dict(facts_cache._cache), dict(facts_cache._digests)
    fresh_digests: dict = {}
    fresh = facts_cache._load_open_job_facts(None, None, fresh_digests)
    assert facts == fresh
    assert digests == fresh_digests
    jobs = landings_mod.load_open_landing_jobs()
    assert catalog == landings_mod.build_catalog_from_jobs(jobs)
    assert index == psi.build_index_from_jobs(jobs)
    assert fingerprint == fp.catalogue_fingerprint(jobs)


def test_the_deploy_path_leaves_the_column_and_the_pass_uses_it(r3):
    assert FORWARD.parent.name == "migrations" and FORWARD.is_file()
    assert not (ROLLBACK.parent / FORWARD.name).exists()
    source = _add_source("Promoted")
    job = _insert(source, 1)
    assert _digest(job) == _expected(job)
    assert _pass() == "full"
    assert _pass() == "incremental"
    _assert_equals_full()


def test_without_the_column_the_pass_is_the_full_one(plain):
    source = _add_source("Held")
    _insert(source, 1)
    assert _pass() == "held"
    assert _pass() == "held"
    assert not _has_column()
    _assert_equals_full()


def test_migration_applies_reruns_rolls_back_and_writes_no_rows(plain):
    source = _add_source("Migrate")
    job = _insert(source, 1)
    before = _sql("SELECT row_to_json(j)::text FROM jobs j")[0][0]
    migrate = _migrate_runner()  # the deploy's psql -f path
    migrate._run_psql_file(ADMIN_URL, FORWARD)
    migrate._run_psql_file(ADMIN_URL, FORWARD)
    assert _digest(job) is None  # existing rows wait for a change or the backfill
    migrate._run_psql_file(ADMIN_URL, ROLLBACK)
    migrate._run_psql_file(ADMIN_URL, ROLLBACK)
    assert not _has_column()
    assert _sql("SELECT row_to_json(j)::text FROM jobs j")[0][0] == before
    assert _sql("SELECT to_regprocedure('public.jobs_content_digest_update()')")[0][0] is None


def test_migration_refuses_a_column_of_another_type(plain):
    _sql("ALTER TABLE jobs ADD COLUMN content_digest integer")
    with pytest.raises(SystemExit):
        _migrate_runner()._run_psql_file(ADMIN_URL, FORWARD)
    _sql("ALTER TABLE jobs DROP COLUMN content_digest")


def test_the_crawler_save_writes_the_digest(r3):
    source = _add_source("Saver")
    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor() as cur:
            candidate = {"title": "Programme Officer", "apply_url": "https://example.org/j/1",
                         "admitted": True, "description": "Lead the health programme."}
            assert persist.persist_candidate(
                cur, candidate, observed_at=WHEN, heuristics=False, source_id=source["id"],
                org_name="Saver") == "created"
        conn.commit()
        job = str(_sql("SELECT id FROM jobs")[0][0])
        first = _digest(job)
        assert first == _expected(job)
        with conn.cursor() as cur:
            changed = dict(candidate, description="Lead the finance and audit programme.")
            assert persist.persist_candidate(
                cur, changed, observed_at=WHEN, heuristics=False, source_id=source["id"],
                org_name="Saver") == "updated"
        conn.commit()
        assert _digest(job) not in (None, first)
        assert _digest(job) == _expected(job)
    finally:
        conn.close()


UPDATES = {
    "title": "'Other title'",
    "org_name": "'Other Org'",
    "location_raw": "'Rome'",
    "country_iso": "'IT'",
    "us_state": "'NY'",
    "is_remote": "NOT is_remote",
    "deadline": "CURRENT_DATE + 30",
    "apply_url": "'https://example.org/moved'",
    "source_id": "NULL",
    "organisation_id": "NULL",
    "description": "'Edited by an admin'",
    "contract_type": "'Consultancy'",
    "advert_language": "'fr'",
    "status": "'expired'",
    "deleted_at": "now()",
}


def test_every_covered_column_changes_the_digest_for_any_writer(r3):
    assert set(UPDATES) == set(inc.DIGEST_COLUMNS)
    source = _add_source("Writer")
    org = _org()
    for n, (column, value) in enumerate(UPDATES.items()):
        job = _insert(source, n * 3, org)
        before = _digest(job)
        assert before == _expected(job)
        _sql(f"UPDATE jobs SET {column} = {value} WHERE id = %s", (job,), url=TEST_URL)
        after = _digest(job)
        assert after != before, column
        assert after == _expected(job), column


def test_sightings_keep_the_digest_and_a_forged_digest_is_replaced(r3):
    source = _add_source("Sight")
    job = _insert(source, 1)
    before = _digest(job)
    _sql("UPDATE jobs SET last_seen_at = now(), view_count = 5 WHERE id = %s", (job,))
    assert _digest(job) == before
    _sql("UPDATE jobs SET content_digest = 'forged' WHERE id = %s", (job,))
    assert _digest(job) == before
    _sql("UPDATE jobs SET content_digest = NULL WHERE id = %s", (job,))
    assert _digest(job) == before
    other = _insert(source, 2, content_digest="forged")
    assert _digest(other) == _expected(other)


def test_null_and_empty_and_shifted_values_differ(r3):
    source = _add_source("Nulls")
    job = _insert(source, 1)
    _sql("UPDATE jobs SET description = NULL WHERE id = %s", (job,))
    null = _digest(job)
    _sql("UPDATE jobs SET description = '' WHERE id = %s", (job,))
    assert _digest(job) != null
    _sql("UPDATE jobs SET title = 'ab', org_name = 'c' WHERE id = %s", (job,))
    one = _digest(job)
    _sql("UPDATE jobs SET title = 'a', org_name = 'bc' WHERE id = %s", (job,))
    assert _digest(job) != one


def test_infinite_deadlines_and_cascaded_updates_keep_the_digest_right(r3):
    source = _add_source("Edge")
    job = _insert(source, 1)
    seen = set()
    for value in ("NULL", "'infinity'", "'-infinity'", "DATE '2030-01-01'"):
        _sql(f"UPDATE jobs SET deadline = {value} WHERE id = %s", (job,))
        assert _digest(job) == _expected(job)
        seen.add(_digest(job))
    assert len(seen) == 4
    _sql("DELETE FROM sources WHERE id = %s", (source["id"],))
    assert _sql("SELECT source_id FROM jobs WHERE id = %s", (job,))[0][0] is None
    assert _digest(job) == _expected(job)


def test_a_trigger_missing_a_column_or_an_unknown_trigger_turns_the_path_off(r3):
    source = _add_source("Columns")
    _insert(source, 1)
    assert _pass() == "full"
    columns = ", ".join(c for c in inc.TRIGGER_COLUMNS if c != "title")
    _sql(f"CREATE OR REPLACE TRIGGER {inc.TRIGGER_NAME} BEFORE INSERT OR UPDATE OF {columns}"
         f" ON public.jobs FOR EACH ROW EXECUTE FUNCTION public.{inc.FUNCTION_NAME}()")
    assert _pass() == "held"
    _apply(FORWARD)
    assert _pass() == "full"
    _sql("CREATE FUNCTION public.a_other() RETURNS trigger LANGUAGE plpgsql"
         " AS $$ BEGIN NEW.title := NEW.title || '!'; RETURN NEW; END $$")
    _sql("CREATE TRIGGER a_other BEFORE UPDATE ON public.jobs FOR EACH ROW"
         " EXECUTE FUNCTION public.a_other()")
    try:
        assert _pass() == "held"
    finally:
        _sql("DROP FUNCTION public.a_other() CASCADE")
    assert _pass() == "full"


def test_incremental_passes_equal_a_full_rebuild_on_postgresql(r3):
    a, b = _add_source("Alpha"), _add_source("Beta")
    org = _org()
    ids = [_insert(a if n % 2 else b, n, org if n % 3 == 0 else None) for n in range(24)]
    assert _pass() == "full"
    _assert_equals_full()

    steps = [
        ("INSERT INTO jobs (source_id, org_name, title, canonical_hash, country_iso,"
         " location_raw, description) VALUES (%s, 'Alpha', 'New Officer', 'r3-new', 'FR',"
         " 'Paris', 'Finance')", (a["id"],)),
        ("UPDATE jobs SET title = 'Senior Humanitarian Advisor', country_iso = 'US',"
         " location_raw = 'Boston, MA', us_state = 'MA', us_state_basis = 'location_postal',"
         " organisation_id = %s WHERE id = %s", (org, ids[1])),
        ("DELETE FROM jobs WHERE id = %s", (ids[2],)),
        ("UPDATE jobs SET status = 'expired' WHERE id = %s", (ids[3],)),
        ("UPDATE jobs SET status = 'active' WHERE id = %s", (ids[3],)),
        ("UPDATE jobs SET deleted_at = now() WHERE id = %s", (ids[4],)),
        ("UPDATE jobs SET deadline = CURRENT_DATE - 1 WHERE id = %s", (ids[5],)),
        ("UPDATE jobs SET description = 'Rolling basis. Apply any time.' WHERE id = %s",
         (ids[6],)),
        ("UPDATE sources SET org_type = 'un' WHERE id = %s", (b["id"],)),
        ("UPDATE organisations SET excluded_reason = 'university' WHERE id = %s", (org,)),
        ("UPDATE organisations SET excluded_reason = NULL WHERE id = %s", (org,)),
        ("UPDATE jobs SET last_seen_at = last_seen_at + interval '1 hour'", None),
        ("UPDATE jobs SET apply_url = 'https://example.org/x' WHERE id = %s", (ids[7],)),
    ]
    for n, (sql, params) in enumerate(steps):
        _sql(sql, params)
        assert _pass() == "incremental", sql
        if n == 11:  # only last_seen_at: R-1 keeps memory
            continue
        _assert_equals_full()


def test_rows_without_a_digest_are_handled_and_the_backfill_fills_them(plain):
    source = _add_source("Legacy")
    ids = [_insert(source, n) for n in range(6)]
    _apply(FORWARD)
    assert _pass() == "full"
    _sql("UPDATE jobs SET last_seen_at = now()")
    assert all(_digest(i) is None for i in ids)  # a sighting is no backfill
    assert _pass() == "incremental"
    _sql("UPDATE jobs SET title = 'Changed Legacy' WHERE id = %s", (ids[0],))
    assert _digest(ids[0]) == _expected(ids[0])
    assert _pass() == "incremental"
    _assert_equals_full()
    _sql("UPDATE jobs SET content_digest = '' WHERE content_digest IS NULL")
    assert all(_digest(i) == _expected(i) for i in ids)
    assert _pass() == "incremental"
    _sql("UPDATE jobs SET title = 'After backfill' WHERE id = %s", (ids[1],))
    assert _pass() == "incremental"
    _assert_equals_full()


def test_a_disabled_or_changed_trigger_turns_the_change_only_path_off(r3):
    source = _add_source("Guard")
    _insert(source, 1)
    assert _pass() == "full"
    _sql(f"ALTER TABLE jobs DISABLE TRIGGER {inc.TRIGGER_NAME}")
    assert _pass() == "held"
    _sql(f"ALTER TABLE jobs ENABLE TRIGGER {inc.TRIGGER_NAME}")
    assert _pass() == "full"
    assert _pass() == "incremental"
    _apply(FORWARD)  # re-created: a new identity, so a new baseline
    assert _pass() == "full"
    _sql("CREATE OR REPLACE FUNCTION public.jobs_content_digest_update() RETURNS trigger"
         " LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$")
    assert _pass() == "held"
    _assert_equals_full()


def test_a_rollback_under_a_running_process_returns_to_todays_pass(r3):
    source = _add_source("Back")
    _insert(source, 1)
    assert _pass() == "full"
    _apply(ROLLBACK)
    assert _pass() == "held"
    _assert_equals_full()
