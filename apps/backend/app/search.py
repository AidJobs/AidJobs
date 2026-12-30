import uuid
import logging
import time
import asyncio
from typing import Any, Optional, TYPE_CHECKING

from app.db_config import db_config
from app.db_health import KEEPALIVES, fresh_login, log_cause
from app.log_safety import current_request_id, redact_exception
from app.analytics import analytics_tracker
from contracts.open_job import open_jobs_sql, server_today

if TYPE_CHECKING:
    import psycopg2
    from psycopg2.extras import RealDictCursor
else:
    try:
        import psycopg2
        from psycopg2.extras import RealDictCursor
    except ImportError:
        psycopg2 = None  # type: ignore[assignment]
        RealDictCursor = None  # type: ignore[assignment,misc]

logger = logging.getLogger(__name__)

DB_UNAVAILABLE = "Database unavailable"

# The admin dashboard's database status (four counting queries).
ADMIN_STATUS_CONNECT_TIMEOUT_SECONDS = 5
ADMIN_STATUS_STATEMENT_TIMEOUT_MS = 10000
ADMIN_STATUS_TIMEOUT_SECONDS = 20.0

# Public single-job DB work (UX-11 / stage 7 follow-up).
PUBLIC_DB_TIMEOUT_SECONDS = 30.0

# PR #50's helper now lives in app.log_safety, with the same markers.
_redacted = redact_exception


class SearchService:
    def __init__(self):
        self.db_enabled = self._is_db_enabled()

    def _is_db_enabled(self) -> bool:
        return db_config.is_db_enabled

    async def search_query(
        self,
        q: Optional[str] = None,
        page: int = 1,
        size: int = 20,
        sort: Optional[str] = None,
        country: Optional[str | list[str]] = None,
        view: Optional[str] = None,
        # UX-11 PublicSite discovery. Every request is answered by the in-memory index;
        # ``discovery`` is still accepted from the website.
        discovery: bool = False,
        org: Optional[list[str]] = None,
        deadline: Optional[list[str]] = None,
        sector: Optional[list[str]] = None,
        contract: Optional[list[str]] = None,
        level: Optional[list[str]] = None,
        open_to: Optional[list[str]] = None,
        work: Optional[list[str]] = None,
        language: Optional[list[str]] = None,
        day: Optional[str] = None,
        mention: Optional[list[str]] = None,
        today: Optional[str] = None,
        facets: bool = False,
        facet_skip: Optional[list[str]] = None,
        include_open_count: bool = False,
    ) -> dict[str, Any]:
        start_time = time.time()
        request_id = current_request_id() or str(uuid.uuid4())

        page = max(1, page)
        size = max(1, min(100, size))

        country_list: Optional[list[str]]
        if country is None:
            country_list = None
        elif isinstance(country, list):
            country_list = [c for c in country if c]
        else:
            country_list = [country] if country else None

        from app.public_search_index import DiscoveryFilters, query_discovery

        filters = DiscoveryFilters(
            q=q,
            orgs=org,
            countries=country_list,
            deadlines=deadline,
            sectors=sector,
            contract=contract,
            level=level,
            open_to=open_to,
            work=work,
            language=language,
            day=day,
            mentions=mention,
            today=today,
            sort=sort,
            facet_skip=facet_skip,
            include_facets=facets,
            include_open_count=include_open_count,
        )
        try:
            data = await asyncio.to_thread(
                query_discovery,
                filters,
                page=page,
                size=size,
                view=view,
            )
        except Exception as exc:
            logger.error(
                "public search index query failed: %s",
                redact_exception(exc),
            )
            # Do not look like an empty catalogue — clients must not treat this as "0 open jobs".
            return {
                "status": "error",
                "data": {
                    "items": [],
                    "total": 0,
                    "page": page,
                    "size": size,
                    "source": "none",
                },
                "error": "Search temporarily unavailable",
                "request_id": request_id,
            }
        latency_ms = (time.time() - start_time) * 1000
        analytics_tracker.track_search(
            query=q,
            filters={
                "org": org,
                "country": country_list,
                "deadline": deadline,
                "sector": sector,
                "discovery": True,
            },
            source="index",
            total_results=data.get("total", 0),
            latency_ms=latency_ms,
            page=page,
            size=size,
        )
        return {
            "status": "ok",
            "data": data,
            "error": None,
            "request_id": request_id,
        }

    _JOB_BY_ID_COLUMNS = """
        id, org_name, title, location_raw, country_iso,
        level_norm, career_type, work_modality, org_type,
        international_eligible, deadline, apply_url,
        last_seen_at, mission_tags, benefits, policy_flags,
        description_snippet, description, posted_on, created_at,
        locations, is_remote, contract_type, salary_range_text,
        advert_language, status, expired_at, deleted_at,
        source_id::text AS source_id
    """
    _JOB_BY_ID_D7_COLUMNS = ", first_seen_at, working_end_at"

    @staticmethod
    def _job_by_id_select_list(cursor) -> str:
        """Base job columns; D-7 dates only when the W-69 migration is applied. With the
        per-job rule on, last_seen_at is the later of the sighting and the confirmation."""
        from contracts import job_check_mode
        from contracts.d7 import d7_columns_ready

        cols = SearchService._JOB_BY_ID_COLUMNS
        if job_check_mode.rule_switched_on():
            confirmed = job_check_mode.confirmed_at_sql("")
            cols = cols.replace("last_seen_at", f"{confirmed} AS last_seen_at")
        if d7_columns_ready(cursor):
            return cols.rstrip() + SearchService._JOB_BY_ID_D7_COLUMNS
        return cols

    @staticmethod
    def _serialize_job_row(row: dict[str, Any]) -> dict[str, Any]:
        """Public-safe job dict: dates as ISO strings, id as str; no raw_metadata."""
        job = dict(row)
        for key in (
            "deadline",
            "last_seen_at",
            "posted_on",
            "created_at",
            "first_seen_at",
            "expired_at",
            "deleted_at",
        ):
            value = job.get(key)
            if value is not None and hasattr(value, "isoformat"):
                job[key] = value.isoformat()
        if "working_end_at" in job:
            # Our own working end is never public; the key stays for older readers.
            job["working_end_at"] = None
        if job.get("id") is not None:
            job["id"] = str(job["id"])
        if isinstance(job.get("locations"), list):
            job["locations"] = [str(x) for x in job["locations"] if x is not None]
        return job

    def _attach_facts_safe(self, job: dict[str, Any], job_id: str) -> None:
        try:
            from app.title_facts_cache import attach_facts

            attach_facts(job)
        except Exception:
            logger.exception("title facts attach failed for job %s", job_id)

    async def get_job_by_id(self, job_id: str) -> dict[str, Any]:
        """Public single-job lookup (open jobs only).

        Never returns `raw_metadata` or internal `_` keys (W-22). Soft-deleted and
        closed/expired rows answer 404; admin inspection uses admin routes. DB work
        runs off the event loop (UX-11 / stage 7).

        Raises JobLookupUnavailable on timeout or DB/pool failure (route → 503, T6-01).
        Returns None when the job is missing or not open (route → 404).
        """
        from app.errors import JobLookupUnavailable

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._get_job_by_id_sync, job_id),
                timeout=PUBLIC_DB_TIMEOUT_SECONDS,
            )
        except JobLookupUnavailable:
            raise
        except asyncio.TimeoutError:
            logger.error("Single-job lookup timed out after %s s", PUBLIC_DB_TIMEOUT_SECONDS)
            raise JobLookupUnavailable("single-job lookup timed out") from None
        except Exception as e:
            logger.error("Single-job lookup worker failed: %s", redact_exception(e))
            raise JobLookupUnavailable("single-job lookup worker failed") from e

    def _get_job_by_id_sync(self, job_id: str) -> Optional[dict[str, Any]]:
        from app.errors import JobLookupUnavailable
        from app.public_job import is_open_job

        if self.db_enabled and psycopg2:
            conn_params = db_config.get_connection_params()
            if conn_params:
                conn = None
                try:
                    conn = psycopg2.connect(**conn_params, connect_timeout=1)
                    cursor = conn.cursor(cursor_factory=RealDictCursor)
                    columns = self._job_by_id_select_list(cursor)
                    cursor.execute(
                        f"""
                        SELECT {columns}
                        FROM jobs
                        WHERE id = %s
                        """,
                        (job_id,),
                    )
                    row = cursor.fetchone()
                    cursor.close()
                    conn.close()
                    conn = None
                    if row:
                        job = self._serialize_job_row(row)
                        if not is_open_job(job, today=server_today()):
                            return None
                        self._attach_facts_safe(job, job_id)
                        return {
                            "status": "ok",
                            "data": job,
                            "source": "db",
                        }
                    return None
                except Exception as e:
                    logger.error(f"Database job lookup error: {redact_exception(e)}")
                    # Fail closed for the public surface (503, T6-01).
                    raise JobLookupUnavailable("database job lookup failed") from e
                finally:
                    if conn:
                        conn.close()

        return None

    async def get_public_job_by_id(self, job_id: str) -> Optional[dict[str, Any]]:
        """Public job page payload (UX-24).

        Returns None when the id is unknown or soft-deleted (404).
        Returns lifecycle "gone" when the job closed more than 30 days ago (410).
        Open and recently closed jobs return lifecycle "open" or "closed" with data.
        Raises JobLookupUnavailable on timeout or DB/pool failure (route → 503, T6-01).
        DB work runs off the event loop (UX-11 / stage 7).
        """
        from app.errors import JobLookupUnavailable

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._get_public_job_by_id_sync, job_id),
                timeout=PUBLIC_DB_TIMEOUT_SECONDS,
            )
        except JobLookupUnavailable:
            raise
        except asyncio.TimeoutError:
            logger.error("Public job lookup timed out after %s s", PUBLIC_DB_TIMEOUT_SECONDS)
            raise JobLookupUnavailable("public job lookup timed out") from None
        except Exception as e:
            logger.error("Public job lookup worker failed: %s", redact_exception(e))
            raise JobLookupUnavailable("public job lookup worker failed") from e

    def _get_public_job_by_id_sync(self, job_id: str) -> Optional[dict[str, Any]]:
        from app.errors import JobLookupUnavailable
        from app.public_job import CLOSED_GRACE_DAYS, public_job_lifecycle, public_job_payload

        if not self.db_enabled or not psycopg2:
            raise JobLookupUnavailable("public job lookup: database not configured")
        conn_params = db_config.get_connection_params()
        if not conn_params:
            raise JobLookupUnavailable("public job lookup: database not configured")
        conn = None
        try:
            conn = psycopg2.connect(**conn_params, connect_timeout=1)
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            columns = self._job_by_id_select_list(cursor)
            cursor.execute(
                f"""
                SELECT {columns}
                FROM jobs
                WHERE id = %s
                """,
                (job_id,),
            )
            row = cursor.fetchone()
            cursor.close()
        except Exception as e:
            logger.error(f"Public job lookup error: {redact_exception(e)}")
            raise JobLookupUnavailable("public job lookup database error") from e
        finally:
            if conn:
                conn.close()

        if not row:
            return None

        job = self._serialize_job_row(row)
        if job.get("deleted_at"):
            return None

        lifecycle = public_job_lifecycle(job)
        if lifecycle == "gone":
            return {
                "status": "ok",
                "lifecycle": "gone",
                "data": None,
                "grace_days": CLOSED_GRACE_DAYS,
                "source": "db",
            }

        self._attach_facts_safe(job, job_id)
        return {
            "status": "ok",
            "lifecycle": lifecycle,
            "data": public_job_payload(job),
            "grace_days": CLOSED_GRACE_DAYS,
            "source": "db",
        }
    
    async def get_db_status(self) -> dict[str, Any]:
        """Row counts and open jobs per source, for the admin dashboard only (stage 7).

        The queries run on a worker thread, so the event loop keeps answering meanwhile.
        """
        if not self.db_enabled:
            return {
                "ok": False,
                "error": "Database not configured"
            }
        
        if not psycopg2:
            return {
                "ok": False,
                "error": "psycopg2 not installed"
            }
        
        try:
            return await asyncio.wait_for(asyncio.to_thread(self._read_db_status),
                                          timeout=ADMIN_STATUS_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            logger.error("Database status check timed out after %s s", ADMIN_STATUS_TIMEOUT_SECONDS)
        except Exception as e:
            logger.error("Database status check failed: %s", log_cause(e))
        return {
            "ok": False,
            "error": DB_UNAVAILABLE
        }

    def _read_db_status(self) -> dict[str, Any]:
        """Blocking; runs on a worker thread."""
        conn = None
        cursor = None
        
        try:
            conn_params = db_config.get_connection_params()
            if not conn_params:
                # A malformed database URL: the same answer as before phase 1 (PR #50's message).
                return {
                    "ok": False,
                    "error": DB_UNAVAILABLE
                }
            
            conn = psycopg2.connect(**conn_params, connect_timeout=ADMIN_STATUS_CONNECT_TIMEOUT_SECONDS,
                                    **KEEPALIVES, **fresh_login())
            
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            # LOCAL: the setting ends with this transaction, so it never reaches a pooled session.
            cursor.execute(f"SET LOCAL statement_timeout = {int(ADMIN_STATUS_STATEMENT_TIMEOUT_MS)}")
            
            # Get row counts for jobs and sources tables
            cursor.execute("SELECT COUNT(*) as count FROM jobs")
            jobs_count = cursor.fetchone()['count']
            
            # Get count of active jobs (what's visible on frontend) - exclude expired
            cursor.execute(f"""
                SELECT COUNT(*) as count 
                FROM jobs 
                WHERE {open_jobs_sql()}
            """)
            active_jobs_count = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) as count FROM sources")
            sources_count = cursor.fetchone()['count']
            
            # Get job counts by source for breakdown (only active, non-expired jobs, what's visible on frontend)
            cursor.execute(f"""
                SELECT 
                    s.id::text as source_id,
                    s.org_name,
                    COUNT(j.id) as job_count
                FROM sources s
                LEFT JOIN jobs j ON j.source_id = s.id 
                    AND {open_jobs_sql("j")}
                GROUP BY s.id, s.org_name
                ORDER BY job_count DESC, s.org_name
            """)
            source_breakdown = [
                {
                    "source_id": row['source_id'],
                    "org_name": row['org_name'],
                    "job_count": row['job_count']
                }
                for row in cursor.fetchall()
            ]
            
            return {
                "ok": True,
                "row_counts": {
                    "jobs": jobs_count,
                    "active_jobs": active_jobs_count,
                    "sources": sources_count
                },
                "source_breakdown": source_breakdown
            }
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()


search_service = SearchService()
