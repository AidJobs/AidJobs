r"""Read-only US state dry run (T2-04 PR1).

Prints aggregates and sample ids for what read_us_state would store, beside the
current landing slug. No --apply flag. No data change. No description text.

Run through scripts/with-readonly-db.ps1, which sets AIDJOBS_READONLY_DB_URL from
the vault for this command only:

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe apps\backend\scripts\us_state_dry_run.py

It never reads an env file. It forces a read-only session and stops unless the
database confirms it and the login is aidjobs_readonly.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter
from pathlib import Path

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.landings import us_state_slug_from_location  # noqa: E402
from contracts.countries import read_us_state  # noqa: E402

URL_VARIABLE = "AIDJOBS_READONLY_DB_URL"
EXPECTED_ROLE = "aidjobs_readonly"

OPEN_JOBS_SQL = """
    SELECT j.id::text, j.country_iso, j.location_raw, j.locations
    FROM jobs j
    WHERE j.status = 'active'
      AND j.deleted_at IS NULL
"""

_TRAPS = (
    ("georgia", re.compile(r"\bgeorgia\b|, GE\b", re.I)),
    ("washington_dc", re.compile(r"\bwashington\b|\bd\.?\s*c\.?\b", re.I)),
    ("kansas_city", re.compile(r"\bkansas city\b", re.I)),
    ("portland", re.compile(r"\bportland\b", re.I)),
    ("colliding_ca_in_de_id", re.compile(r",\s*(?:CA|IN|DE|ID)\b")),
    ("remote", re.compile(r"\bremote\b", re.I)),
    ("us_prefix", re.compile(r"\bUS-[A-Za-z]{2}\b")),
)


def _locations(value) -> list:
    if isinstance(value, (list, tuple)):
        return [item for item in value if isinstance(item, str) and item.strip()]
    return []


def _multi(location: str, locations) -> bool:
    if len(_locations(locations)) > 1:
        return True
    return any(sep in location for sep in ";/|")


def _shape(location: str, multi: bool) -> str:
    if multi:
        return "multi_place"
    text = location.strip()
    if not text:
        return "blank"
    if re.search(r"\bremote\b", text, re.I):
        return "remote"
    if re.search(r"\bkansas city\b", text, re.I):
        return "kansas_city"
    if re.search(r"\bportland\b", text, re.I):
        return "portland"
    if re.search(r"\bwashington\b", text, re.I):
        return "washington"
    if re.search(r"\bgeorgia\b|, GE\b", text, re.I):
        return "georgia"
    if re.search(r",\s*(?:CA|IN|DE|ID)\b", text):
        return "colliding_code"
    if re.search(r"\bUS-[A-Za-z]{2}\b", text):
        return "us_prefix"
    return "other"


def _sample(ids: list[str], limit: int) -> str:
    if not ids:
        return "-"
    shown = ",".join(ids[:limit])
    extra = len(ids) - limit
    if extra > 0:
        return f"{shown} (+{extra})"
    return shown


def build_report(rows, *, samples: int = 5) -> list[str]:
    """Aggregates and sample ids. rows are (id, country_iso, location_raw, locations)."""
    per_state: Counter[str] = Counter()
    before_slug: Counter[str] = Counter()
    shapes: Counter[str] = Counter()
    moves = {"gained": [], "lost": [], "changed": []}
    traps = {
        name: {"jobs": 0, "resolved": 0, "unresolved": 0, "ids": []}
        for name, _pattern in _TRAPS
    }
    us_jobs = 0
    not_us = 0
    not_us_assigned = 0

    for job_id, country_iso, location_raw, locations in rows:
        location = location_raw if isinstance(location_raw, str) else ""
        multi = _multi(location, locations)
        code, _basis = read_us_state(
            country_iso,
            location,
            multi_location=multi,
        )
        iso = (country_iso or "").strip().upper()
        if iso != "US":
            not_us += 1
            if code:
                not_us_assigned += 1
            continue
        us_jobs += 1
        per_state[code or "(none)"] += 1
        slug = us_state_slug_from_location(location, iso)
        before_slug[(slug or "(none)").lower()] += 1
        before = (slug or "").upper()
        after = code or ""
        if before != after:
            if before and after:
                moves["changed"].append(str(job_id))
            elif after:
                moves["gained"].append(str(job_id))
            else:
                moves["lost"].append(str(job_id))
        if not code:
            shapes[_shape(location, multi)] += 1
        for name, pattern in _TRAPS:
            if pattern.search(location):
                bucket = traps[name]
                bucket["jobs"] += 1
                if code:
                    bucket["resolved"] += 1
                else:
                    bucket["unresolved"] += 1
                    bucket["ids"].append(str(job_id))

    lines = [
        f"open_us={us_jobs}",
        f"open_not_us={not_us}",
        f"not_us_assigned={not_us_assigned}",
        "per_us_state:",
    ]
    for code, count in sorted(per_state.items(), key=lambda item: (-item[1], item[0])):
        lines.append(f"  {code} {count}")
    lines.append("before_slug:")
    for slug, count in sorted(before_slug.items(), key=lambda item: (-item[1], item[0])):
        lines.append(f"  {slug} {count}")
    lines.append(
        "moves:"
        f" gained={len(moves['gained'])} lost={len(moves['lost'])}"
        f" changed={len(moves['changed'])}"
    )
    for kind in ("gained", "lost", "changed"):
        lines.append(f"  {kind}_ids {_sample(sorted(moves[kind]), samples)}")
    lines.append("unresolved_shapes:")
    for shape, count in sorted(shapes.items()):
        lines.append(f"  {shape} {count}")
    lines.append("traps:")
    for name, _pattern in _TRAPS:
        bucket = traps[name]
        lines.append(
            f"  {name} jobs={bucket['jobs']} resolved={bucket['resolved']}"
            f" unresolved={bucket['unresolved']}"
            f" unresolved_ids {_sample(sorted(bucket['ids']), samples)}"
        )
    return lines


def _one(cursor, sql):
    cursor.execute(sql)
    return cursor.fetchone()[0]


def main(argv: list[str] | None = None, environ=None, connect=None, out=print) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only US state dry run (T2-04). Does not write."
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=5,
        help="How many job ids to print per move or trap bucket",
    )
    args = parser.parse_args(argv)
    if args.samples < 0:
        out("samples must be >= 0")
        return 2
    environ = os.environ if environ is None else environ
    connect = psycopg2.connect if connect is None else connect
    url = environ.get(URL_VARIABLE)
    if not url:
        out(f"{URL_VARIABLE} is not set; run this through scripts/with-readonly-db.ps1")
        return 2
    try:
        conn = connect(url, connect_timeout=15, application_name="aidjobs-us-state-dry-run")
    except Exception as exc:
        out(f"could not connect ({type(exc).__name__})")
        return 1
    try:
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            read_only = _one(cur, "SHOW transaction_read_only")
            out(f"transaction_read_only: {read_only}")
            if read_only != "on":
                out("refused: the session is not read-only")
                return 1
            role = _one(cur, "SELECT current_user")
            if role != EXPECTED_ROLE:
                out(f"refused: signed in as {role}, not {EXPECTED_ROLE}")
                return 1
            cur.execute("SET statement_timeout = '30s'")
            cur.execute(OPEN_JOBS_SQL)
            rows = cur.fetchall()
        for line in build_report(rows, samples=args.samples):
            out(line)
    except Exception as exc:
        out(f"dry run failed ({type(exc).__name__})")
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
