"""
In-memory title-facts cache (W-42 PR2).

Process-local only (one uvicorn worker today; --workers would split the cache).
Rebuilt on start-up and after each successful crawl finish. Nothing is stored
on job rows. A failed rebuild keeps the previous map.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Iterable, Optional

from app.title_facts import facts_of
from contracts.deadline_text import ROLLING_SQL_PREFILTER_REGEX

# Longer than title_facts.DESCRIPTION_PREFIX_LIMIT so sector_classifier sees
# role-body text; facts_of still caps precision-gap fill at 500 chars.
SECTOR_DESCRIPTION_LIMIT = 8_000

logger = logging.getLogger(__name__)

# Shared with search eligibility / list queries (plan should-fix).
OPEN_JOBS_SQL = (
    "status = 'active' AND deleted_at IS NULL "
    "AND (deadline IS NULL OR deadline >= CURRENT_DATE)"
)

# Bound the catalogue scan so a cold Supabase wake cannot hang Render forever.
REBUILD_STATEMENT_TIMEOUT_MS = 15_000
STARTUP_REBUILD_TIMEOUT_S = 30.0
# Fetch open-job rows in chunks so descriptions are not all held at once.
TITLE_FACTS_FETCH_BATCH = 100

# job_id -> facts dict. Swapped atomically under _lock.
_cache: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()
_rebuilding = False
_rebuild_pending = False


def open_jobs_sql_predicate() -> str:
    """SQL fragment matching the public open-job set."""
    return OPEN_JOBS_SQL


def get_cached_facts(job_id: Optional[str]) -> Optional[dict[str, Any]]:
    if not job_id:
        return None
    with _lock:
        facts = _cache.get(str(job_id))
        return dict(facts) if facts is not None else None


def cache_size() -> int:
    with _lock:
        return len(_cache)


def facts_for_row(
    job_id: Optional[str],
    title: Optional[str],
    *,
    allow_description: bool = False,
    description: Optional[str] = None,
    contract_type: Optional[str] = None,
    is_remote: Optional[bool] = None,
    advert_language: Optional[str] = None,
    has_deadline: bool = False,
    rolling_text: Optional[str] = None,
    source_id: Optional[str] = None,
    org_name: Optional[str] = None,
) -> dict[str, Any]:
    """
    Facts for one response row.

    Cache hit returns the cached object. On a miss, compute from the title (and
    optional description when allow_description) plus stored row overrides —
    especially ``is_remote`` — without a per-row description query on the search
    path. source_id / org_name enable organisation-focus fallback on misses.
    allow_description is for rebuild/tests only.
    """
    cached = get_cached_facts(job_id)
    if cached is not None:
        return cached
    return facts_of(
        title or "",
        description if allow_description else None,
        contract_type=contract_type,
        is_remote=is_remote,
        advert_language=advert_language,
        has_deadline=has_deadline,
        rolling_text=rolling_text if allow_description else None,
        source_id=source_id,
        org_name=org_name,
    )


def attach_facts(item: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Attach a facts object to a job dict. Leaves the rest of the payload alone."""
    if not item or not isinstance(item, dict):
        return item
    item["facts"] = facts_for_row(
        item.get("id"),
        item.get("title"),
        contract_type=item.get("contract_type"),
        is_remote=item.get("is_remote"),
        advert_language=item.get("advert_language"),
        has_deadline=item.get("deadline") is not None,
        source_id=item.get("source_id"),
        org_name=item.get("org_name"),
    )
    return item


def attach_facts_to_items(items: Optional[Iterable[dict[str, Any]]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items or []:
        attach_facts(item)
        out.append(item)
    return out


def filter_jobs(
    items: Iterable[dict[str, Any]],
    *,
    sectors: Optional[list[str]] = None,
    functions: Optional[list[str]] = None,
    contract: Optional[str] = None,
    level: Optional[str] = None,
    open_to: Optional[str] = None,
    remote: Optional[bool] = None,
    language: Optional[str] = None,
) -> list[dict[str, Any]]:
    """
    Pure in-memory filter over items that already carry facts (or get them via
    attach). Not called from search_query in W-42; reserved for UX-11.
    """
    wanted_sectors = set(sectors or [])
    wanted_functions = set(functions or [])
    result: list[dict[str, Any]] = []
    for item in items:
        facts = item.get("facts")
        if not isinstance(facts, dict):
            facts = facts_for_row(item.get("id"), item.get("title"))
        if wanted_sectors:
            row_sectors = set(facts.get("sectors") or [])
            if not (row_sectors & wanted_sectors):
                continue
        if wanted_functions:
            row_functions = set(facts.get("functions") or [])
            if not (row_functions & wanted_functions):
                continue
        if contract is not None and facts.get("contract") != contract:
            continue
        if level is not None and facts.get("level") != level:
            continue
        if open_to is not None and facts.get("openTo") != open_to:
            continue
        if remote is not None and bool(facts.get("remote")) != remote:
            continue
        if language is not None and facts.get("language") != language:
            continue
        result.append(item)
    return result


def _facts_from_open_row(row: dict[str, Any]) -> dict[str, Any]:
    """Facts for one open-job row. Same inputs as the previous fetchall path."""
    return facts_of(
        row.get("title") or "",
        row.get("description_for_facts"),
        contract_type=row.get("contract_type"),
        is_remote=row.get("is_remote"),
        advert_language=row.get("advert_language"),
        has_deadline=row.get("deadline") is not None,
        rolling_text=row.get("rolling_source") or "",
        source_id=row.get("source_id"),
        org_name=row.get("org_name"),
    )


def _load_open_job_facts() -> dict[str, dict[str, Any]]:
    """Read every open job and compute facts. Raises on connection/query failure."""
    import psycopg2
    from psycopg2.extras import RealDictCursor

    from app.db_config import db_config

    conn_params = db_config.get_connection_params()
    if not conn_params:
        raise RuntimeError("no database connection params for title-facts rebuild")

    out: dict[str, dict[str, Any]] = {}
    conn = psycopg2.connect(**conn_params, connect_timeout=5)
    try:
        # Explicit transaction so SET LOCAL applies to the catalogue read.
        with conn:
            with conn.cursor() as setup:
                setup.execute(
                    "SET LOCAL statement_timeout = %s",
                    (f"{REBUILD_STATEMENT_TIMEOUT_MS // 1000}s",),
                )
            # Named cursor stays on the server so descriptions arrive in batches.
            # A client-side cursor would pull every open description before fetchmany.
            cursor_name = f"title_facts_{threading.get_ident()}"
            with conn.cursor(name=cursor_name, cursor_factory=RealDictCursor) as cur:
                cur.itersize = TITLE_FACTS_FETCH_BATCH
                cur.execute(
                    f"""
                    SELECT
                        id::text AS id,
                        title,
                        deadline,
                        -- Full JD for Package R remote modality (+ sector); not the 500-char
                        -- precision-gap prefix. Cap only the rolling prefilter extract.
                        description AS description_for_facts,
                        CASE
                            WHEN deadline IS NULL AND description ~* %s
                            THEN left(description, %s)
                        END AS rolling_source,
                        contract_type,
                        is_remote,
                        advert_language,
                        source_id::text AS source_id,
                        org_name
                    FROM jobs
                    WHERE {OPEN_JOBS_SQL}
                    """,
                    (
                        ROLLING_SQL_PREFILTER_REGEX,
                        SECTOR_DESCRIPTION_LIMIT,
                    ),
                )
                while True:
                    rows = cur.fetchmany(TITLE_FACTS_FETCH_BATCH)
                    if not rows:
                        break
                    for row in rows:
                        job_id = str(row["id"])
                        out[job_id] = _facts_from_open_row(row)
                        row["description_for_facts"] = None
                        row["rolling_source"] = None
                    rows.clear()
    finally:
        conn.close()

    return out


def rebuild_sync() -> int:
    """
    Replace the whole open-job facts map. On failure, keep the previous map and
    re-raise. Returns the new cache size.
    """
    new_cache = _load_open_job_facts()
    with _lock:
        global _cache
        _cache = new_cache
    logger.info("[title_facts] cache rebuilt: %s open jobs", len(new_cache))
    return len(new_cache)


def _finish_rebuild_locked_state() -> bool:
    """Clear rebuilding; return whether another rebuild was requested."""
    global _rebuilding, _rebuild_pending
    with _lock:
        _rebuilding = False
        pending = _rebuild_pending
        _rebuild_pending = False
        return pending


def _rebuild_once_keep_previous_on_error() -> None:
    try:
        rebuild_sync()
    except Exception:
        logger.exception("[title_facts] cache rebuild failed; keeping previous map")


def schedule_rebuild_after_finish(
    succeeded: bool,
    loop: Optional[asyncio.AbstractEventLoop] = None,
) -> None:
    """
    After a crawl finish that committed successfully, rebuild the whole catalogue.

    Single-flight: a finish that arrives mid-rebuild queues one follow-up.
    A finish that rolled back (succeeded=False) does not rebuild.
    """
    if not succeeded:
        return

    global _rebuilding, _rebuild_pending
    with _lock:
        if _rebuilding:
            _rebuild_pending = True
            return
        _rebuilding = True

    async def _run() -> None:
        try:
            while True:
                await asyncio.to_thread(_rebuild_once_keep_previous_on_error)
                if not _finish_rebuild_locked_state():
                    return
                with _lock:
                    global _rebuilding
                    _rebuilding = True
        except Exception:
            logger.exception("[title_facts] scheduled rebuild task failed")
            _finish_rebuild_locked_state()

    if loop is not None:
        try:
            loop.call_soon_threadsafe(lambda: loop.create_task(_run()))
        except RuntimeError:
            logger.warning("[title_facts] rebuild skipped; the event loop is closed")
            _finish_rebuild_locked_state()
        return
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        # No loop (tests / sync caller): rebuild inline, then any queued follow-up.
        try:
            while True:
                _rebuild_once_keep_previous_on_error()
                if not _finish_rebuild_locked_state():
                    return
                with _lock:
                    _rebuilding = True
        except Exception:
            logger.exception("[title_facts] inline rebuild failed")
            _finish_rebuild_locked_state()
        return
    running.create_task(_run())


async def ensure_startup_rebuild(timeout_s: float = STARTUP_REBUILD_TIMEOUT_S) -> None:
    """Await a bounded first rebuild before serving. On timeout/failure, keep going."""
    try:
        await asyncio.wait_for(asyncio.to_thread(rebuild_sync), timeout=timeout_s)
    except asyncio.TimeoutError:
        logger.warning(
            "[title_facts] startup rebuild timed out after %ss; serving title-only misses",
            timeout_s,
        )
    except Exception:
        logger.exception(
            "[title_facts] startup rebuild failed; serving title-only misses"
        )


# Test helpers
def _reset_cache_for_tests(mapping: Optional[dict[str, dict[str, Any]]] = None) -> None:
    global _cache, _rebuilding, _rebuild_pending
    with _lock:
        _cache = dict(mapping or {})
        _rebuilding = False
        _rebuild_pending = False
