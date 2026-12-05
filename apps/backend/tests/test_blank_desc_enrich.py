"""Blank-description enrich path (UNICEF Sites): helpers, persist update-only, lifecycle."""
from datetime import datetime, timezone

from contracts.lifecycle import run_lifecycle
from contracts.persist import persist_candidate, updated_ids
from crawler_v2.job_pages import (
    BLANK_DESC_ENRICH_RUN_KIND,
    SITES_WAF_BLANK_DESC_ENRICH_CAP,
    blank_desc_enrich_candidate,
)


class _Cursor:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.executed = []
        self._fetch = list(rows or [])

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if "FROM jobs WHERE canonical_hash" in sql:
            self._fetch = list(self.rows)

    def fetchall(self):
        return list(self._fetch)


def test_enrich_result_without_listing_is_never_counted():
    record = run_lifecycle(
        {
            "status": "ok",
            "message": "blank-desc enrich: opened 3, filled 2 (cap 3)",
            "counts": {"found": 0, "inserted": 0, "updated": 2, "observed": 0},
            "valid": 0,
        },
        active_at_start=200,
        matched_active=0,
    )
    assert record["listing_complete"] is None
    assert record["counted"] is False


def test_blank_desc_enrich_run_kind_constant():
    assert BLANK_DESC_ENRICH_RUN_KIND == "blank_desc_enrich"
    assert SITES_WAF_BLANK_DESC_ENRICH_CAP == 3


def test_persist_update_only_skips_create_without_insert():
    cursor = _Cursor(rows=[])
    outcome = persist_candidate(
        cursor,
        {
            "title": "New Role",
            "apply_url": "https://jobs.unicef.org/jobs/new/role",
            "description": "JD",
            "admitted": True,
            "source_id": "00000000-0000-0000-0000-000000000001",
        },
        observed_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
        heuristics=False,
        update_only=True,
    )
    assert outcome == "skipped_create"
    assert not any("INSERT INTO jobs" in (sql or "") for sql, _ in cursor.executed)


def test_updated_ids_from_recorded():
    assert updated_ids(
        [{"outcome": "updated", "job_id": "a"}, {"outcome": "created", "job_id": "b"}]
    ) == ["a"]


def test_orchestrator_wires_enrich_path():
    source = (
        __import__("pathlib").Path(__file__).resolve().parents[1] / "orchestrator.py"
    ).read_text(encoding="utf-8")
    assert "start_manual_enrich_run" in source
    assert "execute_enrich_run" in source
    assert "_floor_next_run_for_enrich" in source
    assert "mode == \"enrich\"" in source or "mode == 'enrich'" in source
    # Timeout / cancel / fail must keep mode=enrich (no listing _update_source).
    assert 'mode = "interrupted"' not in source.split("async def execute_enrich_run")[1].split(
        "async def _manual_run"
    )[0]
    assert "BLANK_DESC_ENRICH_RUN_KIND" in source
    assert "owner_kind == BLANK_DESC_ENRICH_RUN_KIND" in source


def test_admin_enrich_endpoint_host_gate_wired():
    source = (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "app"
        / "crawler_admin.py"
    ).read_text(encoding="utf-8")
    assert 'enrich_blank' in source
    assert "is_unicef_sites_careers_url" in source
    assert "ENRICH_QUIET" in source


def test_simple_crawler_excludes_enrich_from_kept_row_and_gates_apply_host():
    source = (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "crawler_v2"
        / "simple_crawler.py"
    ).read_text(encoding="utf-8")
    assert "run_kind IS NULL OR run_kind <> %s" in source
    assert "Blank-desc enrich skipped non-UNICEF apply URL" in source


def test_candidate_does_not_clear_deadline_when_detail_omits_it():
    stored = {
        "title": "T",
        "apply_url": "https://jobs.unicef.org/jobs/1/t",
        "source_id": "s",
        "deadline": "2026-12-20",
        "location_raw": "Croatia",
        "country": "Croatia",
        "country_iso": "HR",
    }
    candidate = blank_desc_enrich_candidate(
        stored,
        {
            "description": "Body. Closing date: 1 January 2026.",
            "deadline": "2026-01-01",
            "location_raw": "Somewhere else",
            "country": "Kenya",
            "country_iso": "KE",
        },
    )
    assert candidate["description"] == "Body. Closing date: 1 January 2026."
    assert candidate["deadline"] == "2026-12-20"
    assert candidate["location_raw"] == "Croatia"
    assert candidate["country"] == "Croatia"
    assert candidate["country_iso"] == "HR"
