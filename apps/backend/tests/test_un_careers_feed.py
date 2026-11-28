"""UN careers site job feed (growth plan step 6, W-41 part 1).

The items below are synthetic: they use the saved feed's markup and labels (read on 12 November
2026), but the titles, IDs, offices and places are invented, so no UN job text is copied here.
"""

import asyncio

import pytest

from contracts.admission import admit_batch
from contracts.reader import CANDIDATE_FIELDS, UNSAVED_FIELDS, Response
from crawler.plugins.un_careers_feed import is_un_careers_feed, un_feed_jobs
from crawler_v2.readers import UnCareersFeedReader, read_listing, rss_readers

FEED_URL = "https://careers.un.org/jobfeed"
POSTED = "10/22/2026 00:00:00 AM (New York time)"


def _item(title, job_id, station, deadline=None, posted=POSTED):
    link = f"https://careers.un.org/jobSearchDescription/{job_id}?language=en"
    deadline_line = f"Deadline : {deadline} <br>\n" if deadline else ""
    return (
        "<item>"
        f"<title><![CDATA[{title}]]></title>"
        f"<link>{link}</link>"
        f"<guid>{link}</guid>"
        "<description><![CDATA[\n"
        "Level : P-3 <br>\n"
        f"Job ID : {job_id} <br>\n"
        "Job Network :  <br>\n"
        "Job Family : Environmental Affairs <br>\n"
        "Department/Office : Test Office <br>\n"
        f"Duty Station : {station} <br>\n"
        "Staffing Exercise : undefined <br>\n"
        f"Posted Date : {posted} <br>\n"
        f"{deadline_line}"
        "]]></description>"
        "</item>"
    )


def _feed(*items):
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n<rss version="2.0"><channel>'
        "<title>United Nations Job Openings</title>"
        "<link>https://careers.un.org</link>"
        "<description>United Nations Job Openings</description>"
        + "".join(items)
        + "</channel></rss>"
    )


def _read(body, url=FEED_URL):
    return asyncio.run(read_listing(rss_readers(), Response(200, body), {"careers_url": url}))


def _job(body):
    jobs = un_feed_jobs(body, FEED_URL)
    assert len(jobs) == 1
    return jobs[0]


def test_deadline_is_read_month_first_not_day_first():
    # 11/12/2026 is 12 November in the feed (New York time, month first).
    job = _job(_feed(_item("Policy Officer", "900001", "GENEVA", "11/12/2026 23:59:59 PM")))
    assert job["deadline"] == "2026-11-12"
    assert job["deadline"] != "2026-12-11"


def test_deadline_on_the_first_of_a_month():
    job = _job(_feed(_item("Clerk", "900002", "NAIROBI", "12/01/2026 23:59:59 PM")))
    assert job["deadline"] == "2026-12-01"


def test_posted_date_is_read_month_first():
    body = _feed(_item("Clerk", "900003", "NAIROBI", "12/01/2026", posted="10/02/2026 00:00:00"))
    job = _job(body)
    assert job["posted_on"] == "2026-10-02"


def test_duty_station_keeps_its_hyphens():
    job = _job(_feed(_item("Driver", "900004", "PORT-AU-PRINCE", "12/01/2026")))
    assert job["location_raw"] == "PORT-AU-PRINCE"


def test_duty_station_with_spaces_is_kept_whole():
    job = _job(_feed(_item("Driver", "900005", "NEW YORK", "12/01/2026")))
    assert job["location_raw"] == "NEW YORK"


def test_item_without_a_deadline_is_rejected_by_admission():
    job = _job(_feed(_item("Clerk", "900006", "GENEVA")))
    assert "deadline" not in job
    admitted, rejected = admit_batch([job], "rss")
    assert admitted == []
    assert rejected and rejected[0][1]


@pytest.mark.parametrize("day", ["13/13/2026", "02/30/2026", "00/10/2026"])
def test_a_date_that_names_no_real_day_is_left_out(day):
    job = _job(_feed(_item("Clerk", "900007", "GENEVA", day)))
    assert "deadline" not in job


@pytest.mark.parametrize(
    "url",
    [
        "https://careers.un.org/jobfeed",
        "https://careers.un.org/jobfeed/",
        "https://careers.un.org:443/jobfeed",
        "https://CAREERS.un.org/jobfeed",
    ],
)
def test_the_feed_address_is_recognised(url):
    assert is_un_careers_feed(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "",
        "ftp://careers.un.org/jobfeed",
        "http://careers.un.org/jobfeed",
        "https://careers.un.org:8443/jobfeed",
        "https://careers.un.org:notaport/jobfeed",
        "http://evil.example/jobfeed",
        "https://careers.un.org/jobSearch",
        "https://careers.un.org/jobfeedx",
        "https://careers.un.org.evil.example/jobfeed",
        "https://careers.un.org/jobfeed/../other",
    ],
)
def test_other_addresses_are_not_the_feed(url):
    assert is_un_careers_feed(url) is False


def test_rss_path_puts_the_un_reader_before_the_generic_one():
    assert [reader.name for reader in rss_readers()] == ["un-careers-feed", "rss-feed"]


def test_reader_reads_the_feed_and_reports_incomplete():
    body = _feed(
        _item("Policy Officer", "900001", "GENEVA", "11/12/2026 23:59:59 PM"),
        _item("Driver", "900004", "PORT-AU-PRINCE", "12/01/2026 23:59:59 PM"),
    )
    result = _read(body)
    assert result.reader == "un-careers-feed"
    assert len(result.jobs) == 2
    assert result.complete is False
    assert result.expected == 2
    assert result.report()["stop"] == "UN careers feed has no catalogue total"


def test_every_job_has_only_contract_fields():
    body = _feed(_item("Policy Officer", "900001", "GENEVA", "11/12/2026 23:59:59 PM"))
    jobs = _read(body).jobs
    assert jobs
    for job in jobs:
        assert set(job) <= (CANDIDATE_FIELDS | UNSAVED_FIELDS | {"record_class"})


def test_admitted_items_keep_their_deadlines():
    body = _feed(
        _item("Policy Officer", "900001", "GENEVA", "11/12/2026 23:59:59 PM"),
        _item("Driver", "900004", "PORT-AU-PRINCE", "12/01/2026 23:59:59 PM"),
        _item("Clerk", "900006", "GENEVA"),
    )
    admitted, rejected = admit_batch(_read(body).jobs, "rss")
    assert sorted(job["deadline"] for job in admitted) == ["2026-11-12", "2026-12-01"]
    assert len(rejected) == 1


def test_an_html_page_at_the_feed_address_stays_on_the_un_reader():
    result = _read("<html><body>UN Careers</body></html>")
    assert result.reader == "un-careers-feed"
    assert result.jobs == []
    assert result.complete is False


def test_a_refused_feed_stays_on_the_un_reader_and_reads_nothing():
    result = asyncio.run(
        read_listing(
            rss_readers(), Response(503, "", stop="HTTP 503"), {"careers_url": FEED_URL}
        )
    )
    assert result.reader == "un-careers-feed"
    assert result.jobs == []
    assert result.complete is not True


def test_an_empty_feed_is_an_incomplete_empty_listing():
    result = _read(_feed())
    assert result.reader == "un-careers-feed"
    assert result.jobs == []
    assert result.complete is False


def test_the_un_reader_declares_its_first_request_only_for_the_feed():
    assert UnCareersFeedReader().first_request({"careers_url": FEED_URL}) is not None
    other = {"careers_url": "https://example.org/jobs.rss"}
    assert UnCareersFeedReader().first_request(other) is None


def test_other_feeds_with_the_same_body_fall_through_to_the_generic_reader():
    body = _feed(_item("Policy Officer", "900001", "GENEVA", "11/12/2026 23:59:59 PM"))
    result = _read(body, url="https://example.org/jobs.rss")
    assert result.reader == "rss-feed"


def test_marks_recognise_the_feed_body_only():
    body = _feed(_item("Policy Officer", "900001", "GENEVA", "11/12/2026 23:59:59 PM"))
    assert UnCareersFeedReader().marks(body) is True
    assert UnCareersFeedReader().marks("<html>nothing here</html>") is False
    assert UnCareersFeedReader().marks("") is False
