"""
Admin API routes for crawler management
"""
import asyncio
import contextlib
import os
import logging
import json
from typing import Annotated, Optional, List
from datetime import datetime, timedelta
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query  # pyright: ignore[reportMissingImports]
from pydantic import BaseModel, Field, StringConstraints  # type: ignore
import psycopg2  # type: ignore
from psycopg2.extras import RealDictCursor  # type: ignore
from psycopg2 import errors as psycopg2_errors  # type: ignore

import orchestrator as orchestrator_module
from app import db_connect
from app.errors import InternalError
from app.log_safety import redact_exception
from app.sources import DELETED_SOURCE, PENDING, PENDING_CRAWL
from crawler_v2.job_pages import (
    SITES_WAF_BLANK_DESC_ENRICH_CAP,
    SITES_WAF_ENRICH_QUIET_SECONDS,
    is_unicef_sites_careers_url,
)
from security.admin_auth import admin_required
from orchestrator import get_orchestrator

# S-3: a process that does not run the scheduler (role web) never crawls; crawl-now becomes a
# crawl_requests row that the crawl program serves (S-4).
CRAWL_REQUESTS_MISSING = (
    "Crawl requests are not available: the crawl_requests table (S-2) has not been created."
)
RUN_DUE_WEB = (
    "Due sources are crawled by the crawl program on its own schedule; this website process"
    " does not crawl (AIDJOBS_PROCESS_ROLE=web)."
)
_OPEN_REQUEST = "status = ANY (ARRAY['queued'::text, 'running'::text])"
_REQUEST_INSERT_SQL = f"""
    INSERT INTO crawl_requests (source_id, kind, requested_by)
    VALUES (%s::uuid, %s, %s)
    ON CONFLICT (source_id, kind) WHERE {_OPEN_REQUEST} DO NOTHING
    RETURNING id::text, status
"""
_REQUEST_OPEN_SQL = f"""
    SELECT id::text, status FROM crawl_requests
    WHERE source_id = %s::uuid AND kind = %s AND {_OPEN_REQUEST}
    ORDER BY requested_at DESC
    LIMIT 1
"""

ENRICH_QUIET = (
    "Wait at least one hour after the last UNICEF crawl or enrich before "
    "opening job pages again (Sites WAF volume)."
)
ENRICH_HOST_ONLY = "Blank-description enrich is only available for jobs.unicef.org."

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/crawl", tags=["crawler_admin"])
robots_router = APIRouter(prefix="/api/admin/robots", tags=["robots"])
policies_router = APIRouter(prefix="/api/admin/domain_policies", tags=["domain_policies"])
quality_router = APIRouter(prefix="/api/admin/data-quality", tags=["data_quality"])
link_validation_router = APIRouter(prefix="/api/admin/link-validation", tags=["link_validation"])
meilisearch_router = APIRouter(prefix="/api/admin/meilisearch", tags=["meilisearch"])
observability_router = APIRouter(prefix="/api/admin/observability", tags=["observability"])


def get_db_url():
    """Get database URL from environment (PostgreSQL connection string only)"""
    # AIDJOBS_DB_URL is the PostgreSQL connection string
    # Only a PostgreSQL URL works with psycopg2
    db_url = os.getenv("AIDJOBS_DB_URL") or os.getenv("DATABASE_URL")
    if not db_url:
        raise HTTPException(status_code=500, detail="No PostgreSQL database URL configured. Set AIDJOBS_DB_URL or DATABASE_URL.")
    return db_url


def get_db_conn():
    """Get database connection"""
    return psycopg2.connect(get_db_url())


def _item_error(message: str, kind: str, item_id: str, cause: BaseException) -> InternalError:
    """InternalError for a route about one source or job: the ID goes to the log, not the response."""
    logger.error("[crawler_admin] %s: %s %r", message, kind, item_id)
    return InternalError(message, cause=cause)


def _crawls_here() -> bool:
    """True when this process runs the scheduler, and so its crawl-now crawls in process."""
    return orchestrator_module.runs_scheduler(db_connect.process_role())


def queue_crawl_request(source_id: str, kind: str, admin) -> tuple:
    """(request id, status, created): a queued crawl_requests row for the source, or the open
    one a second click finds (one open request per source and kind). 503 without the table."""
    requested_by = (admin.strip() if isinstance(admin, str) else "")[:200] or "admin"
    for _attempt in range(3):
        conn = get_db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '5s'")
                cur.execute(_REQUEST_INSERT_SQL, (source_id, kind, requested_by))
                row = cur.fetchone()
                created = row is not None
                if row is None:
                    cur.execute(_REQUEST_OPEN_SQL, (source_id, kind))
                    row = cur.fetchone()
            conn.commit()
        except psycopg2_errors.UndefinedTable:
            conn.rollback()
            raise HTTPException(status_code=503, detail=CRAWL_REQUESTS_MISSING)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        if row is not None:  # else the open request finished in between: queue a new one
            return row[0], row[1], created
    raise InternalError("Crawl request could not be queued")


async def _queued_answer(source, kind: str, label: str, admin) -> dict:
    request_id, status, created = await asyncio.to_thread(
        queue_crawl_request, str(source["id"]), kind, admin
    )
    name = source["org_name"]
    message = (f"{label} queued for {name}; the crawl program runs it" if created
               else f"{label} already {status} for {name}")
    return {
        "status": "ok",
        "message": message,
        "data": {"crawl_run_id": None, "started": False, "queued": True,
                 "request_id": request_id},
    }


# Models
class RunSourceRequest(BaseModel):
    source_id: str

class BackfillQualityScoresRequest(BaseModel):
    limit: int = 1000
    dry_run: bool = False


class DomainPolicyUpdate(BaseModel):
    max_concurrency: Optional[int] = None
    min_request_interval_ms: Optional[int] = None
    max_pages: Optional[int] = None
    max_kb_per_page: Optional[int] = None
    allow_js: Optional[bool] = None


class DeleteJobsRequest(BaseModel):
    source_id: str
    deletion_type: str = "soft"  # "soft" or "hard"
    trigger_crawl: bool = False
    dry_run: bool = False
    deletion_reason: Optional[str] = None
    export_data: bool = False  # Export before deletion


# Crawl management endpoints

@router.post("/run")
async def run_source(request: RunSourceRequest, admin=Depends(admin_required)):
    """Manually trigger crawl for a specific source"""
    db_url = get_db_url()

    # Get source
    conn = get_db_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT id, org_name, careers_url, source_type, org_type,
                       parser_hint, crawl_frequency_days, consecutive_failures,
                       consecutive_nochange, status, last_crawl_status
                FROM sources
                WHERE id::text = %s
            """, (request.source_id,))
            
            source = cur.fetchone()
            
            if not source:
                raise HTTPException(status_code=404, detail="Source not found")
            # Its new jobs would be saved live under a deleted source. Paused sources may run.
            if source["status"] == "deleted":
                raise HTTPException(status_code=409, detail=DELETED_SOURCE)
            # A pending source is crawled only after Activate (W-40)
            if source["status"] == PENDING:
                raise HTTPException(status_code=409, detail=PENDING_CRAWL)
    finally:
        conn.close()

    if not _crawls_here():
        return await _queued_answer(source, "crawl", "Crawl", admin)
    orchestrator = get_orchestrator(db_url)
    run_id, started = await orchestrator.start_manual_run(dict(source))
    if run_id is None:
        # The source may have turned pending after the check above; a pending source is not
        # crawled, so say so rather than "already locked" (W-40).
        conn = get_db_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT status FROM sources WHERE id::text = %s", (request.source_id,))
                current = cur.fetchone()
        finally:
            conn.close()
        if current and current["status"] == PENDING:
            raise HTTPException(status_code=409, detail=PENDING_CRAWL)
        return {
            "status": "warn",
            "message": "Source already locked",
            "data": {"crawl_run_id": None, "started": False},
        }
    if started:
        message = f"Crawl started for {source['org_name']}"
    else:
        message = f"Crawl already running for {source['org_name']}"
    return {
        "status": "ok",
        "message": message,
        "data": {"crawl_run_id": str(run_id), "started": started},
    }


# The same quiet-hour rule as orchestrator._acquire_enrich, read only. A live lock means role
# all would join the running run instead, so that case is left to the crawl program.
_ENRICH_QUIET_SQL = """
    SELECT
        EXISTS (SELECT 1 FROM crawl_locks
                WHERE source_id = %(id)s::uuid AND locked_at >= NOW() - %(lifetime)s::interval),
        (SELECT EXTRACT(EPOCH FROM (NOW() - ran_at))
         FROM crawl_logs
         WHERE source_id = %(id)s::uuid
           AND status IS DISTINCT FROM 'running'
           AND (message IS NULL OR message <> %(no_slot)s)
         ORDER BY ran_at DESC
         LIMIT 1)
"""


def enrich_quiet_now(source_id: str) -> bool:
    """Whether a blank-description enrich of this source would be refused as too soon."""
    _limit, lifetime = orchestrator_module.crawl_time_settings()
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '5s'")
            cur.execute(_ENRICH_QUIET_SQL, {
                "id": source_id,
                "lifetime": f"{int(lifetime.total_seconds())} seconds",
                "no_slot": orchestrator_module.NO_SLOT_MESSAGE,
            })
            locked, age = cur.fetchone()
        conn.rollback()
    finally:
        conn.close()
    return not locked and age is not None and float(age) < SITES_WAF_ENRICH_QUIET_SECONDS


@router.post("/enrich_blank")
async def enrich_blank_descriptions(request: RunSourceRequest, admin=Depends(admin_required)):
    """Capped blank-description enrich for UNICEF Sites (no listing walk)."""
    db_url = get_db_url()

    conn = get_db_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, org_name, careers_url, source_type, org_type,
                       parser_hint, crawl_frequency_days, consecutive_failures,
                       consecutive_nochange, status, last_crawl_status
                FROM sources
                WHERE id::text = %s
                """,
                (request.source_id,),
            )
            source = cur.fetchone()
            if not source:
                raise HTTPException(status_code=404, detail="Source not found")
            if source["status"] == "deleted":
                raise HTTPException(status_code=409, detail=DELETED_SOURCE)
            if source["status"] == PENDING:
                raise HTTPException(status_code=409, detail=PENDING_CRAWL)
            if not is_unicef_sites_careers_url(source["careers_url"]):
                raise HTTPException(status_code=409, detail=ENRICH_HOST_ONLY)
    finally:
        conn.close()

    if not _crawls_here():
        # S-5: say so now; the crawl program checks again when it starts the request.
        if await asyncio.to_thread(enrich_quiet_now, str(source["id"])):
            raise HTTPException(status_code=409, detail=ENRICH_QUIET)
        return await _queued_answer(source, "enrich", "Blank-desc enrich", admin)
    orchestrator = get_orchestrator(db_url)
    run_id, started, reason = await orchestrator.start_manual_enrich_run(dict(source))
    if reason == "quiet":
        raise HTTPException(status_code=409, detail=ENRICH_QUIET)
    if reason == "not_unicef":
        raise HTTPException(status_code=409, detail=ENRICH_HOST_ONLY)
    if reason == "pending":
        raise HTTPException(status_code=409, detail=PENDING_CRAWL)
    if reason == "deleted":
        raise HTTPException(status_code=409, detail=DELETED_SOURCE)
    if run_id is None:
        return {
            "status": "warn",
            "message": "Source already locked",
            "data": {"crawl_run_id": None, "started": False},
        }
    if started:
        message = (
            f"Blank-desc enrich started for {source['org_name']} "
            f"(cap {SITES_WAF_BLANK_DESC_ENRICH_CAP}; quiet {SITES_WAF_ENRICH_QUIET_SECONDS}s)"
        )
    else:
        message = f"Crawl or enrich already running for {source['org_name']}"
    return {
        "status": "ok",
        "message": message,
        "data": {"crawl_run_id": str(run_id), "started": started},
    }


@router.post("/run_due")
async def run_due(admin=Depends(admin_required)):
    """Manually trigger crawl for all due sources"""
    db_url = get_db_url()
    if not _crawls_here():
        raise HTTPException(status_code=409, detail=RUN_DUE_WEB)
    orchestrator = get_orchestrator(db_url)

    result = await orchestrator.run_due_sources_once(wait=False)
    
    return {
        "status": "ok",
        "data": result
    }


@router.post("/cleanup_expired")
async def cleanup_expired(admin=Depends(admin_required)):
    """Manually trigger cleanup of expired jobs"""
    db_url = get_db_url()
    orchestrator = get_orchestrator(db_url)
    
    result = await orchestrator.cleanup_expired_jobs()
    
    return {
        "status": "ok",
        "data": result
    }


# A crawl in progress is a running run that owns its source's lock (the scheduler opens the run
# only once it has a slot; a manual run may hold its lock while it waits for one). A lock past
# its lifetime belongs to a process that died, and recovery ends it.
_OPEN_RUNS_SQL = """
    SELECT COUNT(*) AS count
    FROM crawl_locks l
    JOIN crawl_logs r ON r.source_id = l.source_id AND r.ran_at = l.locked_at
    WHERE r.status = 'running' AND l.locked_at >= NOW() - %s::interval
"""
_LEASE_PRESENT_SQL = "SELECT to_regclass('public.scheduler_lease') IS NOT NULL AS present"
_LEASE_STATUS_SQL = """
    SELECT holder_id, holder_role, expires_at
    FROM scheduler_lease
    WHERE name = %s AND expires_at > NOW()
"""


def crawl_status_from_db(conn) -> dict:
    """The crawl status as the database shows it, whichever process crawls (S-3; T3-08).

    Slots are the configured crawl concurrency (the crawl program reads the same setting);
    in_flight counts open runs up to that, and the rest wait for a slot. The scheduler counts as
    running while its scheduler_lease row is live, or, without that table, while this process
    runs it (role all)."""
    slots = orchestrator_module.crawl_concurrency()
    _limit, lifetime = orchestrator_module.crawl_time_settings()
    due_count = 0
    open_runs = 0
    lease = None
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # Get due count - handle missing next_run_at column gracefully
        try:
            cur.execute("""
                SELECT COUNT(*) as count
                FROM sources
                WHERE status = 'active'
                AND (next_run_at IS NULL OR next_run_at <= NOW())
            """)
            due_count = cur.fetchone()['count']
        except psycopg2_errors.UndefinedColumn:
            # next_run_at column doesn't exist - fallback to simpler query
            logger.warning("next_run_at column does not exist, using fallback query")
            conn.rollback()
            cur.execute("""
                SELECT COUNT(*) as count
                FROM sources
                WHERE status = 'active'
            """)
            due_count = cur.fetchone()['count']

        # Get locked count - handle missing table gracefully
        locks_readable = False
        try:
            cur.execute("SELECT COUNT(*) as count FROM crawl_locks")
            locked_count = cur.fetchone()['count']
            locks_readable = True
        except psycopg2_errors.UndefinedTable:
            conn.rollback()
            logger.warning("crawl_locks table does not exist; lock count unavailable")
            locked_count = None
        except Exception as e:
            # If any other error occurs, log it but don't fail the entire request
            logger.error(f"Error checking crawl_locks: {e}")
            conn.rollback()
            locked_count = 0

        if locks_readable:
            cur.execute(_OPEN_RUNS_SQL, (f"{int(lifetime.total_seconds())} seconds",))
            open_runs = cur.fetchone()['count']
        cur.execute(_LEASE_PRESENT_SQL)
        if cur.fetchone()['present']:
            cur.execute(_LEASE_STATUS_SQL, (orchestrator_module.SCHEDULER_LEASE_NAME,))
            lease = cur.fetchone()
    conn.rollback()

    here = orchestrator_module.current_orchestrator()
    if lease is not None:
        scheduler = {
            "source": "lease",
            "holder": lease["holder_id"],
            "role": lease["holder_role"],
            "expires_at": lease["expires_at"].isoformat(),
        }
    elif here is not None and getattr(here, "running", False):
        scheduler = {"source": "this_process", "holder": None, "role": None, "expires_at": None}
    else:
        scheduler = {"source": "none", "holder": None, "role": None, "expires_at": None}
    in_flight = min(open_runs, slots)
    return {
        "running": scheduler["source"] != "none",
        "pool": {"global_max": slots, "available": slots - in_flight},
        "due_count": due_count,
        "locked": locked_count,
        "locked_unavailable": locked_count is None,
        "in_flight": in_flight,
        "waiting_for_slot": open_runs - in_flight,
        "scheduler": scheduler,
    }


def _with_alarm(status: dict) -> dict:
    """Role web: add the crawler alarm's state (S-5)."""
    if db_connect.process_role() != db_connect.ROLE_WEB:
        return status
    from app import crawler_watch

    return {**status, "crawler_alarm": crawler_watch.ALARM.snapshot()}


def _crawl_status() -> dict:
    conn = get_db_conn()
    try:
        return _with_alarm(crawl_status_from_db(conn))
    finally:
        conn.close()


@router.get("/status")
async def get_status(admin=Depends(admin_required)):
    """Get crawler status (read from the database; see crawl_status_from_db)."""
    try:
        return {"status": "ok", "data": await asyncio.to_thread(_crawl_status)}
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get crawler status", cause=e)


@router.get("/logs")
async def get_logs(
    source_id: Optional[str] = Query(None),
    limit: int = Query(20, le=100),
    admin=Depends(admin_required)
):
    """Get crawl logs with actual job counts"""
    conn = get_db_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if source_id:
                cur.execute("""
                    SELECT l.*, s.org_name, s.careers_url
                    FROM crawl_logs l
                    JOIN sources s ON s.id = l.source_id
                    WHERE l.source_id::text = %s
                    ORDER BY l.ran_at DESC
                    LIMIT %s
                """, (source_id, limit))
            else:
                cur.execute("""
                    SELECT l.*, s.org_name, s.careers_url
                    FROM crawl_logs l
                    JOIN sources s ON s.id = l.source_id
                    ORDER BY l.ran_at DESC
                    LIMIT %s
                """, (limit,))
            
            logs = cur.fetchall()
            
            # Get actual job counts per source for accuracy
            source_ids = list(set([str(log['source_id']) for log in logs]))
            if source_ids:
                placeholders = ','.join(['%s'] * len(source_ids))
                cur.execute(f"""
                    SELECT 
                        source_id,
                        COUNT(*) FILTER (WHERE deleted_at IS NULL) as actual_job_count
                    FROM jobs
                    WHERE source_id::text IN ({placeholders})
                    GROUP BY source_id
                """, source_ids)
                actual_counts = {str(row['source_id']): row['actual_job_count'] for row in cur.fetchall()}
            else:
                actual_counts = {}
            
    finally:
        conn.close()
    
    # Convert to list of dicts with proper field names and add actual counts
    logs_list = []
    for log in logs:
        logs_list.append({
            'id': str(log['id']),
            'source_id': str(log['source_id']),
            'org_name': log.get('org_name'),
            'careers_url': log.get('careers_url'),
            'found': log.get('found', 0),
            'inserted': log.get('inserted', 0),
            'updated': log.get('updated', 0),
            'skipped': log.get('skipped', 0),
            'status': log.get('status', 'unknown'),
            'message': log.get('message'),
            'ran_at': log['ran_at'].isoformat() if log.get('ran_at') else None,
            'duration_ms': log.get('duration_ms'),
            'actual_job_count': actual_counts.get(str(log['source_id']), 0),  # Real count from jobs table
            # W-06 / W-40 lifecycle columns (None on older rows)
            'active_at_start': log.get('active_at_start'),
            'listing_complete': log.get('listing_complete'),
            'listing_expected': log.get('listing_expected'),
            'listing_stop': log.get('listing_stop'),
            'valid_count': log.get('valid_count'),
            'failed_saves': log.get('failed_saves'),
            'unrecorded': log.get('unrecorded'),
            'matched_active': log.get('matched_active'),
            'observed': log.get('observed'),
            'counted': log.get('counted'),
            'expired': log.get('expired'),
            'returned': log.get('returned'),
        })
    
    return {
        "status": "ok",
        "data": logs_list
    }


_REJECTION_REASON_MAX = 200
_FAILED_INSERT_ATTRIBUTION_NOTE = (
    "failed_inserts carries no crawl run ID; rejections are attributed by time window around this run."
)
_FILL_RATES_CAVEAT_NOTE = (
    "Source-quality fill rates count all non-deleted jobs for this source, including expired jobs."
)


def _cap_reason(text: Optional[str]) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return "Unknown reason"
    if len(cleaned) > _REJECTION_REASON_MAX:
        return cleaned[:_REJECTION_REASON_MAX] + "…"
    return cleaned


@router.get("/review/{log_id}")
async def get_crawl_review(log_id: str, admin=Depends(admin_required)):
    """Read-only crawl review for one crawl log (W-40 PR 2)."""
    try:
        uuid.UUID(log_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Crawl log not found")

    conn = get_db_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT l.*, s.org_name, s.careers_url, s.status AS source_status
                FROM crawl_logs l
                JOIN sources s ON s.id = l.source_id
                WHERE l.id = %s
            """, (log_id,))
            log = cur.fetchone()
            if not log:
                raise HTTPException(status_code=404, detail="Crawl log not found")

            ran_at = log.get("ran_at")
            duration_ms = log.get("duration_ms")
            window_start = None
            window_end = None
            by_reason = []
            total_in_window = 0

            if ran_at is not None:
                duration_sec = (
                    min(float(duration_ms) / 1000.0, 3600.0)
                    if duration_ms is not None and duration_ms > 0
                    else 300.0
                )
                window_start = ran_at - timedelta(seconds=duration_sec + 60.0)
                window_end = ran_at + timedelta(seconds=60.0)
                try:
                    cur.execute("""
                        SELECT operation, error
                        FROM failed_inserts
                        WHERE source_id::text = %s
                          AND attempt_at >= %s
                          AND attempt_at <= %s
                        ORDER BY attempt_at DESC
                        LIMIT 500
                    """, (str(log["source_id"]), window_start, window_end))
                    rows = cur.fetchall()
                except psycopg2_errors.UndefinedTable:
                    conn.rollback()
                    rows = []

                counts: dict[tuple[str, str], int] = {}
                for row in rows:
                    op = (row.get("operation") or "unknown").strip() or "unknown"
                    reason = _cap_reason(row.get("error"))
                    key = (op, reason)
                    counts[key] = counts.get(key, 0) + 1
                total_in_window = len(rows)
                by_reason = [
                    {"operation": op, "reason": reason, "count": count}
                    for (op, reason), count in sorted(
                        counts.items(), key=lambda item: (-item[1], item[0][0], item[0][1])
                    )
                ]
    except HTTPException:
        raise
    except Exception as e:
        raise _item_error("Failed to load crawl review", "crawl_log", log_id, e)
    finally:
        conn.close()

    from app.data_quality import DataQualityValidator

    try:
        quality = DataQualityValidator(get_db_url()).get_source_quality_report(str(log["source_id"]))
    except Exception as e:
        raise _item_error("Failed to load source fill rates for crawl review", "crawl_log", log_id, e)

    return {
        "status": "ok",
        "data": {
            "id": str(log["id"]),
            "source_id": str(log["source_id"]),
            "org_name": log.get("org_name"),
            "careers_url": log.get("careers_url"),
            "source_status": log.get("source_status"),
            "ran_at": ran_at.isoformat() if ran_at else None,
            "duration_ms": duration_ms,
            "status": log.get("status", "unknown"),
            "message": log.get("message"),
            "found": log.get("found", 0),
            "listing_expected": log.get("listing_expected"),
            "listing_complete": log.get("listing_complete"),
            "listing_stop": log.get("listing_stop"),
            "valid_count": log.get("valid_count"),
            "inserted": log.get("inserted", 0),
            "updated": log.get("updated", 0),
            "skipped": log.get("skipped", 0),
            "failed_saves": log.get("failed_saves"),
            "unrecorded": log.get("unrecorded"),
            "active_at_start": log.get("active_at_start"),
            "matched_active": log.get("matched_active"),
            "observed": log.get("observed"),
            "counted": log.get("counted"),
            "expired": log.get("expired"),
            "returned": log.get("returned"),
            "rejections": {
                "total_in_window": total_in_window,
                "by_reason": by_reason,
                "window_start": window_start.isoformat() if window_start else None,
                "window_end": window_end.isoformat() if window_end else None,
                "attribution_note": _FAILED_INSERT_ATTRIBUTION_NOTE,
            },
            "fill_rates": quality.get("fill_rates", {}),
            "fill_rates_total_jobs": quality.get("total_jobs", 0),
            "quality_score": quality.get("quality_score", 0.0),
            "fill_rates_note": _FILL_RATES_CAVEAT_NOTE,
        },
    }


# Robots endpoints

@robots_router.get("/{host}")
async def get_robots(host: str, admin=Depends(admin_required)):
    """Get robots.txt cache for a host"""
    conn = get_db_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT *
                FROM robots_cache
                WHERE host = %s
            """, (host,))
            
            cache = cur.fetchone()
            
            if not cache:
                return {
                    "status": "ok",
                    "data": None
                }
            
            return {
                "status": "ok",
                "data": dict(cache)
            }
    finally:
        conn.close()


# Domain policies endpoints

@policies_router.get("/{host}")
async def get_policy(host: str, admin=Depends(admin_required)):
    """Get domain policy for a host"""
    conn = get_db_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT *
                FROM domain_policies
                WHERE host = %s
            """, (host,))
            
            policy = cur.fetchone()
            
            if not policy:
                # Return defaults
                return {
                    "status": "ok",
                    "data": {
                        "host": host,
                        "max_concurrency": 1,
                        "min_request_interval_ms": 3000,
                        "max_pages": 10,
                        "max_kb_per_page": 1024,
                        "allow_js": False
                    }
                }
            
            return {
                "status": "ok",
                "data": dict(policy)
            }
    finally:
        conn.close()


@policies_router.post("/{host}")
async def upsert_policy(host: str, policy: DomainPolicyUpdate, admin=Depends(admin_required)):
    """Create or update domain policy"""
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            # Build update fields
            fields = []
            values = []
            
            if policy.max_concurrency is not None:
                fields.append("max_concurrency = %s")
                values.append(policy.max_concurrency)
            if policy.min_request_interval_ms is not None:
                fields.append("min_request_interval_ms = %s")
                values.append(policy.min_request_interval_ms)
            if policy.max_pages is not None:
                fields.append("max_pages = %s")
                values.append(policy.max_pages)
            if policy.max_kb_per_page is not None:
                fields.append("max_kb_per_page = %s")
                values.append(policy.max_kb_per_page)
            if policy.allow_js is not None:
                fields.append("allow_js = %s")
                values.append(policy.allow_js)
            
            fields.append("updated_at = NOW()")
            values.append(host)
            
            # Upsert
            cur.execute(f"""
                INSERT INTO domain_policies (host, {', '.join([f.split(' = ')[0] for f in fields[:-1]])})
                VALUES (%s, {', '.join(['%s'] * (len(fields) - 1))})
                ON CONFLICT (host) DO UPDATE SET
                {', '.join(fields)}
            """, [host] + values[:-1] + [values[-1]])
            
            conn.commit()
    finally:
        conn.close()
    
    return {
        "status": "ok",
        "message": f"Policy updated for {host}"
    }


# Data quality endpoints

@quality_router.get("/source/{source_id}")
async def get_source_quality(source_id: str, admin=Depends(admin_required)):
    """Get data quality report for a specific source"""
    from app.data_quality import DataQualityValidator
    
    db_url = get_db_url()
    validator = DataQualityValidator(db_url)
    
    try:
        report = validator.get_source_quality_report(source_id)
        
        # Check if report contains an error
        if isinstance(report, dict) and 'error' in report:
            return {
                "status": "error",
                "error": report['error']
            }
        
        # Validate report has required fields
        if not isinstance(report, dict) or 'source_id' not in report:
            logger.error(f"Invalid report structure: {report}")
            raise HTTPException(status_code=500, detail="Invalid quality report structure")
        
        return {
            "status": "ok",
            "data": report
        }
    except HTTPException:
        raise
    except Exception as e:
        raise _item_error("Failed to get quality report", "source", source_id, e)


@router.post("/delete-jobs-by-org")
async def delete_jobs_by_org(
    org_name: str = Query(..., description="Organization name pattern to match (e.g., 'UNDP')"),
    admin=Depends(admin_required)
):
    """
    Delete all jobs from sources matching an organization name pattern.
    Useful for cleaning up jobs when source no longer exists.
    """
    conn = None
    try:
        conn = get_db_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Find all sources matching the org name pattern
            cur.execute("""
                SELECT id::text, org_name, careers_url
                FROM sources
                WHERE org_name ILIKE %s
                OR careers_url ILIKE %s
            """, (f'%{org_name}%', f'%{org_name}%'))
            
            matching_sources = cur.fetchall()
            
            deleted_job_ids: list[str] = []
            if not matching_sources:
                # If no sources found, try to delete jobs directly by org_name
                logger.info(f"No sources found matching '{org_name}', attempting direct job deletion")
                cur.execute("""
                    UPDATE jobs
                    SET deleted_at = NOW(),
                        deleted_by = 'system',
                        deletion_reason = 'Organization cleanup: ' || %s
                    WHERE org_name ILIKE %s
                    AND deleted_at IS NULL
                    RETURNING id::text
                """, (org_name, f'%{org_name}%'))
                deleted_job_ids = [row["id"] for row in cur.fetchall()]
                jobs_deleted = len(deleted_job_ids)
                conn.commit()

                if deleted_job_ids:
                    from app.public_search_index import drop_ids_or_schedule_rebuild

                    drop_ids_or_schedule_rebuild(deleted_job_ids)
                
                return {
                    "status": "ok",
                    "data": {
                        "jobs_deleted": jobs_deleted,
                        "sources_found": 0,
                        "message": f"Soft-deleted {jobs_deleted} jobs matching org_name pattern '{org_name}'"
                    }
                }
            
            # Delete jobs from all matching sources
            total_jobs_deleted = 0
            source_ids = []
            
            for source in matching_sources:
                source_id = source['id']
                source_ids.append(source_id)
                
                cur.execute("""
                    UPDATE jobs
                    SET deleted_at = NOW(),
                        deleted_by = 'system',
                        deletion_reason = 'Organization cleanup: ' || %s
                    WHERE source_id::text = %s
                    AND deleted_at IS NULL
                    RETURNING id::text
                """, (org_name, source_id))
                batch_ids = [row["id"] for row in cur.fetchall()]
                deleted_job_ids.extend(batch_ids)
                jobs_deleted = len(batch_ids)
                total_jobs_deleted += jobs_deleted
                logger.info(f"Soft-deleted {jobs_deleted} jobs from source {source['org_name']} ({source_id})")
            
            conn.commit()

            if deleted_job_ids:
                from app.public_search_index import drop_ids_or_schedule_rebuild

                drop_ids_or_schedule_rebuild(deleted_job_ids)
            
            return {
                "status": "ok",
                "data": {
                    "jobs_deleted": total_jobs_deleted,
                    "sources_found": len(matching_sources),
                    "source_ids": source_ids,
                    "sources": [{"id": s['id'], "org_name": s['org_name'], "careers_url": s['careers_url']} for s in matching_sources],
                    "message": f"Soft-deleted {total_jobs_deleted} jobs from {len(matching_sources)} source(s) matching '{org_name}'"
                }
            }
    except HTTPException:
        raise
    except Exception as e:
        if conn is not None:
            with contextlib.suppress(psycopg2.Error):
                conn.rollback()
        raise InternalError("Failed to delete jobs", cause=e)
    finally:
        if conn is not None:
            conn.close()


@quality_router.get("/global")
async def get_global_quality(admin=Depends(admin_required)):
    """Get global data quality report across all sources"""
    try:
        from app.data_quality import DataQualityValidator
        
        db_url = get_db_url()
        validator = DataQualityValidator(db_url)
        
        report = validator.get_global_quality_report()
        return {
            "status": "ok",
            "data": report
        }
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get global quality report", cause=e)


class ApplyLinkProbeRequest(BaseModel):
    limit: int = Field(25, ge=1, le=30)
    per_host: int = Field(2, ge=1, le=5)
    delay_s: float = Field(1.0, ge=0.75, le=5.0)


@quality_router.post("/apply-link-probe")
async def apply_link_probe(request: ApplyLinkProbeRequest, admin=Depends(admin_required)):
    """Paced live probe of open Apply URLs. Persists each probed label; never expires jobs."""
    from app.apply_link_health import persist_job_link_health
    from core.apply_link_probe import (
        OPEN_JOBS_SQL,
        ProbeBusyError,
        end_probe,
        run_apply_link_probe,
        try_begin_probe,
    )

    get_db_url()
    try:
        await try_begin_probe()
    except ProbeBusyError:
        raise HTTPException(status_code=409, detail="Apply-link probe already running")

    conn = None
    try:
        conn = get_db_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(OPEN_JOBS_SQL)
            rows = list(cur.fetchall())

        def write_health(job_id: str, label: str) -> None:
            with conn.cursor() as cur:
                persist_job_link_health(cur, job_id, label)
            conn.commit()

        report = await run_apply_link_probe(
            rows,
            limit=request.limit,
            per_host=request.per_host,
            delay_s=request.delay_s,
            write_health=write_health,
        )
        return {"status": "ok", **report}
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Apply-link probe failed", cause=e)
    finally:
        if conn is not None:
            conn.close()
        await end_probe()


# Crawl analytics endpoints

@router.get("/analytics/overview")
async def get_crawl_analytics_overview(admin=Depends(admin_required)):
    """Get overview of crawl analytics"""
    conn = None
    try:
        conn = get_db_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Overall statistics
            cur.execute("""
                SELECT 
                    COUNT(DISTINCT source_id) as total_sources,
                    COUNT(*) as total_crawls,
                    SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) as successful_crawls,
                    SUM(CASE WHEN status = 'fail' THEN 1 ELSE 0 END) as failed_crawls,
                    SUM(CASE WHEN status = 'warn' THEN 1 ELSE 0 END) as warning_crawls,
                    AVG(duration_ms) as avg_duration_ms,
                    SUM(found) as total_jobs_found,
                    SUM(inserted) as total_jobs_inserted,
                    SUM(updated) as total_jobs_updated
                FROM crawl_logs
                WHERE ran_at >= NOW() - INTERVAL '7 days'
            """)
            week_stats = cur.fetchone()
            
            cur.execute("""
                SELECT 
                    COUNT(DISTINCT source_id) as total_sources,
                    COUNT(*) as total_crawls,
                    SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) as successful_crawls,
                    SUM(CASE WHEN status = 'fail' THEN 1 ELSE 0 END) as failed_crawls,
                    SUM(CASE WHEN status = 'warn' THEN 1 ELSE 0 END) as warning_crawls,
                    AVG(duration_ms) as avg_duration_ms,
                    SUM(found) as total_jobs_found,
                    SUM(inserted) as total_jobs_inserted,
                    SUM(updated) as total_jobs_updated
                FROM crawl_logs
                WHERE ran_at >= NOW() - INTERVAL '30 days'
            """)
            month_stats = cur.fetchone()
            
            # Success rate trends (daily for last 7 days)
            cur.execute("""
                SELECT 
                    DATE(ran_at) as date,
                    COUNT(*) as total_crawls,
                    SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) as successful_crawls,
                    SUM(CASE WHEN status = 'fail' THEN 1 ELSE 0 END) as failed_crawls
                FROM crawl_logs
                WHERE ran_at >= NOW() - INTERVAL '7 days'
                GROUP BY DATE(ran_at)
                ORDER BY date DESC
            """)
            daily_trends = cur.fetchall()
            
            # Top sources by activity
            cur.execute("""
                SELECT 
                    s.id,
                    s.org_name,
                    COUNT(*) as crawl_count,
                    SUM(l.found) as total_jobs_found,
                    SUM(l.inserted + l.updated) as total_changes,
                    AVG(l.duration_ms) as avg_duration_ms,
                    SUM(CASE WHEN l.status = 'ok' THEN 1 ELSE 0 END)::float / COUNT(*) * 100 as success_rate
                FROM crawl_logs l
                JOIN sources s ON s.id = l.source_id
                WHERE l.ran_at >= NOW() - INTERVAL '7 days'
                GROUP BY s.id, s.org_name
                ORDER BY total_changes DESC
                LIMIT 10
            """)
            top_sources = cur.fetchall()
            
            # Safely convert week_stats and month_stats to dicts with defaults
            def safe_dict(row, defaults):
                if not row:
                    return defaults
                result = dict(row)
                for key, default_val in defaults.items():
                    if result.get(key) is None:
                        result[key] = default_val
                return result
            
            default_stats = {
                "total_sources": 0,
                "total_crawls": 0,
                "successful_crawls": 0,
                "failed_crawls": 0,
                "warning_crawls": 0,
                "avg_duration_ms": 0,
                "total_jobs_found": 0,
                "total_jobs_inserted": 0,
                "total_jobs_updated": 0
            }
            
            return {
                "status": "ok",
                "data": {
                    "last_7_days": safe_dict(week_stats, default_stats),
                    "last_30_days": safe_dict(month_stats, default_stats),
                    "daily_trends": [
                        {
                            "date": trend['date'].isoformat() if trend.get('date') else None,
                            "total_crawls": trend.get('total_crawls', 0) or 0,
                            "successful_crawls": trend.get('successful_crawls', 0) or 0,
                            "failed_crawls": trend.get('failed_crawls', 0) or 0,
                            "success_rate": round((trend.get('successful_crawls', 0) / trend.get('total_crawls', 1) * 100) if trend.get('total_crawls', 0) > 0 else 0, 2)
                        }
                        for trend in (daily_trends or [])
                    ],
                    "top_sources": [
                        {
                            "source_id": str(source.get('id', '')),
                            "org_name": source.get('org_name') or 'Unknown',
                            "crawl_count": source.get('crawl_count', 0) or 0,
                            "total_jobs_found": source.get('total_jobs_found', 0) or 0,
                            "total_changes": source.get('total_changes', 0) or 0,
                            "avg_duration_ms": round(float(source.get('avg_duration_ms', 0) or 0), 2),
                            "success_rate": round(float(source.get('success_rate', 0) or 0), 2)
                        }
                        for source in (top_sources or [])
                    ]
                }
            }
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get analytics", cause=e)
    finally:
        if conn is not None:
            conn.close()


@router.get("/analytics/source/{source_id}")
async def get_source_analytics(source_id: str, admin=Depends(admin_required)):
    """Get analytics for a specific source"""
    conn = None
    try:
        conn = get_db_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Get source info
            cur.execute("""
                SELECT id, org_name, careers_url, org_type, status,
                       last_crawled_at, last_crawl_status, consecutive_failures,
                       consecutive_nochange, crawl_frequency_days
                FROM sources
                WHERE id::text = %s
            """, (source_id,))
            source = cur.fetchone()
            
            if not source:
                raise HTTPException(status_code=404, detail="Source not found")
            
            # Get health score
            from app.source_health import SourceHealthScorer
            scorer = SourceHealthScorer(get_db_url())
            health = scorer.calculate_health_score(source_id, dict(source))
            
            # Get crawl history
            cur.execute("""
                SELECT 
                    ran_at, status, message, duration_ms,
                    found, inserted, updated, skipped
                FROM crawl_logs
                WHERE source_id::text = %s
                ORDER BY ran_at DESC
                LIMIT 20
            """, (source_id,))
            crawl_history = cur.fetchall()
            
            # Get statistics
            cur.execute("""
                SELECT 
                    COUNT(*) as total_crawls,
                    SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) as successful_crawls,
                    SUM(CASE WHEN status = 'fail' THEN 1 ELSE 0 END) as failed_crawls,
                    AVG(duration_ms) as avg_duration_ms,
                    SUM(found) as total_jobs_found,
                    SUM(inserted) as total_jobs_inserted,
                    SUM(updated) as total_jobs_updated,
                    MIN(ran_at) as first_crawl,
                    MAX(ran_at) as last_crawl
                FROM crawl_logs
                WHERE source_id::text = %s
            """, (source_id,))
            stats = cur.fetchone()
            
            return {
                "status": "ok",
                "data": {
                    "source": {
                        "id": str(source['id']),
                        "org_name": source['org_name'],
                        "careers_url": source['careers_url'],
                        "org_type": source['org_type'],
                        "status": source['status'],
                        "last_crawled_at": source['last_crawled_at'].isoformat() if source['last_crawled_at'] else None,
                        "last_crawl_status": source['last_crawl_status'],
                        "consecutive_failures": source['consecutive_failures'],
                        "consecutive_nochange": source['consecutive_nochange']
                    },
                    "health": health,
                    "statistics": dict(stats) if stats else {},
                    "recent_crawls": [
                        {
                            "ran_at": crawl['ran_at'].isoformat() if crawl['ran_at'] else None,
                            "status": crawl['status'],
                            "message": crawl['message'],
                            "duration_ms": crawl['duration_ms'],
                            "found": crawl['found'],
                            "inserted": crawl['inserted'],
                            "updated": crawl['updated'],
                            "skipped": crawl['skipped']
                        }
                        for crawl in crawl_history
                    ]
                }
            }
    except HTTPException:
        raise
    except Exception as e:
        raise _item_error("Failed to get source analytics", "source", source_id, e)
    finally:
        if conn is not None:
            conn.close()


@router.post("/run-migration")
async def run_deletion_migration(admin: str = Depends(admin_required)):
    """Runtime schema changes from this request are disabled."""
    logger.info("Rejected runtime schema migration request from %s", admin)
    raise HTTPException(
        status_code=410,
        detail="Runtime schema migration is disabled",
    )


# Link validation endpoints

MAX_LINKS_PER_REQUEST = 100
MAX_LINK_LENGTH = 2048
MAX_JOB_ID_LENGTH = 64  # job IDs are 36-character UUIDs

JobId = Annotated[str, StringConstraints(max_length=MAX_JOB_ID_LENGTH)]


class ValidateLinksRequest(BaseModel):
    job_ids: Optional[List[JobId]] = Field(None, max_length=MAX_LINKS_PER_REQUEST)
    urls: Optional[List[Annotated[str, StringConstraints(max_length=MAX_LINK_LENGTH)]]] = Field(
        None, max_length=MAX_LINKS_PER_REQUEST
    )
    use_cache: bool = True


@link_validation_router.post("/validate")
async def validate_links(request: ValidateLinksRequest, admin=Depends(admin_required)):
    """
    Validate apply URLs for jobs or specific URLs.
    
    Args:
        job_ids: List of job IDs to validate (validates their apply_url)
        urls: List of URLs to validate directly
        use_cache: Whether to use cached results (default: True)
    
    Returns:
        Validation results for each URL
    """
    db_url = get_db_url()
    
    try:
        from core.link_validator import get_link_validator
        link_validator = get_link_validator(db_url)
        
        urls_to_validate = []
        
        # Get URLs from job_ids if provided
        if request.job_ids:
            conn = get_db_conn()
            try:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    placeholders = ','.join(['%s'] * len(request.job_ids))
                    cur.execute(f"""
                        SELECT DISTINCT apply_url
                        FROM jobs
                        WHERE id::text = ANY(ARRAY[{placeholders}]::text[])
                        AND apply_url IS NOT NULL
                        AND deleted_at IS NULL
                    """, request.job_ids)
                    
                    for row in cur.fetchall():
                        if row['apply_url']:
                            urls_to_validate.append(row['apply_url'])
            finally:
                conn.close()
        
        # Add direct URLs if provided
        if request.urls:
            urls_to_validate.extend(request.urls)
        
        if not urls_to_validate:
            return {
                "status": "ok",
                "message": "No URLs to validate",
                "results": {}
            }
        
        # Validate URLs
        results = await link_validator.validate_batch(
            urls_to_validate,
            use_cache=request.use_cache,
            max_concurrent=10
        )
        
        # Count valid/invalid
        valid_count = sum(1 for r in results.values() if r.get('valid', False))
        invalid_count = len(results) - valid_count
        
        return {
            "status": "ok",
            "total": len(results),
            "valid": valid_count,
            "invalid": invalid_count,
            "results": results
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Link validation failed", cause=e)


@link_validation_router.get("/stats")
async def get_validation_stats(
    job_ids: Optional[str] = Query(
        None, description="Comma-separated job IDs",
        max_length=MAX_LINKS_PER_REQUEST * (MAX_JOB_ID_LENGTH + 1),
    ),
    admin=Depends(admin_required)
):
    """
    Get link validation statistics.
    
    Args:
        job_ids: Optional comma-separated list of job IDs to filter by
    
    Returns:
        Validation statistics
    """
    job_id_list = None
    if job_ids:
        job_id_list = [jid.strip() for jid in job_ids.split(',') if jid.strip()]
        if len(job_id_list) > MAX_LINKS_PER_REQUEST:
            raise HTTPException(status_code=422,
                                detail=f"At most {MAX_LINKS_PER_REQUEST} job IDs")
        if any(len(jid) > MAX_JOB_ID_LENGTH for jid in job_id_list):
            raise HTTPException(status_code=422,
                                detail=f"Each job ID is at most {MAX_JOB_ID_LENGTH} characters")

    db_url = get_db_url()
    
    try:
        from core.link_validator import get_link_validator
        link_validator = get_link_validator(db_url)
        
        stats = link_validator.get_validation_stats(job_id_list)
        
        return {
            "status": "ok",
            "data": stats
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get stats", cause=e)


@link_validation_router.post("/validate-job/{job_id}")
async def validate_job_link(job_id: str, admin=Depends(admin_required)):
    """
    Validate apply URL for a specific job.
    
    Args:
        job_id: Job ID to validate
    
    Returns:
        Validation result
    """
    db_url = get_db_url()
    
    try:
        # Get job's apply_url
        conn = get_db_conn()
        apply_url = None
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT apply_url
                    FROM jobs
                    WHERE id::text = %s
                    AND deleted_at IS NULL
                """, (job_id,))
                
                row = cur.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Job not found")
                
                apply_url = row['apply_url']
        finally:
            conn.close()
        
        if not apply_url:
            return {
                "status": "ok",
                "message": "Job has no apply URL",
                "result": None
            }
        
        # Validate URL
        from core.link_validator import get_link_validator
        link_validator = get_link_validator(db_url)
        
        result = await link_validator.validate_url(apply_url, use_cache=True)
        
        return {
            "status": "ok",
            "job_id": job_id,
            "apply_url": apply_url,
            "result": result
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise _item_error("Link validation failed", "job", job_id, e)


@meilisearch_router.post("/sync")
async def sync_meilisearch(execute: bool = False, admin=Depends(admin_required)):
    """
    Sync Meilisearch with database - remove orphaned job IDs.
    
    Args:
        execute: If True, actually delete orphaned jobs. If False, dry-run mode.
    
    Returns:
        Sync results
    """
    try:
        import meilisearch
        
        # Get Meilisearch config
        meili_host = os.getenv("MEILISEARCH_URL") or os.getenv("MEILI_HOST")
        meili_key = os.getenv("MEILISEARCH_KEY") or os.getenv("MEILI_API_KEY") or os.getenv("MEILI_MASTER_KEY")
        meili_index_name = os.getenv("MEILI_JOBS_INDEX", "jobs_index")
        
        if not meili_host or not meili_key:
            raise HTTPException(status_code=400, detail="Meilisearch not configured")
        
        # Connect to Meilisearch
        client = meilisearch.Client(meili_host, meili_key)
        index = client.index(meili_index_name)
        
        # Get all job IDs from Meilisearch
        logger.info("Fetching all job IDs from Meilisearch...")
        meili_jobs = index.get_documents({"limit": 10000})
        meili_ids = {job['id'] for job in meili_jobs.get('results', [])}
        logger.info(f"Found {len(meili_ids)} jobs in Meilisearch")
        
        # Get all job IDs from database
        logger.info("Fetching all job IDs from database...")
        conn = get_db_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT id::text FROM jobs")
                db_ids = {row['id'] for row in cur.fetchall()}
            logger.info(f"Found {len(db_ids)} jobs in database")
        finally:
            conn.close()
        
        # Find orphaned IDs
        orphaned_ids = meili_ids - db_ids
        logger.info(f"Found {len(orphaned_ids)} orphaned job IDs in Meilisearch")
        
        if not orphaned_ids:
            return {
                "status": "ok",
                "message": "Meilisearch is in sync with database",
                "meilisearch_count": len(meili_ids),
                "database_count": len(db_ids),
                "orphaned_count": 0,
                "deleted_count": 0,
                "dry_run": not execute
            }
        
        # Show sample
        sample = list(orphaned_ids)[:10]
        
        if not execute:
            return {
                "status": "ok",
                "message": f"DRY RUN: Would delete {len(orphaned_ids)} orphaned jobs",
                "meilisearch_count": len(meili_ids),
                "database_count": len(db_ids),
                "orphaned_count": len(orphaned_ids),
                "sample_orphaned_ids": sample,
                "deleted_count": 0,
                "dry_run": True
            }
        
        # Actually delete orphaned jobs
        orphaned_list = list(orphaned_ids)
        deleted_count = 0
        
        for i in range(0, len(orphaned_list), 100):
            batch = orphaned_list[i:i+100]
            try:
                index.delete_documents(batch)
                deleted_count += len(batch)
                logger.info(f"Deleted batch {i//100 + 1}: {len(batch)} jobs (total: {deleted_count}/{len(orphaned_list)})")
            except Exception as e:
                logger.error(f"Failed to delete batch: {e}")
        
        return {
            "status": "ok",
            "message": f"Successfully deleted {deleted_count} orphaned jobs from Meilisearch",
            "meilisearch_count": len(meili_ids),
            "database_count": len(db_ids),
            "orphaned_count": len(orphaned_ids),
            "deleted_count": deleted_count,
            "dry_run": False
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Meilisearch sync failed", cause=e)


# Observability endpoints (Phase 2)

@observability_router.get("/coverage")
async def get_coverage_stats(
    source_id: Optional[str] = Query(None, description="Filter by source ID"),
    hours: int = Query(24, description="Hours to look back"),
    admin=Depends(admin_required)
):
    """Get coverage statistics comparing discovered URLs vs inserted rows"""
    try:
        from core.coverage_monitor import CoverageMonitor
        db_url = get_db_url()
        monitor = CoverageMonitor(db_url)
        stats = monitor.get_coverage_stats(source_id=source_id, hours=hours)
        return {"status": "ok", "data": stats}
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get coverage stats", cause=e)


@observability_router.get("/coverage/sources")
async def get_source_coverage(
    limit: int = Query(50, description="Maximum number of sources"),
    admin=Depends(admin_required)
):
    """Get coverage statistics per source"""
    try:
        from core.coverage_monitor import CoverageMonitor
        db_url = get_db_url()
        monitor = CoverageMonitor(db_url)
        sources = monitor.get_source_coverage(limit=limit)
        return {"status": "ok", "data": sources}
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get source coverage", cause=e)


@observability_router.get("/coverage/issues")
async def get_coverage_issues(
    threshold: float = Query(5.0, description="Mismatch threshold percentage"),
    admin=Depends(admin_required)
):
    """Flag sources with coverage issues"""
    try:
        from core.coverage_monitor import CoverageMonitor
        db_url = get_db_url()
        monitor = CoverageMonitor(db_url)
        flagged = monitor.flag_sources_with_issues(mismatch_threshold=threshold)
        return {"status": "ok", "data": flagged, "count": len(flagged)}
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get coverage issues", cause=e)


@observability_router.get("/extraction/stats")
async def get_extraction_stats(
    source_id: Optional[str] = Query(None, description="Filter by source ID"),
    hours: int = Query(24, description="Hours to look back"),
    admin=Depends(admin_required)
):
    """Get extraction statistics"""
    try:
        from core.extraction_logger import ExtractionLogger
        db_url = get_db_url()
        logger_instance = ExtractionLogger(db_url)
        stats = logger_instance.get_extraction_stats(source_id=source_id, hours=hours)
        return {"status": "ok", "data": stats}
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get extraction stats", cause=e)


@router.post("/backfill-quality-scores")
async def backfill_quality_scores(
    request: BackfillQualityScoresRequest = BackfillQualityScoresRequest(),
    admin=Depends(admin_required)
):
    """Backfill quality scores for existing jobs that don't have scores"""
    limit = request.limit
    dry_run = request.dry_run
    
    try:
        import sys
        from pathlib import Path
        import os
        import psycopg2
        from psycopg2.extras import RealDictCursor
        import json
        
        # Get database URL
        db_url = get_db_url()
        
        # Initialize quality scorer
        from core.data_quality import get_quality_scorer
        scorer = get_quality_scorer()
        
        # Connect to database
        conn = psycopg2.connect(db_url)
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Find jobs without quality scores
        cur.execute("""
            SELECT id, title, apply_url, location_raw, deadline, 
                   org_name, description_snippet, country, country_iso, city,
                   latitude, longitude, is_remote
            FROM jobs
            WHERE quality_score IS NULL
            AND status = 'active'
            AND deleted_at IS NULL
            ORDER BY created_at DESC
            LIMIT %s
        """, (limit,))
        
        jobs = cur.fetchall()
        total_jobs = len(jobs)
        
        if total_jobs == 0:
            cur.close()
            conn.close()
            return {
                "status": "ok",
                "message": "No jobs need quality scores",
                "updated": 0,
                "total": 0
            }
        
        updated = 0
        errors = []
        
        for job in jobs:
            try:
                # Convert to dict format expected by scorer
                job_dict = {
                    'title': job.get('title', ''),
                    'apply_url': job.get('apply_url', ''),
                    'location_raw': job.get('location_raw', ''),
                    'deadline': str(job.get('deadline')) if job.get('deadline') else None,
                    'org_name': job.get('org_name', ''),
                    'description_snippet': job.get('description_snippet', ''),
                    'country': job.get('country', ''),
                    'country_iso': job.get('country_iso', ''),
                    'city': job.get('city', ''),
                    'latitude': job.get('latitude'),
                    'longitude': job.get('longitude'),
                    'is_remote': job.get('is_remote', False)
                }
                
                # Score the job
                result = scorer.score_job(job_dict)
                
                if not dry_run:
                    # Update job with quality score
                    cur.execute("""
                        UPDATE jobs
                        SET quality_score = %s,
                            quality_grade = %s,
                            quality_factors = %s::jsonb,
                            quality_issues = %s,
                            needs_review = %s,
                            quality_scored_at = NOW()
                        WHERE id = %s
                    """, (
                        result['score'],
                        result['grade'],
                        json.dumps(result['factors']),
                        result['issues'],
                        result['needs_review'],
                        job['id']
                    ))
                    updated += 1
                else:
                    updated += 1
                
            except Exception as e:
                logger.error("[crawler_admin] Could not score job %r: %s",
                             job.get('id'), redact_exception(e))
                errors.append(f"Job {job.get('id')}: could not be scored")
                continue
        
        if not dry_run:
            conn.commit()
        
        cur.close()
        conn.close()
        
        message = f"Updated {updated} jobs with quality scores" if not dry_run else f"Would update {updated} jobs with quality scores"
        
        return {
            "status": "ok",
            "message": message,
            "updated": updated,
            "total": total_jobs,
            "dry_run": dry_run,
            "errors": errors[:10] if errors else []  # Return first 10 errors
        }
        
    except HTTPException:
        raise
    except psycopg2.Error as e:
        raise InternalError("Database error", cause=e)
    except Exception as e:
        raise InternalError("Failed to backfill quality scores", cause=e)
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()


@observability_router.get("/failed-inserts")
async def get_failed_inserts(
    source_id: Optional[str] = Query(None, description="Filter by source ID"),
    limit: int = Query(50, description="Maximum number of results"),
    unresolved_only: bool = Query(True, description="Only return unresolved failures"),
    operation: Optional[str] = Query(None, description="Filter by operation type (validation, insert, etc.)"),
    admin=Depends(admin_required)
):
    """Get failed insert logs (including validation errors)"""
    try:
        from core.extraction_logger import ExtractionLogger
        db_url = get_db_url()
        logger_instance = ExtractionLogger(db_url)
        failed = logger_instance.get_failed_inserts(
            source_id=source_id,
            limit=limit,
            unresolved_only=unresolved_only
        )
        
        # Filter by operation if specified
        if operation:
            failed = [f for f in failed if f.get('operation') == operation]
        
        return {"status": "ok", "data": failed, "count": len(failed)}
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get failed inserts", cause=e)


@observability_router.get("/test")
async def test_observability(admin=Depends(admin_required)):
    """Test endpoint to verify observability router is working"""
    return {"status": "ok", "message": "Observability router is working"}

@observability_router.get("/validation-errors")
async def get_validation_errors(
    source_id: Optional[str] = Query(None, description="Filter by source ID"),
    limit: int = Query(50, description="Maximum number of results"),
    unresolved_only: bool = Query(True, description="Only return unresolved failures"),
    admin=Depends(admin_required)
):
    """Get validation errors from failed_inserts table"""
    try:
        from core.extraction_logger import ExtractionLogger
        db_url = get_db_url()
        logger_instance = ExtractionLogger(db_url)
        
        # Get validation errors (operation='validation')
        failed = logger_instance.get_failed_inserts(
            source_id=source_id,
            limit=limit,
            unresolved_only=unresolved_only,
            operation='validation'  # Filter specifically for validation errors
        )
        
        return {
            "status": "ok",
            "data": failed,
            "count": len(failed),
            "message": f"Found {len(failed)} validation errors"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise InternalError("Failed to get validation errors", cause=e)
