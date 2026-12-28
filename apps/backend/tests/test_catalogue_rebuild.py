"""Coalesced catalogue rebuild, batched title-facts, concurrency, startup order."""
from __future__ import annotations

import asyncio
import inspect
import threading
from typing import Any

import pytest

import orchestrator as orchestrator_module
from app import catalogue_rebuild as rebuild
from app import landings as landings_mod
from app import public_search_index as psi
from app import title_facts_cache as facts_cache
from app.title_facts import facts_of
from orchestrator import crawl_concurrency


@pytest.fixture(autouse=True)
def _clean_rebuild_state():
    rebuild.reset_for_tests()
    yield
    rebuild.reset_for_tests()


def test_schedule_skips_when_finish_failed(monkeypatch):
    calls: list[str] = []

    def boom() -> None:
        calls.append("pass")

    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", boom)
    rebuild.schedule_catalogue_rebuild(False)
    assert calls == []


def test_pass_rebuilds_facts_then_shared_catalogue(monkeypatch):
    order: list[str] = []
    loads = {"n": 0}
    jobs = [{"id": "j1", "org_name": "Org", "title": "Driver", "facts": {}}]

    def facts() -> int:
        order.append("facts")
        return 1

    def load() -> list[dict[str, Any]]:
        loads["n"] += 1
        order.append("load")
        return jobs

    def landings_from(rows: list[dict[str, Any]], **_kwargs: Any) -> int:
        order.append("landings")
        assert rows is jobs
        return 1

    def index_from(rows: list[dict[str, Any]], **kwargs: Any) -> int:
        order.append("index")
        assert rows is jobs
        assert "tombstones_at_start" in kwargs
        assert "generation" in kwargs
        return 1

    monkeypatch.setattr(facts_cache, "rebuild_sync", facts)
    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", load)
    monkeypatch.setattr(landings_mod, "rebuild_from_jobs", landings_from)
    monkeypatch.setattr(psi, "rebuild_from_jobs", index_from)

    rebuild._rebuild_pass_keep_previous_on_error()
    assert order == ["facts", "load", "landings", "index"]
    assert loads["n"] == 1


def test_failed_facts_rebuild_still_loads_catalogue(monkeypatch):
    order: list[str] = []

    def boom() -> int:
        order.append("facts")
        raise RuntimeError("db down")

    def load() -> list[dict[str, Any]]:
        order.append("load")
        return []

    monkeypatch.setattr(facts_cache, "rebuild_sync", boom)
    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", load)
    monkeypatch.setattr(
        landings_mod,
        "rebuild_from_jobs",
        lambda *_a, **_k: order.append("landings") or 0,
    )
    monkeypatch.setattr(
        psi, "rebuild_from_jobs", lambda *_a, **_k: order.append("index") or 0
    )

    rebuild._rebuild_pass_keep_previous_on_error()
    assert order == ["facts", "load", "landings", "index"]


def test_two_schedules_in_debounce_window_run_one_pass(monkeypatch):
    calls: list[str] = []

    def mark() -> None:
        calls.append("pass")

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0.05)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", mark)

    async def scenario() -> None:
        rebuild.schedule_catalogue_rebuild(True)
        rebuild.schedule_catalogue_rebuild(True)
        await asyncio.sleep(0.2)

    asyncio.run(scenario())
    assert calls == ["pass"]


def test_finish_during_pass_queues_one_follow_up(monkeypatch):
    calls: list[str] = []
    started = threading.Event()
    release = threading.Event()

    def slow() -> None:
        calls.append("pass")
        started.set()
        release.wait(timeout=5)

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0)
    # The 5-minute gap is tested in test_db_egress.
    monkeypatch.setattr(rebuild, "CHANGE_GAP_S", 0)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", slow)

    async def scenario() -> None:
        rebuild.schedule_catalogue_rebuild(True)
        assert await asyncio.to_thread(started.wait, 2)
        rebuild.schedule_catalogue_rebuild(True)
        rebuild.schedule_catalogue_rebuild(True)
        with rebuild._lock:
            assert rebuild._pending is True
        release.set()
        for _ in range(50):
            if calls == ["pass", "pass"]:
                break
            await asyncio.sleep(0.05)

    asyncio.run(scenario())
    assert calls == ["pass", "pass"]


def test_batch_facts_match_row_helper():
    row = {
        "id": "job-1",
        "title": "Education Officer, P-3, Fixed Term",
        "description_for_facts": "Lead education programmes.",
        "rolling_source": "",
        "contract_type": None,
        "is_remote": False,
        "advert_language": "en",
        "deadline": None,
        "source_id": "src",
        "org_name": "Org",
    }
    batched = facts_cache._facts_from_open_row(row)
    direct = facts_of(
        row["title"],
        row["description_for_facts"],
        contract_type=row["contract_type"],
        is_remote=row["is_remote"],
        advert_language=row["advert_language"],
        has_deadline=False,
        rolling_text="",
        source_id=row["source_id"],
        org_name=row["org_name"],
    )
    assert batched == direct
    source = inspect.getsource(facts_cache._load_open_job_facts)
    assert "fetchmany" in source
    assert "fetchall" not in source
    assert "name=cursor_name" in source
    assert facts_cache.TITLE_FACTS_FETCH_BATCH == 100


def test_landings_rebuild_from_jobs_matches_catalog_builder():
    jobs = [
        {
            "id": "a",
            "org_name": "Acme Relief",
            "title": "Driver",
            "location_raw": "Nairobi",
            "country_iso": "KE",
            "is_remote": False,
            "deadline": None,
            "apply_url": "https://ex.test/a",
            "last_seen_at": None,
            "facts": {},
            "org_type": "ngo",
        }
    ]
    n = landings_mod.rebuild_from_jobs(jobs)
    assert n >= 1
    catalog = landings_mod.get_cached_catalog()
    assert catalog is not None
    assert any(e.get("kind") == "org" for e in catalog)


def test_stale_search_rebuild_does_not_replace_newer_index():
    newer_jobs = [
        {
            "id": "newer",
            "title": "Newer",
            "org_name": "Org",
            "location_raw": "Nairobi",
            "country_iso": "KE",
            "is_remote": False,
            "deadline": None,
            "apply_url": "https://ex.test/newer",
            "last_seen_at": None,
            "org_type": "ngo",
            "facts": {},
        }
    ]
    older_jobs = [
        {
            "id": "older",
            "title": "Older",
            "org_name": "Org",
            "location_raw": "Nairobi",
            "country_iso": "KE",
            "is_remote": False,
            "deadline": None,
            "apply_url": "https://ex.test/older",
            "last_seen_at": None,
            "org_type": "ngo",
            "facts": {},
        }
    ]
    older = psi.begin_rebuild_generation()
    newer = psi.begin_rebuild_generation()
    psi.rebuild_from_jobs(newer_jobs, generation=newer)
    psi.rebuild_from_jobs(older_jobs, generation=older)
    assert {j["id"] for j in psi.get_cached_index()} == {"newer"}


def test_search_rebuild_from_jobs_publishes_rows():
    jobs = [
        {
            "id": "keep",
            "title": "Keep",
            "org_name": "Org",
            "location_raw": "Nairobi",
            "country_iso": "KE",
            "is_remote": False,
            "deadline": None,
            "apply_url": "https://ex.test/keep",
            "last_seen_at": None,
            "org_type": "ngo",
            "facts": {},
        }
    ]
    with psi._cv:
        psi._index = []
        psi._built = False
        psi._tombstones.clear()
    n = psi.rebuild_from_jobs(jobs)
    assert n == 1
    assert {j["id"] for j in psi.get_cached_index()} == {"keep"}


def test_crawl_concurrency_default_and_clamp(monkeypatch):
    monkeypatch.delenv("AIDJOBS_CRAWL_CONCURRENCY", raising=False)
    assert crawl_concurrency() == 1
    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "")
    assert crawl_concurrency() == 1
    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "nope")
    assert crawl_concurrency() == 1
    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "0")
    assert crawl_concurrency() == 1
    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "3")
    assert crawl_concurrency() == 3
    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "9")
    assert crawl_concurrency() == 3
    monkeypatch.setenv("AIDJOBS_CRAWL_CONCURRENCY", "2")
    assert crawl_concurrency() == 2


def test_startup_starts_scheduler_after_caches():
    import main as main_mod

    source = inspect.getsource(main_mod.lifespan)
    # W-57: one startup pass fills all three caches (it replaced three separate fills).
    pass_at = source.index("await ensure_startup_pass()")
    scheduler_at = source.index("await start_scheduler")
    ready_at = source.index("index_ready")
    assert pass_at < ready_at < scheduler_at
    for old in (
        "ensure_startup_rebuild()",
        "ensure_landings_startup()",
        "ensure_search_index_startup()",
    ):
        assert old not in source


def test_finish_run_schedules_one_catalogue_rebuild():
    source = inspect.getsource(orchestrator_module.CrawlerOrchestrator.finish_run)
    assert "schedule_catalogue_rebuild" in source
    assert "schedule_rebuild_after_finish" not in source


def test_daily_pass_once_schedules_catalogue_rebuild():
    source = inspect.getsource(orchestrator_module.CrawlerOrchestrator.daily_pass_once)
    assert "_schedule_catalogue_after_daily_pass" in source
    helper = inspect.getsource(
        orchestrator_module.CrawlerOrchestrator._schedule_catalogue_after_daily_pass
    )
    assert "schedule_catalogue_rebuild" in helper


def test_notify_skips_when_secret_unset(monkeypatch):
    from app import catalogue_revalidate as hook

    hook.reset_skip_log_for_tests()
    monkeypatch.delenv("AIDJOBS_REVALIDATE_SECRET", raising=False)
    called = {"n": 0}

    def post(_url: str, _token: str, _payload: dict) -> int:
        called["n"] += 1
        return 200

    assert hook.notify_frontend_catalogue_revalidate(post_impl=post) is False
    assert hook.notify_frontend_catalogue_revalidate(post_impl=post) is False
    assert called["n"] == 0


def test_notify_posts_secret_header_without_logging_it(monkeypatch):
    from app import catalogue_revalidate as hook

    seen: list[tuple[str, str]] = []

    def post(url: str, token: str, _payload: dict) -> int:
        seen.append((url, token))
        return 200

    assert (
        hook.notify_frontend_catalogue_revalidate(
            secret="unit-secret",
            origin="https://www.aidjobs.co",
            post_impl=post,
        )
        is True
    )
    assert seen == [("https://www.aidjobs.co/api/internal/revalidate-catalogue", "unit-secret")]


def test_changed_success_notifies_frontend(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0.05)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", lambda: True)
    monkeypatch.setattr(
        "app.catalogue_revalidate.notify_frontend_catalogue_revalidate",
        lambda **_: calls.append("hook"),
    )

    async def scenario() -> None:
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        await asyncio.sleep(0.25)

    asyncio.run(scenario())
    assert calls == ["hook"]


def test_idle_success_skips_frontend_notify(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0.05)
    monkeypatch.setattr(rebuild, "IDLE_GAP_S", 0)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", lambda: True)
    monkeypatch.setattr(
        "app.catalogue_revalidate.notify_frontend_catalogue_revalidate",
        lambda **_: calls.append("hook"),
    )

    async def scenario() -> None:
        rebuild.schedule_catalogue_rebuild(True, changed=False)
        await asyncio.sleep(0.25)

    asyncio.run(scenario())
    assert calls == []


def test_failed_pass_skips_frontend_notify(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0.05)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", lambda: False)
    monkeypatch.setattr(
        "app.catalogue_revalidate.notify_frontend_catalogue_revalidate",
        lambda **_: calls.append("hook"),
    )

    async def scenario() -> None:
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        await asyncio.sleep(0.25)

    asyncio.run(scenario())
    assert calls == []


def test_startup_success_notifies_frontend(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", lambda: True)
    monkeypatch.setattr(
        "app.catalogue_revalidate.notify_frontend_catalogue_revalidate",
        lambda **_: calls.append("hook"),
    )
    rebuild.run_startup_pass()
    assert calls == ["hook"]


def test_notify_failure_does_not_fail_the_pass(monkeypatch):
    monkeypatch.setattr(rebuild, "DEBOUNCE_S", 0.05)
    monkeypatch.setattr(rebuild, "_rebuild_pass_keep_previous_on_error", lambda: True)

    def boom(**_) -> None:
        raise RuntimeError("frontend down")

    monkeypatch.setattr(
        "app.catalogue_revalidate.notify_frontend_catalogue_revalidate",
        boom,
    )

    async def scenario() -> None:
        rebuild.schedule_catalogue_rebuild(True, changed=True)
        await asyncio.sleep(0.25)

    asyncio.run(scenario())
    assert rebuild.pass_running() is False
