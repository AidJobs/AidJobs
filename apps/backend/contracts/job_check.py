"""The per-job check (contract section 6; plan 8.3): what to fetch and what the answer means.

`check_job` makes one GET through the fetch policy, plus at most one listing GET per source
and session for a Cornerstone token or a Greenhouse board. Nothing here touches the database.
"""
from __future__ import annotations

import asyncio
import json
import re
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterable, Mapping
from urllib.parse import urlsplit

import httpcore

from contracts import job_check_page as pages
from contracts import job_check_urls as urls
from contracts import outbound
from contracts.refusal import refusal

OPEN = "open"
CLOSED = "closed"
UNKNOWN = "unknown"

FETCHED = "fetched"
REFUSED = "refused"
NETWORK = "network"
OWN_LIMIT = "own_limit"
ERROR = "error"
NO_FETCH = "no_fetch"

VALIDATED_SYSTEMS = frozenset({
    "greenhouse", "workable", "sites", "successfactors", "lever", "workday", "bamboohr",
    "teamtailor", "jobvite", "cornerstone", "eploy", "jazzhr", "personio", "ashby",
})
NO_FETCH_SYSTEMS = frozenset({"un"})
FIXED_HOST_LIMITS = {"sites": 3, "workday": 10}
SITES_HOSTS = urls.SITES_HOSTS

# Systems whose addresses carry an employer job identifier for the superseded-copy test.
SUPERSEDED_SYSTEMS = frozenset({
    "greenhouse", "workable", "lever", "workday", "successfactors", "jazzhr", "eploy",
    "cornerstone", "un",
})
SUPERSEDED_WINDOW = timedelta(days=7)

# The largest trial page was under 800 KB. A larger answer is refused whole, never cut.
MAX_BYTES = 2 * 1024 * 1024
STEP_TIMEOUT_SECONDS = 15.0
FETCH_TIMEOUT_SECONDS = 30.0
MAX_REDIRECTS = 5
# Politeness waits that would pass this budget end as our own limit.
CALL_BUDGET_SECONDS = 100.0
CALL_BUDGET_REQUESTS = 20
# Backstop for the whole call.
CALL_LIMIT_SECONDS = 120.0

# Reader.budget_group in crawler_v2/readers.py; each group is named after its system.
_GROUPED = frozenset({
    "greenhouse", "workable", "lever", "workday", "teamtailor", "jobvite", "cornerstone",
    "jazzhr", "personio", "ashby", "taleo", "breezy", "oracle",
})

_PAGE, _GREENHOUSE, _CORNERSTONE, _ORACLE = "page", "greenhouse", "cornerstone", "oracle"
_CSOD_DETAIL = re.compile(r"/services/x/job-requisition/v2/requisitions/[0-9]+/jobDetails")
_ORACLE_DETAIL = "/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"

_ERRORS = {
    "robots.txt refused the crawler": (REFUSED, "robots_refused"),
    "robots.txt asks for too long a delay": (REFUSED, "robots_delay"),
    "robots.txt unreachable": (NETWORK, "robots_unreachable"),
    "DNS resolution failed": (NETWORK, "dns"),
    "DNS resolution timed out": (NETWORK, "dns"),
    "timeout": (NETWORK, "timeout"),
    "time limit": (NETWORK, "time_limit"),
    "host busy": (OWN_LIMIT, "host_busy"),
    "shared host budget wait": (OWN_LIMIT, "group_budget"),
    "request budget used up": (OWN_LIMIT, "request_budget"),
    "time budget used up": (OWN_LIMIT, "time_budget"),
    "stopped after a refusal": (OWN_LIMIT, "stopped_after_refusal"),
    "robots.txt forbids this address": (ERROR, "robots_forbids"),
    "response exceeds size limit": (ERROR, "too_large"),
    "content encoding failed": (ERROR, "encoding"),
    "content encoding is not permitted": (ERROR, "encoding"),
    "redirect limit": (ERROR, "redirect_limit"),
    "redirect destination is missing": (ERROR, "bad_redirect"),
    "redirect destination is not permitted": (ERROR, "bad_redirect"),
    "redirect is not permitted": (ERROR, "bad_redirect"),
    "URL scheme or host is not permitted": (ERROR, "bad_url"),
    "destination host is not permitted": (ERROR, "blocked_url"),
    "destination port is not permitted": (ERROR, "blocked_url"),
    "destination address is not permitted": (ERROR, "blocked_url"),
    "unix sockets are not used": (ERROR, "blocked_url"),
    "method is not permitted": (ERROR, "bad_request"),
    "identity is not permitted": (ERROR, "bad_request"),
    "user agent is set by the policy": (ERROR, "bad_request"),
    "request body is not permitted": (ERROR, "bad_request"),
    "request header is not permitted": (ERROR, "bad_request"),
}
# Failures before any request could be sent.
_UNSENT = frozenset({"bad_url", "bad_request", "forbidden_endpoint"})

REASONS = frozenset({code for _, code in _ERRORS.values()} | {
    "posting", "moved_posting", "title", "api_title", "csod_open",
    "http_gone", "redirect_error", "redirect_listing", "closed_heading", "closed_phrase",
    "workday_unavailable", "csod_closed", "superseded",
    "refused", "server_error", "odd_status", "network", "fetch_error", "unreadable",
    "forbidden_endpoint", "no_fetch_system",
    "redirect_login", "redirect_other", "redirected_api", "unexpected_body",
    "redirect_fault", "error_keeps_job", "listing_with_posting",
    "unvalidated_closed", "closed_with_apply", "many_postings", "empty_shell", "no_evidence",
    "lever_noindex", "id_mismatch", "csod_status", "token_failed",
    "board_unknown", "board_missing", "board_unreadable", "board_lists_job",
    "oracle_missing", "oracle_gone",
})

_NETWORK_ERRORS = (httpcore.TimeoutException, httpcore.NetworkError, httpcore.ProtocolError,
                   TimeoutError, OSError)


@dataclass(frozen=True)
class CheckTarget:
    job_id: str
    source_id: str
    title: str
    apply_url: str
    careers_url: str
    source_read_recently: bool = False


@dataclass(frozen=True)
class CheckPlan:
    """`url` is the address to GET. For Cornerstone it is the detail address without
    `cultureId`, which `check_job` reads from the listing."""

    system: str
    validated: bool
    fetch: bool
    url: str
    host: str
    group: str | None
    fixed_limit: int | None
    needs_lock: bool


@dataclass(frozen=True)
class CheckResult:
    verdict: str
    outcome: str
    reason: str
    link_status: str
    fetched: bool
    status: int | None = None


@dataclass(frozen=True)
class CopyRow:
    job_id: str
    apply_url: str
    last_seen_at: datetime


class _Token:
    """A Cornerstone listing context, held in memory for one run only."""

    __slots__ = ("_context",)

    def __init__(self, context: dict):
        self._context = context

    def __repr__(self) -> str:
        return "<cornerstone context>"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("a Cornerstone context is never stored")


@dataclass(frozen=True)
class _Board:
    ids: frozenset[str]


@dataclass
class CheckSession:
    """Per-run cache of Cornerstone contexts and Greenhouse boards. Never persisted."""

    cache: dict = field(default_factory=dict, repr=False)

    def __reduce__(self):
        raise TypeError("a check session is never stored")


def _result(verdict: str, reason: str, status: int | None,
            outcome: str = FETCHED) -> CheckResult:
    if verdict == OPEN:
        link = "ok"
    elif verdict == CLOSED:
        link = "hard_404" if reason == "http_gone" else "soft_404"
    else:
        link = "inconclusive"
    return CheckResult(verdict, outcome, reason, link, True, status)


# --- planning ------------------------------------------------------------------------------


def system_for(careers_url: str, apply_url: str = "") -> str:
    """The hiring system of a source, read from its careers address, then the apply address.

    A SuccessFactors source whose careers address is a bare `/search` on its own domain is
    recognised only with an apply address.
    """
    return urls.system_for(careers_url, apply_url)


def _group(system: str) -> str | None:
    return system if system in _GROUPED else None


def _plan(system: str, validated: bool, url: str, group: str | None) -> CheckPlan:
    host = urls.host_of(url)
    fetched_system = urls.system_of(url)
    return CheckPlan(
        system=system, validated=validated, fetch=True, url=url, host=host, group=group,
        fixed_limit=FIXED_HOST_LIMITS.get(fetched_system),
        needs_lock=host in SITES_HOSTS,
    )


def _greenhouse_target(target: CheckTarget) -> tuple[str, str] | None:
    """(board token, job id) when the source's reader serves Greenhouse and the job is on
    that board."""
    careers, apply = urls.parse(target.careers_url), urls.parse(target.apply_url)
    if careers is None or apply is None or urls.greenhouse_board(careers) is None:
        return None
    from crawler_v2.ats_feeds import greenhouse_token
    token = greenhouse_token(target.careers_url)
    if not token:
        return None
    board = urls.greenhouse_board(apply)
    if board:
        other, job = board
        return (token, job) if job and other.lower() == token.lower() else None
    if urls.job_key("greenhouse", target.apply_url) is None:
        return None
    return token, urls.greenhouse_embedded_id(apply)


def _cornerstone_target(target: CheckTarget) -> tuple[str, str, str] | None:
    """(host, career site id, requisition id) when the job is on the source's own site."""
    careers, apply = urls.parse(target.careers_url), urls.parse(target.apply_url)
    if careers is None or apply is None or careers.host != apply.host:
        return None
    source, job = urls.cornerstone_parts(careers), urls.cornerstone_parts(apply)
    if not source or not job or not job[1] or source[0] != job[0]:
        return None
    if not re.fullmatch(r"[1-9][0-9]*", job[1]):
        return None
    return apply.host, job[0], job[1]


def _oracle_target(target: CheckTarget) -> tuple[str, str, str] | None:
    """(host, site number, job id). The reader reads the site number from the listing, which
    this check may not fetch, so only a site path that is itself a number is usable."""
    careers, apply = urls.parse(target.careers_url), urls.parse(target.apply_url)
    if careers is None or apply is None or careers.host != apply.host:
        return None
    source, job = urls.oracle_parts(careers), urls.oracle_parts(apply)
    if not source or source[1] or not job or not job[1] or source[0] != job[0]:
        return None
    site = urls.oracle_site_number(job[0])
    return (apply.host, site, job[1]) if site else None


def plan_check(target: CheckTarget) -> CheckPlan:
    try:
        return _plan_check(target)
    except Exception:  # noqa: BLE001  odd input becomes a plan that `check_job` refuses
        return CheckPlan("other", False, True, "", "", None, None, False)


def _plan_check(target: CheckTarget) -> CheckPlan:
    system = system_for(target.careers_url, target.apply_url)
    apply_url = target.apply_url.strip() if isinstance(target.apply_url, str) else ""
    if system in NO_FETCH_SYSTEMS:
        return CheckPlan(system, False, False, apply_url, urls.host_of(apply_url), None,
                         None, False)
    validated = system in VALIDATED_SYSTEMS
    fallback = _plan(system, False, apply_url, _group(urls.system_of(apply_url)))

    if system == "greenhouse":
        found = _greenhouse_target(target)
        if found is None:
            return fallback
        from crawler_v2.ats_feeds import greenhouse_job_url
        return _plan(system, validated, greenhouse_job_url(found[0], found[1]), _group(system))
    if system == "cornerstone":
        found = _cornerstone_target(target)
        if found is None:
            return fallback
        from crawler_v2.cornerstone import cornerstone_detail_url
        url = cornerstone_detail_url(found[0], found[2], 1).split("?", 1)[0]
        return _plan(system, validated, url, _group(system))
    if system == "oracle":
        found = _oracle_target(target)
        if found is None:
            return fallback
        from crawler_v2.oracle import oracle_detail_url
        return _plan(system, validated, oracle_detail_url(*found), _group(system))
    if system in ("successfactors", "eploy"):
        careers_host = urls.host_of(target.careers_url)
        if careers_host and careers_host != fallback.host:
            return fallback
    if system in VALIDATED_SYSTEMS and not urls.is_job_address(system, apply_url):
        return fallback
    return _plan(system, validated, apply_url, fallback.group)


def _kind(plan: CheckPlan, target: CheckTarget) -> str:
    address = urls.parse(plan.url)
    if address is None:
        return _PAGE
    if plan.system == "greenhouse" and address.host == urls.GREENHOUSE_API_HOST:
        board = urls.greenhouse_board(address)
        found = _greenhouse_target(target) if board and board[1] else None
        if found and (found[0].lower(), found[1]) == (board[0].lower(), board[1]):
            return _GREENHOUSE
        return _PAGE
    if plan.system == "cornerstone" and _CSOD_DETAIL.fullmatch(address.path):
        return _CORNERSTONE
    if plan.system == "oracle" and address.path == _ORACLE_DETAIL:
        return _ORACLE
    return _PAGE


# --- results without a fetch ---------------------------------------------------------------


def no_fetch_result(plan: CheckPlan) -> CheckResult:
    return CheckResult(UNKNOWN, NO_FETCH, "no_fetch_system", "inconclusive", False)


def superseded_result() -> CheckResult:
    return CheckResult(CLOSED, NO_FETCH, "superseded", "soft_404", False)


def employer_job_id(system: str, apply_url: str) -> str | None:
    """The employer's identifier of a job, scoped to its employer, or None."""
    if system not in SUPERSEDED_SYSTEMS:
        return None
    if system not in VALIDATED_SYSTEMS and system != "un":
        return None
    key = urls.job_key(system, apply_url)
    if key is None or not key[0]:
        return None
    return f"{system}:{key[0]}:{key[1]}"


def find_superseded(system: str, target: CopyRow, others: Iterable[CopyRow], *,
                    now: datetime) -> str | None:
    """The id of the newest copy of the same employer job seen later and in the last 7 days."""
    key = employer_job_id(system, target.apply_url)
    if key is None or target.last_seen_at is None:
        return None
    earliest = now - SUPERSEDED_WINDOW
    best: CopyRow | None = None
    for other in others:
        seen = other.last_seen_at
        if (other.job_id == target.job_id or seen is None or seen <= target.last_seen_at
                or seen < earliest):
            continue
        if best is not None and (seen, str(other.job_id)) <= (best.last_seen_at,
                                                              str(best.job_id)):
            continue
        if employer_job_id(system, other.apply_url) == key:
            best = other
    return best.job_id if best is not None else None


# --- verdicts ------------------------------------------------------------------------------


def _json(body: str):
    try:
        return json.loads(body or "")
    except (ValueError, RecursionError):
        return None


def _status_result(status: int, headers: dict[str, str], body: str) -> CheckResult | None:
    """The result a refusal or a failure status gives by itself."""
    if refusal(status, headers, body):
        return _result(UNKNOWN, "refused", status, REFUSED)
    if status >= 500:
        return _result(UNKNOWN, "server_error", status, NETWORK)
    if status not in (200, 404, 410):
        return _result(UNKNOWN, "odd_status", status)
    return None


def _moved(start: str, final: str) -> bool:
    if not final or final == start:
        return False
    a, b = urlsplit(start), urlsplit(final)
    return (a.hostname, a.path.rstrip("/")) != (b.hostname, b.path.rstrip("/"))


def _judge_api(kind: str, plan: CheckPlan, target: CheckTarget, body: str) -> tuple[str, str]:
    data = _json(body)
    if not isinstance(data, dict):
        return UNKNOWN, "unexpected_body"
    title = target.title or ""
    if kind == _GREENHOUSE:
        board = urls.greenhouse_board(urls.parse(plan.url))
        if not board or str(data.get("id")) != board[1]:
            return UNKNOWN, "id_mismatch"
        if pages.title_matches(title, data.get("title")):
            return OPEN, "api_title"
        return UNKNOWN, "no_evidence"
    if kind == _CORNERSTONE:
        detail = data.get("data")
        if not isinstance(detail, dict):
            return UNKNOWN, "unexpected_body"
        state = detail.get("requisitionStatusId")
        if type(state) is not int:
            return UNKNOWN, "csod_status"
        if state in (3, 4):
            return (CLOSED, "csod_closed") if plan.validated else (UNKNOWN, "unvalidated_closed")
        if state != 2:
            return UNKNOWN, "csod_status"
        if pages.title_matches(title, detail.get("displayTitle")):
            return OPEN, "csod_open"
        return UNKNOWN, "no_evidence"
    found = _oracle_target(target)
    items = data.get("items")
    if found is None or not isinstance(items, list):
        return UNKNOWN, "unexpected_body"
    item = items[0] if items and isinstance(items[0], dict) else None
    if item is None or str(item.get("Id") or "").strip() != found[2]:
        return UNKNOWN, "oracle_missing"
    if pages.title_matches(title, item.get("Title")):
        return OPEN, "api_title"
    return UNKNOWN, "no_evidence"


def _lowered(headers: Mapping[str, str] | None) -> dict[str, str]:
    return {str(k).lower(): str(v) for k, v in (headers or {}).items()}


def _board_known(target: CheckTarget) -> bool:
    return bool(target.source_read_recently and _greenhouse_target(target))


def classify_response(plan: CheckPlan, target: CheckTarget, *, status: int, final_url: str,
                      headers: Mapping[str, str], body: str,
                      board_exists: bool | None = None) -> CheckResult:
    if not plan.fetch or plan.system in NO_FETCH_SYSTEMS:
        return no_fetch_result(plan)
    status = int(status)
    body = body or ""
    headers = _lowered(headers)
    early = _status_result(status, headers, body)
    if early is not None:
        return early
    try:
        kind = _kind(plan, target)
    except Exception:  # noqa: BLE001
        return _result(UNKNOWN, "unreadable", status, ERROR)
    if status in (404, 410):
        if kind == _GREENHOUSE:
            exists = _board_known(target) if board_exists is None else board_exists
            if not exists:
                return _result(UNKNOWN, "board_unknown" if board_exists is None
                               else "board_missing", status)
        if kind == _ORACLE and not plan.validated:
            # Oracle answers a missing job with an empty list; a 404 here is unexplained.
            return _result(UNKNOWN, "oracle_gone", status)
        return _result(CLOSED, "http_gone", status)
    if len(body) > MAX_BYTES:
        return _result(UNKNOWN, "too_large", status, ERROR)
    try:
        if kind == _PAGE:
            verdict, reason = pages.judge(plan.system, plan.validated, target.title or "",
                                          plan.url, final_url or plan.url, headers, body)
        elif _moved(plan.url, final_url):
            verdict, reason = UNKNOWN, "redirected_api"
        else:
            verdict, reason = _judge_api(kind, plan, target, body)
    except Exception:  # noqa: BLE001  an unreadable page is can't tell
        return _result(UNKNOWN, "unreadable", status, ERROR)
    return _result(verdict, reason, status)


def classify_error(error: BaseException) -> CheckResult:
    if isinstance(error, outbound.FetchError):
        outcome, reason = _ERRORS.get(outbound.fetch_message(error) or "",
                                      (ERROR, "fetch_error"))
    elif isinstance(error, _NETWORK_ERRORS):
        outcome, reason = NETWORK, "network"
    else:
        outcome, reason = ERROR, "fetch_error"
    fetched = outcome != OWN_LIMIT and reason not in _UNSENT
    return CheckResult(UNKNOWN, outcome, reason, "inconclusive", fetched)


# --- fetching ------------------------------------------------------------------------------

_HTML = {"Accept": "text/html,*/*"}
_JSON = {"Accept": "application/json"}


async def _get(url: str, group: str | None,
               headers: dict[str, str]) -> outbound.FetchResult | CheckResult:
    try:
        with outbound.host_group(group):
            answer = await outbound.fetch_url(
                url, method="GET", headers=dict(headers), timeout=STEP_TIMEOUT_SECONDS,
                total_timeout=FETCH_TIMEOUT_SECONDS, max_bytes=MAX_BYTES,
                max_redirects=MAX_REDIRECTS)
    except Exception as exc:  # noqa: BLE001  every failure becomes a result
        return classify_error(exc)
    if len(answer.body or b"") > MAX_BYTES:
        return _result(UNKNOWN, "too_large", None, ERROR)
    return answer


def _classify(plan: CheckPlan, target: CheckTarget, answer: outbound.FetchResult,
              board_exists: bool | None = None) -> CheckResult:
    return classify_response(plan, target, status=answer.status_code,
                             final_url=answer.url or plan.url, headers=answer.headers,
                             body=answer.text, board_exists=board_exists)


def _remember(session: CheckSession, key: tuple, value):
    if not (isinstance(value, CheckResult) and value.outcome == OWN_LIMIT):
        session.cache[key] = value
    return value


async def _greenhouse_board(token: str, plan: CheckPlan,
                            session: CheckSession) -> _Board | CheckResult:
    key = ("greenhouse", token.lower())
    if key in session.cache:
        return session.cache[key]
    from crawler_v2.ats_feeds import greenhouse_list_url, looks_like_greenhouse

    url = greenhouse_list_url(token, content=False)
    answer = await _get(url, plan.group, _JSON)
    if isinstance(answer, CheckResult):
        return _remember(session, key, answer)
    status, body = int(answer.status_code), answer.text
    early = _status_result(status, _lowered(answer.headers), body)
    if early is not None:
        return _remember(session, key, early)
    if status in (404, 410):
        return _remember(session, key, _result(UNKNOWN, "board_missing", status))
    data = None if _moved(url, answer.url) else _json(body)
    if not looks_like_greenhouse(data):
        return _remember(session, key, _result(UNKNOWN, "board_unreadable", status))
    ids = frozenset(str(item.get("id")) for item in data["jobs"] if isinstance(item, dict))
    return _remember(session, key, _Board(ids))


async def _check_greenhouse(plan: CheckPlan, target: CheckTarget,
                            session: CheckSession) -> CheckResult:
    answer = await _get(plan.url, plan.group, _JSON)
    if isinstance(answer, CheckResult):
        return answer
    result = _classify(plan, target, answer)
    if result.reason != "board_unknown":
        return result
    token, job = urls.greenhouse_board(urls.parse(plan.url))
    board = await _greenhouse_board(token, plan, session)
    if isinstance(board, CheckResult):
        return board
    if job in board.ids:
        return _result(UNKNOWN, "board_lists_job", result.status)
    return _classify(plan, target, answer, board_exists=True)


def _usable_token(value: str) -> bool:
    return bool(value) and all(0x20 < ord(c) < 0x7F for c in value)


async def _cornerstone_token(target: CheckTarget, plan: CheckPlan,
                             session: CheckSession) -> _Token | CheckResult:
    key = ("cornerstone", str(target.source_id), plan.host)
    if key in session.cache:
        return session.cache[key]
    from crawler_v2 import cornerstone

    listing = cornerstone.cornerstone_listing_url(target.careers_url)
    parts = cornerstone.cornerstone_listing_parts(listing) if listing else None
    if parts is None or parts[0] != plan.host:
        return CheckResult(UNKNOWN, ERROR, "bad_url", "inconclusive", False)
    answer = await _get(listing, plan.group, _HTML)
    if isinstance(answer, CheckResult):
        return _remember(session, key, answer)
    status, body = int(answer.status_code), answer.text
    early = _status_result(status, _lowered(answer.headers), body)
    if early is not None and early.outcome != FETCHED:
        return _remember(session, key, early)
    context = None
    if status == 200 and urls.host_of(answer.url or listing) == plan.host:
        try:
            if cornerstone.cornerstone_marks(body):
                context = cornerstone.cornerstone_context(body)
        except ValueError:
            context = None
    if (context is None or str(context["cid"]) != parts[1]
            or not _usable_token(context["token"])):
        return _remember(session, key, _result(UNKNOWN, "token_failed", status, ERROR))
    return _remember(session, key, _Token(context))


async def _check_cornerstone(plan: CheckPlan, target: CheckTarget,
                             session: CheckSession) -> CheckResult:
    found = _cornerstone_target(target)
    if found is None or found[0] != plan.host:
        return CheckResult(UNKNOWN, ERROR, "bad_url", "inconclusive", False)
    token = await _cornerstone_token(target, plan, session)
    if isinstance(token, CheckResult):
        return token
    from crawler_v2 import cornerstone

    url = cornerstone.cornerstone_detail_url(found[0], found[2], token._context["cultureID"])
    headers = {**cornerstone.cornerstone_headers(token._context), **_JSON}
    answer = await _get(url, plan.group, headers)
    if isinstance(answer, CheckResult):
        return answer
    return _classify(plan, target, answer)


async def _check(plan: CheckPlan, target: CheckTarget, session: CheckSession) -> CheckResult:
    kind = _kind(plan, target)
    if kind == _GREENHOUSE:
        return await _check_greenhouse(plan, target, session)
    if kind == _CORNERSTONE:
        return await _check_cornerstone(plan, target, session)
    answer = await _get(plan.url, plan.group, _JSON if kind == _ORACLE else _HTML)
    if isinstance(answer, CheckResult):
        return answer
    return _classify(plan, target, answer)


async def _bounded(plan: CheckPlan, target: CheckTarget, session: CheckSession) -> CheckResult:
    budget = (nullcontext() if outbound.current_budget() is not None
              else outbound.crawl_budget(CALL_BUDGET_REQUESTS, CALL_BUDGET_SECONDS))
    with budget:
        try:
            async with asyncio.timeout(CALL_LIMIT_SECONDS):
                return await _check(plan, target, session)
        except TimeoutError:
            return _result(UNKNOWN, "time_limit", None, NETWORK)


def check_job(target: CheckTarget, session: CheckSession, *,
              plan: CheckPlan | None = None) -> CheckResult:
    """Check one job. Synchronous, for a worker thread without a running event loop."""
    started = False
    try:
        plan = plan or plan_check(target)
        if not plan.fetch or plan.system in NO_FETCH_SYSTEMS:
            return no_fetch_result(plan)
        if system_for(target.careers_url, target.apply_url) in NO_FETCH_SYSTEMS:
            return no_fetch_result(plan)
        address = urls.parse(plan.url)
        if address is None:
            return CheckResult(UNKNOWN, ERROR, "bad_url", "inconclusive", False)
        if address.host == urls.UN_HOST:
            return no_fetch_result(plan)
        if urls.is_forbidden_endpoint(address):
            return CheckResult(UNKNOWN, ERROR, "forbidden_endpoint", "inconclusive", False)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            return CheckResult(UNKNOWN, ERROR, "fetch_error", "inconclusive", False)
        started = True
        return asyncio.run(_bounded(plan, target, session))
    except Exception:  # noqa: BLE001  every failure becomes a result
        return CheckResult(UNKNOWN, ERROR, "fetch_error", "inconclusive", started)
