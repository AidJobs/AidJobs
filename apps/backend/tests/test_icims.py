"""The iCIMS plain-page reader (growth step 6, three known hosts).

Verbatim fixtures are the cool-down captures of 28 November 2026 for Church World Service and
SOS Children's Villages, and of 8 December 2026 for Natural Resources Defense Council (NRDC,
two listing pages). Synthetic cases cover paging and host bounds. No network and no database.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from contracts.admission import admit_batch
from contracts.reader import CANDIDATE_FIELDS, Response
from crawler.plugins.icims import (
    ELIGIBLE_HOSTS,
    IcimsPlainListingReader,
    eligible_listing_url,
)
from crawler_v2.readers import (
    GeneralReader,
    IcimsReader,
    JobviteReader,
    PageUpReader,
    SitesReader,
    SuccessFactorsReader,
    html_readers,
    read_listing,
)
from crawler_v2.simple_crawler import SimpleCrawler

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "icims"
_CWS = "https://careers-cwsglobal.icims.com/jobs/search"
_SOS = "https://careers-sos-kd.icims.com/jobs/search"
_NRDC = "https://careers-nrdc.icims.com/jobs/search"
_NRDC_P2 = "https://careers-nrdc.icims.com/jobs/search?pr=1"
_OTHER_ICIMS = "https://careers-chai.icims.com/jobs/search"
_OTHER_HOST = "https://careers.example.org/jobs/search"

_CWS_ROWS = [
    ("Program Supervisor", "US-NY-Rochester",
     "https://careers-cwsglobal.icims.com/jobs/4443/program-supervisor/job"),
    ("Program Officer - Temporary Leave Coverage", "US-Remote",
     "https://careers-cwsglobal.icims.com/jobs/4439/program-officer---temporary-leave-coverage/job"),
    ("Program Officer - Economic Security", "US-Remote",
     "https://careers-cwsglobal.icims.com/jobs/4438/program-officer---economic-security/job"),
    ("Staff Attorney - NY", "US-NY-New York",
     "https://careers-cwsglobal.icims.com/jobs/4437/staff-attorney---ny/job"),
    ("Program Manager - Virtual Integration Services", "US-Remote",
     "https://careers-cwsglobal.icims.com/jobs/4436/program-manager---virtual-integration-services/job"),
    ("Case Manager", "US-TX-Houston",
     "https://careers-cwsglobal.icims.com/jobs/4408/case-manager/job"),
    ("Case Manager - Program for Initial Resettlement", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4406/case-manager---program-for-initial-resettlement/job"),
    ("Case Manager", "US-CO-Fort Collins",
     "https://careers-cwsglobal.icims.com/jobs/4398/case-manager/job"),
    ("Case Aide", "US-NC-Wilmington",
     "https://careers-cwsglobal.icims.com/jobs/4387/case-aide/job"),
    ("Community Engagement Assistant", "US-TX-Dallas",
     "https://careers-cwsglobal.icims.com/jobs/4382/community-engagement-assistant/job"),
    ("Medical & Human Services Interpreter - Russian & Ukrainian - Per Diem", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4365/medical-%26-human-services-interpreter---russian-%26-ukrainian---per-diem/job"),
    ("Medical & Human Services Interpreter - Dari & Pashto - Per Diem", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4364/medical-%26-human-services-interpreter---dari-%26-pashto---per-diem/job"),
    ("Medical & Human Services Interpreter - Spanish - Per Diem", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4363/medical-%26-human-services-interpreter---spanish---per-diem/job"),
    ("Medical & Human Services Interpreter - Swahili - Per Diem", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4362/medical-%26-human-services-interpreter---swahili---per-diem/job"),
    ("Medical & Human Services Interpreter - Kurdish - Per Diem", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4361/medical-%26-human-services-interpreter---kurdish---per-diem/job"),
    ("Medical & Human Services Interpreter - Arabic - Per Diem", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4360/medical-%26-human-services-interpreter---arabic---per-diem/job"),
    ("Development Manager", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4313/development-manager/job"),
    ("Staff Attorney", "US-VA-Harrisonburg",
     "https://careers-cwsglobal.icims.com/jobs/4261/staff-attorney/job"),
    ("Staff Attorney - Delray Beach, FL", "US-FL-Delray Beach",
     "https://careers-cwsglobal.icims.com/jobs/4251/staff-attorney---delray-beach%2c-fl/job"),
]

_SOS_ROWS = [
    ("Project Health Officer (Kebribeyah)", "ET-Gode",
     "https://careers-sos-kd.icims.com/jobs/3189/project-health-officer-%28kebribeyah%29/job"),
    ("Call for consultancy external evaluation of the governance reform", "REM",
     "https://careers-sos-kd.icims.com/jobs/3156/call-for-consultancy-external-evaluation-of-the-governance-reform/job"),
    ("Project Coordinator (Kebribeyah)", "ET-Gode",
     "https://careers-sos-kd.icims.com/jobs/3090/project-coordinator-%28kebribeyah%29/job"),
    ("Project Livelihood Officer (Abbiy Addi)", "ET-Mekelle",
     "https://careers-sos-kd.icims.com/jobs/3057/project-livelihood-officer-%28abbiy-addi%29/job"),
    ("Project Education Officer (Kebribeyah)", "ET-Gode",
     "https://careers-sos-kd.icims.com/jobs/2992/project-education-officer-%28kebribeyah%29/job"),
    ("Project Child Protection Officer (Kebribeyah)", "ET-Gode",
     "https://careers-sos-kd.icims.com/jobs/2991/project-child-protection-officer-%28kebribeyah%29/job"),
    ("Project Livelihood Officer (Kebribeyah)", "ET-Gode",
     "https://careers-sos-kd.icims.com/jobs/2963/project-livelihood-officer-%28kebribeyah%29/job"),
    ("Project Finance and Admin Officer (Kebribeyah)", "ET-Gode",
     "https://careers-sos-kd.icims.com/jobs/2962/project-finance-and-admin-officer-%28kebribeyah%29/job"),
    ("Project Cashier (Kebribeyah)", "ET-Gode",
     "https://careers-sos-kd.icims.com/jobs/2961/project-cashier-%28kebribeyah%29/job"),
    ("General Manager – Social Business", "ET-Addis Ababa",
     "https://careers-sos-kd.icims.com/jobs/2960/general-manager-%e2%80%93-social-business/job"),
    ("ENFERMEIRO/A", "GW-Bissau",
     "https://careers-sos-kd.icims.com/jobs/2892/enfermeiro-a/job"),
    ("Pharmacy Assistant", "SO",
     "https://careers-sos-kd.icims.com/jobs/2866/pharmacy-assistant/job"),
    ("National Ombuds Guinea Bissau", "GW",
     "https://careers-sos-kd.icims.com/jobs/2865/national-ombuds-guinea-bissau/job"),
]

_NRDC_P1_ROWS = [
    ("Executive Assistant", "US-DC-Washington",
     "https://careers-nrdc.icims.com/jobs/6278/executive-assistant/job"),
    ("Insurance and Climate Risk Advocate", "US",
     "https://careers-nrdc.icims.com/jobs/6179/insurance-and-climate-risk-advocate/job"),
    ("Workforce and Economic Inclusion Analyst", "US",
     "https://careers-nrdc.icims.com/jobs/6149/workforce-and-economic-inclusion-analyst/job"),
    ("Senior Communications Manager, Environmental Health", "US",
     "https://careers-nrdc.icims.com/jobs/6148/senior-communications-manager%2c-environmental-health/job"),
    ("Nature Innovation Hub Advocate", "US",
     "https://careers-nrdc.icims.com/jobs/6147/nature-innovation-hub-advocate/job"),
    ("Nature Innovation Hub Director", "US",
     "https://careers-nrdc.icims.com/jobs/6146/nature-innovation-hub-director/job"),
    ("Sr. Analyst, Industry Decarbonization Program", "CN-Beijing",
     "https://careers-nrdc.icims.com/jobs/6113/sr.-analyst%2c-industry-decarbonization-program/job"),
    ("Associate General Counsel",
     "US-NY-New York | US-IL-Chicago | US-CA-Santa Monica | US-CA-San Francisco | US-DC-Washington",
     "https://careers-nrdc.icims.com/jobs/6079/associate-general-counsel/job"),
    ("Attorney",
     "US-NY-New York | US-DC-Washington | US-CA-Santa Monica | US-CA-San Francisco | US-IL-Chicago",
     "https://careers-nrdc.icims.com/jobs/6075/attorney/job"),
    ("Howard-NRDC Legal Fellow", "US",
     "https://careers-nrdc.icims.com/jobs/6042/howard-nrdc-legal-fellow/job"),
    ("Director/Senior Attorney, Land Conservation", "US",
     "https://careers-nrdc.icims.com/jobs/6040/director-senior-attorney%2c-land-conservation/job"),
    ("Associate Director, Institutional Giving Operations", "US | US",
     "https://careers-nrdc.icims.com/jobs/6036/associate-director%2c-institutional-giving-operations/job"),
    ("Policy Advocate, Virginia", "US-DC-Washington",
     "https://careers-nrdc.icims.com/jobs/6035/policy-advocate%2c-virginia/job"),
    ("Global Forest Policy Lead", "US-DC-Washington | US",
     "https://careers-nrdc.icims.com/jobs/6033/global-forest-policy-lead/job"),
    ("Tribal Engagement Fellow", "US-DC-Washington",
     "https://careers-nrdc.icims.com/jobs/6030/tribal-engagement-fellow/job"),
    ("Gift Planning Officer",
     ("US-DC-Washington | US-DC-Washington | US-IL-Chicago | "
      "US-CA-Santa Monica | US-CA-San Francisco"),
     "https://careers-nrdc.icims.com/jobs/6022/gift-planning-officer/job"),
    ("Associate Director, Prospect Research", "US",
     "https://careers-nrdc.icims.com/jobs/6021/associate-director%2c-prospect-research/job"),
    ("Administrative Coordinator", "US",
     "https://careers-nrdc.icims.com/jobs/6019/administrative-coordinator/job"),
    ("Senior Advocate, Environmental Health", "US-DC-Washington | US-NY-New York",
     "https://careers-nrdc.icims.com/jobs/6014/senior-advocate%2c-environmental-health/job"),
    ("Development Manager NRDC, Beijing Office", "CN-Beijing",
     "https://careers-nrdc.icims.com/jobs/6009/development-manager-nrdc%2c-beijing-office/job"),
]

_NRDC_P2_ROWS = [
    ("Political Affairs Director", "US-DC-Washington",
     "https://careers-nrdc.icims.com/jobs/5990/political-affairs-director/job"),
    ("Portfolio Management Coordinator",
     "US-NY-New York | US-DC-Washington | US-IL-Chicago | US-CA-Santa Monica | US-CA-San Francisco",
     "https://careers-nrdc.icims.com/jobs/5979/portfolio-management-coordinator/job"),
    ("New York Director, Government Affairs", "US-NY-New York | US-Any City",
     "https://careers-nrdc.icims.com/jobs/5908/new-york-director%2c-government-affairs/job"),
]


def _crawler():
    return SimpleCrawler("postgresql://unused")


def _html(name: str) -> str:
    return (_FIXTURES / name).read_bytes().decode("utf-8")


def _card_html(
    *,
    job_id: str = "1001",
    slug: str = "example-role",
    title: str = "Example Role",
    location: str | None = "US-NY-Rochester",
    additional: str | None = None,
    host: str = "careers-cwsglobal.icims.com",
) -> str:
    headers = []
    if location is not None:
        headers.append(
            '<div class="iCIMS_JobHeaderTag">'
            '<dt class="iCIMS_JobHeaderField">'
            '<span class="sr-only field-label">Location</span></dt>'
            f'<dd class="iCIMS_JobHeaderData"><span>{location}</span></dd></div>'
        )
    left = ""
    if additional is not None:
        left = (
            '<div class="col-xs-6 header left">'
            '<span class="sr-only field-label">Additional Locations</span>'
            f'<span>{additional}</span></div>'
        )
    return f"""
    <html><body>
    <h2 class="iCIMS_SubHeader_Jobs">Search Results Page 1 of 1</h2>
    <div class="iCIMS_Paginator_Bottom"></div>
    <select id="iCIMS_SortSelect"
      onchange="window.location.href='https://{host}/jobs/search?pr=0&amp;o=1'"></select>
    <ul class="container-fluid iCIMS_JobsTable">
      <li class="iCIMS_JobCardItem">
        {left}
        <div class="col-xs-12 title">
          <a class="iCIMS_Anchor" href="https://{host}/jobs/{job_id}/{slug}/job"
             title="{job_id} - {title}">
            <span class="sr-only field-label">Title</span>
            <h3>{title}</h3>
          </a>
        </div>
        {''.join(headers)}
      </li>
    </ul>
    </body></html>
    """


# ---------------------------------------------------------------------------------------------
# Verbatim captures.
# ---------------------------------------------------------------------------------------------


def test_eligible_hosts_are_only_the_three_known_accounts():
    assert ELIGIBLE_HOSTS == {
        "careers-cwsglobal.icims.com",
        "careers-sos-kd.icims.com",
        "careers-nrdc.icims.com",
    }
    assert eligible_listing_url(_CWS) and eligible_listing_url(_SOS)
    assert eligible_listing_url(_NRDC)
    assert not eligible_listing_url(_OTHER_ICIMS)
    assert not eligible_listing_url(_OTHER_HOST)
    assert not eligible_listing_url("https://careers-cwsglobal.icims.com/jobs/intro")


def test_the_saved_cws_page_gives_its_nineteen_jobs_with_locations():
    page = IcimsPlainListingReader().read_page(_html("cwsglobal.html"), _CWS)
    assert page.is_plain and page.link_count == 19 and not page.skipped
    assert page.page_of == (1, 1) and not page.has_next
    assert [
        (job["title"], job["location_raw"], job["apply_url"]) for job in page.jobs
    ] == list(_CWS_ROWS)


def test_the_saved_sos_page_gives_its_thirteen_jobs_with_additional_locations():
    page = IcimsPlainListingReader().read_page(_html("sos-kd.html"), _SOS)
    assert page.is_plain and page.link_count == 13 and not page.skipped
    assert page.page_of == (1, 1) and not page.has_next
    assert [
        (job["title"], job["location_raw"], job["apply_url"]) for job in page.jobs
    ] == list(_SOS_ROWS)
    assert any(job["location_raw"] == "REM" for job in page.jobs)
    assert any(job["location_raw"] == "ET-Gode" for job in page.jobs)


def test_the_saved_nrdc_page_one_gives_its_twenty_jobs_with_job_locations():
    page = IcimsPlainListingReader().read_page(_html("nrdc.html"), _NRDC)
    assert page.is_plain and page.link_count == 20 and not page.skipped
    assert page.page_of == (1, 2) and page.has_next
    assert page.next_url and "pr=1" in page.next_url
    assert [
        (job["title"], job["location_raw"], job["apply_url"]) for job in page.jobs
    ] == list(_NRDC_P1_ROWS)


def test_the_saved_nrdc_page_two_gives_its_three_jobs_and_has_no_next():
    page = IcimsPlainListingReader().read_page(_html("nrdc-page2.html"), _NRDC_P2)
    assert page.is_plain and page.link_count == 3 and not page.skipped
    assert page.page_of == (2, 2) and not page.has_next and page.next_url is None
    assert [
        (job["title"], job["location_raw"], job["apply_url"]) for job in page.jobs
    ] == list(_NRDC_P2_ROWS)


def test_walk_on_verbatim_captures_is_complete_and_never_fetches():
    calls = []

    async def spy(_url):
        calls.append(_url)
        return 200, "", ""

    crawler = _crawler()
    for name, url, expected in (
        ("cwsglobal.html", _CWS, 19),
        ("sos-kd.html", _SOS, 13),
    ):
        calls.clear()
        jobs, report = asyncio.run(
            crawler._icims_listing_jobs(_html(name), url, fetch=spy)
        )
        assert calls == []
        assert len(jobs) == expected
        assert report == {
            "pages": 1,
            "expected": expected,
            "complete": True,
            "stop": "all jobs read",
        }


def test_nrdc_walk_fetches_only_page_two_and_is_complete():
    from urllib.parse import urlparse

    calls = []

    async def spy(url):
        calls.append(url)
        path = urlparse(url).path.rstrip("/")
        assert path == "/jobs/search"
        assert "pr=1" in url
        return 200, _html("nrdc-page2.html"), ""

    jobs, report = asyncio.run(
        _crawler()._icims_listing_jobs(_html("nrdc.html"), _NRDC, fetch=spy)
    )
    assert len(calls) == 1
    assert urlparse(calls[0]).path.rstrip("/") == "/jobs/search"
    assert "pr=1" in calls[0]
    assert len(jobs) == 23
    assert [
        (job["title"], job["location_raw"], job["apply_url"]) for job in jobs
    ] == list(_NRDC_P1_ROWS) + list(_NRDC_P2_ROWS)
    assert report == {
        "pages": 2,
        "expected": 23,
        "complete": True,
        "stop": "all jobs read",
    }


def test_admission_takes_every_saved_card_from_the_listing_alone():
    for name, url, expected in (
        ("cwsglobal.html", _CWS, 19),
        ("sos-kd.html", _SOS, 13),
    ):
        jobs, _report = asyncio.run(_crawler()._icims_listing_jobs(_html(name), url))
        admitted, rejected = admit_batch([dict(job) for job in jobs], "html")
        assert len(admitted) == expected and rejected == []
        assert all(job.get("location_raw") for job in admitted)


def test_admission_takes_every_nrdc_card_from_the_two_page_walk():
    async def spy(_url):
        return 200, _html("nrdc-page2.html"), ""

    jobs, _report = asyncio.run(
        _crawler()._icims_listing_jobs(_html("nrdc.html"), _NRDC, fetch=spy)
    )
    admitted, rejected = admit_batch([dict(job) for job in jobs], "html")
    assert len(admitted) == 23 and rejected == []
    assert all(job.get("location_raw") for job in admitted)


def test_the_reader_sets_only_candidate_fields_and_uses_reader_card():
    jobs, _report = asyncio.run(_crawler()._icims_listing_jobs(_html("cwsglobal.html"), _CWS))
    for job in jobs:
        assert set(job) <= CANDIDATE_FIELDS
        assert job["record_class"] == "reader_card"
        assert "employment_type" not in job and "deadline" not in job
        assert "description" not in job and "is_remote" not in job
        assert "@" not in job.get("title", "") and "mailto:" not in str(job)


def test_two_case_manager_rows_stay_distinct():
    jobs, _report = asyncio.run(_crawler()._icims_listing_jobs(_html("cwsglobal.html"), _CWS))
    cases = [job for job in jobs if job["title"] == "Case Manager"]
    assert len(cases) == 2
    assert {job["location_raw"] for job in cases} == {"US-TX-Houston", "US-CO-Fort Collins"}
    assert cases[0]["apply_url"] != cases[1]["apply_url"]


def test_listing_step_names_the_icims_reader():
    crawler = _crawler()
    result = asyncio.run(
        read_listing(
            html_readers(crawler),
            Response(200, _html("cwsglobal.html")),
            {"careers_url": _CWS},
        )
    )
    assert result is not None
    assert result.reader == "icims"
    assert result.complete is True and len(result.jobs) == 19


def test_listing_step_names_icims_for_nrdc_and_walks_both_pages():
    async def spy(_url):
        return 200, _html("nrdc-page2.html"), ""

    crawler = _crawler()
    # Inject the same spy the walker would get via read_listing's fetch adapter by patching.
    original = crawler._icims_listing_jobs

    async def wrapped(first_html, careers_url, fetch=None):
        return await original(first_html, careers_url, fetch=spy)

    crawler._icims_listing_jobs = wrapped  # type: ignore[method-assign]
    result = asyncio.run(
        read_listing(
            html_readers(crawler),
            Response(200, _html("nrdc.html")),
            {"careers_url": _NRDC},
        )
    )
    assert result is not None
    assert result.reader == "icims"
    assert result.complete is True and len(result.jobs) == 23


# ---------------------------------------------------------------------------------------------
# Host bounds, fall-through, and paging.
# ---------------------------------------------------------------------------------------------


def test_table_copied_onto_another_host_with_cws_org_name_falls_through():
    html = _html("cwsglobal.html")
    assert "Church World Service" in html
    assert asyncio.run(_crawler()._icims_listing_jobs(html, _OTHER_HOST)) == ([], None)
    assert asyncio.run(_crawler()._icims_listing_jobs(html, _OTHER_ICIMS)) == ([], None)


def test_script_only_jobstable_mention_falls_through():
    html = """
    <html><body>
    <script>$('.iCIMS_JobsTable').find('.iCIMS_JobListingRow').each(function(){});</script>
    <p>Church World Service careers</p>
    </body></html>
    """
    assert asyncio.run(_crawler()._icims_listing_jobs(html, _CWS)) == ([], None)


def test_empty_jobs_table_falls_through_like_successfactors_without_tiles():
    html = """
    <html><body>
    <h2 class="iCIMS_SubHeader_Jobs">Search Results Page 1 of 1</h2>
    <ul class="container-fluid iCIMS_JobsTable"></ul>
    </body></html>
    """
    assert asyncio.run(_crawler()._icims_listing_jobs(html, _CWS)) == ([], None)


def test_saved_icrc_listing_is_still_successfactors_not_icims():
    icrc = (
        Path(__file__).resolve().parent / "fixtures" / "general_reader" / "icrc-listing.html"
    )
    html = icrc.read_bytes().decode("utf-8")
    crawler = _crawler()
    result = asyncio.run(
        read_listing(
            html_readers(crawler),
            Response(200, html),
            {"careers_url": "https://careers.icrc.org/go/Global-Opportunities/8821501/"},
        )
    )
    assert result is not None and result.reader == "successfactors"


def test_page_one_of_two_fetches_next_and_completes_when_page_two_arrives():
    page1 = _card_html().replace("Page 1 of 1", "Page 1 of 2")
    page2 = _card_html(job_id="1002", slug="second-role", title="Second Role").replace(
        "Page 1 of 1", "Page 2 of 2"
    )
    calls = []

    async def spy(url):
        calls.append(url)
        assert "pr=1" in url
        return 200, page2, ""

    jobs, report = asyncio.run(_crawler()._icims_listing_jobs(page1, _CWS, fetch=spy))
    assert calls == ["https://careers-cwsglobal.icims.com/jobs/search?pr=1"]
    assert [job["title"] for job in jobs] == ["Example Role", "Second Role"]
    assert report == {
        "pages": 2,
        "expected": 2,
        "complete": True,
        "stop": "all jobs read",
    }


def test_failed_next_page_keeps_page_one_jobs_as_partial():
    html = _card_html().replace("Page 1 of 1", "Page 1 of 2")
    calls = []

    async def spy(url):
        calls.append(url)
        return 200, "", ""

    jobs, report = asyncio.run(_crawler()._icims_listing_jobs(html, _CWS, fetch=spy))
    assert len(calls) == 1 and "pr=1" in calls[0]
    assert len(jobs) == 1
    assert report["complete"] is False and report["expected"] == 1
    assert "HTTP 200" in report["stop"]


def test_real_next_link_fetches_the_next_listing_only():
    html = _card_html().replace(
        '<div class="iCIMS_Paginator_Bottom"></div>',
        '<div class="iCIMS_Paginator_Bottom">'
        '<a rel="next" href="https://careers-cwsglobal.icims.com/jobs/search?pr=1">Next</a>'
        "</div>",
    ).replace("Page 1 of 1", "Page 1 of 2")
    page2 = _card_html(job_id="1002", slug="second-role", title="Second Role").replace(
        "Page 1 of 1", "Page 2 of 2"
    )
    calls = []

    async def spy(url):
        calls.append(url)
        return 200, page2, ""

    jobs, report = asyncio.run(_crawler()._icims_listing_jobs(html, _CWS, fetch=spy))
    assert calls == ["https://careers-cwsglobal.icims.com/jobs/search?pr=1"]
    assert len(jobs) == 2 and report["complete"] is True


def test_sort_control_pr0_and_empty_paginator_stay_complete():
    html = _card_html()
    jobs, report = asyncio.run(_crawler()._icims_listing_jobs(html, _CWS))
    assert len(jobs) == 1
    assert report == {
        "pages": 1,
        "expected": 1,
        "complete": True,
        "stop": "all jobs read",
    }


def test_both_location_and_additional_locations_are_kept_in_label_order():
    html = _card_html(location="US-NY-Rochester", additional="ET-Gode")
    page = IcimsPlainListingReader().read_page(html, _CWS)
    assert page.jobs[0]["location_raw"] == "US-NY-Rochester, ET-Gode"


def test_title_comes_from_the_heading_not_the_attribute_or_prefix():
    html = _card_html(title="Program Supervisor")
    page = IcimsPlainListingReader().read_page(html, _CWS)
    assert page.jobs[0]["title"] == "Program Supervisor"
    assert not page.jobs[0]["title"].startswith("Title")
    assert "4443" not in page.jobs[0]["title"]


def test_skipped_heading_makes_the_report_incomplete_with_expected_link_count():
    html = _card_html().replace("<h3>Example Role</h3>", "")
    jobs, report = asyncio.run(_crawler()._icims_listing_jobs(html, _CWS))
    assert jobs == []
    assert report["complete"] is False and report["expected"] == 0
    assert "skipped cards" in report["stop"] or "read 0" in report["stop"]


def test_heading_less_table_falls_through_on_read_listing_because_no_rows():
    # Walk returns an incomplete empty report; read_listing only keeps a reader with rows, so
    # the general reader still sees the page (should-fix from the independent code review).
    html = _card_html().replace("<h3>Example Role</h3>", "")
    crawler = _crawler()
    result = asyncio.run(
        read_listing(
            html_readers(crawler),
            Response(200, html),
            {"careers_url": _CWS},
        )
    )
    assert result is not None and result.reader == "general"


def test_missing_page_header_keeps_jobs_and_stays_incomplete():
    html = _card_html().replace(
        '<h2 class="iCIMS_SubHeader_Jobs">Search Results Page 1 of 1</h2>',
        "",
    )
    jobs, report = asyncio.run(_crawler()._icims_listing_jobs(html, _CWS))
    assert len(jobs) == 1
    assert report["complete"] is False and report["expected"] == 1
    assert "page total unclear" in report["stop"]
    crawler = _crawler()
    result = asyncio.run(
        read_listing(
            html_readers(crawler),
            Response(200, html),
            {"careers_url": _CWS},
        )
    )
    assert result is not None and result.reader == "icims" and result.complete is False


def test_icims_marks_are_weaker_than_claim_and_ignore_bare_word():
    reader = IcimsReader(_crawler())
    assert reader.marks('<ul class="iCIMS_JobsTable"></ul>')
    assert reader.marks('<script src="https://cdn02.icims.com/x.js"></script>')
    assert reader.marks('<li class="iCIMS_JobCardItem"></li>')
    assert not reader.marks("<html>mentions icims in prose only</html>")
    assert not reader.marks("<html>no marks</html>")


def test_html_readers_order_includes_icims_before_general():
    assert [reader.name for reader in html_readers(_crawler())] == [
        "pageup",
        "sites-engine",
        "successfactors",
        "icims",
        "jobvite",
        "general",
    ]
    assert [type(reader) for reader in html_readers(_crawler())] == [
        PageUpReader,
        SitesReader,
        SuccessFactorsReader,
        IcimsReader,
        JobviteReader,
        GeneralReader,
    ]
