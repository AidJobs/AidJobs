"""Per-job confirmation rule, public side: the served last_seen_at, the public end date, the
still-hidden count and the D-3 measuring script. The SQL runs on PostgreSQL in
tests/test_job_check_catalogue_db.py."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import pytest

import app.search as search
from app import catalogue_incremental as inc
from app import landings as landings_mod
from app import public_job
from app.db_config import db_config
from contracts import d7, job_check_mode
from scripts import measure_us_nonprofit_share as measure

MODES = ("off", "report", "live", "hold")
GOLDEN = (Path(__file__).resolve().parents[2] / "frontend" / "lib" / "__tests__" / "fixtures"
          / "public" / "public-job.json")
PUBLIC_KEYS = [
    "id", "org_name", "title", "location_raw", "country_iso", "is_remote", "locations",
    "deadline", "apply_url", "last_seen_at", "posted_on", "created_at", "first_seen_at",
    "working_end_at", "description", "contract_type", "work_modality", "salary_range_text",
    "facts", "valid_through", "date_posted", "listed_on", "roster_like",
]
JOB_KEYS = [
    "id", "org_name", "title", "location_raw", "country_iso", "level_norm", "career_type",
    "work_modality", "org_type", "international_eligible", "deadline", "apply_url",
    "last_seen_at", "mission_tags", "benefits", "policy_flags", "description_snippet",
    "description", "posted_on", "created_at", "locations", "is_remote", "contract_type",
    "salary_range_text", "advert_language", "status", "expired_at", "deleted_at", "source_id",
    "first_seen_at", "working_end_at",
]


def _mode(monkeypatch, mode):
    monkeypatch.setattr(job_check_mode, "MODE", mode)
    job_check_mode.set_schema_ready_for_tests(True)


@pytest.fixture(autouse=True)
def _d7_columns():
    d7.set_d7_columns_ready_for_tests(True)
    yield
    d7.reset_d7_columns_ready_for_tests()


class _Db:
    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]
        self.log = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None

    def cursor(self, **kw):
        return self

    def execute(self, sql, params=None):
        self.log.append(sql)

    def fetchall(self):
        return [dict(r) for r in self.rows]

    def fetchone(self):
        return dict(self.rows[0]) if self.rows else None

    def close(self):
        return None


def _connect(monkeypatch, rows=()):
    fake = _Db(rows)
    monkeypatch.setattr(psycopg2, "connect", lambda *a, **kw: fake)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    return fake


def _service():
    service = search.SearchService.__new__(search.SearchService)
    service.db_enabled = True
    return service


def _row(**over):
    row = dict.fromkeys(JOB_KEYS)
    row.update(id="job-1", title="Officer", org_name="Org", status="active",
               created_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
               first_seen_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
               working_end_at=date(2026, 12, 31))
    row.update(over)
    return row


def _queries(monkeypatch):
    fake = _connect(monkeypatch)
    landings_mod.load_open_landing_jobs()
    _service()._get_job_by_id_sync("job-1")
    _service()._get_public_job_by_id_sync("job-1")
    loader, by_id, page = [q for q in fake.log if "FROM jobs" in q]
    return {"loader": loader, "by_id": by_id, "page": page, "digest": inc.digest_rows_sql(),
            "changed": inc._landing_rows_sql(True), "all": inc._landing_rows_sql(False)}


# --- last_seen_at -----------------------------------------------------------------------------


def test_off_and_report_keep_todays_sql(monkeypatch):
    _mode(monkeypatch, "off")
    off = _queries(monkeypatch)
    _mode(monkeypatch, "report")
    assert _queries(monkeypatch) == off
    assert landings_mod.open_job_columns_sql() == landings_mod.OPEN_JOB_COLUMNS_SQL
    assert "j.last_seen_at, s.org_type" in off["digest"]
    assert search.SearchService._job_by_id_select_list(None) == (
        search.SearchService._JOB_BY_ID_COLUMNS.rstrip() + ", first_seen_at, working_end_at")
    for sql in off.values():
        assert "last_confirmed_at" not in sql and "GREATEST" not in sql


@pytest.mark.parametrize("mode", ["live", "hold"])
def test_live_and_hold_serve_the_effective_date_everywhere(monkeypatch, mode):
    _mode(monkeypatch, "off")
    off = _queries(monkeypatch)
    _mode(monkeypatch, mode)
    on = _queries(monkeypatch)
    for name, sql in on.items():
        alias = "" if name in ("by_id", "page") else "j"
        plain = "j.last_seen_at" if alias else "last_seen_at"
        served = f"{job_check_mode.confirmed_at_sql(alias)} AS last_seen_at"
        assert sql.count(served) == 1, name
        # Nothing else in the query moves.
        assert sql.replace(served, plain) == off[name], name


def test_the_override_keeps_the_effective_date(monkeypatch):
    _mode(monkeypatch, "live")
    monkeypatch.setenv(job_check_mode.OVERRIDE_ENV, "1")
    assert job_check_mode.configured_mode() == "hold"
    assert "last_confirmed_at" in landings_mod.open_job_columns_sql()


# --- public end date --------------------------------------------------------------------------


@pytest.mark.parametrize("mode", MODES)
def test_undated_jobs_have_no_public_end_date(monkeypatch, mode):
    _mode(monkeypatch, mode)
    _connect(monkeypatch, [_row()])
    page = _service()._get_public_job_by_id_sync("job-1")["data"]
    assert list(page) == PUBLIC_KEYS
    assert page["valid_through"] is None and page["working_end_at"] is None
    assert page["date_posted"] == "2026-11-01"
    job = _service()._get_job_by_id_sync("job-1")["data"]
    assert list(job) == [*JOB_KEYS, "facts"]
    assert job["working_end_at"] is None


@pytest.mark.parametrize("mode", MODES)
def test_dated_jobs_take_valid_through_from_the_deadline(monkeypatch, mode):
    _mode(monkeypatch, mode)
    _connect(monkeypatch, [_row(deadline=date(2099, 5, 6))])
    page = _service()._get_public_job_by_id_sync("job-1")["data"]
    assert page["valid_through"] == "2099-05-06" and page["working_end_at"] is None
    job = _service()._get_job_by_id_sync("job-1")["data"]
    assert job["deadline"] == "2099-05-06" and job["working_end_at"] is None
    assert "valid_through" not in job


def test_a_closed_undated_job_has_no_public_end_date(monkeypatch):
    _connect(monkeypatch, [_row(status="expired", expired_at=datetime.now(timezone.utc))])
    answer = _service()._get_public_job_by_id_sync("job-1")
    assert answer["lifecycle"] == "closed"
    assert answer["data"]["valid_through"] is None
    assert answer["data"]["working_end_at"] is None


def test_the_payload_alone_hides_the_working_end():
    row = _row()
    assert public_job.valid_through_for_markup(row) is None
    assert public_job.valid_through_for_markup({**row, "working_end_at": None}) is None
    assert public_job.valid_through_for_markup({**row, "deadline": "2027-02-03"}) == date(
        2027, 2, 3)
    page = public_job.public_job_payload(row)
    assert page["working_end_at"] is None and page["valid_through"] is None
    assert row["working_end_at"] == date(2026, 12, 31)  # the caller's row is untouched


def test_no_key_is_added_without_the_d7_columns(monkeypatch):
    d7.set_d7_columns_ready_for_tests(False)
    row = {k: v for k, v in _row().items() if k not in ("first_seen_at", "working_end_at")}
    _connect(monkeypatch, [row])
    assert "working_end_at" not in _service()._get_job_by_id_sync("job-1")["data"]
    page = _service()._get_public_job_by_id_sync("job-1")["data"]
    assert "working_end_at" not in page and page["valid_through"] is None


def test_the_websites_golden_is_what_the_backend_sends():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert list(golden) == PUBLIC_KEYS
    assert golden["working_end_at"] is None
    row = {k: v for k, v in golden.items() if k not in ("valid_through", "date_posted")}
    assert public_job.public_job_payload({**row, "working_end_at": "2027-01-01"}) == golden


# --- still-hidden count -----------------------------------------------------------------------


def test_the_still_hidden_count_covers_active_rows_only():
    sql = " ".join(d7.DAY_COUNTS_SQL.split())
    clause = re.search(r"FILTER \( WHERE ([^()]*?) \) AS unread_suppressed_open", sql).group(1)
    assert "status = 'active'" in clause
    assert "deleted_at IS NOT NULL" in clause
    assert sql.count("status = 'active'") == 1


# --- D-3 --------------------------------------------------------------------------------------

NOW = datetime(2027, 1, 20, 12, 0, tzinfo=timezone.utc)


def _us(n, age=1, **over):
    seen = NOW - timedelta(days=age)
    row = {"id": str(n), "country_iso": "US", "org_name": "Hope", "organisation_id": "o1",
           "title": f"Officer {n}", "location_raw": "Austin, TX", "first_seen_at": seen,
           "last_seen_at": seen, "confirmed_at": seen, "org_type": "ngo",
           "ein": "12-3456789", "excluded_reason": None}
    row.update(over)
    return row


def test_seen_recently_is_under_14_utc_days():
    assert measure.SEEN_RECENTLY_DAYS == 14
    assert measure.seen_recently(NOW, NOW)
    assert measure.seen_recently(datetime(2027, 1, 7, 0, 0, tzinfo=timezone.utc), NOW)
    assert not measure.seen_recently(datetime(2027, 1, 6, 23, 59, tzinfo=timezone.utc), NOW)
    assert not measure.seen_recently(None, NOW)
    # 2027-01-07 02:00 at +05:30 is 2027-01-06 in UTC.
    ist = timezone(timedelta(hours=5, minutes=30))
    assert not measure.seen_recently(datetime(2027, 1, 7, 2, 0, tzinfo=ist), NOW)


def test_the_gate_count_leaves_out_stale_and_roster_jobs():
    rows = [_us(1), _us(2, age=13), _us(3, age=14), _us(4, title="Join our Talent Pool"),
            _us(5, age=30, title="Expert Roster"), _us(6, confirmed_at=None)]
    kept, stale, roster = measure.gate_rows(rows, NOW)
    assert [r["id"] for r in kept] == ["1", "2"]
    assert (stale, roster) == (2, 2)


def test_the_script_reads_the_confirmation_only_when_the_column_exists():
    assert job_check_mode.confirmed_at_sql("j") in measure.open_rows_sql(True)
    without = measure.open_rows_sql(False)
    assert "last_confirmed_at" not in without
    assert "COALESCE(j.last_seen_at, j.created_at)" in without


def test_the_script_prints_the_filtered_gate_count(monkeypatch, capsys):
    now = datetime.now(timezone.utc)
    rows = [_us(1, confirmed_at=now), _us(2, confirmed_at=now, title="Officer 1"),
            _us(3, confirmed_at=now - timedelta(days=20)),
            _us(4, confirmed_at=now, title="General Application")]
    _connect(monkeypatch, rows)
    monkeypatch.setattr(measure, "has_confirmed_column", lambda cur: True)
    monkeypatch.setenv("AIDJOBS_READONLY_DB_URL", "postgresql://fake")
    assert measure.main() == 0
    out = capsys.readouterr().out
    assert "us_domestic_nonprofit=4 " in out
    assert "gate_excluded_not_recent=1 gate_excluded_roster=1 seen_recently_days=14" in out
    assert "gate_count_raw=2" in out
    assert "gate_count_deduped=1 " in out
