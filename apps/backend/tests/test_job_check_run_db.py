"""The per-job confirmation run against real PostgreSQL.

Runs where tests/test_crawl_ownership.py runs. In CI the run connects as aidjobs_app.
The checker and the clock are fakes.
"""
import asyncio
import importlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
import psycopg2.errors
import psycopg2.extensions
import pytest

import orchestrator
from contracts import expiry, job_check
from tests import job_check_fakes as fakes

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    ADMIN_URL,
    TEST_URL,
    _sql,
    schema,
)

REPO = Path(__file__).resolve().parents[3]
MIGRATIONS = REPO / "infra" / "migrations"
ROLLBACK = MIGRATIONS / "held" / "pjc_job_check_rollback.sql"
RUNBOOK = REPO / "docs" / "runbooks" / "per-job-check.md"
UTC = timezone.utc
START = datetime(2027, 1, 5, 0, 1, tzinfo=UTC)
MARKER = "D-7 unread source"


def mod(name):
    return importlib.import_module(f"contracts.job_check_{name}")


def forward():
    held = MIGRATIONS / "held" / "pjc_job_check.sql"
    return held if held.is_file() else MIGRATIONS / "pjc_job_check.sql"


def migrate(path):
    _sql(path.read_text(encoding="utf-8"))


def has_schema():
    return _sql("SELECT to_regclass('public.job_check_days') IS NOT NULL")[0][0]


@pytest.fixture(scope="module")
def migrated(schema):  # noqa: F811
    before = has_schema()
    migrate(forward())
    admin = psycopg2.connect(ADMIN_URL, options="-c synchronous_commit=off")
    admin.autocommit = True
    yield admin
    admin.close()
    if not before:
        migrate(ROLLBACK)


class World:
    def __init__(self, admin):
        self.admin = admin
        self.clock = fakes.Clock(START)
        self.checker = fakes.Checker("unknown")
        self.controls = set()
        self.control_answer = "open"
        self.checker.fallback = lambda t: (
            self.control_answer if t.job_id in self.controls else None)
        self.conns = []
        self.n = 0
        self.healthy = []
        self.meta = {}
        self.going = True
        self.sleeps = []
        self.on_sleep = None

    # -- setup, as the admin login
    def q(self, sql, params=None):
        with self.admin.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else None

    def connect(self):
        conn = psycopg2.connect(TEST_URL, options="-c synchronous_commit=off")
        self.conns.append(conn)
        return conn

    def source(self, host=None, system="workable", status="active", healthy=True):
        self.n += 1
        host = host or f"h{self.n}.test"
        sid = str(self.q(
            "INSERT INTO sources (org_name, careers_url, status, org_type, next_run_at,"
            " created_at) VALUES (%s, %s, %s, 'ngo', %s, %s) RETURNING id",
            (f"Org {self.n}", f"https://{host}/{system}?s={self.n}", status,
             self.clock.now + timedelta(days=400), self.clock.now - timedelta(days=400)))[0][0])
        self.meta[sid] = (host, system)
        if healthy:
            self.healthy.append(sid)
        return sid

    def job(self, sid, age=8, hidden=None, key=None, **kw):
        self.n += 1
        host, system = self.meta[sid]
        jid = str(uuid.UUID(int=self.n))
        seen = kw.pop("seen", self.clock.now - timedelta(days=age))
        row = dict(id=jid, source_id=sid, title=f"Officer {self.n}", org_name="Org",
                   apply_url=fakes.url(host, system, key or f"k{self.n}"),
                   canonical_hash=f"c{self.n}", status="active", last_seen_at=seen,
                   created_at=seen - timedelta(days=5))
        if hidden is not None:
            row.update(deleted_at=self.clock.now - timedelta(days=hidden), deleted_by="system",
                       deletion_reason=MARKER)
        row.update(kw)
        cols = ", ".join(row)
        marks = ", ".join(["%s"] * len(row))
        self.q(f"INSERT INTO jobs ({cols}) VALUES ({marks})", list(row.values()))
        return jid

    def crawl(self, sid, hours=3, status="ok", message="Found 5 jobs", seen=5, **kw):
        row = dict(source_id=sid, ran_at=kw.pop("at", self.clock.now - timedelta(hours=hours)),
                   status=status, message=message, found=seen, valid_count=seen, observed=0)
        row.update(kw)
        cols = ", ".join(row)
        marks = ", ".join(["%s"] * len(row))
        self.q(f"INSERT INTO crawl_logs ({cols}) VALUES ({marks})", list(row.values()))

    def background(self):
        """Four healthy sources, each with one freshly seen job that can serve as a control."""
        for i, system in enumerate(("lever", "greenhouse", "ashby", "personio")):
            sid = self.source(f"ctl{i}.test", system)
            self.controls.add(self.job(sid, age=0))

    def refresh(self):
        for sid in self.healthy:
            self.crawl(sid)
        self.q("UPDATE jobs SET last_seen_at = %s WHERE id = ANY(%s::uuid[])",
               (self.clock.now - timedelta(hours=3), list(self.controls)))

    def _sleep(self, seconds):
        self.sleeps.append(seconds)
        if self.on_sleep:
            self.on_sleep()

    def run(self, mode="live", refresh=True, **kw):
        if refresh:
            self.refresh()
        args = dict(mode=mode, clock=self.clock, checker=self.checker,
                    may_continue=lambda: self.going, sleep=self._sleep,
                    mail_deadline=self.clock.now + timedelta(hours=1))
        args.update(kw)
        return mod("run").run_day(self.connect, **args)

    def next_day(self, days=1):
        self.clock.now = self.clock.now.replace(hour=0, minute=1) + timedelta(days=days)
        self.checker.calls.clear()
        self.checker.targets.clear()

    # -- reading
    def row(self, jid):
        return self.q("SELECT to_jsonb(j) FROM jobs j WHERE id = %s", (jid,))[0][0]

    def state(self, jid):
        r = self.row(jid)
        if r["status"] == "expired":
            return "expired"
        return "hidden" if r["deleted_at"] else "visible"

    def day(self, day=None):
        rows = self.q("SELECT to_jsonb(d) FROM job_check_days d WHERE day = %s",
                      (day or self.clock.now.date(),))
        return rows[0][0] if rows else None

    def counts(self):
        return self.day()["counts"]

    def checked(self):
        return [c for c in self.checker.calls if c not in self.controls]

    def snapshot(self):
        return self.q("SELECT to_jsonb(j)::text FROM jobs j ORDER BY id")


# DELETE is much quicker here than the TRUNCATE ... CASCADE of the shared `db` fixture.
CLEAR = ("DELETE FROM catalogue_signals; DELETE FROM jobs; DELETE FROM crawl_logs;"
         " DELETE FROM crawl_locks; DELETE FROM sources; DELETE FROM job_check_days;"
         " DELETE FROM crawl_health_mail")


@pytest.fixture
def w(migrated, monkeypatch):
    fakes.install(monkeypatch)
    monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    world = World(migrated)
    world.q(CLEAR)
    mod("mode").set_schema_ready_for_tests(None)
    world.background()
    yield world
    for conn in world.conns:
        if not conn.closed:
            conn.close()
    world.q(CLEAR)


def ts(text):
    return datetime.fromisoformat(text)


# --- migration ------------------------------------------------------------------------------


def test_migration_applies_twice_and_rolls_back(w):
    migrate(forward())
    migrate(ROLLBACK)
    assert not has_schema()
    conn = w.connect()
    cur = conn.cursor()
    m = mod("mode")
    m.set_schema_ready_for_tests(None)
    assert m.schema_ready(cur) is False
    conn.rollback()
    migrate(forward())
    assert m.schema_ready(cur) is True
    conn.rollback()
    with pytest.raises(psycopg2.errors.CheckViolation):
        w.q("INSERT INTO job_check_days (day, mode) VALUES ('2027-01-01', 'hold')")
    assert w.q("SELECT has_table_privilege('aidjobs_readonly', 'job_check_days', 'SELECT'),"
               " has_table_privilege('aidjobs_readonly', 'job_check_days', 'UPDATE')") == [
        (True, False)]


# --- lifecycle ------------------------------------------------------------------------------


def test_lifecycle_days(w):
    sid = w.source()
    j6, j7, j13, j14 = (w.job(sid, age=a) for a in (6, 7, 13, 14))
    j29 = w.job(sid, age=29, hidden=10)
    j30 = w.job(sid, age=30, hidden=10)
    old = w.job(sid, age=40)
    out = w.run()
    assert out["state"] == "applied"
    assert j6 not in w.checked() and j7 in w.checked()
    assert [w.state(j) for j in (j6, j7, j13, j14, j29, j30, old)] == [
        "visible", "visible", "visible", "hidden", "hidden", "expired", "hidden"]
    r = w.row(j14)
    assert (r["deleted_by"], r["deletion_reason"]) == ("system", MARKER)
    r = w.row(j30)
    assert r["expired_at"] and not (r["deleted_at"] or r["deleted_by"] or r["deletion_reason"])
    assert w.row(j7)["link_status"] == "inconclusive"
    c = w.counts()
    assert (c["due"], c["checked"], c["cant_tell"], c["hidden"], c["removed"]) == (6, 6, 6, 2, 1)
    assert c["still_hidden"] == 3 and c["controls_fetched"] == 3 and c["controls_open"] == 3
    assert c["cap"] == 200 and c["source_cap"] == 50 and c["brake_day"] == 40
    assert c["brake_week"] == 80 and c["open_jobs"] == 9
    per = w.day()["per_source"][sid]
    assert per["system"] == "workable" and per["hidden"] == 2 and per["due"] == 6
    assert {a["action"] for a in w.day()["applied"]} == {"hide", "expire"}
    assert set(w.day()["pending"][0]) >= {"id", "source_id", "verdict", "outcome", "reason",
                                          "url", "at", "fetched", "was_hidden"}
    w.next_day()
    w.run()
    assert w.state(old) == "expired"  # hidden first, expired the next day
    assert j14 not in w.checked() and j7 in w.checked()


def test_each_verdict(w):
    sid = w.source()
    keep, back, gone, gone_hidden = (w.job(sid), w.job(sid, 20, hidden=5), w.job(sid),
                                     w.job(sid, 20, hidden=5))
    w.checker.answers = {keep: "open", back: "open", gone: "closed", gone_hidden: "closed"}
    seen = w.row(keep)["last_seen_at"]
    out = w.run()
    r = w.row(keep)
    assert r["last_seen_at"] == seen and ts(r["last_confirmed_at"]) == START
    assert r["link_status"] == "ok" and ts(r["last_checked_at"]) == START
    assert w.state(back) == "visible" and w.row(back)["deletion_reason"] is None
    assert w.state(gone) == w.state(gone_hidden) == "expired"
    assert w.row(gone_hidden)["deleted_at"] is None
    assert out["restored_ids"] == [back] and set(out["expired_ids"]) == {gone, gone_hidden}
    c = w.counts()
    assert (c["kept"], c["restored"], c["removed"]) == (1, 1, 2)
    w.next_day(6)
    w.run()
    assert keep not in w.checked()
    w.next_day()
    w.run()
    assert keep in w.checked()


def test_hidden_weekly_and_day_thirty(w):
    sid = w.source()
    jid = w.job(sid, age=20)  # hidden on day 20, weekly on 27, then 30
    w.run()
    days = []
    for _ in range(10):
        w.next_day()
        w.run()
        if jid in w.checked():
            days.append((w.clock.now - START).days)
    assert days == [7, 10] and w.state(jid) == "expired"


def test_return_on_sight_and_passed_deadline(w):
    sid = w.source()
    gone = w.job(sid)
    late = w.job(sid, 20, deadline=START.date() - timedelta(days=1))
    late_hidden = w.job(sid, 20, hidden=5, deadline=START.date() - timedelta(days=1))
    w.checker.answers = {gone: "closed"}
    w.run()
    assert w.checked() == [gone]
    assert w.state(late) == "visible" and w.state(late_hidden) == "hidden"
    conn = w.connect()
    assert expiry.return_on_sight(conn.cursor(), gone, None)
    conn.commit()
    assert w.state(gone) == "visible"


def test_admin_and_deleted_source_rows_are_untouched(w):
    sid = w.source()
    dead = w.source(status="deleted", healthy=False)
    w.job(sid, 40, hidden=5, deleted_by="admin", deletion_reason="spam")
    w.job(sid, 40, hidden=5, deletion_reason="Source deleted")
    w.job(dead, 40)
    w.job(dead, 40, hidden=5)
    w.checker.default = "closed"
    w.refresh()
    before = w.snapshot()
    w.run(refresh=False)
    assert w.checked() == [] and w.snapshot() == before


@pytest.mark.parametrize("change", [
    "UPDATE jobs SET deleted_at = now(), deleted_by = 'admin', deletion_reason = 'x'"
    " WHERE id = %(j)s",
    "UPDATE sources SET status = 'deleted' WHERE id = %(s)s",
    "UPDATE jobs SET apply_url = apply_url || 'x' WHERE id = %(j)s",
    "UPDATE jobs SET last_seen_at = %(now)s WHERE id = %(j)s",
    "UPDATE jobs SET status = 'expired', expired_at = now() WHERE id = %(j)s",
    "UPDATE jobs SET deadline = '2027-01-01' WHERE id = %(j)s",
    "UPDATE jobs SET deleted_at = now(), deleted_by = 'system',"
    " deletion_reason = 'D-7 unread source' WHERE id = %(j)s",
])
def test_a_change_during_the_run_is_respected(w, change):
    sid = w.source()
    jid = w.job(sid, 20)
    after = []

    def hook(target):
        if target.job_id == jid:
            w.q(change, {"j": jid, "s": sid, "now": START})
            after.append(w.row(jid))

    w.checker.hook = hook
    w.checker.default = "closed"
    out = w.run()
    assert w.row(jid) == after[0] and not out.get("expired_ids")
    assert w.counts()["waiting"] == 1 and w.counts()["removed"] == 0


def test_no_transaction_is_open_during_a_fetch_and_one_check_at_a_time(w):
    sid = w.source()
    for _ in range(3):
        w.job(sid, 20)
    idle = psycopg2.extensions.TRANSACTION_STATUS_IDLE
    seen = []
    w.checker.hook = lambda t: seen.extend(
        c.info.transaction_status for c in w.conns if not c.closed)
    w.run()
    assert seen and set(seen) == {idle} and w.checker.most == 1


def test_un_and_superseded_need_no_fetch(w):
    un = w.source(system="un")
    a = w.job(un, 15)
    lever = w.source(system="lever")
    old = w.job(lever, 9, key="same")
    w.job(lever, 1, key="same", apply_url=fakes.url("other.test", "lever", "same"))
    w.run()
    assert w.checked() == []
    assert w.state(a) == "hidden" and w.state(old) == "expired"
    c = w.counts()
    assert (c["cant_tell_no_fetch"], c["superseded"], c["checked"]) == (1, 1, 0)
    assert w.day()["checks_used"] == 0


def test_source_read_recently_is_passed(w):
    fresh, stale = w.source(), w.source(healthy=False)
    w.crawl(stale, hours=24 * 6)
    a, b = w.job(fresh), w.job(stale)
    w.run()
    flags = {t.job_id: t.source_read_recently for t in w.checker.targets}
    assert flags == {a: True, b: False}


# --- caps, time, brakes ---------------------------------------------------------------------


def _limits(monkeypatch, cap=200, source_cap=50, day=40, week=80):
    r = mod("rules")
    monkeypatch.setattr(r, "limits_for", lambda n: r.Limits(n, cap, source_cap, day, week))


def test_cap_skips_keep_their_state(w, monkeypatch):
    _limits(monkeypatch, cap=3, source_cap=2)
    a, b = w.source(), w.source()
    ids = [w.job(a, 20) for _ in range(3)] + [w.job(b, 20) for _ in range(3)]
    w.run()
    c = w.counts()
    assert c["checked"] == 3 and c["waiting"] == 3 and "cap" in c["alerts"]
    assert w.day()["checks_used"] == 3
    for jid in set(ids) - set(w.checked()):
        assert w.state(jid) == "visible" and w.row(jid)["last_checked_at"] is None


def test_own_limits_are_skips(w):
    sid = w.source()
    jid = w.job(sid, 20)
    w.checker.default = "own_limit"
    w.run()
    assert w.state(jid) == "visible" and w.counts()["waiting"] == 1
    assert w.day()["checks_used"] == 0


def test_time_limit_stops_fetching_and_applies_the_rest(w):
    sid = w.source()
    ids = [w.job(sid, 20) for _ in range(3)]

    def hook(t):
        if t.job_id in ids:
            w.clock.advance(minutes=46)

    w.checker.hook = hook
    w.run(mail_deadline=START + timedelta(hours=2))
    c = w.counts()
    assert len(w.checked()) == 1 and c["hidden"] == 1 and c["waiting"] == 2
    assert "time_limit" in c["alerts"]


def test_fetching_ends_five_minutes_before_the_mail(w):
    sid = w.source()
    ids = [w.job(sid, 20) for _ in range(3)]
    w.checker.hook = lambda t: w.clock.advance(minutes=16) if t.job_id in ids else None
    w.run(mail_deadline=START + timedelta(minutes=20))
    assert len(w.checked()) == 1 and w.counts()["hidden"] == 1


def test_a_run_first_started_after_the_mail_is_skipped(w):
    w.job(w.source(), 20)
    w.q("INSERT INTO crawl_health_mail (attempted_on, delivery) VALUES (%s, 'sent')",
        (START.date(),))
    out = w.run()
    assert out["state"] == "skipped" and w.checker.calls == []
    assert w.counts()["skip_reason"] == "late" and w.counts()["alerts"] == ["late"]
    w.next_day()
    assert w.run(mail_gone=True, mail_deadline=None)["state"] == "skipped"
    w.next_day()
    assert w.run()["state"] == "applied"


def test_daily_brake(w, monkeypatch):
    _limits(monkeypatch, day=2)
    sid = w.source()
    ids = [w.job(sid, 20) for _ in range(3)]
    hid = w.job(sid, 35, hidden=10)
    keep = w.job(sid)
    w.checker.answers = {keep: "open"}
    out = w.run()
    assert out["state"] == "braked" and w.day()["state"] == "braked"
    c = w.counts()
    assert c["alerts"] == ["brake_day"] and c["removals_proposed"] == 4
    assert c["removals_discarded"] == 4 and c["hidden"] == 0 and c["kept"] == 1
    assert all(w.state(i) == "visible" for i in ids) and w.row(keep)["last_confirmed_at"]
    w.next_day()
    w.run()
    assert hid in w.checked()  # the next day re-evaluates


def _past(w, days_ago, removed, allowance=0, mode="live"):
    w.q("INSERT INTO job_check_days (day, mode, state, counts) VALUES (%s, %s, 'applied', %s)",
        (START.date() - timedelta(days=days_ago), mode,
         json.dumps({"removed": removed, "hidden": 0, "allowance_removals": allowance})))


def test_weekly_brake_ignores_allowance_and_older_removals(w, monkeypatch):
    _limits(monkeypatch, week=5)
    _past(w, 7, 50)
    _past(w, 3, 30, allowance=30)
    _past(w, 2, 50, mode="report")
    _past(w, 6, 4)
    sid = w.source()
    w.job(sid, 20)
    w.job(sid, 20)
    assert w.run()["state"] == "braked"
    assert w.counts()["alerts"] == ["brake_week"] and w.counts()["week_removals"] == 6


def test_allowance_releases_the_brake(w, monkeypatch):
    _limits(monkeypatch, day=1, week=1)
    sid = w.source()
    for _ in range(20):
        w.job(sid, 0)
    ids = [w.job(sid, 20) for _ in range(3)]
    allowance = mod("rules").Allowance(START.date(), START.date(), 5)
    assert w.run(allowances=(allowance,))["state"] == "applied"
    assert all(w.state(i) == "hidden" for i in ids)
    assert w.counts()["allowance_removals"] == 3
    w.next_day()
    w.job(sid, 20)
    assert w.run()["state"] == "applied" and w.counts()["week_removals"] == 1


# --- resume ---------------------------------------------------------------------------------


def _interrupt_after(w, n):
    def hook(t):
        if len(w.checked()) >= n:
            w.going = False
    w.checker.hook = hook


def test_resume_reuses_stored_verdicts(w):
    sid = w.source()
    ids = [w.job(sid, 20) for _ in range(3)]
    _interrupt_after(w, 1)
    out = w.run()
    assert out["left"] and out["progress"] == 1
    assert w.day()["state"] == "running" and len(w.day()["pending"]) == 1
    assert all(w.state(i) == "visible" for i in ids)
    first = w.checked()[0]
    w.going, w.checker.hook = True, None
    w.checker.calls.clear()
    w.clock.advance(minutes=5)
    assert w.run(refresh=False)["state"] == "applied"
    assert first not in w.checked() and len(w.checked()) == 2
    assert w.counts()["hidden"] == 3 and w.day()["checks_used"] == 3
    again = w.run(refresh=False)
    assert not again.get("hidden_ids") and len(w.checked()) == 2


def test_the_time_limit_counts_from_the_stored_start(w):
    sid = w.source()
    for _ in range(3):
        w.job(sid, 20)
    _interrupt_after(w, 1)
    w.run()
    w.going, w.checker.hook = True, None
    w.clock.advance(minutes=50)
    assert w.run(refresh=False)["state"] == "applied"
    assert len(w.checked()) == 1 and w.counts()["hidden"] == 1


def test_stored_verdicts_apply_after_the_mail(w):
    sid = w.source()
    for _ in range(3):
        w.job(sid, 20)
    _interrupt_after(w, 1)
    w.run()
    w.going, w.checker.hook = True, None
    w.q("INSERT INTO crawl_health_mail (attempted_on, delivery) VALUES (%s, 'sent')",
        (START.date(),))
    assert w.run(refresh=False)["state"] == "applied"
    assert len(w.checked()) == 1 and w.counts()["hidden"] == 1
    assert w.counts()["controls_fetched"] == 3


def test_a_previous_days_verdicts_are_never_applied(w):
    sid = w.source()
    ids = [w.job(sid, 20) for _ in range(2)]
    w.checker.default = "closed"
    _interrupt_after(w, 1)
    w.run()
    w.going, w.checker.hook = True, None
    w.checker.default = "open"
    w.next_day()
    w.run()
    assert sorted(w.checked()) == sorted(ids)
    assert all(w.state(i) == "visible" for i in ids)


def test_a_run_crossing_midnight_writes_nothing(w):
    sid = w.source()
    jid = w.job(sid, 20)
    w.clock.now = START.replace(hour=23, minute=50)
    w.checker.hook = lambda t: w.clock.advance(minutes=11)
    w.run()
    assert w.state(jid) == "visible"


def test_a_day_taken_over_by_another_runner_is_applied_once(w):
    sid = w.source()
    ids = [w.job(sid, 20) for _ in range(2)]
    inner = []

    def hook(t):
        if not inner:
            inner.append(None)
            inner[0] = w.run(refresh=False)

    w.checker.hook = hook
    outer = w.run()
    assert inner[0]["state"] == "applied" and sorted(inner[0]["hidden_ids"]) == sorted(ids)
    assert not outer.get("hidden_ids")
    assert len(w.day()["applied"]) == 2


# --- locks ----------------------------------------------------------------------------------


def _hold(jid):
    conn = psycopg2.connect(ADMIN_URL)
    conn.cursor().execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (jid,))
    return conn


def test_a_locked_row_is_retried_once_then_waits(w):
    sid = w.source()
    a, b = w.job(sid, 20), w.job(sid, 20)
    conn = _hold(a)
    try:
        w.run()
    finally:
        conn.close()
    assert len(w.sleeps) == 1
    assert w.state(a) == "visible" and w.state(b) == "hidden"
    assert w.counts()["waiting"] == 1


def test_a_row_freed_before_the_retry_is_written(w):
    a = w.job(w.source(), 20)
    conn = _hold(a)
    w.on_sleep = conn.close
    w.run()
    assert w.state(a) == "hidden" and w.counts()["waiting"] == 0


# --- outage ---------------------------------------------------------------------------------


def _gate(w):
    conn = w.connect()
    conn.set_session(readonly=True)
    try:
        return mod("select").outage_gate(conn.cursor(), w.clock.now)
    finally:
        conn.close()


def test_gate_passes_and_each_condition_fails(w):
    w.refresh()
    assert _gate(w)["reasons"] == []
    w.q("UPDATE sources SET next_run_at = %s WHERE id = %s",
        (START - timedelta(hours=7), w.healthy[0]))
    assert _gate(w)["reasons"] == ["overdue"]
    w.q("UPDATE sources SET next_run_at = %s", (START + timedelta(days=1),))
    for _ in range(4):
        w.crawl(w.healthy[0], status="failed", seen=0, message="HTTP 500")
    assert _gate(w)["reasons"] == ["failure_rate"]
    w.q("DELETE FROM crawl_logs")
    w.crawl(w.healthy[0], run_kind="blank_desc_enrich")
    w.crawl(w.healthy[0], status="interrupted", seen=0)
    assert set(_gate(w)["reasons"]) == {"read_share", "crawl_volume"}


def test_gate_counts_recently_auto_paused_sources(w):
    w.refresh()
    for i in range(2):
        sid = w.source(status="paused", healthy=False)
        w.job(sid, 20, hidden=5)
        w.q("UPDATE sources SET consecutive_failures = 5, last_crawled_at = %s,"
            " last_crawl_message = 'x (auto-paused after 5 failures)' WHERE id = %s",
            (START - timedelta(days=3), sid))
    gate = _gate(w)
    assert gate["reasons"] == ["read_share"] and gate["numbers"]["sources_with_jobs"] == 6
    w.q("UPDATE sources SET last_crawled_at = %s WHERE status = 'paused'",
        (START - timedelta(days=15),))
    assert _gate(w)["reasons"] == []
    w.q("UPDATE sources SET last_crawled_at = %s, consecutive_failures = 0,"
        " last_crawl_message = 'Found 3 jobs' WHERE status = 'paused'", (START,))
    assert _gate(w)["numbers"]["sources_with_jobs"] == 4


def test_an_outage_skips_the_day(w):
    jid = w.job(w.source(), 20)
    assert w.run(refresh=False)["state"] == "skipped"
    c = w.counts()
    assert c["skip_reason"] == "outage" and c["alerts"] == ["outage"]
    assert "crawl_volume" in c["outage_reasons"] and c["gate"]["active_sources"] == 5
    assert w.checker.calls == [] and w.state(jid) == "visible"


@pytest.mark.parametrize("kind", ["network", "network_unfetched"])
def test_network_failures_across_systems_discard_removals(w, kind):
    ids = [w.job(w.source(system=s), 20) for s in ("lever", "workable", "ashby")]
    w.checker.default = kind
    w.run()
    assert all(w.state(i) == "visible" for i in ids)
    c = w.counts()
    assert c["alerts"] == ["network"] and c["network_failures"] == 3
    assert c["removals_discarded"] == 3


def test_one_vendors_outage_does_not_block(w):
    sid = w.source(system="icims")
    ids = [w.job(sid, 31, hidden=20) for _ in range(3)]
    w.checker.default = "network"
    w.run()
    assert all(w.state(i) == "expired" for i in ids)


def test_controls_protect_small_days(w):
    jid = w.job(w.source(), 20)
    w.control_answer = "unknown"
    w.run()
    assert w.state(jid) == "visible"
    c = w.counts()
    assert c["alerts"] == ["controls"] and c["controls_fetched"] == 3 and c["controls_open"] == 0


def test_controls_avoid_fixed_limit_and_unvalidated_hosts(w):
    w.q("DELETE FROM jobs")
    w.controls.clear()
    for i, s in enumerate(("sites", "workday", "other", "lever")):
        w.job(w.source(f"x{i}.test", s), 0)
    w.job(w.source("x3.test", "lever"), 0)
    jid = w.job(w.source(), 20)
    w.checker.answers = {jid: "unknown"}
    w.checker.default = "open"
    w.run()
    assert w.counts()["controls_fetched"] == 1 and w.state(jid) == "visible"


def test_no_controls_without_removals(w):
    w.job(w.source(), 8)
    w.run()
    assert len(w.checker.calls) == 1


def test_the_guard_spares_jobs_without_a_recent_attempt(w):
    for _ in range(3):
        w.job(w.source(), 3)
    stale = w.source(healthy=False)
    w.crawl(stale, hours=24 * 5)
    w.crawl(stale, status="interrupted", seen=0)
    w.crawl(stale, run_kind="blank_desc_enrich")
    spared = w.job(stale, 20)
    closed = w.job(stale, 20)
    paused = w.source(status="paused", healthy=False)
    w.crawl(paused, hours=24 * 8, status="failed", seen=0, message="HTTP 500")
    gone = w.job(paused, 35, hidden=20)
    retried = w.source(healthy=False)
    w.crawl(retried, hours=24 * 8, status="failed", seen=0, message="HTTP 500")
    w.q("UPDATE sources SET consecutive_failures = 4, last_crawl_message = %s WHERE id = %s",
        (orchestrator.WEEKLY_PAUSED_RETRY_MESSAGE, retried))
    gone2 = w.job(retried, 35, hidden=20)
    w.checker.answers = {closed: "closed"}
    w.run()
    assert w.state(spared) == "visible" and w.state(closed) == "expired"
    assert w.state(gone) == w.state(gone2) == "expired"
    assert w.counts()["guarded"] == 1 and "guarded" in w.counts()["alerts"]


# --- refusing and limited hosts -------------------------------------------------------------


def test_refusal_streak(w):
    sid = w.source()
    ids = [w.job(sid, 20) for _ in range(4)]
    w.checker.default = "refused"
    w.run()
    assert len(w.checked()) == 1 and w.counts()["hidden"] == 1 and w.counts()["waiting"] == 3
    w.next_day()
    w.run()
    assert len(w.checked()) == 1 and w.counts()["waiting"] == 2
    w.next_day(2)  # a day without a run neither adds nor ends
    w.run()
    assert len(w.checked()) == 1 and w.counts()["cant_tell_no_fetch"] == 1
    assert all(w.state(i) == "hidden" for i in ids)


def test_a_successful_probe_continues_and_a_clean_day_ends_the_streak(w):
    sid = w.source(host="r.test")
    for _ in range(3):
        w.job(sid, 8)
    w.checker.default = "refused"
    w.run()
    w.next_day()
    w.run()
    w.next_day()
    w.checker.default = "unknown"
    w.run()
    assert len(w.checked()) == 3
    assert w.day()["hosts"]["r.test"]["streak"] == 0


def test_a_refused_listing_crawl(w):
    sid = w.source(healthy=False)
    w.crawl(sid, hours=30)
    w.crawl(sid, status="failed", seen=0, message="Refused: HTTP 429")
    jid = w.job(sid, 20)
    warn = w.source(healthy=False)
    w.crawl(warn, status="warn", message="Found 5 jobs; stopped: refused: HTTP 202")
    other = w.job(warn, 8)
    for _ in range(2):
        w.run()
        assert w.checked() == [other] and w.state(jid) == "visible"
        w.next_day()
    w.run()
    assert w.checked() == [other] and w.state(jid) == "hidden"
    assert w.counts()["cant_tell_no_fetch"] == 1


def test_a_later_read_ends_a_listing_streak(w):
    sid = w.source(host="l.test", healthy=False)
    w.crawl(sid, status="failed", seen=0, message="Refused: HTTP 429")
    w.job(sid, 8)
    w.run()
    w.next_day()
    w.crawl(sid)
    w.run()
    assert len(w.checked()) == 1
    w.next_day()
    w.crawl(sid, status="failed", seen=0, message="Refused: HTTP 429")
    w.run()
    w.next_day()
    w.run()
    assert w.counts()["cant_tell_no_fetch"] == 0 and w.counts()["waiting"] == 1


def test_an_error_concerns_one_job(w):
    sid = w.source()
    a, b = w.job(sid, 20), w.job(sid, 20)
    w.checker.default = "error"
    w.run()
    assert w.state(a) == w.state(b) == "hidden" and w.counts()["cant_tell"] == 2


def test_fixed_host_limit(w):
    sid = w.source(system="workday")
    ids = [w.job(sid, 20) for _ in range(12)]
    w.run()
    assert len(w.checked()) == 10 and w.counts()["waiting"] == 2
    assert "cap" not in w.counts()["alerts"]
    w.next_day()
    w.run()
    assert len(w.checked()) == 2 and all(w.state(i) == "hidden" for i in ids)


def test_held_back_jobs_count_as_cant_tell_from_the_third_day(w, monkeypatch):
    monkeypatch.setitem(fakes.FIXED, "workday", 1)
    sid = w.source(system="workday")
    held = w.job(sid, 20)
    # Keep the single slot taken each day by a fresh, previously confirmed job.
    for n in range(3):
        w.job(sid, 30, last_confirmed_at=w.clock.now - timedelta(days=8),
              last_checked_at=w.clock.now - timedelta(days=8))
        w.checker.fallback = lambda t: "open"
        w.run()
        assert held not in w.checked()
        assert w.state(held) == ("hidden" if n == 2 else "visible")
        w.next_day()


def test_the_daily_cap_comes_before_the_host_limit(w, monkeypatch):
    monkeypatch.setitem(fakes.FIXED, "workday", 1)
    _limits(monkeypatch, cap=1)
    sid = w.source(host="wd.test", system="workday")
    w.job(sid, 8)
    w.job(sid, 8)
    w.run()
    assert not w.day()["hosts"]["wd.test"].get("held_back")


# --- Sites lock -----------------------------------------------------------------------------


def test_sites_checks_hold_the_lock(w):
    sid = w.source("sites.test", "sites")
    ids = [w.job(sid, 8) for _ in range(2)]
    seen = []
    w.checker.hook = lambda t: seen.append(
        w.q("SELECT count(*) FROM crawl_locks WHERE source_id = %s", (sid,))[0][0])
    w.run()
    assert seen == [1, 1] and sorted(w.checked()) == sorted(ids)
    assert w.q("SELECT count(*) FROM crawl_locks")[0][0] == 0
    assert w.q("SELECT count(*) FROM crawl_logs WHERE source_id = %s", (sid,))[0][0] == 1
    lock = w.day()["hosts"]["sites.test"]["locks"][sid]
    assert lock["outcome"] == "done" and ts(lock["checked_at"]) == START


@pytest.mark.parametrize("block", ["quiet", "locked"])
def test_a_blocked_sites_day_counts_as_held_back(w, block):
    sid = w.source("sites.test", "sites", healthy=False)
    w.crawl(sid, hours=0.5 if block == "quiet" else 5)
    if block == "locked":
        w.q("INSERT INTO crawl_locks (source_id, locked_at) VALUES (%s, now())", (sid,))
    jid = w.job(sid, 8)
    w.run()
    assert w.checked() == [] and w.counts()["waiting"] == 1
    host = w.day()["hosts"]["sites.test"]
    assert host["locks"][sid]["outcome"] == block and host["held_back"][jid]["days"] == 1
    assert w.q("SELECT count(*) FROM crawl_locks")[0][0] == (1 if block == "locked" else 0)


def _orch():
    return orchestrator.CrawlerOrchestrator(TEST_URL)


def _sites_history(w, sid, checked_hours, refused_hours=None):
    now = datetime.now(UTC)
    lock = {"checked_at": (now - timedelta(hours=checked_hours)).isoformat(), "outcome": "done"}
    if refused_hours is not None:
        lock["refused_at"] = (now - timedelta(hours=refused_hours)).isoformat()
    w.q("INSERT INTO job_check_days (day, mode, state, hosts) VALUES (%s, 'report', 'applied',"
        " %s)", (now.date(), json.dumps({"jobs.unicef.org": {"locks": {sid: lock}}})))


def _unicef(w):
    sid = w.source("jobs.unicef.org", "sites", healthy=False)
    w.q("UPDATE sources SET careers_url = 'https://jobs.unicef.org/jobs/search' WHERE id = %s",
        (sid,))
    return sid


def test_enrich_waits_after_checks(w, monkeypatch):
    monkeypatch.setattr(mod("mode"), "MODE", "report")
    sid = _unicef(w)
    _sites_history(w, sid, 0.5)
    orch = _orch()
    assert orch._acquire_enrich(sid) == (None, False, "quiet")
    w.q("DELETE FROM job_check_days")
    _sites_history(w, sid, 5, refused_hours=5)
    assert orch._enrich_autopilot_refuse_wait(sid) is True
    assert orch._acquire_enrich(sid)[1] is True


def test_autopilot_stands_down_before_checks(w, monkeypatch):
    monkeypatch.setattr(mod("mode"), "MODE", "live")
    sid = _unicef(w)
    lock = mod("lock")
    conn = w.connect()
    cur = conn.cursor()

    def waits(now):
        try:
            return lock.autopilot_waits(cur, sid, now)
        finally:
            conn.rollback()

    evening = START.replace(hour=23, minute=10)
    tomorrow = START + timedelta(days=1)
    assert not waits(evening)  # nothing due
    w.job(sid, 6)  # due tomorrow
    assert waits(evening)
    assert not waits(START.replace(hour=22))
    assert waits(tomorrow)
    w.q("INSERT INTO job_check_days (day, mode, state) VALUES (%s, 'live', 'running')",
        (tomorrow.date(),))
    assert waits(tomorrow)
    w.q("UPDATE job_check_days SET hosts = %s",
        (json.dumps({"jobs.unicef.org": {"locks": {sid: {"outcome": "done"}}}}),))
    assert not waits(tomorrow)
    w.q("UPDATE job_check_days SET hosts = '{}', state = 'applied'")
    assert not waits(tomorrow)


# --- report mode ----------------------------------------------------------------------------


def test_report_writes_no_job_and_remembers(w):
    sid = w.source()
    gone, hid, keep = w.job(sid, 8), w.job(sid, 20), w.job(sid, 8)
    w.checker.answers = {gone: "closed", keep: "open"}
    w.refresh()
    before = w.snapshot()
    out = w.run("report", refresh=False)
    assert w.snapshot() == before
    assert not (out.get("expired_ids") or out.get("hidden_ids") or out.get("restored_ids"))
    d = w.day()
    assert d["mode"] == "report" and d["applied"] == []
    assert (d["counts"]["removed"], d["counts"]["hidden"], d["counts"]["kept"]) == (1, 1, 1)
    assert d["counts"]["still_hidden"] == 1 and d["simulation"]["report_day"] == 1
    w.next_day()
    w.run("report")
    assert not {gone, hid, keep} & set(w.checked())
    assert w.day()["simulation"]["report_day"] == 2
    # A real sighting brings a simulated removal back.
    w.q("UPDATE jobs SET last_seen_at = %s WHERE id = %s", (w.clock.now, gone))
    w.next_day(7)
    w.run("report")
    assert gone in w.checked()


def test_live_starts_fresh_after_report(w):
    sid = w.source(host="r.test")
    a, b = w.job(sid, 20), w.job(sid, 20)
    w.checker.default = "refused"
    w.run("report")
    w.next_day()
    w.run("report")
    w.next_day()
    w.run("live")
    assert w.checked() == [a] and w.counts()["cant_tell_no_fetch"] == 0
    assert w.state(b) == "visible" and w.day()["simulation"] == {}


def test_a_report_failure_is_recorded_and_not_retried(w, monkeypatch):
    w.job(w.source(), 20)

    def boom(*a, **k):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(mod("select"), "load_jobs", boom)
    out = w.run("report")
    assert not out.get("left") and not out.get("error")
    d = w.day()
    assert d["state"] == "skipped" and d["counts"]["skip_reason"] == "error"
    assert "secret detail" not in json.dumps(d)


def test_a_live_failure_is_retried_a_few_times(w, monkeypatch):
    w.job(w.source(), 20)

    def boom(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(mod("select"), "load_jobs", boom)
    out = w.run()
    assert out["left"] and out["error"] and w.day()["state"] == "running"
    for _ in range(10):
        if not out.get("left"):
            break
        out = w.run(refresh=False)
    assert not out.get("left") and w.day()["state"] == "skipped"
    assert w.counts()["alerts"] == ["error"]


def _closed(w, sid, days=3, **kw):
    at = w.clock.now - timedelta(days=days)
    w.crawl(sid, at=at - timedelta(minutes=2), counted=True, expired=1)
    kw.setdefault("expired_at", at)
    return w.job(sid, age=days + 3, status="expired", **kw)


def test_validation_selection(w):
    sid = w.source()
    good = _closed(w, sid)
    _closed(w, sid, days=25)
    _closed(w, sid, deadline=(START - timedelta(days=10)).date())
    _closed(w, sid, seen=START - timedelta(days=1))
    w.job(sid, 9, status="expired", expired_at=START - timedelta(days=5))  # no counting crawl
    live = w.job(sid, 0, title="Same Title", key="dup")
    _closed(w, sid, title="same title ")
    _closed(w, sid, key="dup")
    trial = _closed(w, sid)
    fixed = w.source(system="workday")
    _closed(w, fixed)
    w.job(fixed, 0)
    rep = mod("report")
    w.refresh()
    conn = w.connect()
    picks = rep.validation_candidates(conn.cursor(), START, exclude={trial}, used=set())
    conn.rollback()
    by = {(p.expected, p.item.job.id) for p in picks}
    assert {i for e, i in by if e == "closed"} == {good}
    assert ("open", live) in by
    assert all(p.item.plan.fixed_limit is None for p in picks)


def test_validation_window_and_no_repeats(w, monkeypatch):
    rep = mod("report")
    monkeypatch.setattr(rep, "VALIDATION_PER_KIND", 2)
    assert w.run("report", refresh=False)["state"] == "skipped"
    w.next_day()
    w.run("report")
    first = w.day()["simulation"]
    assert first["report_day"] == 1
    v1 = first["validation"]
    assert len(v1) == 2 and set(v1[0]) >= {"id", "source_id", "system", "validated",
                                           "expected", "verdict", "outcome", "reason"}
    w.next_day()
    w.run("report")
    v2 = w.day()["simulation"]["validation"]
    assert not {v["id"] for v in v1} & {v["id"] for v in v2}
    for n in range(5):
        w.q("INSERT INTO job_check_days (day, mode, state) VALUES (%s, 'report', 'applied')",
            (START.date() - timedelta(days=n + 1),))
    w.next_day()
    w.run("report")
    sim = w.day()["simulation"]
    assert sim["report_day"] == 8 and sim["validation"] == [] and w.checker.calls == []


def test_validation_includes_greenhouse_on_employer_domains(w, monkeypatch):
    rep = mod("report")
    monkeypatch.setattr(rep, "VALIDATION_PER_KIND", 5)
    gh = w.source("boards-api.greenhouse.io", "greenhouse")
    for _ in range(5):
        w.job(gh, 0)
    own = w.job(w.source("careers.employer.test", "greenhouse"), 0)
    w.refresh()
    conn = w.connect()
    picks = rep.validation_candidates(conn.cursor(), START, exclude=set(), used=set())
    conn.rollback()
    assert own in {p.item.job.id for p in picks}


def test_projection(w):
    sid = w.source()
    gone = w.job(sid, 8)
    w.job(sid, 12)  # hidden from day 14: in two days
    w.job(sid, 25, hidden=10)  # expires in five days
    w.job(sid, 12, deadline=START.date() + timedelta(days=1))  # closes by deadline first
    w.checker.answers = {gone: "closed"}
    w.run("report")
    p = w.day()["simulation"]["projection"]
    assert [d["day"] for d in p["days"]] == ["2027-01-06", "2027-01-07", "2027-01-08"]
    assert [(d["removed"], d["hidden"]) for d in p["days"]] == [(1, 0), (1, 1), (1, 1)]
    assert p["days"][0]["per_source"] == {sid: {"removed": 1, "hidden": 0}}
    assert p["switch_on"]["day"] == "2027-01-13"
    assert (p["switch_on"]["removed"], p["switch_on"]["hidden"]) == (2, 1)
    assert p["switch_on"]["per_source"][sid] == {"removed": 2, "hidden": 1}


def test_old_rows_are_pruned(w):
    _past(w, 91, 0)
    _past(w, 89, 0)
    w.run()
    assert w.q("SELECT count(*) FROM job_check_days")[0][0] == 2


# --- read-only preview ----------------------------------------------------------------------


def test_preview_is_read_only_before_the_migration(w):
    sid = w.source()
    w.job(sid, 8)
    w.job(sid, 20, hidden=5)
    w.refresh()
    migrate(ROLLBACK)
    try:
        conn = w.connect()
        conn.set_session(readonly=True)
        cur = conn.cursor()
        sel = mod("select")
        due = sel.select_due(cur, START, has_column=False)
        assert len(due) == 2
        out = sel.preview(cur, START)
        assert out["due"] == 2 and out["due_hidden"] == 1 and out["gate"]["passed"] is True
        assert out["has_column"] is False
        conn.close()
    finally:
        migrate(forward())


# --- through the orchestrator ---------------------------------------------------------------


def _real_world(w, monkeypatch, mode):
    w.q("DELETE FROM jobs; DELETE FROM crawl_logs; DELETE FROM sources")
    w.healthy.clear()
    w.controls.clear()
    w.clock.now = datetime.now(UTC)
    w.background()
    w.refresh()
    monkeypatch.setattr(mod("mode"), "MODE", mode)
    monkeypatch.setattr(job_check, "check_job", w.checker)
    monkeypatch.setattr(orchestrator, "probe_apply_url", lambda url: "inconclusive")
    return _orch()


def test_orchestrator_live_run_signals(w, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    orch = _real_world(w, monkeypatch, "live")
    sid = w.source()
    gone, back = w.job(sid, 8), w.job(sid, 20, hidden=5)
    w.checker.answers = {gone: "closed", back: "open"}
    outcome = asyncio.run(orch.daily_pass_once())
    assert outcome["expired_ids"] == [gone] and outcome["updated_ids"] == [back]
    assert w.q("SELECT origin, expired_ids::text[], updated_ids::text[] FROM catalogue_signals"
               ) == [("daily_pass", [gone], [back])]


def test_orchestrator_report_run(w, monkeypatch):
    orch = _real_world(w, monkeypatch, "report")
    sid = w.source()
    w.crawl(sid)
    jid = w.job(sid, 8)
    w.checker.answers = {jid: "closed"}
    orch._daily_pass_once()
    assert w.state(jid) == "visible"
    assert w.q("SELECT mode, state FROM job_check_days") == [("report", "applied")]


# --- runbook --------------------------------------------------------------------------------


def runbook_sql():
    text = RUNBOOK.read_text(encoding="utf-8")
    blocks = re.findall(r"```sql\n(.*?)```", text, re.S)
    named = {}
    for block in blocks:
        name = re.match(r"-- name: (\w+)", block).group(1)
        named[name] = block
    return named


def test_runbook_queries_judge_the_report_week(w):
    sid = w.source()
    w.job(sid, 20)
    _closed(w, sid)
    w.run("report")
    queries = runbook_sql()
    expected = {"days", "complete_days", "known_open", "known_closed", "per_system",
                "refusals", "switch_on", "projection", "cant_tell_systems", "wrong_answers"}
    assert expected <= set(queries)
    conn = w.connect()
    conn.set_session(readonly=True)
    cur = conn.cursor()
    got = {}
    for name, sql in queries.items():
        if name.startswith("undo"):
            continue
        cur.execute(sql)
        cols = [d[0] for d in cur.description]
        got[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    assert got["complete_days"][0]["complete_days"] == 1
    assert got["complete_days"][0]["pass"] is False
    assert got["known_open"][0]["tested"] == 4 and got["known_open"][0]["called_closed"] == 0
    assert got["known_closed"][0]["tested"] == 1
    assert got["refusals"][0]["pass"] is True
    assert got["switch_on"][0]["hidden"] == 1
    text = RUNBOOK.read_text(encoding="utf-8")
    for alert in mod("rules").ALERTS:
        assert f"`{alert}`" in text
    assert "AIDJOBS_JOB_CHECK_HOLD" in text


def test_runbook_sees_a_refusal(w):
    jid = w.job(w.source(host="r.test"), 8)
    w.checker.answers = {jid: "refused"}
    w.run("report")
    with w.admin.cursor() as cur:
        cur.execute(runbook_sql()["refusals"])
        row = dict(zip([d[0] for d in cur.description], cur.fetchone()))
    assert row["refusing_hosts"] == 1 and row["pass"] is False


def _undo(name, day):
    sql = runbook_sql()[name]
    assert "'YYYY-MM-DD'" in sql
    return sql.replace("'YYYY-MM-DD'", f"'{day.isoformat()}'")


def test_runbook_undo(w):
    sid = w.source()
    keep, hide, gone = w.job(sid, 8), w.job(sid, 20), w.job(sid, 20, hidden=5)
    back, moved, late = w.job(sid, 20, hidden=5), w.job(sid, 20), w.job(sid, 20)
    w.checker.answers = {keep: "open", gone: "closed", back: "open"}
    w.refresh()
    cols = ("status", "expired_at", "deleted_at", "deleted_by", "deletion_reason",
            "last_confirmed_at", "last_checked_at", "link_status")
    ids = (keep, hide, gone, back)
    before = {i: {c: w.row(i)[c] for c in cols} for i in ids}
    w.run(refresh=False)
    w.q("UPDATE jobs SET last_seen_at = now() + interval '400 days' WHERE id = %s", (moved,))
    w.q("UPDATE jobs SET deadline = '2000-01-01' WHERE id = %s", (late,))
    assert len(w.q(_undo("undo_preview", START.date()))) == 4
    assert len(w.q(_undo("undo", START.date()))) == 4
    assert {i: {c: w.row(i)[c] for c in cols} for i in ids} == before
    assert w.state(moved) == w.state(late) == "hidden"
    (gone_ids, back_ids), = w.q(
        "SELECT expired_ids::text[], updated_ids::text[] FROM catalogue_signals")
    assert gone_ids == [back] and set(back_ids) == {hide, gone}
    assert w.q(_undo("undo", START.date())) == []
    assert w.q("SELECT count(*) FROM catalogue_signals")[0][0] == 1
