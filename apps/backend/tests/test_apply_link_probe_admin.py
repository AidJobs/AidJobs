"""Admin Apply-link probe: caps, lock, classifier path; no network."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import crawler_admin
from app.errors import InternalError, internal_error_handler
from contracts.outbound import FetchResult
from core import apply_link_probe


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=None):
        pass

    def fetchall(self):
        return self.rows

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, rows):
        self.rows = rows

    def cursor(self, cursor_factory=None):
        return FakeCursor(self.rows)

    def close(self):
        pass


def _app(rows, monkeypatch, fetch=None):
    apply_link_probe.reset_probe_busy_for_tests()
    monkeypatch.setattr(crawler_admin, "get_db_url", lambda: "postgresql://fake")
    monkeypatch.setattr(crawler_admin, "get_db_conn", lambda: FakeConnection(rows))
    if fetch is not None:
        monkeypatch.setattr(apply_link_probe, "fetch_url", fetch)
    app = FastAPI()
    app.include_router(crawler_admin.quality_router)
    app.add_exception_handler(InternalError, internal_error_handler)
    app.dependency_overrides[crawler_admin.admin_required] = lambda: "test-admin"
    return TestClient(app, raise_server_exceptions=False)


def _row(i, host="jobs.example.org"):
    return {
        "id": f"id-{i}",
        "title": f"Title {i}",
        "apply_url": f"https://{host}/job/{i}",
        "org_name": f"Org {i}",
    }


@pytest.fixture(autouse=True)
def _clear_busy():
    apply_link_probe.reset_probe_busy_for_tests()
    yield
    apply_link_probe.reset_probe_busy_for_tests()


@pytest.fixture
def no_delay(monkeypatch):
    async def no_sleep(_delay):
        return None

    monkeypatch.setattr(apply_link_probe.asyncio, "sleep", no_sleep)


def test_probe_reports_labels_without_writing(monkeypatch, no_delay):
    async def fake_fetch(url, **kwargs):
        if url.endswith("/1"):
            return FetchResult(404, {}, b"", url, 0)
        if url.endswith("/2"):
            return FetchResult(200, {}, b"This job has been filled.", url, 0)
        if url.endswith("/3"):
            return FetchResult(202, {}, b"challenge", url, 0)
        return FetchResult(200, {}, b"Apply today", url, 0)

    rows = [_row(1), _row(2), _row(3), _row(4)]
    client = _app(rows, monkeypatch, fetch=fake_fetch)
    response = client.post(
        "/api/admin/data-quality/apply-link-probe",
        json={"limit": 10, "per_host": 5, "delay_s": 0.75},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["open_jobs"] == 4
    assert body["probed"] == 4
    assert body["counts"]["hard_404"] == 1
    assert body["counts"]["soft_404"] == 1
    assert body["counts"]["inconclusive"] == 1
    assert body["counts"]["ok"] == 1
    labels = {item["label"] for item in body["definitive"]}
    assert labels == {"hard_404", "soft_404"}


def test_per_host_cap_skips_later_same_host(monkeypatch, no_delay):
    seen = []

    async def fake_fetch(url, **kwargs):
        seen.append(url)
        return FetchResult(200, {}, b"ok", url, 0)

    rows = [_row(i) for i in range(5)]
    client = _app(rows, monkeypatch, fetch=fake_fetch)
    response = client.post(
        "/api/admin/data-quality/apply-link-probe",
        json={"limit": 10, "per_host": 2, "delay_s": 0.75},
    )
    assert response.status_code == 200
    assert response.json()["probed"] == 2
    assert len(seen) == 2


def test_second_probe_while_busy_is_409(monkeypatch, no_delay):
    async def fake_fetch(url, **kwargs):
        return FetchResult(200, {}, b"ok", url, 0)

    rows = [_row(1)]
    client = _app(rows, monkeypatch, fetch=fake_fetch)
    asyncio.run(apply_link_probe.try_begin_probe())
    try:
        response = client.post(
            "/api/admin/data-quality/apply-link-probe",
            json={"limit": 1, "per_host": 1, "delay_s": 0.75},
        )
    finally:
        asyncio.run(apply_link_probe.end_probe())
    assert response.status_code == 409
    assert response.json()["detail"] == "Apply-link probe already running"


def test_requires_session(monkeypatch):
    monkeypatch.setattr(crawler_admin, "get_db_url", lambda: "postgresql://fake")
    app = FastAPI()
    app.include_router(crawler_admin.quality_router)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/api/admin/data-quality/apply-link-probe", json={})
    assert response.status_code == 401


def test_time_budget_stops_early():
    async def fake_fetch(url, **kwargs):
        return FetchResult(200, {}, b"ok", url, 0)

    async def no_sleep(_delay):
        return None

    rows = [_row(i, host=f"h{i}.example.org") for i in range(10)]
    report = asyncio.run(
        apply_link_probe.run_apply_link_probe(
            rows,
            limit=10,
            per_host=5,
            delay_s=0.75,
            fetch=fake_fetch,
            time_budget_s=0.0,
            sleep=no_sleep,
        )
    )
    assert report["stopped"] == "time_budget"
    assert report["probed"] == 0