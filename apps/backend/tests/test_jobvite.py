"""The Jobvite board reader (growth step 6; prosperglobal + earthjustice).

Verbatim fixtures: Prosper Global cool-down (3 December 2026) and Earthjustice cool-down (9 December 2026). Synthetic cases cover allowlist bounds, completeness, and marks. No network and no database.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from contracts.admission import admit_batch
from contracts.outbound import HOST_GROUP_LIMITS
from contracts.reader import CANDIDATE_FIELDS, Response
from crawler.plugins.jobvite import (
    ELIGIBLE_ACCOUNTS,
    JOBVITE_HOST,
    JobviteListingReader,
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

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "jobvite"
_PROSPER = "https://jobs.jobvite.com/prosperglobal/job/"
_PROSPER_JOBS = "https://jobs.jobvite.com/prosperglobal/jobs"
_PROSPER_SEARCH = "https://jobs.jobvite.com/prosperglobal/search"
_PROSPER_ROOT = "https://jobs.jobvite.com/prosperglobal/"
_EARTH = "https://jobs.jobvite.com/earthjustice/job/"
_EARTH_JOBS = "https://jobs.jobvite.com/earthjustice/jobs"
_MERCY = "https://jobs.jobvite.com/mercycorps/job/"
_HEIFER = "https://jobs.jobvite.com/heifer/job/"
_OTHER_HOST = "https://careers.example.org/prosperglobal/job/"
_DETAIL = "https://jobs.jobvite.com/prosperglobal/job/oao3AfwV"
_INTERNAL = "https://jobs.jobvite.com/mercycorps-internal/job/"

_PROSPER_ROWS = [
    ("Business Development and Partnership Consultant", "Africa - Various Locations, Kenya",
     "https://jobs.jobvite.com/prosperglobal/job/oao3AfwV"),
    ("Manager, Acquisition & Sustainer Growth - US base", "Various, United States",
     "https://jobs.jobvite.com/prosperglobal/job/o0O6Afwe"),
    ("Manager, Digital Marketing - US base", "Various, United States",
     "https://jobs.jobvite.com/prosperglobal/job/oIP6AfwX"),
    ("Gender, Safeguarding and Inclusion (GESI) Director, Climate-Smart Agriculture (CSA) Nigeria",
     "Abuja, Nigeria", "https://jobs.jobvite.com/prosperglobal/job/oKe0Afwi"),
    ("Strategic Pricing Advisor, UK, NL, Jordan, or Kenya (remote flexible)", None,
     "https://jobs.jobvite.com/prosperglobal/job/oeZCAfw9"),
    ("German Donor Engagement Consultant", "Anywhere, United States",
     "https://jobs.jobvite.com/prosperglobal/job/oNmWAfwp"),
    ("Peace and Governance Intergration: Measurement and Learning", None,
     "https://jobs.jobvite.com/prosperglobal/job/ooJ8Afwz"),
    ("Senior Director of Catalytic Finance - multiple locations",
     "Africa - Various Locations, Kenya",
     "https://jobs.jobvite.com/prosperglobal/job/od66AfwJ"),
    (
        "International Consultant Pool: Employee Relations, HR Investigations "
        "and ER People Team Training",
        "Anywhere, United States",
        "https://jobs.jobvite.com/prosperglobal/job/oP86Afwn",
    ),
    ("Senior Compensation & Benefits Advisor, EU and Strategic Initiatives- UK or NL", None,
     "https://jobs.jobvite.com/prosperglobal/job/owyfAfwD"),
    ("Evidence, Measurement, Learning and Impact Director, Climate-Smart Agriculture (CSA) Nigeria",
     "Abuja, Nigeria", "https://jobs.jobvite.com/prosperglobal/job/oTe0Afwr"),
    ("Operations Specialist - West Sudan", None,
     "https://jobs.jobvite.com/prosperglobal/job/o5W7Afws"),
    ("BLOOM Program Director - Ukraine", "Kyiv, Ukraine",
     "https://jobs.jobvite.com/prosperglobal/job/oZz9Bfw2"),
    ("Chief of Party, Haiti - Mercy Corps (Prosper Global)", "Port-au-Prince, Haiti",
     "https://jobs.jobvite.com/prosperglobal/job/oPdUAfwg"),
    ("Collective Sudan (CCS) Capacity Sharing and Localization Manager, Sudan", "Nyala, Sudan",
     "https://jobs.jobvite.com/prosperglobal/job/onmOAfwR"),
    ("Director Central America - Guatemala City, Guatemala", None,
     "https://jobs.jobvite.com/prosperglobal/job/oWCLAfwD"),
    ("Director of Program Development, Quality & Learning (PQL) - Port au Prince, Haiti",
     "Port-au-Prince, Haiti", "https://jobs.jobvite.com/prosperglobal/job/odoKAfwF"),
    ("Ecosystem Lead - Jobtech Alliance (based in Kenya or Nigeria)", "Nairobi, Kenya",
     "https://jobs.jobvite.com/prosperglobal/job/oB7YAfw0"),
    ("Expert Roster: Energy Access Consultants", "Anywhere, United States",
     "https://jobs.jobvite.com/prosperglobal/job/oxsxAfwQ"),
    ("Impact Assurance Advisor Consultant Roster", "Anywhere, United States",
     "https://jobs.jobvite.com/prosperglobal/job/odyVAfw0"),
    ("LAC Regional Operations Director - Colombia, Guatemala, or flexible US locations", None,
     "https://jobs.jobvite.com/prosperglobal/job/oxIaBfwK"),
    ("Lead Author - Gender-Focused Regional Socio-Economic Update", "Anywhere, United States",
     "https://jobs.jobvite.com/prosperglobal/job/orJUAfwo"),
    ("Learning and Impact Director – Jobtech Alliance", "Africa - Various Locations, Kenya",
     "https://jobs.jobvite.com/prosperglobal/job/opKXAfwq"),
    ("MSME Access to Finance Assessment and Approach Consultant - Caribbean",
     "Anywhere, United States", "https://jobs.jobvite.com/prosperglobal/job/odFXAfw9"),
    ("Program Director, Nigeria", "Abuja, Nigeria",
     "https://jobs.jobvite.com/prosperglobal/job/oAe0Afw8"),
    ("Project Director – Digital Advancement for Women Now, Nigeria", "Lagos, Nigeria",
     "https://jobs.jobvite.com/prosperglobal/job/oIJXAfwI"),
    ("Sprout Junior Product Development Engineering Consultant",
     "Africa - Various Locations, Kenya",
     "https://jobs.jobvite.com/prosperglobal/job/ofo3Afw0"),
    ("Start-Up Team Lead - Resilience", "., Sudan",
     "https://jobs.jobvite.com/prosperglobal/job/o1raBfwX"),
    ("Subawards Compliance Finance Officer, US, Puerto Rico, or Colombia",
     "Various, United States", "https://jobs.jobvite.com/prosperglobal/job/oi07AfwJ"),
    ("Web Engineering Consultant", "Africa - Various Locations, Kenya",
     "https://jobs.jobvite.com/prosperglobal/job/oPo3AfwA"),
]


_EARTH_ROWS = [
    ("Associate Attorney, Clean Energy", None,
     "https://jobs.jobvite.com/earthjustice/job/olz8Afwm"),
    ("Associate Attorney, Community Partnerships Program", "Los Angeles, California",
     "https://jobs.jobvite.com/earthjustice/job/oi6RAfwz"),
    ("Audience Editor", None,
     "https://jobs.jobvite.com/earthjustice/job/o8nOAfwD"),
    ("Earthjustice Action Candidate Engagement & Endorsements Manager",
     "Remote (Contiguous U.S.), United States",
     "https://jobs.jobvite.com/earthjustice/job/oqP7AfwG"),
    ("Earthjustice Action Political Research Manager", "Remote (U.S.), United States",
     "https://jobs.jobvite.com/earthjustice/job/oSB7AfwU"),
    ("Senior Attorney, Fossil Fuels", "New Orleans, Louisiana",
     "https://jobs.jobvite.com/earthjustice/job/orzwAfwQ"),
    ("Associate General Counsel, International", None,
     "https://jobs.jobvite.com/earthjustice/job/ooQ9BfwI"),
    ("Sr. Compliance Analyst", None,
     "https://jobs.jobvite.com/earthjustice/job/ogeWAfwK"),
    ("Director, Service Desk", None,
     "https://jobs.jobvite.com/earthjustice/job/oma8AfwY"),
    ("Associate Attorney, Midwest", "Chicago, Illinois",
     "https://jobs.jobvite.com/earthjustice/job/oOB8AfwR"),
    ("Public Affairs and Communications Strategist, Clean Energy", None,
     "https://jobs.jobvite.com/earthjustice/job/olj6Afw4"),
    ("Counsel, Strategic Legal Advocacy", "United States",
     "https://jobs.jobvite.com/earthjustice/job/ogG5Afwl"),
    ("Two-Year Senior Counsel, Appellate Enforcement", "United States",
     "https://jobs.jobvite.com/earthjustice/job/ob91AfwF"),
    ("Director, Internal Events", None,
     "https://jobs.jobvite.com/earthjustice/job/oLOaBfw4"),
]


def _crawler():
    return SimpleCrawler("postgresql://unused")


def _html(name: str) -> str:
    return (_FIXTURES / name).read_bytes().decode("utf-8")


def _card_html(
    *,
    job_id: str = "oao3AfwV",
    title: str = "Example Role",
    location: str | None = "Nairobi, Kenya",
    account: str = "prosperglobal",
    stated: str | None = None,
    next_href: str | None = None,
) -> str:
    location_html = ""
    if location is not None:
        location_html = f'<div class="ml-auto jv-job-list-location">{location}</div>'
    stated_html = f"<p>{stated}</p>" if stated else ""
    next_html = ""
    if next_href is not None:
        next_html = f'<a href="{next_href}">Next</a>'
    return f"""
    <html><body>
    <div class="jv-page">
      {stated_html}
      <div class="jv-job-list">
        <ul class="list-unstyled">
          <li class="row">
            <a href="/{account}/job/{job_id}" class="flex-row">
              <div class="jv-job-list-name">{title}</div>
              {location_html}
            </a>
          </li>
        </ul>
      </div>
      {next_html}
    </div>
    </body></html>
    """


# ---------------------------------------------------------------------------------------------
# Verbatim capture.
# ---------------------------------------------------------------------------------------------


def test_eligible_accounts_are_prosperglobal_and_earthjustice():
    assert JOBVITE_HOST == "jobs.jobvite.com"
    assert ELIGIBLE_ACCOUNTS == {"prosperglobal", "earthjustice"}
    assert eligible_listing_url(_PROSPER)
    assert eligible_listing_url(_PROSPER_JOBS)
    assert eligible_listing_url(_PROSPER_SEARCH)
    assert eligible_listing_url("https://jobs.jobvite.com/prosperglobal/search?p=0")
    assert eligible_listing_url(_PROSPER_ROOT)
    assert eligible_listing_url(_EARTH)
    assert eligible_listing_url(_EARTH_JOBS)
    assert eligible_listing_url("https://jobs.jobvite.com/earthjustice/search?p=0")
    assert not eligible_listing_url(_MERCY)
    assert not eligible_listing_url(_HEIFER)
    assert not eligible_listing_url(_OTHER_HOST)
    assert not eligible_listing_url(_DETAIL)
    assert not eligible_listing_url(_INTERNAL)
    assert not eligible_listing_url("https://jobs.jobvite.com/prosperglobal/job/oao3AfwV/apply")
    assert not eligible_listing_url("https://jobs.jobvite.com/earthjustice/job/olz8Afwm")


def test_host_group_budget_matches_shared_feed_hosts():
    assert HOST_GROUP_LIMITS["jobvite"] == (12, 60.0)
    assert JobviteReader(_crawler()).budget_group == "jobvite"


def test_the_saved_prosper_page_gives_its_thirty_jobs():
    page = JobviteListingReader().read_page(_html("prosperglobal-job.html"), _PROSPER)
    assert page.is_board and page.link_count == 30 and not page.skipped
    assert page.stated_total is None and not page.has_next
    assert page.account == "prosperglobal"
    got = [
        (job["title"], job.get("location_raw"), job["apply_url"]) for job in page.jobs
    ]
    assert got == list(_PROSPER_ROWS)
    assert sum(1 for job in page.jobs if "location_raw" not in job) == 6



def test_the_saved_earthjustice_page_gives_its_fourteen_jobs():
    page = JobviteListingReader().read_page(_html("earthjustice-jobs.html"), _EARTH_JOBS)
    assert page.is_board and page.link_count == 14 and not page.skipped
    assert page.stated_total is None and not page.has_next
    assert page.account == "earthjustice"
    got = [
        (job["title"], job.get("location_raw"), job["apply_url"]) for job in page.jobs
    ]
    assert got == list(_EARTH_ROWS)
    assert sum(1 for job in page.jobs if "location_raw" not in job) == 7


def test_earthjustice_table_layout_walk_is_complete_and_never_fetches():
    calls = []

    async def spy(_url):
        calls.append(_url)
        return 200, "", ""

    jobs, report = asyncio.run(
        _crawler()._jobvite_listing_jobs(
            _html("earthjustice-jobs.html"), _EARTH_JOBS, fetch=spy
        )
    )
    assert calls == []
    assert len(jobs) == 14
    assert report == {
        "pages": 1,
        "expected": 14,
        "complete": True,
        "stop": "all jobs read",
    }


def test_walk_on_verbatim_capture_is_complete_and_never_fetches():
    calls = []

    async def spy(_url):
        calls.append(_url)
        return 200, "", ""

    jobs, report = asyncio.run(
        _crawler()._jobvite_listing_jobs(
            _html("prosperglobal-job.html"), _PROSPER, fetch=spy
        )
    )
    assert calls == []
    assert len(jobs) == 30
    assert report == {
        "pages": 1,
        "expected": 30,
        "complete": True,
        "stop": "all jobs read",
    }


def test_admission_takes_cards_with_location_and_rejects_meta_only_rows():
    # Six Prosper cards show only "N Locations" meta chrome (no place text); admission
    # rejects those from the listing alone as no_qualifying_structured_evidence. Job-page
    # enrich may still fill them within crawl caps — not invented here.
    jobs, _report = asyncio.run(
        _crawler()._jobvite_listing_jobs(_html("prosperglobal-job.html"), _PROSPER)
    )
    admitted, rejected = admit_batch([dict(job) for job in jobs], "html")
    assert len(admitted) == 24
    assert len(rejected) == 6
    assert all(reason == "no_qualifying_structured_evidence" for _job, reason in rejected)
    assert all(job.get("location_raw") for job in admitted)


def test_the_reader_sets_only_candidate_fields_and_uses_reader_card():
    jobs, _report = asyncio.run(
        _crawler()._jobvite_listing_jobs(_html("prosperglobal-job.html"), _PROSPER)
    )
    for job in jobs:
        assert set(job) <= CANDIDATE_FIELDS
        assert job["record_class"] == "reader_card"
        assert "employment_type" not in job and "deadline" not in job
        assert "description" not in job and "is_remote" not in job
        assert "@" not in job.get("title", "") and "mailto:" not in str(job)


def test_listing_step_names_the_jobvite_reader():
    crawler = _crawler()
    result = asyncio.run(
        read_listing(
            html_readers(crawler),
            Response(200, _html("prosperglobal-job.html")),
            {"careers_url": _PROSPER},
        )
    )
    assert result is not None
    assert result.reader == "jobvite"
    assert result.complete is True and len(result.jobs) == 30


# ---------------------------------------------------------------------------------------------
# Host bounds, fall-through, and completeness.
# ---------------------------------------------------------------------------------------------


def test_board_copied_onto_mercycorps_or_other_host_falls_through():
    html = _html("prosperglobal-job.html")
    assert "Prosper Global" in html
    assert asyncio.run(_crawler()._jobvite_listing_jobs(html, _MERCY)) == ([], None)
    assert asyncio.run(_crawler()._jobvite_listing_jobs(html, _HEIFER)) == ([], None)
    assert asyncio.run(_crawler()._jobvite_listing_jobs(html, _OTHER_HOST)) == ([], None)


def test_script_only_jv_job_list_mention_falls_through():
    html = """
    <html><body>
    <script>document.querySelector('.jv-job-list')</script>
    <p>Prosper Global careers</p>
    </body></html>
    """
    assert asyncio.run(_crawler()._jobvite_listing_jobs(html, _PROSPER)) == ([], None)


def test_empty_job_list_falls_through():
    html = '<html><body><div class="jv-job-list"><ul></ul></div></body></html>'
    assert asyncio.run(_crawler()._jobvite_listing_jobs(html, _PROSPER)) == ([], None)


def test_off_account_job_link_is_not_claimed():
    html = _card_html(account="heifer")
    # Source URL is prosperglobal, but links are heifer — no same-account vacancy.
    assert asyncio.run(_crawler()._jobvite_listing_jobs(html, _PROSPER)) == ([], None)


def test_apply_suffix_is_stripped_from_canonical_url():
    html = """
    <html><body><div class="jv-job-list">
      <a href="/prosperglobal/job/oao3AfwV/apply" class="flex-row">
        <div class="jv-job-list-name">Example Role</div>
        <div class="jv-job-list-location">Nairobi, Kenya</div>
      </a>
    </div></body></html>
    """
    page = JobviteListingReader().read_page(html, _PROSPER)
    assert page.jobs[0]["apply_url"] == "https://jobs.jobvite.com/prosperglobal/job/oao3AfwV"


def test_meta_location_count_is_left_unset():
    html = """
    <html><body><div class="jv-job-list">
      <a href="/prosperglobal/job/oao3AfwV" class="flex-row">
        <div class="jv-job-list-name">Example Role</div>
        <div class="jv-job-list-location"><div class="jv-meta">2 Locations</div></div>
      </a>
    </div></body></html>
    """
    page = JobviteListingReader().read_page(html, _PROSPER)
    assert "location_raw" not in page.jobs[0]


def test_stated_total_above_on_page_jobs_is_incomplete_and_does_not_fetch():
    html = _card_html(stated="Showing 1-1 of 40 jobs")
    calls = []

    async def spy(_url):
        calls.append(_url)
        return 200, "", ""

    jobs, report = asyncio.run(_crawler()._jobvite_listing_jobs(html, _PROSPER, fetch=spy))
    assert calls == []
    assert len(jobs) == 1
    assert report["complete"] is False and report["expected"] == 1
    assert "paging not followed" in report["stop"]
    assert "40" in report["stop"]


def test_next_search_page_control_is_incomplete_and_does_not_fetch():
    html = _card_html(next_href="/prosperglobal/search?p=1")
    calls = []

    async def spy(_url):
        calls.append(_url)
        return 200, "", ""

    jobs, report = asyncio.run(_crawler()._jobvite_listing_jobs(html, _PROSPER, fetch=spy))
    assert calls == []
    assert len(jobs) == 1 and report["complete"] is False
    assert "next-page control not followed" in report["stop"]


def test_single_page_without_stated_total_stays_complete():
    html = _card_html()
    jobs, report = asyncio.run(_crawler()._jobvite_listing_jobs(html, _PROSPER))
    assert len(jobs) == 1
    assert report == {
        "pages": 1,
        "expected": 1,
        "complete": True,
        "stop": "all jobs read",
    }


def test_skipped_title_makes_the_report_incomplete_with_expected_link_count():
    html = _card_html().replace(
        '<div class="jv-job-list-name">Example Role</div>',
        '<div class="jv-job-list-name"></div>',
    )
    jobs, report = asyncio.run(_crawler()._jobvite_listing_jobs(html, _PROSPER))
    assert jobs == []
    assert report["complete"] is False and report["expected"] == 1
    assert "read 0 of 1 jobs" in report["stop"]


def test_titleless_board_falls_through_on_read_listing_because_no_rows():
    html = _card_html().replace(
        '<div class="jv-job-list-name">Example Role</div>',
        '<div class="jv-job-list-name"></div>',
    )
    crawler = _crawler()
    result = asyncio.run(
        read_listing(
            html_readers(crawler),
            Response(200, html),
            {"careers_url": _PROSPER},
        )
    )
    assert result is not None and result.reader == "general"


def test_jobvite_marks_are_weaker_than_claim_and_ignore_bare_word():
    reader = JobviteReader(_crawler())
    assert reader.marks('<div class="jv-job-list"></div>')
    assert reader.marks('<div class="jv-job-list-name"></div>')
    assert reader.marks('<a href="https://jobs.jobvite.com/x">x</a>')
    assert not reader.marks("<html>mentions jobvite in prose only</html>")
    assert not reader.marks("<html>no marks</html>")


def test_html_readers_order_includes_jobvite_after_icims_before_general():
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
