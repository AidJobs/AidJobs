"""Oracle Candidate Experience listing reader. No network."""
from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from contracts.outbound import HOST_GROUP_LIMITS
from contracts.reader import Request, Response
from crawler_v2 import job_pages, oracle
from crawler_v2.job_pages import link_key, saved_job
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
    def __init__(self, pages, details=None, detail_fail=False, detail_refused=False):
        self.pages = pages
        self.details = details or {}
        self.detail_fail = detail_fail
        self.detail_refused = detail_refused
        self.urls = []

    async def __call__(self, request: Request) -> Response:
        self.urls.append(request.url)
        if "recruitingCEJobRequisitionDetails" in request.url:
            if self.detail_fail:
                return Response(0, "", stop="first page only")
            if self.detail_refused:
                return Response(403, "", stop="HTTP 403")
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


# --- C-4: saved jobs' details are not downloaded again ----------------------------------------

_HOST = "ekjd.fa.em2.oraclecloud.com"


def _apply(job_id: str) -> str:
    return oracle.oracle_apply_url(_HOST, "en", "CX", job_id)


def _detail(job_id: str, title: str = "Role", **extra) -> str:
    item = {
        "Id": job_id,
        "Title": title,
        "PrimaryLocation": "Kenya",
        "ExternalPostedStartDate": "2026-12-10T11:08:51+00:00",
        "ExternalPostedEndDate": "2027-03-31T21:55:00+00:00",
        "ContentLocale": "en",
        "ExternalDescriptionStr": f"<p>Full advert {job_id}</p>",
    }
    item.update(extra)
    return json.dumps({"items": [item]})


@pytest.fixture(autouse=True)
def _no_rotation(monkeypatch):
    # The rotation's own tests turn it back on.
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 0)


def _saved(*entries):
    """{link_key: [SavedJob]} as the API crawler hands it to the reader."""
    by_link = {}
    for job_id, fields in entries:
        fields = dict(fields)
        deadline = fields.pop("deadline", None)
        hidden = fields.pop("hidden", False)
        fields.setdefault("description_chars", 4000)
        by_link.setdefault(link_key(_apply(job_id)), []).append(
            saved_job(f"stored-{job_id}", deadline, hidden=hidden, **fields)
        )
    return by_link


def _read_saved(rows, saved, details=None, source_extra=None, **fetch_kwargs):
    fetch = _Fetch({0: _page(rows, len(rows))}, details=details or {}, **fetch_kwargs)
    reader = OracleListingReader()
    source = {"careers_url": _AGRA, "saved_jobs": saved, **(source_extra or {})}
    listing = Response(200, _body("agra-listing.html"))
    result = asyncio.run(reader.read(listing, source, fetch=fetch))
    asked = [url for url in fetch.urls if "recruitingCEJobRequisitionDetails" in url]
    return result, asked


def _asked_ids(asked):
    return sorted(url.split("Id=%22", 1)[1].split("%22", 1)[0] for url in asked)


def test_only_new_jobs_details_are_downloaded_and_the_listing_stays_complete():
    rows = [_row("1", title="Role 1"), _row("2", title="Role 2"), _row("3", title="Role 3")]
    saved = _saved(("1", {"title": "Role 1"}), ("2", {"title": "Role 2"}))
    result, asked = _read_saved(rows, saved, details={"3": _detail("3", "Role 3")})
    assert _asked_ids(asked) == ["3"]
    # Skipped saved jobs count as read: every row is returned and the listing is complete,
    # so absence expiry still sees them listed.
    assert [job["reference"] for job in result.jobs] == ["1", "2", "3"]
    assert result.complete is True
    assert result.stop is None
    new = result.jobs[2]
    assert new["description"] == "Full advert 3"
    assert new["deadline"] == "2027-03-31"
    assert "page_not_read" not in new


def test_a_skipped_saved_job_keeps_its_stored_title_and_full_description():
    # The listing title differs from the detail title the job was saved under, and the listing
    # carries only a short excerpt: neither may reach the save.
    rows = [_row("1", title="Finance Officer")]
    saved = _saved(("1", {"title": "Senior Finance Officer (P4)", "has_posted_on": True}))
    result, asked = _read_saved(rows, saved)
    assert asked == []
    [job] = result.jobs
    assert job["title"] == "Senior Finance Officer (P4)"
    assert "description" not in job
    assert job["page_not_read"] is True
    # The stored posting day came from the detail; the listing's day does not replace it.
    assert "posted_on" not in job
    assert job["location_raw"] == "Kenya"
    assert job["reference"] == "1" and job["apply_url"] == _apply("1")
    assert result.complete is True


def test_a_saved_job_without_a_stored_posting_day_takes_the_listing_day():
    result, asked = _read_saved([_row("1")], _saved(("1", {"title": "Role"})))
    assert asked == []
    assert result.jobs[0]["posted_on"] == "2026-11-30"


def test_a_saved_job_with_a_blank_description_downloads_its_detail():
    saved = _saved(("1", {"title": "Role", "description_blank": True}))
    result, asked = _read_saved([_row("1")], saved, details={"1": _detail("1")})
    assert _asked_ids(asked) == ["1"]
    assert result.jobs[0]["description"] == "Full advert 1"
    assert "page_not_read" not in result.jobs[0]
    assert result.complete is True


def test_a_saved_job_near_or_after_its_deadline_downloads_its_detail():
    today = date.today()
    rows = [_row("1"), _row("2"), _row("3")]
    saved = _saved(
        ("1", {"title": "Role", "deadline": (today + timedelta(days=2)).isoformat()}),
        ("2", {"title": "Role", "deadline": (today - timedelta(days=30)).isoformat()}),
        ("3", {"title": "Role", "deadline": (today + timedelta(days=60)).isoformat()}),
    )
    details = {job_id: _detail(job_id) for job_id in ("1", "2")}
    result, asked = _read_saved(rows, saved, details=details)
    # Oracle publishes the deadline only on the detail: an extension is caught there.
    assert _asked_ids(asked) == ["1", "2"]
    assert result.jobs[2]["page_not_read"] is True
    assert result.complete is True


def test_hidden_only_or_ambiguous_saved_jobs_download_their_detail():
    rows = [_row("1"), _row("2")]
    saved = _saved(
        ("1", {"title": "Role", "hidden": True}),
        ("2", {"title": "Role"}),
        ("2", {"title": "Role"}),
    )
    details = {job_id: _detail(job_id) for job_id in ("1", "2")}
    result, asked = _read_saved(rows, saved, details=details)
    assert _asked_ids(asked) == ["1", "2"]
    assert not any(job.get("page_not_read") for job in result.jobs)


def test_without_the_saved_jobs_every_detail_is_downloaded():
    rows = [_row("1"), _row("2")]
    details = {job_id: _detail(job_id) for job_id in ("1", "2")}
    for saved in (None, {}):
        result, asked = _read_saved(rows, saved, details=details)
        assert _asked_ids(asked) == ["1", "2"]
        assert result.complete is True


def test_the_detail_cap_counts_only_the_details_still_to_read():
    rows = [_row(str(i)) for i in range(1, 91)]
    pages = {
        offset: _page(rows[offset:offset + 25], 90, offset=offset) for offset in (0, 25, 50, 75)
    }
    saved = _saved(*[(str(i), {"title": "Role"}) for i in range(1, 86)])
    details = {str(i): _detail(str(i)) for i in range(86, 91)}
    fetch = _Fetch(pages, details=details)
    source = {"careers_url": _AGRA, "saved_jobs": saved}
    result = asyncio.run(
        OracleListingReader().read(Response(200, _body("agra-listing.html")), source, fetch=fetch)
    )
    asked = [url for url in fetch.urls if "recruitingCEJobRequisitionDetails" in url]
    assert _asked_ids(asked) == [str(i) for i in range(86, 91)]
    assert len(result.jobs) == 90
    assert result.complete is True


def test_a_saved_job_whose_detail_fails_still_keeps_its_stored_title_and_description():
    # A detail read for a blank-deadline-window job fails: its listing row must not replace the
    # stored title (identity) or the stored full description.
    today = date.today()
    saved = _saved(("1", {"title": "Senior Role 1",
                          "deadline": (today + timedelta(days=1)).isoformat()}))
    result, asked = _read_saved([_row("1", title="Role 1")], saved, detail_fail=True)
    assert _asked_ids(asked) == ["1"]
    [job] = result.jobs
    assert job["title"] == "Senior Role 1"
    assert "description" not in job
    assert job["page_not_read"] is True
    assert result.complete is False


def test_an_incomplete_listing_keeps_saved_jobs_stored_title_and_description():
    rows = [_row(str(i), title=f"Role {i}") for i in range(1, 26)]
    saved = _saved(("1", {"title": "Senior Role 1"}))
    fetch = _Fetch({0: _page(rows, 40)}, detail_fail=True)
    source = {"careers_url": _AGRA, "saved_jobs": saved}
    result = asyncio.run(
        OracleListingReader().read(Response(200, _body("agra-listing.html")), source, fetch=fetch)
    )
    assert result.complete is False
    first = result.jobs[0]
    assert (first["title"], first["page_not_read"]) == ("Senior Role 1", True)
    assert "description" not in first
    assert result.jobs[1]["description"] == "Short advert"
    assert "page_not_read" not in result.jobs[1]


def test_a_saved_job_holding_only_the_listing_excerpt_downloads_its_detail():
    # A job first saved from its listing row (its detail failed, or the cap or an early end
    # left it unread) holds the excerpt and no deadline: it is read again until the full
    # advert is saved. An unknown stored length is read again too.
    excerpt = len("Short advert")
    rows = [_row("1"), _row("2"), _row("3"), _row("4")]
    saved = _saved(
        ("1", {"title": "Role", "description_chars": excerpt}),
        ("2", {"title": "Role", "description_chars": excerpt + 40}),
        ("3", {"title": "Role", "description_chars": None}),
        ("4", {"title": "Role", "description_chars": excerpt + 41}),
    )
    details = {job_id: _detail(job_id) for job_id in ("1", "2", "3")}
    result, asked = _read_saved(rows, saved, details=details)
    assert _asked_ids(asked) == ["1", "2", "3"]
    by_ref = {job["reference"]: job for job in result.jobs}
    assert by_ref["1"]["description"] == "Full advert 1"
    assert by_ref["1"]["deadline"] == "2027-03-31"
    assert by_ref["4"]["page_not_read"] is True and "description" not in by_ref["4"]
    assert result.complete is True


def test_the_deadline_window_uses_the_runs_database_day():
    saved = _saved(("1", {"title": "Role", "deadline": "2027-03-31"}))
    near = {"saved_jobs_day": date(2027, 3, 29)}
    _result, asked = _read_saved([_row("1")], saved, {"1": _detail("1")}, near)
    assert _asked_ids(asked) == ["1"]
    far = {"saved_jobs_day": date(2027, 1, 2)}
    _result, asked = _read_saved([_row("1")], saved, {"1": _detail("1")}, far)
    assert asked == []


def test_saved_jobs_details_are_read_again_in_turn(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    rows = [_row(str(i)) for i in range(1, 6)]
    saved = _saved(*[(str(i), {"title": "Role"}) for i in range(1, 6)])
    details = {str(i): _detail(str(i)) for i in range(1, 6)}
    seen = []
    for turn in range(3):
        result, asked = _read_saved(rows, saved, details, {"saved_jobs_turn": turn})
        read = _asked_ids(asked)
        assert len(read) == 2
        assert result.complete is True
        by_ref = {job["reference"]: job for job in result.jobs}
        for job_id in read:
            assert "page_not_read" not in by_ref[job_id]
            assert by_ref[job_id]["description"] == f"Full advert {job_id}"
        seen.extend(read)
    assert sorted(set(seen), key=int) == ["1", "2", "3", "4", "5"]


def test_rotation_reads_stay_within_the_cap_and_the_cap_leaves_the_listing_complete(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    monkeypatch.setattr("crawler_v2.readers.DETAIL_CAP", 3)
    rows = [_row(str(i)) for i in range(1, 7)]
    saved = _saved(*[(str(i), {"title": "Role"}) for i in range(1, 4)])
    details = {str(i): _detail(str(i)) for i in range(1, 7)}
    result, asked = _read_saved(rows, saved, details)
    # Three new jobs fill the cap; no rotation row is read; the listing is complete.
    assert _asked_ids(asked) == ["4", "5", "6"]
    assert result.complete is True
    # One new job: both rotation rows fit beside it.
    saved = _saved(*[(str(i), {"title": "Role"}) for i in range(1, 6)])
    result, asked = _read_saved(rows, saved, details)
    assert len(asked) == 3 and "6" in _asked_ids(asked)
    assert result.complete is True


def test_a_failed_rotation_read_keeps_the_saved_row_and_the_listing_complete(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    rows = [_row(str(i), title=f"Role {i}") for i in range(1, 4)]
    saved = _saved(*[(str(i), {"title": f"Senior Role {i}"}) for i in range(1, 4)])
    # No detail is served: the two rotation reads answer 404.
    result, asked = _read_saved(rows, saved)
    assert len(asked) == 2
    assert result.complete is True and result.stop is None
    for job in result.jobs:
        # Every row, read in turn or not, is the saved job's listing row.
        assert job["page_not_read"] is True
        assert job["title"] == f"Senior Role {job['reference']}"
        assert "description" not in job


def test_a_refused_rotation_read_stops_the_reads_and_leaves_the_listing_incomplete(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    rows = [_row(str(i), title=f"Role {i}") for i in range(1, 4)]
    saved = _saved(*[(str(i), {"title": f"Senior Role {i}"}) for i in range(1, 4)])
    details = {str(i): _detail(str(i)) for i in range(1, 4)}
    # The first rotation read answers 403: a refusal stops the reads, as on a required row.
    result, asked = _read_saved(rows, saved, details, detail_refused=True)
    assert len(asked) == 1
    assert result.complete is False
    assert result.stop == "job detail unread"
    for job in result.jobs:
        assert job["page_not_read"] is True
        assert job["title"] == f"Senior Role {job['reference']}"
        assert "description" not in job


# --- C-4 through the API crawler: the saved-jobs read and the save ----------------------------


class _Run:
    token = "run-c4"

    def __init__(self):
        self.saved = []
        self.thin = []

    async def save(self, save_jobs, jobs, source_id, org_name, **kwargs):
        self.saved.append([dict(job) for job in jobs])
        self.thin.append([dict(job) for job in kwargs.get("thin") or []])
        return {"inserted": 0, "updated": 0, "skipped": 0, "failed": 0, "observed": 0}


class _Logger:
    def log_extraction(self, **kwargs):
        pass

    def log_failed_insert(self, **kwargs):
        pass


def _api_crawler(saved, details, rows):
    from crawler_v2.api_crawler import SimpleAPICrawler

    api = SimpleAPICrawler("postgresql://unused@127.0.0.1/none")
    api.extraction_logger = _Logger()
    api.quality_scorer = None
    api._previous_kept_row = lambda source_id: None
    api._previous_reader_name = lambda source_id: None
    api.saved_reads = []

    def saved_jobs_for_reader(source_id):
        api.saved_reads.append(source_id)
        if isinstance(saved, Exception):
            raise saved
        return saved, 0, None

    fetch = _Fetch({0: _page(rows, len(rows))}, details=details)

    async def fetch_api_response(url, headers=None, *, budget_group=None, method="GET",
                                 json_body=None):
        if url == _AGRA:
            fetch.urls.append(url)
            return Response(200, _body("agra-listing.html"))
        return await fetch(Request(url))

    api._saved_jobs_for_reader = saved_jobs_for_reader
    api.fetch_api_response = fetch_api_response
    return api, fetch


def _crawl(api):
    run = _Run()
    source = {"id": "src-oracle", "org_name": "AGRA", "careers_url": _AGRA, "source_type": "api"}
    return asyncio.run(api.crawl_source(source, run)), run


def test_the_api_crawler_hands_the_saved_jobs_to_the_reader_and_saves_skipped_rows():
    rows = [_row("1", title="Role 1"), _row("2", title="Role 2")]
    api, fetch = _api_crawler(
        _saved(("1", {"title": "Senior Role 1"})), {"2": _detail("2", "Role 2")}, rows
    )
    result, run = _crawl(api)
    assert api.saved_reads == ["src-oracle"]
    asked = [url for url in fetch.urls if "recruitingCEJobRequisitionDetails" in url]
    assert _asked_ids(asked) == ["2"]
    assert result["listing"]["complete"] is True
    [saved_rows] = run.saved
    by_ref = {job["reference"]: job for job in saved_rows}
    assert by_ref["1"]["title"] == "Senior Role 1"
    assert "description" not in by_ref["1"]
    assert by_ref["2"]["description"] == "Full advert 2"
    assert run.thin == [[]]


def test_a_skipped_row_without_a_deadline_or_place_is_still_seen_through_observation():
    # A one-job board (two or more /job/{id} links are admitted as a family): the listing gives
    # no place and Oracle's deadline is only on the detail, so admission rejects the row. It
    # goes to the observation path, which records the saved job as seen.
    rows = [_row("1", title="Role 1", location="")]
    api, fetch = _api_crawler(_saved(("1", {"title": "Senior Role 1"})), {}, rows)
    result, run = _crawl(api)
    assert not any("recruitingCEJobRequisitionDetails" in url for url in fetch.urls)
    assert run.saved == [[]]
    [[thin]] = run.thin
    assert (thin["reference"], thin["title"], thin["page_not_read"]) == ("1", "Senior Role 1", True)
    assert "description" not in thin
    assert result["listing"]["complete"] is True


def test_a_new_row_admission_rejects_is_not_sent_to_observation():
    rows = [_row("1", title="Role 1", location="")]
    detail = _detail("1", "Role 1", PrimaryLocation="", ExternalPostedEndDate=None)
    api, _fetch = _api_crawler({}, {"1": detail}, rows)
    _result, run = _crawl(api)
    assert run.saved == [[]]
    assert run.thin == [[]]


def test_a_failed_saved_jobs_read_downloads_every_detail():
    rows = [_row("1"), _row("2")]
    details = {job_id: _detail(job_id) for job_id in ("1", "2")}
    api, fetch = _api_crawler(RuntimeError("database away"), details, rows)
    result, _run = _crawl(api)
    asked = [url for url in fetch.urls if "recruitingCEJobRequisitionDetails" in url]
    assert _asked_ids(asked) == ["1", "2"]
    assert result["listing"]["complete"] is True
