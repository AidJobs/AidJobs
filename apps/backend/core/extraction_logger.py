"""
Extraction Logger Module
Logs every extraction attempt with status and extracted fields for monitoring.
"""

import logging
import psycopg2
from typing import Dict, List, Optional
from datetime import datetime
import json

from app.log_safety import redact_exception

logger = logging.getLogger(__name__)

# One statement per crawl (C-5). A reject is written only when the source has no open
# ('resolved_at IS NULL') reject row with the same link and reason. A reject without a link
# cannot be told apart from another, so it is always written, as before. The blank-link test
# stays inside NOT EXISTS so the planner can make it one anti-join.
REJECTS_SQL = """
    INSERT INTO failed_inserts (source_url, error, payload, source_id, attempt_at, operation)
    SELECT r.url, r.reason, r.payload::jsonb, %(source_id)s::uuid, NOW(), 'reject'
      FROM unnest(%(urls)s::text[], %(reasons)s::text[], %(payloads)s::text[])
           AS r(url, reason, payload)
     WHERE NOT EXISTS (
           SELECT 1 FROM failed_inserts f
            WHERE r.url <> ''
              AND f.source_id = %(source_id)s::uuid
              AND f.operation = 'reject'
              AND f.resolved_at IS NULL
              AND f.source_url = r.url
              AND f.error = r.reason)
"""


def _storable(text: str) -> str:
    """Text PostgreSQL takes: no NUL and no lone surrogate. In one statement, one such value
    would lose every reject of the crawl; the per-row log lost only that row."""
    return text.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


def reject_rows(rejected) -> List[tuple]:
    """(link, reason, payload JSON) for each reject, as the per-row log wrote them; a repeat of
    the same link and reason within the batch is dropped."""
    rows = []
    seen = set()
    for job, reason in rejected:
        url = _storable(str(job.get("apply_url") or ""))
        reason = _storable(str(reason))
        if url and (url, reason) in seen:
            continue
        seen.add((url, reason))
        payload = {
            key: _storable(str(value)[:200])
            for key, value in job.items()
            if key != "admitted"
        }
        rows.append((url, reason, json.dumps(payload) if payload else None))
    return rows


def log_new_rejects(extraction_logger, rejected, source_id) -> None:
    """Record a crawl's admission rejects not seen before, in one insert. Do not raise."""
    if extraction_logger is None or not rejected:
        return
    try:
        extraction_logger.log_rejects(rejected, source_id)
    except Exception as e:
        logger.warning("Rejects not logged: %s", redact_exception(e))


class ExtractionLogger:
    """Logs extraction attempts and results"""
    
    def __init__(self, db_url: str):
        """
        Initialize extraction logger.
        
        Args:
            db_url: PostgreSQL connection string
        """
        self.db_url = db_url
    
    def _get_db_conn(self):
        """Get database connection"""
        return psycopg2.connect(self.db_url, connect_timeout=10)
    
    def log_extraction(
        self,
        url: str,
        status: str,
        source_id: Optional[str] = None,
        raw_page_id: Optional[str] = None,
        reason: Optional[str] = None,
        extracted_fields: Optional[Dict] = None,
        job_count: int = 0
    ) -> Optional[str]:
        """
        Log an extraction attempt.
        
        Args:
            url: The URL that was extracted
            status: Extraction status (OK, PARTIAL, EMPTY, DB_FAIL)
            source_id: Optional source ID
            raw_page_id: Optional raw page ID (from raw_pages table)
            reason: Optional reason for status
            extracted_fields: Optional extracted fields (for analysis)
            job_count: Number of jobs extracted
            
        Returns:
            Log entry ID if successful, None otherwise
        """
        conn = None
        try:
            conn = self._get_db_conn()
            with conn.cursor() as cur:
                # Prepare extracted_fields JSONB
                fields_json = None
                if extracted_fields:
                    # Limit size of extracted_fields to avoid huge JSONB
                    limited_fields = {}
                    for key, value in extracted_fields.items():
                        if isinstance(value, str) and len(value) > 500:
                            limited_fields[key] = value[:500] + "..."
                        else:
                            limited_fields[key] = value
                    fields_json = json.dumps(limited_fields)
                
                # Insert log entry
                cur.execute("""
                    INSERT INTO extraction_logs (
                        url, raw_page_id, status, reason,
                        extracted_fields, source_id, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s::JSONB, %s, NOW())
                    RETURNING id
                """, (
                    url,
                    raw_page_id,
                    status,
                    reason,
                    fields_json,
                    source_id
                ))
                
                log_id = cur.fetchone()[0]
                conn.commit()
                
                logger.debug(f"Logged extraction: {status} for {url[:50]}...")
                return str(log_id)
        
        except Exception as e:
            logger.error(f"Error logging extraction: {redact_exception(e)}")
            if conn:
                conn.rollback()
            return None
        finally:
            if conn:
                conn.close()
    
    def log_failed_insert(
        self,
        source_url: str,
        error: str,
        source_id: Optional[str] = None,
        raw_page_id: Optional[str] = None,
        payload: Optional[Dict] = None,
        operation: str = "insert"
    ) -> Optional[str]:
        """
        Log a failed insert attempt.
        
        Args:
            source_url: The URL of the job that failed
            error: Error message
            source_id: Optional source ID
            raw_page_id: Optional raw page ID
            payload: Optional job payload that failed
            operation: Operation type (insert, update, process)
            
        Returns:
            Log entry ID if successful, None otherwise
        """
        conn = None
        try:
            conn = self._get_db_conn()
            with conn.cursor() as cur:
                # Prepare payload JSONB
                payload_json = None
                if payload:
                    # Limit size of payload to avoid huge JSONB
                    limited_payload = {}
                    for key, value in payload.items():
                        if isinstance(value, str) and len(value) > 500:
                            limited_payload[key] = value[:500] + "..."
                        else:
                            limited_payload[key] = value
                    payload_json = json.dumps(limited_payload)
                
                # Insert failed insert log
                cur.execute("""
                    INSERT INTO failed_inserts (
                        source_url, error, payload, raw_page_id,
                        source_id, attempt_at, operation
                    )
                    VALUES (%s, %s, %s::JSONB, %s, %s, NOW(), %s)
                    RETURNING id
                """, (
                    source_url,
                    error,
                    payload_json,
                    raw_page_id,
                    source_id,
                    operation
                ))
                
                log_id = cur.fetchone()[0]
                conn.commit()
                
                logger.debug(f"Logged failed insert: {error[:50]}... for {source_url[:50]}...")
                return str(log_id)
        
        except Exception as e:
            logger.error(f"Error logging failed insert: {redact_exception(e)}")
            if conn:
                conn.rollback()
            return None
        finally:
            if conn:
                conn.close()

    def log_rejects(self, rejected, source_id: Optional[str]) -> Optional[int]:
        """
        Log a crawl's admission rejects ((job, reason) pairs) not seen before (REJECTS_SQL).

        Returns:
            The number of rows written, or None if the write failed
        """
        rows = reject_rows(rejected)
        if not rows:
            return 0
        urls, reasons, payloads = (list(column) for column in zip(*rows))
        conn = None
        try:
            conn = self._get_db_conn()
            with conn.cursor() as cur:
                cur.execute(REJECTS_SQL, {
                    "source_id": source_id,
                    "urls": urls,
                    "reasons": reasons,
                    "payloads": payloads,
                })
                written = cur.rowcount
            conn.commit()
            logger.debug("Logged %s new of %s rejects", written, len(rows))
            return written
        except Exception as e:
            logger.error(f"Error logging rejects: {redact_exception(e)}")
            if conn:
                conn.rollback()
            return None
        finally:
            if conn:
                conn.close()
    
    def get_extraction_stats(
        self,
        source_id: Optional[str] = None,
        hours: int = 24
    ) -> Dict:
        """
        Get extraction statistics for monitoring.
        
        Args:
            source_id: Optional source ID to filter by
            hours: Number of hours to look back
            
        Returns:
            Dictionary with statistics
        """
        conn = None
        try:
            conn = self._get_db_conn()
            with conn.cursor() as cur:
                # Build query
                if source_id:
                    cur.execute("""
                        SELECT 
                            status,
                            COUNT(*) as count
                        FROM extraction_logs
                        WHERE source_id = %s
                          AND created_at >= NOW() - INTERVAL '%s hours'
                        GROUP BY status
                    """, (source_id, hours))
                else:
                    cur.execute("""
                        SELECT 
                            status,
                            COUNT(*) as count
                        FROM extraction_logs
                        WHERE created_at >= NOW() - INTERVAL '%s hours'
                        GROUP BY status
                    """, (hours,))
                
                results = cur.fetchall()
                
                stats = {
                    'ok': 0,
                    'partial': 0,
                    'empty': 0,
                    'db_fail': 0,
                    'total': 0
                }
                
                for status, count in results:
                    status_lower = status.lower()
                    if status_lower in stats:
                        stats[status_lower] = count
                    stats['total'] += count
                
                return stats
        
        except Exception as e:
            logger.error(f"Error getting extraction stats: {redact_exception(e)}")
            return {'ok': 0, 'partial': 0, 'empty': 0, 'db_fail': 0, 'total': 0}
        finally:
            if conn:
                conn.close()
    
    def get_failed_inserts(
        self,
        source_id: Optional[str] = None,
        limit: int = 50,
        unresolved_only: bool = True,
        operation: Optional[str] = None
    ) -> List[Dict]:
        """
        Get failed insert logs.
        
        Args:
            source_id: Optional source ID to filter by
            limit: Maximum number of results
            unresolved_only: Only return unresolved failures
            operation: Optional operation type to filter by (e.g., 'validation', 'insert')
            
        Returns:
            List of failed insert dictionaries
        """
        conn = None
        try:
            conn = self._get_db_conn()
            with conn.cursor() as cur:
                # Build query
                query = """
                    SELECT 
                        id, source_url, error, payload, attempt_at, operation, source_id
                    FROM failed_inserts
                    WHERE 1=1
                """
                params = []
                
                if source_id:
                    query += " AND source_id::text = %s"
                    params.append(source_id)
                
                if unresolved_only:
                    query += " AND resolved_at IS NULL"
                
                if operation:
                    query += " AND operation = %s"
                    params.append(operation)
                
                query += " ORDER BY attempt_at DESC LIMIT %s"
                params.append(limit)
                
                cur.execute(query, params)
                
                results = []
                for row in cur.fetchall():
                    results.append({
                        'id': str(row[0]),
                        'source_url': row[1],
                        'error': row[2],
                        'payload': row[3],
                        'attempt_at': row[4].isoformat() if row[4] else None,
                        'operation': row[5],
                        'source_id': str(row[6]) if row[6] else None
                    })
                
                return results
        
        except Exception as e:
            logger.error(f"Error getting failed inserts: {redact_exception(e)}")
            return []
        finally:
            if conn:
                conn.close()

