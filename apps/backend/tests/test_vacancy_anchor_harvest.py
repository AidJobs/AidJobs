"""Vacancy-anchor harvest after general HTML extraction (own-site volume unlock PR B)."""
import asyncio
from collections import Counter
from pathlib import Path

from contracts.admission import _vacancy_shape, admit_batch
from contracts.persist import observation_link
from contracts.reader import Response
from crawler_v2.readers import GeneralReader
from crawler_v2.simple_crawler import SimpleCrawler

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "general_reader"


def _html(name: str) -> str:
    return (_FIXTURES / name).read_text(encoding="utf-8")


def _general(html: str, url: str):
    crawler = SimpleCrawler("postgresql://example")
    return asyncio.run(GeneralReader(crawler).read(Response(200, html), {"careers_url": url}))


def test_brc_excerpt_harvest_raises_vacancy_shaped_rows_to_twelve():
    url = "https://careers.redcross.org.uk/vacancies/vacancy-search-results.aspx"
    result = _general(_html("brc-results-excerpt.html"), url)
    jobs = list(result.jobs or [])
    shaped = [job for job in jobs if _vacancy_shape(str(job.get("apply_url") or ""))]
    keys = {observation_link(job.get("apply_url")) for job in shaped}
    assert len(keys) == 12
    assert not any(
        "vacancy-search-results" in str(job.get("apply_url") or "")
        or "vacancy-search-handler" in str(job.get("apply_url") or "")
        for job in jobs
    )
    # Listing fields on the five cards admit; harvested extras are thin until job pages.
    admitted, rejected = admit_batch([dict(job) for job in jobs], "html")
    assert len(admitted) == 5
    assert Counter(reason for _job, reason in rejected)["thin_vacancy"] == 7


def test_avsi_excerpt_harvest_recovers_employer_codes_as_thin_vacancy():
    url = "https://jobs.avsi.org/en/jobs"
    result = _general(_html("avsi-jobs-excerpt.html"), url)
    jobs = list(result.jobs or [])
    shaped = [job for job in jobs if _vacancy_shape(str(job.get("apply_url") or ""))]
    assert len(shaped) >= 5
    admitted, rejected = admit_batch([dict(job) for job in shaped], "html")
    assert admitted == []
    assert all(reason == "thin_vacancy" for _job, reason in rejected)
    assert not _vacancy_shape("https://jobs.avsi.org/en/jobs")


def test_single_missed_vacancy_anchor_is_not_harvested():
    html = """
    <html><body>
      <div class="job-result"><a href="/jobs/only-one-extra-role-here">Only One</a>
        <div>Location: Nairobi</div></div>
      <a href="/jobs/second-missed-role-alone">Missed Alone</a>
    </body></html>
    """
    # One extracted + one missed => harvest requires ≥2 missed; leave the single miss out.
    crawler = SimpleCrawler("postgresql://example")
    core = crawler._extract_jobs_from_html_core(html, "https://example.org/jobs")
    assert len(core) >= 1
    harvested = crawler._vacancy_anchor_harvest(html, "https://example.org/jobs", core)
    missed = [
        job
        for job in harvested
        if observation_link(job.get("apply_url"))
        not in {observation_link(row.get("apply_url")) for row in core}
    ]
    assert missed == []


def test_harvest_skips_pagination_and_off_host():
    html = """
    <html><body>
      <a href="/jobs/alpha-role-one-nairobi">Alpha Role One</a>
      <a href="/jobs/beta-role-two-nairobi">Beta Role Two</a>
      <a href="/jobs/page/2">Next</a>
      <a href="https://other.example/jobs/gamma-role-three-nairobi">Other Host</a>
    </body></html>
    """
    crawler = SimpleCrawler("postgresql://example")
    jobs = crawler._vacancy_anchor_harvest(html, "https://example.org/careers", [])
    urls = [job["apply_url"] for job in jobs]
    assert len(urls) == 2
    assert all("/page/" not in url for url in urls)
    assert all("other.example" not in url for url in urls)
