"""T1-05 / W-70: migration manifest and runner behaviour (no production DB)."""
from __future__ import annotations

import hashlib
import importlib.util
import os
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "apps" / "backend" / "scripts" / "migrate.py"
MIGRATIONS = REPO / "infra" / "migrations"
HELD = MIGRATIONS / "held"
MANIFEST = MIGRATIONS / "manifest.txt"


def _load():
    spec = importlib.util.spec_from_file_location("aidjobs_migrate", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_manifest_has_held_gate8_and_w69_absorbed():
    mod = _load()
    sections = mod.load_manifest()
    assert "gate8_organisations.sql" not in sections["held"]
    assert "gate8_organisation_foreign_keys.sql" not in sections["held"]
    assert "t204_us_state.sql" not in sections["held"]
    assert "t204_us_state.sql" in sections["active"]
    assert "t204_us_state_rollback.sql" not in sections["held"]
    assert "t204_us_state_rollback.sql" not in sections["active"]
    assert "w69_d7_first_seen.sql" not in sections["held"]
    assert "w69_d7_first_seen.sql" in sections["absorbed"]
    assert "gate8_organisations.sql" in sections["active"]
    assert "gate8_organisation_foreign_keys.sql" in sections["active"]
    assert "t208_apply_link_health.sql" not in sections["held"]
    assert "t208_apply_link_health.sql" in sections["active"]
    assert "t208_apply_link_health_rollback.sql" not in sections["held"]
    assert "t208_apply_link_health_rollback.sql" not in sections["active"]
    assert sections["active"] == [
        "t204_us_state.sql",
        "gate8_organisations.sql",
        "gate8_organisation_foreign_keys.sql",
        "t206_consecutive_empty.sql",
        "t208_apply_link_health.sql",
        "c1_jobs_source_id_index.sql",
    ]
    assert sections["held"] == ["c3_jobs_tsv_trigger_columns.sql", "s2_safety_tables.sql"]


def test_held_gate8_on_disk_and_w69_promoted_to_migrations_root():
    assert (MIGRATIONS / "gate8_organisations.sql").is_file()
    assert not (HELD / "gate8_organisations.sql").is_file()
    assert (MIGRATIONS / "gate8_organisation_foreign_keys.sql").is_file()
    assert not (HELD / "gate8_organisation_foreign_keys.sql").is_file()
    assert (MIGRATIONS / "w69_d7_first_seen.sql").is_file()
    assert not (HELD / "w69_d7_first_seen.sql").is_file()
    assert (HELD / "w69_d7_first_seen_rollback.sql").is_file()
    assert not (HELD / "t204_us_state.sql").is_file()
    assert (MIGRATIONS / "t204_us_state.sql").is_file()
    assert (HELD / "t204_us_state_rollback.sql").is_file()
    assert not (HELD / "t208_apply_link_health.sql").is_file()
    assert (MIGRATIONS / "t208_apply_link_health.sql").is_file()
    assert (HELD / "t208_apply_link_health_rollback.sql").is_file()


def test_t208_ddl_has_no_row_writes_and_names_the_constraint():
    forward = (MIGRATIONS / "t208_apply_link_health.sql").read_text(encoding="utf-8")
    rollback = (HELD / "t208_apply_link_health_rollback.sql").read_text(encoding="utf-8")
    baseline = (REPO / "infra" / "schema_baseline.sql").read_text(encoding="utf-8")
    assert "UPDATE" not in forward.upper()
    assert "INSERT" not in forward.upper()
    assert "DELETE" not in forward.upper()
    assert "last_checked_at" in forward
    assert "link_status" in forward
    assert "jobs_link_status_ck" in forward
    assert "idx_jobs_link_status" in forward
    assert "hard_404" in forward
    assert "soft_404" in forward
    assert "inconclusive" in forward
    assert "last_seen_at" in forward
    assert "link_validations" in forward
    assert "SET LOCAL lock_timeout" in forward
    assert "DROP COLUMN IF EXISTS last_checked_at" in rollback
    assert "DROP COLUMN IF EXISTS link_status" in rollback
    assert "UPDATE" not in rollback.upper()
    assert "INSERT" not in rollback.upper()
    # Absorb later; until then CI and production get the columns from [active] DDL.
    jobs_create = baseline.split("CREATE TABLE public.jobs (", 1)[1].split(");", 1)[0]
    assert "last_checked_at" not in jobs_create
    assert "link_status" not in jobs_create


C1 = "c1_jobs_source_id_index.sql"
C1_ROLLBACK = "c1_jobs_source_id_index_rollback.sql"


def test_c1_index_is_promoted_to_active_last_and_its_rollback_stays_held():
    """C-1 promote (owner approved 27 Dec 2026): the deploy's apply builds the index once."""
    mod = _load()
    sections = mod.load_manifest()
    assert sections["active"][-1] == C1
    assert sections["active"].count(C1) == 1
    assert C1 not in sections["held"] + sections["absorbed"]
    assert C1_ROLLBACK not in sections["held"] + sections["active"] + sections["absorbed"]
    assert (MIGRATIONS / C1).is_file()
    assert not (HELD / C1).is_file()
    assert (HELD / C1_ROLLBACK).is_file()
    assert not (MIGRATIONS / C1_ROLLBACK).is_file()
    assert mod.held_files_on_disk() == [C3, S2]
    assert mod.resolve_active(C1) == MIGRATIONS / C1
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active(C1_ROLLBACK)
    with pytest.raises(SystemExit, match="refused manifest entry"):
        mod._parse_manifest(f"[active]\n{C1_ROLLBACK}\n")


def test_c1_sql_builds_concurrently_outside_a_transaction_and_heals_an_invalid_leftover():
    forward = (MIGRATIONS / C1).read_text(encoding="utf-8")
    rollback = (HELD / C1_ROLLBACK).read_text(encoding="utf-8")
    baseline = (REPO / "infra" / "schema_baseline.sql").read_text(encoding="utf-8")
    statements = re.sub(r"--[^\n]*", "", forward)
    # CONCURRENTLY refuses to run inside a transaction block; migrate.py runs psql -f bare.
    # (The DO block's BEGIN ... END is PL/pgSQL, not a transaction.)
    assert not re.search(r"^\s*(BEGIN|COMMIT|START\s+TRANSACTION)\s*;", statements, re.I | re.M)
    assert "SET LOCAL" not in statements
    assert re.search(
        r"CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_jobs_source_id\s+"
        r"ON public\.jobs \(source_id\);",
        statements,
    )
    assert "SET lock_timeout = '30s';" in statements
    # An INVALID leftover from a failed build is dropped first, then validity is asserted.
    assert "NOT i.indisvalid" in statements and "\\gset" in statements
    assert "\\if :c1_invalid_index" in statements and "\\endif" in statements
    assert "DROP INDEX CONCURRENTLY IF EXISTS public.idx_jobs_source_id;" in statements
    assert "RAISE EXCEPTION" in statements
    assert "i.indrelid = 'public.jobs'::regclass" in statements
    assert (
        "= 'CREATE INDEX idx_jobs_source_id ON public.jobs USING btree (source_id)'"
        in statements
    )
    for word in ("UPDATE ", "INSERT ", "DELETE ", "ALTER TABLE", "DROP TABLE", "TRUNCATE"):
        assert word not in statements.upper(), word
    rollback_statements = re.sub(r"--[^\n]*", "", rollback)
    assert not re.search(r"^\s*(BEGIN|COMMIT)\s*;", rollback_statements, re.I | re.M)
    assert "DROP INDEX CONCURRENTLY IF EXISTS public.idx_jobs_source_id;" in rollback_statements
    assert "CREATE" not in rollback_statements.upper()
    # Not in the baseline DDL: CI and production get it through migrate.py apply. A baseline
    # refresh that dumps the index should also move C-1 to [absorbed].
    assert "idx_jobs_source_id" not in baseline.split("--\n-- PostgreSQL database dump", 1)[1]
    assert "-- C-1: c1_jobs_source_id_index.sql is [active]" in baseline
    assert "Unapplied (held; C-1" not in baseline


C3 = "c3_jobs_tsv_trigger_columns.sql"
C3_ROLLBACK = "c3_jobs_tsv_trigger_columns_rollback.sql"
C3_COLUMNS = ("title", "org_name", "description_snippet", "mission_tags")


def test_c3_trigger_narrowing_is_held_not_active():
    """C-3: the trigger change rides no deploy until a separate production-apply approval."""
    mod = _load()
    sections = mod.load_manifest()
    assert C3 in sections["held"]
    assert C3 not in sections["active"]
    assert C3_ROLLBACK not in sections["held"] + sections["active"] + sections["absorbed"]
    assert (HELD / C3).is_file()
    assert (HELD / C3_ROLLBACK).is_file()
    assert not (MIGRATIONS / C3).is_file()
    assert not (MIGRATIONS / C3_ROLLBACK).is_file()
    assert C3 in mod.held_files_on_disk()
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active(C3)


def test_c3_sql_replaces_the_trigger_in_place_for_exactly_the_columns_the_function_reads():
    forward = (HELD / C3).read_text(encoding="utf-8")
    rollback = (HELD / C3_ROLLBACK).read_text(encoding="utf-8")
    baseline = (REPO / "infra" / "schema_baseline.sql").read_text(encoding="utf-8")
    statements = re.sub(r"--[^\n]*", "", forward)
    rollback_statements = re.sub(r"--[^\n]*", "", rollback)
    # The columns are exactly the NEW columns the baseline function reads (it writes search_tsv).
    function = baseline.split("CREATE OR REPLACE FUNCTION public.jobs_tsv_update()", 1)[1]
    function = function.split("$function$", 2)[1]
    read = set(re.findall(r"NEW\.(\w+)", function)) - {"search_tsv"}
    assert read == set(C3_COLUMNS)
    for text in (statements, rollback_statements):
        assert re.search(r"^BEGIN;", text, re.M) and re.search(r"^COMMIT;", text, re.M)
        assert "SET LOCAL lock_timeout = '5s';" in text
        # In place, under SHARE ROW EXCLUSIVE: no DROP TRIGGER (ACCESS EXCLUSIVE, and a gap).
        assert "CREATE OR REPLACE TRIGGER jobs_tsv_trigger" in text
        assert "DROP TRIGGER" not in text.upper()
        assert "FOR EACH ROW EXECUTE FUNCTION public.jobs_tsv_update();" in text
        assert "RAISE EXCEPTION" in text and "t.tgtype = 23" in text
        for word in ("UPDATE public", "UPDATE jobs", "INSERT INTO", "DELETE FROM", "ALTER TABLE",
                     "DROP TABLE", "TRUNCATE"):
            assert word not in text, word
    columns = ", ".join(C3_COLUMNS)
    assert f"BEFORE INSERT OR UPDATE OF {columns} ON public.jobs" in statements
    assert f"ARRAY{sorted(C3_COLUMNS)}".replace('"', "'") in statements
    # The function body is checked before the trigger changes: one that reads more refuses.
    assert statements.index("jobs_tsv_update()'::regprocedure") < statements.index(
        "CREATE OR REPLACE TRIGGER"
    )
    compact = "".join(function.split())
    assert compact.replace("'", "''") in statements
    assert "BEFORE INSERT OR UPDATE ON public.jobs" in rollback_statements
    assert "cardinality(t.tgattr::int2[]) = 0" in rollback_statements
    # The baseline keeps today's trigger; CI and production change only by a later apply.
    assert (
        "CREATE TRIGGER jobs_tsv_trigger BEFORE INSERT OR UPDATE ON public.jobs FOR EACH ROW"
        " EXECUTE FUNCTION public.jobs_tsv_update();" in baseline
    )
    assert "Unapplied (held; C-3" in baseline


class _FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.rowcount = 0
        self._result = []

    def execute(self, sql, params=None):
        text = " ".join(sql.split())
        self.conn.statements.append(text)
        if not self.conn.autocommit:
            self.conn.in_transaction = True  # psycopg2 opens a transaction implicitly
        if text.startswith("SELECT to_regclass"):
            self._result = [(f"public.{self.conn.table}",)]
        elif text.startswith("SELECT filename, checksum, kind"):
            self._result = [(name, checksum, kind)
                            for name, (checksum, kind) in sorted(self.conn.rows.items())]
        elif text.startswith("INSERT INTO"):
            name = params[0]
            self.rowcount = 0 if name in self.conn.rows else 1
            kind = "applied" if "'applied'" in text else "absorbed"
            self.conn.rows.setdefault(name, (params[1], kind))
        else:
            self._result = []

    def fetchone(self):
        return self._result[0]

    def fetchall(self):
        return list(self._result)


class _FakeConn:
    def __init__(self, table, rows=None):
        self.table = table
        self.rows = dict(rows or {})
        self.statements = []
        self.autocommit = False
        self.in_transaction = False
        self.psql_inside_transaction = []

    def cursor(self):
        return _FakeCursor(self)

    def set_session(self, **kwargs):
        if "autocommit" in kwargs:
            self.autocommit = kwargs["autocommit"]

    def commit(self):
        self.in_transaction = False

    def rollback(self):
        self.in_transaction = False

    def close(self):
        pass


def _point_runner_at_fake_db(mod, monkeypatch, conn):
    """No database: a fake connection and a psql stand-in that records each applied file.
    CREATE INDEX CONCURRENTLY waits for every older transaction, the runner's own included,
    so the stand-in records any file psql would run while the runner holds one open."""
    ran = []

    def psql_stand_in(url, path):
        if conn.in_transaction:
            conn.psql_inside_transaction.append(path.name)
        ran.append(path)

    monkeypatch.setenv("AIDJOBS_MIGRATE_DB_URL", "postgresql://migrate@127.0.0.1:5432/fake_test")
    monkeypatch.setattr(mod, "connect", lambda url: conn)
    monkeypatch.setattr(mod, "_run_psql_file", psql_stand_in)
    return ran


def _production_rows(mod, *, without=()):
    """Tracking rows as production has them: every absorbed and [active] file except `without`."""
    manifest = mod.load_manifest()
    rows = {
        name: (mod._sha256(MIGRATIONS / name), "applied")
        for name in manifest["active"]
        if name not in without
    }
    for name in manifest["absorbed"]:
        path = MIGRATIONS / name
        checksum = (mod._sha256(path) if path.is_file()
                    else hashlib.sha256(f"missing:{name}".encode()).hexdigest())
        rows[name] = (checksum, "absorbed")
    return rows


def test_deploy_apply_runs_c1_once_last_then_skips_it(monkeypatch, capsys):
    """lightsail_deploy.sh runs migrate.py apply on every deploy: a fresh database gets every
    [active] file in order with C-1 last; the next deploy applies nothing."""
    mod = _load()
    active = mod.load_manifest()["active"]
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 0
    assert [p.name for p in ran] == active
    assert ran[-1] == MIGRATIONS / C1
    assert conn.psql_inside_transaction == []
    assert all(HELD not in p.parents for p in ran)
    assert conn.rows[C1] == (mod._sha256(MIGRATIONS / C1), "applied")
    assert C1_ROLLBACK not in conn.rows
    ran.clear()
    capsys.readouterr()
    assert mod.main(["apply"]) == 0
    assert ran == []
    assert f"skip already applied: {C1}" in capsys.readouterr().out


def test_deploy_apply_never_runs_the_held_c3_trigger_change(monkeypatch):
    """lightsail_deploy.sh runs migrate.py apply on every deploy; C-3 must not be among them,
    whether the database has applied nothing yet or every [active] file already."""
    mod = _load()
    active = mod.load_manifest()["active"]
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 0
    assert [p.name for p in ran] == active
    assert all(HELD not in p.parents for p in ran)
    assert C3 not in [p.name for p in ran] and C3 not in conn.rows
    ran.clear()
    assert mod.main(["apply"]) == 0
    assert ran == []
    assert C3 not in conn.rows


def test_the_merge_deploy_applies_only_c1_on_production_then_check_is_clean(
    monkeypatch, capsys
):
    """Production at merge: every other [active] file already applied. The deploy's apply runs
    C-1 alone (the log lines the live check looks for), check is clean, a re-deploy skips it."""
    mod = _load()
    conn = _FakeConn(mod.TABLE, _production_rows(mod, without={C1}))
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["check"]) == 1  # before the deploy's apply: C-1 is pending
    assert f"pending_active=['{C1}']" in capsys.readouterr().out
    assert mod.main(["apply"]) == 0
    assert ran == [MIGRATIONS / C1]
    assert conn.psql_inside_transaction == []  # applied_rows' SELECT was committed first
    out = capsys.readouterr().out
    assert f"\napply {C1}\nok {C1}\n" in out
    assert out.count("\napply ") == 1
    assert conn.rows[C1] == (mod._sha256(MIGRATIONS / C1), "applied")
    assert mod.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "pending_active=[]" in out
    assert f"held on disk (non-rollback)=['{C3}', '{S2}']" in out
    assert "warning" not in out
    ran.clear()
    assert mod.main(["apply"]) == 0
    assert ran == []


def test_a_failed_c1_build_stops_the_deploy_and_records_nothing(monkeypatch, capsys):
    """If psql fails (e.g. lock_timeout), apply exits non-zero so lightsail_deploy.sh stops
    before the restart; no tracking row is written, so the next deploy retries the file."""
    mod = _load()
    conn = _FakeConn(mod.TABLE, _production_rows(mod, without={C1}))
    _point_runner_at_fake_db(mod, monkeypatch, conn)

    def failing_psql(url, path):
        raise SystemExit(f"psql failed for {path.name} (exit 3)")

    monkeypatch.setattr(mod, "_run_psql_file", failing_psql)
    with pytest.raises(SystemExit, match=f"psql failed for {C1}") as failed:
        mod.main(["apply"])
    assert failed.value.code not in (0, 2, None)  # deploy treats 2 as "URL unset, skipped"
    assert C1 not in conn.rows
    capsys.readouterr()
    assert mod.main(["check"]) == 1
    assert f"pending_active=['{C1}']" in capsys.readouterr().out


def test_runner_refuses_c1_while_a_copy_sits_under_held(tmp_path, monkeypatch):
    """The held guard still works for C-1's name: listed [active] with a copy under held/,
    check and apply both refuse and nothing runs."""
    mod = _load()
    held = tmp_path / "held"
    held.mkdir()
    (held / C1).write_text("-- decoy\n", encoding="utf-8")
    monkeypatch.setattr(mod, "HELD_DIR", held)
    fake = tmp_path / "manifest.txt"
    fake.write_text(f"[absorbed]\n\n[active]\n{C1}\n\n[held]\n{C1}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "MANIFEST", fake)
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["check"]) == 1
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 1
    assert ran == []
    assert conn.rows == {}


def test_check_and_apply_refuse_c3_listed_active_while_it_is_still_held(tmp_path, monkeypatch):
    mod = _load()
    fake = tmp_path / "manifest.txt"
    fake.write_text(f"[absorbed]\n\n[active]\n{C3}\n\n[held]\n{C3}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "MANIFEST", fake)
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["check"]) == 1
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 1
    assert ran == []


S2 = "s2_safety_tables.sql"
S2_ROLLBACK = "s2_safety_tables_rollback.sql"
S2_TABLES = ("scheduler_lease", "catalogue_signals", "crawl_requests")


def _sql_statements(path: Path) -> str:
    return re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8"))


def test_s2_tables_are_held_not_active():
    """S-2: the three tables ride no deploy until a separate production-apply approval."""
    mod = _load()
    sections = mod.load_manifest()
    assert S2 in sections["held"]
    assert S2 not in sections["active"] + sections["absorbed"]
    assert S2_ROLLBACK not in sections["held"] + sections["active"] + sections["absorbed"]
    assert (HELD / S2).is_file()
    assert (HELD / S2_ROLLBACK).is_file()
    assert not (MIGRATIONS / S2).is_file()
    assert not (MIGRATIONS / S2_ROLLBACK).is_file()
    assert S2 in mod.held_files_on_disk()
    assert S2_ROLLBACK not in mod.held_files_on_disk()
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active(S2)
    assert f"`{S2}`" in (HELD / "README.md").read_text(encoding="utf-8")


def test_s2_sql_creates_three_empty_tables_in_one_transaction_and_writes_no_rows():
    forward = _sql_statements(HELD / S2)
    rollback = _sql_statements(HELD / S2_ROLLBACK)
    baseline = (REPO / "infra" / "schema_baseline.sql").read_text(encoding="utf-8")
    assert re.match(r"\s*BEGIN;", forward) and forward.rstrip().endswith("COMMIT;")
    assert "SET LOCAL lock_timeout = '5s';" in forward
    created = re.findall(r"CREATE TABLE IF NOT EXISTS public\.(\w+) \(", forward)
    assert created == list(S2_TABLES)
    assert len(re.findall(r"CREATE TABLE", forward)) == 3
    for index in re.findall(r"CREATE (?:UNIQUE )?INDEX (\S+ \S+ \S+ \S+)", forward):
        assert index.startswith("IF NOT EXISTS "), index
    # Additive only: no row writes and no change to an existing table.
    for word in ("INSERT ", "UPDATE ", "DELETE ", "TRUNCATE", "ALTER TABLE", "DROP "):
        hits = [s for s in forward.split(";") if word in s.upper()]
        allowed = [s for s in hits if re.search(r"\bGRANT\b|\bON DELETE\b", s, re.I)]
        assert hits == allowed, (word, hits)
    # Keys are UUIDs: no sequence (02_grants.sql grants none).
    for refused in ("SERIAL", "IDENTITY", "SEQUENCE"):
        assert refused not in forward.upper(), refused
    assert forward.count("PRIMARY KEY DEFAULT gen_random_uuid()") == 2
    # The source foreign keys, and why each delete rule (see the file's comments).
    assert "source_id uuid REFERENCES public.sources (id) ON DELETE SET NULL" in forward
    assert "source_id uuid NOT NULL REFERENCES public.sources (id) ON DELETE CASCADE" in forward
    assert forward.count("REFERENCES public.crawl_logs (id) ON DELETE SET NULL") == 2
    # Deleting a source deletes its crawl_logs rows, which looks up both run_id columns.
    for table in ("catalogue_signals", "crawl_requests"):
        assert re.search(
            rf"CREATE INDEX IF NOT EXISTS idx_{table}_run_id\s+ON public\.{table} \(run_id\)"
            r"\s+WHERE run_id IS NOT NULL;", forward), table
    # A database clock stepped back must not fail every renewal: only renewed_at < expires_at
    # (both from one statement's now()) is checked.
    assert "renewed_at < expires_at" in forward and "acquired_at <= renewed_at" not in forward
    # A same-named table of another shape (column names or types) makes the apply fail instead
    # of passing quietly.
    assert "RAISE EXCEPTION" in forward and "format_type(" in forward
    for column in ('"holder_pid integer"', '"expired_ids uuid[]"', '"changed boolean"',
                   '"expires_at timestamp with time zone"', '"source_id uuid"'):
        assert column in forward, column
    # Grants as 02_grants.sql grants a table the backend reads and writes.
    for table in S2_TABLES:
        assert (f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table} TO aidjobs_app;"
                in forward)
        assert f"GRANT SELECT ON TABLE public.{table} TO aidjobs_readonly;" in forward
    assert forward.count("GRANT ") == 6
    assert re.match(r"\s*BEGIN;", rollback) and rollback.rstrip().endswith("COMMIT;")
    assert re.findall(r"DROP TABLE IF EXISTS public\.(\w+);", rollback) == list(
        reversed(S2_TABLES)
    )
    assert "CREATE" not in rollback.upper()
    # Not in the baseline's DDL: CI and production get the tables only through a later apply.
    dump = baseline.split("--\n-- PostgreSQL database dump", 1)[1]
    for table in S2_TABLES:
        assert table not in dump
    header = baseline.split("--\n-- PostgreSQL database dump", 1)[0]
    assert (
        "Unapplied (held; S-2 needs its own production-apply approval): s2_safety_tables.sql"
        in header
    )


def test_the_s2_apply_notes_say_who_applies_it_when_and_what_follows():
    """The lease loop ends for good when it finds no table, the migrate login lacks REFERENCES,
    the foreign keys lock writes briefly, and a re-run of 02_grants.sql before the promote
    would revoke the lease's grants."""
    header = (HELD / S2).read_text(encoding="utf-8").split("BEGIN;", 1)[0]
    readme = (HELD / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if f"`{S2}`" in line)
    for text in (header, row):
        flat = " ".join(text.replace("--", " ").split())
        for phrase in ("restart the backend service", "crawl_scheduler", "master database user",
                       "aidjobs_migrate", "REFERENCES", "quiet time", "02_grants.sql",
                       "stop crawling"):
            assert phrase in flat, (phrase, text[:80])


def test_deploy_apply_never_runs_the_held_s2_tables(monkeypatch):
    """lightsail_deploy.sh runs migrate.py apply on every deploy; S-2 must not be among them."""
    mod = _load()
    active = mod.load_manifest()["active"]
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 0
    assert [p.name for p in ran] == active
    assert S2 not in [p.name for p in ran] and S2 not in conn.rows
    assert not any(S2_ROLLBACK in s or S2 in s for s in conn.statements)
    ran.clear()
    assert mod.main(["apply"]) == 0
    assert ran == [] and S2 not in conn.rows


def test_check_refuses_s2_listed_active_while_it_is_still_held(tmp_path, monkeypatch):
    mod = _load()
    fake = tmp_path / "manifest.txt"
    fake.write_text(f"[absorbed]\n\n[active]\n{S2}\n\n[held]\n{S2}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "MANIFEST", fake)
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["check"]) == 1
    ran = _point_runner_at_fake_db(mod, monkeypatch, _FakeConn(mod.TABLE))
    assert mod.main(["apply"]) == 1
    assert ran == []
    with pytest.raises(SystemExit, match="refused"):
        mod._parse_manifest(f"[active]\n{S2_ROLLBACK}\n")


def test_absorbed_list_matches_baseline_header_names():
    mod = _load()
    absorbed = set(mod.load_manifest()["absorbed"])
    assert (REPO / "infra" / "schema_baseline.sql").is_file()
    # Every absorbed name that still exists as a file should be under migrations/
    for name in absorbed:
        if name == "migration_fix_sources_table.sql":
            continue  # legacy name; file may live at infra/ root
        path = MIGRATIONS / name
        assert path.is_file() or (REPO / "infra" / name).is_file(), name
    assert "w39_crawl_health_mail.sql" in absorbed
    assert "w69_d7_first_seen.sql" in absorbed


def _load_baseline_postprocess():
    path = REPO / "scripts" / "_postprocess_schema_baseline.py"
    spec = importlib.util.spec_from_file_location("aidjobs_baseline_postprocess", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_baseline_refresh_header_names_the_manifests_held_and_absorbed_files():
    """The next baseline refresh writes its header from the manifest, so promoted files
    (Gate 8, C-1) are never again listed as unapplied."""
    post = _load_baseline_postprocess()
    sections = _load().load_manifest()
    assert post.UNAPPLIED == sections["held"] == [C3, S2]
    assert post.ABSORBED == sections["absorbed"]
    assert post.held_from_manifest(
        "# x\n[absorbed]\na.sql\n[active]\nb.sql\n\n[held]\nc.sql\nd.sql\n"
    ) == ["c.sql", "d.sql"]
    raw = (
        "CREATE OR REPLACE FUNCTION public.jobs_tsv_update() RETURNS trigger\n"
        " LANGUAGE plpgsql AS $function$ BEGIN RETURN NEW; END\n$function$;\n\n"
        "CREATE TABLE public.jobs (id uuid);\n\n"
        "CREATE TRIGGER jobs_tsv_trigger BEFORE INSERT ON public.jobs"
        " FOR EACH ROW EXECUTE FUNCTION public.jobs_tsv_update();\n"
    )
    out = post.clean(raw)
    post.validate(out)
    header = out.split("\n\n", 1)[0]
    assert "w69_d7_first_seen.sql" in header
    assert f"-- Unapplied (held): {C3}, {S2}\n" in header
    for name in ("gate8_organisations.sql", "gate8_organisation_foreign_keys.sql", C1):
        assert name not in header
    post.UNAPPLIED = ["c9_example.sql"]  # a module loaded for this test only
    assert "-- Unapplied (held): c9_example.sql\n" in post.clean(raw)


def test_check_without_url_and_pending_active_fails_closed(tmp_path, monkeypatch):
    """Pending [active] with no migrate URL must fail closed (do not merge before gate B)."""
    mod = _load()
    fake = tmp_path / "manifest.txt"
    fake.write_text(
        "[absorbed]\n\n[active]\nw69_d7_first_seen.sql\n\n[held]\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "MANIFEST", fake)
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["check"]) == 1


def test_check_without_url_and_empty_active_is_ok(tmp_path, monkeypatch):
    mod = _load()
    fake = tmp_path / "manifest.txt"
    fake.write_text(
        "[absorbed]\n\n[active]\n\n[held]\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "MANIFEST", fake)
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["check"]) == 0


def test_check_refuses_active_entry_that_is_held(tmp_path, monkeypatch):
    mod = _load()
    # Temporarily point module at a fake manifest with w69 in active
    fake = tmp_path / "manifest.txt"
    fake.write_text(
        "[absorbed]\n\n[active]\nw69_d7_first_seen.sql\n\n[held]\n"
        "w69_d7_first_seen.sql\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "MANIFEST", fake)
    # Also put a decoy under migrations root so resolve would otherwise work —
    # held file exists; active+held same name must refuse.
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["check"]) == 1


def test_apply_refuses_without_url(monkeypatch):
    mod = _load()
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["apply"]) == 2


def test_resolve_active_refuses_missing_file_and_finds_promoted_fk():
    mod = _load()
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active("does_not_exist_gate8_fk.sql")
    assert mod.resolve_active("gate8_organisation_foreign_keys.sql") == (
        MIGRATIONS / "gate8_organisation_foreign_keys.sql"
    )
    assert (MIGRATIONS / "gate8_organisations.sql").is_file()
    assert not (HELD / "gate8_organisation_foreign_keys.sql").is_file()


def test_checksum_stable():
    mod = _load()
    path = MIGRATIONS / "w52_sources_status_check.sql"
    a = mod._sha256(path)
    b = hashlib.sha256(path.read_bytes()).hexdigest()
    assert a == b and len(a) == 64


def test_lightsail_deploy_applies_before_check():
    """W-72 follow-up: first-time bootstrap must not abort on pre-apply check."""
    deploy = REPO / "apps" / "backend" / "scripts" / "lightsail_deploy.sh"
    text = deploy.read_text(encoding="utf-8")
    apply_at = text.find("python scripts/migrate.py apply")
    check_at = text.find("python scripts/migrate.py check")
    assert apply_at != -1 and check_at != -1
    assert apply_at < check_at, "deploy must apply then check (not check then apply)"
    # No resurrected pre-apply check: only one migrate check, after apply.
    assert text.count("python scripts/migrate.py check") == 1
    assert text.count("python scripts/migrate.py apply") == 1


@pytest.mark.parametrize(
    "bad",
    ["held/x.sql", "foo_rollback.sql", "../secret.sql"],
)
def test_manifest_parser_refuses_bad_entries(bad):
    mod = _load()
    with pytest.raises(SystemExit):
        mod._parse_manifest(f"[active]\n{bad}\n")


def test_psql_applies_multi_statement_file(tmp_path):
    """Regression: migrations use BEGIN/COMMIT; runner must not use a single execute()."""
    mod = _load()
    if not mod._find_psql():
        pytest.skip("psql not available")
    url = os.environ.get("TEST_ADMIN_DATABASE_URL") or os.environ.get("AIDJOBS_MIGRATE_DB_URL")
    if not url:
        pytest.skip("no local admin URL")
    sql = tmp_path / "multi.sql"
    sql.write_text(
        "BEGIN;\n"
        "CREATE TABLE IF NOT EXISTS public.aidjobs_migrate_probe (id int PRIMARY KEY);\n"
        "INSERT INTO public.aidjobs_migrate_probe (id) VALUES (1) ON CONFLICT DO NOTHING;\n"
        "COMMIT;\n",
        encoding="utf-8",
    )
    mod._run_psql_file(url, sql)
    import psycopg2

    conn = psycopg2.connect(url)
    try:
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM public.aidjobs_migrate_probe")
        assert cur.fetchone()[0] >= 1
        cur.execute("DROP TABLE public.aidjobs_migrate_probe")
        conn.commit()
    finally:
        conn.close()
