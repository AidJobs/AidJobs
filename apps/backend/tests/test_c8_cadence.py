"""C-8: the crawl interval follows each source's rate of new jobs (orchestrator.py).

Replaces the adaptive health, activity and no-change rules of decision 13 (W-39). The clock
and the jitter are pinned; a fake cursor answers the cadence read. The SQL itself runs on
PostgreSQL in tests/test_crawl_ownership.py.
"""
from __future__ import annotations

import asyncio
import logging
import types
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

import app.source_health as source_health
import orchestrator
from contracts.open_job import open_jobs_sql
from crawler_v2.job_pages import BLANK_DESC_ENRICH_RUN_KIND
from orchestrator import CrawlerOrchestrator

NOW = datetime(2026, 12, 30, 12, 0, 0)
DAY = 86400


class _Clock(datetime):
    @classmethod
    def utcnow(cls):
        return NOW


@pytest.fixture(autouse=True)
def jitter(monkeypatch):
    state = {"factor": 1.0, "calls": []}

    def uniform(low, high):
        state["calls"].append((low, high))
        return state["factor"]

    monkeypatch.setattr(orchestrator, "datetime", _Clock)
    monkeypatch.setattr(orchestrator, "random", types.SimpleNamespace(uniform=uniform))
    return state


@pytest.fixture
def orch():
    instance = object.__new__(CrawlerOrchestrator)
    instance.db_url = "postgresql://unused"
    return instance


class _Cursor:
    """Answers the source row and the cadence read; records every statement."""

    def __init__(self, *, freq=3, org_type="ngo", failures=0, nochange=0, history=20.0,
                 inserted=0, open_jobs=True, error=None, cadence_row=...):
        self.source = ("active", freq, org_type, failures, nochange, "ok", 0)
        seconds = None if history is None else Decimal(str(history * DAY))
        self.cadence = (seconds, inserted, open_jobs) if cadence_row is ... else cadence_row
        self.error = error
        self.statements = []

    def execute(self, sql, params=None):
        compact = " ".join(sql.split())
        self.statements.append((compact, params))
        if self.error is not None and "crawl_logs" in compact:
            raise self.error

    def fetchone(self):
        sql = self.statements[-1][0]
        if sql.startswith("SELECT status, crawl_frequency_days"):
            return self.source
        if "crawl_logs" in sql:
            return self.cadence
        return None

    def sqls(self):
        return [sql for sql, _params in self.statements]

    def update(self):
        sql, params = self.statements[-1]
        assert sql.startswith("UPDATE sources SET")
        return params


def _finish(orch, cursor, *, outcome="success", status="ok", counts=None, refused=False,
            health=None):
    orch._update_source(
        cursor, "src-1", outcome=outcome, run_status=status, message="m",
        counts={"found": 5, "inserted": 1, "updated": 0} if counts is None else counts,
        health=health, refused=refused,
    )
    return (cursor.update()[5] - NOW) / timedelta(days=1)


# --- the rate --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "history, inserted, expected",
    [
        (20.0, 14, 1.0),  # one a day over the 14-day window
        (20.0, 28, 0.5),
        (20.0, 7, 2.0),
        (6.0, 3, 2.0),  # a shorter history is the window
        (3.0, 6, 0.5),  # exactly 3 days of history uses the rate
        (14.0, 14, 1.0),
    ],
)
def test_the_interval_is_the_time_expected_for_one_new_job(orch, history, inserted, expected):
    cursor = _Cursor(org_type="academic", history=history, inserted=inserted)
    assert _finish(orch, cursor) == pytest.approx(expected)


@pytest.mark.parametrize(
    "inserted, open_jobs, expected",
    [
        (0, True, 3.0),  # no new jobs: the maximum
        (0, False, 14.0),
        (1, True, 3.0),
        (2, False, 7.0),
        (1, False, 14.0),
        (500, True, 0.25),  # never under 6 hours
        (500, False, 0.25),
        (56, True, 0.25),
    ],
)
def test_the_interval_is_clamped_by_whether_the_source_has_open_jobs(
    orch, inserted, open_jobs, expected
):
    cursor = _Cursor(inserted=inserted, open_jobs=open_jobs)
    assert _finish(orch, cursor) == pytest.approx(expected)


def test_this_runs_updates_do_not_change_the_interval(orch):
    busy = {"found": 100, "inserted": 0, "updated": 90}
    assert _finish(orch, _Cursor(inserted=7), counts=busy) == pytest.approx(2.0)


# --- the org-type default --------------------------------------------------------------------


@pytest.mark.parametrize("history", [None, 0.0, 2.99])
@pytest.mark.parametrize(
    "org_type, open_jobs, expected",
    [
        ("un", True, 0.5),
        ("ngo", False, 1.0),
        ("academic", True, 3.0),
        ("academic", False, 7.0),
        ("private", True, 3.0),
        (None, True, 1.0),
    ],
)
def test_under_three_days_of_history_uses_the_clamped_org_type_default(
    orch, history, org_type, open_jobs, expected
):
    cursor = _Cursor(org_type=org_type, history=history, inserted=400, open_jobs=open_jobs)
    assert _finish(orch, cursor) == pytest.approx(expected)


@pytest.mark.parametrize("freq", [None, 0, -1, 3])
def test_an_unset_or_legacy_frequency_uses_the_rate(orch, freq):
    assert _finish(orch, _Cursor(freq=freq, inserted=7)) == pytest.approx(2.0)


# --- custom frequency ------------------------------------------------------------------------


@pytest.mark.parametrize("freq", [1, 2, 7, 30])
def test_a_custom_frequency_stays_the_interval_without_the_clamp(orch, freq):
    cursor = _Cursor(freq=freq, inserted=500, open_jobs=True)
    assert _finish(orch, cursor) == pytest.approx(freq)
    assert not any("crawl_logs" in sql for sql in cursor.sqls())


def test_a_custom_frequency_keeps_backoff_and_jitter(orch, jitter):
    jitter["factor"] = 1.15
    cursor = _Cursor(freq=1, failures=3)
    days = _finish(orch, cursor, outcome="fail", status="fail", counts={})
    assert days == pytest.approx(4.0 * 1.15)
    jitter["factor"] = 0.85
    assert _finish(orch, _Cursor(freq=30)) == pytest.approx(30 * 0.85)


# --- backoff, jitter and refusal -------------------------------------------------------------


@pytest.mark.parametrize(
    "failures_before, open_jobs, expected",
    [
        (0, True, 0.5),
        (1, True, 1.0),
        (2, True, 2.0),
        (3, True, 3.0),  # 4 days of backoff, held at the 3-day maximum
        (3, False, 4.0),
    ],
)
def test_failure_backoff_applies_inside_the_clamp(orch, failures_before, open_jobs, expected):
    cursor = _Cursor(org_type="academic", failures=failures_before, inserted=500,
                     open_jobs=open_jobs)
    days = _finish(orch, cursor, outcome="fail", status="fail", counts={})
    assert days == pytest.approx(expected)


@pytest.mark.parametrize(
    "factor, inserted, open_jobs, expected",
    [
        (1.15, 7, True, 2.0 * 1.15),
        (0.85, 7, True, 2.0 * 0.85),
        (0.85, 500, True, 0.25),
        (1.15, 0, True, 3.0),
        (1.15, 0, False, 14.0),
        (0.85, 0, True, 3.0 * 0.85),
    ],
)
def test_jitter_stays_inside_the_clamp(orch, jitter, factor, inserted, open_jobs, expected):
    jitter["factor"] = factor
    assert _finish(orch, _Cursor(inserted=inserted, open_jobs=open_jobs)) == pytest.approx(
        expected
    )
    assert jitter["calls"] == [(0.85, 1.15)]


def test_a_refusal_still_waits_a_day(orch):
    assert _finish(orch, _Cursor(inserted=500), refused=True) == pytest.approx(1.0)
    assert _finish(orch, _Cursor(inserted=7), refused=True) == pytest.approx(2.0)


# --- the removed rules -----------------------------------------------------------------------


def test_health_activity_and_no_change_no_longer_move_the_interval(orch):
    health = {"score": 10, "recommended_frequency_days": 0.25}
    busy = {"found": 100, "inserted": 50, "updated": 50}
    quiet = {"found": 5, "inserted": 0, "updated": 0}
    for counts in (busy, quiet):
        cursor = _Cursor(inserted=7, nochange=9)
        assert _finish(orch, cursor, counts=counts, health=health) == pytest.approx(2.0)
        cursor = _Cursor(freq=2, nochange=9)
        assert _finish(orch, cursor, counts=counts, health=health) == pytest.approx(2.0)


def test_consecutive_nochange_is_still_written(orch):
    quiet = _Cursor(nochange=4)
    _finish(orch, quiet, counts={"found": 5, "inserted": 0, "updated": 0})
    assert quiet.update()[3] == 5
    updated = _Cursor(nochange=4)
    _finish(orch, updated, counts={"found": 5, "inserted": 0, "updated": 1})
    assert updated.update()[3] == 0
    failed = _Cursor(nochange=4)
    _finish(orch, failed, outcome="fail", status="fail", counts={})
    assert failed.update()[3] == 0


def test_finishing_takeover_and_recovery_compute_no_health_score(monkeypatch):
    asked = []

    class _Scorer:
        def __init__(self, db_url):
            asked.append(db_url)

        def calculate_health_score(self, source_id, source_data=None):
            return {"score": 80.0, "recommended_frequency_days": 1.0}

    monkeypatch.setattr(source_health, "SourceHealthScorer", _Scorer)
    orch = object.__new__(CrawlerOrchestrator)
    orch.db_url = "postgresql://unused"
    orch.lock_lifetime = timedelta(minutes=25)
    orch._finish = lambda *args, **kwargs: False
    assert asyncio.run(orch.finish_run({"id": "src-1"}, "run-1", {"status": "ok"})) is False

    taken = []
    orch._take_over = lambda source_id, health: taken.append((source_id, health)) or True
    orch._read_lock = lambda source_id: (NOW, True, "run-0")
    answers = iter([(None, False, "locked"), ("run-2", True, None)])
    orch._acquire = lambda source_id, scheduled: next(answers)
    assert orch._begin("src-1", True) == ("run-2", True)
    answers = iter([(None, False, "locked"), ("run-3", True, None)])
    orch._acquire_enrich = lambda source_id: next(answers)
    assert orch._begin_enrich("src-1") == ("run-3", True, None)

    class _Rows:
        def __init__(self):
            self.rows = [[("src-1",)], []]

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            pass

        def fetchall(self):
            return self.rows.pop(0)

    rows = _Rows()
    orch._get_db_conn = lambda: types.SimpleNamespace(
        cursor=lambda: rows, rollback=lambda: None, close=lambda: None
    )
    assert orch._recover_once() == {"expired_locks": 1, "orphaned_runs": 0}
    assert taken == [("src-1", None)] * 3
    assert asked == []


# --- the read --------------------------------------------------------------------------------


def test_the_inputs_are_one_query_under_a_savepoint_after_the_source_lock(orch):
    cursor = _Cursor(inserted=7)
    _finish(orch, cursor)
    sqls = cursor.sqls()
    assert len(sqls) == 5
    assert sqls[0].startswith("SELECT status, crawl_frequency_days")
    assert sqls[1] == "SAVEPOINT run_cadence"
    assert sqls[3] == "RELEASE SAVEPOINT run_cadence"
    assert sqls[4].startswith("UPDATE sources SET")
    read, params = cursor.statements[2]
    assert "crawl_logs" in read and "status IN ('ok', 'warn')" in read
    assert "run_kind IS NULL OR" in read
    assert " ".join(open_jobs_sql("j").split()) in read
    assert "updated" not in read
    assert "src-1" in params.values() and BLANK_DESC_ENRICH_RUN_KIND in params.values()


@pytest.mark.parametrize(
    "broken",
    [
        {"error": RuntimeError("statement timeout")},
        {"cadence_row": None},
        {"cadence_row": ("active", 3, "ngo", 0, 0, "ok", 0)},
    ],
)
def test_a_failed_read_falls_back_to_the_default_held_at_three_days(orch, caplog, broken):
    with caplog.at_level(logging.WARNING, logger="orchestrator"):
        cursor = _Cursor(org_type="academic", **broken)
        assert _finish(orch, cursor) == pytest.approx(3.0)
        assert _finish(orch, _Cursor(org_type="un", **broken)) == pytest.approx(0.5)
    assert "ROLLBACK TO SAVEPOINT run_cadence" in cursor.sqls()
    assert "Could not read the cadence inputs" in caplog.text


def test_without_inputs_compute_next_run_uses_the_fallback(orch):
    run_at = orch.compute_next_run(None, "private", 0)
    assert run_at == NOW + timedelta(days=3)
    assert run_at.tzinfo is None


def test_a_run_that_is_not_counted_reads_no_cadence(orch):
    cursor = _Cursor()
    orch._update_source(cursor, "src-1", outcome="interrupted", run_status="interrupted",
                        message="m", counts={}, health=None)
    assert not any("crawl_logs" in sql for sql in cursor.sqls())
