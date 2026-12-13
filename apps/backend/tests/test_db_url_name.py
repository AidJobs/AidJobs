"""The application's connection string is AIDJOBS_DB_URL; the old SUPABASE_DB_URL is not read.

Also covers PGSSLMODE=verify-full: libpq gets the host name (to check the certificate) and the
IPv4 address the application resolved goes in hostaddr.
"""

import socket

from app.db_config import DBConfig

# conftest.py forbids real name lookups, so the test URLs use an unroutable address.
URL = "postgresql://user:secret@10.255.255.1:5432/db"
URL_NAME = "postgresql://user:secret@db.example.test:5432/db"


def test_new_name_is_read(monkeypatch):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.setenv("AIDJOBS_DB_URL", URL)
    assert DBConfig().db_url == URL


def test_old_name_is_not_read(monkeypatch):
    monkeypatch.delenv("AIDJOBS_DB_URL", raising=False)
    monkeypatch.setenv("SUPABASE_DB_URL", URL)
    assert DBConfig().db_url is None


def _resolve_to(monkeypatch, address):
    def lookup(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)


def _params(monkeypatch, url, sslmode):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.setenv("AIDJOBS_DB_URL", url)
    if sslmode is None:
        monkeypatch.delenv("PGSSLMODE", raising=False)
    else:
        monkeypatch.setenv("PGSSLMODE", sslmode)
    return DBConfig().get_connection_params()


def test_default_connects_to_the_resolved_ipv4_address(monkeypatch):
    _resolve_to(monkeypatch, "10.255.255.7")
    for mode in (None, "require", "verify-ca"):
        params = _params(monkeypatch, URL_NAME, mode)
        assert params["host"] == "10.255.255.7"
        assert "hostaddr" not in params


def test_verify_full_keeps_the_name_and_passes_the_address(monkeypatch):
    _resolve_to(monkeypatch, "10.255.255.7")
    for mode in ("verify-full", " Verify-Full "):
        params = _params(monkeypatch, URL_NAME, mode)
        assert params["host"] == "db.example.test"
        assert params["hostaddr"] == "10.255.255.7"
        assert params["port"] == 5432 and params["user"] == "user"


def test_verify_full_with_an_ip_host_adds_no_hostaddr(monkeypatch):
    params = _params(monkeypatch, URL, "verify-full")
    assert params["host"] == "10.255.255.1"
    assert "hostaddr" not in params


def test_verify_full_when_the_name_does_not_resolve_keeps_the_name(monkeypatch):
    def fails(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "no such name")

    monkeypatch.setattr(socket, "getaddrinfo", fails)
    params = _params(monkeypatch, URL_NAME, "verify-full")
    assert params["host"] == "db.example.test"
    assert "hostaddr" not in params


def _orchestrator_urls(monkeypatch, sslmode):
    """The URLs CrawlerOrchestrator._get_db_conn tries, in order (every attempt fails)."""
    import psycopg2

    from orchestrator import CrawlerOrchestrator

    tried = []

    def refuse(**kwargs):
        tried.append(kwargs["dsn"])
        raise psycopg2.errors.SyntaxError("stop")

    _resolve_to(monkeypatch, "10.255.255.7")
    if sslmode is None:
        monkeypatch.delenv("PGSSLMODE", raising=False)
    else:
        monkeypatch.setenv("PGSSLMODE", sslmode)
    monkeypatch.setattr(psycopg2, "connect", refuse)
    orchestrator = object.__new__(CrawlerOrchestrator)
    orchestrator.db_url = URL_NAME
    try:
        orchestrator._get_db_conn(retries=1)
    except psycopg2.Error:
        pass
    return tried


def test_scheduler_tries_the_address_first_by_default(monkeypatch):
    tried = _orchestrator_urls(monkeypatch, None)
    assert "10.255.255.7" in tried[0] and tried[-1] == URL_NAME


def test_scheduler_uses_only_the_name_with_verify_full(monkeypatch):
    assert _orchestrator_urls(monkeypatch, "verify-full") == [URL_NAME]


def test_sslmode_in_the_url_is_passed_on_and_beats_the_environment(monkeypatch):
    # The loopback link to the connection pool: no TLS, whatever PGSSLMODE says.
    url = "postgresql://user:secret@127.0.0.1:6432/db?sslmode=disable"
    params = _params(monkeypatch, url, "verify-full")
    assert params["sslmode"] == "disable"
    assert params["host"] == "127.0.0.1" and "hostaddr" not in params


def test_sslmode_in_the_url_decides_the_host_name_handling(monkeypatch):
    _resolve_to(monkeypatch, "10.255.255.7")
    off = _params(monkeypatch, URL_NAME + "?sslmode=disable", "verify-full")
    assert off["host"] == "10.255.255.7" and "hostaddr" not in off
    on = _params(monkeypatch, URL_NAME + "?sslmode=verify-full", None)
    assert on["host"] == "db.example.test" and on["hostaddr"] == "10.255.255.7"
    assert on["sslmode"] == "verify-full"


def test_no_sslmode_in_the_url_adds_no_sslmode_parameter(monkeypatch):
    assert "sslmode" not in _params(monkeypatch, URL, "verify-full")
