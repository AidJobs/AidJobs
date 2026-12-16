"""W-57: the catalogue rebuild must not re-download the catalogue needlessly.

Covers the throttle (5 minutes after a change, 1 hour after a re-observation only),
the no-op rule for finished crawls, incremental title-facts (the same answer as a
full rebuild while reading only changed jobs), and the retry back-off.
"""
from __future__ import annotations

import asyncio
import hashlib
import time
from typing import Any

import pytest

import orchestrator as orchestrator_module
from app import catalogue_rebuild as rebuild
from app import public_search_index as psi
from app import title_facts_cache as cache
from orchestrator import crawl_changed_catalogue


@pytest.fixture(autouse=True)
def _clean_state():
    def snapshot():
        with psi._cv:
            return psi._built, psi._rebuilding, psi._rebuild_pending, psi._last_failed_at

    saved = snapshot()
    rebuild.reset_for_tests()
    cache._reset_cache_for_tests()
    psi._last_failed_at = None
    yield
    rebuild.reset_for_tests()
    cache._reset_cache_for_tests()
    with psi._cv:
        psi._built, psi._rebuilding, psi._rebuild_pending, psi._last_failed_at = saved


# --- no-op finish rule -------------------------------------------------------


def test_crawl_with_only_observed_jobs_is_not_a_change():
    quiet = {
        "created_ids": [],
        "updated_ids": [],
        "returned_ids": [],
        "expired_ids": [],
        "unsuppressed_ids": [],
        "counts": {"observed": 8},
    }
    assert crawl_changed_catalogue(quiet) is False


@pytest.mark.parametrize(
    "key",
    ["created_ids", "updated_ids", "returned_ids", "expired_ids", "unsuppressed_ids"],
)
def test_any_created_updated_returned_or_expired_job_is_a_change(key):
    result = {
        "created_ids": [],
        "updated_ids": [],
        "returned_ids": [],
        "expired_ids": [],
        "unsuppressed_ids": [],
    }
    result[key] = ["j1"]
    assert crawl_changed_catalogue(result) is True


def test_unknown_result_counts_as_changed():
    assert crawl_changed_catalogue({}) is True
    assert crawl_changed_catalogue({"counts": {}}) is True
    assert crawl_changed_catalogue(None) is True  # type: ignore[arg-type]


def test_finish_run_passes_the_change_flag():
    import inspect

    source = inspect.getsource(orchestrator_module.CrawlerOrchestrator.finish_run)
    assert "crawl_changed_catalogue(result)" in source


# --- throttle ----------------------------------------------------------------


def _run_schedule(
    monkeypatch, steps, *, change_gap, idle_gap, debounce=0.0, wait=0.4, holder=None
):
    """Run ``steps`` (callables) on a loop; return the monotonic time of each pass."""
    passes: list[float] = []
    if holder is not None:
        holder["p"] = passes
    monkeypatch.setattr(rebuild, "DEBOUNCE_S", debounce)
    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", change_gap)
    monkeypatch.setattr(rebuild, "IDLE_GAP_S", idle_gap)
    monkeypatch.setattr(
        rebuild, "_rebuild_pass_keep_previous_on_error", lambda: passes.append(time.monotonic())
    )

    async def scenario() -> None:
        for step in steps:
            await step()
        await asyncio.sleep(wait)

    asyncio.run(scenario())
    return passes


async def _until(predicate, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return False


def test_burst_of_changes_runs_one_pass_then_waits_the_gap(monkeypatch):
    holder: dict[str, list[float]] = {}

    async def go():
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        assert await _until(lambda: len(holder["p"]) == 1)  # first pass has run
        for _ in range(5):
            rebuild.schedule_catalogue_rebuild(True, changed=True)

    passes = _run_schedule(monkeypatch, [go], change_gap=0.3, idle_gap=60, wait=0.8, holder=holder)
    # One immediate pass, then exactly one more, no sooner than the gap.
    assert len(passes) == 2
    assert passes[1] - passes[0] >= 0.28


def test_idle_request_waits_the_long_gap_after_a_pass(monkeypatch):
    holder: dict[str, list[float]] = {}

    async def go():
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        assert await _until(lambda: len(holder["p"]) == 1)
        rebuild.schedule_catalogue_rebuild(True, changed=False)

    passes = _run_schedule(monkeypatch, [go], change_gap=0.0, idle_gap=60, wait=0.3, holder=holder)
    assert len(passes) == 1  # the idle request is held for the hour, not run now


def test_change_arriving_after_an_idle_request_shortens_the_wait(monkeypatch):
    holder: dict[str, list[float]] = {}

    async def go():
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        assert await _until(lambda: len(holder["p"]) == 1)
        rebuild.schedule_catalogue_rebuild(True, changed=False)  # due in 60 s
        rebuild.schedule_catalogue_rebuild(True, changed=True)  # due in ~0.2 s

    passes = _run_schedule(monkeypatch, [go], change_gap=0.2, idle_gap=60, wait=0.8, holder=holder)
    assert len(passes) == 2


def test_failed_pass_is_retried_after_the_change_gap(monkeypatch):
    results = iter([False, True])
    seen: list[float] = []

    def flaky():
        seen.append(time.monotonic())
        return next(results)

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0)
    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", 0.2)
    monkeypatch.setattr(rebuild, "IDLE_GAP_S", 60)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", flaky)

    async def scenario():
        rebuild.schedule_catalogue_rebuild(True, changed=False)
        assert await _until(lambda: len(seen) == 2, timeout=3)
        await asyncio.sleep(0.4)

    asyncio.run(scenario())
    assert len(seen) == 2  # one retry, then success ends it
    assert seen[1] - seen[0] >= 0.18


def test_pass_that_raises_is_retried_too(monkeypatch):
    calls: list[float] = []

    def boom():
        calls.append(time.monotonic())
        if len(calls) == 1:
            raise RuntimeError("boom")

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0)
    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", 0.1)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", boom)

    async def scenario():
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        assert await _until(lambda: len(calls) == 2, timeout=3)

    asyncio.run(scenario())
    assert len(calls) == 2


def test_last_request_is_never_lost(monkeypatch):
    """A change during a running pass is served after the gap (trailing edge)."""
    import threading

    started = threading.Event()
    release = threading.Event()
    calls: list[str] = []

    def slow() -> None:
        calls.append("pass")
        started.set()
        release.wait(timeout=5)

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0)
    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", 0.1)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", slow)

    async def scenario() -> None:
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        assert await asyncio.to_thread(started.wait, 2)
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        release.set()
        for _ in range(60):
            if len(calls) == 2:
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)

    asyncio.run(scenario())
    assert calls == ["pass", "pass"]


def test_failed_finish_still_schedules_nothing(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(
        rebuild, "_rebuild_pass_keep_previous_on_error", lambda: calls.append("pass")
    )
    rebuild.schedule_catalogue_rebuild(False, changed=True)
    assert calls == []


def test_default_gaps_are_five_minutes_and_one_hour():
    assert rebuild.CHANGE_GAP_S == 300.0
    assert rebuild.IDLE_GAP_S == 3600.0


def test_startup_waits_30_seconds_like_the_old_facts_fill():
    # The first full description read takes about 85 s on the host; a longer wait
    # makes every deploy's downtime longer (76 s observed on 12 December 2026).
    assert rebuild.STARTUP_PASS_TIMEOUT_S == 30.0


# --- one startup pass --------------------------------------------------------


def _fake_caches(monkeypatch):
    """Replace the real loaders with counters; returns the event list."""
    from app import landings as landings_mod

    events: list[str] = []
    jobs = [{"id": "j1", "org_name": "Org", "title": "Driver", "facts": {}}]
    monkeypatch.setattr(cache, "rebuild_sync", lambda: events.append("facts") or 1)
    monkeypatch.setattr(
        landings_mod, "load_open_landing_jobs", lambda: events.append("load") or jobs
    )
    monkeypatch.setattr(
        landings_mod, "rebuild_from_jobs", lambda *_a, **_k: events.append("landings") or 1
    )
    monkeypatch.setattr(
        psi, "rebuild_from_jobs", lambda *_a, **_k: events.append("index") or 1
    )
    return events


def test_startup_fills_all_three_caches_with_one_catalogue_load(monkeypatch):
    events = _fake_caches(monkeypatch)
    assert rebuild.run_startup_pass() is True
    assert events == ["facts", "load", "landings", "index"]
    assert events.count("load") == 1  # was two (landings, then the index) before W-57


def test_startup_pass_counts_as_the_latest_pass(monkeypatch):
    """A no-change crawl right after startup must not cause a second full read."""
    calls: list[str] = []
    _fake_caches(monkeypatch)
    rebuild.run_startup_pass()
    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0)
    monkeypatch.setattr(rebuild, "IDLE_GAP_S", 60)
    monkeypatch.setattr(
        rebuild, "_rebuild_pass_keep_previous_on_error", lambda: calls.append("pass")
    )

    async def scenario():
        rebuild.schedule_catalogue_rebuild(True, changed=False)
        await asyncio.sleep(0.3)

    asyncio.run(scenario())
    assert calls == []


def test_failed_startup_pass_is_retried_after_the_change_gap(monkeypatch):
    seen: list[float] = []
    results = iter([False, True])

    def flaky():
        seen.append(time.monotonic())
        return next(results)

    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", 0.2)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", flaky)
    assert rebuild.run_startup_pass() is False

    assert _wait_for(lambda: len(seen) == 2)
    time.sleep(0.4)
    assert len(seen) == 2  # one retry, then done
    assert seen[1] - seen[0] >= 0.18


def test_crawl_finishing_during_the_startup_pass_is_queued(monkeypatch):
    import threading

    started = threading.Event()
    release = threading.Event()
    calls: list[str] = []

    def slow():
        calls.append("pass")
        if len(calls) == 1:
            started.set()
            release.wait(timeout=5)
        return True

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0)
    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", 0.1)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", slow)
    worker = threading.Thread(target=rebuild.run_startup_pass)
    worker.start()
    assert started.wait(2)
    rebuild.schedule_catalogue_rebuild(True, changed=True)  # arrives mid-pass
    assert calls == ["pass"]  # not run beside the startup pass
    release.set()
    worker.join(timeout=5)

    assert _wait_for(lambda: len(calls) == 2)  # served after it, not lost


def test_second_startup_pass_does_not_run_beside_the_first(monkeypatch):
    import threading

    started = threading.Event()
    release = threading.Event()

    def slow():
        started.set()
        release.wait(timeout=5)
        return True

    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", slow)
    worker = threading.Thread(target=rebuild.run_startup_pass)
    worker.start()
    assert started.wait(2)
    assert rebuild.run_startup_pass() is None
    release.set()
    worker.join(timeout=5)


def test_startup_pass_timeout_does_not_stop_the_service(monkeypatch):
    import threading

    release = threading.Event()
    monkeypatch.setattr(
        rebuild, "_rebuild_pass_keep_previous_on_error", lambda: release.wait(timeout=5) or True
    )

    async def scenario():
        began = time.monotonic()
        await rebuild.ensure_startup_pass(timeout_s=0.1)  # returns; no exception
        waited = time.monotonic() - began
        release.set()  # let the worker finish before the loop shuts down
        return waited

    assert asyncio.run(scenario()) < 2
    assert _wait_for(lambda: not rebuild._pass_running)


def test_repeated_failures_back_off(monkeypatch):
    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", 10.0)
    now = time.monotonic()
    waits = []
    for _ in range(7):
        with rebuild._lock:
            rebuild._pass_running = True
            follow = rebuild._finish_pass_locked(True, now)
            rebuild._timer_armed = False
            rebuild._pending_due = None
        waits.append(round(follow[0]))
    # 1x, 2x, 4x, 8x, then capped at 12x the gap; a success resets it.
    assert waits[:4] == [10, 20, 40, 80]
    assert waits[4] == waits[5] == waits[6] == 120
    with rebuild._lock:
        rebuild._pass_running = True
        assert rebuild._finish_pass_locked(False, now) is None
        rebuild._pass_running = True
        follow = rebuild._finish_pass_locked(True, now)
        rebuild._timer_armed = False
    assert round(follow[0]) == 10


def test_timer_armed_before_startup_does_not_run_beside_it(monkeypatch):
    import threading

    calls: list[str] = []
    started = threading.Event()
    release = threading.Event()

    def slow():
        calls.append("pass")
        if len(calls) == 1:
            started.set()
            release.wait(timeout=5)
        return True

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0.2)
    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", 0.1)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", slow)

    async def scenario():
        rebuild.schedule_catalogue_rebuild(True, changed=True)  # timer armed, due in 0.2 s
        worker = threading.Thread(target=rebuild.run_startup_pass)
        worker.start()
        assert await asyncio.to_thread(started.wait, 2)
        await asyncio.sleep(0.5)  # the armed timer would have fired by now
        assert calls == ["pass"]  # not beside the startup pass
        release.set()
        await asyncio.to_thread(worker.join, 5)
        assert await _until(lambda: len(calls) == 2, timeout=3)  # request not lost

    asyncio.run(scenario())


def test_startup_pass_holds_the_index_slot_and_releases_it(monkeypatch):
    seen: dict[str, Any] = {}

    def check():
        with psi._cv:
            seen["during"] = psi._rebuilding
        return True

    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", check)
    with psi._cv:
        psi._rebuilding = False
    rebuild.run_startup_pass()
    with psi._cv:
        after = psi._rebuilding
    assert seen["during"] is True  # a request now would not start a second load
    assert after is False


def test_failed_catalogue_load_sets_the_index_back_off(monkeypatch):
    from app import landings as landings_mod

    monkeypatch.setattr(cache, "rebuild_sync", lambda: 1)

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", boom)
    assert rebuild._rebuild_pass_keep_previous_on_error() is False
    assert psi._last_failed_at is not None  # get_live_index waits before retrying


def test_main_uses_one_startup_pass_not_three():
    import inspect

    import main as main_mod

    source = inspect.getsource(main_mod.lifespan)
    assert source.count("ensure_startup_pass") >= 2  # import and call
    assert "ensure_startup_rebuild" not in source
    assert "mark_startup_pass" not in source


def _wait_for(predicate, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


# --- incremental title-facts -------------------------------------------------


def _digest(row: dict[str, Any]) -> str:
    parts = [
        row.get("title") or "\x00",
        row.get("description") or "\x00",
        str(row.get("deadline") is not None).lower(),
        str(row.get("contract_type")) if row.get("contract_type") is not None else "\x00",
        str(row.get("is_remote")).lower() if row.get("is_remote") is not None else "\x00",
        row.get("advert_language") or "\x00",
        row.get("source_id") or "\x00",
        row.get("org_name") or "\x00",
    ]
    return hashlib.md5("\x1f".join(parts).encode()).hexdigest()


class FakeDb:
    """A tiny stand-in for the jobs table and the two queries the loader runs."""

    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows
        self.full_reads: list[str] = []  # ids read with their description
        self.digest_reads = 0

    def connect(self, **_kwargs):
        return FakeConn(self)


class FakeConn:
    def __init__(self, db: FakeDb):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def close(self):
        pass

    def cursor(self, name=None, cursor_factory=None):
        return FakeNamedCursor(self.db) if name else FakeSetupCursor(self.db)


class FakeSetupCursor:
    def __init__(self, db: FakeDb):
        self.db = db
        self._result: list[tuple] = []

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def execute(self, sql, params=None):
        if "AS digest" in sql:
            self.db.digest_reads += 1
            self._result = [(r["id"], _digest(r)) for r in self.db.rows]
        else:
            self._result = []

    def fetchall(self):
        return self._result


class FakeNamedCursor:
    itersize = 100

    def __init__(self, db: FakeDb):
        self.db = db
        self._rows: list[dict[str, Any]] = []

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def execute(self, sql, params):
        assert "AS digest" in sql
        ids = params[2] if len(params) > 2 else None
        if ids is not None:
            assert "ANY(%s::uuid[])" in sql
        picked = [r for r in self.db.rows if ids is None or r["id"] in ids]
        self.db.full_reads.extend(r["id"] for r in picked)
        self._rows = [
            {
                "id": r["id"],
                "title": r["title"],
                "deadline": r.get("deadline"),
                "description_for_facts": r.get("description"),
                "rolling_source": "",
                "contract_type": r.get("contract_type"),
                "is_remote": r.get("is_remote"),
                "advert_language": r.get("advert_language"),
                "source_id": r.get("source_id"),
                "org_name": r.get("org_name"),
                "digest": _digest(r),
            }
            for r in picked
        ]

    def fetchmany(self, n):
        out, self._rows = self._rows[:n], self._rows[n:]
        return out


def _jobs() -> list[dict[str, Any]]:
    return [
        {"id": "a", "title": "Education Officer, P-3", "description": "Teach children.",
         "org_name": "Org A", "source_id": "s1"},
        {"id": "b", "title": "Driver", "description": "Drive vehicles.",
         "org_name": "Org B", "source_id": "s2"},
        {"id": "c", "title": "Health Coordinator", "description": "Run clinics.",
         "org_name": "Org C", "source_id": "s3", "is_remote": True},
    ]


@pytest.fixture
def fake_db(monkeypatch):
    import psycopg2

    from app.db_config import db_config

    db = FakeDb(_jobs())
    monkeypatch.setattr(psycopg2, "connect", db.connect)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    return db


def _full_facts(db: FakeDb) -> dict[str, dict[str, Any]]:
    """What a from-scratch rebuild gives for the same rows."""
    cache._reset_cache_for_tests()
    cache.rebuild_sync()
    return {k: dict(v) for k, v in cache._cache.items()}


def test_first_rebuild_reads_everything_then_unchanged_jobs_are_not_reread(fake_db):
    assert cache.rebuild_sync() == 3
    assert sorted(fake_db.full_reads) == ["a", "b", "c"]
    fake_db.full_reads.clear()

    assert cache.rebuild_sync() == 3
    assert fake_db.full_reads == []  # nothing changed: only digests were read
    assert fake_db.digest_reads == 1


def test_only_changed_and_new_jobs_are_reread_and_removed_ones_dropped(fake_db):
    cache.rebuild_sync()
    fake_db.full_reads.clear()

    fake_db.rows[1]["description"] = "Drive vehicles and trucks in Nairobi."  # changed
    fake_db.rows.pop(2)  # c closed
    fake_db.rows.append(
        {"id": "d", "title": "Finance Manager", "description": "Budgets.",
         "org_name": "Org D", "source_id": "s4"}
    )  # new

    assert cache.rebuild_sync() == 3
    assert sorted(fake_db.full_reads) == ["b", "d"]
    assert cache.get_cached_facts("c") is None
    assert cache.get_cached_facts("d") is not None


def test_incremental_result_equals_a_full_rebuild(fake_db):
    cache.rebuild_sync()
    fake_db.rows[0]["title"] = "Senior Education Officer, P-4"
    fake_db.rows[2]["is_remote"] = False
    fake_db.rows.append(
        {"id": "e", "title": "Logistics Officer", "description": "Trucks.",
         "org_name": "Org E", "source_id": "s5"}
    )
    cache.rebuild_sync()
    incremental = {k: dict(v) for k, v in cache._cache.items()}
    assert incremental == _full_facts(fake_db)


def test_changing_a_flag_the_facts_use_triggers_a_reread(fake_db):
    cache.rebuild_sync()
    fake_db.full_reads.clear()
    fake_db.rows[0]["contract_type"] = "Fixed term"
    cache.rebuild_sync()
    assert fake_db.full_reads == ["a"]


def test_a_failed_incremental_rebuild_keeps_the_previous_map(fake_db, monkeypatch):
    import psycopg2

    cache.rebuild_sync()
    before = {k: dict(v) for k, v in cache._cache.items()}

    def down(**_kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(psycopg2, "connect", down)
    with pytest.raises(RuntimeError):
        cache.rebuild_sync()
    assert {k: dict(v) for k, v in cache._cache.items()} == before


def test_plan_incremental_splits_keep_and_fetch():
    keep, fetch = cache._plan_incremental(
        {"a": {}, "b": {}},
        {"a": "1", "b": "2"},
        {"a": "1", "b": "9", "c": "3"},
    )
    assert keep == ["a"]
    assert sorted(fetch) == ["b", "c"]


def test_digest_sql_covers_every_input_of_the_facts():
    sql = cache.FACTS_DIGEST_SQL
    for column in (
        "title", "description", "deadline", "contract_type",
        "is_remote", "advert_language", "source_id", "org_name",
    ):
        assert column in sql


# --- retry back-off ----------------------------------------------------------


def test_failed_index_load_is_not_retried_per_request(monkeypatch):
    attempts: list[str] = []

    def boom() -> int:
        attempts.append("load")
        raise RuntimeError("db slow")

    monkeypatch.setattr(psi, "rebuild_sync", boom)
    with psi._cv:
        psi._built = False
        psi._rebuilding = False
        psi._rebuild_pending = False

    psi._rebuild_once_keep_previous_on_error()
    assert attempts == ["load"]
    assert psi._last_failed_at is not None

    # Requests inside the back-off window start no new load.
    for _ in range(20):
        assert psi.get_live_index() is None
    assert attempts == ["load"]


def test_retry_resumes_after_the_back_off(monkeypatch):
    started: list[str] = []
    monkeypatch.setattr(psi, "_spawn_rebuild_task", lambda **_k: started.append("spawn"))
    with psi._cv:
        psi._built = False
        psi._rebuilding = False
        psi._rebuild_pending = False
    psi._last_failed_at = time.monotonic() - psi.RETRY_BACKOFF_S - 1
    assert psi.get_live_index() is None
    assert started == ["spawn"]
    with psi._cv:
        psi._rebuilding = False
