"""The per-job check migration against real PostgreSQL: apply, re-apply, rollback, re-apply.

Runs where tests/test_crawl_ownership.py runs, in the same pytest process and with the same
guards, imported from it. Its schema fixture applies pjc_job_check.sql as the deploy does.
Existing job rows stay unchanged: the file writes no rows. In CI the grants are those of
aidjobs_app after 02_grants.sql.
"""
from datetime import datetime, timezone

import pytest

from tests.test_catalogue_incremental_db import _insert  # noqa: F401

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    ADMIN_URL,
    PJC_MIGRATION,
    PJC_ROLLBACK,
    TEST_URL,
    _add_source,
    _migrate_runner,
    _sql,
    db,
    schema,
)

FORWARD = PJC_MIGRATION
ROLLBACK = PJC_ROLLBACK
WHEN = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)


def _apply(path):
    _migrate_runner()._run_psql_file(ADMIN_URL, path)


def _has_column():
    return bool(_sql(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'"
        " AND table_name = 'jobs' AND column_name = 'last_confirmed_at'"))


def _has_table():
    return bool(_sql("SELECT to_regclass('public.job_check_days') IS NOT NULL")[0][0])


def _job_snapshot(job_id):
    """The saved row without last_confirmed_at, which the migration adds empty."""
    return _sql(
        "SELECT to_jsonb(j) - 'last_confirmed_at' FROM jobs j WHERE id = %s", (job_id,)
    )[0][0]


def _column_shape():
    return _sql(
        "SELECT format_type(atttypid, atttypmod) || ':' || attnotnull || ':' || atthasdef"
        " FROM pg_attribute WHERE attrelid = 'public.jobs'::regclass"
        " AND attname = 'last_confirmed_at' AND NOT attisdropped")[0][0]


def _table_rows():
    return _sql("SELECT count(*) FROM public.job_check_days")[0][0]


def _restore():
    _apply(FORWARD)


@pytest.fixture
def applied(db):  # noqa: F811
    """The schema after the deploy, the per-job check applied, one saved job."""
    assert _has_column() and _has_table()
    source = _add_source("Promote")
    job = _insert(source, 1, last_seen_at=WHEN)
    yield source, job
    _restore()


def test_apply_reapply_rollback_and_reapply_leave_existing_rows_unchanged(applied):
    """The schema fixture applied the [active] file with migrate.py's psql -f path, as the
    deploy does. A re-run is a no-op; the held rollback drops the column and table; the
    forward file restores them. The saved job is unchanged throughout."""
    _source, job = applied
    before = _job_snapshot(job)
    assert _column_shape() == "timestamp with time zone:false:false"
    assert _sql("SELECT last_confirmed_at FROM jobs WHERE id = %s", (job,))[0][0] is None
    assert _table_rows() == 0

    _apply(FORWARD)  # IF NOT EXISTS: a re-run changes nothing
    assert _has_column() and _has_table()
    assert _job_snapshot(job) == before
    assert _sql("SELECT last_confirmed_at FROM jobs WHERE id = %s", (job,))[0][0] is None
    assert _table_rows() == 0
    assert _column_shape() == "timestamp with time zone:false:false"

    _apply(ROLLBACK)
    assert not _has_column() and not _has_table()
    assert _job_snapshot(job) == before

    _apply(ROLLBACK)  # DROP IF EXISTS: a second rollback is a no-op
    assert not _has_column() and not _has_table()
    assert _job_snapshot(job) == before

    _apply(FORWARD)
    assert _has_column() and _has_table()
    assert _job_snapshot(job) == before
    assert _sql("SELECT last_confirmed_at FROM jobs WHERE id = %s", (job,))[0][0] is None
    assert _table_rows() == 0
    if ADMIN_URL != TEST_URL:
        grants = _sql(
            "SELECT has_table_privilege('aidjobs_app', 'public.job_check_days', 'SELECT'),"
            " has_table_privilege('aidjobs_app', 'public.job_check_days', 'INSERT'),"
            " has_table_privilege('aidjobs_app', 'public.job_check_days', 'UPDATE'),"
            " has_table_privilege('aidjobs_app', 'public.job_check_days', 'DELETE'),"
            " has_table_privilege('aidjobs_readonly', 'public.job_check_days', 'SELECT'),"
            " has_table_privilege('aidjobs_readonly', 'public.job_check_days', 'INSERT')")
        assert grants == [(True, True, True, True, True, False)]
