"""The database roles of security plan stage 6: infra/roles/*.sql, the SCRAM statement helper,
and the read-only check. No database: the grants are checked against the backend's own SQL.

The application role, aidjobs_app, must hold exactly what the code uses: a table the code
starts to read or write without a grant fails here, and so does a grant the code no longer
needs, unless it is listed in UNUSED_GRANTS_KEPT. The read-only role, aidjobs_readonly, reads
every production table but the personal ones. tests/test_crawl_ownership.py runs the crawl as
aidjobs_app against PostgreSQL in CI.
"""

import base64
import hashlib
import hmac
import importlib.util
import io
import re
import tokenize
from pathlib import Path

import pytest

from tests.role_grants import GRANTS_FILE, ROLES_DIR, privileges_by_role, table_grants

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parents[1]
INFRA = REPO / "infra"
CODE = [p for d in ("app", "core", "crawler_v2", "contracts", "security")
        for p in sorted((BACKEND / d).rglob("*.py"))]
CODE += [BACKEND / "main.py", BACKEND / "orchestrator.py", BACKEND / "crawl_worker.py"]

# Production's public tables, read only on 5 November 2026 (security plan, stage 6), plus
# S-2's three, which the S-2 promote's deploy creates (s2_safety_tables.sql, [active]), and
# job_check_days, which the per-job check promote's deploy creates (pjc_job_check.sql, [active]).
S2_TABLES = frozenset({"scheduler_lease", "catalogue_signals", "crawl_requests"})
PJC_TABLES = frozenset({"job_check_days"})
PRODUCTION_TABLES = frozenset("""
    aidjobs_schema_migrations benefits clusters contracts countries crawl_health_mail
    crawl_locks crawl_logs crisis_types domain_policies donors enrichment_feedback
    enrichment_ground_truth enrichment_history enrichment_reviews extraction_logs
    failed_inserts find_earn_submissions findearn_submissions functional job_deletion_audit
    jobs jobs_side levels link_validations missions org_types organisations payments
    policy_flags raw_pages response_phases rewards robots_cache shortlists sources
    synonyms tags takedowns users work_modalities
""".split()) | S2_TABLES | PJC_TABLES
# Created only by held migrations (infra/migrations/held/), so not yet in production. Each
# grants itself in its held file; promoting it moves its tables to PRODUCTION_TABLES,
# 02_grants.sql and tests/sql/role_stub_tables.sql in the same PR.
HELD_TABLES: dict[str, frozenset[str]] = {}
# Created after the Supabase Data API was gone, so without Row-Level Security (the S-2 file's
# header); every older production table has it on. job_check_days is the same.
TABLES_WITHOUT_RLS = S2_TABLES | PJC_TABLES
# Granted to aidjobs_app with their tables for the next steps, before any code uses them. Leave
# the list once the code uses the privilege (S-4's crawl program left it on 28 December 2026).
GRANTED_AHEAD_OF_CODE: dict[str, set[str]] = {}
# Listed in role stubs / grants history but not present on the AWS public schema dump
# (T1-04 / W-67 baseline; aws-db-copy also skipped creating it). jobs_side is in the baseline.
TABLES_OUTSIDE_MIGRATIONS = frozenset({"findearn_submissions"})
# Decided by the user, 5 November 2026: the read-only login never reads these.
PERSONAL_TABLES = frozenset({
    "users", "payments", "find_earn_submissions", "findearn_submissions",
})
# The application never uses these. aidjobs_schema_migrations is migrate-runner only (W-70/W-72).
NOT_FOR_THE_APP = PERSONAL_TABLES | {
    "takedowns", "rewards", "job_deletion_audit", "aidjobs_schema_migrations",
}
# Grants used by ops scripts under apps/backend/scripts/ (not scanned by _code_needs).
OPS_SCRIPT_GRANTS = {
    "organisations": {"SELECT", "UPDATE"},  # match_organisation_eins.py (T2-05 Slice C)
}
# Held on production but used by no code since the old enrichment path (X-3) and the dead
# admin and internal routes (X-7) were deleted.
# Revoking them changes the production database, a separate step with its own approval.
UNUSED_GRANTS_KEPT = {
    "enrichment_feedback": {"SELECT", "INSERT", "UPDATE"},
    "enrichment_ground_truth": {"SELECT", "INSERT", "UPDATE"},
    "enrichment_reviews": {"SELECT", "INSERT", "UPDATE"},
    "enrichment_history": {"SELECT", "INSERT"},
    "domain_policies": {"SELECT", "INSERT", "UPDATE"},
    "link_validations": {"SELECT", "INSERT", "UPDATE"},
    "robots_cache": {"SELECT"},
    "jobs_side": {"SELECT"},
}
# The migrations before the roles existed; every later one grants its new tables itself.
# Migrations that predate the "new table grants itself" rule, plus Gate 8 (DDL applied 17 Dec
# 2026; SELECT grant for aidjobs_readonly lives in 02_grants.sql — do not edit the applied
# gate8_organisations.sql checksum). Absorbed applied files are also listed so the grant-self
# check does not re-litigate them.
BASELINE_MIGRATIONS = frozenset({
    "schema.sql", "schema_baseline.sql", "migration_fix_sources_table.sql",
    "add_country_city_columns.sql", "add_job_deletion_audit.sql", "add_operation_index.sql",
    "gate8_organisations.sql", "gate8_organisation_foreign_keys.sql", "phase2_observability.sql",
    "phase4_geocoding.sql", "phase4_quality_scoring.sql",
    "unicef_blank_desc_enrich_run_kind.sql", "w06_crawl_run_lifecycle.sql",
    "w37_captured_fields.sql", "w39_crawl_health_mail.sql", "w39_listing_ids_hash.sql",
    "w52_sources_status_check.sql", "w53_sources_type_check.sql",
    "w69_d7_first_seen.sql",
})
# SQL whose table is a variable. None since app/pipeline_api.py went (X-7).
DYNAMIC_TABLES: dict[str, dict[str, set[str]]] = {}
ALLOWED_PRIVILEGES = {"SELECT", "INSERT", "UPDATE", "DELETE"}

# The scan reads only the code's string literals (Python's tokenizer, so imports and comments
# never count), in any case, with adjacent literals joined as Python joins them.
_TABLE = r"(?:public\.)?\"?([a-z_][a-z0-9_]*)\b"
_STATEMENTS = {
    "SELECT": re.compile(r"\b(?:FROM|JOIN)\s+" + _TABLE, re.I),
    "INSERT": re.compile(r"\bINSERT\s+INTO\s+" + _TABLE, re.I),
    "UPDATE": re.compile(
        r"\bUPDATE\s+(?:ONLY\s+)?" + _TABLE + r"\"?\s+(?:(?:AS\s+)?[a-z_]\w*\s+)?SET\b", re.I),
    "DELETE": re.compile(r"\bDELETE\s+FROM\s+(?:ONLY\s+)?" + _TABLE, re.I),
    "TRUNCATE": re.compile(r"\bTRUNCATE\s+(?:TABLE\s+)?(?:ONLY\s+)?" + _TABLE, re.I),
}
_UPSERT = re.compile(r"\bINSERT\s+INTO\s+" + _TABLE + r".*?\bON\s+CONFLICT\b.*?\bDO\s+UPDATE\b",
                     re.I | re.S)
# Row locks need UPDATE on the table they lock (PostgreSQL, SELECT, "The Locking Clause").
_ROW_LOCK = re.compile(r"\bFOR\s+(?:UPDATE|NO\s+KEY\s+UPDATE|SHARE|KEY\s+SHARE)\b", re.I)
_SQL_START = re.compile(r"^\s*(?:SELECT|INSERT|UPDATE|DELETE|TRUNCATE|WITH)\b", re.I)
# A table name that is not in the literal: a field ({...}, %s, %(name)s) or the literal's end,
# when a value is joined on with + or %.
_GAP = "\x00"
_VARIABLE_TABLE = re.compile(
    r"\b(?:FROM|JOIN|INTO|UPDATE|TRUNCATE(?:\s+TABLE)?)\s*(?:\{|%s|%\(|" + _GAP + r"|$)", re.I)


def _string_literals(source):
    """The source's string literals, adjacent ones joined; a literal followed by + or % ends
    with _GAP, since what is joined on is not in the code as text."""
    literals, parts, depth = [], [], 0
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))

    def flush(next_token):
        if parts:
            text = "".join(parts)
            joined = next_token is not None and next_token.type == tokenize.OP
            if joined and next_token.string in ("+", "%"):
                text += _GAP
            literals.append(text)
            parts.clear()

    fields = 0  # brace depth inside an f-string's replacement fields
    for tok in tokens:
        # Python 3.12 and later split an f-string into FSTRING_START, its text (FSTRING_MIDDLE),
        # the tokens of each {field}, and FSTRING_END; keep the text and one {} per field, as
        # Python 3.11's single STRING token reads once its prefix and quotes are removed.
        kind = tokenize.tok_name[tok.type]
        if kind == "FSTRING_START":
            depth += 1
            continue
        if kind == "FSTRING_END":
            depth -= 1
            continue
        if kind == "FSTRING_MIDDLE":
            if not fields:
                parts.append(tok.string)
            continue
        if depth:
            if tok.type == tokenize.OP and tok.string == "{":
                if not fields:
                    parts.append("{}")
                fields += 1
            elif tok.type == tokenize.OP and tok.string == "}":
                fields -= 1
            continue
        if tok.type == tokenize.STRING:
            parts.append(re.sub(r"^[A-Za-z]*('''|\"\"\"|'|\")|('''|\"\"\"|'|\")$", "", tok.string))
            continue
        if tok.type in (tokenize.NL, tokenize.COMMENT):
            continue
        flush(tok)
    flush(None)
    return literals


def _source_needs(source, tables=PRODUCTION_TABLES):
    """{table: {privilege}} that the source's SQL literals use, for these tables."""
    needs: dict[str, set[str]] = {}
    for text in _string_literals(source):
        found = [(privilege, m.group(1).lower())
                 for privilege, pattern in _STATEMENTS.items() for m in pattern.finditer(text)]
        found += [("UPDATE", m.group(1).lower()) for m in _UPSERT.finditer(text)]
        if _ROW_LOCK.search(text) and re.search(r"\bSELECT\b", text, re.I):
            found += [("UPDATE", m.group(1).lower()) for m in _STATEMENTS["SELECT"].finditer(text)]
        for privilege, table in found:
            if table in tables:
                needs.setdefault(table, set()).add(privilege)
    return needs


def _source_has_variable_table(source):
    """True when an SQL literal takes its table name from a value: an f-string or format field,
    a %s, or a + or % right after FROM, JOIN, INTO, UPDATE or TRUNCATE."""
    for text in _string_literals(source):
        # "FOR UPDATE" and "DO UPDATE" name no table.
        text = re.sub(r"\b(?:FOR\s+(?:NO\s+KEY\s+)?|DO\s+)UPDATE\b", " ", text, flags=re.I)
        if _SQL_START.search(text) and _VARIABLE_TABLE.search(text):
            return True
    return False


def _migration_files():
    held = INFRA / "migrations" / "held"
    files = [INFRA / "schema_baseline.sql", *sorted((INFRA / "migrations").glob("*.sql"))]
    if held.is_dir():
        files.extend(sorted(held.glob("*.sql")))
    return files


def _created_tables(sql):
    return {m.group(1).lower() for m in re.finditer(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?\"?([a-z_][a-z0-9_]*)", sql, re.I)}


def _migration_tables():
    tables = set()
    for path in _migration_files():
        tables |= _created_tables(path.read_text(encoding="utf-8"))
    return tables


def _code_needs(tables=PRODUCTION_TABLES):
    """{table: {privilege}} from the code's SQL, for these tables."""
    needs: dict[str, set[str]] = {}
    for path in CODE:
        for table, privileges in _source_needs(path.read_text(encoding="utf-8"), tables).items():
            needs.setdefault(table, set()).update(privileges)
        relative = path.relative_to(BACKEND).as_posix()
        for table, privileges in DYNAMIC_TABLES.get(relative, {}).items():
            if table in tables:
                needs.setdefault(table, set()).update(privileges)
    for privileges in needs.values():
        privileges.add("SELECT")  # WHERE and RETURNING read the rows they write
    return needs


def _load_script(name):
    spec = importlib.util.spec_from_file_location(name, BACKEND / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# The grants against the code.
# ---------------------------------------------------------------------------


def test_every_grant_statement_in_the_file_is_read():
    text = re.sub(r"--[^\n]*", "", GRANTS_FILE.read_text(encoding="utf-8"))
    assert text.count("GRANT ") == len(table_grants()) + 1  # + USAGE ON SCHEMA public
    assert re.search(r"GRANT USAGE ON SCHEMA public TO aidjobs_app, aidjobs_readonly;", text)
    revoke = "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM aidjobs_app, aidjobs_readonly;"
    assert text.index(revoke) < text.index("GRANT ")
    assert text.strip().startswith("BEGIN;") and text.strip().endswith("COMMIT;")


def test_the_code_scan_finds_the_tables_it_is_known_to_use():
    needs = _code_needs()
    assert needs["jobs"] == {"SELECT", "INSERT", "UPDATE", "DELETE"}
    # UPDATE: a takeover locks the row FOR UPDATE.
    assert needs["crawl_locks"] == {"SELECT", "INSERT", "UPDATE", "DELETE"}
    # No code reads it since the admin robots route went (X-7); the fetch policy keeps
    # robots.txt answers in memory (W-34).
    assert "robots_cache" not in needs
    assert needs["shortlists"] == {"SELECT"}
    assert "contracts" not in needs  # Python's "from contracts.x import" is not SQL
    assert not any("TRUNCATE" in p for p in needs.values())


def test_the_application_role_holds_exactly_what_the_code_uses():
    granted = privileges_by_role()["aidjobs_app"]
    needs = _code_needs()
    for table, privileges in (*OPS_SCRIPT_GRANTS.items(), *GRANTED_AHEAD_OF_CODE.items()):
        needs.setdefault(table, set()).update(privileges)
    missing = {t: sorted(p - granted.get(t, set()))
               for t, p in needs.items() if p - granted.get(t, set())}
    unused = {t: p - needs.get(t, set()) - UNUSED_GRANTS_KEPT.get(t, set())
              for t, p in granted.items()}
    extra = {t: sorted(p) for t, p in unused.items() if p}
    assert not missing, f"the code uses these without a grant in 02_grants.sql: {missing}"
    assert not extra, f"02_grants.sql grants what the code does not use: {extra}"
    for table, privileges in UNUSED_GRANTS_KEPT.items():
        assert table not in needs, f"the code uses {table} again; drop it from UNUSED_GRANTS_KEPT"
        assert granted.get(table) == privileges, f"UNUSED_GRANTS_KEPT[{table!r}] is out of date"


def test_sql_with_a_variable_table_is_only_where_it_is_known():
    found = {p.relative_to(BACKEND).as_posix()
             for p in CODE if _source_has_variable_table(p.read_text(encoding="utf-8"))}
    assert found == set(DYNAMIC_TABLES)


# The review's three probes (5 November 2026), and their relatives.
@pytest.mark.parametrize("source, table, privilege", [
    ('cur.execute("select id from benefits")', "benefits", "SELECT"),
    ('cur.execute("Update robots_cache set robots_txt = %s", (text,))', "robots_cache", "UPDATE"),
    ('cur.execute("delete from raw_pages where id = %s", (i,))', "raw_pages", "DELETE"),
    ('cur.execute("insert into tags (name) values (%s) "\n'
     '            "on conflict (name) do update set name = excluded.name")',
     "tags", "UPDATE"),
    ('cur.execute("""\n    select 1 from crawl_locks\n    where source_id = %s for update\n""")',
     "crawl_locks", "UPDATE"),
    ('sql = ("SELECT id "\n       "FROM donors")', "donors", "SELECT"),
])
def test_the_scan_reads_sql_in_any_case_and_across_joined_literals(source, table, privilege):
    assert privilege in _source_needs(source).get(table, set())


@pytest.mark.parametrize("source", [
    'cur.execute("DELETE FROM " + "raw_pages")',
    'cur.execute("DELETE FROM " + table)',
    'cur.execute("select * from %s" % table)',
    'cur.execute("SELECT * FROM {} WHERE id = %s".format(table), (i,))',
    'cur.execute(f"update {table} set x = 1")',
    'cur.execute(f"TRUNCATE TABLE {table}")',
    'cur.execute(f"SELECT id FROM jobs FOR UPDATE; DELETE FROM {table}")',
])
def test_a_table_name_from_a_value_cannot_slip_through(source):
    assert _source_has_variable_table(source)


@pytest.mark.parametrize("source", [
    'from contracts.persist import LOAD_COLUMNS',
    '# SELECT * FROM users',
    'logger.info(f"Login attempt from {client_host}")',
    'message = f"Soft-deleted {n} jobs from {count} source(s)"',
])
def test_imports_comments_and_prose_are_not_sql(source):
    assert not _source_needs(source)
    assert not _source_has_variable_table(source)


@pytest.mark.parametrize("source, text", [
    ('cur.execute(f"update {table} set x = 1")', "update {} set x = 1"),
    ('q = rf"""\n    SELECT 1 FROM {t!r:>10} WHERE a = %s\n"""',
     "\n    SELECT 1 FROM {} WHERE a = %s\n"),
    ('q = (f"SELECT {cols} "\n     "FROM jobs")', "SELECT {} FROM jobs"),
    ("q = F'DELETE FROM {name.lower()} WHERE x = 1'", "DELETE FROM {} WHERE x = 1"),
])
def test_f_strings_read_the_same_on_every_python(source, text):
    # One STRING token on Python 3.11; FSTRING_START, _MIDDLE and _END on 3.12 and later.
    [literal] = _string_literals(source)
    assert re.sub(r"\{[^{}]*\}", "{}", literal) == text


# MERGE and COPY name tables in ways the scan does not read; none are used today.
_UNREAD_SQL = re.compile(
    r"(?:^|;)\s*(?:MERGE\s+INTO\b|COPY\s+[\w.\"]+(?:\s*\([^)]*\))?\s+(?:FROM|TO)\b)", re.I)
_COPY_CALL = re.compile(r"\.copy_(?:from|to|expert)\s*\(")


@pytest.mark.parametrize("source", [
    'cur.execute("MERGE INTO jobs j USING sources s ON j.source_id = s.id "\n'
     '            "WHEN MATCHED THEN DELETE")',
    'cur.execute("COPY jobs (id, title) FROM STDIN")',
    'cur.execute("copy raw_pages to stdout")',
    'cur.copy_expert("COPY jobs TO STDOUT", f)',
    'cur.copy_from(f, "jobs")',
])
def test_merge_and_copy_are_recognised(source):
    assert any(_UNREAD_SQL.search(t) for t in _string_literals(source)) or _COPY_CALL.search(source)


def test_sql_that_the_scan_cannot_read_is_not_in_the_code():
    for path in CODE:
        source = path.read_text(encoding="utf-8")
        assert not [t for t in _string_literals(source) if _UNREAD_SQL.search(t)], path
        assert not _COPY_CALL.search(source), path
    assert not any(_UNREAD_SQL.search(t) for t in _string_literals('x = "Copy the link to share"'))


def test_a_row_lock_at_the_end_of_a_literal_is_not_a_variable_table():
    lock = 'cur.execute("SELECT 1 FROM crawl_logs WHERE id = %s FOR UPDATE")'
    upsert = 'cur.execute("INSERT INTO tags (n) VALUES (%s) ON CONFLICT (n) DO UPDATE")'
    assert not _source_has_variable_table(lock)
    assert not _source_has_variable_table(upsert)


def test_the_application_role_has_nothing_on_personal_or_unused_tables():
    assert not NOT_FOR_THE_APP & set(privileges_by_role()["aidjobs_app"])


def test_the_read_only_role_reads_every_production_table_but_the_personal_ones():
    granted = privileges_by_role()["aidjobs_readonly"]
    assert set(granted) == PRODUCTION_TABLES - PERSONAL_TABLES
    assert all(p == {"SELECT"} for p in granted.values())
    assert not PERSONAL_TABLES & set(granted)


def test_only_select_insert_update_and_delete_are_granted():
    for privileges, _, roles in table_grants():
        assert privileges <= ALLOWED_PRIVILEGES
        assert set(roles) <= {"aidjobs_app", "aidjobs_readonly"}
    text = GRANTS_FILE.read_text(encoding="utf-8")
    for refused in (r"GRANT\s+ALL", r"DEFAULT\s+PRIVILEGES", r"ON\s+SEQUENCE", r"ON\s+FUNCTION",
                    r"ON\s+ALL\s+(?:SEQUENCES|FUNCTIONS|ROUTINES)",
                    r"GRANT\s+[^;]*\bTO\s+(?:PUBLIC|anon|authenticated)\b"):
        assert not re.search(refused, text), refused


def test_grants_name_only_production_tables_from_the_migrations():
    granted = set().union(*(set(t) for t in privileges_by_role().values()))
    known = _migration_tables() | TABLES_OUTSIDE_MIGRATIONS
    assert granted <= PRODUCTION_TABLES
    assert granted <= known, f"granted but in no migration: {sorted(granted - known)}"


def test_production_tables_are_the_migrations_tables():
    migrations = _migration_tables()
    held = frozenset().union(*HELD_TABLES.values()) if HELD_TABLES else frozenset()
    assert PRODUCTION_TABLES <= migrations | TABLES_OUTSIDE_MIGRATIONS
    assert not TABLES_OUTSIDE_MIGRATIONS & migrations  # once in a migration, drop it from the list
    # Gate 8 organisations applied 17 Dec 2026; held tables are not yet in production.
    assert migrations - PRODUCTION_TABLES == held
    assert not held & PRODUCTION_TABLES


def test_held_tables_are_created_only_by_their_held_files():
    held_dir = INFRA / "migrations" / "held"
    for path in _migration_files():
        created = _created_tables(path.read_text(encoding="utf-8"))
        expected = HELD_TABLES.get(path.name, frozenset()) if path.parent == held_dir else None
        if expected is None:
            held = frozenset().union(*HELD_TABLES.values()) if HELD_TABLES else frozenset()
            assert not created & held, path.name
        else:
            assert created == expected, path.name


def test_a_held_migration_grants_its_tables_itself_and_not_in_02():
    """Not in 02_grants.sql yet: re-running it before the apply would fail on a missing table.
    Each held table grants itself in its own file, as 02_grants.sql will once it is promoted."""
    held = frozenset().union(*HELD_TABLES.values()) if HELD_TABLES else frozenset()
    for role_grants in privileges_by_role().values():
        assert not held & set(role_grants)
    code = _code_needs(held) if held else {}
    for name, tables in HELD_TABLES.items():
        sql = (INFRA / "migrations" / "held" / name).read_text(encoding="utf-8")
        in_migration = privileges_by_role(sql)
        assert set(in_migration["aidjobs_app"]) == tables
        assert set(in_migration["aidjobs_readonly"]) == tables
        for table in tables:
            assert in_migration["aidjobs_readonly"][table] == {"SELECT"}
            assert code.get(table, set()) <= in_migration["aidjobs_app"][table], table
            assert in_migration["aidjobs_app"][table] == ALLOWED_PRIVILEGES, table
    assert HELD_TABLES == {}
    assert code == {}


def test_the_promoted_s2_tables_are_granted_in_02_as_in_their_migration():
    """S-2 promote: 02_grants.sql lists the three tables with the grants their file gives, so a
    later re-run of 02 (it starts with REVOKE ALL) keeps the lease's grants."""
    sql = (INFRA / "migrations" / "s2_safety_tables.sql").read_text(encoding="utf-8")
    in_migration = privileges_by_role(sql)
    granted = privileges_by_role()
    for table in S2_TABLES:
        assert granted["aidjobs_app"][table] == ALLOWED_PRIVILEGES, table
        assert granted["aidjobs_readonly"][table] == {"SELECT"}, table
        for role in ("aidjobs_app", "aidjobs_readonly"):
            assert in_migration[role][table] == granted[role][table], (role, table)
    # The scheduler lease guard (S-2), S-3's signal rows (written, claimed, pruned), its
    # crawl-now requests (queued, read) and S-4's crawl program, which claims, settles, queues
    # again and prunes them: every privilege granted with the three tables is used.
    assert _code_needs(S2_TABLES) == {
        "scheduler_lease": {"SELECT", "INSERT", "UPDATE", "DELETE"},
        "catalogue_signals": {"SELECT", "INSERT", "UPDATE", "DELETE"},
        "crawl_requests": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    }
    assert GRANTED_AHEAD_OF_CODE == {}


def test_the_promoted_pjc_table_is_granted_in_02_as_in_its_migration():
    """Per-job check promote: 02_grants.sql lists job_check_days with the grants its file
    gives, so a later re-run of 02 (it starts with REVOKE ALL) keeps the daily run's grants."""
    sql = (INFRA / "migrations" / "pjc_job_check.sql").read_text(encoding="utf-8")
    in_migration = privileges_by_role(sql)
    granted = privileges_by_role()
    for table in PJC_TABLES:
        assert granted["aidjobs_app"][table] == ALLOWED_PRIVILEGES, table
        assert granted["aidjobs_readonly"][table] == {"SELECT"}, table
        for role in ("aidjobs_app", "aidjobs_readonly"):
            assert in_migration[role][table] == granted[role][table], (role, table)
    # The daily run writes, resumes and prunes its days.
    assert _code_needs(PJC_TABLES) == {
        "job_check_days": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    }


def test_a_new_migration_grants_its_own_tables_as_02_does():
    granted = privileges_by_role()
    for path in sorted((INFRA / "migrations").glob("*.sql")):
        if path.name in BASELINE_MIGRATIONS:
            continue
        sql = path.read_text(encoding="utf-8")
        in_migration = privileges_by_role(sql)
        for table in _created_tables(sql):
            readable = table in granted["aidjobs_readonly"] or table in PERSONAL_TABLES
            assert readable, (path.name, table)
            for role in ("aidjobs_app", "aidjobs_readonly"):
                assert in_migration[role].get(table, set()) == granted[role].get(table, set()), (
                    f"{path.name}: the grants on {table} to {role} must match 02_grants.sql")


def test_the_ci_stub_tables_are_the_production_tables():
    sql = (BACKEND / "tests" / "sql" / "role_stub_tables.sql").read_text(encoding="utf-8")
    assert _created_tables(sql) == PRODUCTION_TABLES
    with_rls = {m.group(1) for m in re.finditer(
        r"ALTER TABLE public\.(\w+) ENABLE ROW LEVEL SECURITY;", sql)}
    assert sql.count("ENABLE ROW LEVEL SECURITY") == len(with_rls)
    assert with_rls == PRODUCTION_TABLES - TABLES_WITHOUT_RLS


# ---------------------------------------------------------------------------
# The role files.
# ---------------------------------------------------------------------------


def test_no_role_file_holds_a_password():
    for path in sorted(ROLES_DIR.glob("*.sql")):
        assert not re.search(r"\bPASSWORD\s+'", path.read_text(encoding="utf-8"), re.I), path.name


def test_the_roles_have_the_planned_attributes_and_settings():
    sql = re.sub(r"--[^\n]*", "", (ROLES_DIR / "01_create_roles.sql").read_text(encoding="utf-8"))
    flat = " ".join(sql.split())
    for role, limit in (("aidjobs_app", 15), ("aidjobs_readonly", 2)):
        created = re.search(rf"CREATE ROLE {role} WITH ([^;]+);", flat).group(1).split()
        assert {"LOGIN", "NOSUPERUSER", "NOCREATEDB", "NOCREATEROLE", "NOINHERIT",
                "NOREPLICATION", "BYPASSRLS"} <= set(created)
        assert f"LIMIT {limit}" in " ".join(created)
        altered = re.search(rf"ALTER ROLE {role} WITH ([^;]+);", flat).group(1)
        assert "SUPERUSER" not in altered  # refused from a non-superuser on PostgreSQL 16 and later
        assert "REPLICATION" not in altered  # needs postgres to hold REPLICATION itself
        assert f"CONNECTION LIMIT {limit}" in altered and "BYPASSRLS" in altered
    settings = dict(re.findall(r"ALTER ROLE (aidjobs_\w+ SET \w+) = ([^;]+);", flat))
    assert settings == {
        "aidjobs_app SET statement_timeout": "'60s'",
        "aidjobs_app SET idle_in_transaction_session_timeout": "'5min'",
        "aidjobs_readonly SET default_transaction_read_only": "on",
        "aidjobs_readonly SET statement_timeout": "'15s'",
        "aidjobs_readonly SET idle_in_transaction_session_timeout": "'30s'",
    }


def test_the_verify_file_only_reads():
    sql = re.sub(r"--[^\n]*", "", (ROLES_DIR / "03_verify.sql").read_text(encoding="utf-8"))
    code = re.sub(r"'[^']*'", "''", sql)  # privilege names such as 'INSERT' are only text here
    assert code.lstrip().startswith("WITH")
    assert code.count(";") == 1
    writes = r"\b(INSERT|UPDATE|DELETE|GRANT|REVOKE|ALTER|CREATE|DROP|SET|TRUNCATE)\b"
    assert not re.search(writes, code)


def test_the_rollback_revokes_before_it_drops():
    sql = (ROLES_DIR / "04_rollback.sql").read_text(encoding="utf-8")
    assert sql.index("REVOKE ALL ON ALL TABLES") < sql.index("DROP ROLE")
    assert "IF EXISTS (SELECT 1 FROM pg_roles" in sql


def test_the_rollback_refuses_while_a_role_has_sessions():
    # PostgreSQL drops a role with open sessions; they then fail (the review, 5 November 2026).
    code = re.sub(r"--[^\n]*", "", (ROLES_DIR / "04_rollback.sql").read_text(encoding="utf-8"))
    check = code.index("FROM pg_stat_activity WHERE usename = name")
    assert check < code.index("RAISE EXCEPTION") < code.index("DROP ROLE")
    # The roles own nothing, and a managed database's admin login could not run these on them.
    assert not re.search(r"REASSIGN\s+OWNED|DROP\s+OWNED", code)


# ---------------------------------------------------------------------------
# The password helper.
# ---------------------------------------------------------------------------

# PostgreSQL 17.6's own verifier for this made-up password (CREATE ROLE ... PASSWORD, read from
# pg_authid in a throwaway local cluster, 5 November 2026).
VECTOR_TEXT = "FakeVectorOnly0000000000AidJobs0"
VECTOR = ("SCRAM-SHA-256$4096:BELu4QTYF/UMVJxq79slPA=="  # gitleaks:allow
          "$g1mYikvg544x+RXsoZ8l9MSDq/FwVCDIe5MZzIepNHc="  # gitleaks:allow
          ":UnsxPBgZqAi9a2p+MnUGZRJtvXj9tTLOBCs/3Fu2Wr0=")  # gitleaks:allow


def test_the_verifier_matches_postgresqls_own():
    helper = _load_script("db_role_password")
    salt = base64.b64decode(VECTOR.split(":", 1)[1].split("$", 1)[0])
    assert helper.scram_verifier(VECTOR_TEXT, salt) == VECTOR


def test_the_verifier_is_rfc_5802():
    helper = _load_script("db_role_password")
    salt = bytes(range(16))
    head, keys = helper.scram_verifier("A" * 30, salt, 4096).split("$", 2)[1:]
    assert head == "4096:" + base64.b64encode(salt).decode()
    salted = hashlib.pbkdf2_hmac("sha256", b"A" * 30, salt, 4096)
    stored, server = (base64.b64decode(k) for k in keys.split(":"))
    client = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    assert stored == hashlib.sha256(client).digest()
    assert server == hmac.new(salted, b"Server Key", hashlib.sha256).digest()


def test_the_statement_never_holds_the_password_and_uses_a_fresh_salt():
    helper = _load_script("db_role_password")
    secret = "Zq" * 20
    first = helper.statement("aidjobs_readonly", secret)
    second = helper.statement("aidjobs_readonly", secret)
    assert secret not in first
    shape = r"ALTER ROLE aidjobs_readonly WITH PASSWORD 'SCRAM-SHA-256\$4096:[^']+';"
    assert re.fullmatch(shape, first)
    assert first != second


@pytest.mark.parametrize("bad", [
    "short1", "x" * 23, "has space" + "x" * 20, "punct!" + "x" * 30, "é" * 30, "x" * 129,
])
def test_the_helper_refuses_a_password_outside_letters_and_digits(bad):
    helper = _load_script("db_role_password")
    with pytest.raises(ValueError):
        helper.statement("aidjobs_app", bad)


def test_the_helper_refuses_another_role():
    helper = _load_script("db_role_password")
    with pytest.raises(ValueError):
        helper.statement("postgres", "A" * 30)


def test_the_helper_prints_only_the_statement(capsys):
    helper = _load_script("db_role_password")
    secret = "Mx7" * 12
    assert helper.main(["--role", "aidjobs_app"], stdin=io.StringIO(secret + "\n")) == 0
    out, err = capsys.readouterr()
    assert secret not in out + err
    assert re.fullmatch(r"ALTER ROLE aidjobs_app WITH PASSWORD 'SCRAM-SHA-256\$[^']+';\n", out)
    piped = io.StringIO("\ufeff" + secret + "\r\n")  # Windows PowerShell's byte-order mark
    assert helper.main(["--role", "aidjobs_app"], stdin=piped) == 0
    assert capsys.readouterr().out.startswith("ALTER ROLE aidjobs_app WITH PASSWORD 'SCRAM-")
    assert helper.main(["--role", "aidjobs_app"], stdin=io.StringIO("short\n")) == 2
    out, err = capsys.readouterr()
    assert out == "" and "short" not in err.replace("refused", "")


# ---------------------------------------------------------------------------
# The read-only check.
# ---------------------------------------------------------------------------

FAKE_TEXT = "fake-" + "not-a-password"  # made up, and built at run time
FAKE_URL = f"postgresql://aidjobs_readonly.example:{FAKE_TEXT}@db.example.invalid:5432/postgres"


class _Cursor:
    def __init__(self, conn):
        self.conn = conn
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        assert self.conn.read_only_set, "a query ran before set_session(readonly=True)"
        self.conn.executed.append(sql)
        if self.conn.fail_on and self.conn.fail_on in sql:
            raise RuntimeError("relation at db.example.invalid does not exist")
        answers = {"SHOW transaction_read_only": self.conn.read_only,
                   "SELECT current_user": self.conn.role,
                   "SHOW default_transaction_read_only": "on"}
        self.result = answers.get(sql, 7)

    def fetchone(self):
        return (self.result,)


class _Conn:
    def __init__(self, read_only="on", role="aidjobs_readonly", fail_on=None):
        self.read_only, self.role, self.fail_on = read_only, role, fail_on
        self.read_only_set = False
        self.executed = []
        self.closed = self.rolled_back = False

    def set_session(self, readonly=None):
        assert readonly is True
        self.read_only_set = True

    def cursor(self):
        return _Cursor(self)

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def _check(conn=None, environ=None, connect=None):
    check = _load_script("db_readonly_check")
    lines = []
    connect = connect or (lambda url, **kwargs: conn)
    environ = {"AIDJOBS_READONLY_DB_URL": FAKE_URL} if environ is None else environ
    code = check.main(environ=environ, connect=connect, out=lines.append)
    text = "\n".join(lines)
    assert FAKE_TEXT not in text and "example" not in text
    return code, lines


def test_the_check_prints_counts_after_proving_the_session_read_only():
    conn = _Conn()
    code, lines = _check(conn)
    assert code == 0
    assert lines == [
        "transaction_read_only: on", "role: aidjobs_readonly", "role default read-only: on",
        "crawl locks: 7", "running runs: 7", "jobs: 7", "open jobs: 7", "sources: 7",
    ]
    assert conn.executed[:2] == ["SHOW transaction_read_only", "SELECT current_user"]
    allowed = ("SHOW", "SELECT", "SET LOCAL statement_timeout")
    assert all(s.startswith(allowed) for s in conn.executed)
    assert conn.rolled_back and conn.closed


def test_the_check_stops_when_the_session_is_not_read_only():
    conn = _Conn(read_only="off")
    code, lines = _check(conn)
    assert code == 1 and lines[-1] == "refused: the session is not read-only"
    assert conn.executed == ["SHOW transaction_read_only"] and conn.closed


def test_the_check_stops_when_signed_in_as_another_role():
    conn = _Conn(role="postgres")
    code, lines = _check(conn)
    assert code == 1 and lines[-1] == "refused: signed in as postgres, not aidjobs_readonly"
    assert not any("COUNT" in s for s in conn.executed)


def test_the_check_needs_the_variable_and_reads_no_env_file():
    code, lines = _check(environ={}, connect=lambda *a, **k: pytest.fail("connected"))
    assert code == 2 and "AIDJOBS_READONLY_DB_URL is not set" in lines[0]
    source = (BACKEND / "scripts" / "db_readonly_check.py").read_text(encoding="utf-8")
    assert "dotenv" not in source and ".env" not in source.replace("os.environ", "")


def test_the_check_shows_no_error_text():
    def refuse(url, **kwargs):
        raise RuntimeError(f"could not connect to server at {url}")

    assert _check(connect=refuse) == (1, ["could not connect (RuntimeError)"])
    conn = _Conn(fail_on="FROM jobs")
    code, lines = _check(conn)
    assert code == 1 and lines[-1] == "check failed (RuntimeError)" and conn.closed
