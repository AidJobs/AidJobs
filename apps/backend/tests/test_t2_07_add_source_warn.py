"""T2-07 / D-8: add-source soft warning when the organisation already has a source."""
from __future__ import annotations

import psycopg2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import sources
from contracts.organisations import (
    reset_organisation_id_columns_ready_for_tests,
    set_organisation_id_columns_ready_for_tests,
)


class ScriptedCursor:
    """Returns scripted fetchone / fetchall answers in order per call type."""

    def __init__(self, *, fetchone_rows=None, fetchall_rows=None):
        self.fetchone_rows = list(fetchone_rows or [])
        self.fetchall_rows = list(fetchall_rows or [])
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return self.fetchone_rows.pop(0) if self.fetchone_rows else None

    def fetchall(self):
        if self.fetchall_rows:
            return self.fetchall_rows.pop(0)
        return []

    def close(self):
        pass


class ScriptedConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self, cursor_factory=None):
        return self._cursor

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture(autouse=True)
def _reset_org_ready():
    reset_organisation_id_columns_ready_for_tests()
    yield
    reset_organisation_id_columns_ready_for_tests()


def _app():
    app = FastAPI()
    app.include_router(sources.router)
    app.dependency_overrides[sources.admin_required] = lambda: "test-admin"
    return TestClient(app)


def test_format_existing_sources_warning():
    assert sources.format_existing_sources_warning([]) is None
    assert sources.format_existing_sources_warning(None) is None
    msg = sources.format_existing_sources_warning(
        [
            {
                "id": "1",
                "org_name": "Oxfam",
                "careers_url": "https://a.example/jobs",
            }
        ]
    )
    assert msg is not None
    assert "already has 1 source" in msg
    assert "Oxfam" in msg
    assert "https://a.example/jobs" in msg


def test_create_second_source_for_org_returns_warning(monkeypatch):
    set_organisation_id_columns_ready_for_tests(False)
    created = {
        "id": "new-id",
        "org_name": "Oxfam",
        "careers_url": "https://b.example/jobs",
        "source_type": "html",
        "org_type": None,
        "status": "pending_validation",
        "crawl_frequency_days": None,
        "next_run_at": None,
        "last_crawled_at": None,
        "last_crawl_status": None,
        "parser_hint": None,
        "time_window": None,
        "created_at": None,
        "updated_at": None,
    }
    existing = [
        {
            "id": "old-id",
            "org_name": "Oxfam",
            "careers_url": "https://a.example/jobs",
            "status": "active",
        }
    ]
    cur = ScriptedCursor(
        fetchone_rows=[
            None,  # no careers_url match
            created,  # INSERT RETURNING
        ],
        fetchall_rows=[existing],  # find_existing_org_sources
    )
    monkeypatch.setattr(sources.db_config, "get_connection_params", lambda: {"host": "x"})
    monkeypatch.setattr(psycopg2, "connect", lambda **kwargs: ScriptedConnection(cur))

    response = _app().post(
        "/api/admin/sources",
        json={
            "org_name": "Oxfam",
            "careers_url": "https://b.example/jobs",
            "source_type": "html",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["warning"]
    assert "already has 1 source" in body["warning"]
    assert body["data"]["existing_sources"][0]["id"] == "old-id"


def test_create_first_source_for_org_has_no_warning(monkeypatch):
    set_organisation_id_columns_ready_for_tests(False)
    created = {
        "id": "new-id",
        "org_name": "NewOrg",
        "careers_url": "https://new.example/jobs",
        "source_type": "html",
        "org_type": None,
        "status": "pending_validation",
        "crawl_frequency_days": None,
        "next_run_at": None,
        "last_crawled_at": None,
        "last_crawl_status": None,
        "parser_hint": None,
        "time_window": None,
        "created_at": None,
        "updated_at": None,
    }
    cur = ScriptedCursor(
        fetchone_rows=[None, created],
        fetchall_rows=[[]],  # no existing sources
    )
    monkeypatch.setattr(sources.db_config, "get_connection_params", lambda: {"host": "x"})
    monkeypatch.setattr(psycopg2, "connect", lambda **kwargs: ScriptedConnection(cur))

    response = _app().post(
        "/api/admin/sources",
        json={
            "org_name": "NewOrg",
            "careers_url": "https://new.example/jobs",
            "source_type": "html",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "warning" not in body
    assert "existing_sources" not in body["data"]


def test_duplicate_url_still_409(monkeypatch):
    set_organisation_id_columns_ready_for_tests(False)
    cur = ScriptedCursor(fetchone_rows=[{"id": "x", "status": "active"}])
    monkeypatch.setattr(sources.db_config, "get_connection_params", lambda: {"host": "x"})
    monkeypatch.setattr(psycopg2, "connect", lambda **kwargs: ScriptedConnection(cur))

    response = _app().post(
        "/api/admin/sources",
        json={"careers_url": "https://example.org/jobs", "source_type": "html"},
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "Source with this URL already exists"}
