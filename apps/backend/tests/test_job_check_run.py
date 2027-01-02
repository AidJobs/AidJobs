"""The per-job confirmation run without a database: modes, rules, limits, brakes, ordering
and the orchestrator's wiring. The SQL runs in tests/test_job_check_run_db.py."""
import asyncio
import importlib
import threading
import time
import types
import uuid
from datetime import datetime, timedelta, timezone

import pytest

import orchestrator
from contracts import job_check
from orchestrator import CrawlerOrchestrator
from tests import job_check_fakes as fakes

UTC = timezone.utc
NOW = datetime(2027, 1, 20, 0, 1, tzinfo=UTC)
DAY = NOW.date()
URL = "postgresql://unused@127.0.0.1:5432/unused_test"


def mod(name):
    return importlib.import_module(f"contracts.job_check_{name}")


def ago(days, hour=12):
    d = DAY - timedelta(days=days)
    return datetime(d.year, d.month, d.day, hour, tzinfo=UTC)


def job(age=7, **kw):
    fields = dict(id=str(uuid.uuid4()), source_id="s1", title="Officer",
                  apply_url=fakes.url("a.test", "lever", "1"), careers_url="https://a.test/lever",
                  source_status="active", seen_at=ago(age))
    fields.update(kw)
    return mod("rules").Job(**fields)


# --- modes ----------------------------------------------------------------------------------


def test_the_constant_is_report_and_no_allowance_is_set():
    assert mod("mode").MODE == "report"
    assert tuple(mod("rules").ALLOWANCES) == ()


@pytest.mark.parametrize("mode, value, expected", [
    ("live", "1", "hold"), ("live", "true", "hold"), ("live", "typo", "hold"),
    ("report", "1", "off"), ("hold", "1", "hold"), ("off", "1", "off"),
    ("live", "", "live"), ("live", "0", "live"), ("report", "false", "report"),
])
def test_the_override_only_makes_the_rule_safer(monkeypatch, mode, value, expected):
    m = mod("mode")
    monkeypatch.setattr(m, "MODE", mode)
    monkeypatch.setenv(m.OVERRIDE_ENV, value)
    assert m.configured_mode() == expected
    assert m.rule_switched_on() is (expected in ("live", "hold"))


class _Cur:
    def __init__(self, answer=None, error=None, day=DAY):
        self.answer, self.error, self.day = answer, error, day
        self.sql = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.sql.append(sql)
        if self.error and "job_check_days" in sql:
            raise self.error

    def fetchone(self):
        if "CURRENT_DATE" in self.sql[-1]:
            return (self.day,)
        return (self.answer,)


def test_effective_mode(monkeypatch):
    m = mod("mode")
    m.set_schema_ready_for_tests(None)
    monkeypatch.setattr(m, "MODE", "off")
    cur = _Cur(True)
    assert m.effective_mode(cur) == "off" and cur.sql == []
    monkeypatch.setattr(m, "MODE", "report")
    assert m.effective_mode(_Cur(False)) == "off"
    assert m.effective_mode(_Cur(error=RuntimeError("x"))) == "off"
    for mode in ("live", "hold"):
        monkeypatch.setattr(m, "MODE", mode)
        with pytest.raises(m.SchemaMissing):
            m.effective_mode(_Cur(False))
        with pytest.raises(RuntimeError):
            m.effective_mode(_Cur(error=RuntimeError("x")))
    assert m.effective_mode(_Cur(True)) == "hold"


# --- days and decisions ---------------------------------------------------------------------


def test_age_counts_utc_calendar_days():
    r = mod("rules")
    assert r.age_days(ago(7, hour=23), DAY) == 7
    ist = timezone(timedelta(hours=5, minutes=30))
    # 02:00 IST on the 14th is still the 13th in UTC.
    assert r.age_days(datetime(2027, 1, 14, 2, tzinfo=ist), DAY) == 7


def test_visible_jobs_are_due_from_day_seven():
    r = mod("rules")
    assert not r.is_due(job(6), DAY)
    assert r.is_due(job(7), DAY)
    assert not r.is_due(job(20, confirmed_at=ago(6)), DAY)
    assert r.is_due(job(20, confirmed_at=ago(7)), DAY)
    assert r.is_due(job(9, checked_at=ago(1)), DAY)  # can't tell is retried daily


def test_hidden_jobs_are_due_weekly_and_on_day_thirty():
    r = mod("rules")
    assert r.is_due(job(12, hidden_at=ago(5)), DAY)  # hidden by D-7, never checked
    assert r.is_due(job(40, hidden_at=ago(30)), DAY)
    assert r.is_due(job(12, hidden_at=ago(2), checked_at=ago(3)), DAY)  # checked before hiding
    assert not r.is_due(job(20, hidden_at=ago(6), checked_at=ago(6)), DAY)
    assert r.is_due(job(21, hidden_at=ago(7), checked_at=ago(7)), DAY)
    assert not r.is_due(job(29, hidden_at=ago(15), checked_at=ago(1)), DAY)
    assert r.is_due(job(30, hidden_at=ago(16), checked_at=ago(2)), DAY)
    assert r.is_due(job(32, hidden_at=ago(18), checked_at=ago(4)), DAY)  # missed day 30
    assert r.is_due(job(36, hidden_at=ago(1), checked_at=ago(1)), DAY)  # hidden after 30
    assert not r.is_due(job(37, hidden_at=ago(2), checked_at=ago(1)), DAY)


@pytest.mark.parametrize("age, hidden, verdict, action, guard", [
    (7, False, "open", "confirm", False),
    (20, True, "open", "restore", False),
    (7, False, "closed", "expire", False),
    (20, True, "closed", "expire", False),
    (13, False, "unknown", None, False),
    (14, False, "unknown", "hide", True),
    (45, False, "unknown", "hide", True),
    (29, True, "unknown", None, False),
    (30, True, "unknown", "expire", True),
])
def test_decisions(age, hidden, verdict, action, guard):
    j = job(age, hidden_at=ago(8) if hidden else None)
    assert tuple(mod("rules").decide(j, verdict, DAY)) == (action, guard)


def test_the_crawl_attempt_guard():
    r = mod("rules")
    seen = NOW - timedelta(days=20)
    assert r.guard_allows(seen, NOW - timedelta(days=3), NOW, long_window=False)
    assert not r.guard_allows(seen, NOW - timedelta(days=5), NOW, long_window=False)
    assert r.guard_allows(seen, NOW - timedelta(days=9), NOW, long_window=True)
    assert not r.guard_allows(seen, NOW - timedelta(days=11), NOW, long_window=True)
    assert not r.guard_allows(seen, None, NOW, long_window=True)
    recent = NOW - timedelta(days=1)
    assert not r.guard_allows(recent, recent + timedelta(minutes=10), NOW, long_window=False)
    assert r.guard_allows(recent, recent + timedelta(minutes=11), NOW, long_window=False)


# --- limits and brakes ----------------------------------------------------------------------


def test_limits_take_the_larger_of_each_pair():
    r = mod("rules")
    small, big = r.limits_for(2383), r.limits_for(25000)
    assert (small.cap, small.source_cap, small.brake_day, small.brake_week) == (200, 50, 40, 80)
    assert (big.cap, big.source_cap, big.brake_day, big.brake_week) == (1250, 312, 375, 750)


def _judge(n, prior=0, open_jobs=2000, allowance=None, other=0):
    r = mod("rules")
    removals = ["a"] * n + ["b"] * other
    return r.judge_brake(removals, prior, r.limits_for(open_jobs), allowance)


def test_both_brakes():
    assert not _judge(40).braked
    assert _judge(41).alerts == ["brake_day"]
    assert not _judge(30, prior=50).braked
    week = _judge(31, prior=50)
    assert week.braked and week.alerts == ["brake_week"] and week.week_removals == 81


def test_allowance_bounds():
    r = mod("rules")
    r.Allowance(DAY, DAY + timedelta(days=6), 100)
    with pytest.raises(ValueError):
        r.Allowance(DAY, DAY + timedelta(days=7), 100)
    with pytest.raises(ValueError):
        r.Allowance(DAY, DAY - timedelta(days=1), 100)
    with pytest.raises(ValueError):
        r.Allowance(DAY, DAY, 0)
    big = r.Allowance(DAY, DAY, 10_000)
    assert big.limit(2000) == 500
    assert not _judge(500, allowance=big).braked
    assert _judge(501, allowance=big).braked


def test_allowance_scope_and_dates():
    r = mod("rules")
    a = r.Allowance(DAY, DAY + timedelta(days=2), 100, sources=("a",))
    assert r.allowance_for(DAY, (a,)) is a
    assert r.allowance_for(DAY + timedelta(days=3), (a,)) is None
    ok = _judge(90, prior=70, allowance=a, other=5)
    assert not ok.braked and ok.allowance_removals == 90 and ok.week_removals == 75
    assert _judge(101, allowance=a).braked
    assert _judge(90, allowance=a, other=41).braked  # other sources keep the ordinary brake


def test_the_allowance_ceiling_covers_the_days_total():
    a = mod("rules").Allowance(DAY, DAY, 1000, sources=("a",))
    assert not _judge(560, open_jobs=2400, allowance=a, other=40).braked
    over = _judge(600, open_jobs=2400, allowance=a, other=40)
    assert over.braked and over.alerts == ["brake_day"]


# --- outage ---------------------------------------------------------------------------------


def _gate(**kw):
    base = dict(sources_with_jobs=100, sources_read=100, active_sources=100, crawls=50,
                failed=0, overdue=0)
    base.update(kw)
    return mod("rules").gate_reasons(**base)


def test_each_gate_condition():
    assert _gate() == []
    assert _gate(sources_read=75) == []
    assert _gate(sources_read=74) == ["read_share"]
    assert _gate(crawls=15) == []
    assert _gate(crawls=14) == ["crawl_volume"]
    assert _gate(failed=24) == []
    assert _gate(failed=25) == ["failure_rate"]
    assert _gate(overdue=20) == []
    assert _gate(overdue=21) == ["overdue"]


def test_network_rule():
    r = mod("rules")
    net = [("network", s) for s in ("lever", "workable", "greenhouse")]
    assert r.network_outage(net + [("fetched", "ashby")] * 2)
    assert not r.network_outage(net + [("fetched", "ashby")] * 3)
    assert not r.network_outage([("network", "icims")] * 50)
    assert not r.network_outage([])


def test_refusal_and_auto_pause_recognition():
    r = mod("rules")
    assert r.listing_refused("failed", "Refused: HTTP 202 (AWS WAF challenge)")
    assert r.listing_refused("fail", "Refused: robots.txt answered HTTP 403")
    assert not r.listing_refused("warn", "listing partial: stopped: refused: HTTP 202")
    assert not r.listing_refused("failed", "Not fetched: robots.txt unreachable")
    assert not r.listing_refused("fail", "connection refused")
    assert r.auto_paused("paused", "x (auto-paused after 5 failures)", 5)
    assert r.auto_paused("paused", "Interrupted: the server shut down", 5)
    assert not r.auto_paused("paused", "Found 3 jobs", 0)
    assert not r.auto_paused("active", "x (auto-paused after 5 failures)", 5)


# --- order ----------------------------------------------------------------------------------


def _item(i, source, host="h", checked=None, confirmed=None, system="lever"):
    j = job(10, id=i, source_id=source, checked_at=checked, confirmed_at=confirmed,
            apply_url=fakes.url(host, system, i))
    target = job_check.CheckTarget(job_id=i, source_id=source, title="t",
                                   apply_url=j.apply_url, careers_url=j.careers_url)
    return mod("rules").Item(j, target, fakes.plan_check(target))


def test_order_never_checked_first_taking_turns():
    r = mod("rules")
    items = [_item("a1", "a", "ha", checked=ago(1)), _item("a2", "a", "ha", checked=ago(3)),
             _item("a3", "a", "ha"), _item("b1", "b", "hb"), _item("b2", "b", "hb")]
    order = [i.job.id for i in r.check_order(items)]
    assert order[:2] == ["a3", "b1"]
    assert [i for i in order if i.startswith("a")] == ["a3", "a2", "a1"]
    assert order[2:4] in (["a2", "b2"], ["b2", "a2"])


def test_order_interleaves_hosts():
    r = mod("rules")
    items = [_item("1", "a", "same"), _item("2", "b", "same"), _item("3", "c", "other")]
    hosts = [i.plan.host for i in r.check_order(items)]
    assert hosts[0] != hosts[1]


def test_confirmed_before_goes_first_on_fixed_limit_hosts():
    r = mod("rules")
    items = [_item("1", "a", "w", system="workday"),
             _item("2", "a", "w", checked=ago(8), confirmed=ago(8), system="workday")]
    assert [i.job.id for i in r.check_order(items)] == ["2", "1"]


def test_trial_ids_are_ids_only():
    ids = mod("trial_ids").TRIAL_JOB_IDS
    assert len(ids) == 187
    assert all(str(uuid.UUID(i)) == i for i in ids)


def test_real_mapping_for_unmistakable_addresses():
    r = mod("rules")
    lever = r.plan_for(job(apply_url=f"https://jobs.lever.co/acme/{uuid.uuid4()}",
                           careers_url="https://jobs.lever.co/acme"))
    assert lever.plan.system == "lever" and lever.plan.validated
    un = r.plan_for(job(apply_url="https://careers.un.org/jobSearchDescription/123456?language=en",
                        careers_url="https://careers.un.org/jobopening"))
    assert not un.plan.fetch
    sites = r.plan_for(job(apply_url="https://jobs.unicef.org/jobs/123456",
                           careers_url="https://jobs.unicef.org/jobs/search"))
    assert sites.plan.needs_lock and sites.plan.fixed_limit == 3


def test_a_hanging_check_does_not_hold_up_a_stop():
    run = mod("run")
    release = threading.Event()
    stop = threading.Event()
    threading.Timer(0.1, stop.set).start()
    started = time.monotonic()
    try:
        with pytest.raises(run.Interrupted):
            run.call_checker(lambda *a, **k: release.wait(10), None, None, None,
                             lambda: not stop.is_set())
        assert time.monotonic() - started < 5
    finally:
        release.set()


def test_validation_url_key_matches_the_trial():
    rep = mod("report")
    assert rep.url_key("https://x.org/careers?gh_jid=55") == rep.url_key(
        "https://job-boards.greenhouse.io/x/jobs/55")
    assert rep.url_key("https://X.org/a/") == rep.url_key("https://x.org/a")


# --- orchestrator ---------------------------------------------------------------------------


class _Conn:
    def __init__(self, cur):
        self.cur = cur
        self.commits = self.rollbacks = 0

    def cursor(self, *a, **k):
        return self.cur

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


@pytest.fixture
def world(monkeypatch):
    for name in ("SimpleCrawler", "SimpleRSSCrawler", "SimpleAPICrawler"):
        monkeypatch.setattr(orchestrator, name, lambda db_url: None)
    monkeypatch.delenv("AIDJOBS_PROCESS_ROLE", raising=False)
    monkeypatch.setattr(orchestrator, "_utc_now", lambda: NOW)
    w = types.SimpleNamespace(events=[], runs=[], signals=[], notices=[], immediate=[],
                              result={"state": "applied", "progress": 1}, run_error=None,
                              cur=_Cur(True))

    def daily_pass(cur):
        w.events.append("deadline")
        return {"expired": len(w.immediate), "expired_ids": list(w.immediate),
                "descriptions_dropped": 0, "left": 0}

    def suppress(cur):
        w.events.append("suppress")
        return []

    def shelf_due(cur, limit, exclude_ids):
        w.events.append("shelf")
        return []

    def run_day(connect, **kw):
        w.events.append("run")
        w.runs.append(kw)
        if w.run_error:
            raise w.run_error
        return dict(w.result)

    monkeypatch.setattr(orchestrator, "daily_pass", daily_pass)
    monkeypatch.setattr(orchestrator, "d7_columns_ready", lambda cur: True)
    monkeypatch.setattr(orchestrator, "day_counts", lambda cur: {
        "expired_today": 0, "unread_suppressed_today": 0, "unread_suppressed_open": 0})
    monkeypatch.setattr(orchestrator, "suppress_unread_sources", suppress)
    monkeypatch.setattr(orchestrator, "list_shelf_due", shelf_due)
    monkeypatch.setattr(mod("run"), "run_day", run_day)
    monkeypatch.setattr("app.search_indexing.schedule_notify_after_finish",
                        lambda **kw: w.notices.append(kw))
    monkeypatch.setattr("app.public_search_index.drop_ids_or_schedule_rebuild",
                        lambda ids: None)
    monkeypatch.setattr("app.catalogue_rebuild.schedule_catalogue_rebuild",
                        lambda *a, **k: w.events.append("rebuild"))
    w.orch = CrawlerOrchestrator(URL)
    w.conn = _Conn(w.cur)
    w.orch._get_db_conn = lambda retries=3, timeout=10: w.conn

    async def hand_over(what, **signal):
        w.signals.append(signal)

    w.orch._hand_over = hand_over

    def mode(name, ready=True):
        monkeypatch.setattr(mod("mode"), "MODE", name)
        mod("mode").set_schema_ready_for_tests(ready)

    w.mode = mode
    return w


@pytest.mark.parametrize("mode", ["off", "report"])
def test_off_is_todays_pass(world, mode):
    world.mode(mode, ready=False)
    outcome = world.orch._daily_pass_once()
    assert world.events == ["deadline", "suppress", "shelf"]
    assert not [k for k in outcome if k.startswith("job_check") or k == "updated_ids"]


def test_report_runs_after_both_d7_steps(world):
    world.mode("report")
    outcome = asyncio.run(world.orch.daily_pass_once())
    assert world.events == ["deadline", "suppress", "shelf", "run"]
    assert world.runs[0]["mode"] == "report"
    assert outcome["expired_ids"] == [] and world.notices == []


@pytest.mark.parametrize("sync", [True, False])
def test_a_report_failure_never_breaks_or_delays(world, sync):
    world.mode("report")
    world.run_error = RuntimeError("boom")
    world.immediate = ["d1"]
    outcome = (world.orch._daily_pass_once() if sync
               else asyncio.run(world.orch.daily_pass_once()))
    assert outcome["expired_ids"] == ["d1"]
    assert not outcome["shelf_left"] and not outcome["shelf_error"]
    assert world.orch._daily_pass_day == DAY


def test_report_waits_for_the_shelf_step_to_finish(world, monkeypatch):
    world.mode("report")
    world.orch._daily_pass_apply_shelf = lambda **kw: {"shelf_left": True}
    world.orch._daily_pass_once()
    assert "run" not in world.events


@pytest.mark.parametrize("mode", ["live", "hold"])
@pytest.mark.parametrize("sync", [True, False])
def test_live_and_hold_replace_d7(world, mode, sync):
    world.mode(mode)
    if sync:
        world.orch._daily_pass_once()
    else:
        asyncio.run(world.orch.daily_pass_once())
    assert world.events == (["deadline", "run"] if mode == "live" else ["deadline"])
    assert world.orch._daily_pass_day == DAY


def test_the_override_holds_a_live_rule(world, monkeypatch):
    world.mode("live")
    monkeypatch.setenv("AIDJOBS_JOB_CHECK_HOLD", "1")
    asyncio.run(world.orch.daily_pass_once())
    assert world.events == ["deadline"]


@pytest.mark.parametrize("mode", ["live", "hold"])
@pytest.mark.parametrize("failure", ["missing", "error"])
def test_live_and_hold_stop_without_d7_when_the_schema_is_unavailable(world, mode, failure):
    world.mode(mode, ready=None)
    world.cur.answer = False
    if failure == "error":
        world.cur.error = RuntimeError("lookup failed")
    with pytest.raises(RuntimeError):
        asyncio.run(world.orch.daily_pass_once())
    with pytest.raises(RuntimeError):
        world.orch._daily_pass_once()
    assert "suppress" not in world.events and "shelf" not in world.events
    assert world.conn.commits == 0 and world.orch._daily_pass_day is None


def test_one_signal_carries_removed_and_restored_ids(world, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    world.mode("live")
    world.immediate = ["d1"]
    world.result = {"state": "applied", "expired_ids": ["e1"], "hidden_ids": ["h1"],
                    "restored_ids": ["r1"], "progress": 3}
    outcome = asyncio.run(world.orch.daily_pass_once())
    assert outcome["expired_ids"] == ["d1", "e1", "h1"]
    assert len(world.signals) == 2
    last = world.signals[-1]
    assert last["origin"] == "daily_pass" and last["changed"] is True
    assert last["expired_ids"] == ["e1", "h1"] and last["updated_ids"] == ["r1"]


def test_a_restore_alone_signals(world, monkeypatch):
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    world.mode("live")
    world.immediate = ["d1"]
    world.result = {"state": "applied", "restored_ids": ["r1"], "progress": 1}
    asyncio.run(world.orch.daily_pass_once())
    assert world.signals[-1]["updated_ids"] == ["r1"]


def test_role_all_sends_url_updated_for_restored_ids(world):
    world.mode("live")
    world.result = {"state": "applied", "hidden_ids": ["h1"], "restored_ids": ["r1"],
                    "progress": 2}
    asyncio.run(world.orch.daily_pass_once())
    assert {"deleted_ids": ["h1"], "succeeded": True} in world.notices
    assert any(list(n.get("updated_ids") or []) == ["r1"] for n in world.notices)
    assert "rebuild" in world.events


def test_the_consumer_applies_updated_ids_of_a_daily_pass(monkeypatch):
    from app import catalogue_rebuild as rebuild
    mod("run")
    seen = []
    monkeypatch.setattr(rebuild, "schedule_catalogue_rebuild", lambda *a, **k: seen.append("r"))
    signal = rebuild.CatalogueSignal("1", NOW, "daily_pass", True, [], ["r1"])
    rebuild._apply_signals([signal], None, lambda ids: None, lambda **kw: seen.append(kw))
    assert seen[0] == "r" and seen[1]["updated_ids"] == ["r1"]


def test_catalogue_and_progress_helpers():
    assert orchestrator.daily_pass_changed_catalogue({"updated_ids": ["r1"]})
    assert not orchestrator.daily_pass_changed_catalogue({"updated_ids": []})
    assert orchestrator._daily_made_progress({"job_check_progress": 2})
    assert not orchestrator._daily_made_progress({"job_check_progress": 0})


def _state(deadline):
    return {"day": DAY, "after": None, "db_day": None, "drained": False, "tried": False,
            "deadline": deadline, "batch_at": 0, "failures": 0, "stalls": 0,
            "rollover_waits": 0, "paused_done": False, "mail_done": False, "report_at": 0,
            "report_failures": 0}


def test_the_batch_passes_the_mail_deadline(world):
    world.mode("live")
    state = _state(time.monotonic() + 3600)
    asyncio.run(world.orch._daily_batch(state))
    kw = world.runs[0]
    assert not kw["mail_gone"]
    assert abs((kw["mail_deadline"] - NOW).total_seconds() - 3600) < 5
    assert state["drained"]


def test_the_batch_says_when_the_mail_has_gone(world):
    world.mode("live")
    state = _state(time.monotonic() + 3600)
    state["mail_done"] = True
    asyncio.run(world.orch._daily_batch(state))
    assert world.runs[0]["mail_gone"] is True


def test_an_interrupted_or_failed_live_run_is_tried_again(world):
    world.mode("live")
    world.result = {"state": "running", "left": True, "progress": 2}
    state = _state(time.monotonic() + 3600)
    asyncio.run(world.orch._daily_batch(state))
    assert not state["drained"] and state["failures"] == 0
    world.result = {"state": "running", "left": True, "error": True}
    asyncio.run(world.orch._daily_batch(state))
    assert not state["drained"] and state["failures"] == 1
    world.run_error = RuntimeError("boom")
    asyncio.run(world.orch._daily_batch(state))
    assert not state["drained"] and state["failures"] == 2


def test_stop_reaches_the_run(world):
    world.mode("live")
    world.orch._daily_pass_once()
    may = world.runs[0]["may_continue"]
    assert may()
    world.orch._daily_stop.set()
    assert not may()


def test_copied_constants_match_the_crawler():
    import inspect

    from crawler_v2.job_pages import SITES_WAF_ENRICH_QUIET_SECONDS

    lock, rules = mod("lock"), mod("rules")
    assert lock.QUIET == timedelta(seconds=SITES_WAF_ENRICH_QUIET_SECONDS)
    assert lock.REFUSED_WAIT == orchestrator.REFUSAL_WAIT
    assert lock.NO_SLOT_MESSAGE == orchestrator.NO_SLOT_MESSAGE
    assert rules.PAUSED_RETRY_MESSAGE == orchestrator.WEEKLY_PAUSED_RETRY_MESSAGE
    assert rules.AUTO_PAUSE_FAILURES == orchestrator.PAUSED_RETRY_FAILURES + 1
    assert (f"{rules.AUTO_PAUSE_MARK} {rules.AUTO_PAUSE_FAILURES} failures)"
            in inspect.getsource(CrawlerOrchestrator._update_source))


def test_an_interrupted_report_run_stays_open(world):
    world.mode("report")
    world.result = {"state": "running", "left": True, "progress": 1}
    state = _state(time.monotonic() + 3600)
    asyncio.run(world.orch._daily_batch(state))
    assert not state["drained"] and state["failures"] == 0


def test_a_live_run_that_cannot_start_gives_up_after_the_deadline():
    def down():
        raise RuntimeError("down")

    clock = fakes.Clock(NOW)
    run = mod("run").run_day
    assert run(down, mode="live", clock=clock,
               mail_deadline=NOW + timedelta(hours=1))["left"] is True
    for kw in ({"mail_gone": True}, {"mail_deadline": NOW - timedelta(minutes=1)}):
        out = run(down, mode="live", clock=clock, **kw)
        assert not out["left"] and not out["error"]


def test_an_escaping_live_error_gives_up_after_the_deadline(world):
    world.mode("live")
    world.run_error = RuntimeError("boom")
    state = _state(time.monotonic() - 1)
    asyncio.run(world.orch._daily_batch(state))
    assert state["drained"]


# --- planning and projection ----------------------------------------------------------------


def _source(sid="s1", read_hours=3):
    read = None if read_hours is None else NOW - timedelta(hours=read_hours)
    return mod("select").Source(sid, "active", "", 0, "", None, None, None, None, None, read)


def _project(jobs, verdicts, sources=None, today=None):
    rep, r = mod("report"), mod("rules")
    state = {j.id: {"seen": r.iso(j.seen_at), "url": j.apply_url, "verdict": v}
             for j, v in zip(jobs, verdicts) if v}
    today = today or DAY
    now = NOW + (today - DAY)
    return rep.projection(jobs, state, today, now=now,
                          sources=sources if sources is not None else {"s1": _source()})


def _totals(entries):
    return [(e["removed"], e["hidden"]) for e in entries]


@pytest.fixture
def fake_plans(monkeypatch):
    fakes.install(monkeypatch)
    monkeypatch.setattr(mod("report"), "SWITCH_ON_DAY", DAY + timedelta(days=3))


def test_following_days_carry_forward(fake_plans):
    jobs = [job(8), job(25, hidden_at=ago(10)), job(35), job(10), job(9)]
    # closed; hidden, day 30 two days after switch-on; hidden then expired; day 14 one day
    # after switch-on; open
    p = _project(jobs, ["closed", "unknown", "unknown", "unknown", "open"])
    assert [e["day"] for e in p["following"]] == [
        (DAY + timedelta(days=n)).isoformat() for n in (4, 5, 6)]
    assert set(p["following"][0]) == set(p["switch_on"])
    assert _totals([p["switch_on"], *p["following"]]) == [(1, 1), (1, 1), (1, 0), (0, 0)]
    assert p["following"][1]["per_source"] == {"s1": {"removed": 1, "hidden": 0}}
    assert p["systems"] == {"s1": "lever"}


def test_only_due_jobs_and_unread_sources_are_projected(fake_plans):
    fresh = job(5)
    assert _project([fresh], [None])["switch_on"]["unknown"] == 0
    assert _project([fresh], [None], {"s1": _source(read_hours=77)})["switch_on"][
        "unknown"] == 0
    for hours in (78, None):
        p = _project([fresh], [None], {"s1": _source(read_hours=hours)})
        assert p["switch_on"]["unknown"] == 1
    resting = job(28, hidden_at=ago(14), checked_at=ago(1))  # between weekly checks
    assert _project([resting], ["unknown"])["switch_on"]["removed"] == 1


def test_projected_copies_are_judged_at_the_runs_time(fake_plans, monkeypatch):
    monkeypatch.setattr(mod("report"), "SWITCH_ON_DAY", DAY + timedelta(days=12))
    p = _project([job(9), job(1)], [None, None])
    assert p["switch_on"]["removed"] == 1 and p["switch_on"]["unknown"] == 0


@pytest.mark.parametrize("name", ["plan_check", "find_superseded"])
def test_a_planning_error_concerns_one_job(fake_plans, monkeypatch, name):
    bad, good, copy = job(20), job(20, source_id="s2"), job(1)

    def boom(*a, **k):
        raise ValueError("odd address")

    real = getattr(job_check, name)
    if name == "plan_check":
        monkeypatch.setattr(job_check, name, lambda t: boom() if t.job_id == bad.id
                            else real(t))
    else:
        monkeypatch.setattr(job_check, name, boom)
    p = _project([bad, good, copy], ["unknown", "unknown", None])
    assert p["switch_on"]["unknown"] == 1 and p["switch_on"]["hidden"] == 1


def _paused_source(sid="s1", *, lasting=False, attempt_days=None):
    attempt = None if attempt_days is None else NOW - timedelta(days=attempt_days)
    return mod("select").Source(
        sid, "paused", "", 5, "HTTP 404", None, None, attempt, "failed", "HTTP 404",
        None, lasting)


def test_lasting_pause_skips_the_listing_guard_and_the_ten_day_window():
    lasting = _paused_source(lasting=True)
    auto = _paused_source(lasting=False, attempt_days=11)
    assert lasting.uses_listing_guard is False and lasting.long_window is False
    assert auto.uses_listing_guard is True and auto.long_window is True


def test_a_missing_lasting_pause_column_is_treated_as_false_when_loading_sources():
    class Cur:
        def __init__(self):
            self.sql = []

        def execute(self, sql, params=None):
            self.sql.append(sql)

        def fetchall(self):
            last = self.sql[-1]
            if "information_schema.columns" in last:
                return [(False,)]
            return [("s1", "paused", "https://a.test", 5, "HTTP 404", None, None,
                     None, None, None, None, False)]

    cur = Cur()
    loaded = mod("select").load_sources(cur, NOW)
    assert loaded["s1"].lasting_pause is False
    assert loaded["s1"].long_window is True
    assert any("false AS lasting_pause" in sql for sql in cur.sql)
    assert not any("s.lasting_pause" in sql for sql in cur.sql)
