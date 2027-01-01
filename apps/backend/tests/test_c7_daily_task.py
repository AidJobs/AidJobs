"""C-7: the daily pass, the paused retry and the crawl-health mail in a task of their own.

The clock and every sleep are fake; nothing here reaches a database or the network.
"""
import asyncio
import logging
import threading
import time
import types
from datetime import date, datetime, timedelta, timezone

import pytest

import crawl_worker
import orchestrator
from app import db_connect
from orchestrator import CrawlerOrchestrator

URL = "postgresql://unused@127.0.0.1:5432/unused_test"
NOON = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
DAY = NOON.date()
_real_sleep = asyncio.sleep


class Clock:
    def __init__(self, start=NOON):
        self.start = start
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.start + timedelta(seconds=self.t)


class _Cursor:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.db.statements.append(" ".join(sql.split()))

    def fetchone(self):
        return (self.db.day(),)


class _Conn:
    def __init__(self, db):
        self.db = db

    def cursor(self, *args, **kwargs):
        return _Cursor(self.db)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class Shelf:
    """Due shelf jobs, the probes made and the failures to inject."""

    def __init__(self, count=0, label="hard_404"):
        self.rows = [{"id": f"j{n:03d}", "apply_url": f"u{n:03d}"} for n in range(count)]
        self.label = label
        self.probed = []
        self.done = set()
        self.lists = 0
        self.list_error = None
        self.apply_error = None
        self.on_probe = None
        self.on_list = None

    def list_due(self, cur, limit, exclude_ids):
        self.lists += 1
        if self.on_list:
            self.on_list(self.lists)
        if self.list_error:
            raise self.list_error
        skip = set(exclude_ids) | self.done
        return [r for r in self.rows if r["id"] not in skip][:limit]

    def probe(self, url):
        self.probed.append(url)
        if self.on_probe:
            self.on_probe(url)
        return self.label(url) if callable(self.label) else self.label

    def apply(self, cur, ids):
        if self.apply_error:
            raise self.apply_error
        self.done.update(ids)
        return list(ids)


@pytest.fixture
def world(monkeypatch):
    for name in ("SimpleCrawler", "SimpleRSSCrawler", "SimpleAPICrawler"):
        monkeypatch.setattr(orchestrator, name, lambda db_url: None)
    monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    clock = Clock()
    monkeypatch.setattr(orchestrator, "time", types.SimpleNamespace(
        monotonic=lambda: clock.t, time=lambda: clock.now().timestamp(),
        sleep=time.sleep, perf_counter=time.perf_counter))
    monkeypatch.setattr(orchestrator, "_utc_now", clock.now, raising=False)
    shelf = Shelf()
    db = types.SimpleNamespace(statements=[], day=lambda: clock.now().date())
    w = types.SimpleNamespace(clock=clock, shelf=shelf, db=db, events=[], batches=[],
                              left=0, pass_error=None, batch_seconds=0, dropped=0,
                              expired=0, mail_errors=0, paused_errors=0, mails=[],
                              signals=[], on_batch=None)

    def daily_pass(cur):
        w.batches.append(clock.now())
        w.events.append(("pass", clock.t))
        clock.t += w.batch_seconds
        if w.on_batch:
            w.on_batch(len(w.batches))
        if w.pass_error:
            raise w.pass_error
        left = w.left(len(w.batches)) if callable(w.left) else w.left
        ids = [f"d{len(w.batches)}-{n}" for n in range(w.expired)]
        return {"expired": len(ids), "expired_ids": ids, "descriptions_dropped": w.dropped,
                "left": left}

    monkeypatch.setattr(orchestrator, "daily_pass", daily_pass)
    monkeypatch.setattr(orchestrator, "d7_columns_ready", lambda cur: True)
    monkeypatch.setattr(orchestrator, "day_counts", lambda cur: {
        "expired_today": 7, "unread_suppressed_today": 0, "unread_suppressed_open": 0})
    monkeypatch.setattr(orchestrator, "suppress_unread_sources", lambda cur: [])
    monkeypatch.setattr(orchestrator, "list_shelf_due", shelf.list_due)
    monkeypatch.setattr(orchestrator, "probe_apply_url", shelf.probe)
    monkeypatch.setattr(orchestrator, "expire_shelf_gone", shelf.apply)
    monkeypatch.setattr(orchestrator, "extend_shelf_kept", shelf.apply)

    orch = CrawlerOrchestrator(URL)
    orch._get_db_conn = lambda retries=3, timeout=10: _Conn(db)
    orch._notify_daily_deleted = lambda ids: w.signals.append(("deleted", list(ids)))
    orch._schedule_catalogue_after_daily_pass = lambda o: w.signals.append(("catalogue", o))

    async def paused():
        w.events.append(("paused", clock.t))
        if w.paused_errors:
            w.paused_errors -= 1
            raise RuntimeError("paused retry down")

    async def mail():
        w.events.append(("mail", clock.t))
        if w.mail_errors:
            w.mail_errors -= 1
            raise RuntimeError("mail down")
        w.mails.append(dict(orch._last_d7_mail))
        return {"delivery": "sent"}

    orch.paused_retry_once = paused
    orch.crawl_health_once = mail
    w.orch = orch
    return w


def _names(w):
    return [name for name, _t in w.events]


def _times(w, name):
    return [t for n, t in w.events if n == name]


def _run(w, seconds, on_sleep=None):
    """Run daily_loop on the fake clock until `seconds` have passed."""
    orch, clock = w.orch, w.clock

    async def sleep(delay):
        clock.sleeps.append(delay)
        assert len(clock.sleeps) < 5000, "the daily task spins"
        clock.t += delay
        if on_sleep:
            on_sleep(len(clock.sleeps))
        if clock.t >= seconds:
            orch.running = False
        await _real_sleep(0)

    orch._daily_sleep = sleep
    orch.running = True
    asyncio.run(asyncio.wait_for(orch.daily_loop(), 10))


def _lease(orch, held=True):
    orch._lease_task = object()
    orch._lease_ok = asyncio.Event()
    if held:
        _grant(orch)
    else:
        orch._lease_state = orchestrator.LEASE_OTHER


def _grant(orch):
    orch._lease_state = orchestrator.LEASE_HELD
    orch._lease_valid_until = orchestrator.time.monotonic() + 10 ** 7
    orch._lease_ok.set()


def _revoke(orch):
    orch._lease_state = orchestrator.LEASE_OTHER
    orch._lease_valid_until = None
    orch._lease_ok.clear()


async def _until(check, seconds=3.0):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "condition not reached"
        await _real_sleep(0.002)


def _idle_others(orch):
    async def idle():
        while orch.running:
            await _real_sleep(0.005)

    orch.recovery_loop = idle
    orch.scheduler_loop = idle

    async def lease():
        _grant(orch)
        await idle()

    orch.lease_loop = lease
    orch._lease_release_once = lambda: True


# --- a. a task of its own ---------------------------------------------------------------------


def test_start_runs_the_daily_task_in_the_crawler_budget_and_stop_cancels_it(world, monkeypatch):
    monkeypatch.delenv("AIDJOBS_DISABLE_SCHEDULER", raising=False)
    orch = world.orch
    _idle_others(orch)
    budgets = []

    async def daily():
        budgets.append(db_connect.current_budget())
        return {"left": 0}

    orch.daily_pass_once = daily

    async def scenario():
        await orch.start()
        task = orch._daily_task
        await _until(lambda: "mail" in _names(world))
        assert not task.done()
        await asyncio.wait_for(orch.stop(), 2)
        await asyncio.wait({task}, timeout=2)
        return task

    task = asyncio.run(scenario())
    assert budgets == ["crawler"]
    assert task.cancelled()
    assert orchestrator.SHUTDOWN_DEADLINE_SECONDS == 20


def test_the_scheduler_loop_keeps_only_the_enrich_autopilot(world, monkeypatch):
    orch = world.orch
    seen = []

    async def due(wait=True):
        seen.append("due")
        return {"queued": 0}

    async def enrich():
        seen.append("enrich")

    async def sleep(seconds):
        world.clock.t += seconds
        if seen.count("due") >= 3:
            orch.running = False

    orch.run_due_sources_once = due
    orch.enrich_blank_due_once = enrich
    monkeypatch.setattr(orchestrator.asyncio, "sleep", sleep)
    orch.running = True
    asyncio.run(orch.scheduler_loop())
    assert world.events == []
    assert seen == ["due", "enrich"] * 3
    assert orchestrator.PERIODIC_TASKS_INTERVAL_SECONDS == 300


@pytest.mark.parametrize("how", ["ended", "failed", "cancelled"])
def test_the_crawl_program_treats_a_dead_daily_task_like_the_others(world, how):
    orch = world.orch

    async def scenario():
        async def body():
            if how == "failed":
                raise RuntimeError("boom")
            if how == "cancelled":
                await asyncio.Event().wait()

        orch._daily_task = asyncio.ensure_future(body())
        worker = crawl_worker.CrawlWorker(URL, orch=orch, handle_signals=False)
        assert worker._dead_task() is None
        if how == "cancelled":
            orch._daily_task.cancel()
        await asyncio.gather(orch._daily_task, return_exceptions=True)
        return worker._dead_task()

    dead = asyncio.run(scenario())
    assert dead and "daily" in dead and how in dead


# --- the lease --------------------------------------------------------------------------------


def test_nothing_runs_without_the_lease(world):
    orch = world.orch

    async def scenario():
        _lease(orch, held=False)
        orch.running = True
        task = asyncio.ensure_future(orch.daily_loop())
        await _real_sleep(0.03)
        assert world.events == []
        _grant(orch)
        await _until(lambda: "mail" in _names(world))
        orch.running = False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())
    assert _names(world) == ["pass", "paused", "mail"]


def test_a_lapsed_lease_holds_the_daily_task(world):
    orch = world.orch

    async def scenario():
        _lease(orch)
        orch._lease_valid_until = world.clock.t  # the gate is open but the lease ran out
        orch.running = True
        task = asyncio.ensure_future(orch.daily_loop())
        await _real_sleep(0.03)
        assert world.events == []
        orch.running = False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


def test_losing_the_lease_between_batches_stops_further_batches(world):
    orch = world.orch
    world.left = 1
    world.expired = 1

    async def sleep(delay):
        world.clock.t += delay
        _revoke(orch)

    async def scenario():
        _lease(orch)
        orch._daily_sleep = sleep
        orch.running = True
        task = asyncio.ensure_future(orch.daily_loop())
        await _until(lambda: world.batches)
        await _real_sleep(0.03)
        assert _names(world) == ["pass"]
        world.left = 0
        orch._daily_sleep = lambda delay: _real_sleep(3600)
        _grant(orch)
        await _until(lambda: "mail" in _names(world))
        orch.running = False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())
    assert _names(world) == ["pass", "pass", "paused", "mail"]


def test_the_lease_is_checked_again_before_the_paused_retry_and_the_mail(world):
    orch = world.orch

    async def daily():
        world.events.append(("pass", 0))
        _revoke(orch)
        return {"left": 0}

    async def paused():
        world.events.append(("paused", 0))
        _revoke(orch)

    orch.daily_pass_once = daily
    orch.paused_retry_once = paused

    async def scenario():
        _lease(orch)
        orch.running = True
        task = asyncio.ensure_future(orch.daily_loop())
        await _until(lambda: world.events)
        await _real_sleep(0.03)
        assert _names(world) == ["pass"]
        _grant(orch)
        await _until(lambda: "paused" in _names(world))
        await _real_sleep(0.03)
        assert _names(world) == ["pass", "paused"]
        _grant(orch)
        await _until(lambda: "mail" in _names(world))
        orch.running = False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(scenario())


def test_losing_the_lease_stops_the_probes(world):
    orch, shelf = world.orch, world.shelf
    shelf.rows = Shelf(10).rows
    _lease(orch)
    shelf.on_probe = lambda url: _revoke(orch) if len(shelf.probed) == 3 else None
    result = orch._daily_pass_apply_shelf(d7_ready=True, day=DAY)
    assert len(shelf.probed) == 3
    assert result["shelf_left"] is True
    assert not result.get("shelf_error")


# --- b. when the pass runs and how batches follow ----------------------------------------------


def test_the_pass_runs_at_startup_and_shortly_after_each_utc_midnight(world):
    _run(world, 2 * 86400)
    midnight = datetime(2026, 12, 31, tzinfo=timezone.utc)
    offset = timedelta(seconds=orchestrator.DAILY_TASK_OFFSET_SECONDS)
    assert timedelta(0) < offset <= timedelta(minutes=5)
    assert world.batches == [NOON, midnight + offset, midnight + timedelta(days=1) + offset]
    assert _names(world) == ["pass", "paused", "mail"] * 3


def test_a_database_day_that_has_not_rolled_over_is_tried_again_soon(world):
    clock = world.clock
    world.db.day = lambda: (clock.now() - timedelta(minutes=3)).date()
    _run(world, 13 * 3600)
    assert len(world.batches) == 2
    second = world.batches[1]
    assert datetime(2026, 12, 31, 0, 3, tzinfo=timezone.utc) <= second
    assert second <= datetime(2026, 12, 31, 0, 10, tzinfo=timezone.utc)
    assert _names(world) == ["pass", "paused", "mail"] * 2
    assert _times(world, "mail")[1] >= _times(world, "pass")[1]


def test_a_database_day_ahead_of_utc_still_runs_once_a_day(world):
    clock = world.clock
    world.db.day = lambda: (clock.now() + timedelta(hours=5, minutes=30)).date()
    _run(world, 2 * 86400)
    assert len(world.batches) == 3
    assert _names(world) == ["pass", "paused", "mail"] * 3


def test_batches_continue_while_rows_remain(world):
    world.expired = 1
    world.left = lambda n: 2 if n < 3 else 0
    _run(world, 3600)
    pause = orchestrator.DAILY_BATCH_PAUSE_SECONDS
    assert 0 < pause <= 30
    assert _times(world, "pass") == [0, pause, 2 * pause]
    assert _names(world) == ["pass", "pass", "pass", "paused", "mail"]


def test_batches_continue_while_shelf_probes_remain(world):
    world.shelf.rows = Shelf(250).rows
    _run(world, 3600)
    assert len(world.shelf.probed) == 250
    assert len(set(world.shelf.probed)) == 250
    assert _names(world) == ["pass", "pass", "pass", "paused", "mail"]


@pytest.mark.parametrize("failure", ["pass", "list", "apply", "probe"])
def test_errors_back_off_exponentially_up_to_a_cap(world, failure, caplog):
    shelf = world.shelf
    shelf.rows = Shelf(5000).rows
    if failure == "pass":
        world.pass_error = RuntimeError("down")
    elif failure == "list":
        shelf.list_error = RuntimeError("down")
    elif failure == "apply":
        shelf.apply_error = RuntimeError("down")
    else:
        def boom(url):
            raise RuntimeError("down")
        shelf.on_probe = boom
    caplog.set_level(logging.ERROR, logger="orchestrator")
    _run(world, 6 * 3600)
    times = _times(world, "pass")
    gaps = [b - a for a, b in zip(times, times[1:])]
    base = orchestrator.DAILY_ERROR_BACKOFF_SECONDS
    cap = orchestrator.DAILY_ERROR_BACKOFF_MAX_SECONDS
    assert gaps[:3] == [base, 2 * base, 4 * base]
    assert max(gaps) == cap and gaps[-1] == cap
    assert len(times) < 6 * 3600 / cap + 10
    if failure in ("pass", "probe"):
        assert "Daily pass error" in caplog.text


def test_a_success_after_errors_resets_the_backoff(world):
    world.expired = 1
    world.left = 1

    def on_batch(n):
        world.pass_error = RuntimeError("down") if n in (1, 2, 4) else None

    world.on_batch = on_batch
    _run(world, 400)
    times = _times(world, "pass")
    gaps = [b - a for a, b in zip(times, times[1:])]
    base = orchestrator.DAILY_ERROR_BACKOFF_SECONDS
    assert gaps[:4] == [base, 2 * base, orchestrator.DAILY_BATCH_PAUSE_SECONDS, base]


def test_rows_that_stay_held_do_not_spin(world):
    world.left = 1
    _run(world, 6 * 3600)
    times = _times(world, "pass")
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert gaps[0] == orchestrator.DAILY_BATCH_PAUSE_SECONDS
    assert max(gaps) == orchestrator.DAILY_ERROR_BACKOFF_MAX_SECONDS
    assert len(times) < 60


# --- c. probes once a day; unexpected shelf failures -------------------------------------------


def test_a_job_is_probed_once_a_day_even_after_the_day_is_stamped(world):
    orch, shelf = world.orch, world.shelf
    shelf.rows = Shelf(5).rows
    shelf.label = "inconclusive"
    asyncio.run(orch.daily_pass_once())
    assert orch._daily_pass_day == DAY
    orch._daily_pass_day = None
    asyncio.run(orch.daily_pass_once())
    assert len(shelf.probed) == 5
    world.clock.t += 86400
    asyncio.run(orch.daily_pass_once())
    assert len(shelf.probed) == 10


def test_jobs_probed_before_an_unexpected_failure_stay_excluded(world):
    orch, shelf = world.orch, world.shelf
    shelf.rows = Shelf(60).rows
    shelf.label = "inconclusive"

    def boom(url):
        if url == "u030":
            raise RuntimeError("boom")

    shelf.on_probe = boom
    first = asyncio.run(orch.daily_pass_once())
    assert first["shelf_left"] is True and first["shelf_error"] is True
    assert orch._daily_pass_day is None
    asyncio.run(orch.daily_pass_once())
    assert len(shelf.probed) == 60 and len(set(shelf.probed)) == 60


@pytest.mark.parametrize("role", ["all", "crawler"])
def test_an_unexpected_shelf_failure_still_hands_over_what_expired(world, monkeypatch, role):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", role)
    orch, shelf = world.orch, world.shelf
    world.expired = 1
    world.dropped = 2
    shelf.rows = Shelf(60).rows
    orch._write_signal = lambda **signal: world.signals.append(("signal", signal))

    def boom(url):
        if url == "u030":
            raise RuntimeError("boom")

    shelf.on_probe = boom
    outcome = asyncio.run(orch.daily_pass_once())
    page = [f"j{n:03d}" for n in range(orchestrator.SHELF_PROBE_LIMIT)]
    assert outcome["shelf_expired_ids"] == page
    assert outcome["expired_ids"] == ["d1-0", *page]
    assert outcome["shelf_error"] is True and outcome["shelf_left"] is True
    if role == "crawler":
        sent = [s["expired_ids"] for kind, s in world.signals if kind == "signal"]
        assert sent == [["d1-0"], page]
    else:
        assert ("deleted", page) in world.signals
        assert world.signals[-1][0] == "catalogue"


def test_a_shelf_step_that_raises_outright_still_hands_over_description_drops(
    world, monkeypatch
):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch = world.orch
    world.dropped = 3
    orch._write_signal = lambda **signal: world.signals.append(("signal", signal))

    def broken(**kwargs):
        raise RuntimeError("boom")

    orch._daily_pass_apply_shelf = broken
    outcome = asyncio.run(orch.daily_pass_once())
    assert outcome["shelf_error"] is True and outcome["shelf_left"] is True
    assert [kind for kind, _s in world.signals] == ["signal"]
    assert orch._daily_pass_day is None


def test_a_list_failure_after_some_probes_leaves_the_day_open(world):
    orch, shelf = world.orch, world.shelf
    shelf.rows = Shelf(60).rows

    def fail_second(n):
        if n == 2:
            raise RuntimeError("down")

    shelf.on_list = fail_second
    outcome = asyncio.run(orch.daily_pass_once())
    assert outcome["shelf_expired"] == orchestrator.SHELF_PROBE_LIMIT
    assert outcome["shelf_error"] is True and outcome["shelf_left"] is True
    assert orch._daily_pass_day is None


# --- d. paused retry and mail -------------------------------------------------------------------


def test_an_unfinished_pass_is_reported_after_sixty_minutes_and_keeps_draining(world):
    world.expired = 1
    world.batch_seconds = 100
    world.left = lambda n: 1 if n < 50 else 0
    _run(world, 3 * 3600)
    assert orchestrator.DAILY_MAIL_DEADLINE_SECONDS == 3600
    [mail_at] = _times(world, "mail")
    [paused_at] = _times(world, "paused")
    assert 3600 <= paused_at <= mail_at <= 3600 + 100 + orchestrator.DAILY_BATCH_PAUSE_SECONDS
    passes = _times(world, "pass")
    assert len(passes) == 50
    assert passes[-1] > mail_at
    names = _names(world)
    assert names.index("paused") + 1 == names.index("mail")


def test_a_pass_that_keeps_failing_still_mails_at_sixty_minutes(world):
    world.pass_error = RuntimeError("down")
    _run(world, 2 * 3600)
    assert _times(world, "mail") == [3600]
    assert _times(world, "pass")[-1] > 3600


def test_a_failed_mail_attempt_is_retried_with_backoff(world, caplog):
    world.mail_errors = 3
    caplog.set_level(logging.ERROR, logger="orchestrator")
    _run(world, 3600)
    times = _times(world, "mail")
    base = orchestrator.DAILY_ERROR_BACKOFF_SECONDS
    assert times == [0, base, 3 * base, 7 * base]
    assert len(world.mails) == 1
    assert _names(world).count("paused") == 1
    assert "Crawl-health error" in caplog.text


def test_a_mail_retry_does_not_stop_the_draining(world):
    world.expired = 1
    world.batch_seconds = 100
    world.left = lambda n: 1 if n < 45 else 0
    world.mail_errors = 2
    _run(world, 3 * 3600)
    assert len(world.batches) == 45
    assert len(_times(world, "mail")) == 3 and len(world.mails) == 1


def test_a_recorded_mail_failure_is_not_retried(world):
    calls = []

    async def mail():
        calls.append(1)
        return {"delivery": "failed"}

    world.orch.crawl_health_once = mail
    _run(world, 3600)
    assert calls == [1]


def test_a_paused_retry_error_does_not_kill_the_task(world, caplog):
    world.paused_errors = 1
    caplog.set_level(logging.ERROR, logger="orchestrator")
    _run(world, 3600)
    assert _names(world) == ["pass", "paused", "mail", "paused"]
    assert "Paused-retry error" in caplog.text


def test_a_swallowed_paused_retry_error_is_retried(world):
    orch = world.orch
    del orch.paused_retry_once
    calls = []

    def once():
        calls.append(world.clock.t)
        if len(calls) == 1:
            raise RuntimeError("down")

    orch._paused_retry_once = once
    _run(world, 3600)
    assert calls == [0, orchestrator.DAILY_ERROR_BACKOFF_SECONDS]


def test_the_mail_shows_the_days_shelf_totals_across_batches(world):
    shelf = world.shelf
    shelf.rows = Shelf(250).rows
    labels = ["hard_404", "ok", "inconclusive"]
    shelf.label = lambda url: labels[int(url[1:]) % 3]
    _run(world, 3600)
    [mail] = world.mails
    assert mail["shelf_expired"] == 84
    assert mail["shelf_extended"] == 83
    assert mail["shelf_inconclusive"] == 83
    assert mail["expired_today"] == 7


def test_shelf_totals_start_again_on_the_next_day(world):
    shelf = world.shelf
    shelf.rows = Shelf(4).rows
    shelf.label = "inconclusive"
    _run(world, 13 * 3600)
    assert [m["shelf_inconclusive"] for m in world.mails] == [4, 4]


def test_a_day_without_a_successful_batch_does_not_mail_yesterdays_totals(world):
    world.shelf.rows = Shelf(4).rows
    world.on_batch = lambda n: setattr(world, "pass_error", RuntimeError("x") if n > 1 else None)
    _run(world, 14 * 3600)
    assert len(world.mails) == 2
    assert world.mails[0]["shelf_expired"] == 4
    assert world.mails[1] == {}


def test_an_unfinished_pass_crossing_midnight_mails_before_midnight(world):
    world.clock.start = datetime(2026, 12, 30, 23, 50, tzinfo=timezone.utc)
    world.expired = 1
    world.batch_seconds = 60
    world.left = lambda n: 1 if world.batches[-1].date() == DAY else 0
    _run(world, 3600)
    first, second = _times(world, "mail")
    assert 300 <= first < 600
    assert second >= 660
    assert _names(world)[-3:] == ["pass", "paused", "mail"]
    last = world.batches[-1]
    assert last == datetime(2026, 12, 31, tzinfo=timezone.utc) + timedelta(
        seconds=orchestrator.DAILY_TASK_OFFSET_SECONDS)


# --- e. log line and shutdown -------------------------------------------------------------------


def test_the_daily_pass_log_line_is_unchanged(world, caplog):
    caplog.set_level(logging.INFO, logger="orchestrator")
    _run(world, 60)
    lines = [r.getMessage() for r in caplog.records if "Daily pass for" in r.getMessage()]
    assert lines == [
        f"[orchestrator] Daily pass for {date(2026, 12, 30)}: 0 expired by deadline, "
        "0 shelf-life, 0 unread-suppressed, 0 descriptions dropped, 0 left for the next round"
    ]


def test_stop_ends_a_probe_batch_promptly(world, monkeypatch):
    monkeypatch.delenv("AIDJOBS_DISABLE_SCHEDULER", raising=False)
    orch, shelf = world.orch, world.shelf
    _idle_others(orch)
    shelf.rows = Shelf(20).rows
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    apply_shelf = orch._daily_pass_apply_shelf

    def tracked(**kwargs):
        try:
            return apply_shelf(**kwargs)
        finally:
            finished.set()

    def block(url):
        entered.set()
        release.wait(5)

    orch._daily_pass_apply_shelf = tracked
    shelf.on_probe = block

    async def scenario():
        await orch.start()
        await _until(entered.is_set)
        stopping = asyncio.ensure_future(orch.stop())
        await _until(orch._daily_stop.is_set)
        release.set()
        await asyncio.wait_for(stopping, 2)
        task = orch._daily_task
        await asyncio.wait({task}, timeout=2)
        await _until(finished.is_set)
        return task

    task = asyncio.run(scenario())
    assert task.cancelled()
    assert len(shelf.probed) == 1
    assert "mail" not in _names(world)


# --- review follow-ups --------------------------------------------------------------------------


def _real_mail(world, monkeypatch, today=None):
    """The real crawl-health path with a fake claim and no sources; returns claims and bodies."""
    from app import crawl_health as ch

    claims, bodies = [], []
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    monkeypatch.setattr(ch, "utc_today", today or (lambda: world.clock.now().date()))
    monkeypatch.setattr(ch, "claim_utc_day", lambda cur, day: claims.append(day) or True)
    monkeypatch.setattr(ch, "finish_claim", lambda cur, day, **kw: None)
    monkeypatch.setattr(ch, "load_source_health_rows", lambda cur: [])
    monkeypatch.setattr("contracts.duplicate_metrics.load_duplicate_mail_lines", lambda cur: [])
    monkeypatch.setattr(ch, "send_resend", lambda **kw: bodies.append(kw["text"]) or 200)
    del world.orch.crawl_health_once
    return claims, bodies


def test_a_probe_batch_ends_at_the_mail_deadline(world):
    shelf = world.shelf
    shelf.rows = Shelf(100).rows

    def slow(url):
        world.clock.t += 60

    shelf.on_probe = slow
    _run(world, 3 * 3600)
    assert _times(world, "mail") == [3600]
    assert world.mails[0]["shelf_expired"] == 60
    assert len(shelf.probed) == 100 and len(shelf.done) == 100


def test_a_day_started_just_before_midnight_mails_after_its_first_batch(world):
    world.clock.start = datetime(2026, 12, 30, 23, 57, tzinfo=timezone.utc)
    world.expired = 1
    world.left = 1
    _run(world, 100)
    assert _names(world)[:3] == ["pass", "paused", "mail"]


def test_the_daily_mail_claims_only_its_own_day(world, monkeypatch):
    tomorrow = DAY + timedelta(days=1)
    claims, bodies = _real_mail(world, monkeypatch, today=lambda: tomorrow)
    _run(world, 600)
    assert claims == [] and bodies == []


def test_run_crawl_health_once_refuses_another_day(world, monkeypatch):
    from app import crawl_health as ch

    claims, _bodies = _real_mail(world, monkeypatch)
    conn = _Conn(world.db)
    assert ch.run_crawl_health_once(conn, expected_day=DAY - timedelta(days=1)) is None
    assert claims == []
    assert ch.run_crawl_health_once(conn, expected_day=DAY)["delivery"] == "sent"
    assert ch.run_crawl_health_once(conn)["delivery"] == "sent"
    assert claims == [DAY, DAY]


def test_the_days_shelf_totals_reach_the_mail_body(world, monkeypatch):
    shelf = world.shelf
    shelf.rows = Shelf(250).rows
    labels = ["hard_404", "ok", "inconclusive"]
    shelf.label = lambda url: labels[int(url[1:]) % 3]
    claims, bodies = _real_mail(world, monkeypatch)
    _run(world, 3600)
    assert claims == [DAY]
    assert "Shelf-life re-check: expired 84, extended 83, inconclusive 83" in bodies[0]


def test_stop_hands_over_committed_shelf_expiries(world, monkeypatch):
    monkeypatch.delenv("AIDJOBS_DISABLE_SCHEDULER", raising=False)
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch, shelf = world.orch, world.shelf
    _idle_others(orch)
    orch._signal_table_state = lambda: True
    sent = []
    orch._write_signal = lambda **signal: sent.append(signal["expired_ids"])
    shelf.rows = Shelf(60).rows
    entered = threading.Event()

    def block(url):
        if url == "u030":
            entered.set()
            orch._daily_stop.wait(5)

    shelf.on_probe = block

    async def scenario():
        await orch.start()
        await _until(entered.is_set)
        await asyncio.wait_for(orch.stop(), 3)
        return list(sent)

    assert asyncio.run(scenario()) == [[f"j{n:03d}" for n in range(25)]]
    assert orch._daily_batch_task.done()


def test_stop_still_keeps_its_deadline_when_a_probe_hangs(world, monkeypatch):
    monkeypatch.delenv("AIDJOBS_DISABLE_SCHEDULER", raising=False)
    monkeypatch.setattr(orchestrator, "SHUTDOWN_DEADLINE_SECONDS", 0.05)
    orch, shelf = world.orch, world.shelf
    _idle_others(orch)
    shelf.rows = Shelf(5).rows
    entered, release = threading.Event(), threading.Event()

    def hang(url):
        entered.set()
        release.wait(5)

    shelf.on_probe = hang

    async def scenario():
        await orch.start()
        await _until(entered.is_set)
        await asyncio.wait_for(orch.stop(), 2)
        release.set()
        await _until(orch._daily_batch_task.done)

    asyncio.run(scenario())


def test_a_later_batch_does_not_take_over_the_next_database_day(world):
    clock = world.clock
    # The database day moves on at 13:00 UTC, while the day's pass is still draining.
    world.db.day = lambda: (clock.now() + timedelta(hours=11)).date()
    world.expired = 1
    world.batch_seconds = 600
    world.left = lambda n: 1 if clock.t < 4000 else 0
    _run(world, 13 * 3600)
    during = [b for b in world.batches if b.date() == DAY]
    assert all(b < datetime(2026, 12, 30, 13, 0, tzinfo=timezone.utc) for b in during)
    assert world.batches[-1] == datetime(2026, 12, 31, 0, 1, tzinfo=timezone.utc)
    assert _names(world).count("mail") == 2
    assert _names(world)[-3:] == ["pass", "paused", "mail"]


def test_an_unexpected_error_keeps_the_days_deadline_and_totals(world):
    orch, shelf = world.orch, world.shelf
    shelf.rows = Shelf(250).rows
    world.expired = 1
    world.left = 1
    world.batch_seconds = 300
    batch = orch._daily_batch
    calls = []

    async def flaky(state):
        await batch(state)
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("unexpected")

    orch._daily_batch = flaky
    _run(world, 2 * 3600)
    [mail_at] = _times(world, "mail")
    assert 3600 <= mail_at <= 3900
    assert world.mails[0]["shelf_expired"] == 250


def test_an_early_wake_from_the_overnight_sleep_waits_for_the_next_day(world):
    orch, clock = world.orch, world.clock
    early = []

    async def sleep(delay):
        if early and len(early) == 1:
            early.append(delay)
        elif delay > 3600 and not early:
            early.append(delay)
            delay -= 7200
        clock.t += delay
        if clock.t >= 13 * 3600:
            orch.running = False
        await _real_sleep(0)

    orch._daily_sleep = sleep
    orch.running = True
    asyncio.run(asyncio.wait_for(orch.daily_loop(), 10))
    assert early[1] == 7200
    assert world.batches == [NOON, datetime(2026, 12, 31, 0, 1, tzinfo=timezone.utc)]
    assert _names(world) == ["pass", "paused", "mail"] * 2


def test_the_weekly_retry_sql_skips_lasting_pause_and_keeps_auto_pause():
    from pathlib import Path

    source = Path(orchestrator.__file__).read_text(encoding="utf-8")
    retry = source[source.index("def _paused_retry_once"):]
    retry = retry[:retry.index("async def paused_retry_once")]
    assert "AND lasting_pause IS NOT TRUE" in retry
    assert "WHERE status = 'paused'" in retry
