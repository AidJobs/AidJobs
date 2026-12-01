"""UX-24 public job lifecycle and payload."""
from datetime import date, datetime, timedelta, timezone

from app.public_job import (
    CLOSED_GRACE_DAYS,
    closed_at,
    is_open_job,
    public_job_lifecycle,
    public_job_payload,
)


def test_open_active_job_without_deadline():
    job = {"status": "active", "deleted_at": None, "deadline": None}
    assert is_open_job(job, today=date(2026, 12, 2)) is True
    assert public_job_lifecycle(job, now=datetime(2026, 12, 2, tzinfo=timezone.utc)) == "open"


def test_passed_deadline_is_not_open():
    job = {
        "status": "active",
        "deleted_at": None,
        "deadline": "2026-11-20",
        "expired_at": None,
    }
    assert is_open_job(job, today=date(2026, 12, 2)) is False
    assert public_job_lifecycle(job, now=datetime(2026, 12, 2, tzinfo=timezone.utc)) == "closed"


def test_expired_within_grace_is_closed():
    now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    job = {
        "status": "expired",
        "deleted_at": None,
        "deadline": None,
        "expired_at": (now - timedelta(days=10)).isoformat(),
    }
    assert public_job_lifecycle(job, now=now) == "closed"


def test_expired_after_grace_is_gone():
    now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    job = {
        "status": "expired",
        "deleted_at": None,
        "deadline": None,
        "expired_at": (now - timedelta(days=CLOSED_GRACE_DAYS + 1)).isoformat(),
    }
    assert public_job_lifecycle(job, now=now) == "gone"


def test_expired_without_dates_is_gone():
    job = {"status": "expired", "deleted_at": None, "deadline": None, "expired_at": None}
    assert public_job_lifecycle(job) == "gone"


def test_closed_at_prefers_expired_at():
    job = {
        "expired_at": "2026-11-20T09:00:00+00:00",
        "deadline": "2026-11-01",
    }
    assert closed_at(job) == datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)


def test_payload_whitelists_public_fields():
    job = {
        "id": "abc",
        "title": "Officer",
        "org_name": "UNICEF",
        "raw_metadata": {"secret": 1},
        "mission_tags": ["x"],
        "facts": {"contract": "Fixed term"},
        "description": "Hello",
    }
    out = public_job_payload(job)
    assert out["title"] == "Officer"
    assert out["facts"]["contract"] == "Fixed term"
    assert "raw_metadata" not in out
    assert "mission_tags" not in out
