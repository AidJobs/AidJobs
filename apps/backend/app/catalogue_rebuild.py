"""Coalesced, throttled catalogue rebuild after crawl finish / restore.

One pass rebuilds title-facts, then loads the open catalogue once, then
rebuilds landings and the public search index from that list. Passes are
serialized so the three caches do not peak together.

Every pass reads from the database, and the database's free plan caps egress,
so passes are also throttled (W-57, 12 December 2026):

* a crawl that changed jobs (created, updated, returned or expired some) asks
  for a pass at most ``CHANGE_GAP_S`` (5 minutes) after the previous pass began;
* a crawl that only re-observed jobs asks for one at most ``IDLE_GAP_S`` (1 hour)
  after, which still catches ``last_seen_at`` and deadlines passing at midnight;
* the last request in any window is always served (trailing edge), so a change is
  never lost, only delayed by at most the gap.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Optional

from app import db_connect

logger = logging.getLogger(__name__)

DEBOUNCE_S = 2.5
# Minimum seconds between the starts of two passes (see module docstring).
CHANGE_GAP_S = 300.0
IDLE_GAP_S = 3600.0
# Startup waits this long for the first pass, then lets the service answer while the
# pass finishes in its thread. The first full read of descriptions takes about 85 s on
# the Lightsail host, so the pass always outlasts this; the old title-facts fill waited
# the same 30 s and a restart took about 32 s. A 75 s wait made a deploy 76 s (12 Dec).
STARTUP_PASS_TIMEOUT_S = 30.0

_lock = threading.Lock()
_timer_armed = False
_pass_running = False
_pending = False
# Bumped on every (re)arm; a timer that wakes with an older number was superseded.
_gen = 0
_due_at: Optional[float] = None
_pending_due: Optional[float] = None
_last_start: Optional[float] = None
# Passes that failed in a row; the retry wait doubles each time (capped).
_failures = 0
MAX_RETRY_FACTOR = 12  # 12 x 5 minutes = one hour
# Requests since the last pass began, logged with the pass so the first day's
# numbers show what asked for it (W-57 counters).
_requests = {"changed": 0, "idle": 0}


def pass_running() -> bool:
    """True while a coalesced catalogue pass holds the worker (startup or scheduled)."""
    with _lock:
        return _pass_running


@db_connect.uses_budget("catalogue")
def _rebuild_pass_keep_previous_on_error() -> Optional[bool]:
    """Run one ordered pass. Each cache keeps its previous snapshot on failure.

    Returns False when part of the pass failed (the caller asks for a retry after
    the change gap); None or True otherwise.
    """
    from app import landings, public_search_index, title_facts_cache
    from app.landings import load_open_landing_jobs

    started = time.monotonic()
    ok = True
    try:
        title_facts_cache.rebuild_sync()
    except Exception:
        ok = False
        logger.exception(
            "[catalogue_rebuild] title-facts rebuild failed; keeping previous map"
        )

    # Snapshot tombstones before the SELECT so a delete that races the load
    # is treated as in-flight and cannot be revived (same rule as rebuild_sync).
    generation = public_search_index.begin_rebuild_generation()
    with public_search_index._cv:
        tombstones_at_start = set(public_search_index._tombstones)

    try:
        jobs = load_open_landing_jobs()
    except Exception:
        logger.exception(
            "[catalogue_rebuild] catalogue load failed; keeping previous landings and index"
        )
        public_search_index._last_failed_at = time.monotonic()
        return False

    try:
        landings.rebuild_from_jobs(jobs)
    except Exception:
        ok = False
        logger.exception(
            "[catalogue_rebuild] landings rebuild failed; keeping previous catalog"
        )
    try:
        public_search_index.rebuild_from_jobs(
            jobs,
            tombstones_at_start=tombstones_at_start,
            generation=generation,
        )
        public_search_index._last_failed_at = None
    except Exception:
        ok = False
        # Same back-off the index's own rebuild uses: requests must not start
        # another full load straight after this one failed.
        public_search_index._last_failed_at = time.monotonic()
        logger.exception(
            "[catalogue_rebuild] search index rebuild failed; keeping previous index"
        )
    logger.info(
        "[catalogue_rebuild] pass done: %s open jobs loaded in %.1fs (ok=%s)",
        len(jobs),
        time.monotonic() - started,
        ok,
    )
    return ok


def _after_sleep(gen: int) -> Optional[tuple[float, int]]:
    """Run the pass if this timer is still the current one.

    Returns ``None`` when finished, or ``(delay, gen)`` for a follow-up timer when a
    request arrived during the pass (its delay honours the gap).
    """
    global _timer_armed, _pass_running, _pending, _gen, _due_at
    global _pending_due, _last_start
    with _lock:
        if gen != _gen:
            return None
        _timer_armed = False
        _due_at = None
        _pass_running = True
        _last_start = time.monotonic()
        _pending = False
        _pending_due = None
        requested = dict(_requests)
        _requests["changed"] = 0
        _requests["idle"] = 0
        started_at = _last_start
    logger.info(
        "[catalogue_rebuild] pass starting after %s change and %s no-change requests",
        requested["changed"],
        requested["idle"],
    )
    failed = False
    try:
        failed = _rebuild_pass_keep_previous_on_error() is False
    except Exception:
        failed = True
        logger.exception("[catalogue_rebuild] scheduled pass failed")
    with _lock:
        follow = _finish_pass_locked(failed, started_at)
    # Observe-only / idle passes skip the website hook: last_seen_at no longer
    # belongs in cached HTML, and a 5–60 min stampede would spend ISR writes.
    if not failed and requested["changed"] > 0:
        try:
            from app.catalogue_revalidate import notify_frontend_catalogue_revalidate

            notify_frontend_catalogue_revalidate()
        except Exception:
            logger.exception("[catalogue_rebuild] frontend revalidate hook failed")
    return follow


def _finish_pass_locked(failed: bool, started_at: Optional[float]) -> Optional[tuple[float, int]]:
    """Under ``_lock``: end a pass; return a follow-up ``(delay, gen)`` if one is due."""
    global _timer_armed, _pass_running, _pending, _gen, _due_at, _pending_due
    global _failures
    _pass_running = False
    if failed:
        # A failed pass is retried after the change gap, not left for the next
        # crawl (which may be an hour away). A pass that keeps failing (a bug, not a
        # blip) backs off: 5, 10, 20 minutes, up to an hour, so it cannot re-read
        # the catalogue every five minutes all day.
        _failures += 1
        wait = CHANGE_GAP_S * min(2 ** (_failures - 1), MAX_RETRY_FACTOR)
        _pending = True
        retry_at = (started_at or time.monotonic()) + wait
        _pending_due = retry_at if _pending_due is None else min(_pending_due, retry_at)
    else:
        _failures = 0
    if not _pending:
        return None
    _pending = False
    now = time.monotonic()
    due = _pending_due if _pending_due is not None else now
    _pending_due = None
    delay = max(0.0, due - now)
    _gen += 1
    _timer_armed = True
    _due_at = now + delay
    return delay, _gen


def run_startup_pass() -> Optional[bool]:
    """The one pass that fills every cache at startup (W-57).

    Replaces three separate fills that each loaded the catalogue. It counts as the
    latest pass, so a first no-change crawl waits; a crawl that finishes while it
    runs is queued behind it; a failed one is retried after the change gap.
    Returns ``None`` if a pass was already running, else the pass result.
    """
    global _pass_running, _last_start, _timer_armed, _pending, _pending_due
    global _gen, _due_at
    with _lock:
        if _pass_running:
            return None
        if _timer_armed:
            # A timer armed before startup must not run beside this pass: queue its
            # request behind the pass at the time it was due.
            _pending = True
            if _due_at is not None:
                due = _due_at
                _pending_due = due if _pending_due is None else min(_pending_due, due)
            _gen += 1  # the sleeping timer is now stale
            _timer_armed = False
            _due_at = None
        _pass_running = True
        _last_start = time.monotonic()
        started_at = _last_start
    # Hold landings + search-index rebuild slots for the pass, so a request that
    # arrives while it runs (after a timeout) does not start a second catalogue load.
    from app import landings, public_search_index

    with landings._lock:
        landings_slot = landings._claim_rebuild_locked()
    with public_search_index._cv:
        index_slot = public_search_index._claim_rebuild_locked()
    failed = True  # until the pass says otherwise (also covers a BaseException)
    result: Optional[bool] = False
    try:
        result = _rebuild_pass_keep_previous_on_error()
        failed = result is False
    except Exception:
        logger.exception("[catalogue_rebuild] startup pass failed")
    finally:
        with _lock:
            follow = _finish_pass_locked(failed, started_at)
        if landings_slot and landings._finish_rebuild_locked_state():
            landings._spawn_rebuild_task()
        if index_slot and public_search_index._finish_rebuild_locked_state():
            public_search_index._spawn_rebuild_task()
    if not failed:
        try:
            from app.catalogue_revalidate import notify_frontend_catalogue_revalidate

            notify_frontend_catalogue_revalidate()
        except Exception:
            logger.exception("[catalogue_rebuild] frontend revalidate hook failed")
    if follow is not None:
        _spawn(*follow)
    return result


async def ensure_startup_pass(timeout_s: float = STARTUP_PASS_TIMEOUT_S) -> None:
    """Fill title-facts, landings and the search index with one catalogue load.

    Waits for at most ``timeout_s`` so the service can answer health checks; on a
    timeout the pass keeps running in its thread and cold requests still rebuild
    on demand, as they did with the three separate fills.
    """
    try:
        await asyncio.wait_for(asyncio.to_thread(run_startup_pass), timeout=timeout_s)
    except asyncio.TimeoutError:
        logger.warning(
            "[catalogue_rebuild] startup pass still running after %ss; "
            "cold landings degrade with 503 until the pass fills the catalog",
            timeout_s,
        )
    except Exception:
        logger.exception("[catalogue_rebuild] startup pass failed")


def _spawn(delay: float, gen: int, loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
    async def _run(first_delay: float, first_gen: int) -> None:
        d, g = first_delay, first_gen
        while True:
            if d > 0:
                await asyncio.sleep(d)
            follow = await asyncio.to_thread(_after_sleep, g)
            if follow is None:
                return
            d, g = follow

    try:
        running = loop or asyncio.get_running_loop()
        running.create_task(_run(delay, gen))
        return
    except RuntimeError:
        pass

    def _thread_main() -> None:
        d, g = delay, gen
        while True:
            if d > 0:
                threading.Event().wait(d)
            follow = _after_sleep(g)
            if follow is None:
                return
            d, g = follow

    threading.Thread(
        target=_thread_main,
        name="catalogue-rebuild",
        daemon=True,
    ).start()


def schedule_catalogue_rebuild(
    succeeded: bool = True,
    loop: Optional[asyncio.AbstractEventLoop] = None,
    *,
    changed: bool = True,
) -> None:
    """Queue a coalesced, throttled rebuild. A failed finish does not rebuild.

    ``changed`` is False when the crawl only re-observed jobs; such a request is
    served at most once an hour. Unknown means changed.
    """
    if not succeeded:
        return

    global _timer_armed, _pending, _gen, _due_at, _pending_due
    now = time.monotonic()
    gap = CHANGE_GAP_S if changed else IDLE_GAP_S
    with _lock:
        _requests["changed" if changed else "idle"] += 1
        target = now + DEBOUNCE_S
        if _last_start is not None:
            target = max(target, _last_start + gap)
        if _pass_running:
            _pending = True
            _pending_due = target if _pending_due is None else min(_pending_due, target)
            return
        if _timer_armed and _due_at is not None and _due_at <= target:
            return
        _gen += 1
        gen = _gen
        _timer_armed = True
        _due_at = target
    logger.info(
        "[catalogue_rebuild] pass armed in %.0fs (changed=%s)", max(0.0, target - now), changed
    )
    _spawn(max(0.0, target - now), gen, loop=loop)


def reset_for_tests() -> None:
    global _timer_armed, _pass_running, _pending, _gen, _due_at
    global _pending_due, _last_start, _failures
    with _lock:
        _failures = 0
        _timer_armed = False
        _pass_running = False
        _pending = False
        _gen += 1
        _due_at = None
        _pending_due = None
        _last_start = None
        _requests["changed"] = 0
        _requests["idle"] = 0
