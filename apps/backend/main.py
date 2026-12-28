from fastapi import FastAPI, Query, HTTPException, Request, Response, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
from typing import Optional
from contextlib import asynccontextmanager
import asyncio
import contextlib
import os
import logging
from pydantic import BaseModel

# Before any app module is imported: some of them log while importing.
logging.basicConfig(level=logging.INFO)
from app import log_safety  # noqa: E402

log_safety.install()

from app.errors import (  # noqa: E402
    InternalError,
    JobLookupUnavailable,
    RequestIdMiddleware,
    REQUEST_ID_HEADER,
    internal_error_handler,
    log_failure,
)
from app.config import Capabilities
from app.db_health import db_check
from app.search import search_service
from app.sources import router as sources_router
from app.analytics import analytics_tracker
from app.admin_auth_routes import router as admin_auth_router
from app.rate_limit import (
    RATE_LIMIT_WEBSITE,
    limiter,
    public_limit,
    rate_limit_exceeded_handler,
)
from slowapi.errors import RateLimitExceeded
from security.admin_auth import admin_required
from security.admin_gate import AdminGateMiddleware
import psycopg2
from app.db_config import db_config
from app import db_connect

load_dotenv()
log_safety.refresh_secrets()
db_connect.install()  # roll back before closing, so PgBouncer can reuse the connection

logger = logging.getLogger(__name__)


def _website_role() -> str:
    """AIDJOBS_PROCESS_ROLE for the website (S-3): "all" (the default: the crawl scheduler runs
    in this process, as before) or "web" (the website alone). Anything else raises."""
    role = db_connect.process_role()
    if role == db_connect.ROLE_CRAWLER:
        raise db_connect.ProcessRoleError(
            "AIDJOBS_PROCESS_ROLE=crawler is the crawl program's role; the website runs as all"
            " or web"
        )
    return role


# Checked on import, so a wrong value stops the service before it serves anything.
PROCESS_ROLE = _website_role()


class LoginRequest(BaseModel):
    password: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle application lifecycle events."""
    stop_scheduler = None
    scheduler_start_task = None
    signal_task = None
    watch_task = None
    role = _website_role()
    aidjobs_env = os.getenv("AIDJOBS_ENV", "production").lower()
    if aidjobs_env == "dev":
        logger.info("[aidjobs] env: AIDJOBS_ENV=dev (development: search debug and analytics on)")
        analytics_tracker.enable()
    else:
        logger.info(f"[aidjobs] env: AIDJOBS_ENV={aidjobs_env}")
    logger.info("[aidjobs] process role: %s", role)

    # One pass fills the three caches (W-57): title-facts (W-42), the landing
    # catalog (UX-25) and the public search index (UX-11), from one catalogue load
    # instead of three. It also counts as the latest pass, so a first crawl that
    # changes nothing need not refill them.
    try:
        from app.catalogue_rebuild import ensure_startup_pass
        await ensure_startup_pass()
    except Exception as e:
        log_failure(logger, "[catalogue_rebuild] startup pass failed", e)

    if role == db_connect.ROLE_WEB:
        # S-3: the crawl program crawls and runs the scheduler; this process applies the
        # catalogue changes it hands over (catalogue_signals) and sends the notices.
        logger.info("[orchestrator] Scheduler not started here (AIDJOBS_PROCESS_ROLE=web)")
        from app.catalogue_rebuild import start_catalogue_signal_loop

        signal_task = start_catalogue_signal_loop()
        # S-5: an alarm when the crawl program stops holding the scheduler lease.
        from app import crawler_watch

        watch_task = crawler_watch.start_watch()
    else:
        # Start crawler orchestrator after startup caches so due crawls do not overlap fill.
        try:
            from orchestrator import start_scheduler, stop_scheduler
            # AIDJOBS_DB_URL is the PostgreSQL connection string the scheduler uses
            db_url = os.getenv("AIDJOBS_DB_URL") or os.getenv("DATABASE_URL")
            if db_url:
                from app.public_search_index import index_ready

                async def _start_scheduler_after_search_fill() -> None:
                    # If the startup pass timed out and is still running, due crawls wait
                    # until the index is filled, or 90s if it fails.
                    deadline = asyncio.get_running_loop().time() + 90.0
                    while not index_ready() and asyncio.get_running_loop().time() < deadline:
                        await asyncio.sleep(0.25)
                    await start_scheduler(db_url)
                    # S-5: clear signals and crawl requests left by the split, once this
                    # process holds the scheduler lease.
                    import orchestrator
                    from app import crawler_watch

                    await crawler_watch.clear_leftovers(orchestrator.current_orchestrator())

                scheduler_start_task = asyncio.create_task(_start_scheduler_after_search_fill())
            else:
                logger.warning("[orchestrator] No PostgreSQL database URL configured (need AIDJOBS_DB_URL or DATABASE_URL), scheduler not started")
        except Exception as e:
            log_failure(logger, "[orchestrator] Failed to start scheduler", e)

    yield
    
    # Shutdown
    try:
        if watch_task is not None:
            watch_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await watch_task
        if signal_task is not None:
            signal_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await signal_task
        if scheduler_start_task is not None and not scheduler_start_task.done():
            scheduler_start_task.cancel()
        if stop_scheduler is not None:
            await stop_scheduler()
    except Exception:
        pass


# The interactive API docs and schema list every route, admin ones included.
_api_docs = os.getenv("AIDJOBS_ENV", "production").lower() == "dev"
app = FastAPI(
    title="AidJobs API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _api_docs else None,
    redoc_url="/redoc" if _api_docs else None,
    openapi_url="/openapi.json" if _api_docs else None,
)

# Add rate limiter state
app.state.limiter = limiter

# Rate limit exceeded handler: slowapi's answer, logged by bucket type (Q-1)
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)


# Error masking middleware
@app.middleware("http")
async def error_masking_middleware(request: Request, call_next):
    """Callers get a generic message in every mode; details go only to the log (W-22)."""
    try:
        response = await call_next(request)
        return response
    except HTTPException:
        # Let HTTPException propagate untouched (proper status codes like 404, 400, 401, etc.)
        raise
    except Exception as e:
        log_failure(logger, "Unhandled error", e)
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "error": "An internal error occurred. Please try again later.",
            },
        )


def _cors_origins() -> list[str]:
    origins = [
        "http://localhost:5000",
        "https://www.aidjobs.co",
        "https://aidjobs.co",
    ]
    extra = os.getenv("AIDJOBS_CORS_ORIGINS", "")
    for item in extra.split(","):
        origin = item.strip()
        if origin and origin != "*" and origin not in origins:
            origins.append(origin)
    return origins


# Added before CORS, so it sits inside it: preflight requests are answered first, and its 401 and
# 413 answers carry the CORS headers.
app.add_middleware(AdminGateMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=[REQUEST_ID_HEADER],
)
# Added last, so it is outermost: every response, preflight and 429 included, gets an ID.
app.add_middleware(RequestIdMiddleware)
app.add_exception_handler(InternalError, internal_error_handler)

app.include_router(admin_auth_router)
app.include_router(sources_router)
# Add new crawler admin routes
try:
    from app.crawler_admin import router as crawler_admin_router, robots_router, policies_router, quality_router, link_validation_router, meilisearch_router, observability_router
    app.include_router(crawler_admin_router)
    app.include_router(robots_router)
    app.include_router(policies_router)
    app.include_router(quality_router)
    app.include_router(link_validation_router)
    app.include_router(meilisearch_router)
    
    # Explicitly verify observability_router before including
    if observability_router:
        app.include_router(observability_router)
        logger.info(f"[main] Successfully loaded observability_router with {len(observability_router.routes)} routes")
        for route in observability_router.routes:
            if hasattr(route, 'path'):
                logger.info(f"[main] Observability route: {route.path} {getattr(route, 'methods', [])}")
    else:
        logger.error("[main] observability_router is None!")
    
    logger.info("[main] Successfully loaded all crawler admin routers")
except ImportError as e:
    logger.warning(f"[main] Some admin routers not available: {e}", exc_info=True)
except Exception as e:
    logger.error(f"[main] Error loading crawler admin routers: {e}", exc_info=True)

# Add job management routes
try:
    from app.job_management import router as job_management_router
    app.include_router(job_management_router)
except ImportError:
    logger.warning("Job management router not available")

# Add pipeline API routes (read-only, internal)
try:
    from app.pipeline_api import router as pipeline_api_router
    app.include_router(pipeline_api_router)
    logger.info("[main] Pipeline API router loaded")
except ImportError as e:
    logger.warning(f"[main] Pipeline API router not available: {e}")




@app.api_route("/api/healthz", methods=["GET", "HEAD"])
async def healthz():
    """
    Lightweight health check for load balancers and deploy verification.
    Returns immediately without blocking on database or index rebuilds.
    HEAD is allowed because uptime monitors (UptimeRobot's free plan) probe with it.
    """
    search_index = "warming"
    try:
        from app.public_search_index import index_ready

        search_index = "ready" if index_ready() else "warming"
    except Exception:
        pass
    body = {
        "status": "ok",
        "message": "Service is running",
        "search_index": search_index,
    }
    git_sha = (os.environ.get("AIDJOBS_GIT_SHA") or "").strip()
    if git_sha:
        body["git_sha"] = git_sha
    return body


@app.get("/api/capabilities")
async def capabilities():
    return Capabilities.get_capabilities()


@app.get("/api/search/status")
async def search_status():
    """Get Meilisearch status (public endpoint, production-safe)"""
    try:
        result = await search_service.get_search_status()
        return result
    except Exception as e:
        logger.error(f"[api/search/status] Error: {e}", exc_info=True)
        return {
            "enabled": False,
            "error": "Failed to get search status"
        }


@app.get("/api/db/status")
async def db_status(response: Response):
    """Whether the database answers: {"ok": true} or a fixed failure (public; stage 7)."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await db_check.status()
    except Exception as e:
        logger.error("[api/db/status] Error: %s", type(e).__name__)
        return {
            "ok": False,
            "error": "Failed to get database status"
        }


@app.get("/api/search/query")
@limiter.limit(public_limit)
async def search_query(
    request: Request,
    q: Optional[str] = Query(None, description="Search query"),
    page: int = Query(1, description="Page number", ge=1),
    size: int = Query(20, description="Page size", ge=1, le=100),
    sort: Optional[str] = Query(
        None,
        description="Sort: recommended|closing (PublicSite) or relevance|newest|closing_soon (legacy)",
    ),
    country: Optional[list[str]] = Query(
        None,
        description="Country filter: ISO-2 or __global|__other_places|__none (repeatable); legacy single name/ISO still accepted",
    ),
    level_norm: Optional[str] = Query(None, description="Filter by job level"),
    international_eligible: Optional[bool] = Query(None, description="Filter by international eligibility"),
    mission_tags: Optional[list[str]] = Query(None, description="Filter by mission tags"),
    work_modality: Optional[str] = Query(None, description="Filter by work modality"),
    career_type: Optional[str] = Query(None, description="Filter by career type"),
    org_type: Optional[str] = Query(None, description="Filter by organization type"),
    crisis_type: Optional[list[str]] = Query(None, description="Filter by crisis type"),
    response_phase: Optional[str] = Query(None, description="Filter by response phase"),
    humanitarian_cluster: Optional[list[str]] = Query(None, description="Filter by humanitarian cluster"),
    benefits: Optional[list[str]] = Query(None, description="Filter by benefits"),
    policy_flags: Optional[list[str]] = Query(None, description="Filter by policy flags"),
    donor_context: Optional[list[str]] = Query(None, description="Filter by donor context"),
    # Trinity Search enrichment filters
    impact_domain: Optional[list[str]] = Query(None, description="Filter by impact domain"),
    functional_role: Optional[list[str]] = Query(None, description="Filter by functional role"),
    experience_level: Optional[str] = Query(None, description="Filter by experience level"),
    view: Optional[str] = Query(
        None,
        description='Response shape: "card" returns only public list fields (homepage); default is full',
    ),
    # UX-11 PublicSite discovery (in-memory index). Unfiltered paging stays on SQL.
    discovery: bool = Query(False, description="Force PublicSite in-memory search path"),
    org: Optional[list[str]] = Query(None, description="Organisation name filter (repeatable)"),
    deadline: Optional[list[str]] = Query(
        None, description="Deadline buckets: soon|month|later|rolling|none (repeatable)"
    ),
    sector: Optional[list[str]] = Query(None, description="Title-fact sector labels (repeatable)"),
    contract: Optional[list[str]] = Query(None, description="Contract facet values (repeatable)"),
    level: Optional[list[str]] = Query(None, description="Level facet values (repeatable)"),
    open_to: Optional[list[str]] = Query(None, description="Open-to facet values (repeatable)"),
    work: Optional[list[str]] = Query(None, description="Work style facet values, e.g. Remote (repeatable)"),
    language: Optional[list[str]] = Query(None, description="Language facet values (repeatable)"),
    day: Optional[str] = Query(None, description="Exact deadline day YYYY-MM-DD"),
    mention: Optional[list[str]] = Query(
        None, description="Composer mentions as kind:key (repeatable)"
    ),
    today: Optional[str] = Query(None, description="Visitor calendar day YYYY-MM-DD for buckets"),
    facets: bool = Query(False, description="Include PublicSite facet counts"),
    facet_skip: Optional[list[str]] = Query(
        None, description="Dimensions whose own selections are skipped in counts"
    ),
    include_open_count: bool = Query(
        False, description="Include unfiltered open_count (All open jobs)"
    ),
):
    return await search_service.search_query(
        q=q,
        page=page,
        size=size,
        sort=sort,
        country=country,
        level_norm=level_norm,
        international_eligible=international_eligible,
        mission_tags=mission_tags,
        work_modality=work_modality,
        career_type=career_type,
        org_type=org_type,
        crisis_type=crisis_type,
        response_phase=response_phase,
        humanitarian_cluster=humanitarian_cluster,
        benefits=benefits,
        policy_flags=policy_flags,
        donor_context=donor_context,
        impact_domain=impact_domain,
        functional_role=functional_role,
        experience_level=experience_level,
        view=view,
        discovery=discovery,
        org=org,
        deadline=deadline,
        sector=sector,
        contract=contract,
        level=level,
        open_to=open_to,
        work=work,
        language=language,
        day=day,
        mention=mention,
        today=today,
        facets=facets,
        facet_skip=facet_skip,
        include_open_count=include_open_count,
    )


@app.get("/api/search/facets")
async def search_facets():
    return await search_service.get_facets()


# Job answers only (Q-1): 404/410/503 stay uncached, so a job that appears, or a lookup
# that recovers, is visible at once.
PUBLIC_JOB_CACHE_CONTROL = "public, max-age=60, s-maxage=300"


def _cacheable_job_answer(response: Response) -> None:
    # The CORS middleware adds Vary: Origin only for allowed origins, so a cached copy
    # without CORS headers could otherwise be replayed to another origin. Merged, not set.
    response.headers["Cache-Control"] = PUBLIC_JOB_CACHE_CONTROL
    response.headers.add_vary_header("Origin")


@app.get("/api/jobs/{job_id}/public")
@limiter.limit(public_limit)
async def get_public_job_by_id(request: Request, response: Response, job_id: str):
    """Public job page (UX-24): open or recently closed only; 410 after the grace window.

    DB/pool/timeout failures answer 503 (T6-01) so the site never caches a false 404.
    """
    try:
        result = await search_service.get_public_job_by_id(job_id)
    except JobLookupUnavailable:
        raise HTTPException(status_code=503, detail="Job lookup temporarily unavailable")
    if result is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if result.get("lifecycle") == "gone":
        raise HTTPException(status_code=410, detail="Job gone")
    _cacheable_job_answer(response)
    return result


@app.get("/api/sitemap/jobs")
@limiter.limit(RATE_LIMIT_WEBSITE)
async def sitemap_jobs_feed(
    request: Request,
    offset: int = Query(0, ge=0),
    limit: int = Query(2000, ge=1, le=5000),
):
    """T6-06: light open-job feed for chunked sitemaps (id, title, last_seen_at).

    Reads the in-memory search index only (W-57). While warming, ``source=warming``
    with empty items — never a ready zero. Large ``limit`` (up to 5000) so 25k jobs
    fit in a handful of requests.
    """
    from app.public_search_index import query_sitemap_jobs

    try:
        data = await asyncio.to_thread(
            lambda: query_sitemap_jobs(offset=offset, limit=limit)
        )
        return {"status": "ok", "data": data}
    except Exception as e:
        log_failure(logger, "sitemap_jobs_feed", e)
        raise InternalError("Sitemap feed unavailable") from e


@app.post("/api/sitemap/anomaly")
@limiter.limit(RATE_LIMIT_WEBSITE)
async def sitemap_anomaly(request: Request):
    """T6-06: record a ready-zero (or empty ready) sitemap anomaly and alert via Resend.

    Body optional JSON ``{"reason": "..."}``. Dedupe is process-local (~1 hour).
    Never prints secrets. Missing Resend env → log only.
    """
    from app.sitemap_alert import record_sitemap_anomaly

    reason = "ready_zero"
    try:
        body = await request.json()
        if isinstance(body, dict) and body.get("reason"):
            reason = str(body.get("reason"))
    except Exception:
        pass
    try:
        summary = await asyncio.to_thread(
            lambda: record_sitemap_anomaly(reason=reason)
        )
        return {"status": "ok", "data": summary}
    except Exception as e:
        log_failure(logger, "sitemap_anomaly", e)
        raise InternalError("Sitemap anomaly record failed") from e


# Cold landings catalogue warm window (T6-03). Keep short; clients may honour Retry-After.
LANDINGS_WARMING_RETRY_AFTER_S = "5"


def _landings_warming_response() -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "Landing catalog warming"},
        headers={"Retry-After": LANDINGS_WARMING_RETRY_AFTER_S},
    )


@app.get("/api/public/landings")
@limiter.limit(public_limit)
async def public_landings_catalog(request: Request):
    """UX-25: catalog of org/country/hub/state/sector/function/role landings (count >= 1).

    While the catalogue is warming, answers 503 + Retry-After (never blocks the loop).
    """
    from app.landings import INDEX_ON, catalog_public_view, get_live_catalog

    try:
        entries = get_live_catalog()
        if entries is None:
            return _landings_warming_response()
        return {
            "status": "ok",
            "data": {
                "items": catalog_public_view(entries),
                "index_on": INDEX_ON,
            },
        }
    except Exception as e:
        log_failure(logger, "public_landings_catalog", e)
        raise InternalError("Landing catalog unavailable") from e


@app.get("/api/public/landings/{kind}/{slug}")
@limiter.limit(public_limit)
async def public_landing_detail(request: Request, kind: str, slug: str):
    """UX-25: one landing page payload; 404 when count is zero or unknown.

    Warming answers 503 + Retry-After (not a false 404). Unknown slug is 404 only
    when the catalogue is ready.
    """
    from app.landings import KINDS, find_landing, get_live_catalog

    kind_l = (kind or "").strip().lower()
    if kind_l not in KINDS:
        raise HTTPException(status_code=404, detail="Landing not found")
    try:
        entries = get_live_catalog()
        if entries is None:
            return _landings_warming_response()
        found = find_landing(entries, kind_l, slug)
    except Exception as e:
        log_failure(logger, "public_landing_detail", e)
        raise InternalError("Landing unavailable") from e
    if found is None:
        raise HTTPException(status_code=404, detail="Landing not found")
    return {"status": "ok", "data": found}


@app.get("/api/jobs/{job_id}")
@limiter.limit(public_limit)
async def get_job_by_id(request: Request, response: Response, job_id: str):
    """Open job by ID for the public surface (404 when missing, deleted, or closed).

    DB/pool/timeout failures answer 503 (T6-01), never a false 404.
    """
    try:
        result = await search_service.get_job_by_id(job_id)
    except JobLookupUnavailable:
        raise HTTPException(status_code=503, detail="Job lookup temporarily unavailable")
    if result is None:
        raise HTTPException(status_code=404, detail="Job not found")
    _cacheable_job_answer(response)
    return result


@app.get("/api/admin/db/status")
async def admin_db_status(admin: str = Depends(admin_required)):
    """Database status for the admin dashboard: the counts and the open jobs per source."""
    return await search_service.get_db_status()


@app.get("/api/admin/search/status")
async def admin_search_status(admin: str = Depends(admin_required)):
    """Search engine status for the admin dashboard."""
    return await search_service.get_search_status()


@app.get("/api/admin/search/settings")
async def admin_search_settings(admin: str = Depends(admin_required)):
    """Meilisearch index settings for the admin dashboard."""
    return await search_service.get_search_settings()


@app.get("/api/admin/setup/status")
async def admin_setup_status(admin: str = Depends(admin_required)):
    """Provider status for Settings. Names and booleans only; no secret values."""
    from datetime import datetime

    status = {
        "database": "fail",
        "meili": "fail",
        "ai": bool(os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")),
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }
    try:
        conn_params = db_config.get_connection_params()
        if conn_params and psycopg2:
            conn = psycopg2.connect(**conn_params, connect_timeout=5)
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT 1")
                cursor.fetchone()
                cursor.close()
            finally:
                conn.close()
            status["database"] = "ok"
        else:
            status["database"] = "warn"
    except Exception:
        status["database"] = "fail"
    try:
        if search_service and search_service.meili_enabled and search_service.meili_client:
            health = search_service.meili_client.health()
            status["meili"] = "ok" if health.get("status") == "available" else "warn"
        elif (os.getenv("MEILISEARCH_URL") or os.getenv("MEILI_HOST")) and (
            os.getenv("MEILISEARCH_KEY") or os.getenv("MEILI_MASTER_KEY") or os.getenv("MEILI_API_KEY")
        ):
            status["meili"] = "warn"
    except Exception:
        status["meili"] = "fail"
    return {"status": "ok", "data": status}


@app.post("/api/admin/search/init")
async def admin_search_init(admin: str = Depends(admin_required)):
    """Initialize Meilisearch index (admin-only, idempotent)"""
    try:
        search_service._init_meilisearch()
        return {
            "success": True,
            "message": "Meilisearch index initialized successfully"
        }
    except Exception as e:
        log_failure(logger, "Index initialization failed", e)
        reference = log_safety.current_request_id()[:8] or "unavailable"
        return {"success": False, "error": f"Unexpected error (ref {reference})"}


@app.post("/api/admin/search/reindex")
async def admin_search_reindex(admin: str = Depends(admin_required)):
    """Reindex jobs to search engine (admin-only POST)"""
    return await search_service.reindex_jobs()
