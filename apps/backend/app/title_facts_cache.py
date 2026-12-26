"""
In-memory title-facts cache (W-42 PR2).

Process-local only (one uvicorn worker today; --workers would split the cache).
Rebuilt on start-up and after each successful crawl finish. Nothing is stored
on job rows. A failed rebuild keeps the previous map.

Warm restart (Q-5): after each pass the facts and digests are saved to
``$AIDJOBS_DATA_DIR/title_facts_cache.json.gz`` under a rules version, and the
first pass after a restart starts from that file, so only changed jobs are read
in full. The file only seeds the pass (it is never served); a missing,
unreadable or other-rules file means a full rebuild.
"""
from __future__ import annotations

import ast
import asyncio
import gzip
import hashlib
import importlib.util
import json
import logging
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from app.title_facts import facts_of
from contracts.deadline_text import ROLLING_SQL_PREFILTER_REGEX
from contracts.open_job import OPEN_JOBS_SQL, open_jobs_sql

# Longer than title_facts.DESCRIPTION_PREFIX_LIMIT so sector_classifier sees
# role-body text; facts_of still caps precision-gap fill at 500 chars.
SECTOR_DESCRIPTION_LIMIT = 8_000

logger = logging.getLogger(__name__)

# Bound the catalogue scan so a slow database read cannot hang the service forever.
REBUILD_STATEMENT_TIMEOUT_MS = 15_000
STARTUP_REBUILD_TIMEOUT_S = 30.0
# Fetch open-job rows in chunks so descriptions are not all held at once.
TITLE_FACTS_FETCH_BATCH = 100

# job_id -> facts dict. Swapped atomically under _lock.
_cache: dict[str, dict[str, Any]] = {}
# job_id -> digest of the inputs its facts were computed from (see FACTS_DIGEST_SQL).
_digests: dict[str, str] = {}
_lock = threading.Lock()
_rebuilding = False
_rebuild_pending = False

SNAPSHOT_FILENAME = "title_facts_cache.json.gz"
# Bump when the file layout changes; rule changes are picked up by _rules_version().
SNAPSHOT_SCHEMA = 1
# Ceiling on the decompressed file (about 0.5-1 KB a job; 25,000 jobs is about 13-25 MB).
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
# The facts are computed by app.title_facts and the first-party modules it imports.
_RULES_ROOT = "app.title_facts"
_FIRST_PARTY = ("app", "contracts", "core")
# Entries encoded per write, so saving never builds the whole file in memory.
_SNAPSHOT_WRITE_BATCH = 500
# Leftover temp files from a killed write older than this are removed at load.
_STALE_TEMP_S = 600.0
# Serialises snapshot writes; _persisted_digests is the digests map now on disk.
_persist_lock = threading.Lock()
_persisted_digests: Optional[dict[str, str]] = None
_rules_version_cache: Optional[tuple[Optional[str]]] = None


def open_jobs_sql_predicate() -> str:
    """SQL fragment matching the public open-job set."""
    return open_jobs_sql()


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


# Everything the facts of one open job are computed from, hashed on the database
# side, so an unchanged job costs about 80 bytes to check instead of its whole
# description (W-57). NULLs are marked so that "missing" and "empty" differ.
FACTS_DIGEST_SQL = """md5(concat_ws(chr(31),
    coalesce(chr(3) || title, chr(2)),
    coalesce(chr(3) || description, chr(2)),
    (deadline IS NOT NULL)::text,
    coalesce(chr(3) || contract_type::text, chr(2)),
    coalesce(chr(3) || is_remote::text, chr(2)),
    coalesce(chr(3) || advert_language::text, chr(2)),
    coalesce(chr(3) || source_id::text, chr(2)),
    coalesce(chr(3) || org_name, chr(2))
))"""


def _plan_incremental(
    previous_facts: dict[str, dict[str, Any]],
    previous_digests: dict[str, str],
    current_digests: dict[str, str],
) -> tuple[list[str], list[str]]:
    """Split the open ids into (keep the cached facts, read the row again)."""
    keep: list[str] = []
    fetch: list[str] = []
    for job_id, digest in current_digests.items():
        if job_id in previous_facts and previous_digests.get(job_id) == digest:
            keep.append(job_id)
        else:
            fetch.append(job_id)
    return keep, fetch


def _read_open_digests(cur: Any) -> dict[str, str]:
    """id -> digest for every open job (about 80 bytes a row, never a description)."""
    cur.execute(
        f"SELECT id::text AS id, {FACTS_DIGEST_SQL} AS digest "
        f"FROM jobs WHERE {OPEN_JOBS_SQL}"
    )
    return {str(r[0]): r[1] for r in cur.fetchall()}


def _load_open_job_facts(
    previous_facts: Optional[dict[str, dict[str, Any]]] = None,
    previous_digests: Optional[dict[str, str]] = None,
    digests_out: Optional[dict[str, str]] = None,
) -> dict[str, dict[str, Any]]:
    """Facts for every open job. Raises on connection/query failure.

    With the previous facts and digests, only jobs whose digest changed (or that are
    new) are read in full; the rest keep their cached facts. Without them, every open
    job is read. ``digests_out``, when given, receives the digest of each open job.
    """
    import psycopg2
    from psycopg2.extras import RealDictCursor

    from app.db_config import db_config

    conn_params = db_config.get_connection_params()
    if not conn_params:
        raise RuntimeError("no database connection params for title-facts rebuild")

    out: dict[str, dict[str, Any]] = {}
    digests: dict[str, str] = {}
    incremental = bool(previous_facts) and bool(previous_digests)
    fetch_ids: Optional[list[str]] = None
    read_rows = 0
    read_chars = 0
    conn = psycopg2.connect(**conn_params, connect_timeout=5)
    try:
        # Explicit transaction so SET LOCAL applies to the catalogue read.
        with conn:
            with conn.cursor() as setup:
                setup.execute(
                    "SET LOCAL statement_timeout = %s",
                    (f"{REBUILD_STATEMENT_TIMEOUT_MS // 1000}s",),
                )
                if incremental:
                    current = _read_open_digests(setup)
                    keep, fetch_ids = _plan_incremental(
                        previous_facts or {}, previous_digests or {}, current
                    )
                    for job_id in keep:
                        out[job_id] = (previous_facts or {})[job_id]
                        digests[job_id] = current[job_id]
            if fetch_ids is None or fetch_ids:
                # Named cursor stays on the server so descriptions arrive in batches.
                # A client-side cursor would pull every open description before fetchmany.
                cursor_name = f"title_facts_{threading.get_ident()}"
                id_filter = "AND id = ANY(%s::uuid[])" if fetch_ids is not None else ""
                params: tuple[Any, ...] = (
                    ROLLING_SQL_PREFILTER_REGEX,
                    SECTOR_DESCRIPTION_LIMIT,
                )
                if fetch_ids is not None:
                    params = params + (fetch_ids,)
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
                            org_name,
                            {FACTS_DIGEST_SQL} AS digest
                        FROM jobs
                        WHERE {OPEN_JOBS_SQL}
                        {id_filter}
                        """,
                        params,
                    )
                    while True:
                        rows = cur.fetchmany(TITLE_FACTS_FETCH_BATCH)
                        if not rows:
                            break
                        for row in rows:
                            job_id = str(row["id"])
                            read_rows += 1
                            read_chars += len(row.get("description_for_facts") or "")
                            out[job_id] = _facts_from_open_row(row)
                            digests[job_id] = row["digest"]
                            row["description_for_facts"] = None
                            row["rolling_source"] = None
                        rows.clear()
    finally:
        conn.close()

    if digests_out is not None:
        digests_out.clear()
        digests_out.update(digests)
    logger.info(
        "[title_facts] read %s of %s open jobs in full (%s mode, about %.2f MB of description)",
        read_rows,
        len(out),
        "incremental" if incremental else "full",
        read_chars / 1_048_576,
    )
    return out


def _module_source(name: str) -> tuple[bytes, bool]:
    """(source bytes, is a package) of a first-party module, read from its file."""
    spec = importlib.util.find_spec(name)
    if spec is None or not spec.origin or not spec.origin.endswith(".py"):
        raise RuntimeError(f"no Python source for {name}")
    return Path(spec.origin).read_bytes(), spec.submodule_search_locations is not None


def _first_party_imports(source: bytes, name: str, is_package: bool) -> set[str]:
    """First-party modules imported anywhere in ``source`` (including inside functions)."""
    package = name if is_package else name.rpartition(".")[0]
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            candidates = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = importlib.util.resolve_name("." * node.level + base, package)
            # ``from pkg import mod`` imports a module; ``from mod import name`` does not.
            candidates = [base] + [f"{base}.{a.name}" for a in node.names if a.name != "*"]
        else:
            continue
        for candidate in candidates:
            if candidate.split(".")[0] not in _FIRST_PARTY:
                continue
            try:
                if importlib.util.find_spec(candidate) is not None:
                    found.add(candidate)
            except (ImportError, ValueError):
                continue
    return found


def _rules_sources() -> dict[str, bytes]:
    """Source of every module the facts depend on: app.title_facts and its first-party
    imports (followed transitively), plus this module (it shapes the inputs). Imports
    this module makes for other reasons (database, data dir) are not followed."""
    sources: dict[str, bytes] = {__name__: _module_source(__name__)[0]}
    todo = [_RULES_ROOT]
    while todo:
        name = todo.pop()
        if name in sources:
            continue
        source, is_package = _module_source(name)
        sources[name] = source
        todo.extend(_first_party_imports(source, name, is_package) - sources.keys())
    return sources


def _bs4_version() -> str:
    # Rolling-deadline detection turns markup into text with BeautifulSoup.
    import bs4

    return str(bs4.__version__)


def _python_version() -> str:
    return f"{sys.version_info[0]}.{sys.version_info[1]}"


def _rules_version_of(sources: dict[str, bytes]) -> str:
    seed = (
        f"title-facts-snapshot/{SNAPSHOT_SCHEMA}"
        f"/bs4={_bs4_version()}/py={_python_version()}"
    )
    digest = hashlib.sha256(seed.encode())
    for name in sorted(sources):
        body = sources[name].replace(b"\r\n", b"\n")
        digest.update(b"\0" + name.encode() + b"\0" + hashlib.sha256(body).digest())
    return digest.hexdigest()[:32]


def _rules_version() -> Optional[str]:
    """Hash of the facts rules' source plus the BeautifulSoup and Python versions, so
    any rule change invalidates saved facts.

    Computed once per process. None (saving and loading off) if a source or bs4 is missing.
    """
    global _rules_version_cache
    if _rules_version_cache is None:
        try:
            version: Optional[str] = _rules_version_of(_rules_sources())
        except Exception as exc:
            logger.warning(
                "[title_facts] facts rules version unavailable (%s); saved facts off",
                type(exc).__name__,
            )
            version = None
        _rules_version_cache = (version,)
    return _rules_version_cache[0]


def _snapshot_path() -> Optional[Path]:
    from app.search_indexing import _data_dir

    base = _data_dir()
    return None if base is None else base / SNAPSHOT_FILENAME


def _write_entries(gz: gzip.GzipFile, batch: dict[str, list[Any]], first: bool) -> bool:
    """Append ``"id":[digest,facts],...`` for one batch; returns False (no longer first)."""
    body = json.dumps(batch, ensure_ascii=False, separators=(",", ":"))[1:-1]
    gz.write((b"" if first else b",") + body.encode("utf-8"))
    return False


def _write_snapshot(
    path: Path,
    facts: dict[str, dict[str, Any]],
    digests: dict[str, str],
    version: str,
) -> bool:
    """Write the snapshot atomically: a temp file in the same directory, then rename.

    Holds only job ids, digests and derived facts (no descriptions, no secrets).
    """
    header = {
        "schema": SNAPSHOT_SCHEMA,
        "rules_version": version,
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{SNAPSHOT_FILENAME}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0) as gz:
                # {"schema":..,"rules_version":..,"saved_at":..,"entries":{id:[digest,facts],..}}
                gz.write(json.dumps(header, separators=(",", ":"))[:-1].encode("utf-8"))
                gz.write(b',"entries":{')
                first = True
                batch: dict[str, list[Any]] = {}
                for job_id, job_facts in facts.items():
                    if job_id not in digests:
                        continue
                    batch[job_id] = [digests[job_id], job_facts]
                    if len(batch) >= _SNAPSHOT_WRITE_BATCH:
                        first = _write_entries(gz, batch, first)
                        batch = {}
                if batch:
                    _write_entries(gz, batch, first)
                gz.write(b"}}")
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return True


def _remove_stale_temps(path: Path) -> None:
    """Delete temp files a killed write left behind (never one being written now)."""
    cutoff = time.time() - _STALE_TEMP_S
    try:
        for leftover in path.parent.glob(f".{SNAPSHOT_FILENAME}.*.tmp"):
            try:
                if leftover.stat().st_mtime < cutoff:
                    leftover.unlink()
            except OSError:
                continue
    except OSError:
        return


def _parse_snapshot(
    data: Any, version: str
) -> tuple[Optional[tuple[dict[str, dict[str, Any]], dict[str, str]]], str]:
    """(facts, digests) or (None, why not)."""
    schema = data.get("schema") if isinstance(data, dict) else None
    # type() rather than isinstance(): True == 1, so a boolean must not pass.
    if type(schema) is not int or schema != SNAPSHOT_SCHEMA:
        return None, "unexpected layout"
    if data.get("rules_version") != version:
        return None, "rules version changed"
    entries = data.get("entries")
    if not isinstance(entries, dict):
        return None, "unexpected layout"
    facts: dict[str, dict[str, Any]] = {}
    digests: dict[str, str] = {}
    for job_id, entry in entries.items():
        if not (
            isinstance(entry, list)
            and len(entry) == 2
            and isinstance(entry[0], str)
            and isinstance(entry[1], dict)
        ):
            return None, "unexpected layout"
        digests[job_id] = entry[0]
        facts[job_id] = entry[1]
    return (facts, digests), ""


def _load_snapshot() -> Optional[tuple[dict[str, dict[str, Any]], dict[str, str]]]:
    """Saved (facts, digests) for the current rules, or None (one log line why)."""
    path = _snapshot_path()
    if path is None:
        logger.info(
            "[title_facts] AIDJOBS_DATA_DIR unset or not writable; no saved facts, full rebuild"
        )
        return None
    version = _rules_version()
    if version is None:
        return None
    _remove_stale_temps(path)
    try:
        with gzip.open(path, "rb") as fh:
            raw = fh.read(MAX_SNAPSHOT_BYTES + 1)
    except FileNotFoundError:
        logger.info("[title_facts] no saved facts at %s yet; full rebuild", path)
        return None
    except Exception as exc:
        logger.warning(
            "[title_facts] saved facts unreadable (%s); full rebuild", type(exc).__name__
        )
        return None
    if len(raw) > MAX_SNAPSHOT_BYTES:
        logger.warning(
            "[title_facts] saved facts larger than %s bytes; full rebuild", MAX_SNAPSHOT_BYTES
        )
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        logger.warning(
            "[title_facts] saved facts unreadable (%s); full rebuild", type(exc).__name__
        )
        return None
    loaded, why = _parse_snapshot(data, version)
    if loaded is None:
        logger.info("[title_facts] saved facts ignored (%s); full rebuild", why)
        return None
    logger.info("[title_facts] warm start: %s saved facts loaded from %s", len(loaded[0]), path)
    return loaded


def _persist_after_rebuild(facts: dict[str, dict[str, Any]], digests: dict[str, str]) -> None:
    """Save the new map unless the file already holds these digests. Never raises."""
    global _persisted_digests
    with _persist_lock:
        if _persisted_digests is not None and _persisted_digests == digests:
            return
        try:
            path = _snapshot_path()
            if path is None:
                logger.debug("[title_facts] AIDJOBS_DATA_DIR unset or not writable; not saved")
                return
            version = _rules_version()
            if version is None:
                return
            started = time.monotonic()
            _write_snapshot(path, facts, digests, version)
            size = path.stat().st_size
        except Exception as exc:
            logger.warning(
                "[title_facts] could not save facts (%s: %s); the next restart rebuilds in full",
                type(exc).__name__,
                exc,
            )
            return
        _persisted_digests = digests
    logger.info(
        "[title_facts] saved %s facts to %s (%.2f MB) in %.1fs",
        len(facts),
        path,
        size / 1_048_576,
        time.monotonic() - started,
    )


def rebuild_sync() -> int:
    """
    Replace the open-job facts map, reading in full only the jobs that changed
    since the last rebuild. On failure, keep the previous map and re-raise.
    Returns the new cache size.

    Until a pass has succeeded in this process, the pass starts from the facts
    saved by the previous process (if they match the current rules); they only
    decide which jobs need a full read and are never served directly.
    """
    global _cache, _digests, _persisted_digests
    started = time.monotonic()
    with _lock:
        previous_facts = _cache
        previous_digests = _digests
    warm = False
    if not previous_digests:
        try:
            loaded = _load_snapshot()
        except Exception:
            logger.exception("[title_facts] loading saved facts failed; full rebuild")
            loaded = None
        if loaded is not None:
            previous_facts, previous_digests = loaded
            warm = True
            with _persist_lock:
                _persisted_digests = previous_digests
    new_digests: dict[str, str] = {}
    new_cache = _load_open_job_facts(previous_facts, previous_digests, new_digests)
    with _lock:
        _cache = new_cache
        _digests = new_digests
    logger.info(
        "[title_facts] cache rebuilt: %s open jobs in %.1fs%s",
        len(new_cache),
        time.monotonic() - started,
        " (warm start from saved facts)" if warm else "",
    )
    _persist_after_rebuild(new_cache, new_digests)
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
    global _cache, _digests, _rebuilding, _rebuild_pending, _persisted_digests
    with _lock:
        _cache = dict(mapping or {})
        _digests = {}
        _rebuilding = False
        _rebuild_pending = False
    with _persist_lock:
        _persisted_digests = None
