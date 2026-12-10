"""Coalesced catalogue rebuild after crawl finish / restore.

One pass rebuilds title-facts, then loads the open catalogue once, then
rebuilds landings and the public search index from that list. Passes are
serialized so the three caches do not peak together.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Optional

logger = logging.getLogger(__name__)

DEBOUNCE_S = 2.5

_lock = threading.Lock()
_timer_armed = False
_pass_running = False
_pending = False


def _rebuild_pass_keep_previous_on_error() -> None:
    """Run one ordered pass. Each cache keeps its previous snapshot on failure."""
    from app import landings, public_search_index, title_facts_cache
    from app.landings import load_open_landing_jobs

    try:
        title_facts_cache.rebuild_sync()
    except Exception:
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
        return

    try:
        landings.rebuild_from_jobs(jobs)
    except Exception:
        logger.exception(
            "[catalogue_rebuild] landings rebuild failed; keeping previous catalog"
        )
    try:
        public_search_index.rebuild_from_jobs(
            jobs,
            tombstones_at_start=tombstones_at_start,
            generation=generation,
        )
    except Exception:
        logger.exception(
            "[catalogue_rebuild] search index rebuild failed; keeping previous index"
        )


def _spawn(loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
    async def _run() -> None:
        global _timer_armed, _pass_running, _pending
        try:
            if DEBOUNCE_S > 0:
                await asyncio.sleep(DEBOUNCE_S)
            with _lock:
                _timer_armed = False
                _pass_running = True
            while True:
                await asyncio.to_thread(_rebuild_pass_keep_previous_on_error)
                with _lock:
                    if not _pending:
                        _pass_running = False
                        return
                    _pending = False
        except Exception:
            logger.exception("[catalogue_rebuild] scheduled pass failed")
            rerun = False
            with _lock:
                rerun = _pending
                _pending = False
                _timer_armed = False
                _pass_running = False
            if rerun:
                schedule_catalogue_rebuild(True)

    try:
        running = loop or asyncio.get_running_loop()
        running.create_task(_run())
        return
    except RuntimeError:
        pass

    def _thread_main() -> None:
        global _timer_armed, _pass_running, _pending
        try:
            if DEBOUNCE_S > 0:
                threading.Event().wait(DEBOUNCE_S)
            with _lock:
                _timer_armed = False
                _pass_running = True
            while True:
                _rebuild_pass_keep_previous_on_error()
                with _lock:
                    if not _pending:
                        _pass_running = False
                        return
                    _pending = False
        except Exception:
            logger.exception("[catalogue_rebuild] background pass failed")
            rerun = False
            with _lock:
                rerun = _pending
                _pending = False
                _timer_armed = False
                _pass_running = False
            if rerun:
                schedule_catalogue_rebuild(True)

    threading.Thread(
        target=_thread_main,
        name="catalogue-rebuild",
        daemon=True,
    ).start()


def schedule_catalogue_rebuild(
    succeeded: bool = True,
    loop: Optional[asyncio.AbstractEventLoop] = None,
) -> None:
    """Queue a coalesced rebuild. A failed finish does not rebuild."""
    if not succeeded:
        return

    global _timer_armed, _pending
    with _lock:
        if _pass_running:
            _pending = True
            return
        if _timer_armed:
            return
        _timer_armed = True
    _spawn(loop=loop)


def reset_for_tests() -> None:
    global _timer_armed, _pass_running, _pending
    with _lock:
        _timer_armed = False
        _pass_running = False
        _pending = False
