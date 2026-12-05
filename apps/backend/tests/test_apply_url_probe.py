"""Unit tests for Apply-URL live probe classification."""
from contracts.apply_url_probe import classify_probe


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