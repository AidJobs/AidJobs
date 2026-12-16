import os
import uuid
import logging
import time
import asyncio
from typing import Any, Optional, TYPE_CHECKING
from datetime import datetime
from urllib.parse import urlparse

from app.db_config import db_config
from app.db_health import KEEPALIVES, log_cause
from app.log_safety import current_request_id, redact_exception
from app.normalizer import Normalizer
from app.analytics import analytics_tracker
from app.rerank import rerank_results
from core import normalize
from app.search_projection import compose_public_page, stale_document_ids

if TYPE_CHECKING:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    import meilisearch
else:
    try:
        import psycopg2
        from psycopg2.extras import RealDictCursor
    except ImportError:
        psycopg2 = None  # type: ignore[assignment]
        RealDictCursor = None  # type: ignore[assignment,misc]

    try:
        import meilisearch
    except ImportError:
        meilisearch = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

DB_UNAVAILABLE = "Database unavailable"
MEILI_UNAVAILABLE = "Meilisearch unavailable"
FACETS_UNAVAILABLE = "Facets unavailable"

# The admin dashboard's database status (four counting queries).
ADMIN_STATUS_CONNECT_TIMEOUT_SECONDS = 5
ADMIN_STATUS_STATEMENT_TIMEOUT_MS = 10000
ADMIN_STATUS_TIMEOUT_SECONDS = 20.0

# Public search / facets / single-job DB work (UX-11 / stage 7 follow-up).
PUBLIC_DB_TIMEOUT_SECONDS = 30.0

# PR #50's helper now lives in app.log_safety, with the same markers.
_redacted = redact_exception

_CONNECTION_WORDS = ("connection", "timeout", "unreachable", "refused")

# Public homepage list (`loadOpenJobs` / `toRawJob`): slim payload only.
SEARCH_CARD_VIEW_KEYS: tuple[str, ...] = (
    "id",
    "org_name",
    "title",
    "location_raw",
    "country_iso",
    "is_remote",
    "deadline",
    "apply_url",
    "last_seen_at",
    "org_type",
    "facts",
)


def project_search_card_item(item: dict[str, Any]) -> dict[str, Any]:
    """Keep only fields the public card list reads; drop quality/geo/enrichment noise."""
    return {key: item[key] for key in SEARCH_CARD_VIEW_KEYS if key in item}


def _connection_failure(error: BaseException) -> bool:
    """Whether a Meilisearch failure looks like a lost connection, which a reconnect may fix."""
    text = str(error).lower()
    return any(word in text for word in _CONNECTION_WORDS)


class SearchService:
    def __init__(self):
        self.meili_client = None
        self.meili_index_name = os.getenv("MEILI_JOBS_INDEX", "jobs_index")
        self.meili_enabled = self._is_meili_enabled()
        self.db_enabled = self._is_db_enabled()
        self.meili_error = None
        self.last_reindexed_at: Optional[str] = None
        self._connection_retry_count = 0
        self._max_retries = 3
        self._last_health_check = None
        self._health_check_interval = 60  # Check health every 60 seconds
        
        if self.meili_enabled:
            self._init_meilisearch()

    def _is_meili_enabled(self) -> bool:
        if not meilisearch:
            return False
        enabled = os.getenv("AIDJOBS_ENABLE_SEARCH", "true").lower() == "true"
        has_config = bool(self._get_meili_config()[0] and self._get_meili_config()[1])
        return enabled and has_config
    
    def _get_meili_config(self) -> tuple[Optional[str], Optional[str]]:
        """Get Meilisearch host and key from environment variables.
        
        Checks MEILISEARCH_URL/MEILISEARCH_KEY first, then falls back to MEILI_HOST/MEILI_API_KEY.
        Returns: (host, key) tuple
        """
        host = os.getenv("MEILISEARCH_URL") or os.getenv("MEILI_HOST")
        key = os.getenv("MEILISEARCH_KEY") or os.getenv("MEILI_API_KEY") or os.getenv("MEILI_MASTER_KEY")
        return (host, key)

    def _is_db_enabled(self) -> bool:
        return db_config.is_db_enabled
    
    def _check_meilisearch_health(self) -> bool:
        """Check if Meilisearch is healthy and accessible. Returns True if healthy."""
        if not self.meili_client:
            return False
        
        try:
            # Simple health check - get client health
            health = self.meili_client.health()
            # Handle both dict and object responses
            if hasattr(health, 'status'):
                health_status = health.status
            elif isinstance(health, dict):
                health_status = health.get('status', 'unknown')
            else:
                # If we got a response but can't parse it, assume it's available
                health_status = 'available'
            
            if health_status == 'available':
                self._connection_retry_count = 0
                self._last_health_check = time.time()
                return True
            return False
        except Exception as e:
            # JSON parsing errors, connection errors, etc. - all mean unhealthy
            logger.debug(f"[aidjobs] Meilisearch health check failed: {redact_exception(e)}")
            return False
    
    def _init_meilisearch(self, retry: bool = False) -> None:
        """Initialize Meilisearch client and configure index. Never crashes. Supports retry."""
        try:
            meili_host, meili_key = self._get_meili_config()
            
            if not meili_host or not meili_key:
                raise ValueError("Meilisearch host and key must be configured")
            
            # Create client with timeout settings for better reliability
            self.meili_client = meilisearch.Client(meili_host, meili_key)
            
            # Set connection timeout (if supported by client)
            try:
                # Test connection with health check (but don't fail if it's not available yet)
                try:
                    health = self.meili_client.health()
                    # Health response can be a dict or object
                    if hasattr(health, 'status'):
                        health_status = health.status
                    elif isinstance(health, dict):
                        health_status = health.get('status', 'unknown')
                    else:
                        health_status = 'available'  # Assume available if we got a response
                    
                    if health_status != 'available':
                        logger.warning(f"[aidjobs] Meilisearch health status: {health_status}")
                    else:
                        logger.info(f"[aidjobs] Meilisearch connection verified: {health_status}")
                except Exception as health_check_error:
                    # Health check failed - this is OK during initialization if Meili is starting up
                    logger.debug(f"[aidjobs] Meilisearch health check not available yet: {redact_exception(health_check_error)}")
                    if not retry:
                        # Only raise if this is the first attempt and we're not in retry mode
                        pass  # Don't fail initialization if health check fails
            except Exception as health_error:
                logger.warning(f"[aidjobs] Meilisearch health check failed: {redact_exception(health_error)}")
                if not retry:
                    # Don't raise - allow initialization to continue and try index operations
                    pass
            
            try:
                try:
                    index = self.meili_client.get_index(self.meili_index_name)
                    # Index exists, verify it's accessible
                    index.get_stats()
                    logger.info(f"[aidjobs] Meilisearch index '{self.meili_index_name}' exists and is accessible")
                except Exception as index_error:
                    # Index doesn't exist, create it
                    logger.info(f"[aidjobs] Index '{self.meili_index_name}' not found, creating...")
                    try:
                        task = self.meili_client.create_index(
                            self.meili_index_name,
                            {'primaryKey': 'id'}
                        )
                        # Wait for task to complete
                        max_wait = 10  # Increased to 10 seconds for reliability
                        waited = 0
                        while waited < max_wait:
                            task_status = self.meili_client.get_task(task.task_uid)
                            if task_status.status in ['succeeded', 'failed']:
                                break
                            time.sleep(0.5)
                            waited += 0.5
                        
                        if task_status.status == 'failed':
                            raise Exception(f"Index creation failed: {task_status.error}")
                        
                        index = self.meili_client.get_index(self.meili_index_name)
                        logger.info(f"[aidjobs] Index '{self.meili_index_name}' created successfully")
                    except Exception as create_error:
                        logger.error(f"[aidjobs] Failed to create index: {redact_exception(create_error)}")
                        raise
                
                index.update_searchable_attributes([
                    'title',
                    'org_name',
                    'description_snippet',
                    'mission_tags',
                    'impact_domain',
                    'functional_role',
                    'matched_keywords'
                ])
                
                index.update_filterable_attributes([
                    'country',
                    'level_norm',
                    'mission_tags',
                    'international_eligible',
                    'org_type',
                    'work_modality',
                    'career_type',
                    'country_iso',
                    'region_code',
                    'crisis_type',
                    'response_phase',
                    'humanitarian_cluster',
                    'benefits',
                    'policy_flags',
                    'donor_context',
                    'project_modality',
                    'application_window.rolling',
                    'status',
                    'impact_domain',
                    'functional_role',
                    'experience_level',
                    'sdgs',
                    'low_confidence'
                ])
                
                index.update_sortable_attributes([
                    'fetched_at',
                    'deadline',
                    'last_seen_at',
                    'id',
                    'compensation_min_usd',
                    'compensation_max_usd'
                ])
                
                index.update_distinct_attribute('canonical_hash')
                
                logger.info(f"[aidjobs] Meilisearch index '{self.meili_index_name}' configured successfully")
            except Exception as e:
                logger.warning(f"[aidjobs] Failed to configure Meilisearch index: {redact_exception(e)}")
                self.meili_error = MEILI_UNAVAILABLE
                
        except Exception as e:
            logger.error(f"[aidjobs] Failed to initialize Meilisearch client: {redact_exception(e)}")
            self.meili_enabled = False
            self.meili_client = None
            self.meili_error = MEILI_UNAVAILABLE

    def _compute_reasons(
        self,
        item: dict[str, Any],
        q: Optional[str],
        filters: dict[str, Any],
    ) -> list[str]:
        """
        Compute relevance reasons for a job result (max 3).
        
        Args:
            item: Job result item
            q: Search query
            filters: Applied filters
            
        Returns:
            List of reason strings (max 3)
        """
        reasons = []
        
        # Mission tag match
        item_mission_tags = item.get('mission_tags', []) or []
        filter_mission_tags = filters.get('mission_tags', []) or []
        if filter_mission_tags and item_mission_tags:
            matched_tags = set(item_mission_tags) & set(filter_mission_tags)
            if matched_tags:
                tag = list(matched_tags)[0]
                reasons.append(f"Mission: {tag.capitalize()}")
        
        # Level match
        if filters.get('level_norm') and item.get('level_norm'):
            if item['level_norm'] == filters['level_norm']:
                reasons.append(f"Level: {item['level_norm'].capitalize()}")
        
        # International eligible
        if filters.get('international_eligible') is True and item.get('international_eligible') is True:
            reasons.append("International")
        
        # Org type match
        if filters.get('org_type') and item.get('org_type'):
            if item['org_type'] == filters['org_type']:
                reasons.append(f"Org: {item['org_type'].upper()}")
        
        # Limit to 3 reasons
        return reasons[:3]
    
    def _normalize_filters(
        self,
        country: Optional[str] = None,
        level_norm: Optional[str] = None,
        international_eligible: Optional[bool] = None,
        mission_tags: Optional[list[str]] = None,
        work_modality: Optional[str] = None,
        career_type: Optional[str] = None,
        org_type: Optional[str] = None,
        crisis_type: Optional[list[str]] = None,
        response_phase: Optional[str] = None,
        humanitarian_cluster: Optional[list[str]] = None,
        benefits: Optional[list[str]] = None,
        policy_flags: Optional[list[str]] = None,
        donor_context: Optional[list[str]] = None,
        # Trinity Search enrichment filters
        impact_domain: Optional[list[str]] = None,
        functional_role: Optional[list[str]] = None,
        experience_level: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Normalize user-friendly filter inputs to canonical form.
        
        Returns:
            dict with normalized filters and original inputs for debugging
        """
        normalized = {}
        
        if country:
            if len(country) == 2 and country.isupper():
                normalized['country_iso'] = country
            else:
                country_iso = normalize.to_iso_country(country)
                if not country_iso and psycopg2:
                    country_iso = self._lookup_country_from_db(country)
                if country_iso:
                    normalized['country_iso'] = country_iso
        
        if level_norm:
            normalized_level = normalize.norm_level(level_norm)
            if normalized_level:
                normalized['level_norm'] = normalized_level
        
        if international_eligible is not None:
            normalized['international_eligible'] = normalize.to_bool(international_eligible)
        
        if mission_tags:
            normalized_tags = normalize.norm_tags(mission_tags)
            if normalized_tags:
                normalized['mission_tags'] = normalized_tags
        
        if work_modality:
            normalized_modality = normalize.norm_modality(work_modality)
            if normalized_modality:
                normalized['work_modality'] = normalized_modality
        
        if career_type:
            normalized['career_type'] = career_type.lower().strip()
        
        if org_type:
            normalized['org_type'] = org_type.lower().strip()
        
        if crisis_type:
            normalized['crisis_type'] = [ct.lower().strip() for ct in crisis_type if ct]
        
        if response_phase:
            normalized['response_phase'] = response_phase.lower().strip()
        
        if humanitarian_cluster:
            normalized['humanitarian_cluster'] = [hc.lower().strip() for hc in humanitarian_cluster if hc]
        
        if benefits:
            normalized_benefits = normalize.norm_benefits(benefits)
            if normalized_benefits:
                normalized['benefits'] = normalized_benefits
        
        if policy_flags:
            normalized_policy = normalize.norm_policy(policy_flags)
            if normalized_policy:
                normalized['policy_flags'] = normalized_policy
        
        if donor_context:
            normalized_donors = normalize.norm_donors(donor_context)
            if normalized_donors:
                normalized['donor_context'] = normalized_donors
        
        # Trinity Search enrichment filters (pass through as-is, already canonical)
        if impact_domain:
            normalized['impact_domain'] = [id.strip() for id in impact_domain if id]
        
        if functional_role:
            normalized['functional_role'] = [fr.strip() for fr in functional_role if fr]
        
        if experience_level:
            normalized['experience_level'] = experience_level.strip()
        
        return normalized
    
    def _lookup_country_from_db(self, country_name: str) -> Optional[str]:
        """Lookup country ISO code from database by name."""
        if not psycopg2:
            return None
        
        conn_params = db_config.get_connection_params()
        if not conn_params:
            return None
        
        conn = None
        try:
            conn = psycopg2.connect(**conn_params, connect_timeout=1)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT code_iso2 FROM countries WHERE LOWER(name) = LOWER(%s)",
                (country_name,)
            )
            result = cursor.fetchone()
            cursor.close()
            return result[0] if result else None
        except Exception:
            return None
        finally:
            if conn:
                conn.close()

    async def search_query(
        self,
        q: Optional[str] = None,
        page: int = 1,
        size: int = 20,
        sort: Optional[str] = None,
        country: Optional[str | list[str]] = None,
        level_norm: Optional[str] = None,
        international_eligible: Optional[bool] = None,
        mission_tags: Optional[list[str]] = None,
        work_modality: Optional[str] = None,
        career_type: Optional[str] = None,
        org_type: Optional[str] = None,
        crisis_type: Optional[list[str]] = None,
        response_phase: Optional[str] = None,
        humanitarian_cluster: Optional[list[str]] = None,
        benefits: Optional[list[str]] = None,
        policy_flags: Optional[list[str]] = None,
        donor_context: Optional[list[str]] = None,
        # Trinity Search enrichment filters
        impact_domain: Optional[list[str]] = None,
        functional_role: Optional[list[str]] = None,
        experience_level: Optional[str] = None,
        view: Optional[str] = None,
        # UX-11 PublicSite discovery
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

        from app.public_search_index import (
            DiscoveryFilters,
            query_discovery,
            wants_discovery_path,
        )

        if wants_discovery_path(
            discovery=discovery,
            sort=sort,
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
            facets=facets,
            facet_skip=facet_skip,
            include_open_count=include_open_count,
        ):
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

        legacy_country = country_list[0] if country_list and len(country_list) == 1 else None

        original_filters = {
            "country": legacy_country,
            "level_norm": level_norm,
            "international_eligible": international_eligible,
            "mission_tags": mission_tags,
            "work_modality": work_modality,
            "career_type": career_type,
            "org_type": org_type,
            "crisis_type": crisis_type,
            "response_phase": response_phase,
            "humanitarian_cluster": humanitarian_cluster,
            "benefits": benefits,
            "policy_flags": policy_flags,
            "donor_context": donor_context,
            "impact_domain": impact_domain,
            "functional_role": functional_role,
            "experience_level": experience_level,
        }
        
        normalized_filters = self._normalize_filters(
            country=legacy_country,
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
        )

        meili_result = None
        sql_result = None
        if self.meili_enabled:
            meili_result = await self._search_meilisearch(q, page, size, normalized_filters, sort)
        if self.db_enabled:
            sql_result = await self._search_database(q, page, size, normalized_filters, sort)

        if meili_result is None:
            result = sql_result
            if result is not None:
                result["source"] = "db"
        else:
            hits = meili_result.get("items") or []
            hit_ids = [hit.get("id") for hit in hits if hit.get("id")]
            eligible_ids = await self._eligible_ids(hit_ids) if hit_ids else set()
            page_items = compose_public_page(
                hits,
                eligible_ids,
                (sql_result or {}).get("items") or [],
                size,
            )
            result = {
                "items": page_items,
                "total": (sql_result or {}).get("total", len(page_items)),
                "page": page,
                "size": size,
                "source": "db" if eligible_ids is None else "meili",
                "facets": meili_result.get("facets") or {},
            }
        
        if result is None:
            result = {
                "items": [],
                "total": 0,
                "page": page,
                "size": size,
                "source": "none",
            }

        # W-42: attach title facts after the page is chosen (both Meili and SQL paths).
        # Do not filter or change totals — loadOpenJobs requires a complete page set.
        try:
            from app.title_facts_cache import attach_facts_to_items
            attach_facts_to_items(result.get("items") or [])
        except Exception:
            logger.exception("title facts attach failed")

        if view == "card":
            result["items"] = [
                project_search_card_item(item) for item in (result.get("items") or [])
            ]

        env = os.getenv("AIDJOBS_ENV", "").lower()
        if env == "dev":
            if "debug" not in result:
                result["debug"] = {}
            result["debug"]["normalized_filters"] = normalized_filters
        
        # Track analytics (dev-only)
        latency_ms = (time.time() - start_time) * 1000
        source_map = {"meili": "meilisearch", "db": "database", "none": "fallback"}
        analytics_tracker.track_search(
            query=q,
            filters=original_filters,
            source=source_map.get(result.get("source", "none"), "fallback"),
            total_results=result.get("total", 0),
            latency_ms=latency_ms,
            page=page,
            size=size,
        )

        return {
            "status": "ok",
            "data": result,
            "error": None,
            "request_id": request_id,
        }

    async def _search_meilisearch(
        self,
        q: Optional[str],
        page: int,
        size: int,
        filters: dict[str, Any],
        sort: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Search using Meilisearch with filters and pagination. Returns None on failure.
        Includes retry logic and auto-reconnection."""
        # Check health periodically and reconnect if needed
        if self._last_health_check is None or (time.time() - self._last_health_check) > self._health_check_interval:
            if not self._check_meilisearch_health():
                logger.warning("[aidjobs] Meilisearch health check failed, attempting reconnection...")
                try:
                    self._init_meilisearch(retry=True)
                    if not self._check_meilisearch_health():
                        logger.error("[aidjobs] Meilisearch reconnection failed, falling back to database")
                        return None
                except Exception as reconnect_error:
                    logger.error(f"[aidjobs] Failed to reconnect to Meilisearch: {redact_exception(reconnect_error)}")
                    return None
        
        if not self.meili_client:
            # Try to reconnect once
            if self._connection_retry_count < self._max_retries:
                logger.info(f"[aidjobs] Attempting to reconnect to Meilisearch (attempt {self._connection_retry_count + 1}/{self._max_retries})")
                try:
                    self._init_meilisearch(retry=True)
                    self._connection_retry_count += 1
                except Exception as e:
                    logger.warning(f"[aidjobs] Reconnection attempt failed: {redact_exception(e)}")
                    return None
            else:
                logger.warning("[aidjobs] Meilisearch client not available after retries")
                return None
        
        # Retry logic for search operations
        max_retries = 2
        
        for attempt in range(max_retries + 1):
            try:
                index = self.meili_client.index(self.meili_index_name)
                
                # Calculate today's date for Meilisearch filter (format: YYYY-MM-DD)
                from datetime import date
                today_str = date.today().isoformat()
                
                # Filter by active status and exclude expired jobs
                # Meilisearch date comparison: deadline >= today (or deadline is null)
                filter_conditions = [
                    "status = 'active'",
                    f"(deadline IS NULL OR deadline >= {today_str})"
                ]
                
                if filters.get('country_iso'):
                    filter_conditions.append(f"country_iso = '{filters['country_iso']}'")
                
                if filters.get('level_norm'):
                    filter_conditions.append(f"level_norm = '{filters['level_norm']}'")
                
                if filters.get('international_eligible') is not None:
                    filter_conditions.append(f"international_eligible = {str(filters['international_eligible']).lower()}")
                
                if filters.get('mission_tags'):
                    tags = filters['mission_tags']
                    if tags:
                        tag_filters = " OR ".join([f"mission_tags = '{tag}'" for tag in tags])
                        filter_conditions.append(f"({tag_filters})")
                
                if filters.get('work_modality'):
                    filter_conditions.append(f"work_modality = '{filters['work_modality']}'")
                
                if filters.get('career_type'):
                    filter_conditions.append(f"career_type = '{filters['career_type']}'")
                
                if filters.get('org_type'):
                    filter_conditions.append(f"org_type = '{filters['org_type']}'")
                
                if filters.get('crisis_type'):
                    crisis_types = filters['crisis_type']
                    if crisis_types:
                        ct_filters = " OR ".join([f"crisis_type = '{ct}'" for ct in crisis_types])
                        filter_conditions.append(f"({ct_filters})")
                
                if filters.get('response_phase'):
                    filter_conditions.append(f"response_phase = '{filters['response_phase']}'")
                
                if filters.get('humanitarian_cluster'):
                    clusters = filters['humanitarian_cluster']
                    if clusters:
                        hc_filters = " OR ".join([f"humanitarian_cluster = '{hc}'" for hc in clusters])
                        filter_conditions.append(f"({hc_filters})")
                
                if filters.get('benefits'):
                    benefits = filters['benefits']
                    if benefits:
                        b_filters = " OR ".join([f"benefits = '{b}'" for b in benefits])
                        filter_conditions.append(f"({b_filters})")
                
                if filters.get('policy_flags'):
                    policies = filters['policy_flags']
                    if policies:
                        p_filters = " OR ".join([f"policy_flags = '{p}'" for p in policies])
                        filter_conditions.append(f"({p_filters})")
                
                if filters.get('donor_context'):
                    donors = filters['donor_context']
                    if donors:
                        d_filters = " OR ".join([f"donor_context = '{d}'" for d in donors])
                        filter_conditions.append(f"({d_filters})")
                
                # Enrichment filters
                if filters.get('impact_domain'):
                    impact_domains = filters['impact_domain']
                    if impact_domains:
                        id_filters = " OR ".join([f"impact_domain = '{id}'" for id in impact_domains])
                        filter_conditions.append(f"({id_filters})")
                
                if filters.get('functional_role'):
                    functional_roles = filters['functional_role']
                    if functional_roles:
                        fr_filters = " OR ".join([f"functional_role = '{fr}'" for fr in functional_roles])
                        filter_conditions.append(f"({fr_filters})")
                
                if filters.get('experience_level'):
                    filter_conditions.append(f"experience_level = '{filters['experience_level']}'")
                
                if filters.get('sdgs'):
                    sdgs = filters['sdgs']
                    if sdgs:
                        sdg_filters = " OR ".join([f"sdgs = {sdg}" for sdg in sdgs])
                        filter_conditions.append(f"({sdg_filters})")
                
                if filters.get('is_remote') is True:
                    filter_conditions.append("work_modality = 'remote' OR work_modality = 'hybrid'")
                
                filter_str = " AND ".join(filter_conditions)
                
                offset = (page - 1) * size
                
                search_params = {
                    "filter": filter_str,
                    "limit": size,
                    "offset": offset,
                }
                
                if sort == "newest":
                    search_params["sort"] = ["last_seen_at:desc", "id:desc"]
                elif sort == "closing_soon":
                    search_params["sort"] = ["deadline:asc", "id:asc"]
                
                results = index.search(q or "", search_params)
                items = []
                for hit in results.get("hits", []):
                    hit["reasons"] = self._compute_reasons(hit, q, filters)
                    items.append(hit)

                self._connection_retry_count = 0

                return {
                    "items": items,
                    "total": results.get("estimatedTotalHits", len(items)),
                    "page": page,
                    "size": size,
                    "facets": {},
                }
                
            except Exception as e:
                logger.warning(f"[aidjobs] Meilisearch search attempt {attempt + 1}/{max_retries + 1} failed: {redact_exception(e)}")
                
                # If it's a connection error, try to reconnect
                if attempt < max_retries:
                    if _connection_failure(e):
                        logger.info(f"[aidjobs] Connection error detected, attempting reconnection...")
                        try:
                            self._init_meilisearch(retry=True)
                            # Wait a bit before retry
                            await asyncio.sleep(0.5)
                        except Exception as reconnect_error:
                            logger.warning(f"[aidjobs] Reconnection failed: {redact_exception(reconnect_error)}")
                
        # All retries failed; each attempt's error is logged above.
        logger.error(f"[aidjobs] Meilisearch search failed after {max_retries + 1} attempts, falling back to database")
        return None

    async def _search_database(
        self,
        q: Optional[str],
        page: int,
        size: int,
        filters: dict[str, Any],
        sort: Optional[str] = None,
    ) -> dict[str, Any]:
        """Public search page: DB work runs off the event loop (UX-11 / stage 7)."""
        empty = {"items": [], "total": 0, "page": page, "size": size}
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._search_database_sync, q, page, size, filters, sort),
                timeout=PUBLIC_DB_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.error("Database search timed out after %s s", PUBLIC_DB_TIMEOUT_SECONDS)
            return empty
        except Exception as e:
            logger.error("Database search worker failed: %s", redact_exception(e))
            return empty

    def _search_database_sync(
        self,
        q: Optional[str],
        page: int,
        size: int,
        filters: dict[str, Any],
        sort: Optional[str] = None,
    ) -> dict[str, Any]:
        if not psycopg2:
            return {
                "items": [],
                "total": 0,
                "page": page,
                "size": size,
            }

        conn_params = db_config.get_connection_params()
        
        if not conn_params:
            return {
                "items": [],
                "total": 0,
                "page": page,
                "size": size,
            }

        conn = None
        cursor = None
        try:
            # Connect to database with timeout
            conn = psycopg2.connect(**conn_params, connect_timeout=1)
            cursor = conn.cursor(cursor_factory=RealDictCursor)

            # Build WHERE clause
            # Filter by active status, exclude deleted jobs, and exclude expired jobs (deadline < CURRENT_DATE)
            where_conditions = [
                "status = 'active'",
                "deleted_at IS NULL",  # Exclude soft-deleted jobs
                "(deadline IS NULL OR deadline >= CURRENT_DATE)"
            ]
            params = []

            # Search query using ILIKE
            if q:
                where_conditions.append(
                    "(title ILIKE %s OR org_name ILIKE %s OR description_snippet ILIKE %s)"
                )
                search_param = f"%{q}%"
                params.extend([search_param, search_param, search_param])

            # Country filter (using country_iso)
            if filters.get('country_iso'):
                where_conditions.append("country_iso = %s")
                params.append(filters['country_iso'])

            # Level filter
            if filters.get('level_norm'):
                where_conditions.append("level_norm = %s")
                params.append(filters['level_norm'])

            # International eligible filter
            if filters.get('international_eligible') is not None:
                where_conditions.append("international_eligible = %s")
                params.append(filters['international_eligible'])

            # Mission tags filter (using ANY for array)
            if filters.get('mission_tags'):
                where_conditions.append("mission_tags && %s")
                params.append(filters['mission_tags'])
            
            # Work modality filter
            if filters.get('work_modality'):
                where_conditions.append("work_modality = %s")
                params.append(filters['work_modality'])
            
            # Career type filter
            if filters.get('career_type'):
                where_conditions.append("career_type = %s")
                params.append(filters['career_type'])
            
            # Org type filter
            if filters.get('org_type'):
                where_conditions.append("org_type = %s")
                params.append(filters['org_type'])
            
            # Crisis type filter (array)
            if filters.get('crisis_type'):
                where_conditions.append("crisis_type && %s")
                params.append(filters['crisis_type'])
            
            # Response phase filter
            if filters.get('response_phase'):
                where_conditions.append("response_phase = %s")
                params.append(filters['response_phase'])
            
            # Humanitarian cluster filter (array)
            if filters.get('humanitarian_cluster'):
                where_conditions.append("humanitarian_cluster && %s")
                params.append(filters['humanitarian_cluster'])
            
            # Benefits filter (array)
            if filters.get('benefits'):
                where_conditions.append("benefits && %s")
                params.append(filters['benefits'])
            
            # Policy flags filter (array)
            if filters.get('policy_flags'):
                where_conditions.append("policy_flags && %s")
                params.append(filters['policy_flags'])
            
            # Donor context filter (array)
            if filters.get('donor_context'):
                where_conditions.append("donor_context && %s")
                params.append(filters['donor_context'])

            where_clause = " AND ".join(where_conditions)

            # Get total count
            count_query = f"SELECT COUNT(*) as total FROM jobs WHERE {where_clause}"
            cursor.execute(count_query, params)
            total = cursor.fetchone()["total"]

            # Get paginated results
            offset = (page - 1) * size
            
            order_by = "last_seen_at DESC, id DESC"
            if sort == "newest":
                order_by = "last_seen_at DESC, id DESC"
            elif sort == "closing_soon":
                order_by = "deadline ASC NULLS LAST, id ASC"
            
            select_query = f"""
                SELECT 
                    id, org_name, title, location_raw, country_iso, 
                    level_norm, deadline, apply_url, last_seen_at,
                    mission_tags, international_eligible, org_type,
                    impact_domain, functional_role, experience_level, sdgs,
                    matched_keywords, confidence_overall, low_confidence,
                    quality_score, quality_grade, quality_issues, needs_review,
                    latitude, longitude, is_remote, geocoding_source,
                    source_id::text AS source_id
                FROM jobs 
                WHERE {where_clause}
                ORDER BY {order_by}
                LIMIT %s OFFSET %s
            """
            
            cursor.execute(select_query, params + [size, offset])
            rows = cursor.fetchall()

            # Convert rows to dict and format dates
            items = []
            for row in rows:
                item = dict(row)
                # Convert deadline to string if present
                if item.get('deadline'):
                    item['deadline'] = item['deadline'].isoformat()
                # Convert last_seen_at to string if present
                if item.get('last_seen_at'):
                    item['last_seen_at'] = item['last_seen_at'].isoformat()
                # Convert UUID to string
                if item.get('id'):
                    item['id'] = str(item['id'])
                
                # Compute and attach relevance reasons
                item['reasons'] = self._compute_reasons(item, q, filters)
                
                # Ensure enrichment fields are properly formatted
                # PostgreSQL arrays are already returned as Python lists, but ensure they're not None
                if item.get('impact_domain') is None:
                    item['impact_domain'] = []
                if item.get('functional_role') is None:
                    item['functional_role'] = []
                if item.get('sdgs') is None:
                    item['sdgs'] = []
                if item.get('matched_keywords') is None:
                    item['matched_keywords'] = []
                
                items.append(item)

            return {
                "items": items,
                "total": total,
                "page": page,
                "size": size,
            }

        except Exception as e:
            # Log error but don't crash - return empty results
            logger.error(f"Database search error: {redact_exception(e)}")
            return {
                "items": [],
                "total": 0,
                "page": page,
                "size": size,
            }
        finally:
            # Always close cursor and connection
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    async def _get_database_facets(self) -> dict[str, dict[str, int]]:
        """Facet counts: DB work off the event loop (UX-11 / stage 7)."""
        empty = {
            "country_iso": {},
            "level_norm": {},
            "mission_tags": {},
            "international_eligible": {},
        }
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._get_database_facets_sync),
                timeout=PUBLIC_DB_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.error("Database facets timed out after %s s", PUBLIC_DB_TIMEOUT_SECONDS)
            return empty
        except Exception as e:
            logger.error("Database facets worker failed: %s", redact_exception(e))
            return empty

    def _get_database_facets_sync(self) -> dict[str, dict[str, int]]:
        """Get facet counts from database using GROUP BY queries"""
        if not psycopg2:
            return {
                "country_iso": {},
                "level_norm": {},
                "mission_tags": {},
                "international_eligible": {},
            }

        conn_params = db_config.get_connection_params()
        if not conn_params:
            return {
                "country_iso": {},
                "level_norm": {},
                "mission_tags": {},
                "international_eligible": {},
            }

        conn = None
        cursor = None
        try:
            conn = psycopg2.connect(**conn_params, connect_timeout=1)
            cursor = conn.cursor(cursor_factory=RealDictCursor)

            # Get country_iso facets (limit 50)
            cursor.execute("""
                SELECT country_iso, COUNT(*) as count
                FROM jobs
                WHERE status = 'active' 
                AND deleted_at IS NULL
                AND (deadline IS NULL OR deadline >= CURRENT_DATE)
                AND country_iso IS NOT NULL
                GROUP BY country_iso
                ORDER BY count DESC
                LIMIT 50
            """)
            country_facets = {row["country_iso"]: row["count"] for row in cursor.fetchall()}

            # Get level_norm facets (limit 50)
            cursor.execute("""
                SELECT level_norm, COUNT(*) as count
                FROM jobs
                WHERE status = 'active' 
                AND deleted_at IS NULL
                AND (deadline IS NULL OR deadline >= CURRENT_DATE)
                AND level_norm IS NOT NULL
                GROUP BY level_norm
                ORDER BY count DESC
                LIMIT 50
            """)
            level_facets = {row["level_norm"]: row["count"] for row in cursor.fetchall()}

            # Get international_eligible facets
            cursor.execute("""
                SELECT international_eligible, COUNT(*) as count
                FROM jobs
                WHERE status = 'active' 
                AND deleted_at IS NULL
                AND (deadline IS NULL OR deadline >= CURRENT_DATE)
                AND international_eligible IS NOT NULL
                GROUP BY international_eligible
                ORDER BY count DESC
            """)
            international_facets = {
                str(row["international_eligible"]).lower(): row["count"] 
                for row in cursor.fetchall()
            }

            # Get mission_tags facets using UNNEST (top 10)
            cursor.execute("""
                SELECT tag, COUNT(*) as count
                FROM jobs, UNNEST(mission_tags) as tag
                WHERE status = 'active' 
                AND deleted_at IS NULL
                AND (deadline IS NULL OR deadline >= CURRENT_DATE)
                GROUP BY tag
                ORDER BY count DESC
                LIMIT 10
            """)
            tags_facets = {row["tag"]: row["count"] for row in cursor.fetchall()}

            return {
                "country_iso": country_facets,
                "level_norm": level_facets,
                "mission_tags": tags_facets,
                "international_eligible": international_facets,
            }

        except Exception as e:
            logger.error("Database facets error: %s", redact_exception(e))
            return {
                "country_iso": {},
                "level_norm": {},
                "mission_tags": {},
                "international_eligible": {},
            }
        finally:
            # Always close cursor and connection
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    async def get_facets(self) -> dict[str, Any]:
        base = {
            "enabled": True,
            "facets": {
                "country": {},
                "level_norm": {},
                "mission_tags": {},
                "international_eligible": {}
            }
        }
        
        if self.meili_enabled and self.meili_client:
            try:
                index = self.meili_client.index(self.meili_index_name)
                
                # Calculate today's date for Meilisearch filter
                from datetime import date
                today_str = date.today().isoformat()
                
                search_result = index.search("", {
                    "facets": ["country_iso", "level_norm", "mission_tags", "international_eligible"],
                    "limit": 0,
                    "filter": f"status = 'active' AND (deadline IS NULL OR deadline >= {today_str})"
                })
                
                facet_distribution = search_result.get("facetDistribution", {})
                
                base["facets"]["country"] = facet_distribution.get("country_iso", {}) or {}
                base["facets"]["level_norm"] = facet_distribution.get("level_norm", {}) or {}
                base["facets"]["mission_tags"] = facet_distribution.get("mission_tags", {}) or {}
                base["facets"]["international_eligible"] = facet_distribution.get("international_eligible", {}) or {}
                
                return base
            except Exception as e:
                logger.error(f"Meilisearch facets error: {redact_exception(e)}, falling back to database")
        
        if self.db_enabled:
            try:
                facets = await self._get_database_facets()
                base["facets"]["country"] = facets.get("country_iso", {}) or {}
                base["facets"]["level_norm"] = facets.get("level_norm", {}) or {}
                base["facets"]["mission_tags"] = facets.get("mission_tags", {}) or {}
                base["facets"]["international_eligible"] = facets.get("international_eligible", {}) or {}
            except Exception as e:
                logger.error("Database facets error: %s", redact_exception(e))
                base["enabled"] = False
                base["error"] = FACETS_UNAVAILABLE
        else:
            base["enabled"] = False

        return base
    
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
        """Base job columns; D-7 dates only when the W-69 migration is applied."""
        from contracts.d7 import d7_columns_ready

        cols = SearchService._JOB_BY_ID_COLUMNS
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
            "working_end_at",
            "expired_at",
            "deleted_at",
        ):
            value = job.get(key)
            if value is not None and hasattr(value, "isoformat"):
                job[key] = value.isoformat()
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
        closed/expired rows answer 404; admin inspection uses admin routes. DB/Meili
        work runs off the event loop (UX-11 / stage 7).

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
                        if not is_open_job(job):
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
                    # Do not fall through to Meilisearch after a DB failure (stale index
                    # may lack deleted_at). Fail closed for the public surface (503, T6-01).
                    raise JobLookupUnavailable("database job lookup failed") from e
                finally:
                    if conn:
                        conn.close()

        if self.meili_enabled and self.meili_client:
            try:
                index = self.meili_client.index(self.meili_index_name)
                doc = index.get_document(job_id)
                if doc:
                    if isinstance(doc, dict):
                        doc = {
                            k: v
                            for k, v in doc.items()
                            if not k.startswith("_") and k != "raw_metadata"
                        }
                    if not is_open_job(doc):
                        return None
                    self._attach_facts_safe(doc, job_id)
                    return {
                        "status": "ok",
                        "data": doc,
                        "source": "meili",
                    }
            except Exception as e:
                logger.warning(f"Failed to get job from Meilisearch: {redact_exception(e)}")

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
                                    **KEEPALIVES)
            
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            # LOCAL: the setting ends with this transaction, so it never reaches a pooled session.
            cursor.execute(f"SET LOCAL statement_timeout = {int(ADMIN_STATUS_STATEMENT_TIMEOUT_MS)}")
            
            # Get row counts for jobs and sources tables
            cursor.execute("SELECT COUNT(*) as count FROM jobs")
            jobs_count = cursor.fetchone()['count']
            
            # Get count of active jobs (what's visible on frontend) - exclude expired
            cursor.execute("""
                SELECT COUNT(*) as count 
                FROM jobs 
                WHERE status = 'active' 
                AND deleted_at IS NULL
                AND (deadline IS NULL OR deadline >= CURRENT_DATE)
            """)
            active_jobs_count = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) as count FROM sources")
            sources_count = cursor.fetchone()['count']
            
            # Get job counts by source for breakdown (only active, non-expired jobs, what's visible on frontend)
            cursor.execute("""
                SELECT 
                    s.id::text as source_id,
                    s.org_name,
                    COUNT(j.id) as job_count
                FROM sources s
                LEFT JOIN jobs j ON j.source_id = s.id 
                    AND j.status = 'active' 
                    AND j.deleted_at IS NULL
                    AND (j.deadline IS NULL OR j.deadline >= CURRENT_DATE)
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
    
    async def get_search_status(self) -> dict[str, Any]:
        """Get search engine status - always returns valid JSON"""
        try:
            if not self.meili_enabled:
                logger.debug(f"[search_status] Meilisearch not enabled. Error: {self.meili_error}")
                return {
                    "enabled": False,
                    "error": MEILI_UNAVAILABLE if self.meili_error else "Meilisearch not configured"
                }
            
            if not self.meili_client:
                logger.warning("[search_status] Meilisearch client is None despite being enabled")
                return {
                    "enabled": False,
                    "error": "Meilisearch client not initialized"
                }
            
            # Try to get index stats
            try:
                index = self.meili_client.index(self.meili_index_name)
                stats = index.get_stats()
                
                result = {
                    "enabled": True,
                    "index": {
                        "name": self.meili_index_name,
                        "stats": {
                            "numberOfDocuments": stats.number_of_documents,
                            "isIndexing": stats.is_indexing,
                        }
                    }
                }
                
                if self.last_reindexed_at:
                    result["index"]["lastReindexedAt"] = self.last_reindexed_at
                
                logger.debug(f"[search_status] Success: {stats.number_of_documents} documents, indexing={stats.is_indexing}")
                return result
                
            except Exception as index_error:
                logger.error(f"[search_status] Failed to get index stats: {redact_exception(index_error)}", exc_info=True)
                # Try to reconnect or reinitialize
                try:
                    self._init_meilisearch()
                    # Retry once
                    index = self.meili_client.index(self.meili_index_name)
                    stats = index.get_stats()
                    return {
                        "enabled": True,
                        "index": {
                            "name": self.meili_index_name,
                            "stats": {
                                "numberOfDocuments": stats.number_of_documents,
                                "isIndexing": stats.is_indexing,
                            }
                        }
                    }
                except Exception as retry_error:
                    logger.error(f"[search_status] Retry also failed: {redact_exception(retry_error)}")
                    return {
                        "enabled": False,
                        "error": MEILI_UNAVAILABLE
                    }
                    
        except Exception as e:
            logger.error(f"[search_status] Unexpected error in get_search_status: {redact_exception(e)}", exc_info=True)
            return {
                "enabled": False,
                "error": MEILI_UNAVAILABLE
            }
    
    async def get_search_settings(self) -> dict[str, Any]:
        """Get current Meilisearch index settings for verification"""
        if not self.meili_enabled:
            return {
                "enabled": False,
                "error": MEILI_UNAVAILABLE if self.meili_error else "Meilisearch not configured"
            }
        
        if not self.meili_client:
            return {
                "enabled": False,
                "error": "Meilisearch client not initialized"
            }
        
        try:
            index = self.meili_client.index(self.meili_index_name)
            
            settings = index.get_settings()
            
            return {
                "enabled": True,
                "index": self.meili_index_name,
                "settings": {
                    "searchableAttributes": settings.get("searchableAttributes", []),
                    "filterableAttributes": settings.get("filterableAttributes", []),
                    "sortableAttributes": settings.get("sortableAttributes", []),
                    "rankingRules": settings.get("rankingRules", []),
                    "stopWords": settings.get("stopWords", []),
                    "synonyms": settings.get("synonyms", {}),
                    "distinctAttribute": settings.get("distinctAttribute"),
                    "typoTolerance": settings.get("typoTolerance", {}),
                    "faceting": settings.get("faceting", {})
                }
            }
        except Exception as e:
            logger.error("Failed to get Meilisearch settings: %s", _redacted(e))
            return {
                "enabled": False,
                "error": MEILI_UNAVAILABLE
            }
    
    async def _eligible_ids(self, hit_ids):
        """Ids that pass the public eligibility predicate. None means the check failed."""
        if not hit_ids:
            return set()
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._eligible_ids_sync, hit_ids),
                timeout=PUBLIC_DB_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning("eligibility check timed out after %s s", PUBLIC_DB_TIMEOUT_SECONDS)
            return None
        except Exception as exc:
            logger.warning("eligibility check worker failed: %s", redact_exception(exc))
            return None

    def _eligible_ids_sync(self, hit_ids):
        if not psycopg2:
            return None
        conn_params = db_config.get_connection_params()
        if not conn_params:
            return None
        conn = None
        cursor = None
        try:
            conn = psycopg2.connect(**conn_params, connect_timeout=1)
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id::text FROM jobs
                WHERE id::text = ANY(%s)
                AND status = 'active'
                AND deleted_at IS NULL
                AND (deadline IS NULL OR deadline >= CURRENT_DATE)
                """,
                ([str(job_id) for job_id in hit_ids],),
            )
            return {row[0] for row in cursor.fetchall()}
        except Exception as exc:
            logger.warning("eligibility check failed: %s", redact_exception(exc))
            return None
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    async def project_committed(self, project_ids, remove_ids) -> None:
        """Read committed rows and update Meilisearch. This does not write jobs."""
        if not self.meili_enabled or not self.meili_client:
            return
        index = self.meili_client.index(self.meili_index_name)
        remove = [str(job_id) for job_id in (remove_ids or [])]
        if remove:
            index.delete_documents(remove)
        ids = [str(job_id) for job_id in (project_ids or [])]
        if not ids or not psycopg2:
            return
        conn_params = db_config.get_connection_params()
        if not conn_params:
            return
        conn = None
        cursor = None
        try:
            conn = psycopg2.connect(**conn_params, connect_timeout=5)
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            cursor.execute(
                """
                SELECT
                    id, org_name, title, location_raw, country, country_iso,
                    level_norm, deadline, apply_url, last_seen_at,
                    mission_tags, international_eligible, status,
                    work_modality, benefits, policy_flags, donor_context,
                    crisis_type, response_phase, humanitarian_cluster,
                    contract_urgency, contract_duration_months,
                    compensation_visible, compensation_type,
                    compensation_min_usd, compensation_max_usd,
                    compensation_currency, compensation_confidence,
                    raw_metadata,
                    impact_domain, impact_confidences, functional_role, functional_confidences,
                    experience_level, estimated_experience_years, experience_confidence,
                    sdgs, sdg_confidences, sdg_explanation, matched_keywords,
                    confidence_overall, low_confidence, low_confidence_reason
                FROM jobs
                WHERE id::text = ANY(%s)
                AND status = 'active'
                AND deleted_at IS NULL
                AND (deadline IS NULL OR deadline >= CURRENT_DATE)
                """,
                (ids,),
            )
            rows = list(cursor.fetchall())
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
        eligible = {str(row["id"]) for row in rows}
        documents, _skipped = self._documents_from_rows(rows)
        if documents:
            index.add_documents(documents, primary_key="id")
        dropped = [job_id for job_id in ids if job_id not in eligible]
        if dropped:
            index.delete_documents(dropped)

    def _remove_stale_documents(self, index, eligible_ids) -> int:
        """Delete index ids that are not eligible. Does not wipe the index first."""
        listed = []
        offset = 0
        try:
            while True:
                page = index.get_documents({"limit": 1000, "offset": offset, "fields": ["id"]})
                results = getattr(page, "results", None)
                if results is None and isinstance(page, dict):
                    results = page.get("results", [])
                if not results:
                    break
                for doc in results:
                    doc_id = getattr(doc, "id", None)
                    if doc_id is None and isinstance(doc, dict):
                        doc_id = doc.get("id")
                    if doc_id is not None:
                        listed.append(str(doc_id))
                if len(results) < 1000:
                    break
                offset += 1000
            stale = stale_document_ids(listed, eligible_ids)
            if stale:
                index.delete_documents(stale)
            return len(stale)
        except Exception:
            logger.exception("stale document removal failed")
            return 0

    def _documents_from_rows(self, rows):
        """Build Meilisearch documents from eligible job rows."""
        documents = []
        skipped_count = 0
        
        for row in rows:
            raw_doc = dict(row)
            
            # Normalize using comprehensive normalizer
            country_iso = normalize.to_iso_country(raw_doc.get('country'))
            if not country_iso:
                country_iso = raw_doc.get('country_iso')
            
            level_norm = normalize.norm_level(raw_doc.get('level_norm'))
            
            mission_tags = normalize.norm_tags(raw_doc.get('mission_tags'))
            
            international_eligible = normalize.to_bool(raw_doc.get('international_eligible'))
            
            work_modality = normalize.norm_modality(raw_doc.get('work_modality'))
            
            benefits = normalize.norm_benefits(raw_doc.get('benefits'))
            
            policy_flags = normalize.norm_policy(raw_doc.get('policy_flags'))
            
            donor_context = normalize.norm_donors(raw_doc.get('donor_context'))
            
            # Parse contract duration if string
            contract_duration = raw_doc.get('contract_duration_months')
            if contract_duration is None and raw_doc.get('contract_urgency'):
                contract_duration = normalize.parse_contract_duration(raw_doc.get('contract_urgency'))
            
            # Track unknowns
            unknowns = []
            
            # Capture unknown mission tags
            raw_tags = raw_doc.get('mission_tags', [])
            if raw_tags and isinstance(raw_tags, list):
                for tag in raw_tags:
                    if tag and tag not in mission_tags:
                        unknowns.append({'field': 'mission_tags', 'value': tag})
            
            # Capture unknown benefits
            raw_benefits = raw_doc.get('benefits', [])
            if raw_benefits and isinstance(raw_benefits, list):
                for benefit in raw_benefits:
                    if benefit and benefit not in benefits:
                        unknowns.append({'field': 'benefits', 'value': benefit})
            
            # Capture unknown policy flags
            raw_policies = raw_doc.get('policy_flags', [])
            if raw_policies and isinstance(raw_policies, list):
                for policy in raw_policies:
                    if policy and policy not in policy_flags:
                        unknowns.append({'field': 'policy_flags', 'value': policy})
            
            # Capture unknown donors
            raw_donors = raw_doc.get('donor_context', [])
            if raw_donors and isinstance(raw_donors, list):
                for donor in raw_donors:
                    if donor and donor not in donor_context:
                        unknowns.append({'field': 'donor_context', 'value': donor})
            
            # Merge with existing raw_metadata.unknown
            existing_metadata = raw_doc.get('raw_metadata', {})
            if isinstance(existing_metadata, dict):
                existing_unknowns = existing_metadata.get('unknown', [])
                if isinstance(existing_unknowns, list):
                    unknowns.extend(existing_unknowns)
            
            deadline = raw_doc.get('deadline')
            last_seen_at = raw_doc.get('last_seen_at')
            
            # Extract enrichment fields
            impact_domain = raw_doc.get('impact_domain', []) or []
            functional_role = raw_doc.get('functional_role', []) or []
            experience_level = raw_doc.get('experience_level')
            sdgs = raw_doc.get('sdgs', []) or []
            matched_keywords = raw_doc.get('matched_keywords', []) or []
            
            normalized_doc = {
                'id': str(raw_doc['id']) if raw_doc.get('id') else None,
                'org_name': raw_doc.get('org_name'),
                'title': raw_doc.get('title'),
                'location_raw': raw_doc.get('location_raw'),
                'country_iso': country_iso,
                'level_norm': level_norm,
                'deadline': deadline.isoformat() if deadline else None,
                'apply_url': raw_doc.get('apply_url'),
                'last_seen_at': last_seen_at.isoformat() if last_seen_at else None,
                'mission_tags': mission_tags if mission_tags else [],
                'international_eligible': international_eligible,
                'work_modality': work_modality,
                'benefits': benefits if benefits else [],
                'policy_flags': policy_flags if policy_flags else [],
                'donor_context': donor_context if donor_context else [],
                'crisis_type': raw_doc.get('crisis_type', []),
                'response_phase': raw_doc.get('response_phase'),
                'humanitarian_cluster': raw_doc.get('humanitarian_cluster', []),
                'contract_urgency': raw_doc.get('contract_urgency'),
                'contract_duration_months': contract_duration,
                'compensation_visible': raw_doc.get('compensation_visible', False),
                'compensation_type': raw_doc.get('compensation_type'),
                'compensation_min_usd': raw_doc.get('compensation_min_usd'),
                'compensation_max_usd': raw_doc.get('compensation_max_usd'),
                'compensation_currency': raw_doc.get('compensation_currency'),
                'status': raw_doc.get('status', 'active'),
                'impact_domain': impact_domain,
                'functional_role': functional_role,
                'experience_level': experience_level,
                'sdgs': sdgs,
                'matched_keywords': matched_keywords,
                'low_confidence': raw_doc.get('low_confidence', False),
                'raw_metadata': {
                    'unknown': unknowns
                }
            }
            
            if not normalized_doc.get('id') or not normalized_doc.get('title'):
                skipped_count += 1
                continue
            
            documents.append(normalized_doc)
        
        return documents, skipped_count

    async def reindex_jobs(self) -> dict[str, Any]:
        """Reindex all active jobs from database to Meilisearch"""
        if not self.meili_enabled or not self.meili_client:
            return {
                "indexed": 0,
                "skipped": 0,
                "duration_ms": 0,
                "error": "Meilisearch not enabled or configured"
            }
        
        if not psycopg2:
            return {
                "indexed": 0,
                "skipped": 0,
                "duration_ms": 0,
                "error": "Database driver not available"
            }
        
        conn_params = db_config.get_connection_params()
        if not conn_params:
            return {
                "indexed": 0,
                "skipped": 0,
                "duration_ms": 0,
                "error": "Database not configured"
            }
        
        start_time = time.time()
        conn = None
        cursor = None
        
        try:
            conn = psycopg2.connect(**conn_params, connect_timeout=5)
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            
            cursor.execute("""
                SELECT 
                    id, org_name, title, location_raw, country, country_iso,
                    level_norm, deadline, apply_url, last_seen_at, 
                    mission_tags, international_eligible, status,
                    work_modality, benefits, policy_flags, donor_context,
                    crisis_type, response_phase, humanitarian_cluster,
                    contract_urgency, contract_duration_months,
                    compensation_visible, compensation_type, 
                    compensation_min_usd, compensation_max_usd,
                    compensation_currency, compensation_confidence,
                    raw_metadata,
                    impact_domain, impact_confidences, functional_role, functional_confidences,
                    experience_level, estimated_experience_years, experience_confidence,
                    sdgs, sdg_confidences, sdg_explanation, matched_keywords,
                    confidence_overall, low_confidence, low_confidence_reason
                FROM jobs
                WHERE status = 'active'
                AND deleted_at IS NULL
                AND (deadline IS NULL OR deadline >= CURRENT_DATE)
                ORDER BY created_at DESC
            """)
            
            rows = cursor.fetchall()
            
            documents, skipped_count = self._documents_from_rows(rows)
            index = self.meili_client.index(self.meili_index_name)
            
            batch_size = 500
            indexed_count = 0
            
            for i in range(0, len(documents), batch_size):
                batch = documents[i:i + batch_size]
                index.add_documents(batch, primary_key='id')
                indexed_count += len(batch)

            eligible_ids = [str(row["id"]) for row in rows if row.get("id")]
            self._remove_stale_documents(index, eligible_ids)
            
            duration_ms = int((time.time() - start_time) * 1000)
            
            # Update last reindexed timestamp
            self.last_reindexed_at = datetime.utcnow().isoformat() + 'Z'
            
            # Log reindex summary (dev-only)
            env = os.getenv("AIDJOBS_ENV", "").lower()
            if env == "dev":
                logger.info(
                    f"[analytics] reindex complete: indexed={indexed_count} "
                    f"skipped={skipped_count} duration={duration_ms}ms"
                )
            
            return {
                "indexed": indexed_count,
                "skipped": skipped_count,
                "duration_ms": duration_ms
            }
            
        except Exception as e:
            duration_ms = int((time.time() - start_time) * 1000)
            logger.error("Failed to reindex jobs: %s", _redacted(e))
            return {
                "indexed": 0,
                "skipped": 0,
                "duration_ms": duration_ms,
                "error": f"Unexpected error (ref {current_request_id()[:8] or 'unavailable'})",
            }
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()


search_service = SearchService()
