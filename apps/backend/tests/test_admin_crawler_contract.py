"""The crawler admin routes keep their contract: authentication, 4xx answers, shapes.

Security stage 3, phase 2, PR 2 changes what an unexpected failure says. The database is a fake;
nothing touches a network.
"""
import psycopg2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import crawler_admin
from app.errors import InternalError, internal_error_handler
from tests.test_admin_crawler_errors import ALL_ROUTES, CONVERTED, SID

NO_DB_URL = "No PostgreSQL database URL configured. Set AIDJOBS_DB_URL or DATABASE_URL."


class FakeCursor:
    def __init__(self, row=None):
        self.row = row

    def execute(self, sql, params=None):
        pass

    def fetchone(self):
        return self.row

    def fetchall(self):
        return []

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, row=None):
        self.row = row

    def cursor(self, cursor_factory=None):
        return FakeCursor(self.row)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def _app(signed_in=True):
    app = FastAPI()
    for router in (crawler_admin.router, crawler_admin.quality_router,
                   crawler_admin.observability_router):
        app.include_router(router)
    app.add_exception_handler(InternalError, internal_error_handler)
    if signed_in:
        app.dependency_overrides[crawler_admin.admin_required] = lambda: "test-admin"
    return TestClient(app, raise_server_exceptions=False)


def _send(client, method, path, body):
    return client.request(method, path, json=body) if body is not None else client.request(
        method, path)


@pytest.fixture
def no_database_url(monkeypatch):
    monkeypatch.delenv("AIDJOBS_DB_URL", raising=False)
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.mark.parametrize("method, path, body", ALL_ROUTES)
def test_every_route_requires_a_session(method, path, body):
    response = _send(_app(signed_in=False), method, path, body)
    assert response.status_code == 401, (path, response.text)


@pytest.mark.parametrize("method, path, body, _message", CONVERTED)
def test_a_missing_database_url_keeps_its_own_500(no_database_url, method, path, body, _message):
    """Not re-wrapped: before this change, observability answered "Failed to …: 500: No …"."""
    response = _send(_app(), method, path, body)
    assert response.status_code == 500, (path, response.text)
    assert response.json() == {"detail": NO_DB_URL}, path


def test_the_migration_route_stays_disabled():
    response = _app().post("/api/admin/crawl/run-migration")
    assert response.status_code == 410
    assert response.json() == {"detail": "Runtime schema migration is disabled"}


@pytest.mark.parametrize("method, path, detail", [
    ("GET", f"/api/admin/crawl/analytics/source/{SID}", "Source not found"),
])
def test_not_found_answers_are_unchanged(monkeypatch, method, path, detail):
    monkeypatch.setenv("AIDJOBS_DB_URL", "postgresql://probe@127.0.0.1:1/postgres")
    monkeypatch.setattr(crawler_admin.psycopg2, "connect", lambda url: FakeConnection(None))
    response = _app().request(method, path)
    assert response.status_code == 404
    assert response.json() == {"detail": detail}


class BrokenConnection(FakeConnection):
    """Fails its statement, then fails its rollback too (a dropped connection does both)."""

    def cursor(self, cursor_factory=None):
        cursor = FakeCursor()

        def fail(sql, params=None):
            raise psycopg2.OperationalError("server closed the connection")

        cursor.execute = fail
        return cursor

    def rollback(self):
        raise psycopg2.InterfaceError("connection already closed")


def test_a_failed_rollback_still_answers_the_fixed_message(monkeypatch):
    monkeypatch.setenv("AIDJOBS_DB_URL", "postgresql://probe@127.0.0.1:1/postgres")
    monkeypatch.setattr(crawler_admin.psycopg2, "connect", lambda url: BrokenConnection())
    response = _app().post("/api/admin/crawl/delete-jobs-by-org", params={"org_name": "Probe"})
    assert response.status_code == 500
    request_id = response.json()["request_id"]
    assert response.json() == {"detail": f"Failed to delete jobs (ref {request_id[:8]})",
                               "request_id": request_id}
