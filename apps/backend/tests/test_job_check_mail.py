"""The per-job confirmation rule's part of the daily crawl-health mail, in both layouts.
The queries run on PostgreSQL in tests/test_job_check_mail_db.py."""
from __future__ import annotations

import hashlib
import importlib
import itertools
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app import crawl_health as ch
from contracts import d7, job_check_mode

DAY = date(2027, 1, 20)
NOW = datetime(2027, 1, 20, 1, 0, tzinfo=timezone.utc)
BASE = "AidJobs crawl health — 2027-01-20 UTC"
D7_COUNTS = {"expired_today": 3, "unread_suppressed_open": 9}
D7_LINES = d7.format_d7_mail_lines(**D7_COUNTS)
BUCKETS = {"failed": ["Alpha"]}
SPLIT = {"new": BUCKETS, "ongoing": ["Old"], "paused": ["Off"]}
# sha256 of both layouts as composed before this rule.
TODAY = {
    "plain": "6be07f49efd6b09e3bc93245613a805f95fc90c2a6aca1e748843a089bc3fdbf",
    "split": "57982f6dde2f6777580c2699b434afe8ab79ce396e7856012fb1fa5eafd7d013",
}
COUNTS = {"due": 40, "checked": 30, "kept": 12, "removed": 4, "hidden": 3, "restored": 2,
          "cant_tell": 9, "cant_tell_no_fetch": 6, "waiting": 7, "still_hidden": 21,
          "alerts": [], "skip_reason": None, "outage_reasons": []}
COUNTED = ("checked 30, kept 12, removed 4, hidden 3, restored 2, can't tell 9,"
           " can't tell without fetch 6, waiting 7")
TOTALS = COUNTED + ", still hidden 21"  # report: the simulated figure
LIVE_TOTALS = COUNTED + ", still hidden 2"  # live: counted when the mail is built
CAVEAT = "based on jobs already due or on unread sources, ignoring caps, guard and brake"
NAMES = {"s1": "Hope Trust", "s2": "Relief Fund", "s3": "Small Org"}
PER_SOURCE = {
    "s1": {"system": "lever", "waiting": 5, "cant_tell": 5},
    "s2": {"system": "un", "waiting": 2, "cant_tell": 1, "cant_tell_no_fetch": 6},
    "s3": {"system": "other", "cant_tell": 4},
}


def _mail():
    return importlib.import_module("app.job_check_mail")


def _mode(monkeypatch, mode, ready=True):
    monkeypatch.setattr(job_check_mode, "MODE", mode)
    job_check_mode.set_schema_ready_for_tests(ready)


def _row(mode="live", state="applied", **over):
    row = {"day": DAY, "mode": mode, "state": state,
           "started_at": datetime(2027, 1, 20, 0, 5, tzinfo=timezone.utc),
           "finished_at": NOW, "checks_used": 30, "counts": dict(COUNTS),
           "per_source": PER_SOURCE, "report_day": None, "projection": None}
    row.update(over)
    return row


def _read(name="Stale Org", hours=100, **over):
    row = {"id": name, "org_name": name, "status": "active",
           "created_at": NOW - timedelta(days=90), "updated_at": NOW - timedelta(days=2),
           "next_run_at": NOW + timedelta(days=1), "open_jobs": 8, "hidden_jobs": 2,
           "last_read_at": None if hours is None else NOW - timedelta(hours=hours)}
    row.update(over)
    return row


def _section(mode="live", **over):
    mail = _mail()
    values = {"row": _row(mode), "names": NAMES, "reads": [_read()], "expired_today": 11,
              "still_hidden": 2}
    values.update(over)
    return mail.build_section(mode, mail.MailInputs(**values), NOW)


def _compose(layout, **extra):
    kw = dict(day=DAY, d7_lines=D7_LINES, duplicate_lines=["Dup"], **extra)
    if layout == "plain":
        return ch.compose_message(BUCKETS, **kw)
    return ch.compose_split_message(SPLIT, **kw)


def _in_order(text, *parts):
    positions = [text.index(p) for p in parts]
    assert positions == sorted(positions), parts


LAYOUTS = ["plain", "split"]


# --- off --------------------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS)
def test_without_a_section_both_layouts_are_todays(layout):
    assert hashlib.sha256(_compose(layout).encode()).hexdigest() == TODAY[layout]
    assert _compose(layout, job_check=None) == _compose(layout)


class _Cur:
    def __init__(self, fail=None):
        self.log, self.fail = [], fail

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return None

    def execute(self, sql, params=None):
        self.log.append(" ".join(sql.split()))
        if self.fail and self.fail in sql:
            raise RuntimeError("broken")

    def fetchone(self):
        return {"attempted_on": DAY}

    def fetchall(self):
        return []


class _Conn:
    def __init__(self, cur):
        self.cur = cur

    def cursor(self, **kw):
        return self.cur

    def commit(self):
        pass

    def rollback(self):
        pass


@pytest.fixture
def send(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    monkeypatch.setattr(ch, "utc_today", lambda: DAY)
    monkeypatch.setattr(ch, "load_source_health_rows", lambda cur: [])
    monkeypatch.setattr("contracts.duplicate_metrics.load_duplicate_mail_lines",
                        lambda cur: ["Dup"])
    sent = {}
    monkeypatch.setattr(ch, "send_resend", lambda **kw: sent.update(kw) or 200)

    def run(cur=None, layout="split", d7_counts=D7_COUNTS):
        if layout == "plain":
            monkeypatch.setattr(ch, "_split_with_history", lambda cur, rows, now: None)
        result = ch.run_crawl_health_once(_Conn(cur or _Cur()), d7_counts=d7_counts)
        assert result["delivery"] == "sent"
        assert set(result) == {"day", "delivery", "http_status", "buckets"}
        return sent

    return run


def _todays(layout):
    kw = dict(day=DAY, d7_lines=D7_LINES, duplicate_lines=["Dup"])
    if layout == "plain":
        return ch.compose_message(ch.classify_sources([]), **kw)
    return ch.compose_split_message(ch.split_health_issues([], {}), **kw)


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("mode, ready, override", [
    ("off", True, ""), ("report", False, ""), ("report", True, "1")])
def test_off_sends_todays_mail_and_reads_nothing_more(monkeypatch, send, layout, mode, ready,
                                                      override):
    _mode(monkeypatch, mode, ready)
    monkeypatch.setenv(job_check_mode.OVERRIDE_ENV, override)
    cur = _Cur()
    assert _mail().load_section(cur, day=DAY) is None
    sent = send(cur, layout)
    assert sent["subject"] == BASE
    assert sent["text"] == _todays(layout)
    assert not [q for q in cur.log if "job_check" in q or "FROM" in q]


# --- live -------------------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS)
def test_live_leads_with_alerts_sources_and_totals(layout):
    counts = {**COUNTS, "alerts": ["cap", "brake_day"], "removals_proposed": 55,
              "brake_day": 40}
    section = _section(row=_row(state="braked", counts=counts))
    body = _compose(layout, job_check=section)
    assert body.startswith(f"{BASE}\n\nALERTS:\n  - Daily brake: 55 jobs to remove or hide,"
                           " limit 40.")
    _in_order(body, "ALERTS:", "Check cap reached", "Sources not read for 3 days (1;",
              "Stale Org — 4 days unread, 8 at risk, 2 hidden, next crawl 2027-01-21",
              "Per-job checks today:", LIVE_TOTALS,
              "Waiting by source: Hope Trust 5, Relief Fund 2",
              "Sources with 5 or more can't-tell jobs:",
              "Relief Fund (un) — 7 can't tell (6 without fetch)",
              "Hope Trust (lever) — 5 can't tell",
              "Failed:", "Expired (all reasons, expired_at today): 11", "Dup")
    assert "Small Org" not in body
    for gone in ("D-7", "Shelf-life", "Unread-source"):
        assert gone not in body
    assert section.subject(BASE) == f"[ALERT: per-job check daily brake] {BASE}"


def test_a_quiet_live_day_has_no_alert():
    section = _section(reads=[_read(hours=10)], row=_row(counts={}, per_source={}))
    body = _compose("split", job_check=section)
    assert "ALERTS" not in body and section.subject(BASE) == BASE
    assert "Sources not read for 3 days (0;" in body
    assert "checked 0, kept 0" in body and "still hidden 2" in body
    assert "Waiting by source" not in body and "can't-tell jobs" not in body


@pytest.mark.parametrize("state, code, label", [
    ("braked", "brake_day", "daily brake"), ("braked", "brake_week", "seven-day brake"),
    ("skipped", "outage", "outage"), ("braked", "network", "network failures"),
    ("braked", "controls", "control checks failed"), ("skipped", "late", "run too late"),
    ("skipped", "error", "run error"), ("applied", "New Thing\n", "new thing")])
def test_serious_alerts_reach_the_body_and_the_subject(state, code, label):
    counts = {**COUNTS, "alerts": [code, code]}
    if state == "skipped":
        counts["skip_reason"] = code
    section = _section(row=_row(state=state, counts=counts))
    assert section.lead[0] == "ALERTS:" and section.lead[2] == ""
    assert section.subject(BASE) == f"[ALERT: per-job check {label}] {BASE}"


@pytest.mark.parametrize("code, text", [
    ("guarded", "jobs spared"), ("time_limit", "Time limit reached"),
    ("cap", "Check cap reached")])
def test_routine_alerts_stay_in_the_body(code, text):
    section = _section(row=_row(counts={**COUNTS, "alerts": [code]}))
    assert section.lead[0] == "ALERTS:" and text in section.lead[1]
    assert section.subject(BASE) == BASE


def test_the_subject_counts_only_serious_alerts():
    counts = {**COUNTS, "alerts": ["brake_day", "brake_week", "guarded", "cap"]}
    section = _section(row=_row(state="braked", counts=counts))
    assert section.lead[5] == ""
    assert section.subject(BASE) == f"[ALERT: per-job check daily brake +1 more] {BASE}"


def test_the_guard_alert_names_its_sources():
    row = _row(counts={**COUNTS, "alerts": ["guarded"], "guarded": 4},
               per_source={"s1": {"guarded": 1}, "s2": {"guarded": 3}, "s3": {"guarded": 0}})
    assert _section(row=row).lead[1] == (
        "  - 4 jobs spared: their source had no recent crawl attempt"
        " (Relief Fund 3, Hope Trust 1).")


def test_controls_that_ran_out_of_time_say_so():
    counts = {**COUNTS, "alerts": ["controls", "time_limit"], "waiting": 0,
              "controls_fetched": 0, "controls_open": 0, "removals_discarded": 3}
    body = "\n".join(_section(row=_row(state="braked", counts=counts)).lead)
    assert ("Control checks ran out of time before any recently seen job could be"
            " fetched.") in body
    assert "Time limit reached while fetching the control checks." in body
    assert "0 of 0" not in body and "0 jobs waiting" not in body
    counts = {**COUNTS, "alerts": ["controls", "time_limit"], "waiting": 0,
              "controls_fetched": 1, "controls_open": 1, "removals_discarded": 2}
    body = "\n".join(_section(row=_row(state="braked", counts=counts)).lead)
    assert "Control checks ran out of time: 1 of 1 recently seen jobs read as open." in body
    section = _section(row=_row(state="braked", counts=counts))
    assert section.subject(BASE) == f"[ALERT: per-job check control checks failed] {BASE}"


@pytest.mark.parametrize("mode", ["live", "report"])
def test_internal_errors_stay_in_the_body(mode):
    section = _section(mode, row=_row(mode), internal_errors=2)
    text = "\n".join(section.lead if mode == "live" else section.tail)
    assert "2 checks ended with an internal error. Those jobs were left waiting." in text
    assert "job-secret" not in text
    assert section.subject(BASE) == BASE
    quiet = _section(mode, row=_row(mode), internal_errors=0)
    assert "internal error" not in "\n".join(quiet.lead + quiet.tail)


def test_the_seven_day_brake_includes_today():
    counts = {"alerts": ["brake_week"], "removals_proposed": 10, "week_removals": 85,
              "brake_week": 80}
    assert _section(row=_row(state="braked", counts=counts)).lead[1] == (
        "  - Seven-day brake: 10 jobs to remove or hide today, 85 counted over seven days"
        " including today's, limit 80. None removed or hidden today.")


@pytest.mark.parametrize("reason", ["error", "late", "outage"])
def test_a_skipped_day_shows_no_stored_still_hidden(reason):
    counts = {"alerts": [reason], "skip_reason": reason, "still_hidden": 0}
    live = "\n".join(_section(row=_row(state="skipped", counts=counts)).lead)
    assert "waiting 0, still hidden 2" in live
    report = "\n".join(_section("report", row=_row("report", "skipped", counts=counts)).tail)
    assert "waiting 0" in report and "still hidden" not in report


def test_braked_and_skipped_days_always_alert():
    mail = _mail()
    assert mail.alert_codes(_row(state="braked", counts={})) == ["brake"]
    assert mail.alert_codes(_row(state="skipped", counts={})) == ["skipped"]
    counts = {"skip_reason": "outage", "alerts": ["outage"],
              "outage_reasons": ["read_share", "overdue"]}
    row = _row(state="skipped", counts=counts)
    assert mail.alert_codes(row) == ["outage"]
    assert "too many sources overdue" in _section(row=row).lead[1]


@pytest.mark.parametrize("row, label, text", [
    (None, "no run today", "No per-job check run was recorded today."),
    (_row(state="running", checks_used=14), "run unfinished",
     "had not finished (started 00:05 UTC); 14 checks used so far."),
    (_row(mode="report"), "no run today", "ran in report mode"),
])
def test_live_without_a_finished_run(row, label, text):
    section = _section(row=row)
    body = "\n".join(section.lead)
    assert text in section.lead[1]
    assert "No results yet; still hidden 2" in body
    assert "Stale Org" in body and "checked 30" not in body
    assert label in section.subject(BASE)


def test_unread_sources():
    lines = _mail().unread_lines([
        _read("Fresh", hours=77.9),
        _read("Edge", hours=78, open_jobs=1),
        _read("Big", open_jobs=50, next_run_at=NOW - timedelta(days=1)),
        _read("Paused", status="paused", open_jobs=0, hidden_jobs=5),
        _read("Due", status="paused", open_jobs=0, hidden_jobs=1,
              updated_at=NOW - timedelta(days=8)),
        _read("Never", hours=None, open_jobs=3, next_run_at=None),
        _read("Brand new", hours=None, created_at=NOW - timedelta(hours=5)),
        _read("Empty", open_jobs=0, hidden_jobs=0),
    ], NOW)
    assert lines == [
        "Big — 4 days unread, 50 at risk, 2 hidden, next crawl overdue since 2027-01-19",
        "Never — never read, 3 at risk, 2 hidden, next crawl not scheduled",
        "Edge — 3 days unread, 1 at risk, 2 hidden, next crawl 2027-01-21",
        "Paused (paused) — 4 days unread, 0 at risk, 5 hidden, weekly retry from 2027-01-25",
        "Due (paused) — 4 days unread, 0 at risk, 1 hidden, weekly retry due now",
    ]


def test_lasting_pause_unread_lines_do_not_promise_a_weekly_retry():
    lines = _mail().unread_lines([
        _read("Paused", status="paused", open_jobs=0, hidden_jobs=5),
        _read("Held", status="paused", lasting_pause=True, open_jobs=0, hidden_jobs=2,
              updated_at=NOW - timedelta(days=8)),
    ], NOW)
    assert lines == [
        "Paused (paused) — 4 days unread, 0 at risk, 5 hidden, weekly retry from 2027-01-25",
        "Held (lasting pause) — 4 days unread, 0 at risk, 2 hidden, no weekly retry",
    ]
    held = next(line for line in lines if "lasting pause" in line)
    assert held.endswith("no weekly retry")
    assert "weekly retry from" not in held and "weekly retry due" not in held


def test_live_lists_every_source():
    reads = [_read(f"Org {n:02d}") for n in range(40)]
    per_source = {f"x{n}": {"cant_tell": 5} for n in range(30)}
    body = "\n".join(_section(reads=reads, row=_row(per_source=per_source)).lead)
    assert body.count("days unread") == 40
    assert body.count("Unknown source — 5 can't tell") == 30


def test_odd_stored_values_do_not_break_the_mail():
    row = _row(counts=json.dumps({"checked": "x", "kept": None, "alerts": "cap"}),
               per_source={"s1": None, "s2": {"waiting": [1]}})
    assert "checked 0, kept 0" in "\n".join(_section(row=row).lead)
    row = _row("report", counts=[], per_source="nope",
               projection={"days": [None], "following": [None, {"per_source": 3}]})
    history = [{"validation": [None, 3], "hosts": {"h": None, "i": {"refused": "x"}}},
               {"day": "soon", "state": "applied", "hosts": [],
                "validation": [{"id": [1], "expected": "open"}]}]
    assert _section("report", row=row, history=history).tail


def test_no_job_is_listed():
    mail = _mail()
    for sql in (mail.DAY_SQL, mail.REPORT_HISTORY_SQL, mail.EARLIER_PROJECTION_SQL):
        assert "pending" not in sql and "applied" not in sql and "'jobs'" not in sql
    assert "count(*)" in mail.INTERNAL_ERRORS_SQL
    assert "e ->> 'id'" not in mail.INTERNAL_ERRORS_SQL
    row = _row("report", pending=[{"id": "job-secret"}], applied=[{"id": "job-secret"}])
    history = [{"state": "applied", "validation": [
        {"id": "job-secret", "source_id": "s1", "system": "lever", "validated": True,
         "expected": "open", "verdict": "closed", "outcome": "fetched"}]}]
    assert "job-secret" not in "\n".join(_section("report", row=row, history=history).tail)


# --- hold -------------------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS)
def test_hold_leads_with_the_hold_alert(layout):
    section = _section("hold", row=None, still_hidden=17)
    body = _compose(layout, job_check=section)
    assert body.startswith(f"{BASE}\n\nALERTS:\n  - The per-job check is on hold")
    _in_order(body, "ALERTS:", "Sources not read for 3 days", "Stale Org",
              "still hidden 17", "Failed:", "expired_at today): 11")
    assert "D-7 /" not in body and "Shelf-life" not in body
    assert section.subject(BASE) == f"[ALERT: per-job check on hold] {BASE}"


# --- report -----------------------------------------------------------------------------------


def _entry(day, n=2):
    return {"day": day, "removed": 10, "hidden": 20,
            "per_source": {f"p{i:02d}": {"removed": 1, "hidden": i} for i in range(n)}}


PROJECTION = {"days": [_entry("2027-01-21", 8), _entry("2027-01-22"), _entry("2027-01-23")],
              "switch_on": _entry("2027-01-25", 30)}
P_NAMES = {f"p{i:02d}": f"Proj {i:02d}" for i in range(30)}


_ids = itertools.count()


def _v(expected, verdict, validated=True, outcome="fetched", system="lever", job=None):
    return {"id": job or f"j{next(_ids)}", "source_id": "s1", "system": system,
            "validated": validated,
            "expected": expected, "verdict": verdict, "outcome": outcome, "reason": "r"}


HISTORY = [
    {"day": DAY - timedelta(days=2), "state": "applied",
     "validation": [_v("open", "open"), _v("open", "closed", system="ashby"),
                    _v("closed", "closed"), _v("closed", "closed")]},
    {"day": DAY - timedelta(days=1), "state": "skipped", "validation": None},
    {"day": DAY, "state": "braked",
     "hosts": {"jobs.example.org": {"system": "lever", "fixed": False, "extra_refused": 1}},
     "validation": [_v("closed", "unknown", outcome="refused"),
                    _v("closed", "closed", validated=False, system="taleo")]},
]


def _report(**over):
    values = {"row": _row("report", report_day=3, projection=PROJECTION),
              "names": {**NAMES, **P_NAMES}, "history": HISTORY}
    values.update(over)
    return _section("report", **values)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_report_keeps_todays_mail_and_adds_a_block(layout):
    section = _report()
    body = _compose(layout, job_check=section)
    assert body.startswith(_compose(layout) + "\nPer-job check, REPORT ONLY, day 3")
    assert section.subject(BASE) == BASE
    _in_order(body, "Stale Org", "What would have happened:", TOTALS,
              "Waiting by source: Hope Trust 5", "Validation so far:",
              "Complete days: 2 of 7 (2027-01-18 to 2027-01-24, 4 days to come;"
              " pass: 6 of 7)", "Known-open jobs called closed: 1 of 2",
              "on validated systems: 2 of 3 (66%)", "on other systems: 1 of 1",
              "Hosts without a fixed limit that refused checks: 1 (pass: 0)",
              "jobs.example.org (lever)", "ashby: 1 known-open called closed",
              "lever: 1 of 3 known-closed missed",
              "Projected removals if switched on that day:", CAVEAT,
              "2027-01-21: removed 10, hidden 20", "Proj 07: removed 1, hidden 7",
              "and 3 more sources: removed 3, hidden 3",
              "2027-01-22:", "2027-01-23:",
              "Planned switch-on 2027-01-25: removed 10, hidden 20",
              "Proj 29: removed 1, hidden 29", "and 5 more sources: removed 5, hidden 10")
    assert "last three" not in body and "after switch-on" not in body


def _validation(*history):
    return "\n".join(_report(history=list(history)).tail)


def _h(ago, state="applied", *validation, hosts=None):
    return {"day": DAY - timedelta(days=ago), "state": state,
            "validation": list(validation), "hosts": hosts or {}}


def test_complete_days_start_with_the_first_day_that_ran():
    body = _validation(_h(1, "skipped"), _h(0))
    assert "Complete days: 1 of 7 (2027-01-20 to 2027-01-26, 6 days to come;" in body
    assert "Complete days: 0 of 7 (the week starts" in _validation(_h(0, "skipped"))


def test_complete_days_use_the_runbooks_week():
    # Ten days: two skipped and one missing inside the week, three complete after it.
    history = [_h(10, "skipped"), _h(9), _h(8, "skipped"), _h(7, "braked"),
               _h(6, "skipped"), _h(4), _h(3), _h(2), _h(1), _h(0)]
    body = _validation(*history)
    _in_order(body, "Complete days: 4 of 7 (2027-01-11 to 2027-01-17; pass: 6 of 7)",
              "Complete days in the last three: 3 of 3")
    # Today has no row and counts as incomplete.
    assert "Complete days in the last three: 2 of 3" in _validation(*history[:-1])


def test_each_validated_job_counts_once():
    body = _validation(
        _h(2, "applied", _v("open", "closed", job="a", system="ashby"),
           _v("open", "open", job="b"), _v("closed", "unknown", job="c"),
           _v("closed", "closed", job="d"),
           _v("closed", "closed", validated=False, job="e")),
        _h(1, "applied", _v("open", "open", job="a"), _v("open", "open", job="b"),
           _v("closed", "closed", job="c"), _v("closed", "open", job="d"),
           _v("closed", "unknown", validated=False, job="e")),
        # Only validated samples judge a known-closed job.
        _h(0, "applied", _v("closed", "unknown", validated=False, job="c")))
    assert "Known-open jobs called closed: 1 of 2" in body
    assert "on validated systems: 1 of 2 (50%)" in body
    assert "on other systems: 0 of 1" in body
    assert "ashby: 1 known-open called closed" in body
    assert "lever: 1 of 2 known-closed missed" in body


def test_refusals_count_hosts_without_a_fixed_limit():
    body = _validation(
        _h(2, hosts={"a.test": {"system": "lever", "fixed": False, "refused": 1},
                     "w.test": {"system": "workday", "fixed": True, "refused": 1},
                     "ok.test": {"system": "lever", "fixed": False, "fetched": 3,
                                 "streak": 2, "listing": {"s1": {"streak": 1}}}}),
        _h(1, "skipped", hosts={"a.test": {"system": "lever", "refused": 1},
                                "b.test": {"extra_refused": 2}}))
    _in_order(body, "refused checks: 2 (pass: 0)", "a.test (lever)", "b.test")
    assert body.count("a.test") == 1 and "w.test" not in body and "ok.test" not in body
    # A validation outcome alone is not the measure.
    body = _validation(_h(0, "applied", _v("open", "unknown", outcome="refused")))
    assert "refused checks: 0 (pass: 0)" in body
    many = _validation(_h(0, hosts={f"h{n}.test": {"refused": 1} for n in range(11)}))
    assert "refused checks: 11" in many and "and 3 more hosts" in many


def test_the_projection_names_jobs_without_a_verdict():
    entry = {**_entry("2027-01-25"), "unknown": 4}
    quiet = {**_entry("2027-01-26"), "unknown": 0}
    body = "\n".join(_report(row=_row("report", projection={"days": [quiet],
                                                            "switch_on": entry})).tail)
    assert CAVEAT in body
    assert "2027-01-26: removed 10, hidden 20" in body
    assert "2027-01-26: removed 10, hidden 20, 0 without a verdict" not in body
    assert "Planned switch-on 2027-01-25: removed 10, hidden 20, 4 without a verdict" in body


def test_the_days_after_switch_on_are_compact():
    following = [{**_entry("2027-01-26", 5), "unknown": 1}, _entry("2027-01-27", 0),
                 _entry("2027-01-28", 1), _entry("2027-01-29")]
    row = _row("report", projection={**PROJECTION, "following": following})
    tail = _report(row=row).tail
    assert tail[-4:] == [
        "  - Days after switch-on, assuming switch-on on 2027-01-25:",
        "      2027-01-26: removed 10, hidden 20, 1 without a verdict"
        " (Proj 04: 1 removed, 4 hidden;"
        " Proj 03: 1 removed, 3 hidden; Proj 02: 1 removed, 2 hidden; and 2 more sources)",
        "      2027-01-27: removed 10, hidden 20",
        "      2027-01-28: removed 10, hidden 20 (Proj 00: 1 removed, 0 hidden)",
    ]
    alone = "\n".join(_report(row=_row("report", projection={"following": following})).tail)
    assert "Days after switch-on, assuming switch-on on the planned day:" in alone
    assert CAVEAT in alone


def test_report_alerts_stay_in_the_block():
    section = _report(row=_row("report", state="braked", counts={"alerts": ["brake_week"]}))
    assert section.lead == [] and section.subject(BASE) == BASE
    assert "Seven-day brake" in "\n".join(section.tail)


@pytest.mark.parametrize("row, text", [
    (None, "No per-job check run was recorded today."),
    (_row("report", state="running", report_day=4), "had not finished"),
])
def test_report_without_a_finished_run(row, text):
    body = "\n".join(_report(row=row, earlier_projection=(DAY - timedelta(days=1),
                                                          PROJECTION)).tail)
    assert text in body and "(no results yet)" in body
    assert "Complete days: 2 of 7" in body
    assert "(from the run of 2027-01-19):" in body and "Planned switch-on" in body
    empty = "\n".join(_report(row=row, history=[]).tail)
    assert "(none recorded)" in empty and "Complete days: 0 of 7" in empty
    assert CAVEAT not in empty


# --- sending ----------------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("mode", ["live", "hold", "report"])
def test_the_daily_run_loads_and_sends_the_section(monkeypatch, send, layout, mode):
    mail = _mail()
    _mode(monkeypatch, mode)
    asked = []

    def load(cur, m, day):
        asked.append((m, day))
        return mail.MailInputs(row=_row(m, counts={**COUNTS, "alerts": ["outage"]}),
                               names=NAMES, expired_today=11)

    monkeypatch.setattr(mail, "load_inputs", load)
    cur = _Cur()
    sent = send(cur, layout)
    assert asked == [(mode, DAY)]
    start = cur.log.index("SAVEPOINT job_check_mail")
    assert cur.log[start + 1:start + 4] == [
        "SET LOCAL statement_timeout = '15s'; SET LOCAL lock_timeout = '5s'",
        "ROLLBACK TO SAVEPOINT job_check_mail", "RELEASE SAVEPOINT job_check_mail"]
    assert ("New issues" in sent["text"]) == (layout == "split")
    if mode == "report":
        assert sent["subject"] == BASE and sent["text"].startswith(_todays(layout))
    else:
        assert sent["subject"].startswith("[ALERT: per-job check ")
        assert sent["text"].startswith(f"{BASE}\n\nALERTS:")
        assert "expired_at today): 11" in sent["text"]


@pytest.mark.parametrize("mode", ["live", "hold", "report"])
def test_a_failure_here_still_sends_the_mail(monkeypatch, send, mode):
    _mode(monkeypatch, mode)
    cur = _Cur(fail="FROM jobs")
    sent = send(cur)
    assert "ROLLBACK TO SAVEPOINT job_check_mail" in cur.log
    assert "could not be read" in sent["text"] and "Dup" in sent["text"]
    if mode == "report":
        assert sent["text"].startswith(_todays("split")) and sent["subject"] == BASE
    else:
        assert sent["subject"].startswith("[ALERT:")
        assert "expired_at today): 3" in sent["text"] and "Shelf-life" not in sent["text"]


def test_live_without_the_migration_alerts(monkeypatch, send):
    _mode(monkeypatch, "live", ready=False)
    sent = send(d7_counts=None)
    assert "results unavailable" in sent["subject"]


def test_an_unknown_mode_still_sends_the_mail(monkeypatch, send):
    _mode(monkeypatch, "typo")
    assert "results unavailable" in send()["subject"]


def test_the_preview_shows_the_section(monkeypatch, send):
    _mode(monkeypatch, "hold")
    body = ch.compose_crawl_health_body(_Cur(), day=DAY, now=NOW)
    assert body.startswith(f"{BASE}\n\nALERTS:")
