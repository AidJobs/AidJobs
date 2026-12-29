"""Unit tests for Apply-URL live probe classification."""
import pytest

from contracts.apply_url_probe import classify_probe

NOT_FOUND_PATH = "/vacancies/vacancy-not-found.aspx"


def test_hard_404_status():
    assert classify_probe(404, "https://example.com/job/1", "") == "hard_404"


def test_workday_invalid_url_redirect():
    assert (
        classify_probe(
            200,
            "https://nature.wd108.myworkdayjobs.com/en-US/ExternalCareers?error=true&invalidUrl=true",
            "",
        )
        == "hard_404"
    )


def test_soft_404_body():
    assert (
        classify_probe(200, "https://example.com/job/1", "This job has been filled.")
        == "soft_404"
    )


def test_ok_200():
    assert classify_probe(200, "https://example.com/job/1", "Apply now for this role") == "ok"


def test_waf_202_inconclusive():
    assert classify_probe(202, "https://example.com/job/1", "challenge") == "inconclusive"


def test_429_inconclusive():
    assert classify_probe(429, "https://example.com/job/1", "") == "inconclusive"


def test_403_inconclusive():
    assert classify_probe(403, "https://example.com/job/1", "") == "inconclusive"


def test_timeout_none_inconclusive():
    assert classify_probe(None, "https://example.com/job/1", "") == "inconclusive"


def test_5xx_inconclusive():
    assert classify_probe(503, "https://example.com/job/1", "") == "inconclusive"


@pytest.mark.parametrize("body", ["", "This job has been filled."])
def test_employer_410_is_hard_404(body):
    assert classify_probe(410, "https://example.com/job/1", body) == "hard_404"


@pytest.mark.parametrize("status", [400, 401, 409, 411, 451])
def test_other_4xx_stay_inconclusive(status):
    assert classify_probe(status, "https://example.com/job/1", "") == "inconclusive"


@pytest.mark.parametrize(
    "final_url",
    [
        f"https://jobs.example.org{NOT_FOUND_PATH}",
        f"https://jobs.example.org{NOT_FOUND_PATH}?id=13597",
        f"https://jobs.example.org{NOT_FOUND_PATH}#top",
        f"http://jobs.example.org:8080{NOT_FOUND_PATH}",
        "https://jobs.example.org/Vacancies/Vacancy-Not-Found.ASPX",
    ],
    ids=["plain", "with-query", "with-fragment", "with-port", "mixed-case"],
)
def test_vacancy_not_found_path_is_hard_404(final_url):
    assert classify_probe(200, final_url, "Vacancies") == "hard_404"


@pytest.mark.parametrize(
    ("status", "body"),
    [(200, "This job has been filled."), (403, ""), (503, "")],
    ids=["soft-404-body", "403", "503"],
)
def test_vacancy_not_found_path_wins_like_the_other_url_markers(status, body):
    assert classify_probe(status, f"https://jobs.example.org{NOT_FOUND_PATH}", body) == "hard_404"


@pytest.mark.parametrize(
    "final_url",
    [
        f"https://jobs.example.org/job/1?next={NOT_FOUND_PATH}",
        f"https://jobs.example.org?{NOT_FOUND_PATH}",
        f"https://jobs.example.org/job/1#{NOT_FOUND_PATH}",
        f"https://jobs.example.org#{NOT_FOUND_PATH}",
        "https://vacancy-not-found.aspx/vacancies",
        "https://vacancies/vacancy-not-found.aspx",
        f"https://jobs.example.org/en{NOT_FOUND_PATH}",
        f"https://jobs.example.org{NOT_FOUND_PATH}/",
        f"https://jobs.example.org{NOT_FOUND_PATH}/job/1",
        f"https://jobs.example.org{NOT_FOUND_PATH}x",
        f"https://jobs.example.org{NOT_FOUND_PATH};v=1",
        "https://jobs.example.org/vacancies/vacancy-not-found",
        "https://[broken/vacancies/vacancy-not-found.aspx",
        "",
    ],
    ids=[
        "query", "query-only", "fragment", "fragment-only", "host", "split-over-host",
        "prefixed", "trailing-slash", "longer", "suffix", "path-params", "shorter",
        "unparseable", "empty",
    ],
)
def test_vacancy_not_found_matches_only_the_exact_path(final_url):
    assert classify_probe(200, final_url, "Vacancies") == "ok"