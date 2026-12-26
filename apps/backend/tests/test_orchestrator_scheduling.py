"""T-1 safety net: the scheduler's interval math and crawl order (orchestrator.py).

Pins today's behaviour so the process split and scheduler work (S-2..S-5, C-6..C-8) can move
this code without changing what it decides. The clock and the jitter are pinned; nothing here
opens a connection. The paused-source retry is PR #614's and is not pinned here.
"""
from __future__ import annotations

import types
from datetime import datetime, timedelta, timezone

import pytest

import orchestrator
from orchestrator import (
    MAX_SOURCES_PER_RUN,
    SCHEDULER_INTERVAL_SECONDS,
    CrawlerOrchestrator,
    _failed_result,
    _interrupted_result,
    _row_id,
    crawl_time_settings,
    overdue_hours,
)

NOW = datetime(2026, 12, 26, 12, 0, 0)
NOW_UTC = NOW.replace(tzinfo=timezone.utc)


class _Clock(datetime):
    """The module's datetime with utcnow/now pinned; arithmetic stays the real class's."""

    hour_override = None

    @classmethod
    def utcnow(cls):
        return NOW if cls.hour_override is None else NOW.replace(hour=cls.hour_override)

    @classmethod
    def now(cls, tz=None):
        base = cls.utcnow()
        return base.replace(tzinfo=tz) if tz is not None else base


@pytest.fixture
def clock(monkeypatch):
    _Clock.hour_override = None
    monkeypatch.setattr(orchestrator, "datetime", _Clock)
    yield _Clock
    _Clock.hour_override = None


@pytest.fixture
def jitter(monkeypatch):
    """Jitter factor 1.0 unless a test sets another; records every call's bounds."""
    state = {"factor": 1.0, "calls": []}

    def uniform(low, high):
        state["calls"].append((low, high))
        return state["factor"]

    monkeypatch.setattr(orchestrator, "random", types.SimpleNamespace(uniform=uniform))
    return state


@pytest.fixture
def orch():
    instance = object.__new__(CrawlerOrchestrator)
    instance.db_url = "postgresql://unused"
    instance.health_score = lambda source_id: pytest.fail("health was looked up")
    return instance


def _days(orch, base, org_type, *, inserted=0, updated=0, failures=0, nochange=0, **kwargs):
    kwargs.setdefault("health", None)
    run_at = orch.compute_next_run(
        base, org_type, inserted, updated, failures, nochange, **kwargs
    )
    return (run_at - NOW) / timedelta(days=1)


# --- compute_next_run ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "base, org_type, changes, expected",
    [
        (None, "ngo", 0, 1.0),
        (None, "academic", 4, 7.0),  # 1 to 4 changes leave the base alone
        (None, "academic", 5, 6.5),
        (None, "academic", 10, 6.0),
        (None, "academic", 20, 5.0),
        (None, "private", 20, 3.0),
        (None, "ngo", 5, 0.5),  # the 5-change band floors at half a day
        (None, "ngo", 10, 0.5),  # so does the 10-change band
        (None, "ngo", 20, 0.25),  # the 20-change band floors at a quarter day
        (None, "un", 20, 0.25),
        (None, "un", 10, 0.5),  # never raised above the base by a floor
        (2, "un", 5, 1.5),  # an explicit frequency is the base
    ],
)
def test_activity_bands_shorten_from_the_base(orch, clock, jitter, base, org_type, changes,
                                              expected):
    assert _days(orch, base, org_type, inserted=changes) == pytest.approx(expected)


def test_inserted_and_updated_both_count_as_changes(orch, clock, jitter):
    assert _days(orch, None, "academic", inserted=3, updated=2) == pytest.approx(6.5)


@pytest.mark.parametrize(
    "base, nochange, expected",
    [
        (None, 2, 1.0),
        (None, 3, 2.0),  # +1 day from the third unchanged crawl
        (None, 4, 2.0),
        (None, 5, 4.0),  # +3 days from the fifth
        (10, 3, 11.0),
        (10, 5, 13.0),
        (14, 3, 14.0),  # +1 is capped at 14 days
        (20, 5, 21.0),  # +3 is capped at 21 days
        (30, 3, 14.0),  # the cap also shortens a longer explicit base
        (30, 5, 21.0),
    ],
)
def test_unchanged_crawls_lengthen_up_to_a_cap(orch, clock, jitter, base, nochange, expected):
    assert _days(orch, base, "ngo", nochange=nochange) == pytest.approx(expected)


def test_unchanged_streak_is_ignored_when_this_crawl_changed_something(orch, clock, jitter):
    assert _days(orch, None, "ngo", inserted=1, nochange=9) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "failures, expected",
    [(1, 0.5), (2, 1.0), (3, 2.0), (4, 4.0), (5, 4.0), (12, 4.0)],
)
def test_failure_backoff_doubles_from_twelve_hours_and_stops_at_four_days(
    orch, clock, jitter, failures, expected
):
    # 6h * 2**min(failures, 4): the 7-day ceiling in the code is never reached.
    assert _days(orch, None, "un", failures=failures) == pytest.approx(expected)


def test_failure_backoff_never_shortens_a_longer_base(orch, clock, jitter):
    assert _days(orch, None, "academic", failures=4) == pytest.approx(7.0)
    assert _days(orch, None, "ngo", inserted=20, failures=1) == pytest.approx(0.5)


@pytest.mark.parametrize(
    "score, base, expected",
    [(49.9, None, 2.0), (50, None, 1.0), (10, 14, 14.0), (10, 20, 14.0)],
)
def test_low_health_adds_a_day_capped_at_fourteen(orch, clock, jitter, score, base, expected):
    health = {"score": score, "recommended_frequency_days": 99}
    assert _days(orch, base, "ngo", health=health) == pytest.approx(expected)


def test_low_health_is_applied_after_failure_backoff(orch, clock, jitter):
    health = {"score": 10, "recommended_frequency_days": 99}
    assert _days(orch, None, "ngo", failures=3, health=health) == pytest.approx(3.0)


@pytest.mark.parametrize(
    "health",
    [
        {"score": 90, "recommended_frequency_days": "soon"},
        {"recommended_frequency_days": 0.25},  # no score: the lengthen step is skipped
        {"score": "high"},
    ],
)
def test_a_malformed_health_reading_is_ignored_not_raised(orch, clock, jitter, health):
    expected = 0.25 if health.get("recommended_frequency_days") == 0.25 else 1.0
    assert _days(orch, None, "ngo", health=health) == pytest.approx(expected)


def test_health_is_looked_up_only_with_a_source_id(orch, clock, jitter):
    asked = []

    def health_score(source_id):
        asked.append(source_id)
        return {"score": 90, "recommended_frequency_days": 0.5}

    orch.health_score = health_score
    assert _days(orch, None, "ngo", source_id="src-7") == pytest.approx(0.5)
    assert asked == ["src-7"]
    assert _days(orch, None, "ngo") == pytest.approx(1.0)
    assert asked == ["src-7"]
    # A reading passed in is used as is, without a lookup.
    assert _days(orch, None, "ngo", source_id="src-8", health={"score": 60}) == 1.0
    assert asked == ["src-7"]


def test_jitter_is_fifteen_percent_either_way_and_scales_the_whole_interval(orch, clock, jitter):
    jitter["factor"] = 1.15
    assert _days(orch, None, "academic", failures=1) == pytest.approx(7.0 * 1.15)
    jitter["factor"] = 0.85
    assert _days(orch, None, "un") == pytest.approx(0.5 * 0.85)
    assert jitter["calls"] == [(0.85, 1.15), (0.85, 1.15)]


def test_next_run_is_naive_utc(orch, clock, jitter):
    run_at = orch.compute_next_run(None, "ngo", 0, 0, 0, 0, health=None)
    assert run_at.tzinfo is None
    assert run_at == NOW + timedelta(days=1)


# --- _optimize_time_of_day -------------------------------------------------------------------


def _ranked(*priorities):
    return [{"id": f"s{index}", "priority": priority} for index, priority in
            enumerate(priorities)]


@pytest.mark.parametrize("hour", [0, 8, 17, 23])
def test_off_peak_keeps_the_priority_order(orch, clock, hour):
    clock.hour_override = hour
    sources = _ranked(2, 9, 5)
    assert orch._optimize_time_of_day(sources) is sources


@pytest.mark.parametrize("hour", [9, 12, 16])
def test_peak_hours_put_high_then_medium_then_low_priority(orch, clock, hour):
    clock.hour_override = hour
    sources = _ranked(2, 9, 5, 7, 4, 3, 6, 1)
    ordered = orch._optimize_time_of_day(sources)
    assert [s["priority"] for s in ordered] == [9, 7, 5, 4, 6, 2, 3, 1]
    # Within a band the incoming order is kept.
    assert [s["id"] for s in ordered] == ["s1", "s3", "s2", "s4", "s6", "s0", "s5", "s7"]


# --- small helpers and settings --------------------------------------------------------------


def test_row_id_reads_a_tuple_a_mapping_or_nothing():
    assert _row_id(("run-1", 0)) == "run-1"
    assert _row_id({"id": "run-2", "x": 1}) == "run-2"
    assert _row_id(None) is None


def test_failed_and_interrupted_results_have_empty_counts():
    assert _failed_result("boom") == {
        "status": "fail", "message": "boom",
        "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0}, "duration_ms": 0,
    }
    assert _interrupted_result("stop") == {
        "status": "interrupted", "message": "stop",
        "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0}, "duration_ms": 0,
    }


def test_crawl_time_settings_defaults_and_fractional_minutes(monkeypatch):
    monkeypatch.delenv("CRAWL_TIME_LIMIT_MINUTES", raising=False)
    monkeypatch.delenv("CRAWL_LOCK_TTL_MINUTES", raising=False)
    assert crawl_time_settings() == (timedelta(minutes=15), timedelta(minutes=25))
    monkeypatch.setenv("CRAWL_TIME_LIMIT_MINUTES", "2.5")
    monkeypatch.setenv("CRAWL_LOCK_TTL_MINUTES", " 9 ")
    assert crawl_time_settings() == (timedelta(minutes=2.5), timedelta(minutes=9))


def test_overdue_hours_uses_the_aware_utc_clock(clock):
    assert overdue_hours(NOW_UTC - timedelta(hours=30)) == pytest.approx(30)
    assert overdue_hours(NOW_UTC + timedelta(hours=6)) == pytest.approx(-6)


def test_scheduler_cadence_constants():
    assert SCHEDULER_INTERVAL_SECONDS == 300
    assert MAX_SOURCES_PER_RUN == 20
    assert orchestrator.REFUSAL_WAIT == timedelta(hours=24)
    assert orchestrator.EMPTY_FAILURE_STREAK == 3
