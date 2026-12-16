"""T2-04: whether jobs.us_state and jobs.us_state_basis exist yet.

Writers skip the pair until the held migration is applied. Same savepoint probe
as contracts.d7.d7_columns_ready so a missing column does not abort the caller.
"""
from __future__ import annotations

_us_state_columns_ready: bool | None = None


def us_state_columns_ready(cursor) -> bool:
    """True when both us_state and us_state_basis exist on public.jobs."""
    global _us_state_columns_ready
    if _us_state_columns_ready is not None:
        return _us_state_columns_ready
    try:
        cursor.execute("SAVEPOINT us_state_columns_ready_check")
        try:
            cursor.execute(
                """
                SELECT COUNT(*) FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'jobs'
                  AND column_name IN ('us_state', 'us_state_basis')
                """
            )
            row = cursor.fetchone()
            if row is None:
                count = 0
            elif isinstance(row, dict):
                count = int(next(iter(row.values())) or 0)
            else:
                count = int(row[0] or 0)
            ready = count == 2
            cursor.execute("RELEASE SAVEPOINT us_state_columns_ready_check")
        except Exception:
            cursor.execute("ROLLBACK TO SAVEPOINT us_state_columns_ready_check")
            ready = False
    except Exception:
        ready = False
    _us_state_columns_ready = ready
    return ready


def reset_us_state_columns_ready_for_tests() -> None:
    global _us_state_columns_ready
    _us_state_columns_ready = None


def set_us_state_columns_ready_for_tests(ready: bool | None) -> None:
    """Pin the column-ready cache in unit tests (avoids SAVEPOINT noise on fakes)."""
    global _us_state_columns_ready
    _us_state_columns_ready = ready
