"""API crawler: JSON reader behind the shared interface, one save step (ledger W-35 3b)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional, Tuple

import httpx
import psycopg2

from app.log_safety import redact_exception, stored_text
from contracts import job_check_mode, job_check_restore
from contracts.admission import (
    admit_batch,
    extraction_logger_for,
    log_admission_rejections,
    too_thin,
)
from contracts.canary import (
    append_message as canary_append_message,
)
from contracts.canary import (
    evaluate as canary_evaluate,
)
from contracts.canary import (
    previous_kept_from_logs,
    previous_reader_from_logs,
)
from contracts.outbound import FetchError, current_budget, fetch_message, fetch_url, host_group
from contracts.reader import Fetch, ListingResult, Request, Response
from contracts.refusal import refusal
from contracts.run_ownership import OwnershipLost, save_failure_outcome
from crawler_v2.feed_fields import job_from_json_item, jobs_array
from crawler_v2.job_pages import (
    BLANK_DESC_ENRICH_RUN_KIND,
    STRIP_WHITESPACE,
    link_key,
    saved_job,
)
from crawler_v2.listing_fingerprint import listing_ids_fingerprint
from crawler_v2.readers import (
    LISTING_READER,
    api_readers,
    read_listing,
    resolve_feed_request,
)
from crawler_v2.simple_crawler import _listing_outcome, enrich_jobs

logger = logging.getLogger(__name__)


class SimpleAPICrawler:
    """Fetch a JSON listing through the shared JSON reader and the one save step."""

    def __init__(self, db_url: str):
        self.db_url = db_url
        self.timeout = httpx.Timeout(30.0)
        self.extraction_logger = extraction_logger_for(db_url)
        self.quality_scorer = None
        try:
            from core.data_quality import get_quality_scorer

            self.quality_scorer = get_quality_scorer()
        except Exception as exc:
            logger.warning("Quality scorer not available: %s", exc)

    def _get_db_conn(self):
        return psycopg2.connect(self.db_url, connect_timeout=10)

    def _previous_kept_row(self, source_id: str):
        """(valid_count, observed) of the latest finished crawl for the source, or None."""
        if not self.db_url:
            return None
        try:
            conn = psycopg2.connect(self.db_url, connect_timeout=2)
        except Exception:
            return None
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT valid_count, observed
                    FROM crawl_logs
                    WHERE source_id = %s
                      AND status IS DISTINCT FROM 'running'
                    ORDER BY ran_at DESC NULLS LAST, id DESC
                    LIMIT 1
                    """,
                    (source_id,),
                )
                return cur.fetchone()
        except Exception:
            return None
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _saved_jobs_for_reader(self, source_id: str) -> Tuple[Dict, int, Any]:
        """For a reader that skips saved jobs' detail downloads (C-4), read only: the source's
        saved jobs by normalised link (stored title, deadline, whether the description is blank
        and its trimmed length, whether a posting day is stored), the source's listing crawl
        count (the rotation's turn) and the database's day. Run in a worker thread."""
        conn = self._get_db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '30s'")
                cur.execute(
                    "SELECT id, apply_url, title, deadline, deleted_at, "
                    "posted_on IS NOT NULL AS has_posted_on, "
                    "(description IS NULL OR btrim(description, %s) = '') AS description_blank, "
                    "char_length(btrim(description, %s)) AS description_chars "
                    "FROM jobs WHERE source_id = %s",
                    (STRIP_WHITESPACE, STRIP_WHITESPACE, str(source_id)),
                )
                saved: Dict[str, List] = {}
                rows = cur.fetchall()
                restorable = set()
                if job_check_mode.rule_switched_on() and any(row[4] is not None for row in rows):
                    restorable = job_check_restore.restorable_ids(cur, source_id)
                for row in rows:
                    job_id, apply_url, title, deadline, deleted_at, dated, blank, chars = row
                    saved.setdefault(link_key(apply_url), []).append(
                        saved_job(
                            job_id,
                            deadline,
                            hidden=deleted_at is not None,
                            description_blank=bool(blank),
                            title=title,
                            has_posted_on=bool(dated),
                            description_chars=chars,
                            restorable=str(job_id) in restorable,
                        )
                    )
                cur.execute(
                    "SELECT COUNT(*), CURRENT_DATE FROM crawl_logs WHERE source_id = %s"
                    " AND (run_kind IS NULL OR run_kind <> %s)",
                    (str(source_id), BLANK_DESC_ENRICH_RUN_KIND),
                )
                run_number, run_day = cur.fetchone()
            conn.rollback()
            return saved, int(run_number or 0), run_day
        finally:
            conn.close()

    def _previous_reader_name(self, source_id: str):
        """The latest extraction_logs reader for the source, or None."""
        if not self.db_url:
            return None
        try:
            conn = psycopg2.connect(self.db_url, connect_timeout=2)
        except Exception:
            return None
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT extracted_fields->>'reader'
                    FROM extraction_logs
                    WHERE source_id = %s
                      AND extracted_fields ? 'reader'
                    ORDER BY created_at DESC NULLS LAST, id DESC
                    LIMIT 1
                    """,
                    (source_id,),
                )
                row = cur.fetchone()
                return row[0] if row else None
        except Exception:
            return None
        finally:
            try:
                conn.close()
            except Exception:
                pass

    async def fetch_api_response(
        self,
        url: str,
        headers: Optional[Dict] = None,
        *,
        budget_group: Optional[str] = None,
        method: str = "GET",
        json_body: Optional[Dict] = None,
    ) -> Response:
        """Fetch the JSON body as a reader Response (stop set on refusal).

        `method` and `json_body` are forwarded to the fetch policy so Workday's approved
        search POST (contract §9) can run; the policy still refuses any other POST.
        """
        try:
            request_headers = {
                key: value
                for key, value in (headers or {}).items()
                if str(key).lower() not in ("user-agent", "from")
            }
            with host_group(budget_group):
                result = await fetch_url(
                    url,
                    method=method or "GET",
                    headers=request_headers,
                    timeout=float(self.timeout.connect or 30.0),
                    json_body=json_body,
                )
            refused = refusal(
                result.status_code, result.headers, result.text
            )
            if result.status_code != 200 or refused:
                logger.error("API fetch failed: HTTP %s", result.status_code)
                if refused:
                    stop = refused
                elif result.status_code:
                    stop = f"HTTP {result.status_code}"
                else:
                    stop = (
                        current_budget().refused
                        if current_budget() and current_budget().refused
                        else "fetch failed"
                    )
                return Response(result.status_code or 0, "", stop=str(stop or "fetch failed"))
            return Response(
                result.status_code,
                result.text or "",
                content_type=result.headers.get("content-type", "application/json")
                if getattr(result, "headers", None)
                else "application/json",
            )
        except FetchError as exc:
            logger.error("Error fetching API %s: %s", url, exc)
            # Only a fixed message leaves the fetch policy; any other error text is not echoed.
            reason = fetch_message(exc) or "fetch failed"
            return Response(0, "", stop=reason)
        except Exception as exc:
            logger.error("Error fetching API %s: %s", url, exc)
            return Response(0, "", stop="fetch failed")

    def _reader_fetch(self, budget_group: Optional[str] = None) -> Fetch:
        """Fetch callback for ATS readers (Greenhouse detail GET, Workday paging POST)."""

        async def fetch(request: Request) -> Response:
            headers = {}
            if request.accept:
                headers["Accept"] = request.accept
            from crawler_v2.cornerstone import cornerstone_token_headers_allowed

            if cornerstone_token_headers_allowed(
                request.url, request.method or "GET"
            ):
                for key, value in (getattr(request, "headers", None) or {}).items():
                    if str(key).lower() in ("authorization", "csod-accept-language"):
                        headers[key] = value
            return await self.fetch_api_response(
                request.url,
                headers=headers or None,
                budget_group=budget_group,
                method=request.method or "GET",
                json_body=request.json_body,
            )

        return fetch

    async def fetch_api(self, url: str, headers: Optional[Dict] = None) -> Optional[Dict]:
        """Backward-compatible parsed JSON, or None on failure."""
        answer = await self.fetch_api_response(url, headers=headers)
        if answer.stop or answer.status != 200 or not answer.body:
            return None
        try:
            return json.loads(answer.body)
        except (TypeError, ValueError):
            return None

    def extract_jobs_from_json(self, data: Dict, base_url: str) -> List[Dict]:
        """Backward-compatible extract for scripts; crawl and Simulate use the reader."""
        jobs = []
        for item in jobs_array(data):
            job = job_from_json_item(item, base_url)
            if job:
                jobs.append(job)
        return jobs

    def save_jobs(
        self,
        jobs: List[Dict],
        source_id: str,
        org_name: str,
        base_url: Optional[str] = None,
        *,
        run_token: Optional[str] = None,
        loop=None,
        thin: Optional[List[Dict]] = None,
    ) -> Dict:
        """The one shared save step (SimpleCrawler.save_jobs): field-contract shape, observation."""
        from crawler_v2.simple_crawler import SimpleCrawler

        return SimpleCrawler(self.db_url).save_jobs(
            jobs,
            source_id,
            org_name,
            base_url=base_url,
            run_token=run_token,
            loop=loop,
            thin=thin,
        )

    async def crawl_source(self, source: Dict, run=None) -> Dict:
        source_id = str(source["id"])
        org_name = source.get("org_name", "Unknown")
        careers_url = source["careers_url"]
        LISTING_READER.set("unknown")
        logger.info("Crawling API %s: %s", org_name, careers_url)

        try:
            readers = api_readers(self)
            chosen, feed_request = resolve_feed_request(readers, source)
            fetch_url_value = feed_request.url if feed_request else careers_url
            group = getattr(chosen, "budget_group", None) if chosen else None
            headers = {}
            if feed_request and feed_request.accept:
                headers["Accept"] = feed_request.accept
            first = await self.fetch_api_response(
                fetch_url_value,
                headers=headers or None,
                budget_group=group,
                method=(
                    getattr(feed_request, "method", None) if feed_request else None
                ) or "GET",
                json_body=(
                    getattr(feed_request, "json_body", None) if feed_request else None
                ),
            )
            if first.stop or first.status != 200 or not first.body:
                budget = current_budget()
                refused = budget.refused if budget is not None and budget.refused else first.stop
                return {
                    "status": "failed",
                    "message": (
                        f"Refused: {refused}" if refused else "Failed to fetch API"
                    ),
                    "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0},
                }

            reader_fetch = self._reader_fetch(group)
            if chosen is not None:
                read_source = source
                if getattr(chosen, "reads_saved_jobs", False):
                    try:
                        saved, turn, day = await asyncio.to_thread(
                            self._saved_jobs_for_reader, source_id
                        )
                    except Exception as exc:
                        # Downloading a detail never writes; without the saved jobs every
                        # row is new, as before C-4.
                        logger.warning(
                            "Saved jobs not read for the reader: %s", redact_exception(exc)
                        )
                        saved, turn, day = None, 0, None
                    read_source = dict(
                        source, saved_jobs=saved, saved_jobs_turn=turn, saved_jobs_day=day
                    )
                listing = await chosen.read(first, read_source, fetch=reader_fetch)
                if listing is None:
                    listing = ListingResult(chosen.name)
            else:
                listing = await read_listing(
                    readers, first, source, fetch=reader_fetch
                )
            LISTING_READER.set(listing.reader)
            jobs = list(listing.jobs)
            listing_report = listing.report()

            await asyncio.to_thread(enrich_jobs, jobs)
            if self.quality_scorer and jobs:
                for job in jobs:
                    try:
                        quality = self.quality_scorer.score_job(job)
                        job["quality_score"] = quality["score"]
                        job["quality_grade"] = quality["grade"]
                        job["quality_factors"] = quality["factors"]
                        job["quality_issues"] = quality["issues"]
                        job["needs_review"] = quality["needs_review"]
                    except Exception as exc:
                        logger.debug(
                            "Error scoring job %s: %s",
                            (job.get("title") or "")[:50],
                            exc,
                        )

            admitted, rejected = admit_batch(jobs, "api")
            await asyncio.to_thread(
                log_admission_rejections,
                self.extraction_logger or extraction_logger_for(self.db_url),
                rejected,
                source_id,
            )
            if run is None:
                raise OwnershipLost("crawl_source needs the run that owns the source")
            # A saved job's row whose detail was not read may lack the deadline and place an API
            # row needs; it is still a listed saved job, so the observation path records it seen.
            thin = [
                job
                for job, reason in rejected
                if too_thin(job, reason)
                or (job.get("page_not_read") and reason == "no_qualifying_structured_evidence")
            ]
            counts = await run.save(
                self.save_jobs, admitted, source_id, org_name, base_url=careers_url,
                thin=thin,
            )

            reader_name = listing.reader or "unknown"
            canary_warnings = canary_evaluate(
                page=first.body or "",
                readers=readers,
                reader_name=reader_name,
                rows_read=len(jobs),
                admitted=len(admitted),
                observed=int(counts.get("observed") or 0),
                previous_kept=previous_kept_from_logs(
                    lambda: self._previous_kept_row(source_id)
                ),
                previous_reader=previous_reader_from_logs(
                    lambda: self._previous_reader_name(source_id)
                ),
            )

            if self.extraction_logger:
                fields = {
                    "job_count": len(jobs),
                    "inserted": counts.get("inserted", 0),
                    "updated": counts.get("updated", 0),
                    "skipped": counts.get("skipped", 0),
                    "failed": counts.get("failed", 0),
                    "reader": reader_name,
                }
                if listing_report:
                    fields["listing_pages"] = listing_report.get("pages")
                    fields["listing_expected"] = listing_report.get("expected")
                    fields["listing_complete"] = listing_report.get("complete")
                    fields["listing_stop"] = listing_report.get("stop")
                if canary_warnings:
                    fields["canary"] = list(canary_warnings)
                await asyncio.to_thread(
                    self.extraction_logger.log_extraction,
                    url=careers_url,
                    status="OK" if jobs else "EMPTY",
                    source_id=source_id,
                    raw_page_id=None,
                    reason=None if jobs else "No jobs found",
                    extracted_fields=fields,
                    job_count=len(jobs),
                )

            report = dict(listing_report) if isinstance(listing_report, dict) else None
            listing_hash, listing_id_count = listing_ids_fingerprint(jobs)
            crawl_status, crawl_message = _listing_outcome(len(jobs), report)
            crawl_status, crawl_message = save_failure_outcome(
                crawl_status, crawl_message, counts
            )
            crawl_message = canary_append_message(crawl_message, canary_warnings)
            return {
                "status": crawl_status,
                "message": crawl_message,
                "listing": report,
                "listing_ids_hash": listing_hash,
                "listing_id_count": listing_id_count,
                "valid": len(admitted),
                "counts": {
                    "found": len(jobs),
                    "inserted": counts["inserted"],
                    "updated": counts["updated"],
                    "skipped": counts["skipped"],
                    "failed": counts.get("failed", 0),
                    "unrecorded": counts.get("unrecorded", 0),
                    "observed": counts.get("observed", 0),
                },
            }
        except Exception as exc:
            logger.error(
                "Error crawling API %s: %s", org_name, redact_exception(exc), exc_info=True
            )
            return {
                "status": "failed",
                "message": stored_text(exc, 200),
                "counts": {"found": 0, "inserted": 0, "updated": 0, "skipped": 0},
            }
