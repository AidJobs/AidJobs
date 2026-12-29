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

Unchanged passes (R-1). Each pass fingerprints what it loaded (app.catalogue_fingerprint). If
the fingerprint equals the one this process last swapped in, and nothing replaced or trimmed
the landings and index since, the pass keeps them: no swap. The revalidate hook is called only
when the fingerprint differs from the one the website last answered 2xx for (saved across
restarts), so neither an unchanged pass nor an unchanged startup pass calls it.

The one addition (R-4): a catalogue that left the notified fingerprint and came back sends the
targets still pending, and a failed pass that owed this check hands it to its retry. A failed
hook arms no retry.

Change-only passes (R-3). Once jobs.content_digest exists, a pass reads and re-derives only
the changed and removed jobs (app.catalogue_incremental); while that migration is held, the
pass is the full one described above.

Catalogue signals (S-3). Role all runs every step in its one process, as before, and never
touches the catalogue_signals table. Once crawling and the website are split, the crawl program
(role crawler) never runs a pass: after each crawl finish or daily pass it writes one signal row
(write_catalogue_signal), and the website (role web) claims the rows (catalogue_signal_loop) and
runs, for each, what a crawl finish runs in role all: drop the expired ids from the search index,
ask for a pass (whose success calls the revalidate hook) and send the search-engine notices.
"""
from __future__ import annotations

import asyncio
import logging
import os
import socket
import threading
import time
import uuid
from datetime import datetime
from typing import Iterable, NamedTuple, Optional

from app import catalogue_fingerprint, db_connect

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
# The revalidate check a failed pass handed to its retry: None, "changed" or "startup".
_retry_check: Optional[str] = None
_crawler_refusal_logged = False

# An unchanged catalogue is still swapped once its last swap is this old, so the last_seen_at
# values the fingerprint leaves out are never staler than this.
REFRESH_UNCHANGED_AFTER_S = 6 * 3600.0


class _Swapped(NamedTuple):
    fingerprint: str
    at: float
    index_version: int
    catalog: object


_fp_lock = threading.Lock()
# What this process last swapped in; None until a pass swapped both landings and the index.
_swapped: Optional[_Swapped] = None
# The latest pass's fingerprint; None when unknown (the hook is then called as before R-1).
_pass_fingerprint: Optional[str] = None
# The fingerprint the website last answered 2xx for; read from the saved file once.
_notified_fingerprint: Optional[str] = None
_notified_loaded = False
# Swaps to a catalogue other than the notified one, counted so a 2xx settles only those
# made before its hook was called.
_departures = 0
_settled_departures = 0

SIGNAL_ORIGINS = ("crawl", "enrich", "daily_pass")
SIGNAL_POLL_S = 30.0
SIGNAL_BATCH = 100
# While the table is missing (the S-2 migration not applied), look again this often.
SIGNAL_NO_TABLE_POLL_S = 300.0
SIGNAL_RETRY_MAX_S = 300.0
SIGNAL_ERROR_EVERY_S = 3600.0
SIGNAL_KEEP_DAYS = 7
SIGNAL_PRUNE_EVERY_S = 3600.0

# A source or run deleted meanwhile is stored as NULL, so its ids still reach the website.
_SIGNAL_INSERT_SQL = """
    INSERT INTO catalogue_signals (origin, source_id, run_id, changed, expired_ids, updated_ids)
    VALUES (%(origin)s,
            (SELECT id FROM sources WHERE id = %(source_id)s::uuid),
            (SELECT id FROM crawl_logs WHERE id = %(run_id)s::uuid),
            %(changed)s, %(expired_ids)s::uuid[], %(updated_ids)s::uuid[])
    RETURNING id::text
"""
# SKIP LOCKED: a signal is applied by one website process only (see catalogue_signal_loop).
_SIGNAL_CLAIM_SQL = """
    WITH picked AS (
        SELECT id FROM catalogue_signals
        WHERE consumed_at IS NULL
        ORDER BY created_at, id
        LIMIT %(limit)s
        FOR UPDATE SKIP LOCKED
    )
    UPDATE catalogue_signals s
    SET consumed_at = now(), consumed_by = %(consumer)s
    FROM picked
    WHERE s.id = picked.id
    RETURNING s.id::text, s.created_at, s.origin, s.changed,
              s.expired_ids::text[], s.updated_ids::text[]
"""
_SIGNAL_PRUNE_SQL = """
    DELETE FROM catalogue_signals
    WHERE consumed_at < now() - make_interval(days => %(days)s)
"""
_SIGNAL_TIMEOUTS_SQL = "SET LOCAL statement_timeout = '15s'; SET LOCAL lock_timeout = '5s'"


class CatalogueSignal(NamedTuple):
    id: str
    created_at: datetime
    origin: str
    changed: bool
    expired_ids: list
    updated_ids: list


def _refused_in_crawler_role(what: str) -> bool:
    """True (and one ERROR per process) when the crawl program asks for a catalogue pass."""
    global _crawler_refusal_logged
    if db_connect.process_role() != db_connect.ROLE_CRAWLER:
        return False
    if not _crawler_refusal_logged:
        _crawler_refusal_logged = True
        logger.error(
            "[catalogue_rebuild] %s refused: the crawler role never runs the catalogue pass;"
            " its changes reach the website as catalogue signals", what,
        )
    return True


def pass_running() -> bool:
    """True while a coalesced catalogue pass holds the worker (startup or scheduled)."""
    with _lock:
        return _pass_running


@db_connect.uses_budget("catalogue")
def _rebuild_pass_keep_previous_on_error() -> Optional[bool]:
    """Run one ordered pass. Each cache keeps its previous snapshot on failure.

    Title facts are always refreshed; landings and the index are not swapped when the
    loaded catalogue has the fingerprint of the one they were built from.

    Returns False when part of the pass failed (the caller asks for a retry after
    the change gap); None or True otherwise.
    """
    from app import catalogue_incremental, landings, public_search_index, title_facts_cache
    from app.landings import load_open_landing_jobs

    started = time.monotonic()
    ok = True
    change = catalogue_incremental.prepare()
    if change is not None:
        generation = public_search_index.begin_rebuild_generation()
        with public_search_index._cv:
            tombstones_at_start = set(public_search_index._tombstones)
        try:
            if not change.load():
                change = None
        except Exception:
            logger.exception(
                "[catalogue_rebuild] change-only load failed; running a full pass"
            )
            catalogue_incremental.failed()
            change = None

    if change is not None:
        jobs = change.jobs
    else:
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

    fingerprint = _fingerprint_or_none(jobs)
    if fingerprint is not None and _unchanged_since_swap(fingerprint):
        if change is not None:
            change.kept()
        _set_pass_fingerprint(fingerprint)
        logger.info(
            "[catalogue_rebuild] pass done: catalogue unchanged (fingerprint %s), landings and"
            " search index kept; %s open jobs loaded in %.1fs (ok=%s)",
            catalogue_fingerprint.short(fingerprint),
            len(jobs),
            time.monotonic() - started,
            ok,
        )
        return ok

    from app import catalogue_targets

    catalogue_targets.note_memory_before_swap()
    derived = change.build() if change is not None else None
    built_catalog = None
    index_ok = True
    try:
        if derived is not None:
            landings.publish_catalog(derived.catalog)
        else:
            landings.rebuild_from_jobs(jobs)
        with landings._lock:
            built_catalog = landings._catalog
    except Exception:
        ok = False
        logger.exception(
            "[catalogue_rebuild] landings rebuild failed; keeping previous catalog"
        )
    try:
        if derived is not None:
            public_search_index.publish_index(
                derived.index,
                {str(j.get("id") or "") for j in jobs if j.get("id")},
                tombstones_at_start=tombstones_at_start,
                generation=generation,
            )
        else:
            public_search_index.rebuild_from_jobs(
                jobs,
                tombstones_at_start=tombstones_at_start,
                generation=generation,
            )
        public_search_index._last_failed_at = None
    except Exception:
        ok = index_ok = False
        # Same back-off the index's own rebuild uses: requests must not start
        # another full load straight after this one failed.
        public_search_index._last_failed_at = time.monotonic()
        logger.exception(
            "[catalogue_rebuild] search index rebuild failed; keeping previous index"
        )
    _record_swap(fingerprint if index_ok else None, built_catalog, generation)
    if change is not None:
        change.swapped(generation)
    _set_pass_fingerprint(fingerprint)
    catalogue_targets.observe_memory(after_pass_swap=True)
    _note_departure(fingerprint)
    logger.info(
        "[catalogue_rebuild] pass done: %s open jobs loaded in %.1fs (ok=%s, fingerprint %s)",
        len(jobs),
        time.monotonic() - started,
        ok,
        catalogue_fingerprint.short(fingerprint),
    )
    return ok


def _note_departure(fingerprint: Optional[str]) -> None:
    """Count a swap that put another catalogue than the notified one in memory."""
    global _departures
    if fingerprint is None or fingerprint != _notified():
        with _fp_lock:
            _departures += 1


def _departures_seen() -> tuple[int, bool]:
    """(departures so far, whether any is unsettled). Read before the pass releases the worker."""
    with _fp_lock:
        return _departures, _departures != _settled_departures


def _settle_departures(seen: int) -> None:
    global _settled_departures
    with _fp_lock:
        _settled_departures = max(_settled_departures, seen)


def _fingerprint_or_none(jobs: list) -> Optional[str]:
    try:
        return catalogue_fingerprint.catalogue_fingerprint(jobs)
    except Exception:
        logger.exception("[catalogue_rebuild] catalogue fingerprint failed; treating as changed")
        return None


def _set_pass_fingerprint(fingerprint: Optional[str]) -> None:
    global _pass_fingerprint
    with _fp_lock:
        _pass_fingerprint = fingerprint


def _take_pass_fingerprint() -> Optional[str]:
    """The fingerprint the pass just loaded; read before the pass lets the next one start."""
    with _fp_lock:
        return _pass_fingerprint


def _unchanged_since_swap(fingerprint: str) -> bool:
    """True when the landings and index in memory are the ones built from this fingerprint.

    False after a drop_ids or any rebuild outside this pass replaced either one (the website
    may have cached pages from that memory, so the hook is then called again), and once the
    last swap is REFRESH_UNCHANGED_AFTER_S old.
    """
    from app import landings, public_search_index

    global _notified_fingerprint, _notified_loaded
    with _fp_lock:
        swapped = _swapped
    if swapped is None or swapped.fingerprint != fingerprint:
        return False
    with public_search_index._cv:
        index_same = (
            public_search_index._built
            and public_search_index._index_version == swapped.index_version
        )
    with landings._lock:
        catalog_same = landings._catalog is swapped.catalog
    if not (index_same and catalog_same):
        with _fp_lock:
            _notified_fingerprint = None
            _notified_loaded = True
        logger.info(
            "[catalogue_rebuild] landings or search index changed outside the pass since the"
            " last swap; swapping and calling the revalidate hook"
        )
        return False
    age = time.monotonic() - swapped.at
    if age >= REFRESH_UNCHANGED_AFTER_S:
        logger.info(
            "[catalogue_rebuild] catalogue unchanged (fingerprint %s) but last swapped %.1fh ago;"
            " swapping to refresh last-seen dates",
            catalogue_fingerprint.short(fingerprint),
            age / 3600,
        )
        return False
    return True


def _record_swap(fingerprint: Optional[str], catalog: object, generation: int) -> None:
    """Remember what this pass put in memory, or forget it when either swap did not happen."""
    from app import public_search_index

    global _swapped
    recorded: Optional[_Swapped] = None
    if fingerprint is not None and catalog is not None:
        with public_search_index._cv:
            published = public_search_index._published_generation == generation
            index_version = public_search_index._index_version
        if published:
            recorded = _Swapped(fingerprint, time.monotonic(), index_version, catalog)
    with _fp_lock:
        _swapped = recorded


def _notified() -> Optional[str]:
    global _notified_fingerprint, _notified_loaded
    with _fp_lock:
        if _notified_loaded:
            return _notified_fingerprint
    try:
        saved = catalogue_fingerprint.load_notified()
    except Exception:
        logger.exception("[catalogue_rebuild] reading the saved website fingerprint failed")
        saved = None
    with _fp_lock:
        if not _notified_loaded:
            _notified_loaded = True
            _notified_fingerprint = saved
        return _notified_fingerprint


def _notify_frontend_if_changed(
    fingerprint: Optional[str],
    *,
    startup: bool,
    departures: Optional[tuple[int, bool]] = None,
) -> None:
    """Call the revalidate hook unless the website already has this catalogue.

    ``fingerprint`` is None when the pass could not compute one: the hook is called.
    The hook names the landings, home and sitemaps changed since the website last answered
    (app.catalogue_targets), or asks for a full refresh.

    Outside startup, the notified fingerprint still calls the hook when the catalogue left it
    since the last 2xx and targets are pending: the website may have cached the other state.
    """
    global _notified_fingerprint
    from app import catalogue_targets

    seen, departed = departures if departures is not None else _departures_seen()
    if fingerprint is not None and fingerprint == _notified():
        if not startup and departed and catalogue_targets.has_pending():
            logger.info(
                "[catalogue_rebuild] catalogue is back at the notified %s with targets pending",
                catalogue_fingerprint.short(fingerprint),
            )
        else:
            if startup:
                catalogue_targets.adopt_memory()
            _settle_departures(seen)
            logger.info(
                "[catalogue_rebuild] revalidate hook skipped%s: the website already has"
                " catalogue %s",
                " on the startup pass" if startup else "",
                catalogue_fingerprint.short(fingerprint),
            )
            return
    try:
        from app.catalogue_revalidate import notify_frontend_catalogue_revalidate

        targets = catalogue_targets.targets_for_hook()
        answered = notify_frontend_catalogue_revalidate(targets=targets.payload)
    except Exception:
        logger.exception("[catalogue_rebuild] frontend revalidate hook failed")
        return
    if answered is True:
        catalogue_targets.acknowledge(targets)
        _settle_departures(seen)
    if answered is True and fingerprint is not None:
        with _fp_lock:
            _notified_fingerprint = fingerprint
        catalogue_fingerprint.save_notified(fingerprint)


def _after_sleep(gen: int) -> Optional[tuple[float, int]]:
    """Run the pass if this timer is still the current one.

    Returns ``None`` when finished, or ``(delay, gen)`` for a follow-up timer when a
    request arrived during the pass (its delay honours the gap).
    """
    global _timer_armed, _pass_running, _pending, _gen, _due_at
    global _pending_due, _last_start, _retry_check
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
        carried, _retry_check = _retry_check, None
        started_at = _last_start
    logger.info(
        "[catalogue_rebuild] pass starting after %s change and %s no-change requests",
        requested["changed"],
        requested["idle"],
    )
    _set_pass_fingerprint(None)
    failed = False
    try:
        failed = _rebuild_pass_keep_previous_on_error() is False
    except Exception:
        failed = True
        logger.exception("[catalogue_rebuild] scheduled pass failed")
    fingerprint = _take_pass_fingerprint()
    departures = _departures_seen()
    # Observe-only / idle passes skip the website hook: last_seen_at no longer
    # belongs in cached HTML, and a 5–60 min stampede would spend ISR writes.
    check = carried or ("changed" if requested["changed"] > 0 else None)
    with _lock:
        if failed:
            _retry_check = check  # the retry has no requests of its own
        follow = _finish_pass_locked(failed, started_at)
    if not failed and check is not None:
        # A failed startup that already swapped in another catalogue is checked as a change.
        startup = check == "startup" and not departures[1]
        _notify_frontend_if_changed(fingerprint, startup=startup, departures=departures)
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
    Returns ``None`` if a pass was already running (or this is the crawler role), else the
    pass result.
    """
    global _pass_running, _last_start, _timer_armed, _pending, _pending_due
    global _gen, _due_at, _retry_check
    if _refused_in_crawler_role("startup pass"):
        return None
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
    _set_pass_fingerprint(None)
    failed = True  # until the pass says otherwise (also covers a BaseException)
    result: Optional[bool] = False
    try:
        result = _rebuild_pass_keep_previous_on_error()
        failed = result is False
    except Exception:
        logger.exception("[catalogue_rebuild] startup pass failed")
    finally:
        fingerprint = _take_pass_fingerprint()
        departures = _departures_seen()
        with _lock:
            if failed:
                _retry_check = "startup"
            follow = _finish_pass_locked(failed, started_at)
        if landings_slot and landings._finish_rebuild_locked_state():
            landings._spawn_rebuild_task()
        if index_slot and public_search_index._finish_rebuild_locked_state():
            public_search_index._spawn_rebuild_task()
    if not failed:
        _notify_frontend_if_changed(fingerprint, startup=True, departures=departures)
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
    if not succeeded or _refused_in_crawler_role("catalogue pass request"):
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


def _uuid_list(values: Iterable, kind: str) -> list[str]:
    """The ids as canonical UUID text, each once, in order; blanks skipped, a bad one dropped
    with a warning (one bad id must not lose the whole signal)."""
    ids: dict[str, None] = {}
    bad = 0
    for value in values or ():
        if not value:
            continue
        try:
            ids[str(uuid.UUID(str(value)))] = None
        except (ValueError, TypeError, AttributeError):
            bad += 1
    if bad:
        logger.warning("[catalogue_rebuild] %d %s id(s) dropped from a signal: not a UUID",
                       bad, kind)
    return list(ids)


def write_catalogue_signal(
    cur,
    *,
    origin: str,
    changed: bool,
    expired_ids: Iterable = (),
    updated_ids: Iterable = (),
    source_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> Optional[str]:
    """Insert one catalogue_signals row in the caller's transaction (the caller commits);
    return its id. The crawler role's whole hand-over after a crawl finish or daily pass:
    any id means the catalogue changed, as in crawl_changed_catalogue() and the table's CHECK."""
    if origin not in SIGNAL_ORIGINS:
        raise ValueError(f"unknown catalogue signal origin {origin!r}")
    expired = _uuid_list(expired_ids, "expired")
    updated = _uuid_list(updated_ids, "updated")
    cur.execute(_SIGNAL_INSERT_SQL, {
        "origin": origin,
        "source_id": str(source_id) if source_id else None,
        "run_id": str(run_id) if run_id else None,
        "changed": bool(changed or expired or updated),
        "expired_ids": expired,
        "updated_ids": updated,
    })
    row = cur.fetchone()
    return row[0] if row else None


def claim_catalogue_signals(cur, consumer: str, limit: int = SIGNAL_BATCH) -> list:
    """Mark up to `limit` unconsumed rows consumed by `consumer` in the caller's transaction and
    return them oldest first. Rows another transaction holds are skipped, never waited for."""
    cur.execute(_SIGNAL_CLAIM_SQL, {"consumer": consumer, "limit": int(limit)})
    signals = [
        CatalogueSignal(row[0], row[1], row[2], bool(row[3]), list(row[4] or ()),
                        list(row[5] or ()))
        for row in cur.fetchall()
    ]
    signals.sort(key=lambda s: (s.created_at, s.id))
    return signals


def prune_catalogue_signals(cur, days: int = SIGNAL_KEEP_DAYS) -> int:
    """Delete rows consumed more than `days` ago; unconsumed rows are never deleted."""
    cur.execute(_SIGNAL_PRUNE_SQL, {"days": int(days)})
    return cur.rowcount


def _signal_connect():
    import psycopg2

    from app.db_config import db_config

    params = db_config.get_connection_params()
    if not params:
        raise RuntimeError("no database connection params for catalogue signals")
    return psycopg2.connect(**params, connect_timeout=5)


@db_connect.uses_budget("catalogue")
def consume_catalogue_signals_once(consumer: str, prune: bool = False) -> list:
    """One claim on its own connection, committed before anything is applied: a signal is
    served at most once (a lost one costs at most a late pass, never a double notice)."""
    conn = _signal_connect()
    try:
        try:
            with conn.cursor() as cur:
                cur.execute(_SIGNAL_TIMEOUTS_SQL)
                if prune:
                    pruned = prune_catalogue_signals(cur)
                    if pruned:
                        logger.info("[catalogue_rebuild] %d consumed signal(s) older than %d"
                                    " days deleted", pruned, SIGNAL_KEEP_DAYS)
                signals = claim_catalogue_signals(cur, consumer)
            conn.commit()
            return signals
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()


def apply_catalogue_signals(signals, loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
    """The website's side of each signal, in the order written: the steps a crawl finish runs in
    role all (drop the expired ids from the index, ask for a pass, send the notices), on the
    crawler connection budget as they are there. One failing step is logged and the rest still
    run."""
    from app.public_search_index import drop_ids_or_schedule_rebuild
    from app.search_indexing import schedule_notify_after_finish

    with db_connect.budget("crawler"):
        _apply_signals(signals, loop, drop_ids_or_schedule_rebuild, schedule_notify_after_finish)


def _apply_signals(signals, loop, drop_ids_or_schedule_rebuild, schedule_notify_after_finish):
    for signal in signals:
        if signal.expired_ids:
            try:
                drop_ids_or_schedule_rebuild(list(signal.expired_ids))
            except Exception:
                logger.exception("[catalogue_rebuild] search-index drop failed for signal %s",
                                 signal.id)
        try:
            schedule_catalogue_rebuild(True, loop=loop, changed=signal.changed)
        except Exception:
            logger.exception("[catalogue_rebuild] pass request failed for signal %s", signal.id)
        if signal.updated_ids or signal.expired_ids:
            try:
                schedule_notify_after_finish(
                    updated_ids=list(signal.updated_ids),
                    deleted_ids=list(signal.expired_ids),
                    succeeded=True,
                    loop=loop,
                )
            except Exception:
                logger.exception("[catalogue_rebuild] notice schedule failed for signal %s",
                                 signal.id)


def signal_consumer_id() -> str:
    return f"{(socket.gethostname() or 'unknown')[:255]}:{os.getpid()}"


def _signal_retry_delay(failures: int) -> float:
    return min(SIGNAL_POLL_S * 2 ** min(max(failures - 1, 0), 16), SIGNAL_RETRY_MAX_S)


async def catalogue_signal_loop(consumer: Optional[str] = None) -> None:
    """Role web: claim catalogue signals every SIGNAL_POLL_S (at once again after a full batch)
    and apply them on the event loop. A missing table is reported once (ERROR: the crawl
    program's changes cannot arrive) and looked for every SIGNAL_NO_TABLE_POLL_S; other
    failures warn once, back off up to SIGNAL_RETRY_MAX_S, and log an ERROR on reaching it and
    then every SIGNAL_ERROR_EVERY_S. Runs until cancelled.

    Exactly one website process may run this: each signal reaches one consumer only, and the
    index, landings and facts caches it refreshes live in that process's memory, so a second
    web process (uvicorn --workers, two units) would never refresh its own caches."""
    import psycopg2.errors

    consumer = consumer or signal_consumer_id()
    no_table = False
    failures = 0
    last_error: Optional[float] = None
    last_prune: Optional[float] = None
    while True:
        prune = last_prune is None or time.monotonic() - last_prune >= SIGNAL_PRUNE_EVERY_S
        try:
            signals = await asyncio.to_thread(consume_catalogue_signals_once, consumer, prune)
        except psycopg2.errors.UndefinedTable:
            if not no_table:
                no_table = True
                logger.error(
                    "[catalogue_rebuild] no catalogue_signals table (the S-2 migration is not"
                    " applied): this website gets no catalogue changes from the crawl program"
                )
            await asyncio.sleep(SIGNAL_NO_TABLE_POLL_S)
            continue
        except Exception as exc:
            failures += 1
            delay = _signal_retry_delay(failures)
            now = time.monotonic()
            if failures == 1:
                logger.warning("[catalogue_rebuild] catalogue signal claim failed: %s",
                               type(exc).__name__)
            elif delay >= SIGNAL_RETRY_MAX_S and (
                last_error is None or now - last_error >= SIGNAL_ERROR_EVERY_S
            ):
                last_error = now
                logger.error(
                    "[catalogue_rebuild] catalogue signal claims keep failing (%d in a row,"
                    " last: %s): this website gets no catalogue changes from the crawl program",
                    failures, type(exc).__name__,
                )
            await asyncio.sleep(delay)
            continue
        if no_table:
            no_table = False
            logger.info("[catalogue_rebuild] catalogue_signals table found; consuming signals")
        if failures:
            logger.info("[catalogue_rebuild] catalogue signal claims work again after %d"
                        " failure(s)", failures)
            failures = 0
            last_error = None
        if prune:
            last_prune = time.monotonic()
        if signals:
            logger.info("[catalogue_rebuild] %d catalogue signal(s) consumed (%d changed)",
                        len(signals), sum(1 for s in signals if s.changed))
            apply_catalogue_signals(signals)
        if len(signals) >= SIGNAL_BATCH:
            continue
        await asyncio.sleep(SIGNAL_POLL_S)


def _signal_task_done(task: asyncio.Task) -> None:
    if task.cancelled():
        return
    failure = task.exception()
    if failure is not None:
        logger.error(
            "[catalogue_rebuild] catalogue signal loop stopped unexpectedly (%s): this website"
            " gets no catalogue changes from the crawl program until it restarts",
            type(failure).__name__,
        )


def start_catalogue_signal_loop() -> asyncio.Task:
    """Role web: start catalogue_signal_loop on the running loop; an unexpected exit is logged."""
    task = asyncio.create_task(catalogue_signal_loop())
    task.add_done_callback(_signal_task_done)
    return task


def reset_for_tests() -> None:
    global _timer_armed, _pass_running, _pending, _gen, _due_at
    global _pending_due, _last_start, _failures, _crawler_refusal_logged, _retry_check
    with _lock:
        _retry_check = None
        _crawler_refusal_logged = False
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
    global _swapped, _pass_fingerprint, _notified_fingerprint, _notified_loaded
    global _departures, _settled_departures
    with _fp_lock:
        _departures = _settled_departures = 0
        _swapped = None
        _pass_fingerprint = None
        _notified_fingerprint = None
        _notified_loaded = False
    catalogue_fingerprint.reset_for_tests()
    from app import catalogue_targets

    catalogue_targets.reset_for_tests()
    from app import catalogue_incremental

    catalogue_incremental.reset_for_tests()
