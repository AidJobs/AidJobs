"""R-2: the revalidate hook names the changed landing paths, and home and the sitemaps only when
they changed.

The passes run the real catalogue pass and the real open-job loader over a fake database
connection (as in test_catalogue_fingerprint). What a landing serves is read back through
landings.find_landing, the function behind /api/public/landings/{kind}/{slug}, so the expected
paths never come from the digest code under test.
"""
from __future__ import annotations

import copy
import json
import logging
import random
from datetime import date, datetime, timezone
from typing import Any

import psycopg2
import pytest

from app import catalogue_rebuild as rebuild
from app import catalogue_revalidate
from app import catalogue_targets as targets
from app import landings as landings_mod
from app import public_search_index as psi
from app import title_facts_cache as facts_cache
from app.db_config import db_config

N_JOBS = 160
SEEN = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
TITLES = (
    "Education Officer, P-3, Fixed Term",
    "Programme Manager - Nutrition",
    "Finance Assistant (Remote)",
    "Senior Humanitarian Advisor",
    "National Consultant - WASH, Home-based",
    "Driver",
)
ORGS = ("Acme Relief", "World Food Org", "Charity Trust", "Hope Foundation")
ORG_TYPES = ("ngo", "un", "charity", "foundation")


def _db_row(i: int) -> dict[str, Any]:
    us = i % 5 == 0
    return {
        "id": f"00000000-0000-4000-8000-{i:012d}",
        "title": TITLES[i % len(TITLES)],
        "org_name": ORGS[i % len(ORGS)],
        "location_raw": "New York, NY" if us else "Nairobi, Kenya",
        "country_iso": "US" if us else "KE",
        "us_state": "NY" if us else None,
        "is_remote": i % 4 == 0,
        "deadline": date(2099, 1, 1 + i % 28) if i % 3 else None,
        "apply_url": f"https://example.org/jobs/{i}",
        "last_seen_at": SEEN,
        "source_id": f"10000000-0000-4000-8000-00000000000{i % 3}",
        "org_type": ORG_TYPES[i % len(ORG_TYPES)],
        "ein": "12-3456789" if us else None,
        "excluded_reason": None,
    }


class _FakeCursor:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *_exc: Any) -> None:
        return None

    def execute(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def fetchall(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._rows]


class _FakeConn:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def __enter__(self) -> "_FakeConn":
        return self

    def __exit__(self, *_exc: Any) -> None:
        return None

    def cursor(self, **_kwargs: Any) -> _FakeCursor:
        return _FakeCursor(self._rows)

    def close(self) -> None:
        return None


class _Db:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.reads = 0
        self._rng = random.Random(11)

    def connect(self, **_kwargs: Any) -> _FakeConn:
        self.reads += 1
        shuffled = copy.deepcopy(self.rows)
        self._rng.shuffle(shuffled)
        return _FakeConn(shuffled)


class _Hook:
    def __init__(self) -> None:
        self.answer: Any = True
        self.sent: list[dict[str, Any]] = []

    def __call__(self, *, targets: Any = None) -> Any:
        self.sent.append(copy.deepcopy(targets))
        return self.answer

    @property
    def last(self) -> dict[str, Any]:
        return self.sent[-1]


def _forget_process_memory() -> None:
    rebuild.reset_for_tests()
    with landings_mod._lock:
        landings_mod._catalog = None
        landings_mod._rebuilding = False
        landings_mod._rebuild_pending = False
    with psi._cv:
        psi._index = []
        psi._built = False
        psi._tombstones = set()
        psi._rebuilding = False
        psi._rebuild_pending = False
    psi._last_failed_at = None
    psi.clear_result_cache()


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("AIDJOBS_DATA_DIR", raising=False)
    monkeypatch.delenv("AIDJOBS_GIT_SHA", raising=False)
    monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    facts_cache._reset_cache_for_tests()
    _forget_process_memory()
    yield
    facts_cache._reset_cache_for_tests()
    _forget_process_memory()


@pytest.fixture
def world(monkeypatch):
    db = _Db([_db_row(i) for i in range(N_JOBS)])
    monkeypatch.setattr(psycopg2, "connect", db.connect)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    monkeypatch.setattr(facts_cache, "rebuild_sync", lambda: facts_cache.cache_size())
    hook = _Hook()
    monkeypatch.setattr("app.catalogue_revalidate.notify_frontend_catalogue_revalidate", hook)
    return {"db": db, "hook": hook}


@pytest.fixture
def saved(monkeypatch, tmp_path):
    monkeypatch.setenv("AIDJOBS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIDJOBS_GIT_SHA", "abc1234")
    return tmp_path


def _changed_pass() -> None:
    with rebuild._lock:
        rebuild._requests["changed"] += 1
        gen = rebuild._gen
    rebuild._after_sleep(gen)


def _idle_pass() -> None:
    with rebuild._lock:
        rebuild._requests["idle"] += 1
        gen = rebuild._gen
    rebuild._after_sleep(gen)


def _strip(payload: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in payload.items() if k != "last_seen_at"}
    out["jobs"] = [{k: v for k, v in j.items() if k != "last_seen_at"} for j in payload["jobs"]]
    return out


def _served_landings() -> dict[str, Any]:
    """Every landing's detail payload as the API serves it, minus last_seen_at."""
    catalog = landings_mod.get_cached_catalog()
    assert catalog is not None
    return {
        e["path"]: copy.deepcopy(_strip(landings_mod.find_landing(catalog, e["kind"], e["slug"])))
        for e in catalog
    }


def _differing(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    return sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))


def _home_ids() -> set[str]:
    ids: set[str] = set()
    for filters in (
        psi.DiscoveryFilters(sort="recommended", include_facets=True, include_open_count=True),
        psi.DiscoveryFilters(sort="closing", deadlines=["soon"]),
    ):
        ids |= {item["id"] for item in psi.query_discovery(filters, page=1, size=100)["items"]}
    return ids


def _row_index(world, job_id: str) -> int:
    return next(i for i, r in enumerate(world["db"].rows) if r["id"] == job_id)


def _off_home_row(world) -> int:
    """A job on no home answer (so a card-only edit leaves home alone)."""
    on_home = _home_ids()
    for i, row in enumerate(world["db"].rows):
        if row["id"] not in on_home:
            return i
    raise AssertionError("every job is on the home page")


def _targeted(payload: dict[str, Any]) -> dict[str, Any]:
    assert payload["schema"] == targets.SCHEMA
    assert payload["scope"] == "targeted", payload
    assert set(payload) == {"schema", "scope", "landings", "home", "sitemap"}
    return payload


# --- the digests ----------------------------------------------------------------------------


def _entry(**changes: Any) -> dict[str, Any]:
    entry = {
        "kind": "org", "slug": "acme", "label": "Acme", "count": 2, "org_count": 1,
        "indexable": False, "path": "/org/acme", "last_seen_at": "2026-12-27T10:00:00+00:00",
        "_jobs": [
            {"id": "a", "title": "Driver", "last_seen_at": "2026-12-27T10:00:00+00:00"},
            {"id": "b", "title": "Officer", "last_seen_at": "2026-12-26T10:00:00+00:00"},
        ],
    }
    entry.update(changes)
    return entry


def test_landing_digest_ignores_last_seen_at_only():
    base = targets.landing_digests([_entry()])["/org/acme"]
    reseen = _entry(last_seen_at="2026-12-28T00:00:00+00:00")
    for card in reseen["_jobs"]:
        card["last_seen_at"] = "2026-12-28T00:00:00+00:00"
    assert targets.landing_digests([reseen])["/org/acme"] == base
    assert targets.landing_digests([_entry(count=3)])["/org/acme"] != base
    retitled = _entry()
    retitled["_jobs"][1]["title"] = "Senior Officer"
    assert targets.landing_digests([retitled])["/org/acme"] != base
    reordered = _entry()
    reordered["_jobs"].reverse()
    assert targets.landing_digests([reordered])["/org/acme"] != base  # the page renders order


# --- what the hook sends --------------------------------------------------------------------


def test_first_hook_of_a_process_is_a_full_refresh(world):
    rebuild.run_startup_pass()
    assert world["hook"].last == {
        "schema": 1, "scope": "full", "reason": "no catalogue observed in this process yet",
    }


def test_changed_landing_is_revalidated_and_unchanged_landings_are_not(world):
    rebuild.run_startup_pass()
    before = _served_landings()
    k = _off_home_row(world)
    world["db"].rows[k]["apply_url"] = "https://example.org/jobs/moved"
    _changed_pass()
    after = _served_landings()
    payload = _targeted(world["hook"].last)
    expected = _differing(before, after)
    assert expected, "the edit must change at least the job's organisation landing"
    assert payload["landings"] == expected
    unchanged = set(after) - set(expected)
    assert unchanged, "some landings must be left alone"
    assert not unchanged & set(payload["landings"])
    org_path = next(e["path"] for e in landings_mod.get_cached_catalog()
                    if e["kind"] == "org" and e["label"] == world["db"].rows[k]["org_name"])
    assert org_path in payload["landings"]
    # A card-only edit of a job on no home answer, with the same id and title.
    assert payload["home"] is False
    assert payload["sitemap"] is False


def test_title_change_revalidates_its_landings_and_the_sitemaps(world):
    rebuild.run_startup_pass()
    before = _served_landings()
    world["db"].rows[3]["title"] = "Logistics Officer"
    _changed_pass()
    payload = _targeted(world["hook"].last)
    assert payload["landings"] == _differing(before, _served_landings())
    assert payload["sitemap"] is True


def test_removed_job_revalidates_home_sitemaps_and_its_landings(world):
    rebuild.run_startup_pass()
    before = _served_landings()
    world["db"].rows.pop(_row_index(world, f"00000000-0000-4000-8000-{7:012d}"))
    _changed_pass()
    payload = _targeted(world["hook"].last)
    assert payload["landings"] == _differing(before, _served_landings())
    assert payload["home"] is True  # the open count changed
    assert payload["sitemap"] is True


def test_new_and_vanished_landings_are_both_named(world):
    rebuild.run_startup_pass()
    before = _served_landings()
    k = _off_home_row(world)
    world["db"].rows[k]["org_name"] = "Brand New Org"
    _changed_pass()
    after = _served_landings()
    payload = _targeted(world["hook"].last)
    new = set(after) - set(before)
    assert new and new <= set(payload["landings"])
    assert payload["landings"] == _differing(before, after)

    # The new organisation's only job closes: its landing is gone and must be refreshed (404).
    world["db"].rows.pop(k)
    gone_before = _served_landings()
    _changed_pass()
    payload = _targeted(world["hook"].last)
    vanished = set(gone_before) - set(_served_landings())
    assert vanished == new
    assert vanished <= set(payload["landings"])


def test_unchanged_catalogue_calls_no_hook_and_keeps_nothing_pending(world):
    rebuild.run_startup_pass()
    _changed_pass()
    _changed_pass()
    assert len(world["hook"].sent) == 1
    assert targets.pending_for_tests() == {
        "landings": [], "home": False, "sitemap": False, "full": None,
    }


def test_index_change_outside_the_pass_revalidates_home_and_sitemaps_only(world):
    """drop_ids changes the search index (home, sitemaps) but never the landings."""
    rebuild.run_startup_pass()
    psi.drop_ids([f"00000000-0000-4000-8000-{5:012d}"])
    _changed_pass()  # the job is still open: the pass swaps it back in
    payload = _targeted(world["hook"].last)
    assert payload["landings"] == []  # drop_ids never touches the landings
    assert payload["home"] is True
    assert payload["sitemap"] is True


def test_failed_hook_keeps_its_targets_for_the_next_one(world):
    rebuild.run_startup_pass()
    before = _served_landings()
    world["hook"].answer = False
    world["db"].rows[3]["title"] = "Logistics Officer"
    _changed_pass()
    first = _targeted(world["hook"].last)
    world["hook"].answer = True
    world["db"].rows[10]["title"] = "Grants Manager"
    _changed_pass()
    second = _targeted(world["hook"].last)
    assert set(first["landings"]) <= set(second["landings"])
    assert second["landings"] == _differing(before, _served_landings())
    _changed_pass()
    assert len(world["hook"].sent) == 3  # unchanged after the 2xx: no hook


def test_swaps_without_a_hook_are_accumulated(world):
    """An idle pass swaps without calling the hook; the website may cache pages from that
    memory, so its changes reach the next hook even when the catalogue was reverted."""
    rebuild.run_startup_pass()
    before = _served_landings()
    k = _off_home_row(world)
    original = world["db"].rows[k]["apply_url"]
    world["db"].rows[k]["apply_url"] = "https://example.org/jobs/moved"
    _idle_pass()
    touched = _differing(before, _served_landings())
    assert touched and len(world["hook"].sent) == 1
    world["db"].rows[k]["apply_url"] = original
    _idle_pass()  # idle passes never call the hook
    assert len(world["hook"].sent) == 1

    world["db"].rows[3]["title"] = "Logistics Officer"
    before_title = _served_landings()
    _changed_pass()
    payload = _targeted(world["hook"].last)
    assert set(touched) <= set(payload["landings"])
    assert set(_differing(before_title, _served_landings())) <= set(payload["landings"])


# --- R-4: two R-2 follow-ups ----------------------------------------------------------------

NOTHING_PENDING = {"landings": [], "home": False, "sitemap": False, "full": None}


def test_returning_to_the_notified_catalogue_sends_the_pending_targets(world):
    rebuild.run_startup_pass()
    before = _served_landings()
    k = _off_home_row(world)
    original = world["db"].rows[k]["apply_url"]
    world["db"].rows[k]["apply_url"] = "https://example.org/jobs/moved"
    _idle_pass()
    touched = _differing(before, _served_landings())
    assert touched

    world["db"].rows[k]["apply_url"] = original  # back to the catalogue the website was told
    _changed_pass()
    assert len(world["hook"].sent) == 2
    payload = _targeted(world["hook"].last)
    assert payload["landings"] == touched
    assert targets.pending_for_tests() == NOTHING_PENDING
    _changed_pass()
    assert len(world["hook"].sent) == 2


def test_a_failed_hook_then_a_return_sends_the_pending_targets(world):
    rebuild.run_startup_pass()
    original = world["db"].rows[3]["title"]
    world["hook"].answer = False
    world["db"].rows[3]["title"] = "Logistics Officer"
    _changed_pass()
    first = _targeted(world["hook"].last)
    world["hook"].answer = True
    world["db"].rows[3]["title"] = original
    _changed_pass()
    assert len(world["hook"].sent) == 3
    second = _targeted(world["hook"].last)
    assert second["landings"] == first["landings"] and second["sitemap"] is True


def test_a_failing_hook_after_a_return_waits_for_the_next_changed_pass(world):
    rebuild.run_startup_pass()
    original = world["db"].rows[3]["title"]
    world["db"].rows[3]["title"] = "Logistics Officer"
    _idle_pass()
    world["db"].rows[3]["title"] = original
    world["hook"].answer = False
    with rebuild._lock:
        rebuild._requests["changed"] += 1
        gen = rebuild._gen
    assert rebuild._after_sleep(gen) is None  # a failed hook arms no retry of its own
    assert len(world["hook"].sent) == 2
    _idle_pass()
    assert len(world["hook"].sent) == 2
    world["hook"].answer = True
    _changed_pass()
    assert len(world["hook"].sent) == 3
    assert targets.pending_for_tests() == NOTHING_PENDING


def test_a_return_with_nothing_rendered_changed_calls_no_hook(world, monkeypatch):
    rebuild.run_startup_pass()
    monkeypatch.setattr(targets, "landing_digests", lambda _c: {})
    monkeypatch.setattr(targets, "home_digest", lambda _i: "h")
    monkeypatch.setattr(targets, "sitemap_digest", lambda _i, _c: "s")
    targets.reset_for_tests()
    targets.adopt_memory()
    original = world["db"].rows[3]["title"]
    world["db"].rows[3]["title"] = "Logistics Officer"
    _idle_pass()
    world["db"].rows[3]["title"] = original
    _changed_pass()
    assert len(world["hook"].sent) == 1


def _age_last_swap() -> None:
    with rebuild._fp_lock:
        rebuild._swapped = rebuild._swapped._replace(
            at=rebuild._swapped.at - rebuild.REFRESH_UNCHANGED_AFTER_S
        )


def test_the_six_hour_refresh_still_calls_no_hook_when_it_reorders_cards(world):
    """Targets left by the refresh's own reordering are not a return to the told catalogue."""
    rebuild.run_startup_pass()
    for row in world["db"].rows[::2]:
        row["last_seen_at"] = datetime(2026, 12, 28, 3, 0, tzinfo=timezone.utc)
    _age_last_swap()
    version = psi._index_version
    _changed_pass()
    assert psi._index_version != version
    assert targets.pending_for_tests() != NOTHING_PENDING
    assert len(world["hook"].sent) == 1
    _changed_pass()
    assert len(world["hook"].sent) == 1


def test_a_later_six_hour_refresh_after_a_sent_return_calls_no_hook(world):
    rebuild.run_startup_pass()
    original = world["db"].rows[3]["title"]
    world["db"].rows[3]["title"] = "Logistics Officer"
    _changed_pass()
    world["db"].rows[3]["title"] = original
    _changed_pass()
    assert len(world["hook"].sent) == 3
    for row in world["db"].rows[::2]:
        row["last_seen_at"] = datetime(2026, 12, 28, 3, 0, tzinfo=timezone.utc)
    _age_last_swap()
    _changed_pass()
    assert len(world["hook"].sent) == 3


def _failed_changed_pass(monkeypatch) -> tuple[float, int]:
    real = landings_mod.load_open_landing_jobs

    def down() -> list:
        raise RuntimeError("db down")

    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", down)
    with rebuild._lock:
        rebuild._requests["changed"] += 1
        gen = rebuild._gen
    follow = rebuild._after_sleep(gen)
    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", real)
    assert follow is not None
    return follow


def test_a_successful_retry_after_a_failed_changed_pass_calls_the_hook(world, monkeypatch):
    rebuild.run_startup_pass()
    world["db"].rows[3]["title"] = "Logistics Officer"
    follow = _failed_changed_pass(monkeypatch)
    assert len(world["hook"].sent) == 1
    assert rebuild._after_sleep(follow[1]) is None
    assert len(world["hook"].sent) == 2
    assert _targeted(world["hook"].last)["sitemap"] is True


def test_the_retry_keeps_the_check_through_repeated_failures(world, monkeypatch):
    rebuild.run_startup_pass()
    world["db"].rows[3]["title"] = "Logistics Officer"
    follow = _failed_changed_pass(monkeypatch)
    real = landings_mod.rebuild_from_jobs

    def broken(_jobs: Any) -> Any:
        raise RuntimeError("landings failed")

    monkeypatch.setattr(landings_mod, "rebuild_from_jobs", broken)
    again = rebuild._after_sleep(follow[1])  # landings fail, the index swaps
    monkeypatch.setattr(landings_mod, "rebuild_from_jobs", real)
    assert again is not None and len(world["hook"].sent) == 1
    rebuild._after_sleep(again[1])
    assert len(world["hook"].sent) == 2
    assert _targeted(world["hook"].last)["sitemap"] is True


def test_the_retry_of_an_unchanged_catalogue_checks_and_skips(world, monkeypatch, caplog):
    rebuild.run_startup_pass()
    follow = _failed_changed_pass(monkeypatch)
    with caplog.at_level(logging.INFO, logger="app.catalogue_rebuild"):
        rebuild._after_sleep(follow[1])
    assert "revalidate hook skipped: the website already has catalogue" in caplog.text
    assert len(world["hook"].sent) == 1


def test_the_retry_check_is_used_once(world, monkeypatch):
    rebuild.run_startup_pass()
    follow = _failed_changed_pass(monkeypatch)
    rebuild._after_sleep(follow[1])
    world["db"].rows[3]["title"] = "Logistics Officer"
    _idle_pass()
    assert len(world["hook"].sent) == 1


def test_the_retry_of_a_failed_idle_pass_calls_no_hook(world, monkeypatch):
    rebuild.run_startup_pass()
    world["db"].rows[3]["title"] = "Logistics Officer"
    real = landings_mod.load_open_landing_jobs
    monkeypatch.setattr(landings_mod, "load_open_landing_jobs",
                        lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    with rebuild._lock:
        rebuild._requests["idle"] += 1
        gen = rebuild._gen
    follow = rebuild._after_sleep(gen)
    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", real)
    assert follow is not None
    rebuild._after_sleep(follow[1])
    assert len(world["hook"].sent) == 1


def _failed_startup(monkeypatch) -> int:
    real = landings_mod.load_open_landing_jobs
    spawned: list[int] = []
    monkeypatch.setattr(landings_mod, "load_open_landing_jobs",
                        lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    monkeypatch.setattr(rebuild, "_spawn", lambda _delay, gen, loop=None: spawned.append(gen))
    assert rebuild.run_startup_pass() is False
    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", real)
    assert len(spawned) == 1
    return spawned[0]


def test_the_retry_of_a_failed_startup_pass_calls_the_hook(world, monkeypatch):
    gen = _failed_startup(monkeypatch)
    assert world["hook"].sent == []
    rebuild._after_sleep(gen)
    assert len(world["hook"].sent) == 1
    assert world["hook"].last["scope"] == "full"


def test_the_retry_of_a_failed_unchanged_startup_still_adopts(world, saved, monkeypatch):
    rebuild.run_startup_pass()
    _forget_process_memory()
    gen = _failed_startup(monkeypatch)
    rebuild._after_sleep(gen)
    assert len(world["hook"].sent) == 1
    assert targets.pending_for_tests() == NOTHING_PENDING


def test_the_retry_after_a_failed_startup_that_swapped_another_catalogue_is_full(
    world, saved, monkeypatch
):
    rebuild.run_startup_pass()  # saves the notified fingerprint
    _forget_process_memory()
    original = world["db"].rows[3]["title"]
    world["db"].rows[3]["title"] = "Logistics Officer"

    def facts_down() -> int:
        raise RuntimeError("title facts failed")

    spawned: list[int] = []
    monkeypatch.setattr(rebuild, "_spawn", lambda _delay, gen, loop=None: spawned.append(gen))
    monkeypatch.setattr(facts_cache, "rebuild_sync", facts_down)
    assert rebuild.run_startup_pass() is False
    served = {j["id"]: j["title"] for j in psi.get_cached_index()}
    assert served[world["db"].rows[3]["id"]] == "Logistics Officer"
    assert len(world["hook"].sent) == 1

    monkeypatch.setattr(facts_cache, "rebuild_sync", lambda: facts_cache.cache_size())
    world["db"].rows[3]["title"] = original  # back to the saved catalogue
    rebuild._after_sleep(spawned[0])
    assert len(world["hook"].sent) == 2
    assert world["hook"].last == {
        "schema": 1, "scope": "full", "reason": "no catalogue observed in this process yet",
    }
    assert targets.pending_for_tests() == NOTHING_PENDING


def test_the_incremental_path_refreshes_the_sitemap_list_and_sends_a_return(monkeypatch):
    from contextlib import contextmanager

    from app import catalogue_incremental as inc
    from tests import test_catalogue_incremental as r3

    db = r3.FakeDb()

    @contextmanager
    def snapshot():
        yield r3.FakeSnapshot(db)

    monkeypatch.setattr(inc, "_probe_digest", lambda: True)
    monkeypatch.setattr(inc, "_snapshot", snapshot)
    monkeypatch.setattr(psi, "_server_today", lambda: r3.TODAY)
    hook = _Hook()
    monkeypatch.setattr("app.catalogue_revalidate.notify_frontend_catalogue_revalidate", hook)
    assert rebuild.run_startup_pass() is True

    def feed() -> dict[str, str]:
        return {i["id"]: i["title"] for i in psi.query_sitemap_jobs(limit=5000)["items"]}

    before = feed()
    job = db.jobs[r3._jid(3)]
    original = job["title"]
    job["title"] = "Logistics Officer"
    _idle_pass()
    assert inc.last_mode() == "incremental"
    assert feed()[job["id"]] == "Logistics Officer"
    assert len(hook.sent) == 1

    job["title"] = original
    _changed_pass()
    assert inc.last_mode() == "incremental"
    assert feed() == before
    assert len(hook.sent) == 2
    payload = _targeted(hook.last)
    assert payload["sitemap"] is True and payload["landings"]
    assert targets.pending_for_tests() == NOTHING_PENDING


def test_an_unchanged_pass_keeps_the_sitemap_list(world, monkeypatch):
    rebuild.run_startup_pass()
    real = psi.is_still_open
    checks: list[int] = []
    first = psi.query_sitemap_jobs(offset=0, limit=10)
    version = psi._index_version
    monkeypatch.setattr(psi, "is_still_open",
                        lambda job, **kw: checks.append(1) or real(job, **kw))
    _changed_pass()  # R-1 keeps the index
    assert psi._index_version == version
    checks.clear()
    assert psi.query_sitemap_jobs(offset=0, limit=10) == first
    assert checks == []


def test_too_many_changed_landings_ask_for_a_full_refresh(world, monkeypatch):
    rebuild.run_startup_pass()
    monkeypatch.setattr(targets, "MAX_TARGETED_LANDINGS", 1)
    world["db"].rows[3]["title"] = "Logistics Officer"
    _changed_pass()
    assert world["hook"].last["scope"] == "full"
    assert world["hook"].last["reason"].endswith("landings changed")


def test_landings_replaced_outside_the_pass_ask_for_a_full_refresh(world):
    rebuild.run_startup_pass()
    landings_mod.rebuild_from_jobs(landings_mod.load_open_landing_jobs())
    _changed_pass()
    assert world["hook"].last == {
        "schema": 1, "scope": "full", "reason": "landings replaced outside the catalogue pass",
    }
    world["db"].rows[3]["title"] = "Logistics Officer"
    _changed_pass()
    assert world["hook"].last["scope"] == "targeted"


def test_a_failed_digest_asks_for_a_full_refresh(world, monkeypatch, caplog):
    rebuild.run_startup_pass()

    def boom(_index: Any) -> str:
        raise RuntimeError("digest failed")

    monkeypatch.setattr(targets, "home_digest", boom)
    world["db"].rows[3]["title"] = "Logistics Officer"
    with caplog.at_level(logging.ERROR, logger="app.catalogue_targets"):
        _changed_pass()
    assert world["hook"].last == {"schema": 1, "scope": "full", "reason": "catalogue digest failed"}
    assert "digesting the catalogue failed" in caplog.text


def test_restart_that_finds_the_website_up_to_date_stays_targeted(world, saved):
    rebuild.run_startup_pass()
    assert world["hook"].last["scope"] == "full"
    _forget_process_memory()
    rebuild.run_startup_pass()  # same commit, same data: no hook (R-1)
    assert len(world["hook"].sent) == 1
    before = _served_landings()
    world["db"].rows[3]["title"] = "Logistics Officer"
    _changed_pass()
    payload = _targeted(world["hook"].last)
    assert payload["landings"] == _differing(before, _served_landings())


def test_restart_with_changed_data_is_a_full_refresh(world, saved):
    rebuild.run_startup_pass()
    _forget_process_memory()
    world["db"].rows[3]["title"] = "Logistics Officer"
    rebuild.run_startup_pass()
    assert len(world["hook"].sent) == 2
    assert world["hook"].last["scope"] == "full"


def test_an_answer_only_clears_what_it_was_sent():
    """A change observed while the hook was in flight survives its 2xx."""
    with targets._lock:
        targets._pending_full = None
        targets._pending_landings.update({"/org/a"})
        targets._seq += 1
    sent = targets.Targets(
        {"schema": 1, "scope": "targeted", "landings": ["/org/a"], "home": False,
         "sitemap": False},
        targets._seq,
        frozenset({"/org/a"}),
    )
    with targets._lock:
        targets._pending_landings.add("/org/b")
        targets._pending_home = True
        targets._seq += 1
    targets.acknowledge(sent)
    assert targets.pending_for_tests() == {
        "landings": ["/org/b"], "home": True, "sitemap": False, "full": None,
    }


def _stub_snapshots(monkeypatch, snaps):
    seq = iter(snaps)
    monkeypatch.setattr(targets, "take_snapshot", lambda previous=None: next(seq))
    monkeypatch.setattr(targets, "_absorb_outside_changes_locked", lambda catalog, version: None)


def _snap(landings, home="h0", sitemap="s0"):
    return targets.Snapshot(landings, home, sitemap, object(), 1)


def test_a_sent_landing_is_cleared_when_only_another_changed_in_flight(monkeypatch):
    _stub_snapshots(monkeypatch, [
        _snap({"/org/a": "1", "/org/b": "1"}),
        _snap({"/org/a": "2", "/org/b": "1"}),
        _snap({"/org/a": "2", "/org/b": "1"}),
        _snap({"/org/a": "2", "/org/b": "2"}),
    ])
    targets.reset_for_tests()
    targets.observe_memory(after_pass_swap=True)
    targets._pending_full = None
    targets.observe_memory(after_pass_swap=True)
    sent = targets.targets_for_hook()
    assert sent.payload["landings"] == ["/org/a"]
    targets.observe_memory(after_pass_swap=True)
    targets.acknowledge(sent)
    assert targets.pending_for_tests() == {
        "landings": ["/org/b"], "home": False, "sitemap": False, "full": None,
    }


def test_the_same_landing_changing_again_while_a_hook_is_in_flight_stays_pending(monkeypatch):
    """A landing already named by the in-flight hook can change again before the 2xx."""
    _stub_snapshots(monkeypatch, [
        _snap({"/org/a": "1"}),
        _snap({"/org/a": "2"}),
        _snap({"/org/a": "2"}),
        _snap({"/org/a": "3"}),
        _snap({"/org/a": "3"}),
    ])
    targets.reset_for_tests()
    targets.observe_memory(after_pass_swap=True)
    targets._pending_full = None
    targets.observe_memory(after_pass_swap=True)
    sent = targets.targets_for_hook()
    assert sent.payload["landings"] == ["/org/a"]
    targets.observe_memory(after_pass_swap=True)
    targets.acknowledge(sent)
    assert "/org/a" in targets.pending_for_tests()["landings"]
    nxt = targets.targets_for_hook()
    assert nxt.payload["scope"] == "targeted"
    assert "/org/a" in nxt.payload["landings"]


def test_home_changing_again_while_a_hook_is_in_flight_stays_pending(monkeypatch):
    _stub_snapshots(monkeypatch, [
        _snap({"/org/a": "1"}, home="h0"),
        _snap({"/org/a": "1"}, home="h1"),
        _snap({"/org/a": "1"}, home="h1"),
        _snap({"/org/a": "1"}, home="h2"),
        _snap({"/org/a": "1"}, home="h2"),
    ])
    targets.reset_for_tests()
    targets.observe_memory(after_pass_swap=True)
    targets._pending_full = None
    targets.observe_memory(after_pass_swap=True)
    sent = targets.targets_for_hook()
    assert sent.payload["home"] is True
    targets.observe_memory(after_pass_swap=True)
    targets.acknowledge(sent)
    assert targets.pending_for_tests()["home"] is True
    nxt = targets.targets_for_hook()
    assert nxt.payload["home"] is True


def test_sitemap_changing_again_while_a_hook_is_in_flight_stays_pending(monkeypatch):
    _stub_snapshots(monkeypatch, [
        _snap({"/org/a": "1"}, sitemap="s0"),
        _snap({"/org/a": "1"}, sitemap="s1"),
        _snap({"/org/a": "1"}, sitemap="s1"),
        _snap({"/org/a": "1"}, sitemap="s2"),
        _snap({"/org/a": "1"}, sitemap="s2"),
    ])
    targets.reset_for_tests()
    targets.observe_memory(after_pass_swap=True)
    targets._pending_full = None
    targets.observe_memory(after_pass_swap=True)
    sent = targets.targets_for_hook()
    assert sent.payload["sitemap"] is True
    targets.observe_memory(after_pass_swap=True)
    targets.acknowledge(sent)
    assert targets.pending_for_tests()["sitemap"] is True
    nxt = targets.targets_for_hook()
    assert nxt.payload["sitemap"] is True


# --- process roles (S-3) --------------------------------------------------------------------


def test_web_role_sends_targeted_hooks(world, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    rebuild.run_startup_pass()
    world["db"].rows[3]["title"] = "Logistics Officer"
    _changed_pass()
    assert world["hook"].last["scope"] == "targeted"


def test_crawler_role_digests_nothing_and_sends_nothing(world, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")

    def refuse(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the crawler role digested the catalogue")

    monkeypatch.setattr(targets, "take_snapshot", refuse)
    monkeypatch.setattr(targets, "note_memory_before_swap", refuse)
    assert rebuild.run_startup_pass() is None
    rebuild.schedule_catalogue_rebuild(True, changed=True)
    assert world["db"].reads == 0
    assert world["hook"].sent == []


# --- the wire -------------------------------------------------------------------------------


def test_hook_posts_the_targets_as_json_with_the_same_url_and_secret_header(monkeypatch):
    sent: list[dict[str, Any]] = []

    class _Response:
        status_code = 200

    class _Client:
        def __init__(self, *, timeout: float) -> None:
            assert timeout == catalogue_revalidate.NOTIFY_TIMEOUT_S

        def __enter__(self) -> "_Client":
            return self

        def __exit__(self, *_exc: Any) -> None:
            return None

        def post(self, url: str, *, headers: dict[str, str], json: Any) -> _Response:
            sent.append({"url": url, "headers": headers, "json": json})
            return _Response()

    import httpx

    monkeypatch.setattr(httpx, "Client", _Client)
    payload = {"schema": 1, "scope": "targeted", "landings": ["/org/acme"], "home": False,
               "sitemap": True}
    assert catalogue_revalidate.notify_frontend_catalogue_revalidate(
        targets=payload, secret="unit-secret", origin="https://www.aidjobs.co/",
    ) is True
    assert catalogue_revalidate.notify_frontend_catalogue_revalidate(
        secret="unit-secret", origin="https://www.aidjobs.co",
    ) is True
    url = "https://www.aidjobs.co/api/internal/revalidate-catalogue"
    assert [s["url"] for s in sent] == [url, url]
    assert all(s["headers"] == {"x-aidjobs-revalidate-secret": "unit-secret"} for s in sent)
    assert sent[0]["json"] == payload
    assert sent[1]["json"] == {"schema": 1, "scope": "full", "reason": "no targets given"}
    json.dumps(sent[0]["json"])  # plain JSON: a website that ignores the body still answers


def test_hook_log_names_the_scope_without_secret_or_job_data(monkeypatch, caplog):
    def post(_url: str, _token: str, _payload: dict) -> int:
        return 200

    payload = {"schema": 1, "scope": "targeted", "landings": ["/org/acme", "/country/ke"],
               "home": True, "sitemap": False}
    with caplog.at_level(logging.INFO, logger="app.catalogue_revalidate"):
        catalogue_revalidate.notify_frontend_catalogue_revalidate(
            targets=payload, secret="unit-secret", origin="https://www.aidjobs.co", post_impl=post,
        )
    assert "frontend answered 200 (2 landing(s), home yes, sitemaps no)" in caplog.text
    assert "unit-secret" not in caplog.text
    assert "/org/acme" not in caplog.text
