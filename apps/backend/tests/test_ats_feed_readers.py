"""W-38: Workable, Greenhouse, Teamtailor, Lever, Personio, Ashby and JazzHR public feed readers."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from contracts.admission import admit_batch
from contracts.outbound import (
    HOST_GROUP_BUDGET_REQUESTS,
    HOST_GROUP_BUDGET_WINDOW_SECONDS,
    HOST_GROUP_LIMITS,
    crawl_budget,
    host_group,
)
from contracts.reader import CANDIDATE_FIELDS, UNSAVED_FIELDS, Request, Response
from crawler_v2 import ats_feeds
from crawler_v2.job_pages import link_key, saved_job
from crawler_v2.readers import (
    GREENHOUSE_DETAIL_CAP,
    AshbyFeedReader,
    BambooHRFeedReader,
    BreezyFeedReader,
    CornerstoneListingReader,
    GreenhouseFeedReader,
    JazzHRFeedReader,
    JsonApiReader,
    LeverFeedReader,
    OracleListingReader,
    PersonioFeedReader,
    TaleoListingReader,
    TeamtailorFeedReader,
    WorkableFeedReader,
    WorkdayReader,
    api_readers,
    read_listing,
    resolve_feed_request,
)
from crawler_v2.simulate import simulate_api

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_XML_SYSTEMS = frozenset({"teamtailor", "personio"})


def _body(system: str, name: str = "sample") -> str:
    ext = "xml" if system in _XML_SYSTEMS else "json"
    return (_FIXTURES / system / f"{name}.{ext}").read_text(encoding="utf-8")


def _record(system: str, name: str = "sample") -> dict:
    return json.loads(
        (_FIXTURES / system / f"{name}.jobs.json").read_text(encoding="utf-8")
    )


def test_api_readers_order_puts_ats_before_generic():
    names = [reader.name for reader in api_readers()]
    assert names == [
        "workable-feed",
        "greenhouse-feed",
        "teamtailor-feed",
        "lever-feed",
        "personio-feed",
        "ashby-feed",
        "jazzhr-feed",
        "breezy-feed",
        "taleo-listing",
        "oracle-listing",
        "cornerstone-listing",
        "workday",
        "bamboohr-feed",
        "json-api",
    ]
    assert [type(r) for r in api_readers()] == [
        WorkableFeedReader,
        GreenhouseFeedReader,
        TeamtailorFeedReader,
        LeverFeedReader,
        PersonioFeedReader,
        AshbyFeedReader,
        JazzHRFeedReader,
        BreezyFeedReader,
        TaleoListingReader,
        OracleListingReader,
        CornerstoneListingReader,
        WorkdayReader,
        BambooHRFeedReader,
        JsonApiReader,
    ]


def test_workable_first_request_maps_board_to_widget():
    reader = WorkableFeedReader()
    req = reader.first_request({"careers_url": "https://apply.workable.com/example-aid/"})
    assert req == Request(
        "https://apply.workable.com/api/v1/widget/accounts/example-aid?details=true",
        accept="application/json",
    )
    assert reader.first_request({"careers_url": "https://jobs.example.org/"}) is None
    assert reader.budget_group == "workable"


def test_greenhouse_first_request_maps_board_to_api():
    reader = GreenhouseFeedReader()
    req = reader.first_request(
        {"careers_url": "https://job-boards.greenhouse.io/exampleaid"}
    )
    assert req == Request(
        "https://boards-api.greenhouse.io/v1/boards/exampleaid/jobs?content=true",
        accept="application/json",
    )
    assert reader.budget_group == "greenhouse"
    assert "greenhouse" in HOST_GROUP_LIMITS


def test_resolve_feed_request_picks_workable():
    reader, req = resolve_feed_request(
        api_readers(), {"careers_url": "https://apply.workable.com/cimmyt-1/"}
    )
    assert reader.name == "workable-feed"
    assert "widget/accounts/cimmyt-1" in req.url


def test_workable_reader_matches_fixture_and_groups_locations():
    record = _record("workable")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, _body("workable")),
            {"careers_url": record["url"]},
        )
    )
    assert result.reader == "workable-feed"
    assert result.report() == record["report"]
    assert result.jobs == record["jobs"]
    for job in result.jobs:
        assert set(job) <= (CANDIDATE_FIELDS | UNSAVED_FIELDS | {"record_class"})


def test_workable_jobs_admit_with_location():
    jobs = [dict(job) for job in _record("workable")["jobs"]]
    admitted, rejected = admit_batch(jobs, "api")
    assert len(admitted) == 2
    assert rejected == []


def test_greenhouse_reader_matches_fixture_without_detail_fetch():
    record = _record("greenhouse")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, _body("greenhouse")),
            {"careers_url": record["url"]},
            fetch=None,
        )
    )
    assert result.reader == "greenhouse-feed"
    assert result.report() == record["report"]
    assert result.jobs == record["jobs"]
    # Listing omitted first_published on job 4002; without fetch it stays unset.
    assert "posted_on" not in result.jobs[1]


def test_greenhouse_detail_cap_fills_first_published_only():
    record = _record("greenhouse")
    detail = (_FIXTURES / "greenhouse" / "job_4002.json").read_text(encoding="utf-8")
    calls: list[str] = []

    async def fetch(request: Request) -> Response:
        calls.append(request.url)
        assert "/jobs/4002" in request.url
        return Response(200, detail, content_type="application/json")

    result = asyncio.run(
        GreenhouseFeedReader().read(
            Response(200, _body("greenhouse")),
            {"careers_url": record["url"]},
            fetch=fetch,
        )
    )
    assert len(calls) == 1
    assert result.jobs[1]["posted_on"] == "2026-11-05"
    # Never invent from updated_at on the list row.
    assert result.jobs[0]["posted_on"] == "2026-11-01"


def test_greenhouse_detail_stops_after_refusal():
    record = _record("greenhouse")
    # Two jobs missing posted_on.
    data = json.loads(_body("greenhouse"))
    for item in data["jobs"]:
        item.pop("first_published", None)
    calls: list[str] = []

    async def fetch(request: Request) -> Response:
        calls.append(request.url)
        return Response(429, "", stop="HTTP 429")

    result = asyncio.run(
        GreenhouseFeedReader().read(
            Response(200, json.dumps(data)),
            {"careers_url": record["url"]},
            fetch=fetch,
        )
    )
    assert len(calls) == 1
    assert all(not job.get("posted_on") for job in result.jobs)


def test_greenhouse_detail_stops_on_akamai_challenge_at_200():
    record = _record("greenhouse")
    data = json.loads(_body("greenhouse"))
    for item in data["jobs"]:
        item.pop("first_published", None)
    calls: list[str] = []

    async def fetch(request: Request) -> Response:
        calls.append(request.url)
        return Response(200, "", stop="HTTP 200 (Akamai)")

    result = asyncio.run(
        GreenhouseFeedReader().read(
            Response(200, json.dumps(data)),
            {"careers_url": record["url"]},
            fetch=fetch,
        )
    )
    assert len(calls) == 1
    assert all(not job.get("posted_on") for job in result.jobs)


def test_greenhouse_detail_continues_after_404():
    record = _record("greenhouse")
    data = json.loads(_body("greenhouse"))
    for item in data["jobs"]:
        item.pop("first_published", None)
    detail = (_FIXTURES / "greenhouse" / "job_4002.json").read_text(encoding="utf-8")
    calls: list[str] = []

    async def fetch(request: Request) -> Response:
        calls.append(request.url)
        if "4001" in request.url:
            return Response(404, "", stop="HTTP 404")
        return Response(200, detail, content_type="application/json")

    result = asyncio.run(
        GreenhouseFeedReader().read(
            Response(200, json.dumps(data)),
            {"careers_url": record["url"]},
            fetch=fetch,
        )
    )
    assert len(calls) == 2
    assert "posted_on" not in result.jobs[0]
    assert result.jobs[1]["posted_on"] == "2026-11-05"


def test_greenhouse_detail_cap_limits_fetches():
    record = _record("greenhouse")
    jobs = []
    for index in range(15):
        jobs.append(
            {
                "id": 5000 + index,
                "title": f"Role {index}",
                "location": {"name": "Remote"},
                "absolute_url": (
                    f"https://job-boards.greenhouse.io/exampleaid/jobs/{5000 + index}"
                ),
                "content": "Text",
            }
        )
    data = {"jobs": jobs, "meta": {"total": 15}}
    calls: list[str] = []

    async def fetch(request: Request) -> Response:
        calls.append(request.url)
        job_id = request.url.rstrip("/").rsplit("/", 1)[-1]
        return Response(
            200,
            json.dumps(
                {
                    "id": int(job_id),
                    "title": "Role",
                    "first_published": "2026-11-01T00:00:00Z",
                    "absolute_url": request.url,
                }
            ),
        )

    result = asyncio.run(
        GreenhouseFeedReader().read(
            Response(200, json.dumps(data)),
            {"careers_url": record["url"]},
            fetch=fetch,
        )
    )
    assert len(calls) == GREENHOUSE_DETAIL_CAP
    filled = sum(1 for job in result.jobs if job.get("posted_on"))
    assert filled == GREENHOUSE_DETAIL_CAP


def _greenhouse_read_with_saved(saved):
    """C-4: the 4002 row omits first_published; return the single-job GETs made."""
    record = _record("greenhouse")
    detail = (_FIXTURES / "greenhouse" / "job_4002.json").read_text(encoding="utf-8")
    calls: list[str] = []

    async def fetch(request: Request) -> Response:
        calls.append(request.url)
        return Response(200, detail, content_type="application/json")

    result = asyncio.run(
        GreenhouseFeedReader().read(
            Response(200, _body("greenhouse")),
            {"careers_url": record["url"], "saved_jobs": saved},
            fetch=fetch,
        )
    )
    return result, calls


def _greenhouse_saved(job_index: int, **fields):
    url = _record("greenhouse")["jobs"][job_index]["apply_url"]
    return {link_key(url): [saved_job(f"stored-{job_index}", None, hidden=False, **fields)]}


def test_greenhouse_skips_the_detail_of_a_job_saved_with_a_posting_date():
    result, calls = _greenhouse_read_with_saved(
        _greenhouse_saved(1, title="Role", has_posted_on=True)
    )
    assert calls == []
    # The stored posting day stays: the row carries none, so the save does not compare it.
    assert "posted_on" not in result.jobs[1]
    assert result.jobs[1]["description"] == _record("greenhouse")["jobs"][1]["description"]


def test_greenhouse_reads_the_detail_of_a_job_saved_without_a_posting_date():
    result, calls = _greenhouse_read_with_saved(
        _greenhouse_saved(1, title="Role", has_posted_on=False)
    )
    assert len(calls) == 1 and "/jobs/4002" in calls[0]
    assert result.jobs[1]["posted_on"] == "2026-11-05"


@pytest.mark.parametrize("saved", [None, {}])
def test_greenhouse_reads_the_detail_of_a_new_job(saved):
    result, calls = _greenhouse_read_with_saved(saved)
    assert len(calls) == 1 and "/jobs/4002" in calls[0]
    assert result.jobs[1]["posted_on"] == "2026-11-05"


def test_greenhouse_reads_the_detail_when_only_another_job_is_saved_with_a_date():
    _result, calls = _greenhouse_read_with_saved(
        _greenhouse_saved(0, title="Role", has_posted_on=True)
    )
    assert len(calls) == 1 and "/jobs/4002" in calls[0]


def test_greenhouse_reads_the_detail_when_the_dated_saved_job_is_hidden():
    url = _record("greenhouse")["jobs"][1]["apply_url"]
    saved = {link_key(url): [saved_job("h", None, hidden=True, title="Role", has_posted_on=True)]}
    _result, calls = _greenhouse_read_with_saved(saved)
    assert len(calls) == 1


def test_greenhouse_detail_cap_constant():
    assert GREENHOUSE_DETAIL_CAP == 10
    assert HOST_GROUP_BUDGET_REQUESTS == 12
    assert HOST_GROUP_BUDGET_WINDOW_SECONDS == 60.0
    assert HOST_GROUP_LIMITS["workable"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["greenhouse"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["teamtailor"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["lever"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["personio"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["ashby"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["jazzhr"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["breezy"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["taleo"] == (12, 60.0)
    assert HOST_GROUP_LIMITS["workday"] == (4, 120.0)


def test_greenhouse_jobs_admit_with_location():
    jobs = [dict(job) for job in _record("greenhouse")["jobs"]]
    admitted, rejected = admit_batch(jobs, "api")
    assert len(admitted) == 2
    assert rejected == []


def test_simulate_api_names_workable_reader():
    record = _record("workable")
    result = asyncio.run(simulate_api(_body("workable"), record["url"]))
    assert result["ok"] is True
    assert result["reader"] == "workable-feed"
    assert result["admitted"] == 2


def test_generic_json_still_used_when_address_is_not_ats():
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, (_FIXTURES / "json_api" / "sample.json").read_text()),
            {"careers_url": "https://boards.example.org/jobs.json"},
        )
    )
    assert result.reader == "json-api"


def test_ats_url_helpers():
    assert ats_feeds.workable_account("https://apply.workable.com/iita/") == "iita"
    assert (
        ats_feeds.greenhouse_token("https://job-boards.greenhouse.io/givedirectly")
        == "givedirectly"
    )
    assert ats_feeds.workable_account("https://boards.example.org/") is None
    assert ats_feeds.teamtailor_account("https://example-aid.teamtailor.com/jobs") == (
        "example-aid"
    )
    assert ats_feeds.teamtailor_account("https://www.teamtailor.com/") is None
    assert ats_feeds.teamtailor_account("https://careers.bixal.com/jobs") is None
    assert ats_feeds.teamtailor_request_url(
        "https://example-aid.teamtailor.com/jobs"
    ) == "https://example-aid.teamtailor.com/jobs.rss"
    assert ats_feeds.teamtailor_request_url(
        "https://example-aid.teamtailor.com/jobs.rss?per_page=100"
    ) == "https://example-aid.teamtailor.com/jobs.rss"
    assert ats_feeds.teamtailor_request_url(
        "http://example-aid.teamtailor.com/en/jobs.rss"
    ) == "https://example-aid.teamtailor.com/jobs.rss"
    assert ats_feeds.teamtailor_account("https://app.teamtailor.com/") is None
    assert ats_feeds.teamtailor_account("https://api.teamtailor.com/") is None
    assert ats_feeds.teamtailor_account("https://career.teamtailor.com/") is None
    assert ats_feeds.lever_site("https://jobs.lever.co/wr") == ("wr", "api.lever.co")
    assert ats_feeds.lever_site("https://jobs.eu.lever.co/acme") == (
        "acme",
        "api.eu.lever.co",
    )
    assert ats_feeds.lever_site("https://jobs.lever.co/sgff.org") == (
        "sgff.org",
        "api.lever.co",
    )
    assert ats_feeds.lever_site(
        "https://jobs.lever.co/sgff.org/eca3f279-3d34-40b1-9645-8c73f455a87c"
    ) == ("sgff.org", "api.lever.co")
    assert ats_feeds.lever_site("https://jobs.lever.co/cascade-climate") == (
        "cascade-climate",
        "api.lever.co",
    )
    assert ats_feeds.lever_site("https://api.lever.co/v0/postings/wr") is None
    assert ats_feeds.personio_account(
        "https://technopolis-group.jobs.personio.com/"
    ) == ("technopolis-group", "com")
    assert ats_feeds.personio_feed_url("technopolis-group", "com") == (
        "https://technopolis-group.jobs.personio.com/xml"
    )
    assert "language=" not in ats_feeds.personio_feed_url("acme", "de")


def test_teamtailor_first_request_and_reader():
    reader = TeamtailorFeedReader()
    req = reader.first_request(
        {"careers_url": "https://example-aid.teamtailor.com/jobs"}
    )
    assert req == Request(
        "https://example-aid.teamtailor.com/jobs.rss",
        accept="application/rss+xml",
    )
    assert reader.budget_group == "teamtailor"
    record = _record("teamtailor")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, _body("teamtailor")),
            {"careers_url": record["url"]},
        )
    )
    assert result.reader == "teamtailor-feed"
    assert result.report() == record["report"]
    assert result.jobs == record["jobs"]
    admitted, rejected = admit_batch([dict(job) for job in result.jobs], "api")
    assert len(admitted) == 2
    assert rejected == []


def test_teamtailor_slug_link_without_location_is_rejected():
    job = {
        "title": "Senior Advisor",
        "apply_url": "https://example-aid.teamtailor.com/jobs/4600123-senior-advisor",
        "record_class": "api",
    }
    admitted, rejected = admit_batch([job], "api")
    assert admitted == []
    assert rejected[0][1] == "no_qualifying_structured_evidence"


def test_lever_first_request_and_reader():
    reader = LeverFeedReader()
    req = reader.first_request({"careers_url": "https://jobs.lever.co/example-aid"})
    assert req == Request(
        "https://api.lever.co/v0/postings/example-aid?mode=json",
        accept="application/json",
    )
    dotted = reader.first_request({"careers_url": "https://jobs.lever.co/sgff.org"})
    assert dotted == Request(
        "https://api.lever.co/v0/postings/sgff.org?mode=json",
        accept="application/json",
    )
    eu = reader.first_request({"careers_url": "https://jobs.eu.lever.co/example-aid"})
    assert eu.url.startswith("https://api.eu.lever.co/")
    record = _record("lever")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, _body("lever")),
            {"careers_url": record["url"]},
        )
    )
    assert result.reader == "lever-feed"
    assert result.report() == record["report"]
    assert result.jobs == record["jobs"]
    admitted, rejected = admit_batch([dict(job) for job in result.jobs], "api")
    assert len(admitted) == 2
    assert rejected == []


def test_lever_uuid_family_admits_without_location_when_repeated():
    jobs = [
        {
            "title": "A",
            "apply_url": "https://jobs.lever.co/example-aid/aaaaaaaa-bbbb-cccc-dddd-111111111111",
            "record_class": "api",
        },
        {
            "title": "B",
            "apply_url": "https://jobs.lever.co/example-aid/bbbbbbbb-cccc-dddd-eeee-222222222222",
            "record_class": "api",
        },
    ]
    admitted, rejected = admit_batch(jobs, "api")
    assert len(admitted) == 2
    assert rejected == []


def test_lever_single_job_without_location_is_rejected():
    job = {
        "title": "A",
        "apply_url": "https://jobs.lever.co/example-aid/aaaaaaaa-bbbb-cccc-dddd-111111111111",
        "record_class": "api",
    }
    admitted, rejected = admit_batch([job], "api")
    assert admitted == []
    assert rejected[0][1] == "no_qualifying_structured_evidence"


def test_personio_first_request_and_reader():
    reader = PersonioFeedReader()
    req = reader.first_request(
        {"careers_url": "https://example-aid.jobs.personio.com/"}
    )
    assert req == Request(
        "https://example-aid.jobs.personio.com/xml",
        accept="application/xml",
    )
    assert "language=" not in req.url
    record = _record("personio")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, _body("personio")),
            {"careers_url": record["url"]},
        )
    )
    assert result.reader == "personio-feed"
    assert result.report() == record["report"]
    assert result.jobs == record["jobs"]
    admitted, rejected = admit_batch([dict(job) for job in result.jobs], "api")
    assert len(admitted) == 2
    assert rejected == []


def test_ashby_board_recognition_and_spaced_name():
    assert ats_feeds.ashby_board("https://jobs.ashbyhq.com/The%20Agency%20Fund") == (
        "The%20Agency%20Fund"
    )
    assert ats_feeds.ashby_board("https://jobs.ashbyhq.com/The Agency Fund") == (
        "The%20Agency%20Fund"
    )
    assert ats_feeds.ashby_board("https://jobs.ashbyhq.com/api") is None
    assert ats_feeds.ashby_board("https://api.ashbyhq.com/posting-api/job-board/x") is None
    reader = AshbyFeedReader()
    req = reader.first_request(
        {"careers_url": "https://jobs.ashbyhq.com/The%20Agency%20Fund"}
    )
    assert req == Request("https://jobs.ashbyhq.com/The%20Agency%20Fund")
    assert "api.ashbyhq.com" not in req.url
    assert reader.budget_group == "ashby"
    assert HOST_GROUP_LIMITS["ashby"] == (
        HOST_GROUP_BUDGET_REQUESTS,
        HOST_GROUP_BUDGET_WINDOW_SECONDS,
    )


def test_ashby_reader_matches_agency_fund_fixture():
    record = _record("ashby", "agency-fund")
    body = (_FIXTURES / "ashby" / "agency-fund-board.html").read_text(encoding="utf-8")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, body),
            {"careers_url": record["url"]},
        )
    )
    assert result.reader == "ashby-feed"
    assert result.report() == record["report"]
    assert result.jobs == record["jobs"]
    assert len(result.jobs) == 6
    assert result.report()["complete"] is True
    for job in result.jobs:
        assert set(job) <= (CANDIDATE_FIELDS | UNSAVED_FIELDS | {"record_class"})
        assert "/application" not in job["apply_url"]
        assert job["apply_url"].startswith("https://jobs.ashbyhq.com/The%20Agency%20Fund/")
    admitted, rejected = admit_batch([dict(job) for job in result.jobs], "api")
    assert len(admitted) == 6
    assert rejected == []
    reader, req = resolve_feed_request(api_readers(), {"careers_url": record["url"]})
    assert reader.name == "ashby-feed"
    assert req.url == record["url"]


def test_jazzhr_board_recognition_and_budget():
    assert ats_feeds.jazzhr_tenant(
        "https://lastmilehealth.applytojob.com/apply"
    ) == "lastmilehealth"
    assert ats_feeds.jazzhr_tenant(
        "https://lastmilehealth.applytojob.com/apply/"
    ) == "lastmilehealth"
    assert ats_feeds.jazzhr_tenant(
        "https://lastmilehealth.applytojob.com/apply/AcPZuAA22X/Clinician-Consultant-Ethiopia"
    ) is None
    assert ats_feeds.jazzhr_tenant("https://www.applytojob.com/apply") is None
    assert ats_feeds.jazzhr_tenant("https://applytojob.com/apply") is None
    assert ats_feeds.jazzhr_tenant("https://lastmilehealth.example.org/apply") is None
    reader = JazzHRFeedReader()
    req = reader.first_request(
        {"careers_url": "https://lastmilehealth.applytojob.com/apply/"}
    )
    assert req == Request("https://lastmilehealth.applytojob.com/apply")
    assert reader.budget_group == "jazzhr"
    assert HOST_GROUP_LIMITS["jazzhr"] == (
        HOST_GROUP_BUDGET_REQUESTS,
        HOST_GROUP_BUDGET_WINDOW_SECONDS,
    )


def test_jazzhr_reader_matches_lastmile_fixture():
    record = _record("jazzhr", "lastmile")
    body = (_FIXTURES / "jazzhr" / "lastmile-apply.html").read_text(encoding="utf-8")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, body),
            {"careers_url": record["url"]},
        )
    )
    assert result.reader == "jazzhr-feed"
    assert result.report() == record["report"]
    assert result.jobs == record["jobs"]
    assert len(result.jobs) == 11
    assert result.report()["complete"] is True
    for job in result.jobs:
        assert set(job) <= (CANDIDATE_FIELDS | UNSAVED_FIELDS | {"record_class"})
        assert job["apply_url"].startswith(
            "https://lastmilehealth.applytojob.com/apply/"
        )
        assert job["reference"]
        assert "location_raw" in job
    admitted, rejected = admit_batch([dict(job) for job in result.jobs], "api")
    assert len(admitted) == 11
    assert rejected == []
    reader, req = resolve_feed_request(api_readers(), {"careers_url": record["url"]})
    assert reader.name == "jazzhr-feed"
    assert req.url == record["url"]


def _breezy_body(name: str) -> str:
    return (_FIXTURES / "breezy" / name).read_text(encoding="utf-8")


def test_breezy_board_recognition_and_budget():
    assert ats_feeds.breezy_tenant("https://map-international.breezy.hr/") == (
        "map-international"
    )
    assert ats_feeds.breezy_tenant("https://map-international.breezy.hr") == (
        "map-international"
    )
    assert ats_feeds.breezy_tenant("https://map-international.breezy.hr/json") == (
        "map-international"
    )
    assert (
        ats_feeds.breezy_tenant(
            "https://map-international.breezy.hr/p/c189cb7f1cb2-receiving-coordinator"
        )
        == "map-international"
    )
    assert ats_feeds.breezy_tenant("https://www.breezy.hr/") is None
    assert ats_feeds.breezy_tenant("https://assets-cdn.breezy.hr/") is None
    assert ats_feeds.breezy_tenant("https://map-international.example.org/") is None
    assert ats_feeds.breezy_tenant("https://breezy.hr/") is None
    reader = BreezyFeedReader()
    req = reader.first_request(
        {"careers_url": "https://map-international.breezy.hr/"}
    )
    assert req == Request(
        "https://map-international.breezy.hr/json", accept="application/json"
    )
    assert reader.budget_group == "breezy"
    assert HOST_GROUP_LIMITS["breezy"] == (
        HOST_GROUP_BUDGET_REQUESTS,
        HOST_GROUP_BUDGET_WINDOW_SECONDS,
    )
    names = [item.name for item in api_readers()]
    assert (
        names.index("jazzhr-feed")
        < names.index("breezy-feed")
        < names.index("taleo-listing")
        < names.index("oracle-listing")
        < names.index("cornerstone-listing")
        < names.index("workday")
    )


def test_breezy_reader_matches_map_international_fixture():
    body = _breezy_body("map-international.json")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, body),
            {"careers_url": "https://map-international.breezy.hr/"},
        )
    )
    assert result.reader == "breezy-feed"
    assert len(result.jobs) == 1
    assert result.report()["complete"] is True
    job = result.jobs[0]
    assert job["title"] == "Receiving Coordinator"
    assert job["apply_url"] == (
        "https://map-international.breezy.hr/p/c189cb7f1cb2-receiving-coordinator"
    )
    assert job["location_raw"] == "Brunswick, GA"
    assert job["locations"] == ["Brunswick, GA"]
    assert job["employment_type"] == "Full-Time"
    assert job["posted_on"] == "2026-12-03"
    assert job["reference"] == "c189cb7f1cb2"
    assert "is_remote" not in job
    assert "salary_range_text" not in job
    assert set(job) <= (CANDIDATE_FIELDS | UNSAVED_FIELDS | {"record_class"})
    admitted, rejected = admit_batch([dict(job)], "api")
    assert len(admitted) == 1
    assert rejected == []
    reader, req = resolve_feed_request(
        api_readers(), {"careers_url": "https://map-international.breezy.hr/"}
    )
    assert reader.name == "breezy-feed"
    assert req.url == "https://map-international.breezy.hr/json"


def test_breezy_iix_remote_hybrid_and_employment_shapes():
    body = _breezy_body("iix-shapes.json")
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, body),
            {"careers_url": "https://iix-global.breezy.hr/"},
        )
    )
    assert result.reader == "breezy-feed"
    assert len(result.jobs) == 7
    assert result.report()["complete"] is True
    by_title = {job["title"]: job for job in result.jobs}
    hybrid = by_title["Analyst, Impact Partners – Indonesia"]
    assert "is_remote" not in hybrid
    assert hybrid["location_raw"] == "Jakarta, ID"
    remote_false = by_title["SVP Programs"]
    assert remote_false["is_remote"] is True
    remote_true = by_title["Senior Vice President, Orange Movement  - India"]
    assert remote_true["is_remote"] is True
    remote_location = by_title["Director, Policy & Market Research - India"]
    assert remote_location["is_remote"] is True
    contract = next(job for job in result.jobs if job["employment_type"] == "Contract")
    assert contract["employment_type"] == "Contract"
    part_time = next(job for job in result.jobs if job["employment_type"] == "Part-Time")
    assert part_time["title"] == "Freelance Grant Writer / Researcher"
    admitted, rejected = admit_batch([dict(job) for job in result.jobs], "api")
    assert len(admitted) == 7
    assert rejected == []


def test_breezy_empty_array_is_complete():
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, "[]"),
            {"careers_url": "https://map-international.breezy.hr/"},
        )
    )
    assert result.reader == "breezy-feed"
    assert result.jobs == []
    assert result.report()["complete"] is True
    assert result.report()["expected"] == 0


def test_breezy_non_list_and_invalid_json_are_incomplete():
    for body in ('{"jobs": []}', "not-json"):
        result = asyncio.run(
            read_listing(
                api_readers(),
                Response(200, body),
                {"careers_url": "https://map-international.breezy.hr/"},
            )
        )
        assert result.reader == "breezy-feed"
        assert result.jobs == []
        assert result.report()["complete"] is False


def test_breezy_dropped_row_and_off_host_url_are_incomplete():
    dropped = json.dumps(
        [
            {
                "id": "c189cb7f1cb2",
                "friendly_id": "c189cb7f1cb2-receiving-coordinator",
                "name": "",
                "url": "https://map-international.breezy.hr/p/c189cb7f1cb2-receiving-coordinator",
            }
        ]
    )
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, dropped),
            {"careers_url": "https://map-international.breezy.hr/"},
        )
    )
    assert result.reader == "breezy-feed"
    assert result.jobs == []
    assert result.report()["complete"] is False

    off_host = json.dumps(
        [
            {
                "id": "c189cb7f1cb2",
                "friendly_id": "c189cb7f1cb2-receiving-coordinator",
                "name": "Receiving Coordinator",
                "url": "https://evil.example/p/c189cb7f1cb2-receiving-coordinator",
                "location": {"name": "Brunswick, GA"},
            }
        ]
    )
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, off_host),
            {"careers_url": "https://map-international.breezy.hr/"},
        )
    )
    assert result.jobs == []
    assert result.report()["complete"] is False


def test_jazzhr_paging_marks_incomplete():
    body = (
        '<html><ul class="list-group">'
        '<li class="list-group-item">'
        '<h3 class="list-group-item-heading">'
        '<a href="https://example.applytojob.com/apply/AbCdEfGh12/Sample-Role">'
        "Sample Role</a></h3>"
        '<ul class="list-inline list-group-item-text">'
        '<li><i class="fa fa-map-marker"></i>Remote</li></ul></li></ul>'
        '<nav class="pagination"><a rel="next" href="/apply?page=2">Next</a></nav>'
        "</html>"
    )
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, body),
            {"careers_url": "https://example.applytojob.com/apply"},
        )
    )
    assert result.reader == "jazzhr-feed"
    assert len(result.jobs) == 1
    assert result.report()["complete"] is False
    assert result.report()["stop"] == "paging not followed"


def test_personio_numeric_family_admits_two_without_office():
    jobs = [
        {
            "title": "A",
            "apply_url": "https://example-aid.jobs.personio.com/job/1001",
            "record_class": "api",
        },
        {
            "title": "B",
            "apply_url": "https://example-aid.jobs.personio.com/job/1002",
            "record_class": "api",
        },
    ]
    admitted, rejected = admit_batch(jobs, "api")
    assert len(admitted) == 2
    assert rejected == []


def test_recognised_empty_feeds_do_not_fall_through():
    empty_rss = (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>'
        "</channel></rss>"
    )
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, empty_rss),
            {"careers_url": "https://example-aid.teamtailor.com/jobs"},
        )
    )
    assert result.reader == "teamtailor-feed"
    assert result.jobs == []

    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, "[]"),
            {"careers_url": "https://jobs.lever.co/example-aid"},
        )
    )
    assert result.reader == "lever-feed"
    assert result.jobs == []

    empty_personio = '<?xml version="1.0"?><workzag-jobs></workzag-jobs>'
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, empty_personio),
            {"careers_url": "https://example-aid.jobs.personio.com/"},
        )
    )
    assert result.reader == "personio-feed"
    assert result.jobs == []

    empty_ashby = (
        "<html><script>window.__appData = "
        '{"jobBoard":{"jobPostings":[]}};</script></html>'
    )
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, empty_ashby),
            {"careers_url": "https://jobs.ashbyhq.com/example-aid"},
        )
    )
    assert result.reader == "ashby-feed"
    assert result.jobs == []

    empty_jazzhr = (
        '<html><ul class="list-group">'
        '<li class="list-group-item">No open positions.</li></ul></html>'
    )
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, empty_jazzhr),
            {"careers_url": "https://example.applytojob.com/apply"},
        )
    )
    assert result.reader == "jazzhr-feed"
    assert result.jobs == []
    assert result.report()["complete"] is True


def test_recognised_non_feed_body_stays_on_ats_reader():
    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, "<html>not a feed</html>"),
            {"careers_url": "https://example-aid.teamtailor.com/jobs"},
        )
    )
    assert result.reader == "teamtailor-feed"
    assert result.jobs == []

    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, "<html>not a feed</html>"),
            {"careers_url": "https://jobs.ashbyhq.com/example-aid"},
        )
    )
    assert result.reader == "ashby-feed"
    assert result.jobs == []

    result = asyncio.run(
        read_listing(
            api_readers(),
            Response(200, "<html>not a feed</html>"),
            {"careers_url": "https://example.applytojob.com/apply"},
        )
    )
    assert result.reader == "jazzhr-feed"
    assert result.jobs == []


def test_unrecognised_rss_body_does_not_claim_teamtailor():
    rss = (
        '<?xml version="1.0"?><rss version="2.0"><channel>'
        "<item><title>X</title><link>https://example.org/jobs/1</link></item>"
        "</channel></rss>"
    )
    source = {"careers_url": "https://boards.example.org/jobs.json"}
    assert TeamtailorFeedReader().first_request(source) is None
    assert asyncio.run(TeamtailorFeedReader().read(Response(200, rss), source)) is None
    # Fall-through reaches JsonApiReader, which refuses a non-JSON body.
    with pytest.raises(ValueError, match="not JSON"):
        asyncio.run(read_listing(api_readers(), Response(200, rss), source))


def test_lever_eu_full_feed_url():
    req = LeverFeedReader().first_request(
        {"careers_url": "https://jobs.eu.lever.co/example-aid"}
    )
    assert req == Request(
        "https://api.eu.lever.co/v0/postings/example-aid?mode=json",
        accept="application/json",
    )


def test_personio_de_feed_url():
    req = PersonioFeedReader().first_request(
        {"careers_url": "https://acme.jobs.personio.de/"}
    )
    assert req == Request(
        "https://acme.jobs.personio.de/xml",
        accept="application/xml",
    )


def test_simulate_api_names_teamtailor_reader():
    record = _record("teamtailor")
    result = asyncio.run(simulate_api(_body("teamtailor"), record["url"]))
    assert result["ok"] is True
    assert result["reader"] == "teamtailor-feed"
    assert result["admitted"] == 2


@pytest.mark.politeness
def test_host_group_budget_limits_shared_requests(monkeypatch):
    import contracts.outbound as outbound

    slept: list[float] = []
    now = {"t": 1000.0}

    def fake_monotonic():
        return now["t"]

    async def fake_sleep(seconds: float):
        slept.append(seconds)
        now["t"] += seconds

    monkeypatch.setattr(outbound.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(outbound, "_sleep", fake_sleep)
    monkeypatch.setattr(outbound, "HOST_GROUP_LIMITS", {"workable": (2, 60.0)})
    outbound._group_hits.clear()

    async def take_three():
        with crawl_budget(seconds=120):
            with host_group("workable"):
                await outbound._take_group_slot("workable", outbound.current_budget())
                await outbound._take_group_slot("workable", outbound.current_budget())
                await outbound._take_group_slot("workable", outbound.current_budget())

    asyncio.run(take_three())
    assert slept, "third request in the group should wait for the window"
    assert slept[0] > 0


def test_ats_readers_fill_blank_deadline_from_description_and_shorten_later_structured():
    from datetime import date, datetime, timezone

    from crawler_v2.ats_feeds import (
        jobs_from_greenhouse,
        jobs_from_lever,
        jobs_from_personio,
        jobs_from_teamtailor,
        jobs_from_workable,
        merge_greenhouse_detail,
    )
    from crawler_v2.simple_crawler import enrich_jobs

    # Always 167–531 days in the future on any calendar date (never expires in CI).
    y = date.today().year + 1
    posted = f"{y}-06-01"
    lever_epoch_ms = int(datetime(y, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)

    # Workable: centralized pipeline extracts Closing Date from description
    w_jobs = jobs_from_workable(
        {
            "jobs": [
                {
                    "shortcode": "ABC123",
                    "title": "Program Support Officer",
                    "published_on": posted,
                    "description": (
                        f"<p>REAP ({y + 1} to {y + 5})</p>"
                        f"<p>Closing Date: 15 June {y}</p>"
                    ),
                }
            ]
        },
        "iita",
    )
    enrich_jobs(w_jobs)
    assert w_jobs[0]["deadline"] == f"{y}-06-15"

    # Greenhouse: later structured application_deadline yields to earlier labeled prose
    gh_jobs, _ = jobs_from_greenhouse(
        {
            "jobs": [
                {
                    "id": 1,
                    "title": "Structured",
                    "absolute_url": "https://boards.greenhouse.io/org/jobs/1",
                    "first_published": posted,
                    "application_deadline": f"{y}-06-25",
                    "content": f"Closing Date: 15 June {y}",
                },
                {
                    "id": 2,
                    "title": "Prose only",
                    "absolute_url": "https://boards.greenhouse.io/org/jobs/2",
                    "first_published": posted,
                    "content": f"Apply no later than June 18, {y}.",
                },
            ]
        },
        "org",
    )
    enrich_jobs(gh_jobs)
    assert gh_jobs[0]["deadline"] == f"{y}-06-15"
    assert gh_jobs[1]["deadline"] == f"{y}-06-18"

    # merge_greenhouse_detail + centralized pipeline fills deadline from fetched content
    detail_job = {"title": "Role", "apply_url": "https://boards.greenhouse.io/org/jobs/3"}
    merge_greenhouse_detail(
        detail_job,
        {
            "first_published": posted,
            "content": f"<p>soumettre leurs candidatures jusqu'au 30 Juin {y}.</p>",
        },
    )
    enrich_jobs([detail_job])
    assert detail_job["deadline"] == f"{y}-06-30"

    # Personio German
    personio_xml = (
        "<workzag-jobs><position><id>99</id><name>Consultant</name>"
        f"<createdAt>{posted}</createdAt>"
        "<jobDescriptions><jobDescription><value>"
        f"Bewerbungsschluss ist der 16. Juni {y}."
        "</value></jobDescription></jobDescriptions>"
        "</position></workzag-jobs>"
    )
    p_jobs = jobs_from_personio(personio_xml, "technopolis")
    enrich_jobs(p_jobs)
    assert p_jobs[0]["deadline"] == f"{y}-06-16"

    # Teamtailor RSS
    tt_xml = (
        '<rss version="2.0"><channel><item>'
        "<title>Manager</title><link>https://org.teamtailor.com/jobs/1</link>"
        f"<pubDate>Mon, 01 Jun {y} 00:00:00 +0000</pubDate>"
        f"<description>Application Deadline: 20 June {y}</description>"
        "</item></channel></rss>"
    )
    tt_jobs = jobs_from_teamtailor(tt_xml)
    enrich_jobs(tt_jobs)
    assert tt_jobs[0]["deadline"] == f"{y}-06-20"

    # Lever JSON
    lever_jobs = jobs_from_lever(
        [
            {
                "id": "lev-1",
                "text": "Advisor",
                "hostedUrl": "https://jobs.lever.co/org/lev-1",
                "createdAt": lever_epoch_ms,
                "descriptionPlain": f"Closing Date: 22 June {y}",
            }
        ]
    )
    enrich_jobs(lever_jobs)
    assert lever_jobs[0]["deadline"] == f"{y}-06-22"


def test_workable_and_teamtailor_emit_published_place_for_single_location_only():
    from crawler_v2.ats_feeds import jobs_from_teamtailor, jobs_from_workable
    from crawler_v2.simple_crawler import enrich_jobs

    workable_data = {
        "name": "Example Org",
        "jobs": [
            # Single-location small town: Tier 1 keeps employer spelling "Bambey".
            {
                "shortcode": "W1",
                "title": "Agronomist",
                "locations": [
                    {"city": "Bambey", "region": "Diourbel Region", "country": "Senegal"}
                ],
            },
            # Workable puts a state in city: Tier 1 & Tier 2 both reject -> city=None.
            {
                "shortcode": "W2",
                "title": "Field Officer",
                "locations": [{"city": "Jigawa", "region": "Jigawa", "country": "Nigeria"}],
            },
            # Workable parenthetical capital -> normalized to "Abuja".
            {
                "shortcode": "W3",
                "title": "Senior Associate",
                "locations": [
                    {
                        "city": "Abuja (F.c.t.)",
                        "region": "Federal Capital Territory",
                        "country": "Nigeria",
                    }
                ],
            },
            # Multi-location via locations[] -> no published_place, city=None.
            {
                "shortcode": "W4",
                "title": "Coordinator",
                "locations": [
                    {"city": "Abuja", "region": "FCT", "country": "Nigeria"},
                    {"city": "Lagos", "region": "Lagos", "country": "Nigeria"},
                ],
            },
            # Duplicate shortcode merges a second location -> drops published_place, city=None.
            {
                "shortcode": "W5",
                "title": "Specialist",
                "locations": [{"city": "Ibadan", "region": "Oyo", "country": "Nigeria"}],
            },
            {
                "shortcode": "W5",
                "title": "Specialist",
                "locations": [{"city": "Kano", "region": "Kano", "country": "Nigeria"}],
            },
        ],
    }
    w_jobs = jobs_from_workable(workable_data, "example")
    by_ref = {j["reference"]: j for j in w_jobs}
    assert by_ref["W1"]["published_place"] == {
        "location": "Bambey, Diourbel Region, Senegal",
        "locality": "Bambey",
    }
    assert "published_place" not in by_ref["W4"]
    assert "published_place" not in by_ref["W5"]
    enrich_jobs(w_jobs)
    assert (by_ref["W1"]["country_iso"], by_ref["W1"]["city"]) == ("SN", "Bambey")
    assert (by_ref["W2"]["country_iso"], by_ref["W2"]["city"]) == ("NG", None)
    assert (by_ref["W3"]["country_iso"], by_ref["W3"]["city"]) == ("NG", "Abuja")
    assert (by_ref["W4"]["country_iso"], by_ref["W4"]["city"]) == ("NG", None)
    assert (by_ref["W5"]["country_iso"], by_ref["W5"]["city"]) == ("NG", None)

    tt_xml = (
        '<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel>'
        "<item>"
        "<title>UK Manager</title><link>https://cdp.teamtailor.com/jobs/1</link>"
        "<tt:locations><tt:location>"
        "<tt:name>United Kingdom</tt:name><tt:city>London</tt:city>"
        "<tt:country>United Kingdom</tt:country>"
        "</tt:location></tt:locations>"
        "</item>"
        "<item>"
        "<title>Multi Office</title><link>https://cdp.teamtailor.com/jobs/2</link>"
        "<tt:locations>"
        "<tt:location><tt:city>London</tt:city><tt:country>United Kingdom</tt:country>"
        "</tt:location>"
        "<tt:location><tt:city>Berlin</tt:city><tt:country>Germany</tt:country>"
        "</tt:location>"
        "</tt:locations>"
        "</item>"
        "</channel></rss>"
    )
    tt_jobs = jobs_from_teamtailor(tt_xml)
    assert tt_jobs[0]["published_place"] == {
        "location": "London, United Kingdom",
        "locality": "London",
    }
    assert "published_place" not in tt_jobs[1]
    enrich_jobs(tt_jobs)
    assert (tt_jobs[0]["country_iso"], tt_jobs[0]["city"]) == ("GB", "London")
    assert (tt_jobs[1]["country_iso"], tt_jobs[1]["city"]) == (None, None)

    # Two <location> elements sharing the same <name> where one omits <city> -> no published_place.
    tt_partial = (
        '<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><item>'
        "<title>UK Role</title><link>https://cdp.teamtailor.com/jobs/3</link>"
        "<tt:locations>"
        "<tt:location><tt:name>United Kingdom</tt:name><tt:city>London</tt:city>"
        "<tt:country>United Kingdom</tt:country></tt:location>"
        "<tt:location><tt:name>United Kingdom</tt:name>"
        "<tt:country>United Kingdom</tt:country></tt:location>"
        "</tt:locations></item></channel></rss>"
    )
    tt_partial_jobs = jobs_from_teamtailor(tt_partial)
    assert "published_place" not in tt_partial_jobs[0]
