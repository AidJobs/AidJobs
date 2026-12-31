"""R-3: the change-only catalogue rebuild.

The passes here run the real catalogue pass over an in-memory stand-in for the database
snapshot (app.catalogue_incremental._snapshot). The SQL itself is proved on PostgreSQL in
tests/test_catalogue_incremental_db.py.
"""
from __future__ import annotations

import copy
import hashlib
import logging
import random
import re
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any

import psycopg2
import pytest

from app import catalogue_fingerprint as fp
from app import catalogue_incremental as inc
from app import catalogue_rebuild as rebuild
from app import catalogue_targets as targets
from app import landings as landings_mod
from app import public_search_index as psi
from app import title_facts_cache as facts_cache
from app.db_config import db_config
from contracts.us_nonprofit_cohort import organisation_ein_verified

SEEN = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 29)
TITLES = (
    "Education Officer, P-3, Fixed Term",
    "Programme Manager - Nutrition",
    "Finance Assistant (Remote)",
    "Senior Humanitarian Advisor",
    "National Consultant - WASH, Home-based",
    "Driver",
    "Global Roster - Health",
)
ORGS = ("Acme Relief", "World Food Org", "Charity Trust", "Hope Foundation", "Acme relief")
PLACES = (
    ("New York, NY", "US", "NY"),
    ("Nairobi, Kenya", "KE", None),
    ("Kenya", None, None),
    ("United States", None, "TX"),
    ("Global", None, None),
    ("Paris; Rome", "", None),
    (None, "fr", None),
)


def _jid(i: int) -> str:
    return f"00000000-0000-4000-8000-{i:012d}"


def _sid(i: int) -> str:
    return f"10000000-0000-4000-8000-{i:012d}"


def _oid(i: int) -> str:
    return f"20000000-0000-4000-8000-{i:012d}"


def _job(i: int) -> dict[str, Any]:
    location, iso, state = PLACES[i % len(PLACES)]
    return {
        "id": _jid(i),
        "title": TITLES[i % len(TITLES)],
        "org_name": ORGS[i % len(ORGS)],
        "location_raw": location,
        "country_iso": iso,
        "us_state": state,
        "is_remote": i % 4 == 0,
        "deadline": date(2099, 1, 1 + i % 28) if i % 3 else None,
        "apply_url": f"https://example.org/jobs/{i}",
        "last_seen_at": SEEN + timedelta(minutes=i % 3),
        "source_id": _sid(i % 4),
        "organisation_id": _oid(i % 3) if i % 5 else None,
        "description": f"Lead programme {i % 7} on health and education.",
        "contract_type": "Fixed term" if i % 2 else None,
        "advert_language": "en",
        "status": "active",
        "deleted_at": None,
    }


def _content(job: dict[str, Any]) -> str:
    raw = repr([job.get(c) for c in inc.DIGEST_COLUMNS])
    return hashlib.md5(raw.encode()).hexdigest()


def _facts_digest(job: dict[str, Any]) -> str:
    keys = ("title", "description", "contract_type", "is_remote", "advert_language",
            "source_id", "org_name")
    raw = repr([job.get(k) for k in keys] + [job.get("deadline") is not None])
    return hashlib.md5(raw.encode()).hexdigest()


_FACTS: dict[str, dict[str, Any]] = {}


class FakeDb:
    def __init__(self, n: int = 110) -> None:
        self.jobs = {_jid(i): _job(i) for i in range(n)}
        self.sources = {_sid(0): "ngo", _sid(1): "un", _sid(2): "foundation", _sid(3): None}
        self.orgs = {_oid(0): ("12-3456789", None), _oid(1): ("98-7654321", "university"),
                     _oid(2): (None, None)}
        self.today = TODAY
        self.identity: Any = ("trigger", 1)
        self.calls: list[tuple[str, Any]] = []
        self.fail: str | None = None
        self.during_load = None

    def _open(self) -> list[dict[str, Any]]:
        rows = [j for j in self.jobs.values()
                if j["status"] == "active" and j["deleted_at"] is None
                and (j["deadline"] is None or j["deadline"] >= self.today)]
        random.Random(len(self.calls)).shuffle(rows)
        return rows

    def _outside(self, j: dict[str, Any]) -> tuple:
        ein, excluded = self.orgs.get(j["organisation_id"], (None, None))
        return self.sources.get(j["source_id"]), ein, excluded

    def landing_row(self, j: dict[str, Any]) -> dict[str, Any]:
        org_type, ein, excluded = self._outside(j)
        row = {k: j.get(k) for k in ("id", "title", "org_name", "location_raw", "country_iso",
                                 "us_state", "is_remote", "deadline", "apply_url",
                                 "last_seen_at", "source_id", "posted_on", "first_seen_at",
                                 "created_at")}
        row.update(org_type=org_type, ein=ein, excluded_reason=excluded)
        return row

    def facts_row(self, j: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": j["id"], "title": j["title"], "deadline": j["deadline"],
            "description_for_facts": j["description"], "rolling_source": None,
            "contract_type": j["contract_type"], "is_remote": j["is_remote"],
            "advert_language": j["advert_language"], "source_id": j["source_id"],
            "org_name": j["org_name"], "digest": _facts_digest(j),
        }

    def _note(self, name: str, arg: Any = None) -> None:
        self.calls.append((name, arg))
        if self.fail == name:
            self.fail = None
            raise RuntimeError("db down")

    def full_jobs(self) -> list[dict[str, Any]]:
        """What a from-scratch load gives, computed without the code under test."""
        rows = []
        for j in sorted(self._open(), key=lambda r: r["id"]):
            row = self.landing_row(j)
            row["ein_verified"] = organisation_ein_verified(row["ein"], row["excluded_reason"])
            facts_row = self.facts_row(j)
            known = _FACTS.get(facts_row["digest"])
            if known is None:
                known = _FACTS[facts_row["digest"]] = facts_cache._facts_from_open_row(facts_row)
            row["facts"] = dict(known)
            rows.append(row)
        return rows


class FakeSnapshot:
    def __init__(self, db: FakeDb) -> None:
        self.db = db

    def trigger_identity(self):
        self.db._note("identity")
        return self.db.identity

    def open_ids(self):
        self.db._note("open_ids")
        return [j["id"] for j in self.db._open()]

    def digest_rows(self):
        self.db._note("digests")
        return {
            j["id"]: inc.DigestRow(
                _content(j), j["last_seen_at"], *self.db._outside(j),
                j.get("posted_on"), j.get("first_seen_at"), j.get("created_at"),
            )
            for j in self.db._open()
        }

    def _pick(self, ids):
        rows = self.db._open()
        return rows if ids is None else [j for j in rows if j["id"] in set(ids)]

    def landing_rows(self, ids=None):
        self.db._note("landing_rows", None if ids is None else sorted(ids))
        if self.db.during_load:
            hook, self.db.during_load = self.db.during_load, None
            hook()
        return [self.db.landing_row(j) for j in self._pick(ids)]

    def facts_digests(self):
        self.db._note("facts_digests")
        return {j["id"]: _facts_digest(j) for j in self.db._open()}

    def facts_rows(self, ids=None):
        self.db._note("facts_rows", None if ids is None else sorted(ids))
        return [self.db.facts_row(j) for j in self._pick(ids)]


def _forget() -> None:
    rebuild.reset_for_tests()
    facts_cache._reset_cache_for_tests()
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
    for name in ("AIDJOBS_DATA_DIR", "AIDJOBS_GIT_SHA", "AIDJOBS_PROCESS_ROLE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(psi, "_server_today", lambda: TODAY)
    _forget()
    yield
    _forget()


@pytest.fixture
def db(monkeypatch):
    fake = FakeDb()

    @contextmanager
    def snapshot():
        yield FakeSnapshot(fake)

    monkeypatch.setattr(inc, "_probe_digest", lambda: True)
    monkeypatch.setattr(inc, "_snapshot", snapshot)
    hooks: list[Any] = []
    monkeypatch.setattr("app.catalogue_revalidate.notify_frontend_catalogue_revalidate",
                        lambda *, targets=None: hooks.append(targets) or True)
    fake.hooks = hooks
    return fake


def _pass() -> str:
    with rebuild._lock:
        rebuild._requests["changed"] += 1
        gen = rebuild._gen
    rebuild._after_sleep(gen)
    return inc.last_mode()


def _assert_equals_full(db: FakeDb) -> None:
    jobs = db.full_jobs()
    assert landings_mod.get_cached_catalog() == landings_mod.build_catalog_from_jobs(jobs)
    assert psi.get_cached_index() == psi.build_index_from_jobs(jobs)
    assert rebuild._swapped.fingerprint == fp.catalogue_fingerprint(jobs)
    assert facts_cache._cache == {j["id"]: j["facts"] for j in jobs}
    assert facts_cache._digests == {j["id"]: _facts_digest(db.jobs[j["id"]]) for j in jobs}


def _calls(db: FakeDb, name: str) -> list[Any]:
    return [arg for n, arg in db.calls if n == name]


# --- without the column (before the apply, or after a rollback) -------------------------------


class _Cur:
    def __init__(self, log, answer):
        self.log, self.answer = log, answer

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None

    def execute(self, sql, params=None):
        self.log.append(" ".join(sql.split()))

    def fetchone(self):
        return self.answer


class _Conn:
    def __init__(self, log, answer):
        self.log, self.answer = log, answer

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None

    def cursor(self, **kw):
        return _Cur(self.log, self.answer)

    def close(self):
        return None


def test_without_the_column_one_probe_and_then_todays_pass(monkeypatch, caplog):
    log: list[str] = []
    monkeypatch.setattr(psycopg2, "connect", lambda **kw: _Conn(log, (False,)))
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    with caplog.at_level(logging.INFO, logger="app.catalogue_incremental"):
        assert inc.prepare() is None
        probed = list(log)
        assert inc.prepare() is None
    assert log == probed  # looked for once per process
    assert any("content_digest" in s and "pg_attribute" in s for s in probed)
    assert not any("FROM jobs" in s for s in probed)
    assert caplog.text.count("no jobs.content_digest column") == 1


def _clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(inc, "_now", lambda: now[0])
    return now


def test_a_failed_probe_is_tried_again_after_a_backoff(monkeypatch):
    now = _clock(monkeypatch)
    answers = [RuntimeError("down"), False]

    def probe():
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(inc, "_probe_digest", probe)
    assert inc.prepare() is None
    assert inc.prepare() is None
    assert answers == [False]  # not asked again at once
    now[0] += inc.PROBE_RETRY_S
    assert inc.prepare() is None
    assert inc.prepare() is None
    assert answers == []


def test_the_held_pass_runs_todays_loaders(monkeypatch):
    order: list[str] = []
    monkeypatch.setattr(inc, "_probe_digest", lambda: False)
    monkeypatch.setattr(facts_cache, "_load_open_job_facts",
                        lambda *a: order.append("facts") or {})
    monkeypatch.setattr(db_config, "get_connection_params", lambda: None)
    assert rebuild._rebuild_pass_keep_previous_on_error() is False
    assert order == ["facts"]
    assert inc.last_mode() == "held"


# --- equality ---------------------------------------------------------------------------------


def test_incremental_passes_equal_a_full_rebuild(db):
    assert rebuild.run_startup_pass() is True
    assert inc.last_mode() == "full"
    _assert_equals_full(db)

    def step(change, expected_rows):
        change()
        db.calls.clear()
        assert _pass() == "incremental"
        _assert_equals_full(db)
        assert _calls(db, "landing_rows") == ([sorted(expected_rows)] if expected_rows else [])
        assert _calls(db, "facts_digests") == []  # no hashing of every description
        assert len(_calls(db, "open_ids")) == 1

    # new
    step(lambda: db.jobs.update({_jid(500): _job(500), _jid(501): _job(7) | {"id": _jid(501)}}),
         [_jid(500), _jid(501)])
    # changed title, country, hub inputs, organisation name, description
    step(lambda: db.jobs[_jid(1)].update(title="Chief of Party"), [_jid(1)])
    step(lambda: db.jobs[_jid(2)].update(country_iso="US", us_state="CA",
                                         location_raw="Fresno, CA", is_remote=True), [_jid(2)])
    step(lambda: db.jobs[_jid(3)].update(org_name="New Charity Org", organisation_id=_oid(0)),
         [_jid(3)])
    step(lambda: db.jobs[_jid(4)].update(description="Finance and accounting role."), [_jid(4)])
    # removed outright
    step(lambda: db.jobs.pop(_jid(5)), [])
    # expired and hidden
    step(lambda: db.jobs[_jid(6)].update(status="expired"), [])
    step(lambda: db.jobs[_jid(8)].update(deleted_at=SEEN), [])
    # returning
    step(lambda: db.jobs[_jid(6)].update(status="active"), [_jid(6)])
    # deadline passed
    step(lambda: db.jobs[_jid(9)].update(deadline=TODAY - timedelta(days=1)), [])
    # outside the jobs row: source type and EIN verification
    step(lambda: db.sources.update({_sid(1): "ngo"}),
         [j["id"] for j in db._open() if j["source_id"] == _sid(1)])
    step(lambda: db.orgs.update({_oid(2): ("11-1111111", None)}),
         [j["id"] for j in db._open() if j["organisation_id"] == _oid(2)])
    step(lambda: db.orgs.update({_oid(0): ("12-3456789", "hospital")}),
         [j["id"] for j in db._open() if j["organisation_id"] == _oid(0)])
    # a whole organisation leaves, which changes a colliding slug
    gone = [k for k, j in db.jobs.items() if j["org_name"] == "Acme relief"]
    step(lambda: [db.jobs.pop(k) for k in gone], [])
    # a blank organisation name
    step(lambda: db.jobs[_jid(10)].update(org_name="  "), [_jid(10)])
    step(lambda: db.jobs[_jid(11)].update(org_name=None), [_jid(11)])


def test_random_changes_stay_equal(db):
    rebuild.run_startup_pass()
    rng = random.Random(42)
    next_id = 1000
    for _ in range(12):
        for _ in range(rng.randint(1, 8)):
            kind = rng.choice(("new", "edit", "drop", "expire", "back", "seen"))
            ids = sorted(db.jobs)
            key = rng.choice(ids)
            if kind == "new":
                db.jobs[_jid(next_id)] = _job(next_id)
                next_id += 1
            elif kind == "edit":
                location, iso, state = rng.choice(PLACES)
                db.jobs[key].update(location_raw=location, country_iso=iso, us_state=state,
                                    title=rng.choice(TITLES), org_name=rng.choice(ORGS))
            elif kind == "drop":
                db.jobs.pop(key)
            elif kind == "expire":
                db.jobs[key]["status"] = "expired"
            elif kind == "back":
                db.jobs[key]["status"] = "active"
            else:
                db.jobs[key]["last_seen_at"] = SEEN + timedelta(hours=rng.randint(1, 9))
        db.jobs[_jid(next_id)] = _job(next_id)  # always a real change, so the pass swaps
        next_id += 1
        assert _pass() == "incremental"
        _assert_equals_full(db)


def test_hub_and_country_membership_follow_the_change(db):
    rebuild.run_startup_pass()
    key = _jid(1)  # KE, un
    db.jobs[key].update(country_iso="US", location_raw="Austin, TX", us_state="TX",
                        source_id=_sid(0), organisation_id=_oid(0), is_remote=True)
    assert _pass() == "incremental"
    row = next(j for j in psi.get_cached_index() if j["id"] == key)
    assert row["iso"] == "US" and row["country_filter_key"] == "US"
    assert {"nonprofit", "remote-nonprofit", "ngo"} <= set(row["hub_slugs"])
    catalog = landings_mod.get_cached_catalog()
    for kind, slug in (("country", "us"), ("hub", "nonprofit"), ("state", "tx")):
        assert key in {c["id"] for c in landings_mod.find_landing(catalog, kind, slug)["jobs"]}
    ke = landings_mod.find_landing(catalog, "country", "ke")
    assert key not in {c["id"] for c in ke["jobs"]}
    _assert_equals_full(db)


def test_only_changed_jobs_are_derived_and_hubs_once_per_job(db, monkeypatch):
    hub_calls: list[str] = []
    iso_calls: list[Any] = []
    real_hub, real_iso = landings_mod.hub_membership, psi.resolve_iso
    monkeypatch.setattr(psi, "resolve_iso",
                        lambda c, loc: iso_calls.append(loc) or real_iso(c, loc))
    rebuild.run_startup_pass()
    iso_calls.clear()
    before = {j["id"]: j for j in psi.get_cached_index()}
    catalog_before = {e["path"]: e for e in landings_mod.get_cached_catalog()}
    monkeypatch.setattr(inc, "_hub_membership",
                        lambda **kw: hub_calls.append(kw["title"]) or real_hub(**kw))
    db.jobs[_jid(1)].update(title="Logistics Officer")
    assert _pass() == "incremental"
    assert hub_calls == ["Logistics Officer"]
    assert iso_calls == ["Nairobi, Kenya"]
    after = {j["id"]: j for j in psi.get_cached_index()}
    assert all(after[k] is before[k] for k in after if k != _jid(1))
    catalog_after = {e["path"]: e for e in landings_mod.get_cached_catalog()}
    assert catalog_after["/country/us"] is catalog_before["/country/us"]
    assert catalog_after["/country/ke"] is not catalog_before["/country/ke"]


def test_duplicate_memberships_and_ties_match_the_full_builder():
    jobs = []
    for i in range(140):
        row = FakeDb(0).landing_row(_job(i))
        row["facts"] = {"sectors": ["Health", "Health", "Education"],
                        "functions": ["Programme Management"], "roles": []}
        jobs.append(row)
    state = inc.Derived.build(jobs)
    assert state.catalog == landings_mod.build_catalog_from_jobs(jobs)
    assert state.index == psi.build_index_from_jobs(jobs)
    changed = copy.deepcopy(jobs[3:])
    changed[0]["facts"] = {"sector_primary": [{"browse": "Health"}, "Health"]}
    changed[1]["last_seen_at"] = SEEN + timedelta(days=1)
    nxt = state.update(changed)
    assert nxt.catalog == landings_mod.build_catalog_from_jobs(changed)
    assert nxt.index == psi.build_index_from_jobs(changed)
    assert state.catalog == landings_mod.build_catalog_from_jobs(jobs)  # the old one untouched


# --- R-1 and R-2 ------------------------------------------------------------------------------


def test_unchanged_pass_keeps_memory_and_later_swap_has_new_last_seen(db):
    rebuild.run_startup_pass()
    catalog = landings_mod.get_cached_catalog()
    later = SEEN + timedelta(days=1)
    db.jobs[_jid(20)]["last_seen_at"] = later
    assert _pass() == "incremental"
    assert landings_mod.get_cached_catalog() is catalog
    db.jobs[_jid(21)]["title"] = "Driver Lead"
    assert _pass() == "incremental"
    row = next(j for j in psi.get_cached_index() if j["id"] == _jid(20))
    assert row["last_seen_at"] == later.isoformat()
    _assert_equals_full(db)


def test_the_six_hour_refresh_still_swaps(db, monkeypatch, caplog):
    rebuild.run_startup_pass()
    later = SEEN + timedelta(days=1)
    for j in db.jobs.values():
        j["last_seen_at"] = later
    real = time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: real() + rebuild.REFRESH_UNCHANGED_AFTER_S)
    with caplog.at_level(logging.INFO, logger="app.catalogue_rebuild"):
        assert _pass() == "incremental"
    assert "swapping to refresh last-seen dates" in caplog.text
    assert {j["last_seen_at"] for j in psi.get_cached_index()} == {later.isoformat()}
    assert len(db.hooks) == 1
    _assert_equals_full(db)


def test_a_full_pass_kept_with_new_last_seen_becomes_the_baseline(db):
    rebuild.run_startup_pass()
    catalog = landings_mod.get_cached_catalog()
    for i in range(0, 110, 2):
        db.jobs[_jid(i)]["last_seen_at"] = SEEN + timedelta(days=1)
    facts_cache._reset_cache_for_tests()
    assert _pass() == "full"
    assert landings_mod.get_cached_catalog() is catalog  # R-1 kept memory
    db.jobs[_jid(1)]["title"] = "Logistics Officer"
    assert _pass() == "incremental"
    _assert_equals_full(db)


def test_r2_targets_match_a_full_rebuild(db):
    rebuild.run_startup_pass()
    old = db.full_jobs()
    old_catalog = landings_mod.build_catalog_from_jobs(old)
    old_index = psi.build_index_from_jobs(old)
    db.jobs[_jid(1)]["title"] = "Logistics Officer"
    assert _pass() == "incremental"
    new = db.full_jobs()
    new_catalog = landings_mod.build_catalog_from_jobs(new)
    new_index = psi.build_index_from_jobs(new)
    a, b = targets.landing_digests(old_catalog), targets.landing_digests(new_catalog)
    assert db.hooks[-1] == {
        "schema": 1,
        "scope": "targeted",
        "landings": sorted(p for p in a.keys() | b.keys() if a.get(p) != b.get(p)),
        "home": targets.home_digest(old_index) != targets.home_digest(new_index),
        "sitemap": (targets.sitemap_digest(old_index, old_catalog)
                    != targets.sitemap_digest(new_index, new_catalog)),
    }


# --- fallbacks --------------------------------------------------------------------------------


def test_drop_ids_of_a_still_open_job_continues_incrementally(db):
    rebuild.run_startup_pass()
    psi.drop_ids([_jid(0)])
    assert _pass() == "incremental"
    assert _jid(0) in {j["id"] for j in psi.get_cached_index()}
    assert len(db.hooks) == 2
    _assert_equals_full(db)
    assert _pass() == "incremental"


def test_drop_ids_after_expiry_continues_incrementally(db):
    rebuild.run_startup_pass()
    db.jobs[_jid(3)]["status"] = "expired"
    db.jobs[_jid(4)]["deleted_at"] = SEEN
    psi.drop_ids([_jid(3), _jid(4)])
    assert _pass() == "incremental"
    assert not {_jid(3), _jid(4)} & {j["id"] for j in psi.get_cached_index()}
    _assert_equals_full(db)


def test_a_search_index_rebuilt_outside_the_pass_falls_back(db):
    rebuild.run_startup_pass()
    psi.rebuild_from_jobs(db.full_jobs())
    assert _pass() == "full"
    _assert_equals_full(db)


def test_a_drop_during_the_load_is_kept_out_until_the_next_swap(db):
    rebuild.run_startup_pass()
    db.jobs[_jid(1)]["title"] = "Logistics Officer"
    db.during_load = lambda: psi.drop_ids([_jid(2)])
    _pass()
    assert _jid(2) not in {j["id"] for j in psi.get_cached_index()}
    # R-1 keeps that index while the fingerprint is unchanged; the next change swaps it all.
    assert _pass() == "incremental"
    db.jobs[_jid(1)]["title"] = "Logistics Lead"
    assert _pass() == "incremental"
    _assert_equals_full(db)


def test_landings_or_facts_replaced_outside_fall_back(db):
    rebuild.run_startup_pass()
    landings_mod.rebuild_from_jobs(db.full_jobs())
    assert _pass() == "full"
    facts_cache._reset_cache_for_tests({_jid(0): {"level": "x"}})
    assert _pass() == "full"
    _assert_equals_full(db)


def test_a_new_day_removes_past_deadlines_incrementally(db, monkeypatch):
    db.jobs[_jid(5)]["deadline"] = TODAY
    rebuild.run_startup_pass()
    db.today = TODAY + timedelta(days=1)
    monkeypatch.setattr(psi, "_server_today", lambda: db.today)
    assert _pass() == "incremental"
    assert _jid(5) not in {j["id"] for j in psi.get_cached_index()}
    _assert_equals_full(db)


@pytest.mark.parametrize("change", ["rules", "trigger", "constants"])
def test_rule_changes_fall_back(db, monkeypatch, change):
    rebuild.run_startup_pass()
    if change == "rules":
        monkeypatch.setattr(facts_cache, "_rules_version", lambda: "other-rules")
    elif change == "trigger":
        db.identity = ("trigger", 2)
    else:
        monkeypatch.setattr(landings_mod, "INDEX_ON", 5)
    assert _pass() == "full"
    if change != "constants":
        _assert_equals_full(db)
    assert _pass() == "incremental"


def test_a_facts_rules_change_recomputes_every_job(db, monkeypatch):
    rebuild.run_startup_pass()
    monkeypatch.setattr(facts_cache, "_rules_version", lambda: "other-rules")
    db.calls.clear()
    assert _pass() == "full"
    assert _calls(db, "facts_rows") == [None]


def test_unknown_facts_rules_never_go_incremental(db, monkeypatch):
    monkeypatch.setattr(facts_cache, "_rules_version", lambda: None)
    rebuild.run_startup_pass()
    assert _pass() == "full"


def test_a_missing_trigger_uses_todays_pass(db, monkeypatch):
    rebuild.run_startup_pass()
    db.identity = None
    used = []
    monkeypatch.setattr(facts_cache, "_load_open_job_facts", lambda *a: used.append(1) or {})
    monkeypatch.setattr(db_config, "get_connection_params", lambda: None)
    rebuild._rebuild_pass_keep_previous_on_error()
    assert used == [1]
    assert inc.last_mode() == "held"


class _RowsCur(_Cur):
    def fetchall(self):
        return [dict(r) for r in self.answer]


class _RowsConn(_Conn):
    def __init__(self, rows):
        super().__init__([], rows)

    def cursor(self, **kw):
        return _RowsCur(self.log, self.answer)


@pytest.mark.parametrize("where", ["identity", "open_ids", "digests", "landing_rows",
                                   "facts_rows"])
def test_a_load_error_falls_back_to_todays_full_pass(db, monkeypatch, where):
    rebuild.run_startup_pass()
    db.jobs[_jid(1)]["title"] = "Logistics Officer"
    db.fail = where
    used = []

    def facts(*a):
        used.append("facts")
        out = {}
        for j in db._open():
            row = db.facts_row(j)
            out[j["id"]] = facts_cache._facts_from_open_row(row)
            a[2][j["id"]] = row["digest"]
        return out

    monkeypatch.setattr(facts_cache, "_load_open_job_facts", facts)
    rows = [db.landing_row(j) for j in db._open()]
    monkeypatch.setattr(psycopg2, "connect", lambda **kw: used.append("load") or _RowsConn(rows))
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    assert _pass() == "fallback"
    assert used == ["facts", "load"]
    _assert_equals_full(db)
    assert _pass() == "full"  # a fresh baseline after the error
    assert _pass() == "incremental"


def test_repeated_load_errors_back_off_to_todays_pass(db, monkeypatch, caplog):
    now = _clock(monkeypatch)
    rebuild.run_startup_pass()
    monkeypatch.setattr(facts_cache, "_load_open_job_facts", lambda *a: {})
    monkeypatch.setattr(db_config, "get_connection_params", lambda: None)
    db.calls.clear()
    with caplog.at_level(logging.INFO, logger="app.catalogue_incremental"):
        for _ in range(inc.FAILURES_BEFORE_BACKOFF + 3):
            db.fail = "open_ids"
            rebuild._rebuild_pass_keep_previous_on_error()
            assert inc.last_mode() == "fallback"
    assert len(_calls(db, "identity")) == inc.FAILURES_BEFORE_BACKOFF
    assert caplog.text.count("staying on the full pass") == 1
    db.fail = None
    now[0] += inc.FAILURE_BACKOFF_S
    assert _pass() == "full"
    assert _pass() == "incremental"


def test_a_successful_load_between_failures_resets_the_count(db, monkeypatch):
    _clock(monkeypatch)
    rebuild.run_startup_pass()
    monkeypatch.setattr(facts_cache, "_load_open_job_facts", lambda *a: {})
    monkeypatch.setattr(db_config, "get_connection_params", lambda: None)
    for _ in range(2):
        for _ in range(inc.FAILURES_BEFORE_BACKOFF - 1):
            db.fail = "open_ids"
            rebuild._rebuild_pass_keep_previous_on_error()
            assert inc.last_mode() == "fallback"
        assert _pass() == "full"
    assert _pass() == "incremental"


def test_a_build_error_falls_back_to_the_full_builders(db, monkeypatch):
    rebuild.run_startup_pass()
    db.jobs[_jid(1)]["title"] = "Logistics Officer"

    def boom(self, jobs):
        raise RuntimeError("bug")

    monkeypatch.setattr(inc.Derived, "update", boom)
    assert _pass() == "fallback"
    _assert_equals_full(db)


def test_warm_start_reuses_saved_facts(db, monkeypatch, tmp_path):
    monkeypatch.setenv("AIDJOBS_DATA_DIR", str(tmp_path))
    rebuild.run_startup_pass()
    _forget()
    db.calls.clear()
    db.jobs[_jid(3)]["title"] = "Logistics Officer"
    rebuild.run_startup_pass()
    assert _calls(db, "facts_rows") == [[_jid(3)]]
    _assert_equals_full(db)


def test_an_empty_catalogue_works(db):
    db.jobs.clear()
    assert rebuild.run_startup_pass() is True
    assert landings_mod.get_cached_catalog() == []
    db.jobs[_jid(1)] = _job(1)
    assert _pass() == "incremental"
    _assert_equals_full(db)


# Read on every pass inside the served last_seen_at, so outside the digest.
_SEEN_INPUTS = {"last_seen_at", "created_at", "last_confirmed_at"}
_CHECK_COLUMNS = {"last_confirmed_at", "last_checked_at", "link_status"}


@pytest.mark.parametrize("mode", ["off", "report", "live", "hold"])
def test_the_digest_covers_every_jobs_column_the_catalogue_reads(monkeypatch, mode):
    from contracts import job_check_mode

    monkeypatch.setattr(job_check_mode, "MODE", mode)
    on = mode in ("live", "hold")
    read = {"title", "org_name", "location_raw", "country_iso", "us_state", "is_remote",
            "deadline", "apply_url", "source_id", "organisation_id", "description",
            "contract_type", "advert_language", "status", "deleted_at"}
    assert set(inc.DIGEST_COLUMNS) == read
    assert not (_SEEN_INPUTS | _CHECK_COLUMNS) & set(inc.TRIGGER_COLUMNS)
    assert inc.open_ids_sql().split("FROM")[0].split() == ["SELECT", "id::text"]
    conn = _RowsConn([])
    monkeypatch.setattr(psycopg2, "connect", lambda **kw: conn)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "fake"})
    landings_mod.load_open_landing_jobs()
    loader = conn.log[-1]
    columns = " ".join(landings_mod.open_job_columns_sql().split())
    assert columns in loader
    assert columns in " ".join(inc._landing_rows_sql(True).split())
    seen = (f"{job_check_mode.confirmed_at_sql('j')} AS last_seen_at" if on
            else "j.last_seen_at")
    inputs = _SEEN_INPUTS if on else {"last_seen_at"}
    assert set(re.findall(r"\bj\.(\w+)", seen)) == inputs
    digests = " ".join(inc.digest_rows_sql().split())
    for sql in (loader, digests):
        # Those inputs appear only inside the served last_seen_at, which each pass reads.
        assert sql.count(seen) == 1
        used = set(re.findall(r"\bj\.(\w+)", sql.replace(seen, ""))) - {"id", "content_digest"}
        # posted_on, first_seen_at and created_at are read each pass for listed_on.
        assert used <= set(inc.DIGEST_COLUMNS) | {"posted_on", "first_seen_at", "created_at"}

    facts_inputs = _identifiers(facts_cache.FACTS_DIGEST_SQL)
    assert {"title", "description", "deadline", "org_name"} <= facts_inputs
    assert facts_inputs <= set(inc.DIGEST_COLUMNS)

    raw: list[str] = []
    monkeypatch.setattr(_RowsCur, "execute", lambda self, sql, params=None: raw.append(sql))
    monkeypatch.setattr(_RowsCur, "fetchmany", lambda self, n: [], raising=False)
    facts_cache._load_open_job_facts(None, None, {})
    original = _select_list(raw[-1])
    ours = _select_list(inc._facts_rows_sql(False))
    assert ours == original
    assert _identifiers(original) - _FACTS_ALIASES <= set(inc.DIGEST_COLUMNS)


_SQL_WORDS = {"md5", "concat_ws", "chr", "coalesce", "is", "not", "null", "text", "as", "case",
              "when", "then", "end", "and", "left", "s"}
_FACTS_ALIASES = {"id", "description_for_facts", "rolling_source", "digest"}


def _identifiers(sql: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z_0-9]*", sql)} - _SQL_WORDS


def _select_list(sql: str) -> str:
    flat = " ".join(re.sub(r"--[^\n]*", "", sql).split())
    return flat.split("SELECT ", 1)[1].split(" FROM jobs", 1)[0]


def _served_seen(sql: str, j: dict[str, Any]):
    """The last_seen_at that ``sql`` selects for this row."""
    if "last_confirmed_at" not in sql:
        return j["last_seen_at"]
    values = [j["last_seen_at"] or j.get("created_at"), j.get("last_confirmed_at")]
    return max((v for v in values if v is not None), default=None)


@pytest.mark.parametrize("mode", ["live", "hold"])
def test_confirmations_take_the_reseen_path_and_equal_a_full_rebuild(db, monkeypatch, mode):
    from contracts import job_check_mode

    monkeypatch.setattr(job_check_mode, "MODE", mode)
    plain_row = db.landing_row

    def landing_row(j):
        return {**plain_row(j), "last_seen_at": _served_seen(inc._landing_rows_sql(True), j)}

    def digest_rows(self):
        sql = inc.digest_rows_sql()
        return {j["id"]: inc.DigestRow(
                    _content(j), _served_seen(sql, j), *db._outside(j),
                    j.get("posted_on"), j.get("first_seen_at"), j.get("created_at"),
                )
                for j in db._open()}

    db.landing_row = landing_row
    monkeypatch.setattr(FakeSnapshot, "digest_rows", digest_rows)
    for j in db.jobs.values():
        j.update(created_at=SEEN - timedelta(days=20), last_confirmed_at=None)
    db.jobs[_jid(3)]["last_seen_at"] = None

    def served(i):
        return next(j for j in psi.get_cached_index() if j["id"] == _jid(i))["last_seen_at"]

    rebuild.run_startup_pass()
    assert served(3) == (SEEN - timedelta(days=20)).isoformat()
    _assert_equals_full(db)

    later = SEEN + timedelta(days=8)
    db.jobs[_jid(20)]["last_confirmed_at"] = later
    db.jobs[_jid(3)]["last_confirmed_at"] = later
    db.jobs[_jid(4)]["last_confirmed_at"] = SEEN - timedelta(days=1)  # older than the sighting
    db.calls.clear()
    assert _pass() == "incremental"
    assert _calls(db, "landing_rows") == []
    db.jobs[_jid(21)].update(title="Driver Lead", last_confirmed_at=later)
    db.calls.clear()
    assert _pass() == "incremental"
    assert _calls(db, "landing_rows") == [[_jid(21)]]
    assert served(20) == served(3) == served(21) == later.isoformat()
    assert served(4) == db.jobs[_jid(4)]["last_seen_at"].isoformat()
    _assert_equals_full(db)

    # Hidden, then restored with a confirmation; a confirmation cleared with a new address.
    db.jobs[_jid(5)]["deleted_at"] = later
    db.jobs[_jid(20)].update(apply_url="https://example.org/moved", last_confirmed_at=None)
    assert _pass() == "incremental"
    _assert_equals_full(db)
    db.jobs[_jid(5)].update(deleted_at=None, last_confirmed_at=later)
    assert _pass() == "incremental"
    assert served(5) == later.isoformat()
    _assert_equals_full(db)


def test_the_open_job_queries_follow_the_rule_at_call_time(monkeypatch):
    from contracts import open_job

    monkeypatch.setattr(open_job, "OPEN_JOBS_SQL", "status = 'other'")
    assert "status = 'other'" in inc.open_ids_sql()
    assert "j.status = 'other'" in inc.digest_rows_sql()


def test_the_pass_logs_how_many_facts_rows_it_read(db, caplog):
    with caplog.at_level(logging.INFO, logger="app.catalogue_incremental"):
        rebuild.run_startup_pass()
        assert "110 facts rows read" in caplog.text
        db.jobs[_jid(1)]["title"] = "Logistics Officer"
        assert _pass() == "incremental"
        assert "1 facts rows read" in caplog.text
