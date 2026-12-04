"""Construction shapes for Apply URLs (apply-link health Layer A)."""
from __future__ import annotations

import pytest

from app.data_quality import DataQualityValidator
from contracts.apply_url_shape import (
    classify_family,
    error_texts,
    has_error,
    shape_issues,
)

GOOD = [
    (
        "workday",
        "https://wri.wd501.myworkdayjobs.com/WRI/job/The-Hague/Intern_JR100590",
    ),
    (
        "workday",
        "https://nature.wd108.myworkdayjobs.com/ExternalCareers/job/City/Role_JR1",
    ),
    (
        "greenhouse",
        "https://job-boards.greenhouse.io/oneacrefund/jobs/1234567",
    ),
    (
        "workable",
        "https://apply.workable.com/wateraid/j/ABC12DEF",
    ),
    (
        "bamboohr",
        "https://eastwestcenter.bamboohr.com/careers/42",
    ),
    (
        "personio",
        "https://technopolis.jobs.personio.com/job/12345",
    ),
]

BAD = [
    (
        "workday_missing_site",
        "https://nature.wd108.myworkdayjobs.com/job/City/Role_JR1",
    ),
    (
        "workday_missing_site",
        "https://wri.wd501.myworkdayjobs.com/job/The-Hague/Intern_JR100590",
    ),
    (
        "greenhouse_board_root",
        "https://job-boards.greenhouse.io/oneacrefund",
    ),
    (
        "greenhouse_missing_job_id",
        "https://job-boards.greenhouse.io/oneacrefund/jobs",
    ),
    (
        "workable_missing_j",
        "https://apply.workable.com/wateraid/ABC12DEF",
    ),
    (
        "workable_account_root",
        "https://apply.workable.com/wateraid",
    ),
    (
        "bamboohr_careers_root",
        "https://eastwestcenter.bamboohr.com/careers",
    ),
    (
        "bamboohr_list_endpoint",
        "https://eastwestcenter.bamboohr.com/careers/list",
    ),
    (
        "personio_feed_url",
        "https://technopolis.jobs.personio.com/xml",
    ),
    (
        "personio_missing_job_id",
        "https://technopolis.jobs.personio.com/job",
    ),
]


@pytest.mark.parametrize("family,url", GOOD)
def test_good_shapes_have_no_errors(family, url):
    assert classify_family(url) == family
    assert not has_error(url)
    assert shape_issues(url) == [] or all(i.severity != "error" for i in shape_issues(url))


@pytest.mark.parametrize("code,url", BAD)
def test_bad_shapes_flag_expected_code(code, url):
    issues = shape_issues(url)
    assert any(i.code == code and i.severity == "error" for i in issues), issues


def test_workday_site_mismatch_when_careers_given():
    url = "https://nature.wd108.myworkdayjobs.com/WrongSite/job/City/Role_JR1"
    careers = "https://nature.wd108.myworkdayjobs.com/ExternalCareers"
    issues = shape_issues(url, careers_url=careers)
    assert any(i.code == "workday_site_mismatch" for i in issues)


def test_workday_matching_site_with_careers_ok():
    url = "https://nature.wd108.myworkdayjobs.com/ExternalCareers/job/City/Role_JR1"
    careers = "https://nature.wd108.myworkdayjobs.com/ExternalCareers"
    assert not has_error(url, careers_url=careers)


def test_greenhouse_absolute_on_boards_host_not_forced():
    # boards.greenhouse.io absolute_url forms are employer-provided; no invented rule.
    url = "https://boards.greenhouse.io/embed/job_app?token=123"
    assert classify_family(url) == "greenhouse"
    assert not has_error(url)


def test_unknown_host_is_other_without_errors():
    url = "https://jobs.unicef.org/en-us/job/596262/consultant"
    assert classify_family(url) == "other"
    assert shape_issues(url) == []


def test_data_quality_rejects_workday_missing_site():
    validator = DataQualityValidator("unused")
    job = {
        "title": "Programme Officer Role",
        "canonical_hash": "abcdef123456",
        "apply_url": "https://nature.wd108.myworkdayjobs.com/job/City/Role_JR1",
    }
    ok, errors = validator.validate_job(job)
    assert ok is False
    assert any("workday_missing_site" in e for e in errors)


def test_data_quality_accepts_workday_with_site():
    validator = DataQualityValidator("unused")
    job = {
        "title": "Programme Officer Role",
        "canonical_hash": "abcdef123456",
        "apply_url": (
            "https://nature.wd108.myworkdayjobs.com/ExternalCareers/job/City/Role_JR1"
        ),
    }
    ok, errors = validator.validate_job(job)
    assert ok is True
    assert not any("Apply URL shape" in e for e in errors)


def test_error_texts_are_strings():
    texts = error_texts("https://wri.wd501.myworkdayjobs.com/job/City/Role_JR1")
    assert texts and texts[0].startswith("Apply URL shape (workday_missing_site):")
