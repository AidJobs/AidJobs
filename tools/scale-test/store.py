"""The throwaway local database: schema, synthetic rows, digest modes and change batches."""
from __future__ import annotations

import contextlib
import io
import re
from datetime import date, datetime, timedelta, timezone

import guard

MARK = "scale:"  # prefix of every canonical_hash the harness writes
TRIGGER = "r3_jobs_content_digest_trigger"
OWNER = "scale_test_owner"  # table that marks a database the harness built
COLUMNS = ("id", "source_id", "organisation_id", "org_name", "title", "location_raw",
           "country_iso", "us_state", "us_state_basis", "is_remote", "deadline", "apply_url",
           "last_seen_at", "first_seen_at", "description", "contract_type", "advert_language",
           "status", "canonical_hash")
OPEN = ("status = 'active' AND deleted_at IS NULL "
        "AND (deadline IS NULL OR deadline >= CURRENT_DATE)")


def connect(target):
    import psycopg2
    conn = psycopg2.connect(**target.params(), connect_timeout=10)
    guard.check_server_is_local(conn)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SET timezone = 'UTC'")
    return conn


def _one(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def _run(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params)


# --- schema ------------------------------------------------------------------------------------


def _active_migrations():
    section, out = None, []
    for line in (guard.REPO / "infra" / "migrations" / "manifest.txt").read_text(
            encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            section = line
        elif section == "[active]":
            out.append(line)
    return out


def _plain_sql(text: str) -> str:
    """A migration as one script for an empty database: no grants to cluster roles, no psql
    meta-commands, no CONCURRENTLY."""
    text = re.sub(r"(?im)^GRANT\b[^;]*;", "", text)
    text = re.sub(r"(?is)SELECT\s+EXISTS\s*\((?:(?!;).)*?\\gset.*?\\endif", "", text)
    return re.sub(r"(?i)INDEX\s+CONCURRENTLY", "INDEX", text)


def ensure_schema(conn, target):
    if _one(conn, "SELECT to_regclass('public.jobs')")[0] is None:
        if _one(conn, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")[0]:
            raise guard.Refused("the test database has other tables but no jobs table")
        _run(conn, (guard.REPO / "infra" / "schema_baseline.sql").read_text(encoding="utf-8"))
        _run(conn, "RESET ALL; SET timezone = 'UTC'")
        for name in _active_migrations():
            _run(conn, _plain_sql((guard.REPO / "infra" / "migrations" / name).read_text(
                encoding="utf-8")))
            _run(conn, "RESET ALL; SET timezone = 'UTC'")
        _run(conn, f"CREATE TABLE public.{OWNER} (created_at timestamptz NOT NULL DEFAULT now());"
                   f" INSERT INTO public.{OWNER} DEFAULT VALUES")
    else:
        check_marker(conn)
    if not _one(conn, "SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = %s)",
                (TRIGGER,))[0]:
        raise guard.Refused("jobs has no content_digest trigger; use an empty database")
    check_owned(conn)
    # The open-job rule compares CURRENT_DATE with the UTC day, as on production.
    _run(conn, f'ALTER DATABASE "{target.dbname}" SET timezone TO \'UTC\'')


def check_marker(conn):
    """Refuse any existing database whose schema the harness did not build."""
    if _one(conn, f"SELECT to_regclass('public.{OWNER}')")[0] is None:
        raise guard.Refused(f"the test database was not built by this harness (no {OWNER}"
                            " table); use an empty database")


def check_owned(conn):
    """Refuse a database the harness did not build, or holding any job or source it did
    not write."""
    check_marker(conn)
    foreign = _one(conn, "SELECT (SELECT count(*) FROM jobs WHERE canonical_hash NOT LIKE %s)"
                   " + (SELECT count(*) FROM sources WHERE careers_url NOT LIKE %s)",
                   (MARK + "%", "https://scale-test.example/%"))[0]
    if foreign:
        raise guard.Refused("the test database holds rows the harness did not write")


# --- rows --------------------------------------------------------------------------------------


def _cell(v):
    if v is None:
        return r"\N"
    if isinstance(v, bool):
        return "t" if v else "f"
    return (str(v).replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")
            .replace("\t", "\\t"))


def _row(job, clock, status="active", deadline=None, seen=None):
    today = date.fromisoformat(clock["today"])
    now = datetime.fromisoformat(clock["now"])
    if deadline is None and job["deadline_days"] is not None:
        deadline = today + timedelta(days=job["deadline_days"])
    if seen is None:
        seen = now - timedelta(days=job["seen_days"])
    return (job["id"], job["source_id"], job["organisation_id"], job["org_name"], job["title"],
            job["location_raw"], job["country_iso"], job["us_state"],
            "location_postal" if job["us_state"] else None, job["is_remote"],
            deadline.isoformat() if deadline else None, job["apply_url"], seen.isoformat(),
            (seen - timedelta(days=20)).isoformat(), job["description"], job["contract_type"],
            job["advert_language"], status, MARK + job["id"])


def _copy(conn, rows):
    sql = f"COPY jobs ({', '.join(COLUMNS)}) FROM STDIN"
    buf, n = io.StringIO(), 0
    with conn.cursor() as cur:
        for row in rows:
            buf.write("\t".join(map(_cell, row)) + "\n")
            n += 1
            if n % 500 == 0:
                buf.seek(0)
                cur.copy_expert(sql, buf)
                buf = io.StringIO()
        if buf.tell():
            buf.seek(0)
            cur.copy_expert(sql, buf)


def new_clock():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return {"today": now.date().isoformat(), "now": now.isoformat()}


@contextlib.contextmanager
def _without_trigger(conn):
    """Only between worker runs: a trigger change makes the next pass a full one."""
    _run(conn, f"ALTER TABLE jobs DISABLE TRIGGER {TRIGGER}")
    try:
        yield
    finally:
        _run(conn, f"ALTER TABLE jobs ENABLE TRIGGER {TRIGGER}")


def clear(conn):
    check_owned(conn)
    _run(conn, "DELETE FROM jobs; DELETE FROM sources; DELETE FROM organisations")
    _run(conn, "VACUUM jobs")


def load(conn, cat, n, clock, have=0):
    """Bring the table from the first `have` jobs to the first n, with NULL digests."""
    import shape
    from psycopg2.extras import execute_values

    if n < have:
        clear(conn)
        have = 0
    sources = cat.sources(n)
    with conn.cursor() as cur:
        execute_values(cur, "INSERT INTO organisations (id, name, slug, type, ein) VALUES %s"
                       " ON CONFLICT (id) DO NOTHING",
                       [(s["org_id"], s["org_name"], s["slug"], s["org_type"], s["ein"])
                        for s in sources])
        execute_values(cur, "INSERT INTO sources (id, org_name, careers_url, status, org_type,"
                       " organisation_id) VALUES %s ON CONFLICT (id) DO NOTHING",
                       [(s["id"], s["org_name"], f"https://scale-test.example/{s['slug']}",
                         "active", s["org_type"], s["org_id"]) for s in sources])
    with _without_trigger(conn):
        _copy(conn, (_row(j, clock) for j in cat.jobs(n, start=have)))
        # Closed rows, so the table has production's proportion of dead weight. The pass
        # never reads them, so their text is borrowed from open rows.
        want = round(n * shape.CLOSED_PER_OPEN)
        got = _one(conn, "SELECT count(*) FROM jobs WHERE status = 'expired'")[0]
        _run(conn, """
            INSERT INTO jobs (id, source_id, organisation_id, org_name, title, location_raw,
                country_iso, is_remote, deadline, apply_url, last_seen_at, description,
                status, canonical_hash)
            SELECT g.id, j.source_id, j.organisation_id, j.org_name, j.title, j.location_raw,
                j.country_iso, j.is_remote, CURRENT_DATE - 30, j.apply_url,
                now() - interval '40 days',
                CASE WHEN g.k %% 100 < %s THEN j.description END, 'expired', %s || g.id
            FROM (SELECT k, md5('closed' || k)::uuid AS id,
                         (k * 7919) %% %s AS pick FROM generate_series(%s, %s - 1) k) g
            JOIN (SELECT *, row_number() OVER (ORDER BY id) - 1 AS rn
                  FROM jobs WHERE status = 'active') j ON j.rn = g.pick
            """, (round(shape.CLOSED_WITH_DESC * 100 * 1.1), MARK, n, got, want))
    set_digests(conn, filled=False)


def set_digests(conn, filled: bool):
    if filled:
        _run(conn, "UPDATE jobs SET content_digest = '' WHERE content_digest IS NULL"
                   " AND status = 'active'")
    else:
        with _without_trigger(conn):
            _run(conn, "UPDATE jobs SET content_digest = NULL WHERE content_digest IS NOT NULL")
    _run(conn, "VACUUM (ANALYZE) jobs")
    _run(conn, "ANALYZE sources; ANALYZE organisations")


def counts(conn):
    o, null, total, size = _one(conn, f"""
        SELECT count(*) FILTER (WHERE {OPEN}),
               count(*) FILTER (WHERE {OPEN} AND content_digest IS NULL), count(*),
               pg_total_relation_size('jobs') FROM jobs""")
    return {"open": o, "null_digest": null, "rows": total, "table_mb": round(size / 1e6, 1)}


def digest_query_seconds(conn, sql, repeats=5):
    import time
    best = float("inf")
    with conn.cursor() as cur:
        for _ in range(repeats):
            t = time.perf_counter()
            cur.execute(sql)
            cur.fetchall()
            best = min(best, time.perf_counter() - t)
    return best


# --- change batches ----------------------------------------------------------------------------


def apply_batch(conn, batch, clock):
    """Write one change batch; returns what undo_batch needs."""
    now = datetime.now(timezone.utc)
    touched = [u["id"] for u in batch["update"]] + batch["expire"] + batch["reseen"]
    with conn.cursor() as cur:
        cur.execute("BEGIN")
        cur.execute("SELECT id::text, title, status, last_seen_at FROM jobs"
                    " WHERE id = ANY(%s::uuid[])", (touched,))
        before = cur.fetchall()
        for u in batch["update"]:
            cur.execute("UPDATE jobs SET title = %s, last_seen_at = %s WHERE id = %s",
                        (u["title"], now, u["id"]))
        cur.execute("UPDATE jobs SET status = 'expired' WHERE id = ANY(%s::uuid[])",
                    (batch["expire"],))
        cur.execute("UPDATE jobs SET last_seen_at = %s WHERE id = ANY(%s::uuid[])",
                    (now, batch["reseen"]))
        _copy(conn, (_row(j, clock, seen=now) for j in batch["insert"]))
        cur.execute("COMMIT")
    return {"before": before, "inserted": [j["id"] for j in batch["insert"]]}


def undo_batch(conn, undo):
    with conn.cursor() as cur:
        cur.execute("BEGIN")
        cur.execute("DELETE FROM jobs WHERE id = ANY(%s::uuid[])", (undo["inserted"],))
        for jid, title, status, seen in undo["before"]:
            cur.execute("UPDATE jobs SET title = %s, status = %s, last_seen_at = %s"
                        " WHERE id = %s", (title, status, seen, jid))
        cur.execute("COMMIT")
