"""Taleo Business Edition listing reader. No network."""
from __future__ import annotations

import asyncio
from pathlib import Path

from contracts.outbound import HOST_GROUP_LIMITS
from contracts.reader import Request, Response
from crawler_v2 import ats_feeds
from crawler_v2.readers import TaleoListingReader, api_readers, read_listing

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "taleo"
_VITAL = "https://phg.tbe.taleo.net/phg01/ats/careers/v2/searchResults?org=VITASTRA&cws=37"
_CARE = "https://phg.tbe.taleo.net/phg02/ats/careers/v2/searchResults?org=CAREUSA&cws=52"
_CRC = "https://tre.tbe.taleo.net/tre01/ats/careers/v2/searchResults?org=CRCS&cws=76"
_DT = "https://lde.tbe.taleo.net/lde01/ats/careers/v2/searchResults?org=URSAUS&cws=39"


def _body(name: str) -> str:
    return (_FIXTURES / name).read_text(encoding="utf-8")


def _read(body: str, url: str):
    reader = TaleoListingReader()
    return asyncio.run(reader.read(Response(200, body), {"careers_url": url}))


def test_taleo_recognition_rewrites_job_search_and_rejects_other_hosts():
    assert ats_feeds.taleo_listing_url(_VITAL) == _VITAL
    assert (
        ats_feeds.taleo_listing_url(
            "https://phg.tbe.taleo.net/phg02/ats/careers/v2/jobSearch?org=CAREUSA&cws=52"
        )
        == _CARE
    )
    assert (
        ats_feeds.taleo_listing_url(
            "https://phg.tbe.taleo.net/phg01/ats/careers/v2/searchResults?org=VITASTRA"
        )
        is None
    )
    assert (
        ats_feeds.taleo_listing_url(
            "https://phg.tbe.taleo.net/phg01/ats/careers/v2/searchResults?cws=37"
        )
        is None
    )
    assert (
        ats_feeds.taleo_listing_url(
            "https://staticphg.tbe.taleo.net/phg01/ats/careers/v2/searchResults"
            "?org=VITASTRA&cws=37"
        )
        is None
    )
    assert (
        ats_feeds.taleo_listing_url(
            "https://adb.taleo.net/careersection/1/jobsearch.ftl?org=ADB&cws=1"
        )
        is None
    )
    reader = TaleoListingReader()
    assert reader.first_request({"careers_url": _VITAL}) == Request(_VITAL)
    assert reader.budget_group == "taleo"
    assert reader.source_types == frozenset({"api", "json"})
    assert reader.record_class == "api"
    assert HOST_GROUP_LIMITS["taleo"] == (12, 60.0)
    names = [item.name for item in api_readers()]
    assert (
        names.index("breezy-feed")
        < names.index("taleo-listing")
        < names.index("oracle-listing")
        < names.index("cornerstone-listing")
        < names.index("workday")
    )


def test_vital_strategies_page_one_keeps_locations_and_stays_incomplete():
    result = _read(_body("vital-strategies-page1.html"), _VITAL)
    assert result.reader == "taleo-listing"
    assert len(result.jobs) == 10
    first = result.jobs[0]
    assert first["title"] == "Deputy Director, Content & Digital Marketing"
    assert first["location_raw"] == "United States, New York, NY"
    assert first["reference"] == "970"
    assert first["record_class"] == "api"
    assert first["apply_url"].endswith("rid=970")
    assert "employment_type" not in first
    assert result.complete is False
    assert result.stop == "pager not followed"
    assert result.expected == 20


def test_care_uses_work_location_and_omits_general_application():
    jobs, report = ats_feeds.jobs_from_taleo(_body("care-cards.html"), _CARE)
    titles = [job["title"] for job in jobs]
    assert "GENERAL APPLICATION" not in titles
    chief = next(job for job in jobs if job["title"].startswith("Chief of Party"))
    assert chief["location_raw"] == "Guatemala - Guatemala City"
    coordinator = next(job for job in jobs if job["title"].startswith("COORDINATOR"))
    assert coordinator["location_raw"] == "US - Atlanta, GA"
    assert "United States" not in coordinator["location_raw"]
    gulf = next(job for job in jobs if job["title"] == "EXECUTIVE DIRECTOR, GULF")
    assert gulf["location_raw"] == "US - Atlanta, GA"
    assert gulf["is_remote"] is True
    assert report["complete"] is True


def test_canadian_red_cross_uses_lieu_and_unescapes_montreal():
    jobs, report = ats_feeds.jobs_from_taleo(_body("canadian-red-cross-cards.html"), _CRC)
    assert jobs[0]["location_raw"] == "CAN - QC - Montréal"
    assert jobs[1]["location_raw"] == "CAN-BC-YT"
    assert report["complete"] is True


def test_dt_global_uses_work_location_not_job_code():
    jobs, _report = ats_feeds.jobs_from_taleo(_body("dt-global-cards.html"), _DT)
    assert jobs[0]["location_raw"] == "Solomon Islands"
    assert jobs[0]["location_raw"] != "5273"


def test_missing_location_labels_leave_location_unset():
    html = _body("vital-strategies-page1.html").replace(
        ">Location</option>", ">Division</option>", 1
    )
    jobs, _report = ats_feeds.jobs_from_taleo(html, _VITAL)
    assert jobs
    assert all("location_raw" not in job for job in jobs)


def test_stated_total_above_page_one_is_incomplete_without_next_link():
    html = _body("care-cards.html").replace(
        "</body>",
        '<h3 aria-label="Positions Matched">Positions Matched</h3>'
        '<span class="oracletaleocwsv2-panel-number">16</span></body>',
    )
    _jobs, report = ats_feeds.jobs_from_taleo(html, _CARE)
    assert report["complete"] is False
    assert report["stop"] == "stated total exceeds page 1"
    assert report["expected"] == 16


def test_stated_total_below_page_one_is_incomplete():
    html = _body("care-cards.html").replace(
        "</body>",
        '<h3 aria-label="Positions Matched">Positions Matched</h3>'
        '<span class="oracletaleocwsv2-panel-number">3</span></body>',
    )
    _jobs, report = ats_feeds.jobs_from_taleo(html, _CARE)
    assert report["complete"] is False
    assert report["stop"] == "stated total differs from page 1"
    assert report["expected"] == 3


def test_job_search_form_is_incomplete():
    html = (
        '<html><body class="oracletaleocwsv2">'
        '<form id="TBE_theForm" action="jobSearch"></form></body></html>'
    )
    jobs, report = ats_feeds.jobs_from_taleo(html, _CARE)
    assert jobs == []
    assert report["complete"] is False
    assert report["stop"] == "search form"


def test_job_search_form_whose_action_names_search_results_is_incomplete():
    html = (
        '<html><body class="oracletaleocwsv2">'
        '<form id="TBE_theForm" action="/phg02/ats/careers/v2/searchResults'
        '?org=CAREUSA&amp;cws=52">'
        '<input type="hidden" name="WebPage" value="JSRCH_V2"></form>'
        "</body></html>"
    )
    jobs, report = ats_feeds.jobs_from_taleo(html, _CARE)
    assert jobs == []
    assert report["complete"] is False
    assert report["stop"] == "search form"


def test_empty_search_results_without_a_form_is_a_complete_catalogue():
    html = '<html><body class="oracletaleocwsv2"><p>No positions</p></body></html>'
    jobs, report = ats_feeds.jobs_from_taleo(html, _CARE)
    assert jobs == []
    assert report["complete"] is True
    assert report["stop"] == "empty catalogue"


def test_page_without_next_link_and_matching_total_is_complete():
    html = (
        _body("care-cards.html")
        .replace(
            "</body>",
            '<h3 aria-label="Positions Matched">Positions Matched</h3>'
            '<span class="oracletaleocwsv2-panel-number">10</span></body>',
        )
    )
    jobs, report = ats_feeds.jobs_from_taleo(html, _CARE)
    assert len(jobs) == 9
    assert report["complete"] is True
    assert report["expected"] == 10


def test_relative_job_link_stays_on_the_listing_host():
    html = _body("dt-global-cards.html").replace(
        "https://lde.tbe.taleo.net/lde01/ats/careers/v2/viewRequisition?org=URSAUS&cws=39&rid=5273",
        "/lde01/ats/careers/v2/viewRequisition?org=URSAUS&amp;cws=39&amp;rid=5273",
        1,
    )
    jobs, _report = ats_feeds.jobs_from_taleo(html, _DT)
    assert jobs[0]["apply_url"].startswith("https://lde.tbe.taleo.net/")
    assert "rid=5273" in jobs[0]["apply_url"]


def test_off_host_job_link_is_dropped_and_listing_is_incomplete():
    html = _body("dt-global-cards.html").replace(
        "https://lde.tbe.taleo.net/lde01/ats/careers/v2/viewRequisition?org=URSAUS&cws=39&rid=5273",
        "https://example.org/lde01/ats/careers/v2/viewRequisition?org=URSAUS&cws=39&rid=5273",
        1,
    )
    jobs, report = ats_feeds.jobs_from_taleo(html, _DT)
    assert all(job["reference"] != "5273" for job in jobs)
    assert report["complete"] is False


def test_resolve_feed_request_selects_taleo_for_wave_a_url():
    reader, request = __import__(
        "crawler_v2.readers", fromlist=["resolve_feed_request"]
    ).resolve_feed_request(api_readers(), {"careers_url": _VITAL})
    assert reader.name == "taleo-listing"
    assert request == Request(_VITAL)
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, _body("vital-strategies-page1.html")),
            {"careers_url": _VITAL, "source_type": "api"},
        )
    )
    assert result.reader == "taleo-listing"
