"""Workday search reader (growth plan step 6)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from contracts.outbound import HOST_GROUP_LIMITS
from contracts.reader import Request, Response
from crawler_v2.readers import WorkdayReader, api_readers, read_listing, resolve_feed_request
from crawler_v2.workday import (
    WORKDAY_PAGE_LIMIT,
    _apply_url,
    job_from_workday_item,
    jobs_from_workday_page,
    looks_like_workday,
    workday_board,
    workday_request,
)

FIXTURES = Path(__file__).parent / "fixtures" / "workday"
BOARD = "https://path.wd1.myworkdayjobs.com/External"
SEARCH = "https://path.wd1.myworkdayjobs.com/wday/cxs/path/External/jobs"


def _body(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_board_recognition_shapes():
    assert workday_board(BOARD) == ("path.wd1.myworkdayjobs.com", "path", "External")
    assert workday_board("https://msf.wd3.myworkdayjobs.com/en-US/work-with-msf-ocg-hq-lhs") == (
        "msf.wd3.myworkdayjobs.com",
        "msf",
        "work-with-msf-ocg-hq-lhs",
    )
    assert workday_board(
        "https://PATH.WD1.myworkdayjobs.com/External/"
    ) == ("path.wd1.myworkdayjobs.com", "path", "External")
    assert workday_board(SEARCH) == ("path.wd1.myworkdayjobs.com", "path", "External")
    assert workday_board("https://www.path.org/who-we-are/careers/") is None
    assert workday_board("https://path.wd1.myworkdaysite.com/recruiting/path/External") is None
    assert workday_board(
        "https://path.wd1.myworkdayjobs.com/en-US/External/job/City/Title_R1"
    ) is None
    assert workday_board(
        "https://other.wd1.myworkdayjobs.com/wday/cxs/path/External/jobs"
    ) is None
    assert workday_board("https://path.wd1.myworkdayjobs.com/External?x=1") is None


def test_first_request_is_canonical_post():
    request = workday_request(BOARD)
    assert request is not None
    assert request.method == "POST"
    assert request.url == SEARCH
    assert request.json_body == {
        "limit": WORKDAY_PAGE_LIMIT,
        "offset": 0,
        "searchText": "",
        "appliedFacets": {},
    }
    assert request.accept == "application/json"
    assert workday_request("https://www.path.org/careers/") is None


def test_api_readers_resolve_workday_before_json():
    readers = api_readers()
    names = [reader.name for reader in readers]
    assert names.index("workday") < names.index("json-api")
    chosen, request = resolve_feed_request(readers, {"careers_url": BOARD})
    assert chosen is not None and chosen.name == "workday"
    assert request is not None and request.method == "POST"
    assert HOST_GROUP_LIMITS["workday"] == (4, 120.0)
    assert WorkdayReader().budget_group == "workday"


def test_parse_sample_fixture():
    jobs, total, raw = jobs_from_workday_page(_body("sample.json"), BOARD)
    assert total == 3 and raw == 3 and jobs is not None and len(jobs) == 3
    assert jobs[0]["title"]
    assert jobs[0]["apply_url"].startswith(
        "https://path.wd1.myworkdayjobs.com/External/job/"
    )
    assert jobs[0].get("location_raw")
    assert jobs[0]["record_class"] == "api"
    assert jobs[0].get("reference")
    # Relative Workday "Posted Today" must not become a guessed calendar day.
    assert "posted_on" not in jobs[0]


def test_apply_url_includes_board_site():
    host = "wri.wd501.myworkdayjobs.com"
    assert (
        _apply_url(host, "WRI", "/job/The-Hague/Role_JR1")
        == "https://wri.wd501.myworkdayjobs.com/WRI/job/The-Hague/Role_JR1"
    )
    assert (
        _apply_url(host, "WRI", "/WRI/job/The-Hague/Role_JR1")
        == "https://wri.wd501.myworkdayjobs.com/WRI/job/The-Hague/Role_JR1"
    )
    assert (
        _apply_url(
            "nature.wd108.myworkdayjobs.com",
            "ExternalCareers",
            "/job/PALMYRA/Preserve-Manager_JR103499-1",
        )
        == (
            "https://nature.wd108.myworkdayjobs.com/ExternalCareers/job/"
            "PALMYRA/Preserve-Manager_JR103499-1"
        )
    )
    # Locale board still yields only the site segment in the Apply URL.
    jobs, _, _ = jobs_from_workday_page(
        _body("sample.json"),
        "https://path.wd1.myworkdayjobs.com/en-US/External",
    )
    assert jobs is not None
    assert jobs[0]["apply_url"].startswith(
        "https://path.wd1.myworkdayjobs.com/External/job/"
    )


@pytest.mark.asyncio
async def test_read_complete_single_page():
    result = await WorkdayReader().read(
        Response(200, _body("sample.json"), content_type="application/json"),
        {"careers_url": BOARD},
    )
    assert result is not None
    assert result.reader == "workday"
    assert len(result.jobs) == 3
    report = result.report()
    assert report["complete"] is True
    assert report["expected"] == 3
    assert report["pages"] == 1


def _posting(n: int) -> dict:
    return {
        "title": f"Role {n}",
        "externalPath": f"/job/City/Role-{n}_JR{n}",
        "locationsText": "Nairobi, Kenya",
        "postedOn": "Posted Today",
        "bulletFields": [f"JR{n}"],
    }


def _page(total: int, start: int, count: int) -> str:
    return json.dumps(
        {
            "total": total,
            "jobPostings": [_posting(start + i) for i in range(count)],
        }
    )


@pytest.mark.asyncio
async def test_read_pages_with_fetch():
    calls: list[Request] = []

    async def fetch(request: Request) -> Response:
        calls.append(request)
        assert request.method == "POST"
        assert request.json_body["offset"] == WORKDAY_PAGE_LIMIT
        return Response(200, _body("page2.json"), content_type="application/json")

    result = await WorkdayReader().read(
        Response(200, _body("page1.json"), content_type="application/json"),
        {"careers_url": BOARD},
        fetch=fetch,
    )
    assert result is not None
    assert len(result.jobs) == 3
    assert len(calls) == 1
    assert result.report()["complete"] is True
    assert result.report()["pages"] == 2


@pytest.mark.asyncio
async def test_page2_total_0_with_jobs_continues():
    """Workday CXS quirk: later pages often say total 0 while still returning rows."""

    async def fetch(request: Request) -> Response:
        assert request.json_body["offset"] == WORKDAY_PAGE_LIMIT
        return Response(200, _body("page2_total0.json"), content_type="application/json")

    result = await WorkdayReader().read(
        Response(200, _body("page1.json"), content_type="application/json"),
        {"careers_url": BOARD},
        fetch=fetch,
    )
    assert result is not None
    assert len(result.jobs) == 3
    report = result.report()
    assert report["complete"] is True
    assert report["expected"] == 3
    assert report["pages"] == 2
    assert report.get("stop") in (None, "")


@pytest.mark.asyncio
async def test_wri_sized_listing_completes_despite_later_total_0():
    """Regression for WRI Wave A: expected 23, stopped total changed … to 0 on page 2."""

    async def fetch(request: Request) -> Response:
        offset = int(request.json_body["offset"])
        assert offset == WORKDAY_PAGE_LIMIT
        return Response(200, _page(0, 20, 3), content_type="application/json")

    result = await WorkdayReader().read(
        Response(200, _page(23, 0, 20), content_type="application/json"),
        {"careers_url": BOARD},
        fetch=fetch,
    )
    assert result is not None
    assert len(result.jobs) == 23
    report = result.report()
    assert report["complete"] is True
    assert report["expected"] == 23
    assert "total changed" not in (report.get("stop") or "")


@pytest.mark.asyncio
async def test_nature_sized_listing_completes_despite_later_total_0():
    """Regression for Nature Wave A: expected 67, stopped total changed … to 0 on page 2."""
    pages_by_offset = {
        WORKDAY_PAGE_LIMIT: _page(0, 20, 20),
        WORKDAY_PAGE_LIMIT * 2: _page(0, 40, 20),
        WORKDAY_PAGE_LIMIT * 3: _page(0, 60, 7),
    }

    async def fetch(request: Request) -> Response:
        offset = int(request.json_body["offset"])
        return Response(200, pages_by_offset[offset], content_type="application/json")

    result = await WorkdayReader().read(
        Response(200, _page(67, 0, 20), content_type="application/json"),
        {"careers_url": BOARD},
        fetch=fetch,
    )
    assert result is not None
    assert len(result.jobs) == 67
    report = result.report()
    assert report["complete"] is True
    assert report["expected"] == 67
    assert report["pages"] == 4
    assert "total changed from 67 to 0" not in (report.get("stop") or "")


@pytest.mark.asyncio
async def test_positive_later_total_change_with_empty_page_stops():
    async def fetch(_request: Request) -> Response:
        return Response(
            200,
            _body("page2_empty_total_changed.json"),
            content_type="application/json",
        )

    result = await WorkdayReader().read(
        Response(200, _body("page1.json"), content_type="application/json"),
        {"careers_url": BOARD},
        fetch=fetch,
    )
    assert result is not None
    assert len(result.jobs) == 2
    report = result.report()
    assert report["complete"] is False
    assert report["stop"] == "total changed from 3 to 2"


@pytest.mark.asyncio
async def test_read_stops_on_429():
    async def fetch(_request: Request) -> Response:
        return Response(429, "", stop="HTTP 429 (Cloudflare challenge)")

    result = await WorkdayReader().read(
        Response(200, _body("page1.json"), content_type="application/json"),
        {"careers_url": BOARD},
        fetch=fetch,
    )
    assert result is not None
    assert len(result.jobs) == 2
    report = result.report()
    assert report["complete"] is False
    assert "429" in (report["stop"] or "")


@pytest.mark.asyncio
async def test_probe_style_first_page_only_incomplete():
    result = await WorkdayReader().read(
        Response(200, _body("page1.json"), content_type="application/json"),
        {"careers_url": BOARD},
        fetch=None,
    )
    assert result is not None
    assert len(result.jobs) == 2
    report = result.report()
    assert report["complete"] is False
    assert report["stop"] == "first page only"


@pytest.mark.asyncio
async def test_recognised_empty_does_not_fall_through():
    body = json.dumps({"total": 0, "jobPostings": []})
    result = await WorkdayReader().read(
        Response(200, body, content_type="application/json"),
        {"careers_url": BOARD},
    )
    assert result is not None
    assert result.jobs == []
    assert result.report()["complete"] is True


def test_apply_url_rejects_off_host_paths():
    host = "path.wd1.myworkdayjobs.com"
    site = "External"
    assert job_from_workday_item(
        {
            "title": "X",
            "externalPath": "https://evil.example/job/1",
            "locationsText": "Nairobi",
        },
        host,
        site,
    ) is None
    assert job_from_workday_item(
        {
            "title": "X",
            "externalPath": "//evil.example/job/1",
            "locationsText": "Nairobi",
        },
        host,
        site,
    ) is None
    assert _apply_url(host, "", "/job/City/Role_JR1") is None
    assert _apply_url(host, "External", "https://evil.example/job/1") is None


def test_marks_workday_json_not_generic_html():
    assert looks_like_workday(_body("sample.json"))
    assert not looks_like_workday("<html><body>careers</body></html>")


@pytest.mark.asyncio
async def test_unparsed_body_stays_on_workday_in_read_listing():
    result = await read_listing(
        api_readers(),
        Response(200, "<html>not json</html>", content_type="text/html"),
        {"careers_url": BOARD},
    )
    assert result.reader == "workday"
    assert result.jobs == []
    assert result.report()["complete"] is False


@pytest.mark.asyncio
async def test_fetch_api_response_forwards_post(monkeypatch):
    from crawler_v2.api_crawler import SimpleAPICrawler

    seen = {}

    class FakeResult:
        status_code = 200
        text = _body("sample.json")
        body = text.encode("utf-8")
        headers = {"content-type": "application/json"}

    async def fake_fetch_url(url, **kwargs):
        seen["url"] = url
        seen["method"] = kwargs.get("method")
        seen["json_body"] = kwargs.get("json_body")
        return FakeResult()

    monkeypatch.setattr("crawler_v2.api_crawler.fetch_url", fake_fetch_url)
    crawler = SimpleAPICrawler("")
    answer = await crawler.fetch_api_response(
        SEARCH,
        headers={"Accept": "application/json"},
        budget_group="workday",
        method="POST",
        json_body={
            "limit": 20,
            "offset": 0,
            "searchText": "",
            "appliedFacets": {},
        },
    )
    assert answer.status == 200 and answer.body
    assert seen["method"] == "POST"
    assert seen["url"] == SEARCH
    assert seen["json_body"]["limit"] == 20
