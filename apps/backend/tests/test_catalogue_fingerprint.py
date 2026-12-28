"""R-1: catalogue fingerprint; unchanged passes skip the swap and the revalidate hook.

The passes here run the real catalogue pass and the real open-job loader
(landings.load_open_landing_jobs) over a fake database connection, so the rows are
sorted, given facts and the ein_verified badge exactly as in production.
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

from app import catalogue_fingerprint as fp
from app import catalogue_rebuild as rebuild
from app import landings as landings_mod
from app import public_search_index as psi
from app import title_facts_cache as facts_cache
from app.db_config import db_config
from app.title_facts import facts_of

N_JOBS = 160  # more than landings.JOBS_ON_LANDING, so the card cap and its ties are exercised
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
        # Many equal values on purpose: card order on a capped landing breaks ties by input order.
        "last_seen_at": SEEN,
        "source_id": f"10000000-0000-4000-8000-00000000000{i % 3}",
        "org_type": ORG_TYPES[i % len(ORG_TYPES)],
        "ein": "12-3456789" if us else None,
        "excluded_reason": None,
    }


def _db_rows(n: int = N_JOBS) -> list[dict[str, Any]]:
    return [_db_row(i) for i in range(n)]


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
    """The open-job rows the fake database returns, shuffled on every read like Postgres may."""

    def __init__(self, rows: list[dict[str, Any]], seed: int = 7) -> None:
        self.rows = rows
        self.reads = 0
        self._rng = random.Random(seed)

    def connect(self, **_kwargs: Any) -> _FakeConn:
        self.reads += 1
        shuffled = copy.deepcopy(self.rows)
        self._rng.shuffle(shuffled)
        return _FakeConn(shuffled)


class _Spy:
    def __init__(self, real: Any) -> None:
        self.real = real
        self.calls = 0
        self.fail_next = False

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("swap failed")
        return self.real(*args, **kwargs)


class _Hook:
    def __init__(self, answer: Any = True) -> None:
        self.answer = answer
        self.calls = 0
        self.targets: list[Any] = []

    def __call__(self, *, targets: Any = None) -> Any:
        self.calls += 1
        self.targets.append(targets)
        return self.answer


def _forget_process_memory() -> None:
    """What a restart loses: every in-memory cache and the pass state (the saved files stay)."""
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
    """Fake database, swap spies and a recording revalidate hook around the real pass."""
    db = _Db(_db_rows())
    monkeypatch.setattr(psycopg2, "connect", db.connect)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    monkeypatch.setattr(facts_cache, "rebuild_sync", lambda: facts_cache.cache_size())
    landings_spy = _Spy(landings_mod.rebuild_from_jobs)
    index_spy = _Spy(psi.rebuild_from_jobs)
    monkeypatch.setattr(landings_mod, "rebuild_from_jobs", landings_spy)
    monkeypatch.setattr(psi, "rebuild_from_jobs", index_spy)
    hook = _Hook(True)
    monkeypatch.setattr("app.catalogue_revalidate.notify_frontend_catalogue_revalidate", hook)
    return {"db": db, "landings": landings_spy, "index": index_spy, "hook": hook}


def _swaps(world) -> tuple[int, int]:
    return world["landings"].calls, world["index"].calls


def _changed_pass() -> None:
    """One scheduled pass asked for by a crawl that changed jobs (served synchronously)."""
    with rebuild._lock:
        rebuild._requests["changed"] += 1
        gen = rebuild._gen
    rebuild._after_sleep(gen)


def _idle_pass() -> None:
    with rebuild._lock:
        rebuild._requests["idle"] += 1
        gen = rebuild._gen
    rebuild._after_sleep(gen)


def _served() -> dict[str, Any]:
    """Everything the public catalogue, landings, search and sitemap feed answer from memory."""
    catalog = landings_mod.get_cached_catalog()
    assert catalog is not None
    view = landings_mod.catalog_public_view(catalog)
    searches = [
        psi.DiscoveryFilters(include_facets=True, include_open_count=True),
        psi.DiscoveryFilters(q="officer", sort="closing", include_facets=True),
        psi.DiscoveryFilters(countries=["KE"], work=["Remote"], include_facets=True),
        psi.DiscoveryFilters(mentions=["hub:nonprofit"], include_open_count=True),
    ]
    return copy.deepcopy(
        {
            "catalog": catalog,
            "catalog_view": view,
            "landings": [landings_mod.find_landing(catalog, e["kind"], e["slug"]) for e in view],
            "index": psi.get_cached_index(),
            "search": [psi.query_discovery(f, page=1, size=100) for f in searches]
            + [psi.query_discovery(searches[0], page=2, size=50)],
            "sitemap": psi.query_sitemap_jobs(limit=5000),
        }
    )


def _loaded_rows(rows: list[dict[str, Any]], monkeypatch) -> list[dict[str, Any]]:
    """The rows as the real loader returns them (sorted, with facts and ein_verified)."""
    db = _Db(rows)
    monkeypatch.setattr(psycopg2, "connect", db.connect)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    return landings_mod.load_open_landing_jobs()


# --- the fingerprint ------------------------------------------------------------------------


def test_only_last_seen_at_is_excluded():
    assert fp.EXCLUDED_FIELDS == frozenset({"last_seen_at"})


def test_loader_sorts_rows_by_id(monkeypatch):
    jobs = _loaded_rows(_db_rows(40), monkeypatch)
    ids = [j["id"] for j in jobs]
    assert ids == sorted(ids)
    assert all("facts" in j and "ein_verified" in j for j in jobs)


def test_fingerprint_ignores_row_order_and_last_seen_at(monkeypatch):
    jobs = _loaded_rows(_db_rows(), monkeypatch)
    base = fp.catalogue_fingerprint(jobs)
    shuffled = copy.deepcopy(jobs)
    random.Random(3).shuffle(shuffled)
    assert fp.catalogue_fingerprint(shuffled) == base
    reseen = copy.deepcopy(jobs)
    for j in reseen:
        j["last_seen_at"] = datetime(2026, 12, 28, 3, 0, tzinfo=timezone.utc)
    assert fp.catalogue_fingerprint(reseen) == base
    assert len(base) == 64


def _mutated(value: Any) -> Any:
    if isinstance(value, bool):
        return not value
    if value is None:
        return "set"
    if isinstance(value, datetime):
        return value.replace(year=value.year - 1)
    if isinstance(value, date):
        return value.replace(day=1 if value.day != 1 else 2)
    if isinstance(value, dict):
        return {**value, "__changed": True}
    return f"{value}-changed"


def test_every_loaded_field_except_last_seen_at_flips_the_fingerprint(monkeypatch):
    jobs = _loaded_rows(_db_rows(), monkeypatch)
    base = fp.catalogue_fingerprint(jobs)
    fields = set(jobs[3]) - fp.EXCLUDED_FIELDS
    # Every card field, landing input, badge and the facts the loader produces.
    assert {"id", "title", "org_name", "location_raw", "country_iso", "us_state", "is_remote",
            "deadline", "apply_url", "source_id", "org_type", "ein", "excluded_reason",
            "ein_verified", "facts"} <= fields
    for field in sorted(fields):
        changed = copy.deepcopy(jobs)
        changed[3][field] = _mutated(changed[3][field])
        assert fp.catalogue_fingerprint(changed) != base, field


def test_facts_changes_flip_the_fingerprint(monkeypatch):
    jobs = _loaded_rows(_db_rows(), monkeypatch)
    base = fp.catalogue_fingerprint(jobs)
    for key, value in (("level", "Senior"), ("sectors", ["Health"]), ("remote", True),
                       ("contract", "Consultancy")):
        changed = copy.deepcopy(jobs)
        if changed[5]["facts"].get(key) == value:
            value = None
        changed[5]["facts"][key] = value
        assert fp.catalogue_fingerprint(changed) != base, key


def test_job_set_changes_flip_the_fingerprint(monkeypatch):
    jobs = _loaded_rows(_db_rows(), monkeypatch)
    base = fp.catalogue_fingerprint(jobs)
    assert fp.catalogue_fingerprint(jobs[1:]) != base
    extra = _loaded_rows(_db_rows(N_JOBS + 1), monkeypatch)
    assert fp.catalogue_fingerprint(extra) != base
    assert fp.catalogue_fingerprint([]) != base


def test_fingerprint_handles_sets_and_odd_values():
    a = [{"id": "1", "facts": {"tags": {"b", "a", "c"}}, "n": 1.5}]
    b = [{"id": "1", "facts": {"tags": {"c", "a", "b"}}, "n": 1.5}]
    assert fp.catalogue_fingerprint(a) == fp.catalogue_fingerprint(b)


# --- the equality test ----------------------------------------------------------------------


def test_skipped_pass_serves_exactly_what_a_full_swap_serves(world):
    """Same rows (read in another order): the skipped pass keeps what a full swap would build."""
    assert rebuild.run_startup_pass() is True
    assert _swaps(world) == (1, 1)
    first = _served()

    _changed_pass()  # the fake database returns the same rows, shuffled
    assert world["db"].reads == 2
    assert _swaps(world) == (1, 1)  # no swap
    skipped = _served()
    assert skipped == first

    # A full rebuild of the same rows, built outside the pass, equals what is served.
    rows = landings_mod.load_open_landing_jobs()
    assert landings_mod.build_catalog_from_jobs(rows) == skipped["catalog"]
    assert psi.build_index_from_jobs(rows) == skipped["index"]

    # And forcing the pass to swap the same rows (another shuffle) serves the same answers.
    with rebuild._fp_lock:
        rebuild._swapped = None
    _changed_pass()
    assert _swaps(world) == (2, 2)
    assert _served() == skipped


def test_changed_card_field_swaps_and_is_served(world):
    rebuild.run_startup_pass()
    world["db"].rows[10]["title"] = "Chief of Party"
    _changed_pass()
    assert _swaps(world) == (2, 2)
    titles = {j["id"]: j["title"] for j in psi.get_cached_index()}
    assert titles[world["db"].rows[10]["id"]] == "Chief of Party"
    assert world["hook"].calls == 2  # startup (no saved fingerprint), then the change


def test_changed_facts_swap(world):
    rebuild.run_startup_pass()
    job_id = world["db"].rows[4]["id"]
    facts_cache._reset_cache_for_tests({job_id: facts_of("Head of Finance, P-5")})
    _changed_pass()
    assert _swaps(world) == (2, 2)
    served = {j["id"]: j["facts"] for j in psi.get_cached_index()}
    assert served[job_id] == facts_of("Head of Finance, P-5")


def test_last_seen_only_change_skips_until_the_refresh_age(world, monkeypatch, caplog):
    rebuild.run_startup_pass()
    later = datetime(2026, 12, 28, 3, 0, tzinfo=timezone.utc)
    for row in world["db"].rows:
        row["last_seen_at"] = later
    _changed_pass()
    assert _swaps(world) == (1, 1)
    # The accepted cost: the kept index still carries the earlier last_seen_at.
    assert {j["last_seen_at"] for j in psi.get_cached_index()} == {SEEN.isoformat()}

    with rebuild._fp_lock:
        rebuild._swapped = rebuild._swapped._replace(
            at=rebuild._swapped.at - rebuild.REFRESH_UNCHANGED_AFTER_S
        )
    with caplog.at_level(logging.INFO, logger="app.catalogue_rebuild"):
        _changed_pass()
    assert _swaps(world) == (2, 2)
    assert {j["last_seen_at"] for j in psi.get_cached_index()} == {later.isoformat()}
    assert "swapping to refresh last-seen dates" in caplog.text
    assert world["hook"].calls == 1  # the refresh changed nothing the website caches


def test_drop_ids_since_the_swap_forces_a_swap(world):
    """A job dropped from the index but still open (returned) must come back."""
    rebuild.run_startup_pass()
    job_id = world["db"].rows[0]["id"]
    psi.drop_ids([job_id])
    assert job_id not in {j["id"] for j in psi.get_cached_index()}
    _changed_pass()
    assert _swaps(world) == (2, 2)
    assert job_id in {j["id"] for j in psi.get_cached_index()}
    # The website may have cached pages without the job meanwhile: the hook is called again.
    assert world["hook"].calls == 2
    _changed_pass()
    assert _swaps(world) == (2, 2)
    assert world["hook"].calls == 2


def test_landings_rebuilt_outside_the_pass_forces_a_swap(world):
    rebuild.run_startup_pass()
    landings_mod.rebuild_sync()  # an on-demand rebuild replaces the catalogue object
    calls = world["landings"].calls
    _changed_pass()
    assert world["landings"].calls == calls + 1
    assert world["index"].calls == 2
    assert world["hook"].calls == 2


def test_failed_landings_swap_forgets_the_fingerprint(world):
    rebuild.run_startup_pass()
    world["landings"].fail_next = True
    with rebuild._lock:
        rebuild._requests["changed"] += 1
        gen = rebuild._gen
    with rebuild._fp_lock:
        rebuild._swapped = rebuild._swapped._replace(fingerprint="stale")
    assert rebuild._after_sleep(gen) is not None
    assert rebuild._swapped is None
    _changed_pass()
    assert _swaps(world) == (3, 3)


def test_failed_swap_forgets_the_fingerprint(world):
    rebuild.run_startup_pass()
    world["db"].rows[1]["apply_url"] = "https://example.org/moved"
    world["index"].fail_next = True
    with rebuild._lock:
        rebuild._requests["changed"] += 1
        gen = rebuild._gen
    follow = rebuild._after_sleep(gen)
    assert follow is not None  # retried after the gap
    assert rebuild._swapped is None
    _changed_pass()
    assert _swaps(world) == (3, 3)  # swapped again although the rows did not change since


# --- the revalidate hook --------------------------------------------------------------------


def test_unchanged_changed_pass_skips_the_hook_once_the_website_has_it(world, caplog):
    rebuild.run_startup_pass()
    assert world["hook"].calls == 1
    with caplog.at_level(logging.INFO, logger="app.catalogue_rebuild"):
        _changed_pass()
        _changed_pass()
    assert world["hook"].calls == 1
    assert caplog.text.count("revalidate hook skipped: the website already has catalogue") == 2
    assert caplog.text.count("catalogue unchanged (fingerprint") == 2


def test_failed_hook_is_called_again_on_the_next_changed_pass(world):
    world["hook"].answer = False
    rebuild.run_startup_pass()
    _changed_pass()  # no swap, but the website never answered 2xx for this catalogue
    assert _swaps(world) == (1, 1)
    assert world["hook"].calls == 2
    world["hook"].answer = True
    _changed_pass()
    _changed_pass()
    assert world["hook"].calls == 3


def test_idle_pass_never_calls_the_hook_even_when_the_catalogue_changed(world):
    world["hook"].answer = True
    rebuild.run_startup_pass()
    world["db"].rows[2]["title"] = "Logistics Officer"
    _idle_pass()
    assert _swaps(world) == (2, 2)
    assert world["hook"].calls == 1
    _changed_pass()  # the website has not been told yet: this pass tells it, without a swap
    assert _swaps(world) == (2, 2)
    assert world["hook"].calls == 2


def test_failed_pass_calls_no_hook(world, monkeypatch):
    rebuild.run_startup_pass()

    def down() -> list:
        raise RuntimeError("db down")

    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", down)
    world["db"].rows[2]["title"] = "Logistics Officer"
    with rebuild._lock:
        rebuild._requests["changed"] += 1
        gen = rebuild._gen
    rebuild._after_sleep(gen)
    assert world["hook"].calls == 1


# --- restarts -------------------------------------------------------------------------------


@pytest.fixture
def saved(monkeypatch, tmp_path):
    monkeypatch.setenv("AIDJOBS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIDJOBS_GIT_SHA", "abc1234")
    return tmp_path / fp.FILENAME


def test_restart_with_unchanged_data_builds_but_calls_no_hook(world, saved, caplog):
    assert rebuild.run_startup_pass() is True
    assert world["hook"].calls == 1
    record = json.loads(saved.read_text(encoding="utf-8"))
    assert set(record) == {"schema", "version", "notified", "saved_at"}
    assert record["version"] == f"{fp.FINGERPRINT_VERSION}:abc1234"
    before = _served()

    _forget_process_memory()
    assert landings_mod.get_cached_catalog() is None
    with caplog.at_level(logging.INFO, logger="app.catalogue_rebuild"):
        assert rebuild.run_startup_pass() is True
    assert _swaps(world) == (2, 2)  # the new process has nothing in memory: it builds
    assert world["hook"].calls == 1
    assert "revalidate hook skipped on the startup pass" in caplog.text
    assert _served() == before


def test_restart_with_changed_data_calls_the_hook(world, saved):
    rebuild.run_startup_pass()
    _forget_process_memory()
    world["db"].rows[7]["deadline"] = date(2099, 6, 30)
    rebuild.run_startup_pass()
    assert world["hook"].calls == 2
    _forget_process_memory()
    world["db"].rows.pop()
    rebuild.run_startup_pass()
    assert world["hook"].calls == 3


def test_restart_after_a_deploy_calls_the_hook(world, saved, monkeypatch):
    rebuild.run_startup_pass()
    _forget_process_memory()
    monkeypatch.setenv("AIDJOBS_GIT_SHA", "def5678")
    rebuild.run_startup_pass()
    assert world["hook"].calls == 2
    _forget_process_memory()
    rebuild.run_startup_pass()
    assert world["hook"].calls == 2


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not json",
        b"[]",
        b'{"schema": true, "version": "1:abc1234", "notified": "x"}',
        b'{"schema": 2, "version": "1:abc1234", "notified": "x"}',
        b'{"schema": 1, "version": "1:abc1234", "notified": 5}',
        b'{"schema": 1, "version": "1:abc1234", "notified": "' + b"a" * 5000 + b'"}',
    ],
)
def test_unreadable_saved_fingerprint_counts_as_changed(world, saved, content):
    rebuild.run_startup_pass()
    _forget_process_memory()
    saved.write_bytes(content)
    rebuild.run_startup_pass()
    assert world["hook"].calls == 2
    assert json.loads(saved.read_text(encoding="utf-8"))["schema"] == fp.FILE_SCHEMA


def test_missing_saved_fingerprint_counts_as_changed(world, saved):
    rebuild.run_startup_pass()
    _forget_process_memory()
    saved.unlink()
    rebuild.run_startup_pass()
    assert world["hook"].calls == 2


def test_no_deploy_sha_keeps_no_file_and_always_calls_the_hook(world, saved, monkeypatch):
    monkeypatch.delenv("AIDJOBS_GIT_SHA")
    rebuild.run_startup_pass()
    _forget_process_memory()
    rebuild.run_startup_pass()
    assert world["hook"].calls == 2
    assert not saved.exists()


def test_failed_hook_is_not_saved(world, saved):
    world["hook"].answer = False
    rebuild.run_startup_pass()
    assert not saved.exists()
    _forget_process_memory()
    world["hook"].answer = True
    rebuild.run_startup_pass()
    assert world["hook"].calls == 2
    assert saved.exists()


def test_save_failure_is_logged_not_raised(world, saved, monkeypatch, caplog):
    def refuse(*_a: Any, **_k: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(fp.os, "replace", refuse)
    with caplog.at_level(logging.WARNING, logger="app.catalogue_fingerprint"):
        assert rebuild.run_startup_pass() is True
    assert "could not save the website fingerprint" in caplog.text
    assert not saved.exists()
    assert list(saved.parent.glob(f".{fp.FILENAME}.*.tmp")) == []


# --- process roles --------------------------------------------------------------------------


def test_web_role_runs_the_pass_and_keeps_the_fingerprint(world, saved, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    assert rebuild.run_startup_pass() is True
    _changed_pass()
    assert _swaps(world) == (1, 1)
    assert world["hook"].calls == 1
    assert saved.exists()


def test_crawler_role_never_runs_the_pass_or_writes_the_file(world, saved, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    assert rebuild.run_startup_pass() is None
    rebuild.schedule_catalogue_rebuild(True, changed=True)
    assert world["db"].reads == 0
    assert _swaps(world) == (0, 0)
    assert world["hook"].calls == 0
    assert not saved.exists()
