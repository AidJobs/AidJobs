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
        "status": "expired",
        "expired_at": "2026-11-01T00:00:00+00:00",
        "facts": {"contract": "Fixed term"},
        "description": "Hello",
    }
    out = public_job_payload(job)
    assert out["title"] == "Officer"
    assert out["facts"]["contract"] == "Fixed term"
    assert "raw_metadata" not in out
    assert "mission_tags" not in out
    assert "status" not in out
    assert "expired_at" not in out


def test_payload_rewrites_legacy_contact_marker():
    from contracts.captured import CONTACT_REMOVED, CONTACT_REMOVED_LEGACY

    job = {
        "id": "abc",
        "title": "Officer",
        "org_name": "British Council",
        "description": f"Please email {CONTACT_REMOVED_LEGACY}.",
    }
    out = public_job_payload(job)
    assert out["description"] == f"Please email {CONTACT_REMOVED}."
    assert CONTACT_REMOVED_LEGACY not in out["description"]


def test_public_job_http_lifecycle(monkeypatch):
    """HTTP shape for /api/jobs/{id}/public (open / closed / gone / missing)."""
    from datetime import datetime, timedelta, timezone

    from fastapi.testclient import TestClient

    import main as main_module

    now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    open_job = {
        "id": "11111111-1111-1111-1111-111111111111",
        "title": "Officer",
        "org_name": "UNICEF",
        "apply_url": "https://example.org/a",
        "status": "active",
        "deleted_at": None,
        "deadline": None,
        "expired_at": None,
        "posted_on": "2026-11-01",
        "description": "Role text",
        "facts": {"language": "English"},
        "raw_metadata": {"no": 1},
    }
    closed_job = {
        **open_job,
        "id": "22222222-2222-2222-2222-222222222222",
        "status": "expired",
        "expired_at": (now - timedelta(days=5)).isoformat(),
    }
    gone_job = {
        **open_job,
        "id": "33333333-3333-3333-3333-333333333333",
        "status": "expired",
        "expired_at": (now - timedelta(days=CLOSED_GRACE_DAYS + 2)).isoformat(),
    }

    async def fake_public(job_id: str):
        from app.public_job import public_job_lifecycle, public_job_payload

        catalog = {
            open_job["id"]: open_job,
            closed_job["id"]: closed_job,
            gone_job["id"]: gone_job,
        }
        row = catalog.get(job_id)
        if row is None:
            return None
        lifecycle = public_job_lifecycle(row, now=now)
        if lifecycle == "gone":
            return {
                "status": "ok",
                "lifecycle": "gone",
                "data": None,
                "grace_days": CLOSED_GRACE_DAYS,
                "source": "db",
            }
        return {
            "status": "ok",
            "lifecycle": lifecycle,
            "data": public_job_payload(row),
            "grace_days": CLOSED_GRACE_DAYS,
            "source": "db",
        }

    monkeypatch.setattr(
        main_module.search_service,
        "get_public_job_by_id",
        fake_public,
    )
    client = TestClient(main_module.app)

    missing = client.get("/api/jobs/00000000-0000-0000-0000-000000000000/public")
    assert missing.status_code == 404

    open_res = client.get(f"/api/jobs/{open_job['id']}/public")
    assert open_res.status_code == 200
    body = open_res.json()
    assert body["lifecycle"] == "open"
    assert body["data"]["title"] == "Officer"
    assert "raw_metadata" not in body["data"]
    assert "status" not in body["data"]

    closed_res = client.get(f"/api/jobs/{closed_job['id']}/public")
    assert closed_res.status_code == 200
    assert closed_res.json()["lifecycle"] == "closed"

    gone_res = client.get(f"/api/jobs/{gone_job['id']}/public")
    assert gone_res.status_code == 410
