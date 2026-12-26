"""Gate 7 search: crawl saves commit, and public search has no Meilisearch path. Fakes only."""
import ast
import asyncio
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.search import SearchService
from app.search_projection import commit_and_schedule
from contracts.identity import algorithm_a, algorithm_b
from contracts.persist import LOAD_COLUMNS, persist_candidate

ROOT = Path(__file__).resolve().parents[1]
TITLE = "Programme Officer"
URL = "https://example.org/jobs/1"
WHEN = datetime(2026, 10, 5, tzinfo=timezone.utc)


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []
        self._sql = ""

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        self._sql = sql

    def fetchall(self):
        if self._sql.lstrip().upper().startswith("SELECT"):
            return list(self.rows)
        return []


class Conn:
    def __init__(self, fail=False):
        self.fail = fail
        self.committed = False

    def commit(self):
        if self.fail:
            raise RuntimeError("commit failed")
        self.committed = True


def _stored(**overrides):
    row = {name: None for name in LOAD_COLUMNS}
    row.update(
        {
            "id": "row-1",
            "canonical_hash": algorithm_a(TITLE, URL),
            "title": TITLE,
            "apply_url": URL,
            "advert_language": "en",
            "work_modality": "unknown",
            "status": "active",
        }
    )
    row.update(overrides)
    return row


def _candidate(**overrides):
    payload = {"title": TITLE, "apply_url": URL, "admitted": True}
    payload.update(overrides)
    return payload


def _record(cursor, **kwargs):
    recorded = []
    outcome = persist_candidate(
        cursor,
        _candidate(**kwargs),
        observed_at=WHEN,
        heuristics=False,
        recorded=recorded,
    )
    return outcome, recorded, cursor.statements


def test_created_records_the_inserted_row_id():
    outcome, recorded, statements = _record(FakeCursor([]))
    assert outcome == "created"
    insert_params = next(params for sql, params in statements if sql.startswith("INSERT"))
    assert recorded == [{"outcome": "created", "job_id": str(insert_params[0])}]


def test_updated_and_seen_again_record_the_stored_row_id():
    updated, recorded, _statements = _record(
        FakeCursor([_stored(city="Nairobi")]),
        city="Mombasa",
        id="candidate-id",
    )
    assert updated == "updated"
    assert recorded == [{"outcome": "updated", "job_id": "row-1"}]

    seen, recorded, statements = _record(
        FakeCursor([_stored(deleted_at=WHEN, city="Nairobi")]),
        city="Mombasa",
        id="candidate-id",
    )
    assert seen == "seen_again"
    assert recorded == [{"outcome": "seen_again", "job_id": "row-1"}]
    assert all(not sql.startswith("INSERT") for sql, _params in statements)


def test_unchanged_rejected_and_conflict_are_not_projected():
    unchanged, recorded, _statements = _record(FakeCursor([_stored()]))
    assert unchanged == "unchanged"
    assert recorded == []

    rejected, recorded, statements = _record(
        FakeCursor([]),
        apply_url="https://placeholder.missing-url/abc",
    )
    assert rejected == "rejected"
    assert recorded == []
    assert statements == []

    first = _stored(id="row-1", canonical_hash=algorithm_a(TITLE, URL))
    second = _stored(id="row-2", canonical_hash=algorithm_b(TITLE, URL, "REF-1"))
    cursor = FakeCursor([first, second])
    outcome = persist_candidate(
        cursor,
        _candidate(),
        observed_at=WHEN,
        heuristics=True,
        reference="REF-1",
        recorded=(recorded := []),
    )
    assert outcome == "identity_conflict"
    assert recorded == []


class _Loop:
    def __init__(self):
        self.scheduled = []

    def call_soon_threadsafe(self, callback, *args):
        self.scheduled.append(callback)


def test_the_crawl_save_commits_and_schedules_nothing():
    conn = Conn()
    loop = _Loop()
    commit_and_schedule(conn, [{"outcome": "created", "job_id": "job-1"}], loop=loop)
    assert conn.committed is True
    assert loop.scheduled == []

    failing = Conn(fail=True)
    with pytest.raises(RuntimeError, match="commit failed"):
        commit_and_schedule(failing, [{"outcome": "updated", "job_id": "job-1"}], loop=loop)
    assert failing.committed is False
    assert loop.scheduled == []


def test_crawlers_commit_through_one_step_and_never_reindex():
    html = (ROOT / "crawler_v2" / "simple_crawler.py").read_text(encoding="utf-8")
    assert "commit_and_schedule" in html
    assert "reindex_jobs" not in html
    # W-35 3b: RSS/API use the one HTML save step (no private commit_and_schedule).
    for name in ("rss_crawler.py", "api_crawler.py"):
        text = (ROOT / "crawler_v2" / name).read_text(encoding="utf-8")
        assert "SimpleCrawler(self.db_url).save_jobs" in text
        assert "commit_and_schedule" not in text
        assert "reindex_jobs" not in text
    orchestrator = (ROOT / "orchestrator.py").read_text(encoding="utf-8")
    assert "reindex_jobs" not in orchestrator


def _imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize(
    "module", ["app/search.py", "app/search_projection.py", "app/job_management.py"]
)
def test_the_search_and_job_modules_import_no_meilisearch_client(module):
    assert "meilisearch" not in _imported_modules(ROOT / module)


def test_visitor_filters_reach_only_the_database_search(monkeypatch):
    """T8-11: no Meilisearch filter is built from visitor input, even with the old settings set."""
    monkeypatch.setenv("MEILISEARCH_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("MEILISEARCH_KEY", "probe-" + "value")
    hostile = "x' OR status = 'expired"
    calls = []

    class Service(SearchService):
        def __init__(self):
            self.db_enabled = True

        async def _search_database(self, q, page, size, filters, sort=None):
            calls.append((q, dict(filters)))
            return {"items": [{"id": "job-1", "title": TITLE}], "total": 1, "page": page,
                    "size": size}

    result = asyncio.run(
        Service().search_query(q=hostile, org_type=hostile, mission_tags=[hostile])
    )

    assert result["status"] == "ok"
    assert result["data"]["source"] == "db"
    assert [item["id"] for item in result["data"]["items"]] == ["job-1"]
    assert len(calls) == 1
    assert calls[0][0] == hostile
    assert not hasattr(SearchService, "_search_meilisearch")


def test_the_old_search_settings_do_not_start_a_search_engine(monkeypatch):
    monkeypatch.setenv("MEILISEARCH_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("MEILISEARCH_KEY", "probe-" + "value")
    service = SearchService()
    assert service.meili_enabled is False
    assert service.meili_client is None
    not_configured = {"enabled": False, "error": "Meilisearch not configured"}
    assert asyncio.run(service.get_search_status()) == not_configured
    assert asyncio.run(service.get_search_settings()) == not_configured

