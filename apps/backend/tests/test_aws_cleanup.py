"""The Supabase-era leftovers are gone, and what replaced them behaves.

Covers the AWS technical-debt cleanup (14 December 2026): DBConfig keeps only the PostgreSQL
URL, the filesystem is the only HTML storage, the admin Setup status key is "database", and
the single-job lookups close their connection even when the query fails.
"""

import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import search as search_module
from app.db_config import DBConfig
from core.html_storage import HTMLStorage

BACKEND = Path(__file__).resolve().parent.parent
REPO = BACKEND.parent.parent
URL = "postgresql://aidjobs_app:fakepw@127.0.0.1:6432/aidjobs"


def test_db_config_reads_only_the_postgres_url(monkeypatch):
    monkeypatch.setenv("AIDJOBS_DB_URL", URL)
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "fake")
    config = DBConfig()
    assert config.db_url == URL
    assert config.is_db_enabled is True
    for name in ("supabase_url", "supabase_service_key", "db_driver"):
        assert not hasattr(config, name)


def test_database_url_is_noted_and_ignored(monkeypatch, caplog):
    monkeypatch.delenv("AIDJOBS_DB_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", URL)
    with caplog.at_level(logging.INFO, logger="app.db_config"):
        config = DBConfig()
    assert config.db_url is None and config.is_db_enabled is False
    assert config.get_connection_params() is None
    assert "ignored by design" in caplog.text
    assert "SUPABASE" not in caplog.text


def test_html_storage_is_filesystem_only(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="core.html_storage"):
        storage = HTMLStorage(storage_type="supabase", storage_path=str(tmp_path))
    assert storage.storage_type == "filesystem"
    assert "not supported" in caplog.text

    path = storage.store("https://example.org/careers", "<html>hi</html>", "42")
    assert path and (tmp_path / path).is_file()
    assert storage.retrieve(path) == "<html>hi</html>"
    assert storage.delete(path) is True
    assert storage.retrieve(path) is None
    assert storage.delete(path) is False


def test_html_storage_module_has_no_supabase():
    text = (BACKEND / "core" / "html_storage.py").read_text(encoding="utf-8")
    assert "supabase" not in text.lower()


def test_setup_status_key_is_database_in_backend_and_page():
    main_text = (BACKEND / "main.py").read_text(encoding="utf-8")
    assert '"database": "fail"' in main_text
    assert 'status["database"]' in main_text
    assert '"supabase"' not in main_text
    page = (REPO / "apps" / "frontend" / "app" / "admin" / "setup" / "page.tsx").read_text(
        encoding="utf-8")
    assert "status.database" in page and "supabase" not in page.lower()


def test_schema_baseline_is_the_authority():
    baseline = REPO / "infra" / "schema_baseline.sql"
    assert baseline.is_file()
    assert "CREATE TABLE" in baseline.read_text(encoding="utf-8")
    stub = (REPO / "infra" / "schema.sql").read_text(encoding="utf-8")
    assert "schema_baseline.sql" in stub
    assert "CREATE TABLE" not in stub
    assert not (REPO / "infra" / "supabase.sql").exists()


class FailingCursor:
    def execute(self, *args, **kwargs):
        raise RuntimeError("query failed")

    def close(self):
        pass


class FakeConnection:
    def __init__(self):
        self.closed = False

    def cursor(self, *args, **kwargs):
        return FailingCursor()

    def close(self):
        self.closed = True


@pytest.fixture
def failing_database(monkeypatch):
    connections = []

    def connect(*args, **kwargs):
        conn = FakeConnection()
        connections.append(conn)
        return conn

    monkeypatch.setattr(search_module, "psycopg2", SimpleNamespace(connect=connect))
    monkeypatch.setattr(
        search_module.db_config, "get_connection_params", lambda: {"host": "127.0.0.1"})
    return connections


def test_country_lookup_closes_the_connection_when_the_query_fails(failing_database):
    service = search_module.SearchService()
    assert service._lookup_country_from_db("Kenya") is None
    assert len(failing_database) == 1 and failing_database[0].closed


def test_job_lookups_close_the_connection_when_the_query_fails(failing_database):
    from app.errors import JobLookupUnavailable

    service = search_module.SearchService()
    service.db_enabled = True
    # T6-01: query failure raises unavailable (route → 503), but the connection still closes.
    with pytest.raises(JobLookupUnavailable):
        service._get_public_job_by_id_sync("job-1")
    with pytest.raises(JobLookupUnavailable):
        service._get_job_by_id_sync("job-1")
    assert len(failing_database) == 2
    assert all(conn.closed for conn in failing_database)
