"""Cornerstone career-site listing reader. No network."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from contracts.outbound import HOST_GROUP_LIMITS
from contracts.reader import Request, Response
from crawler_v2 import cornerstone, job_pages
from crawler_v2.job_pages import link_key, saved_job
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
    def __init__(
        self, pages, details=None, ads=None, detail_fail=False, detail_stop="",
        detail_refused=False,
    ):
        self.pages = pages
        self.details = details or {}
        self.ads = ads or {}
        self.detail_fail = detail_fail
        self.detail_stop = detail_stop
        self.detail_refused = detail_refused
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
            if self.detail_refused:
                return Response(403, "", stop="HTTP 403")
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


# --- C-4: saved jobs' details are not downloaded again ----------------------------------------


def _apply(req_id) -> str:
    return cornerstone.cornerstone_apply_url("projecthope.csod.com", 2, str(req_id), "projecthope")


@pytest.fixture(autouse=True)
def _no_rotation(monkeypatch):
    # The rotation's own tests turn it back on.
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 0)


def _saved(*entries):
    """{link_key: [SavedJob]} as the API crawler hands it to the reader."""
    by_link = {}
    for req_id, fields in entries:
        fields = dict(fields)
        hidden = fields.pop("hidden", False)
        deadline = fields.pop("deadline", None)
        fields.setdefault("description_chars", 4000)
        by_link.setdefault(link_key(_apply(req_id)), []).append(
            saved_job(f"stored-{req_id}", deadline, hidden=hidden, **fields)
        )
    return by_link


def _read_saved(fetch, saved, **source_extra):
    reader = CornerstoneListingReader()
    source = {"careers_url": _HOPE, "saved_jobs": saved, **source_extra}
    return asyncio.run(
        reader.read(Response(200, _body("projecthope-listing.html")), source, fetch=fetch)
    )


def _detail_ids(fetch):
    return sorted(
        int(item.url.split("/requisitions/", 1)[1].split("/", 1)[0])
        for item in fetch.requests
        if "jobDetails" in item.url
    )


def test_a_project_hope_sized_listing_downloads_only_its_new_jobs_details():
    # 29 jobs on two search pages; 27 are saved. Before C-4 every crawl made 29 or more
    # detail GETs at the tenant's 10 s crawl delay (about 200-340 s); now 2.
    rows = [_row(i, f"Job {i}") for i in range(1, 30)]
    fetch = _Fetch(
        {1: _page(rows[:25], 29), 2: _page(rows[25:], 29)},
        details={str(i): _detail(f"Job {i}") for i in (28, 29)},
    )
    saved = _saved(*[(i, {"title": f"Job {i}"}) for i in range(1, 28)])
    result = _read_saved(fetch, saved)
    assert _detail_ids(fetch) == [28, 29]
    assert not any("JobRequisitions" in item.url for item in fetch.requests)
    # Skipped saved jobs count as read: all 29 rows, listing complete.
    assert len(result.jobs) == 29
    assert result.complete is True
    assert result.stop in (None, "")
    assert all(job["page_not_read"] is True for job in result.jobs[:27])
    assert result.jobs[27]["description"] == "Advert text"
    assert "page_not_read" not in result.jobs[27]


def test_a_skipped_saved_job_keeps_its_stored_title_and_listing_fields():
    # The listing's displayJobTitle differs from the detail's displayTitle the job was saved
    # under; the stored one is kept so the identity keys still match.
    rows = [_row(2028, "Fin Analyst", postingExpirationDate="1/31/2027")]
    fetch = _Fetch({1: _page(rows, 1)})
    saved = _saved((2028, {"title": "Financial Analyst", "deadline": "2027-01-31"}))
    result = _read_saved(fetch, saved)
    assert _detail_ids(fetch) == []
    [job] = result.jobs
    assert job["title"] == "Financial Analyst"
    assert "description" not in job
    assert job["page_not_read"] is True
    # The listing is Cornerstone's own source of these fields: they still refresh.
    assert job["deadline"] == "2027-01-31"
    assert job["posted_on"] == "2026-12-11"
    assert job["location_raw"] == "Washington, DC, US"
    assert job["apply_url"] == _apply(2028)
    assert result.complete is True


def test_a_saved_job_with_a_blank_description_downloads_its_detail():
    fetch = _Fetch({1: _page([_row(7, "Job 7")], 1)}, details={"7": _detail("Job 7")})
    result = _read_saved(fetch, _saved((7, {"title": "Job 7", "description_blank": True})))
    assert _detail_ids(fetch) == [7]
    assert result.jobs[0]["description"] == "Advert text"
    assert "page_not_read" not in result.jobs[0]
    assert result.complete is True


def test_hidden_only_or_ambiguous_saved_jobs_download_their_detail():
    rows = [_row(1, "Job 1"), _row(2, "Job 2")]
    fetch = _Fetch(
        {1: _page(rows, 2)}, details={"1": _detail("Job 1"), "2": _detail("Job 2")}
    )
    saved = _saved(
        (1, {"title": "Job 1", "hidden": True}), (2, {"title": "Job 2"}), (2, {"title": "Job 2"})
    )
    result = _read_saved(fetch, saved)
    assert _detail_ids(fetch) == [1, 2]
    assert not any(job.get("page_not_read") for job in result.jobs)


def test_without_the_saved_jobs_every_detail_is_downloaded():
    rows = [_row(1, "Job 1"), _row(2, "Job 2")]
    for saved in (None, {}):
        fetch = _Fetch(
            {1: _page(rows, 2)}, details={"1": _detail("Job 1"), "2": _detail("Job 2")}
        )
        result = _read_saved(fetch, saved)
        assert _detail_ids(fetch) == [1, 2]
        assert result.complete is True


def test_the_detail_cap_counts_only_the_details_still_to_read():
    pages = {}
    for page in range(1, 3):
        start = (page - 1) * 25 + 1
        pages[page] = _page([_row(i, f"Job {i}") for i in range(start, start + 25)], 50)
    new = range(46, 51)
    fetch = _Fetch(pages, details={str(i): _detail(f"Job {i}") for i in new})
    result = _read_saved(fetch, _saved(*[(i, {"title": f"Job {i}"}) for i in range(1, 46)]))
    assert _detail_ids(fetch) == list(new)
    assert len(result.jobs) == 50
    assert result.complete is True


def test_a_saved_job_whose_detail_fails_keeps_its_stored_title():
    rows = [_row(1, "Job 1")]
    fetch = _Fetch({1: _page(rows, 1)}, detail_fail=True)
    saved = _saved((1, {"title": "Senior Job 1", "description_blank": True}))
    result = _read_saved(fetch, saved)
    assert _detail_ids(fetch) == [1]
    [job] = result.jobs
    assert (job["title"], job["page_not_read"]) == ("Senior Job 1", True)
    assert result.complete is False


def test_a_new_job_whose_detail_fails_keeps_the_listing_title():
    rows = [_row(1, "Job 1"), _row(2, "Job 2")]
    fetch = _Fetch({1: _page(rows, 2)}, detail_fail=True)
    result = _read_saved(fetch, _saved((1, {"title": "Senior Job 1"})))
    assert _detail_ids(fetch) == [2]
    assert result.jobs[0]["title"] == "Senior Job 1"
    assert result.jobs[1]["title"] == "Job 2"
    assert "page_not_read" not in result.jobs[1]
    assert result.complete is False


def test_a_listing_deadline_that_is_not_the_stored_day_downloads_the_detail():
    # The stored day can be earlier than the listing's (the full advert states an earlier
    # deadline; fill_deadline keeps it): the detail is read so the save recomputes it instead
    # of the listing's later day overwriting it. A missing listing deadline keeps the stored one.
    rows = [
        _row(1, "Job 1", postingExpirationDate="1/31/2027"),
        _row(2, "Job 2", postingExpirationDate="1/31/2027"),
        _row(3, "Job 3", postingExpirationDate="1/31/2027"),
        _row(4, "Job 4"),
    ]
    fetch = _Fetch(
        {1: _page(rows, 4)},
        details={str(i): _detail(f"Job {i}") for i in (1, 2)},
    )
    saved = _saved(
        (1, {"title": "Job 1", "deadline": "2027-01-15"}),
        (2, {"title": "Job 2"}),
        (3, {"title": "Job 3", "deadline": "2027-01-31"}),
        (4, {"title": "Job 4", "deadline": "2027-02-28"}),
    )
    result = _read_saved(fetch, saved)
    assert _detail_ids(fetch) == [1, 2]
    by_ref = {job["reference"]: job for job in result.jobs}
    assert "page_not_read" not in by_ref["1"] and by_ref["1"]["description"] == "Advert text"
    assert by_ref["3"]["page_not_read"] is True and by_ref["3"]["deadline"] == "2027-01-31"
    assert by_ref["4"]["page_not_read"] is True and "deadline" not in by_ref["4"]
    assert result.complete is True


def test_saved_jobs_details_are_read_again_in_turn_within_the_rotation_cap(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    rows = [_row(i, f"Job {i}") for i in range(1, 6)]
    saved = _saved(*[(i, {"title": f"Job {i}"}) for i in range(1, 6)])
    seen = []
    for turn in range(3):
        fetch = _Fetch(
            {1: _page(rows, 5)}, details={str(i): _detail(f"Job {i}") for i in range(1, 6)}
        )
        result = _read_saved(fetch, saved, saved_jobs_turn=turn)
        read = _detail_ids(fetch)
        assert len(read) == 2
        assert result.complete is True
        by_ref = {job["reference"]: job for job in result.jobs}
        for req_id in read:
            # A rotation row takes the detail as before C-4: its title and full advert.
            assert "page_not_read" not in by_ref[str(req_id)]
            assert by_ref[str(req_id)]["description"] == "Advert text"
        seen.extend(read)
    # Every saved job's detail is read again within ceil(5 / 2) crawls.
    assert sorted(set(seen)) == [1, 2, 3, 4, 5]


def test_the_detail_cap_reached_on_a_rotation_row_leaves_the_listing_complete(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    monkeypatch.setattr(cornerstone, "DETAIL_CAP", 3)
    rows = [_row(i, f"Job {i}") for i in range(1, 7)]
    fetch = _Fetch(
        {1: _page(rows, 6)}, details={str(i): _detail(f"Job {i}") for i in range(1, 7)}
    )
    result = _read_saved(fetch, _saved(*[(i, {"title": f"Job {i}"}) for i in range(1, 4)]))
    # Three new jobs use the cap; no rotation row is read, and the listing is complete.
    assert _detail_ids(fetch) == [4, 5, 6]
    assert result.complete is True


def test_a_failed_rotation_read_keeps_the_saved_row_and_the_listing_complete(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    rows = [_row(i, f"Job {i}") for i in range(1, 4)]
    fetch = _Fetch({1: _page(rows, 3)})  # no detail served: the rotation reads answer 404
    result = _read_saved(fetch, _saved(*[(i, {"title": f"Senior Job {i}"}) for i in range(1, 4)]))
    assert len(_detail_ids(fetch)) == 2
    assert result.complete is True
    for job in result.jobs:
        assert (job["title"], job["page_not_read"]) == (f"Senior Job {job['reference']}", True)
        assert "description" not in job


def test_a_refused_rotation_read_stops_the_reads_and_leaves_the_listing_incomplete(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    rows = [_row(i, f"Job {i}") for i in range(1, 4)]
    fetch = _Fetch(
        {1: _page(rows, 3)},
        details={str(i): _detail(f"Job {i}") for i in range(1, 4)},
        detail_refused=True,
    )
    result = _read_saved(fetch, _saved(*[(i, {"title": f"Senior Job {i}"}) for i in range(1, 4)]))
    # The first rotation read answers 403: a refusal stops the reads, as on a required row.
    assert len(_detail_ids(fetch)) == 1
    assert result.complete is False
    assert result.stop == "job detail unread"
    for job in result.jobs:
        assert (job["title"], job["page_not_read"]) == (f"Senior Job {job['reference']}", True)
        assert "description" not in job


@pytest.mark.parametrize(
    "ads",
    [
        {},
        {
            str(i): json.dumps({"status": 200, "data": [{"items": [{"fields": {"ad": ""}}]}]})
            for i in (1, 2)
        },
    ],
    ids=["advert-404", "advert-empty"],
)
def test_a_rotation_row_whose_advert_fails_keeps_the_saved_row_and_the_listing_complete(
    monkeypatch, ads
):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    rows = [_row(i, f"Job {i}") for i in range(1, 3)]
    fetch = _Fetch(
        {1: _page(rows, 2)},
        # The details say USE HTML, so each rotation row needs its advert request.
        details={str(i): _detail(f"Job {i} (detail)", description="USE HTML") for i in (1, 2)},
        ads=ads,
    )
    result = _read_saved(fetch, _saved(*[(i, {"title": f"Senior Job {i}"}) for i in (1, 2)]))
    assert _detail_ids(fetch) == [1, 2]
    assert sum("JobRequisitions" in item.url for item in fetch.requests) == 2
    assert result.complete is True
    assert result.stop in (None, "")
    for job in result.jobs:
        # The detail's title is not kept: the row is the saved job's listing row.
        assert (job["title"], job["page_not_read"]) == (f"Senior Job {job['reference']}", True)
        assert "description" not in job


def test_a_rotation_row_needing_its_advert_at_the_cap_leaves_the_listing_complete(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    monkeypatch.setattr(cornerstone, "DETAIL_CAP", 2)
    rows = [_row(i, f"Job {i}") for i in range(1, 4)]
    fetch = _Fetch(
        {1: _page(rows, 3)},
        # Job 3 is new; the saved jobs' details say USE HTML, so each needs its advert request.
        details={
            "1": _detail("Job 1 (detail)", description="USE HTML"),
            "2": _detail("Job 2 (detail)", description="USE HTML"),
            "3": _detail("Job 3"),
        },
    )
    result = _read_saved(fetch, _saved((1, {"title": "Job 1"}), (2, {"title": "Job 2"})))
    # The new job uses one request and a rotation row's detail the last; its advert would pass
    # the cap, so that row is kept as the saved job's listing row.
    assert len(_detail_ids(fetch)) == 2 and 3 in _detail_ids(fetch)
    assert not any("JobRequisitions" in item.url for item in fetch.requests)
    assert result.complete is True
    by_ref = {job["reference"]: job for job in result.jobs}
    for ref in ("1", "2"):
        assert (by_ref[ref]["title"], by_ref[ref]["page_not_read"]) == (f"Job {ref}", True)
        assert "description" not in by_ref[ref]
    assert by_ref["3"]["description"] == "Advert text"
