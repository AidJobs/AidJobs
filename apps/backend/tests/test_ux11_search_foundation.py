"""UX-11 PR 1: search tie-breaker, open-only /api/jobs/{id}, DB off the event loop."""
from __future__ import annotations

import asyncio
import inspect
from datetime import date, timedelta

import app.search as search


def test_database_order_by_includes_id_tie_breaker():
    src = inspect.getsource(search.SearchService._search_database_sync)
    assert "last_seen_at DESC, id DESC" in src
    assert "deadline ASC NULLS LAST, id ASC" in src
    assert "created_at DESC" not in src


def test_search_database_and_job_lookups_use_to_thread():
    for name in (
        "_search_database",
        "_get_database_facets",
        "get_job_by_id",
        "get_public_job_by_id",
        "_eligible_ids",
    ):
        src = inspect.getsource(getattr(search.SearchService, name))
        assert "asyncio.to_thread" in src, name


def test_get_job_by_id_returns_none_for_deleted_or_expired(monkeypatch):
    class _Cursor:
        def __init__(self, row):
            self._row = row

        def execute(self, sql, params=None):
            pass

        def fetchone(self):
            return self._row

        def close(self):
            pass

    class _Conn:
        def __init__(self, row):
            self._row = row

        def cursor(self, cursor_factory=None):
            return _Cursor(self._row)

        def close(self):
            pass

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    cases = [
        {
            "id": "del-1",
            "title": "Gone",
            "status": "active",
            "deleted_at": "2026-01-01T00:00:00+00:00",
            "deadline": None,
            "expired_at": None,
            "last_seen_at": None,
        },
        {
            "id": "exp-1",
            "title": "Expired",
            "status": "expired",
            "deleted_at": None,
            "deadline": None,
            "expired_at": "2026-01-01T00:00:00+00:00",
            "last_seen_at": None,
        },
        {
            "id": "past-1",
            "title": "Past deadline",
            "status": "active",
            "deleted_at": None,
            "deadline": yesterday,
            "expired_at": None,
            "last_seen_at": None,
        },
    ]

    service = search.SearchService.__new__(search.SearchService)
    service.db_enabled = True
    service.meili_enabled = False
    service.meili_client = None

    for row in cases:
        monkeypatch.setattr(search.psycopg2, "connect", lambda **kwargs: _Conn(row))
        monkeypatch.setattr(search.db_config, "get_connection_params", lambda: {"host": "test"})
        assert asyncio.run(service.get_job_by_id(row["id"])) is None


def test_get_job_by_id_returns_open_job(monkeypatch):
    class _Cursor:
        def execute(self, sql, params=None):
            pass

        def fetchone(self):
            return {
                "id": "open-1",
                "title": "Officer",
                "status": "active",
                "deleted_at": None,
                "deadline": None,
                "expired_at": None,
                "last_seen_at": None,
            }

        def close(self):
            pass

    class _Conn:
        def cursor(self, cursor_factory=None):
            return _Cursor()

        def close(self):
            pass

    monkeypatch.setattr(search.psycopg2, "connect", lambda **kwargs: _Conn())
    monkeypatch.setattr(search.db_config, "get_connection_params", lambda: {"host": "test"})
    service = search.SearchService.__new__(search.SearchService)
    service.db_enabled = True
    service.meili_enabled = False
    service.meili_client = None

    result = asyncio.run(service.get_job_by_id("open-1"))
    assert result is not None
    assert result["data"]["id"] == "open-1"
    assert result["source"] == "db"
