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
    """(URL, hostaddr) for each way CrawlerOrchestrator._get_db_conn tries (every one fails)."""
    import psycopg2

    from orchestrator import CrawlerOrchestrator

    tried = []

    def refuse(**kwargs):
        tried.append((kwargs["dsn"], kwargs.get("hostaddr")))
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
    assert tried == [(URL_NAME, "10.255.255.7"), (URL_NAME, None)]


def test_scheduler_uses_only_the_name_with_verify_full(monkeypatch):
    assert _orchestrator_urls(monkeypatch, "verify-full") == [(URL_NAME, None)]


# Connection parameters are read once (S-1): get_connection_params runs for every connection.


def _counting_lookup(monkeypatch, address="10.255.255.7"):
    lookups = []

    def lookup(host, port, *args, **kwargs):
        lookups.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    return lookups


def test_parameters_are_read_once_and_each_caller_gets_a_copy(monkeypatch):
    from app import db_config as module

    monkeypatch.setenv("AIDJOBS_DB_URL", URL)
    monkeypatch.delenv("PGSSLMODE", raising=False)
    config = DBConfig()
    parsed = []
    real = module._parse_url
    monkeypatch.setattr(module, "_parse_url", lambda url: parsed.append(1) or real(url))
    first = config.get_connection_params()
    first["connect_timeout"] = 1
    second = config.get_connection_params()
    assert parsed == [1]
    assert second == {"host": "10.255.255.1", "port": 5432, "database": "db", "user": "user",
                      "password": "secret"}


def test_a_host_name_is_looked_up_again_after_a_minute(monkeypatch):
    from app import db_config as module

    lookups = _counting_lookup(monkeypatch)
    now = [100.0]
    monkeypatch.setattr(module, "_clock", lambda: now[0])
    monkeypatch.setenv("AIDJOBS_DB_URL", URL_NAME)
    monkeypatch.delenv("PGSSLMODE", raising=False)
    config = DBConfig()
    assert config.get_connection_params()["host"] == "10.255.255.7"
    now[0] += 59
    config.get_connection_params()
    assert lookups == ["db.example.test"]
    now[0] += 1
    config.get_connection_params()
    assert lookups == ["db.example.test"] * 2


def test_a_changed_url_or_sslmode_is_read_again(monkeypatch):
    lookups = _counting_lookup(monkeypatch)
    monkeypatch.setenv("AIDJOBS_DB_URL", URL_NAME)
    monkeypatch.delenv("PGSSLMODE", raising=False)
    config = DBConfig()
    assert "hostaddr" not in config.get_connection_params()
    monkeypatch.setenv("PGSSLMODE", "verify-full")
    assert config.get_connection_params()["hostaddr"] == "10.255.255.7"
    config.db_url = URL
    assert config.get_connection_params()["host"] == "10.255.255.1"
    assert len(lookups) == 2


def test_an_unreadable_url_is_not_cached(monkeypatch, caplog):
    import logging

    monkeypatch.setenv("AIDJOBS_DB_URL", "postgresql://u:12/x@127.0.0.1:5432/db")
    config = DBConfig()
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="app.db_config"):
        assert config.get_connection_params() is None
        assert config.get_connection_params() is None
    assert sum("could not be parsed" in r.getMessage() for r in caplog.records
               if r.levelno == logging.ERROR) == 2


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
