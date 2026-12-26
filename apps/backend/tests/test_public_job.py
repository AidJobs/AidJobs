"""UX-24 public job lifecycle and payload."""
from datetime import date, datetime, timedelta, timezone

import pytest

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


def test_public_job_http_db_failure_is_503_not_404(monkeypatch):
    """T6-01: a database/pool failure must answer 503 so ISR never caches a false 404."""
    from fastapi.testclient import TestClient

    import main as main_module
    from app.errors import JobLookupUnavailable

    async def unavailable(_job_id: str):
        raise JobLookupUnavailable("simulated database failure")

    monkeypatch.setattr(main_module.search_service, "get_public_job_by_id", unavailable)
    client = TestClient(main_module.app)
    res = client.get("/api/jobs/11111111-1111-1111-1111-111111111111/public")
    assert res.status_code == 503
    assert "unavailable" in res.json()["detail"].lower()


def test_open_job_by_id_http_db_failure_is_503_not_404(monkeypatch):
    """T6-01: GET /api/jobs/{id} also answers 503 on lookup failure."""
    from fastapi.testclient import TestClient

    import main as main_module
    from app.errors import JobLookupUnavailable

    async def unavailable(_job_id: str):
        raise JobLookupUnavailable("simulated database failure")

    monkeypatch.setattr(main_module.search_service, "get_job_by_id", unavailable)
    client = TestClient(main_module.app)
    res = client.get("/api/jobs/11111111-1111-1111-1111-111111111111")
    assert res.status_code == 503


PUBLIC_JOB_CACHE = "public, max-age=60, s-maxage=300"
EDGE_SECRET = "q1-test-edge-secret-not-a-real-value"
JOB_ID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def job_routes(monkeypatch):
    """main's job routes over stubbed lookups: JOB_ID is open, anything else missing."""
    from fastapi.testclient import TestClient

    import app.rate_limit as rl
    import main as main_module

    async def fake_open(job_id: str):
        return {"status": "ok", "data": {"id": job_id}} if job_id == JOB_ID else None

    async def fake_public(job_id: str):
        if job_id != JOB_ID:
            return None
        return {"status": "ok", "lifecycle": "open", "data": {"id": job_id}}

    monkeypatch.setattr(main_module.search_service, "get_job_by_id", fake_open)
    monkeypatch.setattr(main_module.search_service, "get_public_job_by_id", fake_public)
    rl.limiter.reset()
    yield TestClient(main_module.app, raise_server_exceptions=False)
    rl.limiter.reset()


JOB_PATHS = [f"/api/jobs/{JOB_ID}", f"/api/jobs/{JOB_ID}/public"]


@pytest.mark.parametrize("path", JOB_PATHS)
def test_job_routes_send_public_cache_header_on_200(job_routes, path):
    res = job_routes.get(path)
    assert res.status_code == 200
    assert res.headers["Cache-Control"] == PUBLIC_JOB_CACHE


def _vary_tokens(res):
    return {t.strip().lower() for v in res.headers.get_list("vary") for t in v.split(",")}


@pytest.mark.parametrize("path", JOB_PATHS)
@pytest.mark.parametrize("origin", [None, "https://www.aidjobs.co", "https://elsewhere.example"])
def test_job_routes_vary_on_origin_when_cacheable(job_routes, path, origin):
    res = job_routes.get(path, headers={"Origin": origin} if origin else {})
    assert res.status_code == 200
    assert res.headers["Cache-Control"] == PUBLIC_JOB_CACHE
    assert "origin" in _vary_tokens(res)
    if origin == "https://www.aidjobs.co":
        assert res.headers["Access-Control-Allow-Origin"] == origin


@pytest.mark.parametrize(
    "path",
    ["/api/jobs/00000000-0000-0000-0000-000000000000",
     "/api/jobs/00000000-0000-0000-0000-000000000000/public"],
)
def test_job_routes_do_not_cache_missing_jobs(job_routes, path):
    res = job_routes.get(path)
    assert res.status_code == 404
    assert "public" not in res.headers.get("Cache-Control", "")


@pytest.mark.parametrize("path", JOB_PATHS)
def test_job_routes_are_rate_limited_per_bucket(job_routes, monkeypatch, path):
    import app.rate_limit as rl

    monkeypatch.setenv("AIDJOBS_EDGE_RATE_SECRET", EDGE_SECRET)
    monkeypatch.setattr(rl, "RATE_LIMIT_SEARCH", "2/minute")
    monkeypatch.setattr(rl, "RATE_LIMIT_WEBSITE", "4/minute")
    visitor = {rl.EDGE_KEY_HEADER: EDGE_SECRET, rl.CLIENT_IP_HEADER: "203.0.113.10"}
    website = {rl.EDGE_KEY_HEADER: EDGE_SECRET}

    def allowed(headers):
        statuses = [job_routes.get(path, headers=headers).status_code for _ in range(6)]
        assert set(statuses) <= {200, 429}
        return statuses.count(200)

    assert allowed(visitor) == 2
    assert allowed(website) == 4
    assert allowed({}) == 2
    refused = job_routes.get(path, headers=visitor)
    assert refused.status_code == 429
    assert "public" not in refused.headers.get("Cache-Control", "")


def test_public_job_sync_db_error_raises_unavailable(monkeypatch):
    """T6-01: the sync public lookup raises JobLookupUnavailable on connect failure."""
    import asyncio

    import app.search as search
    from app.errors import JobLookupUnavailable

    def boom(**_kwargs):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(search.psycopg2, "connect", boom)
    monkeypatch.setattr(search.db_config, "get_connection_params", lambda: {"host": "test"})
    service = search.SearchService.__new__(search.SearchService)
    service.db_enabled = True
    with pytest.raises(JobLookupUnavailable):
        asyncio.run(service.get_public_job_by_id("11111111-1111-1111-1111-111111111111"))


def test_landing_catalog_failure_logs_and_returns_5xx(monkeypatch):
    """T6-07: log_failure gets (logger, message, error); InternalError still runs."""
    from fastapi.testclient import TestClient

    import app.landings as landings_pkg
    import main as main_module

    calls: list[tuple] = []

    def fake_log(log, message, error):
        calls.append((log, message, type(error).__name__))

    monkeypatch.setattr(main_module, "log_failure", fake_log)
    monkeypatch.setattr(
        landings_pkg,
        "get_live_catalog",
        lambda: (_ for _ in ()).throw(RuntimeError("catalog boom")),
    )
    client = TestClient(main_module.app, raise_server_exceptions=False)
    res = client.get("/api/public/landings")
    assert res.status_code == 500
    assert calls, "log_failure should have been called"
    assert calls[0][1] == "public_landings_catalog"
    assert calls[0][2] == "RuntimeError"


def test_landing_detail_failure_logs_and_returns_5xx(monkeypatch):
    """T6-07: the detail route also uses log_failure(logger, message, error)."""
    from fastapi.testclient import TestClient

    import app.landings as landings_pkg
    import main as main_module

    calls: list[tuple] = []

    def fake_log(log, message, error):
        calls.append((log, message, type(error).__name__))

    monkeypatch.setattr(main_module, "log_failure", fake_log)
    monkeypatch.setattr(
        landings_pkg,
        "get_live_catalog",
        lambda: (_ for _ in ()).throw(RuntimeError("detail boom")),
    )
    client = TestClient(main_module.app, raise_server_exceptions=False)
    res = client.get("/api/public/landings/country/us")
    assert res.status_code == 500
    assert calls and calls[0][1] == "public_landing_detail"
    assert calls[0][2] == "RuntimeError"
