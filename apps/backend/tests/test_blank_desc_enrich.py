"""Blank-description enrich path (UNICEF Sites): helpers, persist update-only, lifecycle."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import MagicMock

from contracts.lifecycle import run_lifecycle
from contracts.persist import persist_candidate, updated_ids
from crawler_v2.job_pages import (
    BLANK_DESC_ENRICH_RUN_KIND,
    SITES_WAF_BLANK_DESC_ENRICH_CAP,
    blank_desc_enrich_candidate,
)
from orchestrator import (
    ENRICH_AUTOPILOT_ZERO_STREAK,
    CrawlerOrchestrator,
    blank_desc_enrich_autopilot_enabled,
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
    assert "enrich_blank_due_once" in source
    assert "BLANK_DESC_ENRICH_AUTOPILOT" in source
    assert "await self.enrich_blank_due_once()" in source
    assert "_enrich_autopilot_refuse_wait" in source
    assert "s.next_run_at IS NOT NULL" in source
    assert "status IN ('ok', 'warn', 'fail', 'failed')" in source
    floor_body = source.split("def _floor_next_run_for_enrich")[1].split(
        "def _finish"
    )[0]
    assert "if not refused:" in floor_body
    assert "SITES_WAF_ENRICH_QUIET_SECONDS" not in floor_body
    scheduler = source.split("async def scheduler_loop")[1].split("async def start")[0]
    assert scheduler.index("run_due_sources_once") < scheduler.index(
        "enrich_blank_due_once"
    )


def test_blank_desc_enrich_autopilot_enabled(monkeypatch):
    monkeypatch.delenv("BLANK_DESC_ENRICH_AUTOPILOT", raising=False)
    assert blank_desc_enrich_autopilot_enabled() is False
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "0")
    assert blank_desc_enrich_autopilot_enabled() is False
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "1")
    assert blank_desc_enrich_autopilot_enabled() is True
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "YES")
    assert blank_desc_enrich_autopilot_enabled() is True
    assert ENRICH_AUTOPILOT_ZERO_STREAK == 3


def test_floor_next_run_for_enrich_success_is_noop():
    orch = object.__new__(CrawlerOrchestrator)
    cur = MagicMock()
    orch._floor_next_run_for_enrich(cur, "sid", refused=False)
    assert cur.execute.call_count == 0
    orch._floor_next_run_for_enrich(cur, "sid", refused=True)
    assert cur.execute.call_count == 1
    sql, params = cur.execute.call_args[0]
    assert "UPDATE sources SET" in sql
    assert "next_run_at" in sql
    assert params[0] == "86400 seconds"
    assert params[1] == "sid"


def test_finish_enrich_stamps_refused_into_message(monkeypatch):
    """Timeout/error replacements must still store refused: for the 24h autopilot gate."""
    orch = object.__new__(CrawlerOrchestrator)
    captured = {}

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            if "UPDATE crawl_logs SET" in sql and "duration_ms" in sql:
                captured["message"] = params[6]
                self._fetch = ("run-1", 0)
            else:
                self._fetch = None

        def fetchone(self):
            return getattr(self, "_fetch", None)

    class _Conn:
        def cursor(self):
            return _Cur()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    orch._get_db_conn = lambda: _Conn()
    orch._record_lifecycle = lambda *a, **k: {"counted": False}
    orch._record_expiry = lambda *a, **k: ([], [])
    orch._floor_next_run_for_enrich = lambda *a, **k: None
    ok = orch._finish(
        "sid",
        "run-1",
        {
            "status": "interrupted",
            "message": "Interrupted: enrich time limit",
            "refused": True,
            "counts": {},
        },
        mode="enrich",
        health=0,
    )
    assert ok is True
    assert captured["message"].lower().startswith("refused:")


def test_enrich_blank_due_once_disabled(monkeypatch):
    monkeypatch.delenv("BLANK_DESC_ENRICH_AUTOPILOT", raising=False)
    orch = object.__new__(CrawlerOrchestrator)
    assert asyncio.run(orch.enrich_blank_due_once()) == {
        "started": 0,
        "reason": "disabled",
    }


def test_enrich_blank_due_once_skips_queued(monkeypatch):
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "1")
    orch = object.__new__(CrawlerOrchestrator)
    orch._queued = {"unicef-1"}
    orch._enrich_autopilot_candidates = lambda: [
        {
            "id": "unicef-1",
            "org_name": "UNICEF",
            "careers_url": "https://jobs.unicef.org/jobs/search",
        }
    ]
    assert asyncio.run(orch.enrich_blank_due_once()) == {
        "started": 0,
        "reason": "queued",
    }


def test_enrich_blank_due_once_pauses_on_zero_streak(monkeypatch):
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "1")
    orch = object.__new__(CrawlerOrchestrator)
    orch._queued = set()
    orch._enrich_autopilot_pause_logged = set()
    orch._enrich_autopilot_candidates = lambda: [
        {
            "id": "unicef-1",
            "org_name": "UNICEF",
            "careers_url": "https://jobs.unicef.org/jobs/search",
        }
    ]
    orch._enrich_autopilot_refuse_wait = lambda _sid: False
    orch._enrich_autopilot_zero_streak = lambda _sid: True
    assert asyncio.run(orch.enrich_blank_due_once()) == {
        "started": 0,
        "reason": "paused_zero_fills",
    }
    assert asyncio.run(orch.enrich_blank_due_once()) == {
        "started": 0,
        "reason": "paused_zero_fills",
    }
    assert orch._enrich_autopilot_pause_logged == {"unicef-1"}


def test_enrich_blank_due_once_skips_refused_wait(monkeypatch):
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "1")
    orch = object.__new__(CrawlerOrchestrator)
    orch._queued = set()
    orch._enrich_autopilot_pause_logged = set()
    orch._enrich_autopilot_candidates = lambda: [
        {
            "id": "unicef-1",
            "org_name": "UNICEF",
            "careers_url": "https://jobs.unicef.org/jobs/search",
        }
    ]
    orch._enrich_autopilot_refuse_wait = lambda _sid: True
    assert asyncio.run(orch.enrich_blank_due_once()) == {
        "started": 0,
        "reason": "refused_wait",
    }


def test_enrich_blank_due_once_skips_quiet(monkeypatch):
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "1")
    orch = object.__new__(CrawlerOrchestrator)
    orch._queued = set()
    orch._enrich_autopilot_pause_logged = set()
    orch._enrich_autopilot_candidates = lambda: [
        {
            "id": "unicef-1",
            "org_name": "UNICEF",
            "careers_url": "https://jobs.unicef.org/jobs/search",
        }
    ]
    orch._enrich_autopilot_refuse_wait = lambda _sid: False
    orch._enrich_autopilot_zero_streak = lambda _sid: False

    async def quiet(_source):
        return None, False, "quiet"

    orch.start_manual_enrich_run = quiet
    assert asyncio.run(orch.enrich_blank_due_once()) == {
        "started": 0,
        "reason": "quiet",
    }


def test_enrich_blank_due_once_starts(monkeypatch):
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "1")
    orch = object.__new__(CrawlerOrchestrator)
    orch._queued = set()
    orch._enrich_autopilot_pause_logged = set()
    orch._enrich_autopilot_candidates = lambda: [
        {
            "id": "unicef-1",
            "org_name": "UNICEF",
            "careers_url": "https://jobs.unicef.org/jobs/search",
        }
    ]
    orch._enrich_autopilot_refuse_wait = lambda _sid: False
    orch._enrich_autopilot_zero_streak = lambda _sid: False

    async def start(_source):
        return "run-abc", True, None

    orch.start_manual_enrich_run = start
    assert asyncio.run(orch.enrich_blank_due_once()) == {
        "started": 1,
        "run_id": "run-abc",
    }


def test_enrich_blank_due_once_none_when_no_candidates(monkeypatch):
    monkeypatch.setenv("BLANK_DESC_ENRICH_AUTOPILOT", "1")
    orch = object.__new__(CrawlerOrchestrator)
    orch._queued = set()
    orch._enrich_autopilot_candidates = lambda: []
    assert asyncio.run(orch.enrich_blank_due_once()) == {
        "started": 0,
        "reason": "none",
    }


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
