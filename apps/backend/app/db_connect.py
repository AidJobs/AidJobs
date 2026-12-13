"""End the open transaction of every database connection before it is closed.

The backend opens a connection for each database call and closes it again. psycopg2 starts a
transaction at the first statement, so a call that only reads and then closes the connection
leaves that transaction open on the server. Closing it that way is harmless on a direct
connection (PostgreSQL rolls it back), but PgBouncer cannot reuse a server connection whose
client disconnected in the middle of a transaction: it closes it, and the next call pays for a new
TLS connection to the database. Rolling back first is exactly what the server would do, and
lets PgBouncer keep the connection (13 December 2026, measured on the server: a connect, query
and close took 74 ms without it, 6 ms with it, and 44 ms on a direct verified-TLS connection).

install() makes psycopg2.connect return connections of RollbackOnCloseConnection unless the
caller asks for another connection class. It also sets tcp_user_timeout (15 s) unless the caller
gave one, so the rollback in close() cannot wait for ever on a dead socket (the timeout only
counts data that was sent and not acknowledged, never the time a query takes).
"""

import functools
import logging

import psycopg2
import psycopg2.extensions as ext

logger = logging.getLogger(__name__)

_OPEN = (ext.TRANSACTION_STATUS_INTRANS, ext.TRANSACTION_STATUS_INERROR)
TCP_USER_TIMEOUT_MS = 15000
LIBPQ_WITH_TCP_USER_TIMEOUT = 120000  # libpq 12


def end_open_transaction(conn) -> None:
    """Roll back the connection's open transaction, if any. Never raises."""
    try:
        if conn.closed == 0 and conn.get_transaction_status() in _OPEN:
            conn.rollback()
    except Exception as e:  # a broken connection is closed anyway
        logger.debug("[db_connect] rollback before close skipped (%s)", type(e).__name__)


class RollbackOnCloseConnection(ext.connection):
    def close(self):
        end_open_transaction(self)
        return super().close()


def install() -> bool:
    """Wrap psycopg2.connect once. Returns True when it was installed by this call."""
    real = psycopg2.connect
    if getattr(real, "_rollback_on_close", False):
        return False

    @functools.wraps(real)
    def connect(*args, **kwargs):
        if len(args) < 2 and kwargs.get("connection_factory") is None:
            kwargs["connection_factory"] = RollbackOnCloseConnection
        given_in_dsn = bool(args) and "tcp_user_timeout" in str(args[0])
        if (psycopg2.__libpq_version__ >= LIBPQ_WITH_TCP_USER_TIMEOUT
                and "tcp_user_timeout" not in kwargs and not given_in_dsn):
            kwargs["tcp_user_timeout"] = TCP_USER_TIMEOUT_MS
        return real(*args, **kwargs)

    connect._rollback_on_close = True
    psycopg2.connect = connect
    return True
