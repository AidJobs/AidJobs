"""T2-05 Slice C: EIN name match (fixtures only; no live DB/BMF)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from contracts.ein_match import (
    MATCH_BASIS_BMF_NAME,
    MATCH_BASIS_UNMATCHED,
    STATUS_AMBIGUOUS,
    STATUS_MATCHED,
    STATUS_UNMATCHED,
    apply_payload,
    build_bmf_name_index,
    d5_excluded_reason,
    match_organisation_name,
    match_organisations,
    normalize_name,
    normalize_name_secondary,
    BmfRecord,
)

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "apps" / "backend" / "scripts" / "match_organisation_eins.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("match_organisation_eins", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_normalize_name_primary_and_secondary():
    assert normalize_name("  The Aid Jobs, Inc. ") == "AID JOBS INC"
    assert normalize_name_secondary("  The Aid Jobs, Inc. ") == "AID JOBS"
    assert normalize_name("Foo LLC") == "FOO LLC"
    assert normalize_name_secondary("Foo LLC") == "FOO"
    assert normalize_name("Acme Foundation") == "ACME FOUNDATION"
    assert normalize_name_secondary("Acme Foundation") == "ACME"
    # Museums / institutes keep INSTITUTE (not a secondary suffix).
    assert "INSTITUTE" in normalize_name("Pacific Research Institute")
    assert "INSTITUTE" in normalize_name_secondary("Pacific Research Institute")


def test_strict_match_exact_normalized_name():
    index = build_bmf_name_index(
        [
            {
                "EIN": "123456789",
                "NAME": "AID JOBS FOUNDATION",
                "STATUS": "01",
                "SUBSECTION": "03",
                "FOUNDATION": "15",
            },
            # Inactive must not match.
            {
                "EIN": "999999999",
                "NAME": "AID JOBS FOUNDATION",
                "STATUS": "12",
                "SUBSECTION": "03",
                "FOUNDATION": "15",
            },
        ]
    )
    result = match_organisation_name("Aid Jobs Foundation", index)
    assert result.status == STATUS_MATCHED
    assert result.ein == "123456789"
    assert result.irs_subsection == "03"
    assert result.ein_match_basis == MATCH_BASIS_BMF_NAME
    assert result.excluded_reason is None

    # Secondary-only closeness is not an auto-match (strict primary equality).
    no_suffix_org = match_organisation_name("Aid Jobs", index)
    assert no_suffix_org.status == STATUS_UNMATCHED


def test_ambiguous_and_unmatched():
    index = build_bmf_name_index(
        [
            {
                "EIN": "111111111",
                "NAME": "SHARED NAME INC",
                "STATUS": "01",
                "SUBSECTION": "03",
                "FOUNDATION": "15",
            },
            {
                "EIN": "222222222",
                "NAME": "Shared Name, Inc.",
                "STATUS": "02",
                "SUBSECTION": "03",
                "FOUNDATION": "15",
            },
        ]
    )
    amb = match_organisation_name("Shared Name Inc", index)
    assert amb.status == STATUS_AMBIGUOUS
    assert set(amb.candidate_eins) == {"111111111", "222222222"}
    assert amb.ein is None

    miss = match_organisation_name("No Such Org", index)
    assert miss.status == STATUS_UNMATCHED
    assert miss.ein is None


def test_d5_exclusions_university_hospital_c5_c6_non_c3():
    uni = BmfRecord(
        ein="1",
        name="STATE UNIVERSITY OF EXAMPLE",
        status="01",
        subsection="03",
        foundation="15",
    )
    assert d5_excluded_reason(uni) == "university"
    assert (
        d5_excluded_reason(
            BmfRecord("2", "SOME CHARITY", "01", "03", "11")
        )
        == "university"
    )
    assert (
        d5_excluded_reason(
            BmfRecord("3", "CITY HOSPITAL", "01", "03", "15")
        )
        == "hospital"
    )
    assert (
        d5_excluded_reason(
            BmfRecord("4", "TRADE GROUP", "01", "06", "00")
        )
        == "c6"
    )
    assert (
        d5_excluded_reason(
            BmfRecord("5", "UNION LOCAL", "01", "05", "00")
        )
        == "c5"
    )
    assert (
        d5_excluded_reason(
            BmfRecord("6", "SOCIAL CLUB", "01", "07", "00")
        )
        == "non_c3"
    )
    # Museum / institute names alone are not excluded.
    museum = BmfRecord(
        ein="7",
        name="CITY MUSEUM OF ART",
        status="01",
        subsection="03",
        foundation="15",
    )
    assert d5_excluded_reason(museum) is None
    institute = BmfRecord(
        ein="8",
        name="PACIFIC RESEARCH INSTITUTE",
        status="01",
        subsection="03",
        foundation="15",
    )
    assert d5_excluded_reason(institute) is None


def test_match_organisations_and_apply_payload():
    index = build_bmf_name_index(
        [
            {
                "EIN": "555555555",
                "NAME": "OPEN SOCIETY FOUNDATION",
                "STATUS": "01",
                "SUBSECTION": "03",
                "FOUNDATION": "15",
            },
            {
                "EIN": "666666666",
                "NAME": "EXAMPLE UNIVERSITY",
                "STATUS": "01",
                "SUBSECTION": "03",
                "FOUNDATION": "15",
            },
        ]
    )
    orgs = [
        {"id": "a", "name": "Open Society Foundation"},
        {"id": "b", "name": "Example University"},
        {"id": "c", "name": "Unknown Charity"},
        {
            "id": "d",
            "name": "Open Society Foundation",
            "ein": "555555555",
            "irs_subsection": "03",
            "ein_match_basis": MATCH_BASIS_BMF_NAME,
            "excluded_reason": None,
        },
    ]
    results = match_organisations(orgs, index)
    by_id = {r["id"]: r for r in results}
    assert by_id["a"]["status"] == STATUS_MATCHED
    assert by_id["a"]["ein"] == "555555555"
    assert by_id["b"]["excluded_reason"] == "university"
    assert by_id["c"]["status"] == STATUS_UNMATCHED
    assert by_id["c"]["ein_match_basis"] == MATCH_BASIS_UNMATCHED

    assert apply_payload(by_id["a"]) == {
        "ein": "555555555",
        "irs_subsection": "03",
        "ein_match_basis": MATCH_BASIS_BMF_NAME,
        "excluded_reason": None,
    }
    assert apply_payload(by_id["b"])["excluded_reason"] == "university"
    assert apply_payload(by_id["c"]) == {
        "ein": None,
        "irs_subsection": None,
        "ein_match_basis": MATCH_BASIS_UNMATCHED,
        "excluded_reason": None,
    }
    # Already written → no change.
    assert apply_payload(by_id["d"]) is None

    amb = {
        "status": STATUS_AMBIGUOUS,
        "ein": None,
        "candidate_eins": ["1", "2"],
    }
    assert apply_payload(amb) is None


def test_script_update_sql_touches_only_tax_fields():
    mod = _load_script()
    sql = mod.UPDATE_SQL.lower()
    set_clause = sql.split("where", 1)[0]
    for required in (
        "ein",
        "irs_subsection",
        "ein_match_basis",
        "ein_matched_at",
        "excluded_reason",
        "updated_at",
    ):
        assert required in set_clause
    assert "jobs" not in sql
    assert "organisation_id" not in set_clause
    assert "slug" not in set_clause
    assert "website_url" not in set_clause
    # Must not overwrite organisations.status.
    assert "set status" not in set_clause.replace("ein_match_basis", "")
    assert ", status" not in set_clause and " status =" not in set_clause


def test_script_dry_run_role_gates_and_names_file(tmp_path):
    mod = _load_script()

    # Tiny synthetic BMF tree.
    bmf_dir = tmp_path / "raw"
    bmf_dir.mkdir()
    for name in mod.BMF_FILES:
        if name == "irs_eo1.csv":
            (bmf_dir / name).write_text(
                "EIN,NAME,STATUS,SUBSECTION,FOUNDATION\n"
                "123456789,TEST CHARITY INC,01,03,15\n",
                encoding="utf-8",
            )
        else:
            (bmf_dir / name).write_text(
                "EIN,NAME,STATUS,SUBSECTION,FOUNDATION\n",
                encoding="utf-8",
            )

    names = tmp_path / "names.txt"
    names.write_text("Test Charity Inc\nMissing Org\n", encoding="utf-8")

    lines: list[str] = []
    code = mod.main(
        ["--bmf-dir", str(bmf_dir), "--names-file", str(names), "--samples", "5"],
        environ={},
        connect=None,
        out=lines.append,
    )
    assert code == 0
    assert any("matched: 1" in line for line in lines)
    assert any("unmatched: 1" in line for line in lines)
    assert any("dry-run (names-file" in line for line in lines)

    # --apply + --names-file refused.
    assert (
        mod.main(
            ["--apply", "--bmf-dir", str(bmf_dir), "--names-file", str(names)],
            environ={},
            out=lambda *_: None,
        )
        == 2
    )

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
                ("name",),
                ("ein",),
                ("irs_subsection",),
                ("ein_match_basis",),
                ("excluded_reason",),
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

    bad_dry = _Conn(_Cur(read_only="on", role="aidjobs_app"))
    assert (
        mod.main(
            ["--bmf-dir", str(bmf_dir)],
            environ={"AIDJOBS_READONLY_DB_URL": "postgresql://x"},
            connect=lambda *a, **k: bad_dry,
            out=lambda *_: None,
        )
        == 1
    )

    bad_apply = _Conn(_Cur(read_only="off", role="aidjobs_readonly"))
    assert (
        mod.main(
            ["--apply", "--bmf-dir", str(bmf_dir)],
            environ={"DATABASE_URL": "postgresql://x"},
            connect=lambda *a, **k: bad_apply,
            out=lambda *_: None,
        )
        == 1
    )

    rows = [
        ("org-1", "Test Charity Inc", None, None, None, None),
    ]
    good = _Conn(_Cur(read_only="on", role="aidjobs_readonly", rows=rows))
    lines = []
    assert (
        mod.main(
            ["--bmf-dir", str(bmf_dir), "--samples", "1"],
            environ={"AIDJOBS_READONLY_DB_URL": "postgresql://x"},
            connect=lambda *a, **k: good,
            out=lines.append,
        )
        == 0
    )
    assert good.readonly_set is True
    assert good.committed == 0
    assert good.rolled == 1
    assert not any(
        sql.lstrip().upper().startswith("UPDATE") for sql, _ in good.cur.executed
    )

    apply_cur = _Cur(read_only="off", role="aidjobs_app", rows=rows)
    apply_conn = _Conn(apply_cur)
    assert (
        mod.main(
            ["--apply", "--bmf-dir", str(bmf_dir), "--samples", "0"],
            environ={"AIDJOBS_APP_DB_URL": "postgresql://x"},
            connect=lambda *a, **k: apply_conn,
            out=lambda *_: None,
        )
        == 0
    )
    assert apply_conn.committed == 1
    updates = [
        (sql, params)
        for sql, params in apply_cur.executed
        if sql.lstrip().upper().startswith("UPDATE")
    ]
    assert len(updates) == 1
    assert updates[0][1]["ein"] == "123456789"
    assert updates[0][1]["ein_match_basis"] == MATCH_BASIS_BMF_NAME
    set_clause = updates[0][0].lower().split("where", 1)[0]
    assert "organisation_id" not in set_clause
    assert "jobs" not in updates[0][0].lower()
