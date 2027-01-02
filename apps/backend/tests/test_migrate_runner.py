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
        "s2_safety_tables.sql",
        "c3_jobs_tsv_trigger_columns.sql",
        "r3_jobs_content_digest.sql",
        "pjc_job_check.sql",
        "lp_lasting_pause.sql",
    ]
    assert sections["held"] == []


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
S2 = "s2_safety_tables.sql"
S2_ROLLBACK = "s2_safety_tables_rollback.sql"
S2_TABLES = ("scheduler_lease", "catalogue_signals", "crawl_requests")
C3 = "c3_jobs_tsv_trigger_columns.sql"
C3_ROLLBACK = "c3_jobs_tsv_trigger_columns_rollback.sql"
C3_COLUMNS = ("title", "org_name", "description_snippet", "mission_tags")
R3 = "r3_jobs_content_digest.sql"
R3_ROLLBACK = "r3_jobs_content_digest_rollback.sql"
PJC = "pjc_job_check.sql"
PJC_ROLLBACK = "pjc_job_check_rollback.sql"
LP = "lp_lasting_pause.sql"
LP_ROLLBACK = "lp_lasting_pause_rollback.sql"
# The forward file exactly as #627 reviewed and tested it (held); the promote only moves it.
C3_SHA256 = "48d6bd99853ca5ae2dd8438e84460444f1ee9d64158743da4bce06f68f102163"
# Its statements with comments removed: a header-comment edit must leave this unchanged.
C3_STATEMENTS_SHA256 = "66c5d482fdd85a685627cfcb4a9984622226349afd689d8f2d047363013e4ad9"
# The forward file exactly as #643 reviewed and tested it (held); the promote only moves it.
R3_SHA256 = "fcd218c8ad0c11ffde0bb1e90da8999b3e0db8cd51b5f919d122443a866de60b"
R3_STATEMENTS_SHA256 = "dd6b08c73f9cc003c5acb824fab08054600755878797a2da74fbed587dcf8dec"
# The forward file exactly as the held per-job check reviewed and tested it; the promote only
# moves it.
PJC_SHA256 = "fcab11d6f433bbb61f365e5cfdddaa74f3cb5d032c49a3b3e721b53e8a0e4a91"
PJC_STATEMENTS_SHA256 = "3647bffe16084380d31a446cfdf95adfff5a83b950ff58f9e3f3d2c920a66f7c"


def _statements_sha256(path: Path) -> str:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(re.sub(r"--[^\n]*", "", text).encode("utf-8")).hexdigest()


def test_c1_index_is_promoted_to_active_and_its_rollback_stays_held():
    """C-1 promote (#626, applied 27 Dec 2026): the deploy's apply built the index once.
    S-2's promote (#633) and C-3's are listed after it."""
    mod = _load()
    sections = mod.load_manifest()
    assert sections["active"].index(C1) < sections["active"].index(C3)
    assert sections["active"].count(C1) == 1
    assert C1 not in sections["held"] + sections["absorbed"]
    assert C1_ROLLBACK not in sections["held"] + sections["active"] + sections["absorbed"]
    assert (MIGRATIONS / C1).is_file()
    assert not (HELD / C1).is_file()
    assert (HELD / C1_ROLLBACK).is_file()
    assert not (MIGRATIONS / C1_ROLLBACK).is_file()
    assert C1 not in mod.held_files_on_disk()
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


def test_c3_trigger_narrowing_is_promoted_to_active_last_and_its_rollback_stays_held():
    """C-3 promote (owner approved 27 Dec 2026): the deploy's apply narrows the trigger once.
    R-3's promote and the per-job check are listed after it."""
    mod = _load()
    sections = mod.load_manifest()
    assert sections["active"][-4:] == [C3, R3, PJC, LP]
    assert sections["active"].count(C3) == 1
    assert C3 not in sections["held"] + sections["absorbed"]
    assert C3_ROLLBACK not in sections["held"] + sections["active"] + sections["absorbed"]
    assert (MIGRATIONS / C3).is_file()
    assert not (HELD / C3).is_file()
    assert (HELD / C3_ROLLBACK).is_file()
    assert not (MIGRATIONS / C3_ROLLBACK).is_file()
    assert mod._sha256(MIGRATIONS / C3) == C3_SHA256
    assert _statements_sha256(MIGRATIONS / C3) == C3_STATEMENTS_SHA256
    assert C3 not in mod.held_files_on_disk()
    assert mod.resolve_active(C3) == MIGRATIONS / C3
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active(C3_ROLLBACK)
    with pytest.raises(SystemExit, match="refused manifest entry"):
        mod._parse_manifest(f"[active]\n{C3_ROLLBACK}\n")


def test_c3_sql_replaces_the_trigger_in_place_for_exactly_the_columns_the_function_reads():
    forward = (MIGRATIONS / C3).read_text(encoding="utf-8")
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
    # The baseline DDL keeps the trigger on every UPDATE; CI and production narrow it through
    # migrate.py apply. A refresh that dumps the narrowed trigger makes a re-apply a no-op.
    assert (
        "CREATE TRIGGER jobs_tsv_trigger BEFORE INSERT OR UPDATE ON public.jobs FOR EACH ROW"
        " EXECUTE FUNCTION public.jobs_tsv_update();" in baseline
    )
    assert "-- C-3: c3_jobs_tsv_trigger_columns.sql is [active]" in baseline
    assert "Unapplied (held; C-3" not in baseline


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


def test_deploy_apply_runs_c1_then_c3_once_last_then_skips_them(monkeypatch, capsys):
    """lightsail_deploy.sh runs migrate.py apply on every deploy: a fresh database gets every
    [active] file in order with C-1, S-2, C-3, then R-3 last; the next deploy applies nothing."""
    mod = _load()
    active = mod.load_manifest()["active"]
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 0
    assert [p.name for p in ran] == active
    assert ran[-6:] == [
        MIGRATIONS / C1, MIGRATIONS / S2, MIGRATIONS / C3, MIGRATIONS / R3, MIGRATIONS / PJC,
        MIGRATIONS / LP]
    assert conn.psql_inside_transaction == []
    assert all(HELD not in p.parents for p in ran)
    assert conn.rows[C1] == (mod._sha256(MIGRATIONS / C1), "applied")
    assert conn.rows[C3] == (C3_SHA256, "applied")
    assert C1_ROLLBACK not in conn.rows and C3_ROLLBACK not in conn.rows
    ran.clear()
    capsys.readouterr()
    assert mod.main(["apply"]) == 0
    assert ran == []
    out = capsys.readouterr().out
    assert f"skip already applied: {C1}" in out
    assert f"skip already applied: {C3}" in out
    assert f"skip already applied: {R3}" in out
    assert f"skip already applied: {PJC}" in out
    assert out.endswith(f"skip already applied: {LP}\n")


@pytest.mark.parametrize("name", [C1, C3, R3, PJC, LP])
def test_the_merge_deploy_applies_only_the_promoted_file_on_production_then_check_is_clean(
    name, monkeypatch, capsys
):
    """Every other [active] file already applied; the deploy's apply runs only the missing one
    (the per-job check at this merge; the C-1, C-3 and R-3 cases are kept from their promotes),
    prints the log lines the live check looks for, check is clean, a re-deploy skips it."""
    mod = _load()
    conn = _FakeConn(mod.TABLE, _production_rows(mod, without={name}))
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["check"]) == 1  # before the deploy's apply: the file is pending
    assert f"pending_active=['{name}']" in capsys.readouterr().out
    assert mod.main(["apply"]) == 0
    assert ran == [MIGRATIONS / name]
    assert conn.psql_inside_transaction == []  # applied_rows' SELECT was committed first
    out = capsys.readouterr().out
    assert f"\napply {name}\nok {name}\n" in out
    assert out.count("\napply ") == 1
    assert conn.rows[name] == (mod._sha256(MIGRATIONS / name), "applied")
    assert mod.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "pending_active=[]" in out
    assert "held on disk (non-rollback)=[]" in out
    assert "warning" not in out
    ran.clear()
    assert mod.main(["apply"]) == 0
    assert ran == []


def test_a_failed_c1_build_stops_the_deploy_before_s2_and_records_nothing(monkeypatch, capsys):
    """If psql fails (e.g. lock_timeout), apply exits non-zero so lightsail_deploy.sh stops
    before the restart; no tracking row is written, so the next deploy retries the file. Had
    C-1 never been applied, the S-2 merge's deploy would retry it first and, on failure, not
    reach S-2."""
    mod = _load()
    conn = _FakeConn(mod.TABLE, _production_rows(mod, without={C1, S2}))
    _point_runner_at_fake_db(mod, monkeypatch, conn)
    tried = []

    def failing_psql(url, path):
        tried.append(path.name)
        raise SystemExit(f"psql failed for {path.name} (exit 3)")

    monkeypatch.setattr(mod, "_run_psql_file", failing_psql)
    with pytest.raises(SystemExit, match=f"psql failed for {C1}") as failed:
        mod.main(["apply"])
    assert failed.value.code not in (0, 2, None)  # deploy treats 2 as "URL unset, skipped"
    assert tried == [C1]
    assert C1 not in conn.rows and S2 not in conn.rows
    capsys.readouterr()
    assert mod.main(["check"]) == 1
    assert f"pending_active=['{C1}', '{S2}']" in capsys.readouterr().out


@pytest.mark.parametrize("name", [C1, C3, R3])
def test_a_failed_apply_stops_the_deploy_and_records_nothing(name, monkeypatch, capsys):
    """If psql fails (C-1: an index build past its lock_timeout; C-3 and R-3: the 5 s
    lock_timeout or a guard, rolled back), apply exits non-zero so lightsail_deploy.sh stops
    before the restart; no tracking row is written, so the next deploy retries the file."""
    mod = _load()
    conn = _FakeConn(mod.TABLE, _production_rows(mod, without={name}))
    _point_runner_at_fake_db(mod, monkeypatch, conn)

    def failing_psql(url, path):
        raise SystemExit(f"psql failed for {path.name} (exit 3)")

    monkeypatch.setattr(mod, "_run_psql_file", failing_psql)
    with pytest.raises(SystemExit, match=f"psql failed for {name}") as failed:
        mod.main(["apply"])
    assert failed.value.code not in (0, 2, None)  # deploy treats 2 as "URL unset, skipped"
    assert name not in conn.rows
    capsys.readouterr()
    assert mod.main(["check"]) == 1
    assert f"pending_active=['{name}']" in capsys.readouterr().out


@pytest.mark.parametrize("name", [C1, S2, C3, R3, PJC])
def test_runner_refuses_a_promoted_file_while_a_copy_sits_under_held(
    name, tmp_path, monkeypatch, capsys
):
    """The held guard still works for each promoted name: listed [active] with a copy under
    held/, check and apply both refuse and nothing runs."""
    mod = _load()
    held = tmp_path / "held"
    held.mkdir()
    (held / name).write_text("-- decoy\n", encoding="utf-8")
    monkeypatch.setattr(mod, "HELD_DIR", held)
    fake = tmp_path / "manifest.txt"
    fake.write_text(f"[absorbed]\n\n[active]\n{name}\n\n[held]\n{name}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "MANIFEST", fake)
    monkeypatch.delenv("AIDJOBS_MIGRATE_DB_URL", raising=False)
    assert mod.main(["check"]) == 1
    assert f"refused: active entry is held: {name}" in capsys.readouterr().err
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 1
    assert f"refused: will not apply held migration {name}" in capsys.readouterr().err
    assert ran == []
    assert conn.rows == {}


def _sql_statements(path: Path) -> str:
    return re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8"))


def test_s2_tables_are_promoted_to_active_last_and_their_rollback_stays_held():
    """S-2 promote (owner approved 27 Dec 2026): the deploy's apply creates the three tables
    once; the rollback is never applied by the runner."""
    mod = _load()
    sections = mod.load_manifest()
    assert sections["active"][-5:] == [S2, C3, R3, PJC, LP]
    assert sections["active"].count(S2) == 1
    assert S2 not in sections["held"] + sections["absorbed"]
    assert S2_ROLLBACK not in sections["held"] + sections["active"] + sections["absorbed"]
    assert (MIGRATIONS / S2).is_file()
    assert not (HELD / S2).is_file()
    assert (HELD / S2_ROLLBACK).is_file()
    assert not (MIGRATIONS / S2_ROLLBACK).is_file()
    assert mod.held_files_on_disk() == []
    assert mod.resolve_active(S2) == MIGRATIONS / S2
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active(S2_ROLLBACK)
    with pytest.raises(SystemExit, match="refused manifest entry"):
        mod._parse_manifest(f"[active]\n{S2_ROLLBACK}\n")
    readme = (HELD / "README.md").read_text(encoding="utf-8")
    assert f"`{S2_ROLLBACK}`" in readme
    assert f"`{S2}` /" not in readme  # no longer a held row


def test_s2_sql_creates_three_empty_tables_in_one_transaction_and_writes_no_rows():
    forward = _sql_statements(MIGRATIONS / S2)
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
    # Not in the baseline's DDL: CI and production get the tables through migrate.py apply. A
    # baseline refresh that dumps them should also move S-2 to [absorbed].
    dump = baseline.split("--\n-- PostgreSQL database dump", 1)[1]
    for table in S2_TABLES:
        assert table not in dump
    header = baseline.split("--\n-- PostgreSQL database dump", 1)[0]
    assert "-- S-2: s2_safety_tables.sql is [active]" in header
    assert "Unapplied (held; S-2" not in header


def test_the_s2_apply_notes_say_who_applies_it_when_and_what_follows():
    """The lease loop looks for the table once at startup, the migrate login lacks REFERENCES,
    the foreign keys lock writes briefly, and 02_grants.sql lists the three tables."""
    header = (MIGRATIONS / S2).read_text(encoding="utf-8").split("BEGIN;", 1)[0]
    readme = (HELD / "README.md").read_text(encoding="utf-8")
    promoted = next(line for line in readme.splitlines()
                    if line.startswith("**Promoted (no longer held):**"))
    for text, phrases in (
        (header, ("restart the backend service", "stop crawling")),
        (promoted, ("restart comes after the apply", "restart the backend service by hand",
                    "never hand-run")),
    ):
        flat = " ".join(text.replace("--", " ").split())
        for phrase in phrases + ("crawl_scheduler", "master database user", "aidjobs_migrate",
                                 "REFERENCES", "quiet time", "02_grants.sql"):
            assert phrase in flat, (phrase, text[:80])
    assert f"`{S2}` (S-2 promote" in promoted


def test_deploy_apply_runs_s2_once_last_then_skips_it(monkeypatch, capsys):
    """A fresh database (CI's) gets every [active] file in order with S-2 just before C-3; the
    rollback never runs; the next deploy applies nothing."""
    mod = _load()
    active = mod.load_manifest()["active"]
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 0
    assert [p.name for p in ran] == active
    assert ran[-5:-2] == [MIGRATIONS / S2, MIGRATIONS / C3, MIGRATIONS / R3]
    assert conn.psql_inside_transaction == []
    assert all(HELD not in p.parents for p in ran)
    assert conn.rows[S2] == (mod._sha256(MIGRATIONS / S2), "applied")
    assert S2_ROLLBACK not in conn.rows
    assert not any(S2_ROLLBACK in s for s in conn.statements)
    ran.clear()
    capsys.readouterr()
    assert mod.main(["apply"]) == 0
    assert ran == []
    assert f"skip already applied: {S2}" in capsys.readouterr().out


def test_the_merge_deploy_applies_only_s2_on_production_then_check_is_clean(
    monkeypatch, capsys
):
    """Production at merge: every other [active] file (C-1 included) already applied. The
    deploy's apply runs S-2 alone (the log lines the live check looks for), check is clean, and
    a re-deploy skips it. lightsail_deploy.sh restarts the service only after both."""
    mod = _load()
    conn = _FakeConn(mod.TABLE, _production_rows(mod, without={S2}))
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["check"]) == 1  # before the deploy's apply: S-2 is pending
    assert f"pending_active=['{S2}']" in capsys.readouterr().out
    assert mod.main(["apply"]) == 0
    assert ran == [MIGRATIONS / S2]
    assert conn.psql_inside_transaction == []  # applied_rows' SELECT was committed first
    out = capsys.readouterr().out
    assert f"skip already applied: {C1}\napply {S2}\nok {S2}\n" in out
    assert out.count("\napply ") == 1
    assert conn.rows[S2] == (mod._sha256(MIGRATIONS / S2), "applied")
    assert mod.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "pending_active=[]" in out
    assert "held on disk (non-rollback)=[]" in out
    assert "warning" not in out
    ran.clear()
    assert mod.main(["apply"]) == 0
    assert ran == []
    assert f"skip already applied: {S2}" in capsys.readouterr().out


def test_a_failed_s2_apply_stops_the_deploy_and_records_nothing(monkeypatch, capsys):
    """If psql fails (e.g. the 5 s lock_timeout on sources or crawl_logs), the file's one
    transaction leaves nothing, apply exits non-zero so lightsail_deploy.sh stops before the
    restart, no tracking row is written, and the next deploy retries the file."""
    mod = _load()
    conn = _FakeConn(mod.TABLE, _production_rows(mod, without={S2}))
    _point_runner_at_fake_db(mod, monkeypatch, conn)
    before = dict(conn.rows)

    def failing_psql(url, path):
        raise SystemExit(f"psql failed for {path.name} (exit 3)")

    monkeypatch.setattr(mod, "_run_psql_file", failing_psql)
    with pytest.raises(SystemExit, match=f"psql failed for {S2}") as failed:
        mod.main(["apply"])
    assert failed.value.code not in (0, 2, None)  # deploy treats 2 as "URL unset, skipped"
    assert conn.rows == before
    capsys.readouterr()
    assert mod.main(["check"]) == 1
    assert f"pending_active=['{S2}']" in capsys.readouterr().out


def test_r3_content_digest_is_promoted_to_active_last_and_its_rollback_stays_held():
    """R-3 promote: the deploy's apply adds the digest column and trigger once, after the
    migrations that add the columns it reads; the rollback is never applied by the runner.
    The per-job check is listed after it."""
    mod = _load()
    sections = mod.load_manifest()
    active = sections["active"]
    assert active[-3:] == [R3, PJC, LP]
    assert active.count(R3) == 1
    for needed in ("t204_us_state.sql", "gate8_organisations.sql", C3):
        assert active.index(needed) < active.index(R3)
    assert R3 not in sections["held"] + sections["absorbed"]
    assert R3_ROLLBACK not in sections["held"] + active + sections["absorbed"]
    assert (MIGRATIONS / R3).is_file() and not (HELD / R3).is_file()
    assert (HELD / R3_ROLLBACK).is_file() and not (MIGRATIONS / R3_ROLLBACK).is_file()
    assert mod._sha256(MIGRATIONS / R3) == R3_SHA256
    assert _statements_sha256(MIGRATIONS / R3) == R3_STATEMENTS_SHA256
    assert R3 not in mod.held_files_on_disk()
    assert mod.resolve_active(R3) == MIGRATIONS / R3
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active(R3_ROLLBACK)
    with pytest.raises(SystemExit, match="refused manifest entry"):
        mod._parse_manifest(f"[active]\n{R3_ROLLBACK}\n")
    readme = (HELD / "README.md").read_text(encoding="utf-8")
    assert f"`{R3_ROLLBACK}`" in readme
    assert f"`{R3}` /" not in readme  # no longer a held row
    promoted = next(line for line in readme.splitlines()
                    if line.startswith("**Promoted (no longer held):**"))
    assert f"`{R3}` (R-3 promote" in promoted


def test_r3_sql_adds_one_empty_column_and_a_trigger_for_every_writer():
    from app import catalogue_incremental as inc

    forward = _sql_statements(MIGRATIONS / R3)
    rollback = _sql_statements(HELD / R3_ROLLBACK)
    for text in (forward, rollback):
        assert re.match(r"\s*BEGIN;", text) and text.rstrip().endswith("COMMIT;")
        assert "SET LOCAL lock_timeout = '5s';" in text
        for word in ("UPDATE public", "UPDATE jobs", "INSERT INTO", "DELETE FROM", "DROP TABLE",
                     "TRUNCATE", "GRANT "):
            assert word not in text, word
    assert re.findall(r"ALTER TABLE[^;]*;", forward) == [
        "ALTER TABLE public.jobs ADD COLUMN IF NOT EXISTS content_digest text;"
    ]
    assert "DEFAULT" not in forward.upper() and "NOT NULL" not in forward.upper()
    trigger = re.search(
        rf"CREATE OR REPLACE TRIGGER {inc.TRIGGER_NAME}\s+BEFORE INSERT OR UPDATE OF ([\w,\s]+?)"
        rf"\s+ON public\.jobs\s+FOR EACH ROW EXECUTE FUNCTION public\.{inc.FUNCTION_NAME}\(\);",
        forward)
    assert trigger
    fired_by = [c.strip() for c in trigger.group(1).split(",")]
    assert fired_by == [*inc.DIGEST_COLUMNS, "content_digest"]
    assert "last_seen_at" not in fired_by
    # Both sides of the guard's column comparison sort alike under any database collation.
    assert forward.count('COLLATE "C"') == 2
    body = forward.split("$r3$")[1]
    assert inc.function_fingerprint(body) == inc.FUNCTION_FINGERPRINT
    assert set(re.findall(r"NEW\.(\w+)", body)) == set(inc.DIGEST_COLUMNS) | {"content_digest"}
    assert inc.digest_sql("NEW") in body
    assert ("CASE WHEN isfinite(NEW.deadline) THEN (NEW.deadline - DATE '2000-01-01')::text"
            " ELSE NEW.deadline::text END") in body
    assert "RAISE EXCEPTION" in forward
    assert f"DROP TRIGGER IF EXISTS {inc.TRIGGER_NAME} ON public.jobs;" in rollback
    assert f"DROP FUNCTION IF EXISTS public.{inc.FUNCTION_NAME}();" in rollback
    assert "DROP COLUMN IF EXISTS content_digest;" in rollback
    baseline = (REPO / "infra" / "schema_baseline.sql").read_text(encoding="utf-8")
    header, dump = baseline.split("--\n-- PostgreSQL database dump", 1)
    assert "content_digest" not in dump
    assert f"-- R-3: {R3} is [active]" in header
    assert "Unapplied (held; R-3" not in header


def test_deploy_apply_runs_r3_once_last_then_skips_it(monkeypatch, capsys):
    """A fresh database (CI's) gets every [active] file in order with R-3 then the per-job
    check; the rollback never runs and the apply writes no tracking row for it; the next
    deploy applies nothing."""
    mod = _load()
    active = mod.load_manifest()["active"]
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 0
    assert [p.name for p in ran] == active
    assert ran[-3:] == [MIGRATIONS / R3, MIGRATIONS / PJC, MIGRATIONS / LP]
    assert capsys.readouterr().out.endswith(f"ok {PJC}\napply {LP}\nok {LP}\n")
    assert conn.psql_inside_transaction == []
    assert all(HELD not in p.parents for p in ran)
    assert conn.rows[R3] == (R3_SHA256, "applied")
    assert R3_ROLLBACK not in conn.rows
    ran.clear()
    assert mod.main(["apply"]) == 0
    assert ran == []
    assert f"skip already applied: {R3}" in capsys.readouterr().out
    assert mod.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "held_listed=0" in out
    assert "pending_active=[]" in out and "held on disk (non-rollback)=[]" in out


def test_ci_asserts_both_jobs_triggers_and_the_r3_apply():
    """CI's database step checks that the deploy path applies R-3 once and leaves exactly the
    C-3 and R-3 triggers on jobs, in firing order."""
    from app import catalogue_incremental as inc

    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert f'grep -qxF "ok {R3}" migrate-apply.log' in ci
    assert f'grep -qxF "skip already applied: {R3}" migrate-reapply.log' in ci
    c3 = (f"CREATE TRIGGER jobs_tsv_trigger BEFORE INSERT OR UPDATE OF {', '.join(C3_COLUMNS)}"
          " ON public.jobs FOR EACH ROW EXECUTE FUNCTION jobs_tsv_update()")
    r3 = (f"CREATE TRIGGER {inc.TRIGGER_NAME} BEFORE INSERT OR UPDATE OF"
          f" {', '.join(inc.TRIGGER_COLUMNS)} ON public.jobs FOR EACH ROW"
          f" EXECUTE FUNCTION {inc.FUNCTION_NAME}()")
    line = next(row for row in ci.splitlines() if "pg_get_triggerdef" in row)
    assert f'"{c3} | {r3}"' in line
    assert "ORDER BY tgname" in line
    assert "tgrelid = 'public.jobs'::regclass AND NOT tgisinternal" in line


def test_pjc_job_check_is_promoted_to_active_last_and_its_rollback_stays_held():
    """Per-job check promote: the deploy's apply adds the empty column and table once;
    lasting pause is listed after it. The rollback is never applied by the runner."""
    mod = _load()
    sections = mod.load_manifest()
    active = sections["active"]
    assert active[-2:] == [PJC, LP]
    assert active.count(PJC) == 1
    assert active.index(R3) < active.index(PJC)
    assert PJC not in sections["held"] + sections["absorbed"]
    assert PJC_ROLLBACK not in sections["held"] + active + sections["absorbed"]
    assert (MIGRATIONS / PJC).is_file() and not (HELD / PJC).is_file()
    assert (HELD / PJC_ROLLBACK).is_file() and not (MIGRATIONS / PJC_ROLLBACK).is_file()
    assert mod._sha256(MIGRATIONS / PJC) == PJC_SHA256
    assert _statements_sha256(MIGRATIONS / PJC) == PJC_STATEMENTS_SHA256
    assert PJC not in mod.held_files_on_disk()
    assert mod.held_files_on_disk() == []
    assert mod.resolve_active(PJC) == MIGRATIONS / PJC
    with pytest.raises(SystemExit, match="missing"):
        mod.resolve_active(PJC_ROLLBACK)
    with pytest.raises(SystemExit, match="refused manifest entry"):
        mod._parse_manifest(f"[active]\n{PJC_ROLLBACK}\n")
    readme = (HELD / "README.md").read_text(encoding="utf-8")
    assert f"`{PJC_ROLLBACK}`" in readme
    assert f"`{PJC}` /" not in readme  # no longer a held row
    promoted = next(line for line in readme.splitlines()
                    if line.startswith("**Promoted (no longer held):**"))
    assert f"`{PJC}`" in promoted
    assert "production-apply approval" in promoted


def test_pjc_sql_adds_one_empty_column_and_one_table_and_writes_no_rows():
    forward = _sql_statements(MIGRATIONS / PJC)
    rollback = _sql_statements(HELD / PJC_ROLLBACK)
    for text in (forward, rollback):
        assert re.match(r"\s*BEGIN;", text) and text.rstrip().endswith("COMMIT;")
        assert "SET LOCAL lock_timeout = '5s';" in text
        for word in ("UPDATE public", "UPDATE jobs", "INSERT INTO", "DELETE FROM", "TRUNCATE"):
            assert word not in text, word
    assert [" ".join(s.split()) for s in re.findall(r"ALTER TABLE[^;]*;", forward)] == [
        "ALTER TABLE public.jobs ADD COLUMN IF NOT EXISTS last_confirmed_at"
        " timestamp with time zone;"
    ]
    assert re.findall(r"CREATE TABLE IF NOT EXISTS public\.(\w+) \(", forward) == [
        "job_check_days"]
    assert "DROP " not in forward.upper() and "RAISE EXCEPTION" in forward
    for refused in ("SERIAL", "IDENTITY", "SEQUENCE", "REFERENCES"):
        assert refused not in forward.upper(), refused
    assert ("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.job_check_days"
            " TO aidjobs_app;") in forward
    assert "GRANT SELECT ON TABLE public.job_check_days TO aidjobs_readonly;" in forward
    assert forward.count("GRANT ") == 2
    assert "DROP TABLE IF EXISTS public.job_check_days;" in rollback
    assert "DROP COLUMN IF EXISTS last_confirmed_at;" in rollback
    baseline = (REPO / "infra" / "schema_baseline.sql").read_text(encoding="utf-8")
    header, dump = baseline.split("--\n-- PostgreSQL database dump", 1)
    assert "job_check_days" not in dump and "last_confirmed_at" not in dump
    assert f"-- Per-job check: {PJC} is [active]" in header
    assert "Unapplied (held; per-job check" not in header


def test_deploy_apply_runs_pjc_once_last_then_skips_it(monkeypatch, capsys):
    """A fresh database (CI's) gets every [active] file in order with the per-job check last;
    the rollback never runs and the apply writes no tracking row for it; the next deploy
    applies nothing. With MODE report, applying it starts the report-only week."""
    from contracts import job_check_mode

    assert job_check_mode.MODE == "report"
    mod = _load()
    active = mod.load_manifest()["active"]
    conn = _FakeConn(mod.TABLE)
    ran = _point_runner_at_fake_db(mod, monkeypatch, conn)
    assert mod.main(["apply"]) == 0
    assert [p.name for p in ran] == active
    assert ran[-2:] == [MIGRATIONS / PJC, MIGRATIONS / LP]
    assert capsys.readouterr().out.endswith(f"ok {PJC}\napply {LP}\nok {LP}\n")
    assert conn.psql_inside_transaction == []
    assert all(HELD not in p.parents for p in ran)
    assert conn.rows[PJC] == (PJC_SHA256, "applied")
    assert PJC_ROLLBACK not in conn.rows
    ran.clear()
    assert mod.main(["apply"]) == 0
    assert ran == []
    assert f"skip already applied: {PJC}" in capsys.readouterr().out
    assert mod.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "held_listed=0" in out
    assert "pending_active=[]" in out and "held on disk (non-rollback)=[]" in out


def test_lp_lasting_pause_is_listed_last_and_its_rollback_stays_held():
    """Lasting pause: additive column, default false, no row writes; rollback stays held."""
    mod = _load()
    sections = mod.load_manifest()
    active = sections["active"]
    assert active[-1] == LP
    assert active.count(LP) == 1
    assert active.index(PJC) < active.index(LP)
    assert LP not in sections["held"] + sections["absorbed"]
    assert LP_ROLLBACK not in sections["held"] + active + sections["absorbed"]
    assert (MIGRATIONS / LP).is_file() and not (HELD / LP).is_file()
    assert (HELD / LP_ROLLBACK).is_file() and not (MIGRATIONS / LP_ROLLBACK).is_file()
    assert LP not in mod.held_files_on_disk()
    forward = _sql_statements(MIGRATIONS / LP)
    rollback = _sql_statements(HELD / LP_ROLLBACK)
    for text in (forward, rollback):
        assert re.match(r"\s*BEGIN;", text) and text.rstrip().endswith("COMMIT;")
        assert "SET LOCAL lock_timeout = '5s';" in text
        for word in ("UPDATE public", "UPDATE sources", "INSERT INTO", "DELETE FROM", "TRUNCATE"):
            assert word not in text, word
    assert "ADD COLUMN IF NOT EXISTS lasting_pause boolean NOT NULL DEFAULT false" in " ".join(
        forward.split())
    assert "DROP COLUMN IF EXISTS lasting_pause" in rollback
    readme = (HELD / "README.md").read_text(encoding="utf-8")
    assert f"`{LP_ROLLBACK}`" in readme


def test_ci_asserts_the_pjc_apply_column_and_empty_table():
    """CI's database step checks that the deploy path applies the per-job check once after
    R-3, leaves jobs.last_confirmed_at empty and nullable, creates job_check_days with no
    rows, and skips the file on a second apply. The role step counts 45 tables."""
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert f'grep -qxF "ok {PJC}" migrate-apply.log' in ci
    assert f'grep -qxF "skip already applied: {PJC}" migrate-reapply.log' in ci
    assert (f'test "$(grep -nxF "ok {R3}" migrate-apply.log | cut -d: -f1)" -lt '
            f'"$(grep -nxF "ok {PJC}" migrate-apply.log | cut -d: -f1)"') in ci
    assert "attname = 'last_confirmed_at'" in ci
    assert "timestamp with time zone:false:false" in ci
    assert "FROM public.job_check_days" in ci
    assert "table|job_check_days|aidjobs_app=rawd aidjobs_readonly=r" in ci
    assert 'grep -c \'^table|\' roles-verify.txt)" -eq 45' in ci


def test_lightsail_deploy_restarts_only_after_apply_and_check():
    """The restart that lets the lease guard find scheduler_lease comes after apply and check;
    a failed apply exits before it."""
    text = (REPO / "apps" / "backend" / "scripts" / "lightsail_deploy.sh").read_text(
        encoding="utf-8")
    apply_at = text.index("python scripts/migrate.py apply")
    check_at = text.index("python scripts/migrate.py check")
    restart_at = text.index('sudo systemctl restart "$SERVICE"')
    assert apply_at < check_at < restart_at
    assert text.index('exit "$migrate_rc"', apply_at) < restart_at
    assert "set -euo pipefail" in text  # a failed check stops before the restart too


def _load_drift_check():
    path = REPO / "scripts" / "_server_schema_drift.py"
    spec = importlib.util.spec_from_file_location("aidjobs_schema_drift", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _active_sql():
    return "\n".join((MIGRATIONS / name).read_text(encoding="utf-8")
                     for name in _load().load_manifest()["active"])


S2_CHECKS = {
    "scheduler_lease_name_ck", "scheduler_lease_holder_id_ck", "scheduler_lease_holder_pid_ck",
    "scheduler_lease_holder_role_ck", "scheduler_lease_times_ck", "catalogue_signals_origin_ck",
    "catalogue_signals_ids_mean_changed_ck", "catalogue_signals_consumed_ck",
    "catalogue_signals_consumed_by_ck", "crawl_requests_kind_ck", "crawl_requests_status_ck",
    "crawl_requests_status_times_ck", "crawl_requests_requested_by_ck",
    "crawl_requests_picked_by_ck", "crawl_requests_result_ck",
}


def test_the_drift_check_expects_what_the_active_files_add_beyond_the_baseline():
    """check-schema-drift.ps1 sends the [active] files: their tables, added columns and CHECK
    names are expected in production although the baseline dump lacks them."""
    drift = _load_drift_check()
    shape = drift.active_shape(_active_sql())
    assert shape["tables"] == {"organisations", *S2_TABLES, "job_check_days"}
    assert shape["columns"] == {
        ("jobs", "us_state"), ("jobs", "us_state_basis"), ("sources", "organisation_id"),
        ("jobs", "organisation_id"), ("sources", "consecutive_empty"),
        ("jobs", "last_checked_at"), ("jobs", "link_status"), ("jobs", "content_digest"),
        ("jobs", "last_confirmed_at"), ("sources", "lasting_pause"),
    }
    assert shape["checks"] == {"jobs_us_state_basis_ck", "jobs_link_status_ck"} | S2_CHECKS | {
        "job_check_days_mode_ck", "job_check_days_state_ck", "job_check_days_checks_ck"}
    base = drift.baseline_shape((REPO / "infra" / "schema_baseline.sql").read_text(
        encoding="utf-8"))
    assert not shape["tables"] & set(base["tables"])
    assert not shape["checks"] & {c["name"] for c in base["checks"]}
    assert not shape["columns"] & {(c["table"], c["column"]) for c in base["columns"]}


def test_the_drift_check_passes_production_after_s2_and_still_fails_on_the_unexpected():
    drift = _load_drift_check()
    base = drift.baseline_shape((REPO / "infra" / "schema_baseline.sql").read_text(
        encoding="utf-8"))
    active = drift.active_shape(_active_sql())
    # Production after this merge's deploy: the baseline plus everything [active] adds.
    live = {
        "tables": sorted(set(base["tables"]) | active["tables"]),
        "columns": list(base["columns"]) + [
            {"table": t, "column": c, "type": "text", "not_null": False}
            for t, c in sorted(active["columns"])
        ],
        "checks": list(base["checks"]) + [{"table": "", "name": n}
                                          for n in sorted(active["checks"])],
    }
    report = drift.compare(base, live, active)
    assert report["ok"] is True
    assert report["tables"]["extra_in_live"] == []
    assert set(S2_TABLES) <= set(report["expected_from_active"]["tables"])
    assert S2_CHECKS <= set(report["expected_from_active"]["checks"])
    # Without the [active] files (the old behaviour) S-2's tables would read as drift.
    old = drift.compare(base, live)
    assert old["ok"] is False and set(S2_TABLES) <= set(old["tables"]["extra_in_live"])
    # Anything the [active] files do not create is still drift.
    live["tables"].append("stray_table")
    live["columns"].append({"table": "jobs", "column": "stray", "type": "text",
                            "not_null": False})
    live["checks"].append({"table": "jobs", "name": "jobs_stray_ck"})
    report = drift.compare(base, live, active)
    assert report["ok"] is False
    assert report["tables"]["extra_in_live"] == ["stray_table"]
    assert report["columns"]["extra_in_live"] == [["jobs", "stray", False]]
    assert report["checks"]["extra_in_live"] == ["jobs_stray_ck"]
    # And a table the baseline has but production lost.
    live["tables"].remove("jobs")
    assert drift.compare(base, live, active)["tables"]["missing_in_live"] == ["jobs"]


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
    (Gate 8, C-1, S-2, C-3, R-3, the per-job check) are never again listed as unapplied."""
    post = _load_baseline_postprocess()
    sections = _load().load_manifest()
    assert post.UNAPPLIED == sections["held"] == []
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
    assert "-- Unapplied (held):" not in header
    for name in ("gate8_organisations.sql", "gate8_organisation_foreign_keys.sql",
                 C1, S2, C3, R3, PJC, LP):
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
