"""The per-job confirmation rule's part of the crawl-health mail against real PostgreSQL.
Runs where tests/test_crawl_ownership.py runs."""
import importlib
import itertools
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import pytest
from psycopg2.extras import Json, RealDictCursor

from app import crawl_health as ch
from contracts import d7, job_check_mode

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import TEST_URL, _add_source, _sql, db, schema  # noqa: F401

MIGRATIONS = Path(__file__).resolve().parents[3] / "infra" / "migrations"
FORWARD = next(p for p in (MIGRATIONS / "held" / "pjc_job_check.sql",
                           MIGRATIONS / "pjc_job_check.sql") if p.is_file())
ROLLBACK = MIGRATIONS / "held" / "pjc_job_check_rollback.sql"
NOW = datetime(2027, 1, 20, 1, 0, tzinfo=timezone.utc)
DAY = NOW.date()
BASE = f"AidJobs crawl health — {DAY.isoformat()} UTC"
D7_COUNTS = {"expired_today": 5, "unread_suppressed_open": 60}
SECRET = "job-id-never-shown"
_n = itertools.count()


def _mail():
    return importlib.import_module("app.job_check_mail")


def _migrated():
    return _sql("SELECT to_regclass('public.job_check_days') IS NOT NULL")[0][0]


@pytest.fixture
def bare(db):  # noqa: F811
    was = _migrated()
    _sql(ROLLBACK.read_text(encoding="utf-8"))
    _sql("DELETE FROM crawl_health_mail")
    job_check_mode.set_schema_ready_for_tests(None)
    yield
    _sql("DELETE FROM crawl_health_mail")
    if was:
        _sql(FORWARD.read_text(encoding="utf-8"))


@pytest.fixture
def migrated(db):  # noqa: F811
    was = _migrated()
    _sql(FORWARD.read_text(encoding="utf-8"))
    _sql("DELETE FROM job_check_days")
    _sql("DELETE FROM crawl_health_mail")
    job_check_mode.set_schema_ready_for_tests(None)
    yield
    _sql("DELETE FROM crawl_health_mail")
    if was:
        _sql("DELETE FROM job_check_days")
    else:
        _sql(ROLLBACK.read_text(encoding="utf-8"))


@pytest.fixture
def send(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    monkeypatch.setattr(ch, "utc_today", lambda: DAY)
    sent = {}
    monkeypatch.setattr(ch, "send_resend", lambda **kw: sent.update(kw) or 200)

    def run(mode, d7_counts=D7_COUNTS):
        monkeypatch.setattr(job_check_mode, "MODE", mode)
        _sql("DELETE FROM crawl_health_mail")
        sent.clear()
        conn = psycopg2.connect(TEST_URL)
        try:
            assert ch.run_crawl_health_once(conn, d7_counts=d7_counts)["delivery"] == "sent"
        finally:
            conn.close()
        assert _sql("SELECT delivery FROM crawl_health_mail") == [("sent",)]
        assert SECRET not in sent["text"]
        return dict(sent)

    return run


def _source(name, status="active", read_hours=None):
    source = _add_source(name, status=status)
    _sql("UPDATE sources SET created_at = %s, updated_at = %s, next_run_at = %s WHERE id = %s",
         (NOW - timedelta(days=90), NOW - timedelta(days=2), NOW + timedelta(days=1),
          source["id"]))
    if read_hours is not None:
        _crawl(source, read_hours)
    return source


def _crawl(source, hours, status="ok", valid=3, kind=None):
    _sql("INSERT INTO crawl_logs (source_id, status, valid_count, found, ran_at, run_kind)"
         " VALUES (%s, %s, %s, %s, %s, %s)",
         (source["id"], status, valid, valid, NOW - timedelta(hours=hours), kind))


def _job(source, hidden=False, **over):
    n = next(_n)
    row = {"source_id": source["id"], "org_name": source["org_name"], "title": f"Officer {n}",
           "canonical_hash": f"pjc-{n}", "apply_url": f"https://example.org/{n}",
           "status": "active"}
    if hidden:
        row.update(deleted_at=NOW, deleted_by="system",
                   deletion_reason=job_check_mode.HIDDEN_REASON)
    row.update(over)
    _sql(f"INSERT INTO jobs ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",
         tuple(row.values()))


def _day(mode="live", state="applied", day=DAY, counts=None, per_source=None, simulation=None):
    _sql("INSERT INTO job_check_days (day, mode, state, started_at, checks_used, counts,"
         " per_source, pending, applied, simulation)"
         " VALUES (%s, %s, %s, %s, 12, %s, %s, %s, %s, %s)",
         (day, mode, state, NOW - timedelta(minutes=50), Json(counts or {}),
          Json(per_source or {}), Json([{"id": SECRET}]), Json([{"id": SECRET}]),
          Json({"jobs": {SECRET: {}}, **(simulation or {})})))


def _load(mode):
    conn = psycopg2.connect(TEST_URL)
    try:
        conn.set_session(readonly=True)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            return _mail().load_inputs(cur, mode, DAY)
    finally:
        conn.close()


def test_unread_sources_on_postgresql(migrated):
    stale = _source("Stale", read_hours=100)
    _crawl(stale, 5, status="fail")
    _crawl(stale, 4, status="warn", valid=0)
    _crawl(stale, 3, kind="blank_desc_enrich")
    _job(stale)
    _job(stale)
    _job(stale, hidden=True)
    _job(stale, hidden=True, deadline="2020-01-01")
    _job(stale, hidden=True, status="expired")
    _job(stale, deleted_at=NOW, deleted_by="admin", deletion_reason="x")
    paused = _source("Paused", status="paused", read_hours=200)
    _job(paused, hidden=True)
    _job(_source("Never"))
    _job(_source("Fresh", read_hours=77))
    _job(_source("Gone", status="deleted"), hidden=True)
    _job(_source("Pending", status="pending_validation"))
    _job(_source("Closed"), status="expired")
    _source("Empty")

    inputs = _load("hold")
    assert inputs.still_hidden == 2
    assert _mail().unread_lines(inputs.reads, NOW) == [
        "Stale — 4 days unread, 2 at risk, 1 hidden, next crawl 2027-01-21",
        "Never — never read, 1 at risk, 0 hidden, next crawl 2027-01-21",
        "Paused (paused) — 8 days unread, 0 at risk, 1 hidden, weekly retry from 2027-01-25",
    ]


def test_report_without_the_migration_sends_todays_mail(bare, send):
    _job(_source("Alpha"))
    off = send("off")
    assert off["subject"] == BASE and "Shelf-life" in off["text"]
    assert send("report") == off


@pytest.mark.parametrize("split", [True, False])
def test_the_live_mail(migrated, send, monkeypatch, split):
    if not split:
        monkeypatch.setattr(ch, "_split_with_history", lambda cur, rows, now: None)
    source = _source("Alpha")
    _job(source)
    _job(source, status="expired", expired_at=datetime.now(timezone.utc))
    _day(state="braked", counts={"checked": 12, "kept": 3, "waiting": 4, "still_hidden": 6,
                                 "alerts": ["brake_day"], "removals_proposed": 50,
                                 "brake_day": 40},
         per_source={source["id"]: {"system": "lever", "waiting": 4, "cant_tell": 6}})
    _day(day=DAY - timedelta(days=1), counts={"checked": 999})
    sent = send("live")
    assert sent["subject"] == f"[ALERT: per-job check daily brake] {BASE}"
    body = sent["text"]
    assert body.startswith(f"{BASE}\n\nALERTS:\n  - Daily brake: 50 jobs")
    assert ("New issues" in body) == split
    assert "Alpha — never read, 1 at risk, 0 hidden" in body
    assert "checked 12, kept 3" in body and "still hidden 6" in body and "999" not in body
    assert "Waiting by source: Alpha 4" in body
    assert "Alpha (lever) — 6 can't tell" in body
    assert "Expired (all reasons, expired_at today): 1" in body
    assert "Shelf-life" not in body and "Duplicate rate" in body


def test_live_with_no_row_and_with_a_running_row(migrated, send):
    _job(_source("Alpha"), hidden=True)
    sent = send("live", d7_counts=None)
    assert "no run today" in sent["subject"]
    assert "No results yet; still hidden 1" in sent["text"]
    assert "expired_at today): 0" in sent["text"]
    _day(state="running")
    sent = send("live")
    assert "run unfinished" in sent["subject"]
    assert "(started 00:10 UTC); 12 checks used so far" in sent["text"]


def test_the_hold_mail(migrated, send, monkeypatch):
    _job(_source("Alpha"), hidden=True)
    monkeypatch.setenv(job_check_mode.OVERRIDE_ENV, "1")
    sent = send("live")
    assert sent["subject"] == f"[ALERT: per-job check on hold] {BASE}"
    assert "Alpha — never read, 0 at risk, 1 hidden" in sent["text"]
    assert "On hold; still hidden 1" in sent["text"] and "Shelf-life" not in sent["text"]


def _report_day(source, day, number):
    entry = {"day": "2027-01-25", "removed": 2, "hidden": 3,
             "per_source": {source["id"]: {"removed": 2, "hidden": 3}}}
    _day("report", day=day, counts={"checked": 8, "removed": 1},
         simulation={"report_day": number,
                     "validation": [{"id": SECRET, "source_id": source["id"],
                                     "system": "lever", "validated": True,
                                     "expected": "closed", "verdict": "closed",
                                     "outcome": "fetched", "reason": "gone"}],
                     "projection": {"days": [entry], "switch_on": entry}})


def test_the_report_mail(migrated, send):
    source = _source("Alpha")
    _job(source)
    _report_day(source, DAY - timedelta(days=1), 1)
    _report_day(source, DAY, 2)
    _report_day(source, DAY + timedelta(days=1), 3)  # later than this mail: ignored
    off = send("off")
    sent = send("report")
    assert sent["subject"] == BASE
    assert sent["text"].startswith(off["text"] + "\nPer-job check, REPORT ONLY, day 2")
    assert "checked 8, kept 0, removed 1" in sent["text"]
    assert "Complete days: 2 of 2 recorded" in sent["text"]
    assert "on validated systems: 2 of 2 (100%)" in sent["text"]
    assert "Planned switch-on 2027-01-25: removed 2, hidden 3" in sent["text"]
    assert "Alpha: removed 2, hidden 3" in sent["text"]

    _sql("DELETE FROM job_check_days WHERE day = %s", (DAY,))
    _day("report", state="skipped", counts={"skip_reason": "late"},
         simulation={"report_day": 2})
    body = send("report")["text"]
    assert "started too late" in body and "Complete days: 1 of 2 recorded" in body
    assert "(from the run of 2027-01-19):" in body


@pytest.mark.parametrize("mode", ["live", "hold", "report"])
def test_a_failed_query_keeps_the_claim_and_the_mail(migrated, send, monkeypatch, mode):
    _job(_source("Alpha"))
    monkeypatch.setattr(_mail(), "SOURCE_READS_SQL", "SELECT no_such_column FROM jobs")
    sent = send(mode)
    assert "could not be read" in sent["text"]
    assert "New issues" in sent["text"] and "Duplicate rate" in sent["text"]
    assert "expired_at today): 5" in sent["text"]


def test_live_without_the_migration_still_sends(bare, send):
    sent = send("live")
    assert "results unavailable" in sent["subject"]
    assert d7.format_d7_mail_lines()[0] not in sent["text"]


@pytest.mark.parametrize("mode", ["live", "hold", "report"])
def test_the_preview_works_read_only(migrated, monkeypatch, mode):
    _job(_source("Alpha"))
    _day("report" if mode == "report" else "live")
    monkeypatch.setattr(job_check_mode, "MODE", mode)
    conn = psycopg2.connect(TEST_URL)
    try:
        conn.set_session(readonly=True)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            body = ch.compose_crawl_health_body(cur, day=DAY, now=NOW)
    finally:
        conn.close()
    assert "Alpha — never read" in body and "could not be read" not in body
