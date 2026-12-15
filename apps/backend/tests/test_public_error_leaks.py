"""Security stage 3, phase 1: public endpoints and logs never carry database secrets.

Each check runs in a fresh process that builds the app as production does (no .env file,
a minimal environment), the method of test_public_surface.py. The database settings are fake
and unreachable, and every secret is assembled at runtime. Nothing touches a network.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from tests.signed_in import SIGN_IN_IN_PROCESS

BACKEND_DIR = Path(__file__).resolve().parents[1]
FRAGMENT = "FAKEPW7Q"
# A password with an unencoded "/": urllib cannot read the port, and its message quotes it.
MALFORMED_DB_URL = "postgresql://probe:" + FRAGMENT + "/dz9k" + "@127.0.0.1:1/postgres"
WELL_FORMED_DB_URL = "postgresql://probe:" + FRAGMENT + "dz9k" + "@127.0.0.1:1/postgres"
DSN_ERROR = 'invalid dsn: missing "=" after "' + FRAGMENT + 'dz9k" in connection info string'
JOB_ID = "00000000-0000-0000-0000-000000000000"

PREAMBLE = """
import json, sys, types
import dotenv
dotenv.load_dotenv = lambda *args, **kwargs: False
from fastapi.testclient import TestClient
from main import app
client = TestClient(app, raise_server_exceptions=False)
def call(method, path, **kwargs):
    r = client.request(method, path, **kwargs)
    return {"path": path, "status": r.status_code, "body": r.text,
            "request_id": r.headers.get("X-Request-ID")}
"""

PUBLIC_CALLS = """
calls = [
    call("GET", "/api/healthz"),
    call("GET", "/api/search/facets"),
    call("GET", "/api/search/query", params={"q": "officer"}),
    call("GET", "/api/jobs/%s"),
    call("GET", "/api/db/status"),
    call("GET", "/api/capabilities"),
]
""" % JOB_ID

ADMIN_CALLS = """
from app import sources
app.dependency_overrides[sources.admin_required] = lambda: "test-admin"
""" + SIGN_IN_IN_PROCESS + """
calls = [
    call("GET", "/api/admin/sources"),
    call("GET", "/api/admin/organisations"),
]
"""

DRIVER_FAILURE = """
import psycopg2
import main
def refuse(*args, **kwargs):
    raise psycopg2.OperationalError(%r)
psycopg2.connect = refuse
def facets_query_fails():
    raise RuntimeError(%r)
main.search_service._get_database_facets = facets_query_fails
""" % (DSN_ERROR, DSN_ERROR)

# A database that answers every query: row[0] and row["count"] are 1, and one source is listed.
DATABASE_ANSWERS = """
import psycopg2
class _Row:
    def __getitem__(self, key):
        return 1
class _Cursor:
    def execute(self, sql, params=None):
        pass
    def fetchone(self):
        return _Row()
    def fetchall(self):
        return [{"source_id": "SOURCE-ID-7Q", "org_name": "ORG-NAME-7Q", "job_count": 1}]
    def close(self):
        pass
class _Conn:
    def cursor(self, cursor_factory=None):
        return _Cursor()
    def close(self):
        pass
psycopg2.connect = lambda *args, **kwargs: _Conn()
calls = [call("GET", "/api/db/status")]
"""

# A database host name that must never reach a log line, and a driver that names it, as libpq does.
PLANTED_HOST = "planted-db-host-7q.invalid"
PLANTED_USER = "planted-user-7q"
PLANTED_HOST_URL = ("postgresql://" + PLANTED_USER + ":" + FRAGMENT + "dz9k" + "@" + PLANTED_HOST
                    + ":6543/postgres")
HOST_REFUSED = """
import psycopg2
def refuse(*args, **kwargs):
    raise psycopg2.OperationalError(
        'connection to server at "%s" (203.0.113.9), port 6543 failed: Connection refused')
psycopg2.connect = refuse
""" % PLANTED_HOST

_ENV_KEPT = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "HOME", "USERPROFILE",
             "PYTHONPATH")


def _run(db_url, body):
    env = {k: os.environ[k] for k in _ENV_KEPT if k in os.environ}
    env.update(AIDJOBS_DB_URL=db_url, AIDJOBS_DISABLE_SCHEDULER="true", AIDJOBS_ENV="production",
               COOKIE_SECRET="test-secret-for-leak-checks", PYTHONIOENCODING="utf-8")
    result = subprocess.run(
        [sys.executable, "-c", PREAMBLE + body + '\nprint(json.dumps({"calls": calls}))'],
        cwd=BACKEND_DIR, env=env, capture_output=True, text=True, encoding="utf-8", timeout=180,
    )
    output = [line for line in result.stdout.splitlines() if line.startswith('{"calls"')]
    assert result.returncode == 0 and output, result.stderr[-3000:]
    return json.loads(output[-1])["calls"], result.stdout + result.stderr


def _assert_no_leak(calls, logs):
    """The leak first, for every response and the logs; request IDs are checked separately."""
    leaking = [c["path"] for c in calls if FRAGMENT in c["body"]]
    assert not leaking, f"responses quoting the database password: {leaking}"
    assert FRAGMENT not in logs, [line for line in logs.splitlines() if FRAGMENT in line][:5]


def _assert_request_ids(calls):
    for c in calls:
        assert c["request_id"] and len(c["request_id"]) == 32, c
    assert len({c["request_id"] for c in calls}) == len(calls)


def _statuses(calls):
    return {c["path"]: c["status"] for c in calls}


def test_a_malformed_database_url_reaches_no_response_or_log():
    """Treated as "database not configured": the same answers as an unset URL."""
    calls, logs = _run(MALFORMED_DB_URL, PUBLIC_CALLS)
    _assert_no_leak(calls, logs)
    assert _statuses(calls) == {
        "/api/healthz": 200,
        "/api/search/facets": 200,
        "/api/search/query": 200,
        f"/api/jobs/{JOB_ID}": 404,
        "/api/db/status": 200,
        "/api/capabilities": 200,
    }
    db_status = next(c for c in calls if c["path"] == "/api/db/status")
    assert json.loads(db_status["body"]) == {"ok": False, "error": "Database unavailable"}
    assert "could not be parsed (ValueError)" in logs


def test_admin_pages_answer_503_for_a_malformed_database_url():
    calls, logs = _run(MALFORMED_DB_URL, ADMIN_CALLS)
    _assert_no_leak(calls, logs)
    assert _statuses(calls) == {"/api/admin/sources": 503, "/api/admin/organisations": 503}
    for c in calls:
        assert json.loads(c["body"]) == {"detail": "Database settings could not be read"}
    _assert_request_ids(calls)


def test_every_public_response_carries_a_new_request_id():
    for db_url, body in ((MALFORMED_DB_URL, PUBLIC_CALLS),
                         (WELL_FORMED_DB_URL, DRIVER_FAILURE + PUBLIC_CALLS)):
        calls, _logs = _run(db_url, body)
        _assert_request_ids(calls)


def test_driver_errors_reach_no_response_or_log():
    calls, logs = _run(WELL_FORMED_DB_URL, DRIVER_FAILURE + PUBLIC_CALLS)
    _assert_no_leak(calls, logs)
    assert _statuses(calls) == {
        "/api/healthz": 200,
        "/api/search/facets": 200,
        "/api/search/query": 200,
        # T6-01: a driver/connect failure is 503, never a cacheable false 404.
        f"/api/jobs/{JOB_ID}": 503,
        "/api/db/status": 200,
        "/api/capabilities": 200,
    }
    by_path = {c["path"]: c for c in calls}
    facets = json.loads(by_path["/api/search/facets"]["body"])
    assert facets["error"] == "Facets unavailable" and facets["enabled"] is False
    assert json.loads(by_path["/api/db/status"]["body"]) == {
        "ok": False, "error": "Database unavailable",
    }
    assert "<redacted>" in logs


def test_the_public_database_status_names_nothing():
    """Security stage 7: a working database answers exactly {"ok": true}; the rest is admin-only."""
    calls, _logs = _run(WELL_FORMED_DB_URL, DATABASE_ANSWERS)
    (db_status,) = calls
    assert db_status["status"] == 200
    assert json.loads(db_status["body"]) == {"ok": True}
    for word in ("SOURCE-ID-7Q", "ORG-NAME-7Q", "row_counts", "source_breakdown"):
        assert word not in db_status["body"]
    _assert_request_ids(calls)


def _assert_host_not_logged(logs):
    for word in (PLANTED_HOST, "203.0.113.9", PLANTED_USER):
        assert word not in logs, [line for line in logs.splitlines() if word in line][:5]


def test_the_public_database_check_logs_no_host():
    """Stage 7 review: neither the connection settings nor the driver's text name the host."""
    calls, logs = _run(PLANTED_HOST_URL, HOST_REFUSED + 'calls = [call("GET", "/api/db/status")]')
    assert json.loads(calls[0]["body"]) == {"ok": False, "error": "Database unavailable"}
    assert "Database check failed: OperationalError" in logs
    _assert_host_not_logged(logs)
    _assert_no_leak(calls, logs)


def test_the_admin_database_status_logs_no_host():
    body = HOST_REFUSED + SIGN_IN_IN_PROCESS + 'calls = [call("GET", "/api/admin/db/status")]'
    calls, logs = _run(PLANTED_HOST_URL, body)
    assert calls[0]["status"] == 200
    assert json.loads(calls[0]["body"]) == {"ok": False, "error": "Database unavailable"}
    assert "Database status check failed: OperationalError" in logs
    _assert_host_not_logged(logs)
    _assert_no_leak(calls, logs)


def test_search_reuses_the_request_id():
    calls, _logs = _run(MALFORMED_DB_URL, PUBLIC_CALLS)
    search = next(c for c in calls if c["path"] == "/api/search/query")
    assert search["status"] == 200
    assert json.loads(search["body"])["request_id"] == search["request_id"]
