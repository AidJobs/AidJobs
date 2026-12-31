"""Per-job check: fetching through the fetch policy, with the fetch faked (plan 8.3)."""
import asyncio
import dataclasses
import json
import pickle
import socket
import subprocess
import sys
import threading
from pathlib import Path

import httpcore
import pytest

from contracts import outbound
from tests.test_job_check import ADDRESSES, ORACLE, TITLE, fixture, job_check, page, target

GH_API = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
GH_JOB = f"{GH_API}/5064150007"
GH_GONE = '{"status":404,"error":"Job not found"}'
CSOD = "https://projecthope.csod.com"
CSOD_LISTING = f"{CSOD}/ux/ats/careersite/2/home"
CSOD_DETAIL = f"{CSOD}/services/x/job-requisition/v2/requisitions/2010/jobDetails?cultureId=1"
SECRET = "zz" + "ListingValue" + "93"


class FakeFetch:
    def __init__(self):
        self.calls = []
        self.answers = {}
        self.default = (200, page(title=TITLE))

    def on(self, url, answer):
        self.answers[url] = answer

    async def __call__(self, url, **kw):
        self.calls.append({"url": url, "group": outbound.current_host_group(), **kw})
        answer = self.answers.get(url, self.default)
        if callable(answer):
            answer = await answer(url)
        if isinstance(answer, BaseException):
            raise answer
        status, body, *rest = answer
        final = rest[0] if rest else url
        headers = rest[1] if len(rest) > 1 else {}
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        return outbound.FetchResult(status, headers, data, final, int(final != url))

    @property
    def urls(self):
        return [c["url"] for c in self.calls]


@pytest.fixture
def fetch(monkeypatch):
    fake = FakeFetch()
    monkeypatch.setattr(outbound, "fetch_url", fake)
    return fake


def check(t, session=None, **kw):
    result = job_check.check_job(t, session or job_check.CheckSession(), **kw)
    assert result.reason in job_check.REASONS
    return result


def listing(value=SECRET):
    return fixture("cornerstone_listing.html").replace("__LISTING_VALUE__", value)


def csod(status=2):
    return json.dumps({"data": {"displayTitle": TITLE, "requisitionStatusId": status}})


# --- one GET -------------------------------------------------------------------------------


@pytest.mark.parametrize("system", sorted(set(ADDRESSES) - {"un", "cornerstone"}))
def test_one_get_in_the_readers_group(fetch, system):
    t = target(system)
    plan = job_check.plan_check(t)
    check(t)
    assert len(fetch.calls) == 1
    call = fetch.calls[0]
    assert call["url"] == plan.url
    assert call["method"] == "GET"
    assert call.get("json_body") is None
    assert call["group"] == plan.group
    assert {k.lower() for k in call["headers"]} == {"accept"}
    assert 0 < call["max_bytes"] <= outbound.MAX_RESPONSE_BYTES
    assert outbound.current_host_group() is None


def test_the_whole_body_is_read(fetch):
    filler = "<p>Field teams need support across the region.</p>" * 2000
    fetch.default = (200, page(title=TITLE, body=filler + "<p>This job is closed.</p>"))
    assert check(target()).verdict == "closed"


def test_given_plan_is_used(fetch):
    t = target()
    plan = dataclasses.replace(job_check.plan_check(t), validated=False)
    fetch.default = (200, page(title=TITLE, body="<p>This job is closed.</p>"))
    assert check(t, plan=plan).verdict == "unknown"


def test_un_is_never_fetched(fetch):
    t = target("un")
    result = check(t)
    assert (result.verdict, result.outcome, result.fetched) == ("unknown", "no_fetch", False)
    forced = dataclasses.replace(job_check.plan_check(t), fetch=True, url=t.apply_url)
    assert check(t, plan=forced).outcome == "no_fetch"
    api = "https://careers.un.org/api/public/opening/jo/123456/en"
    assert check(target("other", apply=api)).outcome == "no_fetch"
    assert fetch.calls == []


def test_bamboohr_detail_endpoint_is_never_fetched(fetch):
    result = check(target("bamboohr", apply="https://acme.bamboohr.com/careers/56/detail"))
    assert (result.verdict, result.outcome, result.fetched) == ("unknown", "error", False)
    assert fetch.calls == []


@pytest.mark.parametrize("url", ["", "   ", "mailto:jobs", "ftp://example.org/x", "/relative",
                                 "http://[bad"])
def test_unusable_address(fetch, url):
    result = check(target("other", apply=url))
    assert (result.verdict, result.outcome, result.reason, result.fetched) == (
        "unknown", "error", "bad_url", False)
    assert fetch.calls == []


def test_odd_input_is_an_error(fetch):
    result = check(target("other", apply=5))
    assert (result.outcome, result.reason, result.fetched) == ("error", "bad_url", False)
    for t, kw in ((None, {"plan": job_check.plan_check(target())}),
                  (target(), {"plan": object()})):
        result = check(t, **kw)
        assert (result.verdict, result.outcome, result.reason, result.fetched) == (
            "unknown", "error", "internal_error", False)
    assert fetch.calls == []


def test_call_from_a_running_loop_is_an_error(fetch):
    async def inner():
        return check(target())

    result = asyncio.run(inner())
    assert (result.outcome, result.reason, result.fetched) == ("error", "fetch_error", False)
    assert fetch.calls == []


def test_unexpected_failure_while_checking_is_an_internal_error(fetch, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("private detail")

    monkeypatch.setattr(job_check, "_classify", broken)
    caplog.set_level("WARNING")
    result = check(target())
    assert (result.verdict, result.outcome, result.reason, result.fetched) == (
        "unknown", "error", "internal_error", True)
    assert "private" not in repr(result) + caplog.text
    assert "RuntimeError" in caplog.text


def test_unexpected_planning_failure_is_an_internal_error(fetch, monkeypatch, caplog):
    def broken(target):
        raise ImportError("crawler helper missing")

    monkeypatch.setattr(job_check, "_greenhouse_target", broken)
    caplog.set_level("WARNING")
    result = check(target("greenhouse"))
    assert (result.verdict, result.outcome, result.reason, result.fetched) == (
        "unknown", "error", "internal_error", False)
    assert "crawler helper missing" not in caplog.text
    assert "ImportError" in caplog.text
    assert fetch.calls == []


def test_expected_fetch_failures_stay_fetch_error(fetch):
    fetch.default = ValueError("private detail")
    result = check(target())
    assert (result.outcome, result.reason) == ("error", "fetch_error")


def test_runs_in_a_worker_thread(fetch):
    out = []
    worker = threading.Thread(target=lambda: out.append(check(target())))
    worker.start()
    worker.join(10)
    assert out[0].verdict == "open"


def test_crawler_helpers_load_lazily():
    assert hasattr(job_check, "check_job")
    code = ("import sys; from contracts import job_check as j; "
            "j.plan_check(j.CheckTarget('1','2','t','https://jobs.lever.co/a/b','"
            "https://jobs.lever.co/a')); "
            "assert 'crawler_v2' not in sys.modules")
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True,
                          timeout=60)
    assert done.returncode == 0, done.stderr


# --- failures ------------------------------------------------------------------------------

ERRORS = [
    ("robots.txt refused the crawler", "refused"),
    ("robots.txt asks for too long a delay", "refused"),
    ("robots.txt unreachable", "network"),
    ("DNS resolution failed", "network"),
    ("DNS resolution timed out", "network"),
    ("timeout", "network"),
    ("time limit", "network"),
    ("host busy", "own_limit"),
    ("shared host budget wait", "own_limit"),
    ("request budget used up", "own_limit"),
    ("time budget used up", "own_limit"),
    ("stopped after a refusal", "own_limit"),
    ("robots.txt forbids this address", "error"),
    ("response exceeds size limit", "error"),
    ("redirect limit", "error"),
    ("redirect is not permitted", "error"),
    ("content encoding failed", "error"),
    ("destination address is not permitted", "error"),
    ("something else", "error"),
]


@pytest.mark.parametrize("message,outcome", ERRORS)
def test_fetch_errors(fetch, message, outcome):
    fetch.default = outbound.FetchError(message)
    result = check(target())
    assert (result.verdict, result.outcome, result.link_status) == (
        "unknown", outcome, "inconclusive")
    assert result == job_check.classify_error(outbound.FetchError(message))
    if outcome == "own_limit":
        assert result.fetched is False
    if outcome in ("network", "refused"):
        assert result.fetched is True


def test_every_policy_message_has_a_code():
    for message in outbound.FETCH_MESSAGES:
        result = job_check.classify_error(outbound.FetchError(message))
        assert result.reason in job_check.REASONS and result.reason != "fetch_error", message


@pytest.mark.parametrize("error", [
    httpcore.ConnectError("x"), httpcore.ReadError("x"), httpcore.ReadTimeout("x"),
    httpcore.RemoteProtocolError("x"), socket.gaierror("x"), ConnectionResetError("x"),
    TimeoutError("x"), OSError("x"),
])
def test_raw_network_errors(fetch, error):
    fetch.default = error
    result = check(target())
    assert (result.verdict, result.outcome) == ("unknown", "network")


def test_other_errors_never_repeat_their_text(fetch):
    fetch.default = ValueError("private detail")
    result = check(target())
    assert (result.verdict, result.outcome) == ("unknown", "error")
    assert "private" not in repr(result)


def test_oversized_body_is_an_error(fetch):
    fetch.default = (200, b"x" * (job_check.MAX_BYTES + 1))
    result = check(target())
    assert (result.verdict, result.outcome, result.reason) == ("unknown", "error", "too_large")


def test_refusal_and_5xx(fetch):
    fetch.default = (429, "")
    assert check(target()).outcome == "refused"
    fetch.default = (503, "")
    assert check(target()).outcome == "network"


def test_total_time_is_bounded(fetch, monkeypatch):
    assert 30 <= job_check.CALL_BUDGET_SECONDS <= job_check.CALL_LIMIT_SECONDS <= 150

    async def hang(url):
        await asyncio.sleep(30)

    fetch.default = hang
    monkeypatch.setattr(job_check, "CALL_LIMIT_SECONDS", 0.05)
    result = check(target())
    assert (result.verdict, result.outcome) == ("unknown", "network")


def test_waiting_for_our_own_budget_is_a_skip(monkeypatch):
    import time

    async def never(*a, **k):
        raise AssertionError("no request expected")

    monkeypatch.setattr(outbound, "_hop", never)
    count, _ = outbound.HOST_GROUP_LIMITS["workday"]
    monkeypatch.setitem(outbound._group_hits, "workday", [time.monotonic()] * count)
    monkeypatch.setattr(job_check, "CALL_BUDGET_SECONDS", 20.0)
    result = check(target("workday"))
    assert (result.outcome, result.fetched) == ("own_limit", False)


def test_a_callers_budget_is_kept(fetch):
    seen = []

    async def look(url):
        seen.append(outbound.current_budget())
        return 200, page(title=TITLE)

    fetch.default = look
    with outbound.crawl_budget(5, 50) as budget:
        check(target())
    check(target())
    assert seen[0] is budget
    assert seen[1] is not None and seen[1] is not budget
    assert outbound.current_budget() is None


# --- Greenhouse ----------------------------------------------------------------------------


def test_greenhouse_open_needs_no_board_check(fetch):
    fetch.on(GH_JOB, (200, json.dumps({"id": 5064150007, "title": TITLE})))
    assert check(target("greenhouse")).verdict == "open"
    assert fetch.urls == [GH_JOB]
    assert fetch.calls[0]["headers"]["Accept"] == "application/json"


def test_greenhouse_404_after_a_recent_read(fetch):
    fetch.on(GH_JOB, (404, GH_GONE))
    assert check(target("greenhouse", recent=True)).verdict == "closed"
    assert fetch.urls == [GH_JOB]


def test_greenhouse_board_is_checked_once_per_session(fetch):
    other = f"{GH_API}/5064150008"
    fetch.on(GH_JOB, (404, GH_GONE))
    fetch.on(other, (404, GH_GONE))
    fetch.on(GH_API, (200, fixture("greenhouse_board.json").replace("5064150007", "1")))
    session = job_check.CheckSession()
    assert check(target("greenhouse"), session).verdict == "closed"
    t2 = target("greenhouse", apply="https://example.org/careers?gh_jid=5064150008")
    assert check(t2, session).verdict == "closed"
    assert fetch.urls == [GH_JOB, GH_API, other]
    assert all(c["group"] == "greenhouse" and c["method"] == "GET" for c in fetch.calls)


def test_greenhouse_job_still_listed_is_not_closed(fetch):
    fetch.on(GH_JOB, (404, GH_GONE))
    fetch.on(GH_API, (200, fixture("greenhouse_board.json")))
    assert check(target("greenhouse")).verdict == "unknown"


@pytest.mark.parametrize("answer,outcome", [
    ((404, GH_GONE), "fetched"),
    ((400, ""), "fetched"),
    ((200, "<html>hello</html>"), "fetched"),
    ((200, '{"jobs": []}'), "fetched"),
    ((403, ""), "refused"),
    ((503, ""), "network"),
    (outbound.FetchError("timeout"), "network"),
    (outbound.FetchError("response exceeds size limit"), "error"),
])
def test_greenhouse_board_failure(fetch, answer, outcome):
    fetch.on(GH_JOB, (404, GH_GONE))
    fetch.on(GH_API, answer)
    session = job_check.CheckSession()
    for _ in range(2):
        result = check(target("greenhouse"), session)
        assert (result.verdict, result.outcome, result.link_status) == (
            "unknown", outcome, "inconclusive")
    assert fetch.urls == [GH_JOB, GH_API, GH_JOB]


def test_greenhouse_board_own_limit_is_retried(fetch):
    fetch.on(GH_JOB, (404, GH_GONE))
    fetch.on(GH_API, outbound.FetchError("shared host budget wait"))
    session = job_check.CheckSession()
    assert check(target("greenhouse"), session).outcome == "own_limit"
    fetch.on(GH_API, (200, '{"jobs": [], "meta": {"total": 0}}'))
    assert check(target("greenhouse"), session).verdict == "closed"


def test_source_off_greenhouse_never_uses_the_api(fetch):
    t = target("greenhouse", careers="https://example.org/careers", recent=True)
    assert check(t).verdict == "open"
    assert fetch.urls == [t.apply_url]
    fetch.calls.clear()
    fetch.default = (404, GH_GONE)
    t = target("greenhouse", careers="https://example.org/careers", apply=GH_JOB)
    assert check(t).reason == "http_gone"
    assert fetch.urls == [GH_JOB]


@pytest.mark.parametrize("apply", [
    GH_API, "https://boards-api.greenhouse.io/v1/boards/acme", f"{GH_API[:-5]}/departments",
])
@pytest.mark.parametrize("status", [200, 404])
def test_greenhouse_api_address_without_a_job_is_a_page(fetch, apply, status):
    fetch.default = (status, GH_GONE)
    result = check(target("greenhouse", apply=apply))
    assert result.reason == ("http_gone" if status == 404 else "unexpected_body")
    assert fetch.urls == [apply]


# --- Cornerstone ---------------------------------------------------------------------------


def test_cornerstone_token_once_per_source(fetch):
    second = CSOD_DETAIL.replace("2010", "2011")
    fetch.on(CSOD_LISTING, (200, listing()))
    fetch.on(CSOD_DETAIL, (200, csod(2)))
    fetch.on(second, (200, csod(4)))
    session = job_check.CheckSession()
    t = target("cornerstone")
    assert check(t, session).verdict == "open"
    t2 = target("cornerstone", apply=t.apply_url.replace("2010", "2011"))
    assert check(t2, session).verdict == "closed"
    assert fetch.urls == [CSOD_LISTING, CSOD_DETAIL, second]
    first, detail, _ = fetch.calls
    assert {k.lower() for k in first["headers"]} == {"accept"}
    assert detail["headers"] == {"Authorization": f"Bearer {SECRET}",
                                 "CSOD-Accept-Language": "en-US",
                                 "Accept": "application/json"}
    assert outbound._cornerstone_detail(detail["url"])
    assert all(c["group"] == "cornerstone" and c["method"] == "GET" for c in fetch.calls)


def test_cornerstone_token_stays_hidden(fetch, caplog):
    caplog.set_level("DEBUG")
    fetch.on(CSOD_LISTING, (200, listing()))
    fetch.on(CSOD_DETAIL, (200, csod(2).replace(TITLE, SECRET)))
    session = job_check.CheckSession()
    result = check(target("cornerstone"), session)
    assert SECRET not in repr(result) + repr(session) + str(vars(session)) + caplog.text
    with pytest.raises(TypeError):
        pickle.dumps(session)


@pytest.mark.parametrize("answer,outcome", [
    ((403, ""), "refused"),
    ((202, "", CSOD_LISTING, {"x-amzn-waf-action": "challenge"}), "refused"),
    (outbound.FetchError("robots.txt refused the crawler"), "refused"),
    ((502, ""), "network"),
    (outbound.FetchError("DNS resolution failed"), "network"),
    (httpcore.ConnectError("x"), "network"),
    ((404, ""), "error"),
    ((410, ""), "error"),
    ((400, ""), "error"),
    ((200, "<html>nothing here</html>"), "error"),
    ((200, listing("")), "error"),
    ((200, listing().replace('"cid": "2"', '"cid": "3"')), "error"),
    ((200, listing("has space")), "error"),
    (outbound.FetchError("robots.txt forbids this address"), "error"),
])
def test_cornerstone_token_failure(fetch, answer, outcome):
    fetch.on(CSOD_LISTING, answer)
    session = job_check.CheckSession()
    t = target("cornerstone")
    first = check(t, session)
    again = check(target("cornerstone", apply=t.apply_url.replace("2010", "2011")), session)
    assert (first.verdict, first.outcome, first.link_status) == (
        "unknown", outcome, "inconclusive")
    assert again == first
    assert fetch.urls == [CSOD_LISTING]


def test_cornerstone_own_limit_is_not_cached(fetch):
    fetch.on(CSOD_LISTING, outbound.FetchError("host busy"))
    fetch.on(CSOD_DETAIL, (200, csod()))
    session = job_check.CheckSession()
    assert check(target("cornerstone"), session).outcome == "own_limit"
    fetch.on(CSOD_LISTING, (200, listing()))
    assert check(target("cornerstone"), session).verdict == "open"


def test_cornerstone_makes_only_the_first_detail_get(fetch):
    fetch.on(CSOD_LISTING, (200, listing()))
    fetch.on(CSOD_DETAIL, (200, csod()))  # no externalDescription
    check(target("cornerstone"))
    assert fetch.urls == [CSOD_LISTING, CSOD_DETAIL]


# --- Oracle --------------------------------------------------------------------------------


def test_oracle_never_fetches_the_listing(fetch):
    fetch.default = (200, fixture("oracle_open.json"))
    assert check(target("oracle", title="Senior Planning Officer")).verdict == "open"
    assert len(fetch.urls) == 1 and "recruitingCEJobRequisitionDetails" in fetch.urls[0]
    fetch.calls.clear()
    apply = f"{ORACLE}/JoinAbt/job/83"
    check(target(careers=f"{ORACLE}/JoinAbt/jobs", apply=apply))
    assert fetch.urls == [apply]
