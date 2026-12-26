"""W-42 PR2: in-memory title-facts cache, attach, filter, and schedule.

Q-5: the cache and its digests are saved under AIDJOBS_DATA_DIR after each pass
and primed from there at start-up (warm restart).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

import pytest

from app import title_facts_cache as cache
from app.title_facts import DESCRIPTION_PREFIX_LIMIT, facts_of


@pytest.fixture(autouse=True)
def _clean_cache():
    cache._reset_cache_for_tests()
    yield
    cache._reset_cache_for_tests()


def test_open_jobs_predicate_matches_public_search():
    assert "status = 'active'" in cache.open_jobs_sql_predicate()
    assert "deleted_at IS NULL" in cache.open_jobs_sql_predicate()
    assert "deadline IS NULL OR deadline >= CURRENT_DATE" in cache.open_jobs_sql_predicate()


def test_description_prefix_limit_exported_for_sql():
    assert DESCRIPTION_PREFIX_LIMIT == 500


def test_attach_facts_uses_cache_when_present():
    cached = facts_of("Education Officer, P-3, Fixed Term")
    cache._reset_cache_for_tests({"job-1": cached})
    item = {"id": "job-1", "title": "Driver"}
    cache.attach_facts(item)
    assert item["facts"]["sectors"] == ["Education"]
    assert item["facts"]["grade"] == "P-3"


def test_attach_facts_title_only_on_cache_miss():
    item = {"id": "missing", "title": "National Consultant - Nutrition (11 months), Home-based"}
    cache.attach_facts(item)
    assert item["facts"]["contract"] == "Consultancy"
    assert item["facts"]["sectors"] == ["Food & agriculture"]
    assert item["facts"]["remote"] is True


def test_attach_facts_miss_applies_stored_is_remote():
    item = {"id": "missing-remote", "title": "Programme Officer", "is_remote": True}
    cache.attach_facts(item)
    assert item["facts"]["remote"] is True


def test_attach_facts_to_items_leaves_other_fields():
    items = [
        {"id": "a", "title": "Driver", "functional_role": ["x"], "sdgs": [1]},
        {"id": "b", "title": "Education Officer, P-3"},
    ]
    cache.attach_facts_to_items(items)
    assert items[0]["functional_role"] == ["x"]
    assert items[0]["sdgs"] == [1]
    assert "facts" in items[0]
    assert items[1]["facts"]["sectors"] == ["Education"]


def test_filter_jobs_pure_helper():
    items = [
        {"id": "1", "title": "Education Officer, P-3, Fixed Term"},
        {"id": "2", "title": "Driver"},
        {"id": "3", "title": "National Consultant - Nutrition, Home-based"},
    ]
    cache.attach_facts_to_items(items)
    only_edu = cache.filter_jobs(items, sectors=["Education"])
    assert [i["id"] for i in only_edu] == ["1"]
    remote = cache.filter_jobs(items, remote=True)
    assert [i["id"] for i in remote] == ["3"]
    mid = cache.filter_jobs(items, level="Mid-career")
    assert [i["id"] for i in mid] == ["1"]


def test_failed_rebuild_keeps_previous_map(monkeypatch):
    cache._reset_cache_for_tests({"keep": facts_of("Driver")})
    assert cache.cache_size() == 1

    def boom(*_a, **_k):
        raise RuntimeError("db down")

    monkeypatch.setattr(cache, "_load_open_job_facts", boom)
    with pytest.raises(RuntimeError):
        cache.rebuild_sync()
    assert cache.get_cached_facts("keep") is not None
    assert cache.cache_size() == 1


def test_rebuild_swaps_whole_map(monkeypatch):
    cache._reset_cache_for_tests({"old": facts_of("Driver")})

    def load(*_a, **_k):
        return {"new": facts_of("Education Officer, P-3")}

    monkeypatch.setattr(cache, "_load_open_job_facts", load)
    assert cache.rebuild_sync() == 1
    assert cache.get_cached_facts("old") is None
    assert cache.get_cached_facts("new")["sectors"] == ["Education"]


def test_schedule_skips_when_finish_failed(monkeypatch):
    calls = []

    def boom():
        calls.append("rebuild")
        return 0

    monkeypatch.setattr(cache, "rebuild_sync", boom)
    cache.schedule_rebuild_after_finish(False)
    assert calls == []


def test_schedule_single_flight_queues_follow_up(monkeypatch):
    calls = []

    def load(*_a, **_k):
        calls.append("load")
        return {"j": facts_of("Driver")}

    monkeypatch.setattr(cache, "_load_open_job_facts", load)

    with cache._lock:
        cache._rebuilding = True
    cache.schedule_rebuild_after_finish(True)
    with cache._lock:
        assert cache._rebuild_pending is True
        # Simulate the in-flight rebuild finishing with a pending follow-up.
        cache._rebuilding = False
        pending = cache._rebuild_pending
        cache._rebuild_pending = False
    assert pending is True

    # No running loop: inline rebuild runs immediately.
    cache.schedule_rebuild_after_finish(True)
    assert calls == ["load"]
    assert cache.get_cached_facts("j") is not None


def test_closed_job_miss_is_title_only_not_error():
    # get_job_by_id for a closed job: no cache entry → title-only facts.
    item = {"id": "closed", "title": "Internship - Communication (Remote)"}
    cache.attach_facts(item)
    assert item["facts"]["contract"] == "Internship"
    assert item["facts"]["level"] == "Entry"
    assert item["facts"]["rolling"] is False


def test_facts_for_row_rolling_respects_has_deadline():
    rolling_desc = "This position will remain open until filled."
    rolling = cache.facts_for_row(
        "miss-1",
        "Finance Manager",
        allow_description=True,
        description=rolling_desc,
        has_deadline=False,
    )
    assert rolling["rolling"] is True

    fixed = cache.facts_for_row(
        "miss-2",
        "Finance Manager",
        allow_description=True,
        description=rolling_desc,
        has_deadline=True,
    )
    assert fixed["rolling"] is False


# --- Q-5: warm restart from saved facts -------------------------------------


def _row_digest(row: dict[str, Any]) -> str:
    parts = [
        row.get("title") or "\x00",
        row.get("description") or "\x00",
        str(row.get("deadline") is not None).lower(),
        str(row.get("contract_type")) if row.get("contract_type") is not None else "\x00",
        str(row.get("is_remote")).lower() if row.get("is_remote") is not None else "\x00",
        row.get("advert_language") or "\x00",
        row.get("source_id") or "\x00",
        row.get("org_name") or "\x00",
    ]
    return hashlib.md5("\x1f".join(parts).encode()).hexdigest()


class _FakeJobs:
    """The jobs table and the two queries the facts pass runs (digests, full rows)."""

    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows
        self.full_reads: list[str] = []

    def connect(self, **_kwargs):
        return _FakeConn(self)


class _FakeConn:
    def __init__(self, db: _FakeJobs):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def close(self):
        pass

    def cursor(self, name=None, cursor_factory=None):
        return _FakeCursor(self.db, named=bool(name))


class _FakeCursor:
    itersize = 100

    def __init__(self, db: _FakeJobs, *, named: bool):
        self.db = db
        self.named = named
        self._result: list[Any] = []

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def execute(self, sql, params=None):
        if not self.named:
            self._result = (
                [(r["id"], _row_digest(r)) for r in self.db.rows] if "AS digest" in sql else []
            )
            return
        ids = params[2] if len(params) > 2 else None
        picked = [r for r in self.db.rows if ids is None or r["id"] in ids]
        self.db.full_reads.extend(r["id"] for r in picked)
        self._result = [
            {
                "id": r["id"],
                "title": r["title"],
                "deadline": r.get("deadline"),
                "description_for_facts": r.get("description"),
                "rolling_source": "",
                "contract_type": r.get("contract_type"),
                "is_remote": r.get("is_remote"),
                "advert_language": r.get("advert_language"),
                "source_id": r.get("source_id"),
                "org_name": r.get("org_name"),
                "digest": _row_digest(r),
            }
            for r in picked
        ]

    def fetchall(self):
        return self._result

    def fetchmany(self, n):
        out, self._result = self._result[:n], self._result[n:]
        return out


def _three_jobs() -> list[dict[str, Any]]:
    return [
        {"id": "a", "title": "Education Officer, P-3", "description": "Teach children.",
         "org_name": "Org A", "source_id": "s1"},
        {"id": "b", "title": "Driver", "description": "Drive vehicles.",
         "org_name": "Org B", "source_id": "s2"},
        {"id": "c", "title": "Health Coordinator", "description": "Run clinics. Home-based.",
         "org_name": "Org C", "source_id": "s3", "is_remote": True},
    ]


@pytest.fixture
def jobs(monkeypatch):
    import psycopg2

    from app.db_config import db_config

    db = _FakeJobs(_three_jobs())
    monkeypatch.setattr(psycopg2, "connect", db.connect)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    return db


@pytest.fixture
def derived(monkeypatch):
    """Ids whose facts were derived (the expensive step a warm restart skips)."""
    calls: list[str] = []
    real = cache._facts_from_open_row

    def spy(row):
        calls.append(str(row["id"]))
        return real(row)

    monkeypatch.setattr(cache, "_facts_from_open_row", spy)
    return calls


@pytest.fixture
def data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("AIDJOBS_DATA_DIR", str(tmp_path))
    return tmp_path


def _restart() -> None:
    """A new process: empty in-memory cache, nothing loaded yet."""
    cache._reset_cache_for_tests()


def _snapshot(data_dir: Path) -> Path:
    return data_dir / cache.SNAPSHOT_FILENAME


def _facts_now() -> dict[str, dict[str, Any]]:
    return {k: dict(v) for k, v in cache._cache.items()}


def test_pass_saves_a_snapshot_without_descriptions(jobs, derived, data_dir):
    assert cache.rebuild_sync() == 3
    path = _snapshot(data_dir)
    assert path.is_file()
    raw = gzip.decompress(path.read_bytes()).decode("utf-8")
    data = json.loads(raw)
    assert data["schema"] == cache.SNAPSHOT_SCHEMA
    assert data["rules_version"] == cache._rules_version()
    assert sorted(data["entries"]) == ["a", "b", "c"]
    assert data["entries"]["a"][0] == _row_digest(jobs.rows[0])
    # Only digests and derived facts are kept, never the description text.
    assert "Teach children" not in raw
    assert "Drive vehicles" not in raw
    assert [p.name for p in data_dir.iterdir()] == [cache.SNAPSHOT_FILENAME]


def test_warm_restart_does_not_rederive_unchanged_jobs(jobs, derived, data_dir):
    cache.rebuild_sync()
    before = _facts_now()
    assert sorted(derived) == ["a", "b", "c"]

    _restart()
    derived.clear()
    jobs.full_reads.clear()
    assert cache.rebuild_sync() == 3
    assert derived == []
    assert jobs.full_reads == []
    assert _facts_now() == before


def test_warm_restart_rederives_only_changed_and_new_and_drops_closed(jobs, derived, data_dir):
    cache.rebuild_sync()
    _restart()
    derived.clear()

    jobs.rows[1]["description"] = "Drive trucks in Nairobi."  # b changed
    jobs.rows.pop(2)  # c closed while the service was down
    jobs.rows.append(
        {"id": "d", "title": "Finance Manager", "description": "Budgets.",
         "org_name": "Org D", "source_id": "s4"}
    )  # d new
    assert cache.rebuild_sync() == 3
    assert sorted(derived) == ["b", "d"]
    assert cache.get_cached_facts("c") is None
    warm = _facts_now()

    _restart()
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("AIDJOBS_DATA_DIR")
        cache.rebuild_sync()
    assert warm == _facts_now()  # same as a cold, full rebuild


def test_loading_only_primes_the_pass_and_never_serves_saved_entries(jobs, data_dir, monkeypatch):
    import psycopg2

    cache.rebuild_sync()
    _restart()

    def down(**_kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(psycopg2, "connect", down)
    with pytest.raises(RuntimeError):
        cache.rebuild_sync()
    assert cache.cache_size() == 0
    assert cache.get_cached_facts("a") is None


def test_unchanged_warm_pass_does_not_rewrite_the_snapshot(jobs, data_dir, monkeypatch):
    cache.rebuild_sync()
    _restart()
    writes: list[int] = []
    real = cache._write_snapshot

    def counting(*args, **kwargs):
        writes.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(cache, "_write_snapshot", counting)
    cache.rebuild_sync()
    cache.rebuild_sync()
    assert writes == []

    jobs.rows[0]["title"] = "Senior Education Officer, P-4"
    cache.rebuild_sync()
    assert writes == [1]


def test_rules_version_mismatch_means_full_rebuild(jobs, derived, data_dir, monkeypatch, caplog):
    cache.rebuild_sync()
    _restart()
    derived.clear()
    monkeypatch.setattr(cache, "_rules_version", lambda: "rules-changed")
    with caplog.at_level(logging.INFO, logger=cache.__name__):
        assert cache.rebuild_sync() == 3
    assert sorted(derived) == ["a", "b", "c"]
    assert any("rules version" in r.getMessage() for r in caplog.records)
    # The new pass saved under the new version, so the next restart is warm again.
    _restart()
    derived.clear()
    cache.rebuild_sync()
    assert derived == []


def _gz(payload: bytes) -> bytes:
    return gzip.compress(payload)


def _good_payload(version: str) -> dict[str, Any]:
    return {
        "schema": cache.SNAPSHOT_SCHEMA,
        "rules_version": version,
        "entries": {"a": [_row_digest(_three_jobs()[0]), facts_of("Education Officer, P-3")]},
    }


_CORRUPT_CASES = {
    "garbage bytes": lambda v: b"\x00\xffnot a snapshot at all",
    "truncated gzip": lambda v: _gz(json.dumps(_good_payload(v)).encode())[:20],
    "truncated json": lambda v: _gz(json.dumps(_good_payload(v)).encode()[:-15]),
    "not utf-8": lambda v: _gz(b"\xff\xfe\x00{"),
    "json list": lambda v: _gz(b"[1, 2, 3]"),
    "missing entries": lambda v: _gz(
        json.dumps({"schema": cache.SNAPSHOT_SCHEMA, "rules_version": v}).encode()
    ),
    "wrong schema": lambda v: _gz(json.dumps({**_good_payload(v), "schema": 999}).encode()),
    "entry not a pair": lambda v: _gz(
        json.dumps({**_good_payload(v), "entries": {"a": "oops"}}).encode()
    ),
    "digest not text": lambda v: _gz(
        json.dumps({**_good_payload(v), "entries": {"a": [123, {}]}}).encode()
    ),
    "facts not an object": lambda v: _gz(
        json.dumps({**_good_payload(v), "entries": {"a": ["d" * 32, ["x"]]}}).encode()
    ),
    "empty file": lambda v: b"",
}


@pytest.mark.parametrize("case", sorted(_CORRUPT_CASES))
def test_corrupt_snapshot_means_full_rebuild_without_error(
    case, jobs, derived, data_dir, caplog
):
    _snapshot(data_dir).write_bytes(_CORRUPT_CASES[case](cache._rules_version()))
    with caplog.at_level(logging.INFO, logger=cache.__name__):
        assert cache.rebuild_sync() == 3
    assert sorted(derived) == ["a", "b", "c"]
    assert any("full rebuild" in r.getMessage() for r in caplog.records)
    # The good pass replaced the bad file.
    _restart()
    derived.clear()
    cache.rebuild_sync()
    assert derived == []


def test_oversized_snapshot_is_ignored(jobs, derived, data_dir, monkeypatch):
    cache.rebuild_sync()
    _restart()
    derived.clear()
    monkeypatch.setattr(cache, "MAX_SNAPSHOT_BYTES", 64)
    assert cache.rebuild_sync() == 3
    assert sorted(derived) == ["a", "b", "c"]


def test_no_data_dir_behaves_as_before(jobs, derived, monkeypatch, tmp_path):
    monkeypatch.delenv("AIDJOBS_DATA_DIR", raising=False)
    assert cache.rebuild_sync() == 3
    _restart()
    derived.clear()
    assert cache.rebuild_sync() == 3
    assert sorted(derived) == ["a", "b", "c"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("kind", ["missing", "a file"])
def test_unusable_data_dir_behaves_as_before(kind, jobs, derived, monkeypatch, tmp_path):
    target = tmp_path / "nope"
    if kind == "a file":
        target.write_text("x", encoding="utf-8")
    monkeypatch.setenv("AIDJOBS_DATA_DIR", str(target))
    assert cache.rebuild_sync() == 3
    _restart()
    derived.clear()
    assert cache.rebuild_sync() == 3
    assert sorted(derived) == ["a", "b", "c"]
    assert not (tmp_path / cache.SNAPSHOT_FILENAME).exists()


def test_failed_save_keeps_the_previous_file_and_leaves_no_temp(jobs, data_dir, monkeypatch):
    cache.rebuild_sync()
    good = _snapshot(data_dir).read_bytes()
    jobs.rows[0]["title"] = "Senior Education Officer, P-4"

    def fail_replace(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(cache.os, "replace", fail_replace)
    assert cache.rebuild_sync() == 3  # the pass itself still succeeds
    assert _snapshot(data_dir).read_bytes() == good
    assert [p.name for p in data_dir.iterdir()] == [cache.SNAPSHOT_FILENAME]


def test_failed_write_midway_leaves_no_partial_file(jobs, data_dir, monkeypatch):
    written: list[int] = []
    real = cache._write_entries

    def write_then_fail(gz, batch, first):
        real(gz, batch, first)
        written.append(len(batch))
        raise OSError("disk full")

    monkeypatch.setattr(cache, "_write_entries", write_then_fail)
    assert cache.rebuild_sync() == 3
    assert written == [3]
    assert list(data_dir.iterdir()) == []


def test_snapshot_written_in_several_batches_round_trips(data_dir, monkeypatch):
    monkeypatch.setattr(cache, "_SNAPSHOT_WRITE_BATCH", 2)
    facts = {f"job-{i}": facts_of(t) for i, t in enumerate(
        ["Driver", "Education Officer, P-3", "Finance Manager", "WASH Specialist, P-4", "Intern"]
    )}
    digests = {k: f"{i:032x}" for i, k in enumerate(facts)}
    digests.pop("job-2")  # a fact without a digest is not saved
    cache._write_snapshot(_snapshot(data_dir), facts, digests, cache._rules_version())
    loaded = cache._load_snapshot()
    assert loaded is not None
    assert loaded[1] == digests
    assert loaded[0] == {k: v for k, v in facts.items() if k != "job-2"}


def test_empty_catalogue_snapshot_round_trips(data_dir):
    cache._write_snapshot(_snapshot(data_dir), {}, {}, cache._rules_version())
    assert cache._load_snapshot() == ({}, {})


def test_stale_temp_files_are_removed_but_fresh_ones_kept(data_dir):
    stale = data_dir / f".{cache.SNAPSHOT_FILENAME}.old.tmp"
    fresh = data_dir / f".{cache.SNAPSHOT_FILENAME}.new.tmp"
    stale.write_bytes(b"x")
    fresh.write_bytes(b"x")
    old = os.path.getmtime(stale) - cache._STALE_TEMP_S - 60
    os.utime(stale, (old, old))
    assert cache._load_snapshot() is None  # no snapshot yet
    assert not stale.exists()
    assert fresh.exists()


def test_rules_version_covers_the_facts_modules():
    names = set(cache._rules_sources())
    for module in (
        "app.title_facts",
        "app.title_facts_cache",
        "app.sector_facts",
        "core.sector_classifier",
        "core.org_focus",
        "core.browse_sectors",
        "contracts.advert_language",
        "contracts.deadline_text",
        "contracts.remote_modality",
    ):
        assert module in names
    # Unrelated modules the cache imports for other reasons do not churn the version.
    assert "app.search_indexing" not in names
    assert "app.db_config" not in names


def test_rules_version_changes_with_any_rules_source():
    sources = cache._rules_sources()
    base = cache._rules_version_of(sources)
    assert base == cache._rules_version()
    changed = dict(sources)
    changed["core.org_focus"] = changed["core.org_focus"] + b"\n# new focus rule\n"
    assert cache._rules_version_of(changed) != base
    crlf = {k: v.replace(b"\n", b"\r\n") for k, v in sources.items()}
    assert cache._rules_version_of(crlf) == base


def test_rules_version_changes_with_the_bs4_version(monkeypatch):
    sources = cache._rules_sources()
    base = cache._rules_version_of(sources)
    monkeypatch.setattr(cache, "_bs4_version", lambda: "0.0.1-other")
    assert cache._rules_version_of(sources) != base


def test_rules_version_changes_with_the_python_minor_version(monkeypatch):
    sources = cache._rules_sources()
    base = cache._rules_version_of(sources)
    monkeypatch.setattr(cache, "_python_version", lambda: "2.7")
    assert cache._rules_version_of(sources) != base


def test_bs4_unavailable_turns_saved_facts_off(jobs, derived, data_dir, monkeypatch):
    def no_bs4():
        raise ImportError("no bs4")

    monkeypatch.setattr(cache, "_bs4_version", no_bs4)
    monkeypatch.setattr(cache, "_rules_version_cache", None)
    assert cache._rules_version() is None
    assert cache.rebuild_sync() == 3
    assert list(data_dir.iterdir()) == []


def test_deeply_nested_snapshot_means_full_rebuild(jobs, derived, data_dir, caplog):
    _snapshot(data_dir).write_bytes(_gz(b"[" * 100_000))
    with caplog.at_level(logging.INFO, logger=cache.__name__):
        assert cache._load_snapshot() is None  # handled inside, not by the caller's guard
        assert cache.rebuild_sync() == 3
    assert sorted(derived) == ["a", "b", "c"]
    assert any("unreadable (RecursionError)" in r.getMessage() for r in caplog.records)
    assert not any(r.exc_info for r in caplog.records)


def test_boolean_schema_is_rejected(jobs, derived, data_dir):
    payload = {**_good_payload(cache._rules_version()), "schema": True}
    assert cache.SNAPSHOT_SCHEMA == 1  # True == 1, so only a type check rejects it
    _snapshot(data_dir).write_bytes(_gz(json.dumps(payload).encode()))
    assert cache._load_snapshot() is None


def test_load_cap_is_64_mb():
    assert cache.MAX_SNAPSHOT_BYTES == 64 * 1024 * 1024


def test_snapshot_round_trip_keeps_facts_identical(data_dir):
    facts = {
        "a": facts_of("Education Officer, P-3, Fixed Term", "Home-based. " * 30,
                      source_id="x", org_name="UNICEF"),
        "b": facts_of("Driver"),
    }
    digests = {"a": "1" * 32, "b": "2" * 32}
    assert cache._write_snapshot(_snapshot(data_dir), facts, digests, cache._rules_version())
    loaded = cache._load_snapshot()
    assert loaded == (facts, digests)
    assert os.path.getsize(_snapshot(data_dir)) > 0
