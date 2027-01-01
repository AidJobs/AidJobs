"""The per-job confirmation rule's part of the crawl-health mail against real PostgreSQL.
Runs where tests/test_crawl_ownership.py runs."""
import importlib
import itertools
from datetime import datetime, timedelta, timezone

import psycopg2
import pytest
from psycopg2.extras import Json, RealDictCursor

from app import crawl_health as ch
from contracts import d7, job_check_mode, job_check_run
from tests import job_check_fakes as fakes

# `db` and `schema` are its fixtures; pytest finds them by these names.
from tests.test_crawl_ownership import (  # noqa: F401
    PJC_MIGRATION,
    PJC_ROLLBACK,
    TEST_URL,
    _add_source,
    _sql,
    db,
    schema,
)

FORWARD = PJC_MIGRATION
ROLLBACK = PJC_ROLLBACK
NOW = datetime(2027, 1, 20, 1, 0, tzinfo=timezone.utc)
DAY = NOW.date()
BASE = f"AidJobs crawl health — {DAY.isoformat()} UTC"
D7_COUNTS = {"expired_today": 5, "unread_suppressed_open": 60}
SECRET = "job-id-never-shown"
_n = itertools.count()


def _mail():
    return importlib.import_module("app.job_check_mail")


def _migrated():
    return _sql("SELECT to_regclass('public.job_check_days') IS NOT NULL")[0][0]


@pytest.fixture
def bare(db):  # noqa: F811
    was = _migrated()
    _sql(ROLLBACK.read_text(encoding="utf-8"))
    _sql("DELETE FROM crawl_health_mail")
    job_check_mode.set_schema_ready_for_tests(None)
    yield
    _sql("DELETE FROM crawl_health_mail")
    if was:
        _sql(FORWARD.read_text(encoding="utf-8"))


@pytest.fixture
def migrated(db):  # noqa: F811
    was = _migrated()
    _sql(FORWARD.read_text(encoding="utf-8"))
    _sql("DELETE FROM job_check_days")
    _sql("DELETE FROM crawl_health_mail")
    job_check_mode.set_schema_ready_for_tests(None)
    yield
    _sql("DELETE FROM crawl_health_mail")
    if was:
        _sql("DELETE FROM job_check_days")
    else:
        _sql(ROLLBACK.read_text(encoding="utf-8"))


@pytest.fixture
def send(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    monkeypatch.setattr(ch, "utc_today", lambda: DAY)
    sent = {}
    monkeypatch.setattr(ch, "send_resend", lambda **kw: sent.update(kw) or 200)

    def run(mode, d7_counts=D7_COUNTS):
        monkeypatch.setattr(job_check_mode, "MODE", mode)
        _sql("DELETE FROM crawl_health_mail")
        sent.clear()
        conn = psycopg2.connect(TEST_URL)
        try:
            assert ch.run_crawl_health_once(conn, d7_counts=d7_counts)["delivery"] == "sent"
        finally:
            conn.close()
        assert _sql("SELECT delivery FROM crawl_health_mail") == [("sent",)]
        assert SECRET not in sent["text"]
        return dict(sent)

    return run


def _source(name, status="active", read_hours=None, url=None):
    source = _add_source(name, status=status, url=url)
    _sql("UPDATE sources SET created_at = %s, updated_at = %s, next_run_at = %s WHERE id = %s",
         (NOW - timedelta(days=90), NOW - timedelta(days=2), NOW + timedelta(days=1),
          source["id"]))
    if read_hours is not None:
        _crawl(source, read_hours)
    return source


def _crawl(source, hours, status="ok", valid=3, kind=None):
    _sql("INSERT INTO crawl_logs (source_id, status, valid_count, found, ran_at, run_kind)"
         " VALUES (%s, %s, %s, %s, %s, %s)",
         (source["id"], status, valid, valid, NOW - timedelta(hours=hours), kind))


def _job(source, hidden=False, **over):
    n = next(_n)
    row = {"source_id": source["id"], "org_name": source["org_name"], "title": f"Officer {n}",
           "canonical_hash": f"pjc-{n}", "apply_url": f"https://example.org/{n}",
           "status": "active"}
    if hidden:
        row.update(deleted_at=NOW, deleted_by="system",
                   deletion_reason=job_check_mode.HIDDEN_REASON)
    row.update(over)
    return str(_sql(f"INSERT INTO jobs ({', '.join(row)})"
                    f" VALUES ({', '.join(['%s'] * len(row))}) RETURNING id",
                    tuple(row.values()))[0][0])


def _day(mode="live", state="applied", day=DAY, counts=None, per_source=None, simulation=None,
         hosts=None, pending=None):
    _sql("INSERT INTO job_check_days (day, mode, state, started_at, checks_used, counts,"
         " per_source, pending, applied, simulation, hosts)"
         " VALUES (%s, %s, %s, %s, 12, %s, %s, %s, %s, %s, %s)",
         (day, mode, state, NOW - timedelta(minutes=50), Json(counts or {}),
          Json(per_source or {}), Json(pending if pending is not None else [{"id": SECRET}]),
          Json([{"id": SECRET}]),
          Json({"jobs": {SECRET: {}}, **(simulation or {})}), Json(hosts or {})))


def _load(mode):
    conn = psycopg2.connect(TEST_URL)
    try:
        conn.set_session(readonly=True)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            return _mail().load_inputs(cur, mode, DAY)
    finally:
        conn.close()


def test_unread_sources_on_postgresql(migrated):
    stale = _source("Stale", read_hours=100)
    _crawl(stale, 5, status="fail")
    _crawl(stale, 4, status="warn", valid=0)
    _crawl(stale, 3, kind="blank_desc_enrich")
    _job(stale)
    _job(stale)
    _job(stale, hidden=True)
    _job(stale, hidden=True, deadline="2020-01-01")
    _job(stale, hidden=True, status="expired")
    _job(stale, deleted_at=NOW, deleted_by="admin", deletion_reason="x")
    paused = _source("Paused", status="paused", read_hours=200)
    _job(paused, hidden=True)
    _job(_source("Never"))
    _job(_source("Fresh", read_hours=77))
    _job(_source("Gone", status="deleted"), hidden=True)
    _job(_source("Pending", status="pending_validation"))
    _job(_source("Closed"), status="expired")
    _source("Empty")

    inputs = _load("hold")
    assert inputs.still_hidden == 2
    assert _mail().unread_lines(inputs.reads, NOW) == [
        "Stale — 4 days unread, 2 at risk, 1 hidden, next crawl 2027-01-21",
        "Never — never read, 1 at risk, 0 hidden, next crawl 2027-01-21",
        "Paused (paused) — 8 days unread, 0 at risk, 1 hidden, weekly retry from 2027-01-25",
    ]


def test_lasting_pause_is_labelled_and_does_not_promise_a_weekly_retry(migrated, send):
    held = _source("Held", status="paused", read_hours=200)
    _sql("UPDATE sources SET lasting_pause = TRUE WHERE id = %s", (held["id"],))
    _job(held, hidden=True)
    paused = _source("Paused", status="paused", read_hours=200)
    _job(paused, hidden=True)
    inputs = _load("hold")
    lines = _mail().unread_lines(inputs.reads, NOW)
    assert "Held (lasting pause) — 8 days unread, 0 at risk, 1 hidden, no weekly retry" in lines
    paused_line = (
        "Paused (paused) — 8 days unread, 0 at risk, 1 hidden, weekly retry from 2027-01-25")
    assert paused_line in lines
    section = "\n".join(_mail().build_section("hold", inputs, NOW).lead)
    held_line = next(line for line in section.splitlines() if "Held (lasting pause)" in line)
    assert "no weekly retry" in held_line
    assert "weekly retry from" not in held_line and "weekly retry due" not in held_line
    body = send("hold")["text"]
    assert "Lasting pause:" in body and "Held" in body
    assert "Auto-paused sources:" in body and "Paused" in body


def test_report_without_the_migration_sends_todays_mail(bare, send):
    _job(_source("Alpha"))
    off = send("off")
    assert off["subject"] == BASE and "Shelf-life" in off["text"]
    assert send("report") == off


@pytest.mark.parametrize("split", [True, False])
def test_the_live_mail(migrated, send, monkeypatch, split):
    if not split:
        monkeypatch.setattr(ch, "_split_with_history", lambda cur, rows, now: None)
    source = _source("Alpha")
    _job(source)
    _job(source, hidden=True)
    _job(source, status="expired", expired_at=datetime.now(timezone.utc))
    _day(state="braked", counts={"checked": 12, "kept": 3, "waiting": 4, "still_hidden": 6,
                                 "alerts": ["brake_day"], "removals_proposed": 50,
                                 "brake_day": 40},
         per_source={source["id"]: {"system": "lever", "waiting": 4, "cant_tell": 6}})
    _day(day=DAY - timedelta(days=1), counts={"checked": 999})
    sent = send("live")
    assert sent["subject"] == f"[ALERT: per-job check daily brake] {BASE}"
    body = sent["text"]
    assert body.startswith(f"{BASE}\n\nALERTS:\n  - Daily brake: 50 jobs")
    assert ("New issues" in body) == split
    assert "Alpha — never read, 1 at risk, 1 hidden" in body
    assert "checked 12, kept 3" in body and "still hidden 1" in body and "999" not in body
    assert "Waiting by source: Alpha 4" in body
    assert "Alpha (lever) — 6 can't tell" in body
    assert "Expired (all reasons, expired_at today): 1" in body
    assert "Shelf-life" not in body and "Duplicate rate" in body


def test_live_with_no_row_and_with_a_running_row(migrated, send):
    _job(_source("Alpha"), hidden=True)
    sent = send("live", d7_counts=None)
    assert "no run today" in sent["subject"]
    assert "No results yet; still hidden 1" in sent["text"]
    assert "expired_at today): 0" in sent["text"]
    _day(state="running")
    sent = send("live")
    assert "run unfinished" in sent["subject"]
    assert "(started 00:10 UTC); 12 checks used so far" in sent["text"]


def test_the_hold_mail(migrated, send, monkeypatch):
    _job(_source("Alpha"), hidden=True)
    monkeypatch.setenv(job_check_mode.OVERRIDE_ENV, "1")
    sent = send("live")
    assert sent["subject"] == f"[ALERT: per-job check on hold] {BASE}"
    assert "Alpha — never read, 0 at risk, 1 hidden" in sent["text"]
    assert "On hold; still hidden 1" in sent["text"] and "Shelf-life" not in sent["text"]


def _report_day(source, day, number):
    entry = {"day": "2027-01-25", "removed": 2, "hidden": 3,
             "per_source": {source["id"]: {"removed": 2, "hidden": 3}}}
    later = {**entry, "day": "2027-01-26", "removed": 4, "hidden": 0, "per_source": {}}
    _day("report", day=day, counts={"checked": 8, "removed": 1},
         hosts={"jobs.example.org": {"system": "lever", "fixed": False, "refused": 1}},
         simulation={"report_day": number,
                     "validation": [{"id": SECRET, "source_id": source["id"],
                                     "system": "lever", "validated": True,
                                     "expected": "closed", "verdict": "closed",
                                     "outcome": "fetched", "reason": "gone"}],
                     "projection": {"days": [entry], "switch_on": entry,
                                    "following": [later]}})


def test_the_report_mail(migrated, send):
    source = _source("Alpha")
    _job(source)
    _report_day(source, DAY - timedelta(days=1), 1)
    _report_day(source, DAY, 2)
    _report_day(source, DAY + timedelta(days=1), 3)  # later than this mail: ignored
    off = send("off")
    sent = send("report")
    assert sent["subject"] == BASE
    assert sent["text"].startswith(off["text"] + "\nPer-job check, REPORT ONLY, day 2")
    assert "checked 8, kept 0, removed 1" in sent["text"]
    assert "Complete days: 2 of 7 (2027-01-19 to 2027-01-25, 5 days to come;" in sent["text"]
    assert "on validated systems: 1 of 1 (100%)" in sent["text"]  # the same job twice
    assert "refused checks: 1 (pass: 0)" in sent["text"]
    assert "jobs.example.org (lever)" in sent["text"]
    assert "Planned switch-on 2027-01-25: removed 2, hidden 3" in sent["text"]
    assert "Alpha: removed 2, hidden 3" in sent["text"]
    assert "2027-01-26: removed 4, hidden 0" in sent["text"]
    assert "Days after switch-on, assuming switch-on on 2027-01-25:" in sent["text"]

    _sql("DELETE FROM job_check_days WHERE day = %s", (DAY,))
    _day("report", state="skipped", counts={"skip_reason": "late"},
         simulation={"report_day": 2})
    body = send("report")["text"]
    assert "started too late" in body and "Complete days: 1 of 7" in body
    assert "(from the run of 2027-01-19):" in body


@pytest.mark.parametrize("mode", ["live", "hold", "report"])
def test_a_failed_query_keeps_the_claim_and_the_mail(migrated, send, monkeypatch, mode):
    _job(_source("Alpha"))
    monkeypatch.setattr(_mail(), "SOURCE_READS_SQL", "SELECT no_such_column FROM jobs")
    sent = send(mode)
    assert "could not be read" in sent["text"]
    assert "New issues" in sent["text"] and "Duplicate rate" in sent["text"]
    assert "expired_at today): 5" in sent["text"]


def test_live_without_the_migration_still_sends(bare, send):
    sent = send("live")
    assert "results unavailable" in sent["subject"]
    assert d7.format_d7_mail_lines()[0] not in sent["text"]


@pytest.mark.parametrize("mode", ["live", "hold", "report"])
def test_the_preview_works_read_only(migrated, monkeypatch, mode):
    _job(_source("Alpha"))
    _day("report" if mode == "report" else "live")
    monkeypatch.setattr(job_check_mode, "MODE", mode)
    conn = psycopg2.connect(TEST_URL)
    try:
        conn.set_session(readonly=True)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            body = ch.compose_crawl_health_body(cur, day=DAY, now=NOW)
    finally:
        conn.close()
    assert "Alpha — never read" in body and "could not be read" not in body


def test_the_shorter_timeout_ends_with_the_section(migrated, monkeypatch):
    mail = _mail()
    monkeypatch.setattr(job_check_mode, "MODE", "live")
    seen = []
    load = mail.load_inputs

    def spy(cur, mode, day):
        cur.execute("SHOW statement_timeout")
        seen.append(cur.fetchone()["statement_timeout"])
        return load(cur, mode, day)

    monkeypatch.setattr(mail, "load_inputs", spy)
    conn = psycopg2.connect(TEST_URL)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SET LOCAL statement_timeout = '50s'")
            assert ch.claim_utc_day(cur, DAY)
            mail.load_section(cur, day=DAY, now=NOW)
            cur.execute("SHOW statement_timeout")
            seen.append(cur.fetchone()["statement_timeout"])
            cur.execute("SELECT count(*) AS n FROM crawl_health_mail")
            assert cur.fetchone()["n"] == 1
    finally:
        conn.close()
    assert seen == ["15s", "50s"]


# --- from the real run's output ---------------------------------------------------------------


class _World:
    """Four healthy sources, each with a freshly seen job that can serve as a control."""

    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch
        self.clock = fakes.Clock(datetime(2027, 1, 5, 0, 1, tzinfo=timezone.utc))
        self.checker = fakes.Checker("unknown")
        self.control_answer = "open"
        self.healthy, self.controls, self.where = [], [], {}
        self.checker.fallback = lambda t: (
            self.control_answer if t.job_id in self.controls else None)
        for system in ("lever", "greenhouse", "ashby", "personio"):
            self.controls.append(self.job(self.source(f"Control {system}", system), 0))

    def source(self, name, system="workable", healthy=True):
        host = name.lower().replace(" ", "-") + ".test"
        source = _source(name, url=f"https://{host}/{system}")
        _sql("UPDATE sources SET next_run_at = %s, created_at = %s WHERE id = %s",
             (self.clock.now + timedelta(days=400), self.clock.now - timedelta(days=400),
              source["id"]))
        self.where[source["id"]] = (host, system)
        if healthy:
            self.healthy.append(source)
        return source

    def job(self, source, age=8, answer=None, **over):
        seen = self.clock.now - timedelta(days=age)
        job = _job(source, apply_url=fakes.url(*self.where[source["id"]], f"k{next(_n)}"),
                   last_seen_at=seen, created_at=seen - timedelta(days=5), **over)
        if answer:
            self.checker.answers[job] = answer
        return job

    def crawl(self, source, at=None, counted=False, expired=0):
        _sql("INSERT INTO crawl_logs (source_id, ran_at, status, message, found, valid_count,"
             " observed, counted, expired) VALUES (%s, %s, 'ok', 'Found 5 jobs', 5, 5, 0,"
             " %s, %s)", (source["id"], at or self.clock.now - timedelta(hours=3), counted,
                          expired))

    def run(self, mode="live", crawl=True, **kw):
        if crawl:
            for source in self.healthy:
                self.crawl(source)
            _sql("UPDATE jobs SET last_seen_at = %s WHERE id = ANY(%s::uuid[])",
                 (self.clock.now - timedelta(hours=3), self.controls))
        return job_check_run.run_day(
            lambda: psycopg2.connect(TEST_URL), mode=mode, clock=self.clock,
            checker=self.checker, sleep=lambda s: None,
            mail_deadline=self.clock.now + timedelta(hours=1), **kw)["state"]

    def next_day(self):
        self.clock.advance(days=1)

    def mail(self, mode="live"):
        """(subject alert, text of the section)."""
        self.monkeypatch.setattr(job_check_mode, "MODE", mode)
        conn = psycopg2.connect(TEST_URL)
        try:
            conn.set_session(readonly=True)
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                section = _mail().load_section(
                    cur, day=self.clock.now.date(), now=self.clock.now + timedelta(hours=1))
        finally:
            conn.close()
        return section.subject_alert, "\n".join(section.lead + section.tail)


@pytest.fixture
def world(migrated, monkeypatch):
    fakes.install(monkeypatch)
    return _World(monkeypatch)


def test_real_live_days(world):
    source = world.source("Alpha")
    world.job(source, 20, hidden=True, deleted_at=world.clock.now - timedelta(days=5))

    assert world.run(mail_gone=True) == "skipped"
    alert, body = world.mail()
    assert alert == "per-job check run too late" and "waiting 0, still hidden 1" in body

    world.next_day()
    assert world.run(crawl=False) == "skipped"
    alert, body = world.mail()
    assert alert == "per-job check outage" and "too few crawls in 24 hours" in body
    assert "waiting 0, still hidden 1" in body

    world.next_day()
    world.job(source, 8, "open")
    world.job(source, 8, "closed")
    world.job(source, 20)
    assert world.run() == "applied"
    alert, body = world.mail()
    assert alert is None
    assert ("checked 4, kept 1, removed 1, hidden 1, restored 0, can't tell 2,"
            " can't tell without fetch 0, waiting 0, still hidden 2") in body

    world.next_day()
    stale = world.source("Stale", healthy=False)
    world.crawl(stale, world.clock.now - timedelta(days=5))
    world.job(stale, 20)
    assert world.run() == "applied"
    alert, body = world.mail()
    assert alert is None and "1 job spared" in body and "(Stale 1)" in body
    assert "Stale — 5 days unread, 1 at risk" in body

    world.next_day()
    _day(day=world.clock.now.date() - timedelta(days=5), counts={"removed": 80})
    world.job(source, 8, "closed")
    assert world.run() == "braked"
    alert, body = world.mail()
    assert alert == "per-job check seven-day brake"
    assert ("Seven-day brake: 1 jobs to remove or hide today, 83 counted over seven days"
            " including today's, limit 80.") in body


@pytest.mark.parametrize("code, label, text", [
    ("network", "network failures", "Network failures on 3 checks."),
    ("controls", "control checks failed", "Control checks: 0 of 3 recently seen jobs"),
])
def test_real_discarded_days_are_not_called_a_brake(world, code, label, text):
    for system in ("lever", "workable", "ashby"):
        world.job(world.source(f"Due {system}", system), 20)
    if code == "network":
        world.checker.default = "network"
    else:
        world.control_answer = "unknown"
    assert world.run() == "braked"
    alert, body = world.mail()
    assert alert == f"per-job check {label}"
    assert text in body and "(3 discarded)" in body and "Brake" not in body


def test_real_report_days(world):
    source = world.source("Alpha")
    world.job(source, 8, "closed")
    world.job(source, 20)
    world.job(world.source("Refuser"), 8, "refused")
    gone = world.clock.now - timedelta(days=3)
    world.crawl(source, gone - timedelta(minutes=2), counted=True, expired=1)
    world.job(source, 6, "closed", status="expired", expired_at=gone)

    assert world.run("report", mail_gone=True) == "skipped"
    alert, body = world.mail("report")
    assert alert is None and "started too late" in body and "still hidden" not in body
    assert "Complete days: 0 of 7" in body

    world.next_day()
    assert world.run("report") == "applied"
    body = world.mail("report")[1]
    assert "REPORT ONLY, day 1 " in body
    assert "removed 1, hidden 1" in body and "still hidden 1" in body
    assert "Complete days: 1 of 7 (2027-01-06 to 2027-01-12, 6 days to come;" in body
    assert "Known-open jobs called closed: 0 of 4" in body
    assert "on validated systems: 1 of 1 (100%)" in body
    assert "refused checks: 1 (pass: 0)" in body and "refuser.test (workable)" in body
    assert "ignoring caps, guard and brake" in body
    assert "2027-01-07: removed 1, hidden 1" in body and "Alpha: removed 1, hidden 1" in body
    assert "Planned switch-on " in body
    assert "Days after switch-on, assuming switch-on on 2027-01-13:" in body
    assert "2027-01-14:" in body and "2027-01-15:" in body and "2027-01-16:" in body

    world.next_day()
    assert world.run("report") == "applied"
    body = world.mail("report")[1]
    assert "Complete days: 2 of 7" in body
    # The same few samples come round again and still count once.
    assert "Known-open jobs called closed: 0 of 4" in body
    assert "on validated systems: 1 of 1 (100%)" in body
    assert "refused checks: 1 (pass: 0)" in body


def test_internal_errors_from_stored_checks(migrated, send):
    source = _source("Alpha")
    _job(source)
    _day(counts={"checked": 2, "alerts": []},
         pending=[{"id": SECRET, "verdict": "unknown", "reason": "internal_error"},
                  {"id": SECRET, "verdict": "internal_error", "reason": "x"}])
    sent = send("live")
    assert sent["subject"] == BASE
    assert "2 checks ended with an internal error" in sent["text"]
    _sql("DELETE FROM job_check_days")
    _day("report", counts={"checked": 1},
         simulation={"report_day": 1,
                     "validation": [{"id": SECRET, "verdict": "unknown",
                                     "reason": "internal_error", "expected": "open"}]})
    sent = send("report")
    assert sent["subject"] == BASE
    assert "1 check ended with an internal error" in sent["text"]
