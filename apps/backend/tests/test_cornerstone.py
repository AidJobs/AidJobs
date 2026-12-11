"""Cornerstone career-site listing reader. No network."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from contracts.outbound import HOST_GROUP_LIMITS
from contracts.reader import Request, Response
from crawler_v2 import cornerstone
from crawler_v2.probe import CORNERSTONE_PROBE_SECONDS, PROBE_REQUESTS, PROBE_SECONDS
from crawler_v2.readers import CornerstoneListingReader, api_readers, resolve_feed_request

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "cornerstone"
_HOPE = "https://projecthope.csod.com/ux/ats/careersite/2/home"
_HOPE_REQ = "https://projecthope.csod.com/ux/ats/careersite/2/home/requisition/2028"
_WORLD = "https://worldbankgroup.csod.com/ux/ats/careersite/1/home"
_PREMIERE = "https://premiere-urgence.csod.com/ux/ats/careersite/4/home?c=premiere-urgence"


def _body(name: str) -> str:
    return (_FIXTURES / name).read_text(encoding="utf-8")


def _read(html: str, url: str, fetch=None):
    reader = CornerstoneListingReader()
    return asyncio.run(reader.read(Response(200, html), {"careers_url": url}, fetch=fetch))


def _row(req_id, title="Role", **extra):
    row = {
        "requisitionId": req_id,
        "displayJobTitle": title,
        "locations": [{"city": "Washington", "state": "DC", "country": "US"}],
        "postingEffectiveDate": "12/11/2026",
        "postingExpirationDate": "-",
    }
    row.update(extra)
    return row


def _page(rows, total):
    return json.dumps({"status": "Success", "data": {"totalCount": total, "requisitions": rows}})


def _detail(title="Financial Analyst", description="<p>Advert text</p>", **extra):
    data = {
        "displayTitle": title,
        "externalDescription": description,
        "primaryLocation": {"city": "Washington", "state": "DC", "country": "US"},
        "additionalLocations": [],
    }
    data.update(extra)
    return json.dumps({"status": 0, "data": data})


class _Fetch:
    def __init__(self, pages, details=None, ads=None, detail_fail=False, detail_stop=""):
        self.pages = pages
        self.details = details or {}
        self.ads = ads or {}
        self.detail_fail = detail_fail
        self.detail_stop = detail_stop
        self.requests = []

    async def __call__(self, request: Request) -> Response:
        self.requests.append(request)
        if request.method == "POST":
            page = (request.json_body or {}).get("pageNumber")
            body = self.pages.get(page)
            if body is None:
                return Response(404, "")
            return Response(200, body, content_type="application/json")
        if "jobDetails" in request.url:
            if self.detail_stop:
                return Response(0, "", stop=self.detail_stop)
            if self.detail_fail:
                return Response(500, "", stop="HTTP 500")
            for req_id, body in self.details.items():
                if f"/requisitions/{req_id}/" in request.url:
                    return Response(200, body, content_type="application/json")
            return Response(404, "")
        if "JobRequisitions" in request.url:
            for req_id, body in self.ads.items():
                if f"/JobRequisitions/{req_id}" in request.url:
                    return Response(200, body, content_type="application/json")
            return Response(404, "")
        return Response(404, "")


def test_cornerstone_recognition_rewrites_home_and_requisition_paths():
    reader = CornerstoneListingReader()
    assert reader.first_request({"careers_url": _HOPE}) == Request(_HOPE)
    assert reader.first_request({"careers_url": _HOPE_REQ}) == Request(_HOPE)
    assert reader.first_request(
        {"careers_url": _HOPE + "?c=projecthope&utm=1"}
    ) == Request(_HOPE + "?c=projecthope")
    assert reader.first_request({"careers_url": _PREMIERE}) == Request(_PREMIERE)
    for url in (
        "https://www.premiere-urgence.org/rejoignez-nous/nos-offres-d-emploi/",
        "https://us.api.csod.com/ux/ats/careersite/2/home",
        "https://projecthope.csod.com/ATS/careersite/da.aspx",
        "https://careers.example.org/jobs",
        "https://foo.bar.csod.com/ux/ats/careersite/2/home",
    ):
        assert reader.first_request({"careers_url": url}) is None
    assert reader.marks(_body("projecthope-listing.html"))
    assert reader.budget_group == "cornerstone"
    assert reader.source_types == frozenset({"api", "json"})
    assert reader.record_class == "api"
    assert HOST_GROUP_LIMITS["cornerstone"] == (12, 60.0)
    names = [item.name for item in api_readers()]
    assert names.index("oracle-listing") < names.index("cornerstone-listing") < names.index(
        "workday"
    )
    chosen, request = resolve_feed_request(api_readers(), {"careers_url": _HOPE})
    assert chosen.name == "cornerstone-listing"
    assert request == Request(_HOPE)
    assert PROBE_REQUESTS == 6
    assert PROBE_SECONDS == 20.0
    assert CORNERSTONE_PROBE_SECONDS == 45.0


def test_listing_snippets_keep_site_corp_and_cloud_host():
    world = cornerstone.cornerstone_context(_body("worldbankgroup-listing.html"))
    premiere = cornerstone.cornerstone_context(_body("premiere-urgence-listing.html"))
    hope = cornerstone.cornerstone_context(_body("projecthope-listing.html"))
    assert world["cid"] == 1 and world["corp"] == "worldbankgroup"
    assert world["cloud"] == "us.api.csod.com"
    assert premiere["cid"] == 4 and premiere["corp"] == "premiere-urgence"
    assert premiere["cloud"] == "eu-cdg.api.csod.com"
    assert hope["cid"] == 2 and hope["corp"] == "projecthope"
    assert hope["cultureID"] == 1 and hope["cultureName"] == "en-US"
    assert hope["token"] == "REDACTED_FIXTURE"
    for name in (
        "projecthope-listing.html",
        "worldbankgroup-listing.html",
        "premiere-urgence-listing.html",
        "projecthope-search-page1.json",
        "projecthope-detail-2028.json",
        "projecthope-job-ad-2028.json",
    ):
        text = _body(name)
        assert "REDACTED_FIXTURE" in text or name.endswith(".json")


def test_project_hope_fixture_keeps_title_and_stays_incomplete_when_detail_fails():
    search = json.loads(_body("projecthope-search-page1.json"))
    rows = search["data"]["requisitions"]
    total = search["data"]["totalCount"]
    fetch = _Fetch({1: _page(rows, len(rows)), 2: _page([], len(rows))}, detail_fail=True)
    # Page 1 of the capture has 25 of 30. Use the captured rows with the total set to
    # the unique count so a failed detail is the incomplete reason.
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.jobs[0]["title"] == "Financial Analyst"
    assert result.jobs[0]["reference"] == "2028"
    assert result.jobs[0]["location_raw"] == "DC, US"
    assert result.jobs[0]["posted_on"] == "2026-12-11"
    assert result.complete is False
    assert result.stop == "job detail unread"
    assert total == 30
    blob = json.dumps(result.jobs)
    assert "REDACTED_FIXTURE" not in blob
    assert "Bearer" not in blob


def test_short_last_page_whose_unique_count_equals_the_total_is_not_incomplete_for_that():
    rows = [_row(1, "One"), _row(2, "Two")]
    fetch = _Fetch(
        {1: _page(rows, 2)},
        details={"1": _detail("One"), "2": _detail("Two")},
    )
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is True
    assert result.stop in (None, "")
    assert [job["reference"] for job in result.jobs] == ["1", "2"]
    assert result.jobs[0]["description"] == "Advert text"


def test_a_second_page_that_repeats_an_id_stops_pager_short():
    first = [_row(i, f"Job {i}") for i in range(1, 26)]
    second = [_row(1, "Job 1")]
    fetch = _Fetch({1: _page(first, 30), 2: _page(second, 30)})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "pager short"
    assert len(result.jobs) == 25


def test_a_stated_total_above_the_rows_read_is_incomplete():
    rows = [_row(i, f"Job {i}") for i in range(1, 26)]
    fetch = _Fetch({1: _page(rows, 40), 2: _page([], 40)})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "pager short"
    assert len(result.jobs) == 25


def test_eight_search_pages_is_the_cap():
    pages = {}
    for page in range(1, 9):
        start = (page - 1) * 25 + 1
        pages[page] = _page([_row(i, f"Job {i}") for i in range(start, start + 25)], 300)
    fetch = _Fetch(pages, details={})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "page cap"
    assert len(result.jobs) == 200
    assert sum(1 for item in fetch.requests if item.method == "POST") == 8
    assert any("jobDetails" in item.url for item in fetch.requests)


def test_detail_and_job_ad_gets_together_stop_at_forty():
    rows = [_row(i, f"Job {i}") for i in range(1, 26)]
    details = {str(i): _detail(f"Job {i}", description="") for i in range(1, 26)}
    ads = {
        str(i): json.dumps(
            {"data": [{"items": [{"fields": {"ad": "<p>Full advert</p>"}}]}]}
        )
        for i in range(1, 26)
    }
    fetch = _Fetch({1: _page(rows, 25)}, details=details, ads=ads)
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    listing_gets = [item for item in fetch.requests if item.method != "POST"]
    assert len(listing_gets) == 40
    assert result.complete is False
    assert result.stop == "detail cap"
    assert result.jobs[0]["description"] == "Full advert"


def test_a_cloud_host_outside_the_two_names_is_incomplete():
    html = _body("projecthope-listing.html").replace(
        "https://us.api.csod.com/", "https://uk.api.csod.com/"
    )
    result = _read(html, _HOPE, fetch=_Fetch({}))
    assert result.complete is False
    assert result.stop == "unreadable listing"
    assert result.jobs == []


def test_a_url_cid_that_disagrees_with_the_html_is_incomplete():
    result = _read(
        _body("projecthope-listing.html"),
        "https://projecthope.csod.com/ux/ats/careersite/9/home",
        fetch=_Fetch({}),
    )
    assert result.complete is False
    assert result.stop == "unreadable listing"


def test_probe_allows_only_the_page_one_search_post():
    allowed = Request(
        "https://us.api.csod.com/rec-job-search/external/jobs",
        method="POST",
        json_body={"pageNumber": 1},
    )
    later = Request(
        "https://us.api.csod.com/rec-job-search/external/jobs",
        method="POST",
        json_body={"pageNumber": 2},
    )
    detail = Request(
        "https://projecthope.csod.com/services/x/job-requisition/v2/requisitions/2028/"
        "jobDetails?cultureId=1"
    )
    assert cornerstone.cornerstone_probe_allows(allowed, "projecthope.csod.com") is True
    assert cornerstone.cornerstone_probe_allows(later, "projecthope.csod.com") is False
    assert cornerstone.cornerstone_probe_allows(detail, "projecthope.csod.com") is False
    fragment = Request(
        "https://us.api.csod.com/rec-job-search/external/jobs#next",
        method="POST",
        json_body={"pageNumber": 1},
    )
    assert cornerstone.cornerstone_probe_allows(fragment, "projecthope.csod.com") is False


def test_captured_page_one_below_the_total_stays_stated_total_unread():
    search = _body("projecthope-search-page1.json")

    class _Probe(_Fetch):
        async def __call__(self, request: Request) -> Response:
            self.requests.append(request)
            if request.method == "POST" and (request.json_body or {}).get("pageNumber") == 1:
                return Response(200, search, content_type="application/json")
            return Response(0, "", stop="first page only")

    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=_Probe({}))
    assert len(result.jobs) == 25
    assert result.jobs[0]["title"] == "Financial Analyst"
    assert result.complete is False
    assert result.stop == "stated total unread"


def test_a_later_page_with_a_different_positive_total_stays_pager_short():
    first = [_row(i, f"Job {i}") for i in range(1, 26)]
    second = [_row(26, "Job 26")]
    fetch = _Fetch({1: _page(first, 30), 2: _page(second, 40), 3: _page([], 40)})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "pager short"
    assert len(result.jobs) == 26
    assert sum(1 for item in fetch.requests if item.method == "POST") == 2


def test_a_later_page_with_a_non_integer_total_stays_stated_total_unread():
    first = [_row(i, f"Job {i}") for i in range(1, 26)]
    second = json.dumps(
        {
            "status": "Success",
            "data": {"totalCount": "30", "requisitions": [_row(26, "Job 26")]},
        }
    )
    fetch = _Fetch({1: _page(first, 30), 2: second, 3: _page([], 30)})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "stated total unread"
    assert len(result.jobs) == 26
    assert sum(1 for item in fetch.requests if item.method == "POST") == 2


def test_a_later_page_with_a_negative_total_stays_pager_short():
    first = [_row(i, f"Job {i}") for i in range(1, 26)]
    second = [_row(26, "Job 26")]
    fetch = _Fetch({1: _page(first, 30), 2: _page(second, -1), 3: _page([], 30)})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "pager short"
    assert len(result.jobs) == 26
    assert sum(1 for item in fetch.requests if item.method == "POST") == 2


def test_a_later_page_with_total_zero_stays_pager_short():
    first = [_row(i, f"Job {i}") for i in range(1, 26)]
    second = [_row(26, "Job 26")]
    fetch = _Fetch({1: _page(first, 30), 2: _page(second, 0)})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "pager short"
    assert len(result.jobs) == 26


def test_unique_count_above_the_total_stops_pager_short():
    rows = [_row(1, "One"), _row(2, "Two")]
    fetch = _Fetch({1: _page(rows, 1)})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "pager short"
    assert len(result.jobs) == 2


def test_a_later_page_without_a_total_stays_stated_total_unread():
    first = [_row(i, f"Job {i}") for i in range(1, 26)]
    second = json.dumps(
        {"status": "Success", "data": {"requisitions": [_row(26, "Job 26")]}}
    )
    fetch = _Fetch({1: _page(first, 30), 2: second})
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is False
    assert result.stop == "stated total unread"
    assert len(result.jobs) == 26
    assert sum(1 for item in fetch.requests if item.method == "POST") == 2


def test_token_headers_are_forwarded_only_on_the_approved_shapes():
    assert cornerstone.cornerstone_token_headers_allowed(
        "https://us.api.csod.com/rec-job-search/external/jobs", "POST"
    )
    assert cornerstone.cornerstone_token_headers_allowed(
        "https://projecthope.csod.com/services/x/job-requisition/v2/requisitions/2028/"
        "jobDetails?cultureId=1",
        "GET",
    )
    assert not cornerstone.cornerstone_token_headers_allowed(
        "https://projecthope.csod.com/ux/ats/careersite/2/home", "GET"
    )


def test_fetch_none_keeps_the_listing_incomplete():
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=None)
    assert result is not None
    assert result.jobs == []
    assert result.stop == "stated total unread"


def test_use_html_placeholder_reads_the_job_ad():
    fetch = _Fetch(
        {1: _page([_row(2028, "Financial Analyst")], 1)},
        details={"2028": _body("projecthope-detail-2028.json")},
        ads={"2028": _body("projecthope-job-ad-2028.json")},
    )
    result = _read(_body("projecthope-listing.html"), _HOPE, fetch=fetch)
    assert result.complete is True
    assert result.jobs[0]["description"]
    assert "USE HTML" not in result.jobs[0]["description"]
    assert any("JobRequisitions/2028" in item.url for item in fetch.requests)
