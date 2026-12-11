"""Admin probe of a careers address (ledger W-40, pull request 1).

One read of the address, and nothing is written: no source row, no crawl run, no saved page.
The recruitment system is recognised from the address by the feed readers' own rules, in order:
ATS / API readers (first_request), then RSS readers that declare first_request (the UN careers
feed), then one HTML page request. If a feed matches, exactly one feed request is sent;
Greenhouse's detail pages are not opened. Later listing pages are refused, so a probe is one
listing read. Every request goes through the fetch policy (contracts/outbound.fetch_url).
Admission's verdict per row is reported, as Simulate does.
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

from contracts.outbound import FetchError, crawl_budget, fetch_message, fetch_url
from contracts.reader import Request, Response
from contracts.refusal import refusal
from crawler_v2.cornerstone import cornerstone_listing_url, cornerstone_probe_allows
from crawler_v2.oracle import oracle_probe_allows
from crawler_v2.readers import api_readers, resolve_feed_request, rss_readers
from crawler_v2.simulate import simulate_api, simulate_html, simulate_rss

# The whole probe, every hop included, and the requests it may send: robots.txt, the address,
# and at most a few redirects.
PROBE_SECONDS = 20.0
CORNERSTONE_PROBE_SECONDS = 45.0
PROBE_REQUESTS = 6
ADDRESS_MAX_LENGTH = 2048
TEXT_MAX_LENGTH = 200
SAMPLE_ROWS = 3

ADDRESS_REFUSED = "Enter a careers address that starts with http:// or https:// and names a host."
ADDRESS_TOO_LONG = "The careers address is too long."
NO_ANSWER = "The address did not answer in time."
UNREADABLE = "The address did not return a readable listing."
NO_READ = "The address could not be read."


def address_refusal(url: str) -> Optional[str]:
    """Why the address is refused before any request, or None when it may be read."""
    if not url or len(url) > ADDRESS_MAX_LENGTH:
        return ADDRESS_TOO_LONG if url else ADDRESS_REFUSED
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return ADDRESS_REFUSED
    if parts.scheme not in ("http", "https") or not host:
        return ADDRESS_REFUSED
    return None


def _cap(value: Any) -> Any:
    if isinstance(value, str) and len(value) > TEXT_MAX_LENGTH:
        return value[:TEXT_MAX_LENGTH] + "…"
    return value


def _refused(stop: Optional[str], status: int, *, note: Optional[str] = None) -> Dict[str, Any]:
    if stop:
        text = f"Refused: {stop}"
    elif status:
        text = f"HTTP {status}"
    else:
        text = NO_READ
    if note:
        text = f"{text} {note}"
    return {"ok": False, "error": text, "error_category": "runtime"}


def _unreadable() -> Dict[str, Any]:
    return {"ok": False, "error": UNREADABLE, "error_category": "runtime"}


def _report(summary: Dict[str, Any], suggested_type: str) -> Dict[str, Any]:
    """Only the fields the admin needs; no response body, and sample rows with capped text."""
    sample = [
        {key: _cap(value) for key, value in row.items()}
        for row in summary["sample"][:SAMPLE_ROWS]
    ]
    return {
        "ok": True,
        "suggested_source_type": suggested_type,
        "reader": summary["reader"],
        "strategy": summary["strategy"],
        "count": summary["count"],
        "expected": summary["expected"],
        "pages": summary["pages"],
        "complete": summary["complete"],
        "stop": _cap(summary["stop"]),
        "admitted": summary["admitted"],
        "rejected": summary["rejected"],
        "rejected_by_reason": summary["rejected_by_reason"],
        "fill_rates": summary["fill_rates"],
        "fill_basis": "Share of the admitted rows of this one listing read. Stored fill (W-39) "
                      "is measured after the jobs are saved.",
        "sample": sample,
    }


async def _workday_html_fallback_note(url: str) -> str:
    """One GET of a Workday board URL after CXS refuse; detection only (Pillar D)."""
    from crawler_v2.fallback_detect import fallback_note_for_probe
    from crawler_v2.simple_crawler import _html_request_headers
    from crawler_v2.workday import workday_board

    if workday_board(url) is None:
        return ""
    try:
        result = await fetch_url(url, headers=_html_request_headers(), timeout=30.0)
    except FetchError:
        return fallback_note_for_probe(None)
    except Exception:
        return fallback_note_for_probe(None)
    stop = refusal(result.status_code, result.headers, result.text)
    if stop or result.status_code != 200 or not result.text:
        challenge = bool(stop and "challenge" in stop.lower())
        if challenge and result.text:
            return fallback_note_for_probe(result.text, challenge=True)
        return fallback_note_for_probe(None)
    return fallback_note_for_probe(result.text)


async def _read(url: str, db_url: str) -> Dict[str, Any]:
    from crawler_v2.api_crawler import SimpleAPICrawler
    from crawler_v2.rss_crawler import SimpleRSSCrawler
    from crawler_v2.simple_crawler import SimpleCrawler, _html_request_headers
    from crawler_v2.workday import workday_board

    source = {"careers_url": url}
    api_crawler = SimpleAPICrawler(db_url)
    chosen, feed_request = resolve_feed_request(api_readers(api_crawler), source)
    if chosen is not None and feed_request is not None:
        headers = {"Accept": feed_request.accept} if feed_request.accept else None
        answer = await api_crawler.fetch_api_response(
            feed_request.url,
            headers=headers,
            budget_group=getattr(chosen, "budget_group", None),
            method=getattr(feed_request, "method", None) or "GET",
            json_body=getattr(feed_request, "json_body", None),
        )
        if answer.stop or answer.status != 200 or not answer.body:
            # The feed's stop is a fixed word: a refusal or challenge label, a fixed fetch
            # message, or "fetch failed" (api_crawler never passes a raw fetch error on).
            note = None
            if workday_board(url) is not None:
                note = await _workday_html_fallback_note(url)
            return _refused(answer.stop, answer.status, note=note or None)
        try:
            # fetch=None: the reader does not open detail pages (Greenhouse) for a probe.
            # Oracle's listing HTML has no jobs, so this reader may fetch the first
            # requisition page only.
            fetch = None
            if getattr(chosen, "name", "") == "oracle-listing":
                host = (urlsplit(feed_request.url).hostname or "").lower()
                group = getattr(chosen, "budget_group", None)
                used = {"n": 0}

                async def fetch(request: Request) -> Response:
                    if used["n"] >= 1 or not oracle_probe_allows(request.url, host):
                        return Response(0, "", stop="first page only")
                    if (request.method or "GET") != "GET" or request.json_body:
                        return Response(0, "", stop="first page only")
                    used["n"] += 1
                    headers = {"Accept": request.accept} if request.accept else None
                    return await api_crawler.fetch_api_response(
                        request.url,
                        headers=headers,
                        budget_group=group,
                        method="GET",
                    )

            if getattr(chosen, "name", "") == "cornerstone-listing":
                host = (urlsplit(feed_request.url).hostname or "").lower()
                group = getattr(chosen, "budget_group", None)
                used = {"n": 0}

                async def fetch(request: Request) -> Response:
                    if used["n"] >= 1 or not cornerstone_probe_allows(request, host):
                        return Response(0, "", stop="first page only")
                    used["n"] += 1
                    headers = {"Accept": request.accept} if request.accept else {}
                    from crawler_v2.cornerstone import (
                        cornerstone_token_headers_allowed,
                    )

                    if cornerstone_token_headers_allowed(
                        request.url, request.method or "GET"
                    ):
                        for key, value in (
                            getattr(request, "headers", None) or {}
                        ).items():
                            if str(key).lower() in (
                                "authorization",
                                "csod-accept-language",
                            ):
                                headers[key] = value
                    return await api_crawler.fetch_api_response(
                        request.url,
                        headers=headers or None,
                        budget_group=group,
                        method=request.method or "GET",
                        json_body=request.json_body,
                    )

            return _report(await simulate_api(answer.body, url, fetch=fetch), "api")
        except ValueError:
            return _unreadable()

    # RSS readers that declare first_request (UN careers feed). Same fetch as Simulate/crawl.
    chosen, feed_request = resolve_feed_request(rss_readers(), source)
    if chosen is not None and feed_request is not None:
        answer = await SimpleRSSCrawler(db_url).fetch_feed_response(feed_request.url)
        if answer.stop or answer.status != 200 or not answer.body:
            return _refused(answer.stop, answer.status)
        try:
            return _report(await simulate_rss(answer.body, url), "rss")
        except ValueError:
            return _unreadable()

    try:
        result = await fetch_url(url, headers=_html_request_headers(), timeout=30.0)
    except FetchError as exc:
        return _refused(fetch_message(exc) or "fetch failed", 0)
    except Exception:
        return _refused("fetch failed", 0)
    stop = refusal(result.status_code, result.headers, result.text)
    if stop or result.status_code != 200:
        return _refused(stop or None, result.status_code)
    if not result.text:
        return {"ok": False, "error": "The page was empty.", "error_category": "runtime"}
    try:
        crawler = SimpleCrawler(db_url, store_html=False)
        return _report(await simulate_html(crawler, result.text, url), "html")
    except ValueError:
        return _unreadable()


async def probe_address(careers_url: str, db_url: str = "") -> Dict[str, Any]:
    """Read one careers address once. Writes nothing; sends at most PROBE_REQUESTS requests."""
    url = careers_url.strip()
    reason = address_refusal(url)
    if reason:
        return {"ok": False, "error": reason, "error_category": "validation"}
    seconds = (
        CORNERSTONE_PROBE_SECONDS if cornerstone_listing_url(url) else PROBE_SECONDS
    )
    try:
        async with asyncio.timeout(seconds):
            with crawl_budget(PROBE_REQUESTS, seconds):
                return await _read(url, db_url)
    except TimeoutError:
        return {"ok": False, "error": NO_ANSWER, "error_category": "runtime"}
