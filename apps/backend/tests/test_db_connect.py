"""Connections end their open transaction before they are closed (PgBouncer can then reuse them)."""

import psycopg2
import psycopg2.extensions as ext
import pytest

from app import db_connect


class FakeConnection:
    def __init__(self, status, closed=0, fail=False):
        self.status, self.closed, self.fail, self.rolled_back = status, closed, fail, False

    def get_transaction_status(self):
        return self.status

    def rollback(self):
        if self.fail:
            raise psycopg2.OperationalError("connection lost")
        self.rolled_back = True


@pytest.mark.parametrize("status,expected", [
    (ext.TRANSACTION_STATUS_INTRANS, True),
    (ext.TRANSACTION_STATUS_INERROR, True),
    (ext.TRANSACTION_STATUS_IDLE, False),
    (ext.TRANSACTION_STATUS_ACTIVE, False),
    (ext.TRANSACTION_STATUS_UNKNOWN, False),
])
def test_only_an_open_transaction_is_rolled_back(status, expected):
    conn = FakeConnection(status)
    db_connect.end_open_transaction(conn)
    assert conn.rolled_back is expected


def test_a_closed_connection_is_left_alone():
    conn = FakeConnection(ext.TRANSACTION_STATUS_INTRANS, closed=1)
    db_connect.end_open_transaction(conn)
    assert conn.rolled_back is False


def test_a_failing_rollback_never_raises():
    db_connect.end_open_transaction(FakeConnection(ext.TRANSACTION_STATUS_INTRANS, fail=True))


def _fake_connect(monkeypatch, libpq=140000):
    seen = []
    monkeypatch.setattr(psycopg2, "connect", lambda *a, **k: seen.append((a, k)) or "connection")
    monkeypatch.setattr(psycopg2, "__libpq_version__", libpq)
    return seen


def test_install_adds_the_connection_class_once(monkeypatch):
    seen = _fake_connect(monkeypatch)
    assert db_connect.install() is True
    assert db_connect.install() is False  # a second call changes nothing

    assert psycopg2.connect("dsn", connect_timeout=5) == "connection"
    assert seen[-1] == (("dsn",), {
        "connect_timeout": 5,
        "connection_factory": db_connect.RollbackOnCloseConnection,
        "tcp_user_timeout": db_connect.TCP_USER_TIMEOUT_MS,
    })
    psycopg2.connect(host="h", port=5432)
    assert seen[-1][1]["connection_factory"] is db_connect.RollbackOnCloseConnection


def test_install_respects_a_connection_class_chosen_by_the_caller(monkeypatch):
    seen = _fake_connect(monkeypatch)
    db_connect.install()
    other = object()
    psycopg2.connect("dsn", connection_factory=other)
    psycopg2.connect("dsn", other)
    assert seen[0][1]["connection_factory"] is other
    assert seen[1][0] == ("dsn", other)
    assert "connection_factory" not in seen[1][1]


def test_install_keeps_a_timeout_the_caller_gave(monkeypatch):
    seen = _fake_connect(monkeypatch)
    db_connect.install()
    psycopg2.connect("dsn", tcp_user_timeout=1000)
    psycopg2.connect("host=h tcp_user_timeout=2000 dbname=d")
    assert seen[0][1]["tcp_user_timeout"] == 1000
    assert "tcp_user_timeout" not in seen[1][1]


def test_install_adds_no_timeout_for_an_old_libpq(monkeypatch):
    seen = _fake_connect(monkeypatch, libpq=110000)
    db_connect.install()
    psycopg2.connect("dsn")
    assert "tcp_user_timeout" not in seen[0][1]
    assert seen[0][1]["connection_factory"] is db_connect.RollbackOnCloseConnection