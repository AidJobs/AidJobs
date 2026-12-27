import os
import uuid
import logging
import time
import asyncio
from typing import Any, Optional, TYPE_CHECKING
from urllib.parse import urlparse

from app.db_config import db_config
from app.db_health import KEEPALIVES, fresh_login, log_cause
from app.log_safety import current_request_id, redact_exception
from app.normalizer import Normalizer
from app.analytics import analytics_tracker
from app.rerank import rerank_results
from core import normalize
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
MEILI_NOT_CONFIGURED = "Meilisearch not configured"
FACETS_UNAVAILABLE = "Facets unavailable"

# The admin dashboard's database status (four counting queries).
ADMIN_STATUS_CONNECT_TIMEOUT_SECONDS = 5
ADMIN_STATUS_STATEMENT_TIMEOUT_MS = 10000
ADMIN_STATUS_TIMEOUT_SECONDS = 20.0

# Public search / facets / single-job DB work (UX-11 / stage 7 follow-up).
PUBLIC_DB_TIMEOUT_SECONDS = 30.0

# PR #50's helper now lives in app.log_safety, with the same markers.
_redacted = redact_exception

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


class SearchService:
    # main.py's setup-status route still reads these two; there is no search engine client.
    meili_enabled = False
    meili_client = None

    def __init__(self):
        self.db_enabled = self._is_db_enabled()

    def _is_db_enabled(self) -> bool:
        return db_config.is_db_enabled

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

        result = None
        if self.db_enabled:
            result = await self._search_database(q, page, size, normalized_filters, sort)
            if result is not None:
                result["source"] = "db"

        if result is None:
            result = {
                "items": [],
                "total": 0,
                "page": page,
                "size": size,
                "source": "none",
            }

        # W-42: attach title facts after the page is chosen.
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
        source_map = {"db": "database", "none": "fallback"}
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

            # Public open set (status, not hidden, deadline still open).
            where_conditions = [open_jobs_sql()]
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
            cursor.execute(f"""
                SELECT country_iso, COUNT(*) as count
                FROM jobs
                WHERE {open_jobs_sql()}
                AND country_iso IS NOT NULL
                GROUP BY country_iso
                ORDER BY count DESC
                LIMIT 50
            """)
            country_facets = {row["country_iso"]: row["count"] for row in cursor.fetchall()}

            # Get level_norm facets (limit 50)
            cursor.execute(f"""
                SELECT level_norm, COUNT(*) as count
                FROM jobs
                WHERE {open_jobs_sql()}
                AND level_norm IS NOT NULL
                GROUP BY level_norm
                ORDER BY count DESC
                LIMIT 50
            """)
            level_facets = {row["level_norm"]: row["count"] for row in cursor.fetchall()}

            # Get international_eligible facets
            cursor.execute(f"""
                SELECT international_eligible, COUNT(*) as count
                FROM jobs
                WHERE {open_jobs_sql()}
                AND international_eligible IS NOT NULL
                GROUP BY international_eligible
                ORDER BY count DESC
            """)
            international_facets = {
                str(row["international_eligible"]).lower(): row["count"] 
                for row in cursor.fetchall()
            }

            # Get mission_tags facets using UNNEST (top 10)
            cursor.execute(f"""
                SELECT tag, COUNT(*) as count
                FROM jobs, UNNEST(mission_tags) as tag
                WHERE {open_jobs_sql()}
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

    # main.py's search status, settings, init and reindex routes still call these four.
    # Each keeps the answer those routes gave with no search engine configured.
    async def get_search_status(self) -> dict[str, Any]:
        return {"enabled": False, "error": MEILI_NOT_CONFIGURED}

    async def get_search_settings(self) -> dict[str, Any]:
        return {"enabled": False, "error": MEILI_NOT_CONFIGURED}

    def _init_meilisearch(self) -> None:
        return None

    async def reindex_jobs(self) -> dict[str, Any]:
        return {
            "indexed": 0,
            "skipped": 0,
            "duration_ms": 0,
            "error": "Meilisearch not enabled or configured",
        }


search_service = SearchService()
