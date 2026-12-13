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


def test_install_adds_the_connection_class_once(monkeypatch):
    seen = []

    def real(*args, **kwargs):
        seen.append((args, kwargs))
        return "connection"

    monkeypatch.setattr(psycopg2, "connect", real)
    assert db_connect.install() is True
    assert db_connect.install() is False  # a second call changes nothing
    wrapped = psycopg2.connect

    assert wrapped("dsn", connect_timeout=5) == "connection"
    assert seen[-1] == (("dsn",), {"connect_timeout": 5,
                                   "connection_factory": db_connect.RollbackOnCloseConnection})
    wrapped(host="h", port=5432)
    assert seen[-1][1]["connection_factory"] is db_connect.RollbackOnCloseConnection


def test_install_respects_a_connection_class_chosen_by_the_caller(monkeypatch):
    seen = []
    monkeypatch.setattr(psycopg2, "connect", lambda *a, **k: seen.append((a, k)))
    db_connect.install()
    other = object()
    psycopg2.connect("dsn", connection_factory=other)
    psycopg2.connect("dsn", other)
    assert seen[0][1]["connection_factory"] is other
    assert seen[1] == (("dsn", other), {})
