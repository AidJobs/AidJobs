"""End the open transaction of every database connection before it is closed.

The backend opens a connection for each database call and closes it again. psycopg2 starts a
transaction at the first statement, so a call that only reads and then closes the connection
leaves that transaction open on the server. Closing it that way is harmless on a direct
connection (PostgreSQL rolls it back), but PgBouncer cannot reuse a server connection whose
client disconnected in the middle of a transaction: it closes it, and the next call pays for a new
TLS connection to the database. Rolling back first is exactly what the server would do, and
lets PgBouncer keep the connection (13 December 2026: 6 ms instead of 44 ms per call).

install() makes psycopg2.connect return connections of RollbackOnCloseConnection unless the
caller asks for another connection class.
"""

import functools
import logging

import psycopg2
import psycopg2.extensions as ext

logger = logging.getLogger(__name__)

_OPEN = (ext.TRANSACTION_STATUS_INTRANS, ext.TRANSACTION_STATUS_INERROR)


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
        return real(*args, **kwargs)

    connect._rollback_on_close = True
    psycopg2.connect = connect
    return True
