"""Canonical job URL helpers (UX-24); parity with frontend jobPath.ts."""
from app.job_url import absolute_job_url, job_path, public_site_url, slugify_job_title

ID = "59622800-1234-5678-9abc-def012345678"


def test_slugify_matches_frontend_cases():
    assert slugify_job_title("WASH / M&E Lead (Kenya)") == "wash-m-e-lead-kenya"
    assert slugify_job_title("!!!") == "job"


def test_job_path_and_absolute_url(monkeypatch):
    assert job_path("Child Protection Officer", ID) == (
        f"/jobs/child-protection-officer-{ID}"
    )
    monkeypatch.delenv("AIDJOBS_PUBLIC_SITE_URL", raising=False)
    assert public_site_url() == "https://www.aidjobs.co"
    assert absolute_job_url("Child Protection Officer", ID) == (
        f"https://www.aidjobs.co/jobs/child-protection-officer-{ID}"
    )
    monkeypatch.setenv("AIDJOBS_PUBLIC_SITE_URL", "https://www.aidjobs.co/")
    assert absolute_job_url("X", ID).startswith("https://www.aidjobs.co/jobs/")
