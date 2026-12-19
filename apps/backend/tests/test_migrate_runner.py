"""T1-05 / W-70: migration manifest and runner behaviour (no production DB)."""
from __future__ import annotations

import hashlib
import importlib.util
import os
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
