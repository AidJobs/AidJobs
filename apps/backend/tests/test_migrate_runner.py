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
    ]
    assert sections["held"] == ["c1_jobs_source_id_index.sql"]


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


def test_c1_index_is_held_not_active():
    """C-1: the index rides no deploy until a separate production-apply approval promotes it."""
    mod = _load()
    sections = mod.load_manifest()
    assert C1 in sections["held"]
    assert C1 not in sections["active"]
    assert C1_ROLLBACK not in sections["held"] + sections["active"] + sections["absorbed"]
    assert (HELD / C1).is_file()
    assert (HELD / C1_ROLLBACK).is_file()
    assert not (MIGRATIONS / C1).is_file()
    assert not (MIGRATIONS / C1_ROLLBACK).is_file()
    assert C1 in mod.held_files_on_disk()
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active(C1)


def test_c1_sql_builds_concurrently_outside_a_transaction_and_heals_an_invalid_leftover():
    forward = (HELD / C1).read_text(encoding="utf-8")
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
    # Not in the baseline: CI and production get it only through a later approved apply.
    assert "idx_jobs_source_id" not in baseline.split("--\n-- PostgreSQL database dump", 1)[1]
    assert "Unapplied (held; C-1" in baseline


class _FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.rowcount = 0
        self._result = []

    def execute(self, sql, params=None):
        text = " ".join(sql.split())
        self.conn.statements.append(text)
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

    def cursor(self):
        return _FakeCursor(self)

    def set_session(self, **kwargs):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def _point_runner_at_fake_db(mod, monkeypatch, conn):
    """No database: a fake connection and a psql stand-in that records each applied file."""
    ran = []
    monkeypatch.setenv("AIDJOBS_MIGRATE_DB_URL", "postgresql://migrate@127.0.0.1:5432/fake_test")
    monkeypatch.setattr(mod, "connect", lambda url: conn)
    monkeypatch.setattr(mod, "_run_psql_file", lambda url, path: ran.append(path))
    return ran


def test_deploy_apply_never_runs_the_held_c1_index(monkeypatch):
    """lightsail_deploy.sh runs migrate.py apply on every deploy; C-1 must not be among them,
    whether the database has applied nothing yet or every [active] file already."""
    mod = _load()
    active = mod.load_manifest()["active"]
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 0
    assert [p.name for p in ran] == active
    assert all(HELD not in p.parents for p in ran)
    assert C1 not in [p.name for p in ran] and C1 not in conn.rows
    ran.clear()
    assert mod.main(["apply"]) == 0
    assert ran == []
    assert C1 not in conn.rows


def test_check_passes_on_a_database_without_the_held_c1_index(monkeypatch, capsys):
    """Production after merge: every [active] file applied, C-1 never; check must exit 0."""
    mod = _load()
    manifest = mod.load_manifest()
    rows = {name: (mod._sha256(MIGRATIONS / name), "applied") for name in manifest["active"]}
    for name in manifest["absorbed"]:
        path = MIGRATIONS / name
        checksum = (mod._sha256(path) if path.is_file()
                    else hashlib.sha256(f"missing:{name}".encode()).hexdigest())
        rows[name] = (checksum, "absorbed")
    _point_runner_at_fake_db(mod, monkeypatch, _FakeConn(mod.TABLE, rows))
    assert mod.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "pending_active=[]" in out
    assert f"held on disk (non-rollback)=['{C1}']" in out
    assert "warning" not in out


def test_check_refuses_c1_listed_active_while_it_is_still_held(tmp_path, monkeypatch):
    mod = _load()
    fake = tmp_path / "manifest.txt"
    fake.write_text(f"[absorbed]\n\n[active]\n{C1}\n\n[held]\n{C1}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "MANIFEST", fake)
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["check"]) == 1
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 1
    assert ran == []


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
