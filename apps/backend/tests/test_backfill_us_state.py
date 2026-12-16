"""T2-04 PR3: us_state backfill compute + role guards (no production write)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
BACKFILL = REPO / "apps" / "backend" / "scripts" / "backfill_us_state.py"


def _load():
    spec = importlib.util.spec_from_file_location("backfill_us_state", BACKFILL)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_compute_change_fill_clear_and_idempotent():
    bf = _load()
    row = {
        "id": 1,
        "country_iso": "US",
        "location_raw": "Oakland, CA",
        "locations": ["Oakland, CA"],
        "us_state": None,
        "us_state_basis": None,
    }
    change = bf.compute_change(row)
    assert change is not None
    assert (change["us_state"], change["us_state_basis"]) == ("CA", "location_postal")

    filled = dict(row, us_state="CA", us_state_basis="location_postal")
    assert bf.compute_change(filled) is None

    # Multi-location clears a previously stored code.
    multi = dict(
        row,
        location_raw="Oakland, CA; Austin, TX",
        locations=["Oakland, CA", "Austin, TX"],
        us_state="CA",
        us_state_basis="location_postal",
    )
    clear = bf.compute_change(multi)
    assert clear is not None
    assert clear["us_state"] is None and clear["us_state_basis"] is None

    # Non-US stays empty.
    assert (
        bf.compute_change(
            {
                "id": 2,
                "country_iso": "KE",
                "location_raw": "Nairobi",
                "locations": None,
                "us_state": None,
                "us_state_basis": None,
            }
        )
        is None
    )


def test_evaluate_rows_tally():
    bf = _load()
    rows = [
        {
            "id": 1,
            "country_iso": "US",
            "location_raw": "Austin, TX",
            "locations": None,
            "us_state": None,
            "us_state_basis": None,
        },
        {
            "id": 2,
            "country_iso": "US",
            "location_raw": "Austin, TX",
            "locations": None,
            "us_state": "TX",
            "us_state_basis": "location_postal",
        },
        {
            "id": 3,
            "country_iso": "US",
            "location_raw": "Remote",
            "locations": None,
            "us_state": "CA",
            "us_state_basis": "location_postal",
        },
    ]
    changes, tally = bf.evaluate_rows(rows)
    assert tally["scanned"] == 3
    assert tally["would_change"] == 2
    assert tally["fill"] == 1
    assert tally["clear"] == 1
    assert tally["unchanged"] == 1
    assert {c["id"] for c in changes} == {1, 3}


def test_main_dry_run_refuses_wrong_role_and_apply_refuses_readonly():
    bf = _load()

    class _Cur:
        def __init__(self, *, read_only: str, role: str, rows=None):
            self.read_only = read_only
            self.role = role
            self.rows = rows or []
            self._last = ""
            self.executed = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=None):
            self._last = sql
            self.executed.append((sql, params))

        def fetchone(self):
            if "transaction_read_only" in self._last:
                return (self.read_only,)
            if "current_user" in self._last:
                return (self.role,)
            return (None,)

        @property
        def description(self):
            return [
                ("id",),
                ("country_iso",),
                ("location_raw",),
                ("locations",),
                ("us_state",),
                ("us_state_basis",),
            ]

        def fetchall(self):
            return self.rows

    class _Conn:
        def __init__(self, cur):
            self.cur = cur
            self.committed = 0
            self.rolled = 0
            self.closed = False
            self.readonly_set = False

        def set_session(self, *, readonly=False):
            self.readonly_set = readonly

        def cursor(self):
            return self.cur

        def commit(self):
            self.committed += 1

        def rollback(self):
            self.rolled += 1

        def close(self):
            self.closed = True

    # Dry-run refuses non-readonly role.
    bad_dry = _Conn(_Cur(read_only="on", role="aidjobs_app"))
    assert (
        bf.main(
            [],
            environ={"AIDJOBS_READONLY_DB_URL": "postgresql://x"},
            connect=lambda *a, **k: bad_dry,
            out=lambda *_: None,
        )
        == 1
    )

    # Apply refuses readonly role.
    bad_apply = _Conn(_Cur(read_only="off", role="aidjobs_readonly"))
    assert (
        bf.main(
            ["--apply"],
            environ={"DATABASE_URL": "postgresql://x"},
            connect=lambda *a, **k: bad_apply,
            out=lambda *_: None,
        )
        == 1
    )

    # Happy dry-run: no UPDATE.
    rows = [
        (
            9,
            "US",
            "Denver, CO",
            None,
            None,
            None,
        )
    ]
    good = _Conn(_Cur(read_only="on", role="aidjobs_readonly", rows=rows))
    lines: list[str] = []
    assert (
        bf.main(
            ["--samples", "1"],
            environ={"AIDJOBS_READONLY_DB_URL": "postgresql://x"},
            connect=lambda *a, **k: good,
            out=lines.append,
        )
        == 0
    )
    assert good.readonly_set is True
    assert good.committed == 0
    assert good.rolled == 1
    assert any("would_change: 1" in line for line in lines)
    dry_sql = [sql for sql, _ in good.cur.executed if "SET LOCAL" not in sql]
    assert not any("UPDATE" in sql.upper() for sql in dry_sql)

    # Happy apply: UPDATEs only us_state / us_state_basis / updated_at.
    apply_cur = _Cur(read_only="off", role="aidjobs_app", rows=rows)
    apply_conn = _Conn(apply_cur)
    assert (
        bf.main(
            ["--apply", "--samples", "0"],
            environ={"AIDJOBS_APP_DB_URL": "postgresql://x"},
            connect=lambda *a, **k: apply_conn,
            out=lambda *_: None,
        )
        == 0
    )
    assert apply_conn.committed == 1
    updates = [sql for sql, _ in apply_cur.executed if sql.lstrip().upper().startswith("UPDATE")]
    assert len(updates) == 1
    set_clause = updates[0].lower().split("where", 1)[0]
    assert "us_state" in set_clause
    assert "us_state_basis" in set_clause
    assert "updated_at" in set_clause
    assert "country" not in set_clause
    assert "status" not in set_clause


def test_backfill_update_sql_touches_only_state_pair():
    bf = _load()
    sql = bf.UPDATE_SQL.lower()
    assert "us_state" in sql and "us_state_basis" in sql and "updated_at" in sql
    set_clause = sql.split("where", 1)[0]
    for forbidden in ("country", "city", "status", "location_raw", "is_remote"):
        assert forbidden not in set_clause
