"""Oracle Candidate Experience listing reader. No network."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from contracts.outbound import HOST_GROUP_LIMITS
from contracts.reader import Request, Response
from crawler_v2 import oracle
from crawler_v2.readers import OracleListingReader, api_readers, resolve_feed_request

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "oracle"
_AGRA = "https://ekjd.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/jobs"
_ABT = "https://egpy.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/JoinAbt/requisitions"
_NRC = "https://ekum.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_2019"
_QF = (
    "https://fa-eolw-saasfaprod1.fa.ocs.oraclecloud.com"
    "/hcmUI/CandidateExperience/en/sites/CX/jobs"
)


def _body(name: str) -> str:
    return (_FIXTURES / name).read_text(encoding="utf-8")


def _json(name: str):
    return json.loads(_body(name))


def _read(html: str, url: str, fetch=None):
    reader = OracleListingReader()
    return asyncio.run(reader.read(Response(200, html), {"careers_url": url}, fetch=fetch))


def _page(rows, total, offset=0, has_more=False):
    return json.dumps(
        {
            "count": 1,
            "hasMore": has_more,
            "limit": 200,
            "offset": 0,
            "items": [
                {
                    "TotalJobsCount": total,
                    "Limit": 25,
                    "Offset": offset,
                    "requisitionList": rows,
                }
            ],
        }
    )


def _row(job_id: str, title: str = "Role", location: str = "Kenya", **extra):
    row = {
        "Id": job_id,
        "Title": title,
        "PrimaryLocation": location,
        "PostedDate": "2026-11-30",
        "WorkplaceType": "On-site",
        "Language": "US",
        "ShortDescriptionStr": "Short advert",
        "secondaryLocations": [],
    }
    row.update(extra)
    return row


class _Fetch:
    def __init__(self, pages, details=None, detail_fail=False):
        self.pages = pages
        self.details = details or {}
        self.detail_fail = detail_fail
        self.urls = []

    async def __call__(self, request: Request) -> Response:
        self.urls.append(request.url)
        if "recruitingCEJobRequisitionDetails" in request.url:
            if self.detail_fail:
                return Response(0, "", stop="first page only")
            for job_id, body in self.details.items():
                if f"Id=%22{job_id}%22" in request.url:
                    return Response(200, body, content_type="application/json")
            return Response(404, "", stop="")
        for key, body in self.pages.items():
            if f"offset={key}" in request.url:
                return Response(200, body, content_type="application/json")
        return Response(404, "")


def test_oracle_recognition_rewrites_listing_paths_and_rejects_other_hosts():
    assert oracle.oracle_listing_url(_AGRA) == _AGRA
    assert oracle.oracle_listing_url(_NRC) == (
        "https://ekum.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_2019/jobs"
    )
    assert oracle.oracle_listing_url(_ABT) == (
        "https://egpy.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/JoinAbt/jobs"
    )
    assert oracle.oracle_listing_url(_QF) == _QF
    assert oracle.oracle_listing_url("https://www.nrc.no/careers") is None
    assert oracle.oracle_listing_url("https://www.abtglobal.com/careers") is None
    assert oracle.oracle_listing_url("https://static.oracle.com/cdn/fa/oj-hcm-ce/x.js") is None
    assert (
        oracle.oracle_listing_url(
            "https://ekjd.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/job/82"
        )
        is None
    )
    assert (
        oracle.oracle_listing_url(
            "https://egpy.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/JoinAbt/tc-join"
        )
        is None
    )
    assert (
        oracle.oracle_listing_url(
            "https://ekjd.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/"
        )
        is None
    )
    reader = OracleListingReader()
    assert reader.first_request({"careers_url": _AGRA}) == Request(_AGRA)
    assert reader.first_request({"careers_url": _AGRA}).accept is None
    assert reader.budget_group == "oracle"
    assert reader.source_types == frozenset({"api", "json"})
    assert reader.record_class == "api"
    assert HOST_GROUP_LIMITS["oracle"] == (12, 60.0)
    names = [item.name for item in api_readers()]
    assert (
        names.index("taleo-listing")
        < names.index("oracle-listing")
        < names.index("cornerstone-listing")
        < names.index("workday")
    )
    chosen, request = resolve_feed_request(api_readers(), {"careers_url": _AGRA})
    assert chosen.name == "oracle-listing"
    assert request == Request(_AGRA)


def test_agra_fixture_keeps_finance_intern_when_detail_is_unread():
    fetch = _Fetch({0: _body("agra-requisitions.json")}, detail_fail=True)
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert result.reader == "oracle-listing"
    assert len(result.jobs) == 1
    assert result.jobs[0]["title"] == "Finance Intern"
    assert result.jobs[0]["location_raw"] == "Kenya"
    assert result.jobs[0]["reference"] == "82"
    assert result.complete is False
    assert result.stop == "job detail unread"
    assert any("offset=0" in url for url in fetch.urls)
    assert "offset=25" not in "".join(fetch.urls)


def test_abt_snippet_uses_site_number_not_path_segment():
    html = _body("abt-listing.html")
    assert 'sites/JoinAbt' in html
    assert oracle.oracle_site_number(html) == "CX_3001"
    url = oracle.oracle_requisition_url("egpy.fa.us2.oraclecloud.com", "CX_3001", 0)
    assert "siteNumber=CX_3001" in url
    assert "siteNumber=JoinAbt" not in url
    assert ";" in url and "," in url
    assert "%3B" not in url
    apply = oracle.oracle_apply_url("egpy.fa.us2.oraclecloud.com", "en", "JoinAbt", "107428")
    assert "/sites/JoinAbt/job/107428" in apply
    fetch = _Fetch({0: _page([_row("107428", location="Cameroon")], 1)}, detail_fail=True)
    result = _read(html, _ABT, fetch=fetch)
    assert any("siteNumber=CX_3001" in item for item in fetch.urls)
    assert result.jobs[0]["apply_url"].endswith("/sites/JoinAbt/job/107428")


def test_nrc_pages_combine_unique_ids_and_ignore_has_more():
    detail = _body("nrc-detail-22044.json")
    fetch = _Fetch(
        {0: _body("nrc-requisitions.json"), 25: _body("nrc-requisitions-offset25.json")},
        details={"22044": detail},
    )
    html = (
        _body("agra-listing.html")
        .replace('data-sitenumber="CX"', 'data-sitenumber="CX_2019"')
        .replace("ekjd.fa.em2.oraclecloud.com", "ekum.fa.em2.oraclecloud.com")
    )
    result = _read(html, _NRC, fetch=fetch)
    ids = [job["reference"] for job in result.jobs]
    assert len(ids) == 36
    assert len(set(ids)) == 36
    assert result.expected == 36
    assert any("offset=25" in url for url in fetch.urls)
    officer = next(job for job in result.jobs if job["reference"] == "22044")
    assert officer["deadline"] == "2026-12-31"
    assert officer["employment_type"] == "Full time"
    assert officer["advert_language"] == "en"
    assert "NORCAP works to improve aid" in officer["description"]
    assert "As the Senior Planning Officer" in officer["description"]
    assert "Qualifications and Experience" in officer["description"]
    assert "is a global humanitarian organisation" not in officer["description"]
    assert "At NORCAP, we work to better protect" not in officer["description"]
    assert officer["posted_on"] == "2026-12-10"
    assert result.complete is False
    assert result.stop == "job detail unread"


def test_short_last_page_matching_total_is_not_incomplete_for_that_reason():
    rows = [_row(str(i), title=f"Role {i}") for i in range(1, 21)]
    detail = json.dumps(
        {
            "items": [
                {
                    "Id": "1",
                    "Title": "Role 1",
                    "PrimaryLocation": "Qatar",
                    "ExternalPostedStartDate": "2026-12-10T11:08:51+00:00",
                    "ExternalPostedEndDate": "2026-12-31T21:55:00+00:00",
                    "JobSchedule": "Full time",
                    "ContentLocale": "en",
                    "ExternalDescriptionStr": "<p>Advert</p>",
                    "ExternalResponsibilitiesStr": "",
                    "ExternalQualificationsStr": "",
                    "CorporateDescriptionStr": "<p>Corporate</p>",
                    "InternalResponsibilitiesStr": "<p>Internal</p>",
                }
            ]
        }
    )
    details = {}
    for i in range(1, 21):
        payload = json.loads(detail)
        payload["items"][0]["Id"] = str(i)
        payload["items"][0]["Title"] = f"Role {i}"
        details[str(i)] = json.dumps(payload)
    fetch = _Fetch({0: _page(rows, 20, has_more=False)}, details=details)
    html = _body("agra-listing.html")
    result = _read(html, _AGRA, fetch=fetch)
    assert len(result.jobs) == 20
    assert result.complete is True
    assert result.stop is None
    assert result.jobs[0]["description"] == "Advert"
    assert "Corporate" not in result.jobs[0]["description"]
    assert "Internal" not in result.jobs[0]["description"]
    assert "offset=25" not in "".join(fetch.urls)


def test_repeated_page_ids_do_not_double_count_and_stop_short():
    first = _page([_row(str(i)) for i in range(1, 26)], 36)
    second = _page([_row(str(i)) for i in range(1, 12)], 36, offset=25)
    fetch = _Fetch({0: first, 25: second}, detail_fail=True)
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    ids = [job["reference"] for job in result.jobs]
    assert len(ids) == len(set(ids))
    assert result.complete is False
    assert result.stop == "pager short"


def test_secondary_locations_join_and_facet_names_are_not_locations():
    row = _row(
        "9",
        location="Kyiv, Ukraine",
        secondaryLocations=[{"Name": "Dnipro, Ukraine"}, {"Name": "Mykolaiv, Ukraine"}],
    )
    page = json.loads(_page([row], 1))
    page["items"][0]["categoriesFacet"] = [{"Name": "Finance"}]
    page["items"][0]["organizationsFacet"] = [{"Name": "Legal Employer"}]
    details = {
        "9": json.dumps(
            {
                "items": [
                    {
                        "Id": "9",
                        "Title": "Role",
                        "PrimaryLocation": "Kyiv, Ukraine",
                        "secondaryLocations": [
                            {"Name": "Dnipro, Ukraine"},
                            {"Name": "Mykolaiv, Ukraine"},
                        ],
                        "WorkplaceType": "Remote",
                        "ContentLocale": "en",
                        "ExternalDescriptionStr": "<div>One</div><div>Two</div>",
                    }
                ]
            }
        )
    }
    fetch = _Fetch({0: json.dumps(page)}, details=details)
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert result.jobs[0]["location_raw"] == "Kyiv, Ukraine; Dnipro, Ukraine; Mykolaiv, Ukraine"
    assert "Finance" not in result.jobs[0]["location_raw"]
    assert "Legal Employer" not in result.jobs[0]["location_raw"]
    assert result.jobs[0]["is_remote"] is True
    assert result.jobs[0].get("advert_language") == "en"
    assert result.complete is True


def test_listing_language_us_is_not_an_advert_language():
    fetch = _Fetch({0: _page([_row("82", title="Finance Intern")], 1)}, detail_fail=True)
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert "advert_language" not in result.jobs[0]


def test_missing_detail_keeps_the_row():
    fetch = _Fetch({0: _page([_row("82", title="Finance Intern")], 1)})
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert len(result.jobs) == 1
    assert result.jobs[0]["title"] == "Finance Intern"
    assert result.complete is False
    assert result.stop == "job detail unread"


def test_stated_total_above_rows_read_is_incomplete():
    fetch = _Fetch({0: _page([_row("1")], 4)}, detail_fail=True)
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert result.complete is False
    assert result.stop == "pager short"
    assert result.expected == 4


def test_page_cap_stops_after_eight_requisition_pages():
    pages = {}
    for index in range(8):
        offset = index * 25
        rows = [_row(str(offset + n + 1)) for n in range(25)]
        pages[offset] = _page(rows, 300, offset=offset)
    fetch = _Fetch(pages, detail_fail=True)
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert result.complete is False
    assert result.stop == "page cap"
    assert len([url for url in fetch.urls if "recruitingCEJobRequisitions?" in url]) == 8


def test_detail_cap_leaves_later_jobs_on_listing_fields():
    rows_a = [_row(str(i)) for i in range(1, 26)]
    rows_b = [_row(str(i)) for i in range(26, 51)]
    rows_c = [_row(str(i)) for i in range(51, 76)]
    rows_d = [_row(str(i)) for i in range(76, 82)]
    details = {}
    for i in range(1, 82):
        details[str(i)] = json.dumps(
            {
                "items": [
                    {
                        "Id": str(i),
                        "Title": "Role",
                        "PrimaryLocation": "Kenya",
                        "ContentLocale": "en",
                        "ExternalDescriptionStr": "Advert",
                    }
                ]
            }
        )
    fetch = _Fetch(
        {
            0: _page(rows_a, 81),
            25: _page(rows_b, 81, offset=25),
            50: _page(rows_c, 81, offset=50),
            75: _page(rows_d, 81, offset=75),
        },
        details=details,
    )
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert len(result.jobs) == 81
    assert result.complete is False
    assert result.stop == "detail cap"
    detail_urls = [url for url in fetch.urls if "recruitingCEJobRequisitionDetails" in url]
    assert len(detail_urls) == 80


def test_api_base_on_another_host_is_incomplete():
    html = _body("agra-listing.html").replace(
        "https://ekjd.fa.em2.oraclecloud.com:443",
        "https://example.org:443",
    )
    fetch = _Fetch({0: _body("agra-requisitions.json")})
    result = _read(html, _AGRA, fetch=fetch)
    assert result.jobs == []
    assert result.complete is False
    assert result.stop == "unreadable listing"
    assert fetch.urls == []


def test_probe_allows_only_offset_zero_requisitions():
    host = "ekjd.fa.em2.oraclecloud.com"
    allowed = oracle.oracle_requisition_url(host, "CX", 0)
    later = oracle.oracle_requisition_url(host, "CX", 25)
    detail = oracle.oracle_detail_url(host, "CX", "82")
    assert oracle.oracle_probe_allows(allowed, host) is True
    assert oracle.oracle_probe_allows(later, host) is False
    assert oracle.oracle_probe_allows(detail, host) is False
    assert oracle.oracle_probe_allows(allowed, "egpy.fa.us2.oraclecloud.com") is False


def test_refused_later_page_reports_stated_total_unread():
    class Later:
        def __init__(self):
            self.urls = []

        async def __call__(self, request: Request) -> Response:
            self.urls.append(request.url)
            if "offset=0" in request.url and "recruitingCEJobRequisitions" in request.url:
                return Response(
                    200,
                    _page([_row(str(i)) for i in range(1, 26)], 36),
                    content_type="application/json",
                )
            return Response(0, "", stop="first page only")

    fetch = Later()
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert len(result.jobs) == 25
    assert result.complete is False
    assert result.stop == "stated total unread"
    assert not any("recruitingCEJobRequisitionDetails" in url for url in fetch.urls)


def test_fetch_none_reports_stated_total_unread():
    result = _read(_body("agra-listing.html"), _AGRA)
    assert result.jobs == []
    assert result.complete is False
    assert result.stop == "stated total unread"


def test_empty_catalogue_is_complete():
    fetch = _Fetch({0: _page([], 0)})
    result = _read(_body("agra-listing.html"), _AGRA, fetch=fetch)
    assert result.jobs == []
    assert result.complete is True
    assert result.stop == "empty catalogue"
