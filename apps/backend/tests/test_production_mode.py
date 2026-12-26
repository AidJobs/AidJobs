"""W-22: callers never receive tracebacks or raw stored data, whatever AIDJOBS_ENV says."""
import asyncio
import inspect

import pytest
from fastapi.testclient import TestClient

import app.job_management as job_management
import app.search as search
import main as main_module
from app.db_health import DatabaseCheck
from main import app

SECRET_DETAIL = "detail-that-must-not-leak"


def _boom():
    raise RuntimeError(SECRET_DETAIL)


if not any(getattr(r, "path", None) == "/__w22_boom" for r in app.routes):
    app.add_api_route("/__w22_boom", _boom, methods=["GET"])


@pytest.mark.parametrize("env", ["dev", "production", ""])
def test_unhandled_errors_return_a_generic_message(monkeypatch, env):
    monkeypatch.setenv("AIDJOBS_ENV", env)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/__w22_boom")
    assert response.status_code == 500
    body = response.json()
    assert body == {
        "status": "error",
        "error": "An internal error occurred. Please try again later.",
    }
    assert SECRET_DETAIL not in response.text
    assert "traceback" not in response.text.lower()


def test_admin_diagnostics_never_return_a_traceback():
    assert '"traceback"' not in inspect.getsource(job_management)


class _Cursor:
    def __init__(self, sql_log):
        self.sql_log = sql_log

    def execute(self, sql, params=None):
        self.sql_log.append(sql)

    def fetchone(self):
        return {
            "id": "job-1",
            "title": "Officer",
            "deadline": None,
            "last_seen_at": None,
            "status": "active",
            "deleted_at": None,
            "expired_at": None,
        }

    def close(self):
        pass


class _Conn:
    def __init__(self, sql_log):
        self.sql_log = sql_log

    def cursor(self, cursor_factory=None):
        return _Cursor(self.sql_log)

    def close(self):
        pass


@pytest.mark.parametrize("env", ["dev", "production"])
def test_single_job_lookup_never_reads_raw_metadata(monkeypatch, env):
    from contracts.d7 import set_d7_columns_ready_for_tests

    monkeypatch.setenv("AIDJOBS_ENV", env)
    set_d7_columns_ready_for_tests(False)
    sql_log: list[str] = []
    monkeypatch.setattr(search.psycopg2, "connect", lambda **kwargs: _Conn(sql_log))
    monkeypatch.setattr(search.db_config, "get_connection_params", lambda: {"host": "test"})
    service = search.SearchService.__new__(search.SearchService)
    service.db_enabled = True

    try:
        result = asyncio.run(service.get_job_by_id("job-1"))
    finally:
        set_d7_columns_ready_for_tests(None)

    assert result["data"]["id"] == "job-1"
    assert len(sql_log) == 1
    assert "raw_metadata" not in sql_log[0]


DRIVER_ERROR = (
    'connection to server at "pooler.db.example.internal" (203.0.113.7), port 5432 failed: '
    "FATAL:  (ECIRCUITBREAKER) too many authentication failures"
)
LEAK_MARKERS = ["pooler.db.example.internal", "203.0.113.7", "5432", "FATAL", "ECIRCUITBREAKER"]


def _db_service():
    service = search.SearchService.__new__(search.SearchService)
    service.db_enabled = True
    return service


def _failing_connect(message):
    def connect(**kwargs):
        raise search.psycopg2.OperationalError(message)

    return connect


@pytest.mark.parametrize("env", ["dev", "production"])
def test_public_db_status_hides_driver_errors(monkeypatch, env, caplog):
    monkeypatch.setenv("AIDJOBS_ENV", env)
    monkeypatch.setattr(search.db_config, "db_url", "postgresql://probe@127.0.0.1:1/postgres")
    monkeypatch.setattr(search.db_config, "get_connection_params", lambda: {"host": "test"})
    monkeypatch.setattr(search.psycopg2, "connect", _failing_connect(DRIVER_ERROR))
    monkeypatch.setattr(main_module, "db_check", DatabaseCheck())

    with caplog.at_level("ERROR"):
        response = TestClient(app).get("/api/db/status")

    assert response.status_code == 200
    assert response.json() == {"ok": False, "error": "Database unavailable"}
    for marker in LEAK_MARKERS:
        assert marker not in response.text
    if env == "production":
        for marker in LEAK_MARKERS:
            assert marker not in caplog.text


def test_admin_db_status_logs_only_the_failure_type_in_production(monkeypatch, caplog):
    monkeypatch.setenv("AIDJOBS_ENV", "production")
    monkeypatch.setattr(search.db_config, "get_connection_params", lambda: {"host": "test"})
    monkeypatch.setattr(search.psycopg2, "connect", _failing_connect(DRIVER_ERROR))

    with caplog.at_level("ERROR", logger=search.logger.name):
        result = asyncio.run(_db_service().get_db_status())

    assert result == {"ok": False, "error": "Database unavailable"}
    assert "Database status check failed: OperationalError" in caplog.text
    for marker in LEAK_MARKERS:
        assert marker not in caplog.text


def test_db_status_log_masks_connection_strings_in_development(monkeypatch, caplog):
    monkeypatch.setenv("AIDJOBS_ENV", "dev")
    fake_password = "fake" + "-test-value"
    address = "postgresql" + "://user:" + fake_password + "@db.example.internal:5432/postgres"
    monkeypatch.setattr(search.db_config, "get_connection_params", lambda: {"host": "test"})
    monkeypatch.setattr(
        search.psycopg2,
        "connect",
        _failing_connect(f'invalid dsn: "{address}" password={fake_password}'),
    )

    with caplog.at_level("ERROR", logger=search.logger.name):
        result = asyncio.run(_db_service().get_db_status())

    assert result == {"ok": False, "error": "Database unavailable"}
    assert "Database status check failed: OperationalError" in caplog.text
    assert fake_password not in caplog.text
    assert "<redacted-url>" in caplog.text


class _StatusCursor:
    def __init__(self):
        self.counts = iter([{"count": 7}, {"count": 4}, {"count": 2}])

    def execute(self, sql, params=None):
        pass

    def fetchone(self):
        return next(self.counts)

    def fetchall(self):
        return [{"source_id": "s-1", "org_name": "Org", "job_count": 4}]

    def close(self):
        pass


class _StatusConn:
    def cursor(self, cursor_factory=None):
        return _StatusCursor()

    def close(self):
        pass


def test_admin_db_status_detail_is_unchanged(monkeypatch):
    """The admin dashboard's answer (/api/admin/db/status) keeps its counts and per-source list."""
    monkeypatch.setattr(search.db_config, "get_connection_params", lambda: {"host": "test"})
    monkeypatch.setattr(search.psycopg2, "connect", lambda **kwargs: _StatusConn())

    result = asyncio.run(_db_service().get_db_status())

    assert result == {
        "ok": True,
        "row_counts": {"jobs": 7, "active_jobs": 4, "sources": 2},
        "source_breakdown": [{"source_id": "s-1", "org_name": "Org", "job_count": 4}],
    }


def test_public_search_status_keeps_its_not_configured_answer(monkeypatch):
    """The answer production gives today, whatever old search settings are present."""
    monkeypatch.setenv("MEILISEARCH_URL", f"http://10.0.0.5:7700/{SECRET_DETAIL}")
    monkeypatch.setenv("MEILISEARCH_KEY", "probe-" + "value")
    monkeypatch.setattr(main_module, "search_service", search.SearchService())
    response = TestClient(app).get("/api/search/status")
    assert response.status_code == 200
    assert response.json() == {"enabled": False, "error": "Meilisearch not configured"}
    assert SECRET_DETAIL not in response.text


def test_deleted_public_ai_search_routes_return_404():
    """T8-03: unused public AI helpers are gone; callers must not reach OpenRouter."""
    client = TestClient(app)
    parsed = client.post("/api/search/parse", json={"query": "officer"})
    assert parsed.status_code == 404
    suggested = client.get("/api/search/autocomplete", params={"q": "offi"})
    assert suggested.status_code == 404
