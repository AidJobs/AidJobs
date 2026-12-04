"""The BambooHR careers list reader (growth step 6, Wave A allowlist).

Verbatim fixtures are the cool-down capture of 4 December 2026 under AidJobsBot.
Synthetic cases cover allowlist bounds, completeness, marks, and fall-through.
No network and no database.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from contracts.admission import admit_batch
from contracts.outbound import HOST_GROUP_LIMITS
from contracts.reader import CANDIDATE_FIELDS, UNSAVED_FIELDS, Request, Response
from crawler.plugins.bamboohr import (
    ELIGIBLE_TENANTS,
    careers_list_url,
    eligible_careers_url,
    jobs_from_bamboohr,
    looks_like_bamboohr,
    tenant_from_url,
)
from crawler_v2.readers import (
    BambooHRFeedReader,
    JsonApiReader,
    WorkdayReader,
    api_readers,
    read_listing,
    resolve_feed_request,
)

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "bamboohr"
_EWC = "https://eastwestcenter.bamboohr.com/careers"
_CIVIC = "https://civilians.bamboohr.com/careers"
_ICCT = "https://icct.bamboohr.com/careers"
_CLEAR = "https://clear.bamboohr.com/careers"
_WWW = "https://www.bamboohr.com/careers"
_ROOT = "https://eastwestcenter.bamboohr.com/"
_LOGIN = "https://eastwestcenter.bamboohr.com/login.php"
_DETAIL = "https://eastwestcenter.bamboohr.com/careers/169"
_LIST_PATH = "https://eastwestcenter.bamboohr.com/careers/list"


def _body(name: str) -> str:
    return (_FIXTURES / f"{name}-careers-list.json").read_text(encoding="utf-8")


def _data(name: str) -> dict:
    return json.loads(_body(name))


# --- constants / registration -------------------------------------------------


def test_eligible_tenants_are_wave_a_only():
    assert ELIGIBLE_TENANTS == frozenset({"eastwestcenter", "civilians", "icct"})


def test_no_bamboohr_host_group_budget_in_first_pr():
    assert "bamboohr" not in HOST_GROUP_LIMITS
    assert BambooHRFeedReader().budget_group is None


def test_api_readers_puts_bamboohr_after_workday_before_json():
    names = [reader.name for reader in api_readers()]
    assert names.index("workday") < names.index("bamboohr-feed")
    assert names.index("bamboohr-feed") < names.index("json-api")
    types = [type(r) for r in api_readers()]
    assert types.index(WorkdayReader) < types.index(BambooHRFeedReader)
    assert types.index(BambooHRFeedReader) < types.index(JsonApiReader)


# --- eligibility / first_request ---------------------------------------------


def test_eligible_careers_url_allowlist_and_path():
    assert eligible_careers_url(_EWC)
    assert eligible_careers_url(_CIVIC)
    assert eligible_careers_url(_ICCT)
    assert eligible_careers_url(_EWC + "/")
    assert not eligible_careers_url(_CLEAR)
    assert not eligible_careers_url(_WWW)
    assert not eligible_careers_url(_ROOT)
    assert not eligible_careers_url(_LOGIN)
    assert not eligible_careers_url(_DETAIL)
    assert not eligible_careers_url(_LIST_PATH)
    assert not eligible_careers_url("https://jobs.example.org/careers")


def test_tenant_from_url_rejects_marketing_www():
    assert tenant_from_url(_EWC) == "eastwestcenter"
    assert tenant_from_url(_WWW) is None
    assert tenant_from_url("https://bamboohr.com/careers") is None


def test_first_request_maps_careers_to_list_json():
    reader = BambooHRFeedReader()
    req = reader.first_request({"careers_url": _EWC})
    assert req == Request(
        "https://eastwestcenter.bamboohr.com/careers/list",
        accept="application/json",
    )
    assert careers_list_url("eastwestcenter") == req.url
    assert reader.first_request({"careers_url": _CLEAR}) is None
    assert reader.first_request({"careers_url": _DETAIL}) is None


def test_resolve_feed_request_picks_bamboohr():
    reader, req = resolve_feed_request(api_readers(), {"careers_url": _CIVIC})
    assert reader is not None and reader.name == "bamboohr-feed"
    assert req is not None
    assert req.url == "https://civilians.bamboohr.com/careers/list"
    assert req.accept == "application/json"


# --- verbatim fixtures -------------------------------------------------------


def test_eastwestcenter_fixture_parses_complete():
    data = _data("eastwestcenter")
    assert looks_like_bamboohr(data)
    jobs, report = jobs_from_bamboohr(data, "eastwestcenter")
    assert len(jobs) == 10
    assert data["meta"]["totalCount"] == 10
    assert report == {
        "pages": 1,
        "expected": 10,
        "complete": True,
        "stop": "all jobs read",
    }
    assert jobs[0]["title"] == (
        "Guest Service Agent Shift Leader (multiple openings, immediate hire)"
    )
    assert jobs[0]["apply_url"] == "https://eastwestcenter.bamboohr.com/careers/169"
    assert jobs[0]["reference"] == "169"
    assert jobs[0]["location_raw"] == "Honolulu, Hawaii"
    assert "Full-Time" in (jobs[0].get("employment_type") or "")
    assert "is_remote" not in jobs[0]
    # Trailing space on Programs Coordinator is trimmed.
    titles = [job["title"] for job in jobs]
    assert "Programs Coordinator" in titles


def test_civilians_and_icct_fixtures_match_total_count():
    civic_jobs, civic_report = jobs_from_bamboohr(_data("civilians"), "civilians")
    assert len(civic_jobs) == 12
    assert civic_report["complete"] is True
    assert civic_report["expected"] == 12
    # RFP status is not an employment label.
    rfp = next(j for j in civic_jobs if j["reference"] == "372")
    assert "employment_type" not in rfp

    icct_jobs, icct_report = jobs_from_bamboohr(_data("icct"), "icct")
    assert len(icct_jobs) == 5
    assert icct_report["complete"] is True
    assert icct_report["expected"] == 5
    assert icct_jobs[0]["employment_type"] == "Intern"


def test_reader_matches_eastwestcenter_fixture_via_api_readers():
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, _body("eastwestcenter")),
            {"careers_url": _EWC},
        )
    )
    assert result.reader == "bamboohr-feed"
    assert result.complete is True
    assert result.expected == 10
    assert result.stop == "all jobs read"
    assert len(result.jobs) == 10
    for job in result.jobs:
        assert set(job) <= (CANDIDATE_FIELDS | UNSAVED_FIELDS | {"record_class"})


def test_bamboohr_jobs_admit_as_api():
    jobs, _report = jobs_from_bamboohr(_data("icct"), "icct")
    admitted, rejected = admit_batch(jobs, "api")
    assert len(admitted) == 5
    assert rejected == []


# --- completeness / empty / refuse -------------------------------------------


def test_empty_result_claims_complete_zero():
    body = json.dumps({"meta": {"totalCount": 0}, "result": []})
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, body),
            {"careers_url": _EWC},
        )
    )
    assert result.reader == "bamboohr-feed"
    assert result.jobs == []
    assert result.complete is True
    assert result.expected == 0
    assert result.stop == "all jobs read"


def test_total_count_mismatch_is_incomplete():
    data = {
        "meta": {"totalCount": 3},
        "result": [
            {
                "id": "1",
                "jobOpeningName": "Only one",
                "location": {"city": "Berlin", "state": "Germany"},
                "atsLocation": {},
                "isRemote": None,
                "employmentStatusLabel": "Full-Time",
            }
        ],
    }
    jobs, report = jobs_from_bamboohr(data, "icct")
    assert len(jobs) == 1
    assert report["complete"] is False
    assert report["expected"] == 3
    assert "kept 1 of 3" in (report["stop"] or "")


def test_more_candidates_than_stated_is_incomplete():
    data = {
        "meta": {"totalCount": 1},
        "result": [
            {
                "id": "1",
                "jobOpeningName": "One",
                "location": {},
                "atsLocation": {},
                "employmentStatusLabel": "Full-Time",
            },
            {
                "id": "2",
                "jobOpeningName": "Two",
                "location": {},
                "atsLocation": {},
                "employmentStatusLabel": "Full-Time",
            },
        ],
    }
    jobs, report = jobs_from_bamboohr(data, "civilians")
    assert len(jobs) == 2
    assert report["complete"] is False
    assert report["expected"] == 1
    assert report["stop"] == "more candidates than stated"


def test_skipped_row_is_incomplete():
    data = {
        "meta": {"totalCount": 2},
        "result": [
            {
                "id": "1",
                "jobOpeningName": "Kept",
                "location": {},
                "atsLocation": {},
            },
            {
                "id": "",
                "jobOpeningName": "Missing id",
                "location": {},
                "atsLocation": {},
            },
        ],
    }
    jobs, report = jobs_from_bamboohr(data, "civilians")
    assert len(jobs) == 1
    assert report["complete"] is False


def test_marketing_html_does_not_claim():
    html = "<html><title>BambooHR</title><body>HR software</body></html>"
    source = {"careers_url": _EWC}
    assert asyncio.run(BambooHRFeedReader().read(Response(200, html), source)) is None
    # Fall-through reaches JsonApiReader, which refuses a non-JSON body.
    with pytest.raises(ValueError, match="not JSON"):
        asyncio.run(
            read_listing(
                api_readers(),
                Response(200, html, content_type="text/html"),
                source,
            )
        )


def test_non_envelope_json_does_not_claim_bamboohr():
    body = json.dumps({"jobs": [{"title": "x", "url": "https://example.org/j/1"}]})
    result = asyncio.run(
        BambooHRFeedReader().read(
            Response(200, body),
            {"careers_url": _EWC},
        )
    )
    assert result is None


def test_null_is_remote_never_sets_modality():
    data = {
        "meta": {"totalCount": 1},
        "result": [
            {
                "id": "9",
                "jobOpeningName": "Remote-looking title",
                "location": {"city": "Remote"},
                "atsLocation": {},
                "isRemote": None,
                "locationType": "2",
                "employmentStatusLabel": "Full-Time",
            }
        ],
    }
    jobs, _report = jobs_from_bamboohr(data, "icct")
    assert len(jobs) == 1
    assert "is_remote" not in jobs[0]


# --- marks (canary, weaker than claim) ---------------------------------------


def test_marks_weaker_than_claim():
    reader = BambooHRFeedReader()
    assert reader.marks(_body("eastwestcenter"))
    assert reader.marks('{"meta":{"totalCount":0},"result":[]}')
    assert reader.marks('{"jobOpeningName":"x"}')
    assert reader.marks("see https://eastwestcenter.bamboohr.com/careers for openings")
    assert not reader.marks("<html>mentions bamboohr only</html>")
    assert not reader.marks("")
    assert not reader.marks("<html>no marks</html>")
