"""The daily run of the per-job confirmation rule (contract §6; plan section 8).

One run per UTC day, recorded in job_check_days. Each verdict is stored in `pending` as
soon as it is known, in its own short transaction, so no transaction is open during a
fetch and a run resumed the same day reuses them. The day's changes are written once, in
one transaction guarded by the row's state and this runner's token.

In report mode only job_check_days is written. The one exception is the crawl_locks row
taken while a Sites engine host is checked, which plan section 8.4 requires for safety.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import threading
import time
import traceback
import uuid
from collections import Counter, deque
from datetime import datetime, timedelta

from contracts import job_check, job_check_lock, job_check_report, job_check_select
from contracts import job_check_rules as rules
from contracts.job_check_hosts import Hosts
from contracts.job_check_mode import HIDDEN_REASON, LIVE, REPORT
from contracts.job_check_trial_ids import TRIAL_JOB_IDS

logger = logging.getLogger(__name__)

POLL_SECONDS = 0.25
# A single check still running after this is abandoned and fetching ends for the day.
CHECK_HARD_LIMIT_SECONDS = 240
LOCK_RETRY_SECONDS = 2.0
MAX_FAILURES = 5
MAX_CHECKER_ERRORS = 5
LINK_STATUSES = ("ok", "hard_404", "soft_404", "inconclusive")
# A check refused by a shared host-group budget waits for the window and is tried again.
BUDGET_REASON = "group_budget"
BUDGET_WAIT_SECONDS = 30
BUDGET_RETRIES = 3  # in a row for one group
BUDGET_WAIT_TOTAL_SECONDS = 900
_DEFER = "defer"

_TIMEOUTS = ("SET LOCAL statement_timeout = '30s'; SET LOCAL lock_timeout = '5s';"
             " SET LOCAL idle_in_transaction_session_timeout = '60s'")
_OWNED = "day = %(day)s AND state = 'running' AND counts ->> 'runner' = %(runner)s"


class Interrupted(Exception):
    """Stop, lease loss, another runner, or the end of the UTC day."""


class CheckHung(Exception):
    pass


def _now():
    return datetime.now(rules.UTC)


def call_checker(checker, target, session, plan, may_continue):
    """Run one check on a daemon thread, so a stop never waits for a slow host."""
    box = {}
    done = threading.Event()

    def work():
        try:
            box["result"] = checker(target, session, plan=plan)
        except BaseException as exc:  # handed to the caller
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=work, name="job-check", daemon=True).start()
    started = time.monotonic()
    while not done.wait(POLL_SECONDS):
        if not may_continue():
            raise Interrupted()
        if time.monotonic() - started > CHECK_HARD_LIMIT_SECONDS:
            raise CheckHung()
    if "error" in box:
        raise box["error"]
    return box["result"]


def _j(value) -> str:
    return json.dumps(value, separators=(",", ":"))


def _group(item) -> str:
    return item.plan.group or item.plan.host


def _outcome(state, **kw) -> dict:
    out = {"state": state, "left": False, "error": False, "expired_ids": [],
           "hidden_ids": [], "restored_ids": [], "progress": 0}
    out.update(kw)
    return out


# --- writes ---------------------------------------------------------------------------------

_SET = {
    rules.CONFIRM: "last_confirmed_at = %(at)s",
    rules.RESTORE: ("last_confirmed_at = %(at)s, deleted_at = NULL, deleted_by = NULL,"
                    " deletion_reason = NULL"),
    rules.HIDE: "deleted_at = %(at)s, deleted_by = 'system', deletion_reason = %(marker)s",
    rules.EXPIRE: "status = 'expired', expired_at = %(at)s",
}
_CLEAR = ", deleted_at = NULL, deleted_by = NULL, deletion_reason = NULL"


def _write_sql(action, hidden: bool) -> str:
    sets = "last_checked_at = %(at)s, link_status = %(link)s"
    if action:
        sets += ", " + _SET[action]
        if action == rules.EXPIRE and hidden:
            sets += _CLEAR
    scope = job_check_select.HIDDEN_SQL if hidden else job_check_select.OPEN_SQL
    return f"""
        UPDATE jobs j SET {sets}
        FROM sources s
        WHERE j.id = %(id)s::uuid AND s.id = j.source_id AND j.source_id = %(source)s::uuid
          AND {job_check_select.LIVE_SOURCE_SQL} AND {scope}
          AND COALESCE(j.apply_url, '') = %(url)s
          AND {job_check_select.SEEN_SQL} = %(seen)s
        RETURNING j.id
    """


def _after(job, action, at, link) -> dict:
    after = dict(job.row, last_checked_at=rules.iso(at), link_status=link)
    cleared = dict(deleted_at=None, deleted_by=None, deletion_reason=None)
    if action == rules.CONFIRM:
        after["last_confirmed_at"] = rules.iso(at)
    elif action == rules.RESTORE:
        after.update(cleared, last_confirmed_at=rules.iso(at))
    elif action == rules.HIDE:
        after.update(deleted_at=rules.iso(at), deleted_by="system",
                     deletion_reason=HIDDEN_REASON)
    elif action == rules.EXPIRE:
        after.update(status="expired", expired_at=rules.iso(at))
        if job.hidden:
            after.update(cleared)
    return after


def _link(verdict, link) -> str:
    if link in LINK_STATUSES:
        return link
    return {job_check.OPEN: "ok", job_check.CLOSED: "soft_404"}.get(verdict, "inconclusive")


# --- the run --------------------------------------------------------------------------------


class _Run:
    def __init__(self, connect, mode, clock, checker, may_continue, mail_deadline, mail_gone,
                 allowances, sleep):
        self.connect = connect
        self.conn = None
        self.mode = mode
        self.clock = clock
        self.checker = checker
        self.may_continue = may_continue
        self.mail_deadline = rules.utc(mail_deadline)
        self.mail_gone = mail_gone
        self.allowances = allowances
        self.sleep = sleep
        self.runner = uuid.uuid4().hex
        self.started = self.now()
        self.day = self.started.date()
        self.owned = False
        self.progress = 0
        self.counts = rules.empty_counts()
        self.pending: list[dict] = []
        self.used = 0
        self.per_source_used: dict[str, int] = {}
        self.locks: dict[str, tuple] = {}
        self.blocked: dict[str, str] = {}
        self.alerts: set[str] = set()
        self.hung = False
        self.errors_in_row = 0
        self.simulation: dict = {}
        self.sim_state: dict = {}
        self.session = None
        self.unplanned: list = []
        self.busy: set[str] = set()
        self.budget_misses: Counter = Counter()
        self.budget_spent: set[str] = set()
        self.waited = 0.0

    def now(self):
        return rules.utc(self.clock())

    # -- database
    @contextlib.contextmanager
    def tx(self):
        if self.conn is None or self.conn.closed:
            self.conn = self.connect()
        cur = self.conn.cursor()
        try:
            cur.execute(_TIMEOUTS)
            yield cur
            self.conn.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                self.conn.rollback()
            raise
        finally:
            with contextlib.suppress(Exception):
                cur.close()

    def close(self):
        if self.conn is not None:
            with contextlib.suppress(Exception):
                self.conn.close()

    def _key(self, **kw):
        return dict(kw, day=self.day, runner=self.runner)

    def _save(self, cur, sets: str, **params):
        cur.execute(f"UPDATE job_check_days SET {sets} WHERE {_OWNED}", self._key(**params))
        if cur.rowcount != 1:
            raise Interrupted()

    def _still_going(self):
        if not self.may_continue() or self.now().date() != self.day:
            raise Interrupted()

    # -- start
    def claim(self):
        """None when this runner owns today's row, else the outcome to return."""
        self._still_going()
        with self.tx() as cur:
            cur.execute("SELECT 1 FROM crawl_health_mail WHERE attempted_on = %s", (self.day,))
            if cur.fetchone() is not None:
                self.mail_gone = True
            if self.mail_deadline is not None and self.started >= self.mail_deadline:
                self.mail_gone = True
            cur.execute("DELETE FROM job_check_days WHERE day < %s",
                        (self.day - timedelta(days=rules.RETENTION_DAYS),))
            self.counts["runner"] = self.runner
            if self.mail_gone:
                skipped = dict(rules.empty_counts(), skip_reason="late", alerts=["late"])
                cur.execute(
                    "INSERT INTO job_check_days (day, mode, state, started_at, finished_at,"
                    " counts) VALUES (%s, %s, 'skipped', %s, %s, %s)"
                    " ON CONFLICT (day) DO NOTHING RETURNING day",
                    (self.day, self.mode, self.started, self.started, _j(skipped)))
            else:
                cur.execute(
                    "INSERT INTO job_check_days (day, mode, started_at, counts)"
                    " VALUES (%s, %s, %s, %s) ON CONFLICT (day) DO NOTHING RETURNING day",
                    (self.day, self.mode, self.started, _j(self.counts)))
            fresh = cur.fetchone() is not None
            if fresh and self.mail_gone:
                return _outcome("skipped")
            if not fresh:
                cur.execute(
                    "SELECT mode, state, started_at, checks_used, counts, hosts, pending,"
                    " simulation FROM job_check_days WHERE day = %s FOR UPDATE", (self.day,))
                mode, state, started, used, counts, hosts, pending, sim = cur.fetchone()
                if state != "running" or mode != self.mode:
                    return _outcome(state)
                self.started = rules.utc(started)
                self.used = used
                self.counts.update(counts)
                self.counts["runner"] = self.runner
                self.pending = list(pending)
                self.simulation = dict(sim)
                self.today_hosts = hosts
                cur.execute("UPDATE job_check_days SET counts = %s WHERE day = %s",
                            (_j(self.counts), self.day))
            else:
                self.today_hosts = {}
        self.owned = True
        return None

    def load(self):
        now = self.now()
        with self.tx() as cur:
            self.real = job_check_select.load_jobs(cur, now)
            self.sources = job_check_select.load_sources(cur, now)
            gate = job_check_select.outage_gate(cur, now, jobs=self.real,
                                                sources=self.sources)
            cur.execute(
                "SELECT hosts FROM job_check_days WHERE mode = %s AND day < %s"
                " AND state IN ('applied', 'braked') ORDER BY day DESC LIMIT 1",
                (self.mode, self.day))
            row = cur.fetchone()
            prior_hosts = row[0] if row else {}
            cur.execute(
                "SELECT COALESCE(SUM(COALESCE((counts ->> 'removed')::int, 0)"
                " + COALESCE((counts ->> 'hidden')::int, 0)"
                " - COALESCE((counts ->> 'allowance_removals')::int, 0)), 0)"
                " FROM job_check_days WHERE mode = %s AND day >= %s AND day < %s",
                (self.mode, self.day - timedelta(days=6), self.day))
            self.prior_week = int(cur.fetchone()[0])
            if self.mode == REPORT:
                self.sim_state = job_check_report.carry(
                    self.real, job_check_report.load_state(cur, self.day))
                self.simulation["report_day"] = job_check_report.report_day(cur, self.day)
                self.simulation.setdefault("validation", [])
                self.used_validation = job_check_report.used_validation_ids(cur, self.day)
        self.counts.update(gate=gate["numbers"], outage_reasons=gate["reasons"])
        self.jobs = (job_check_report.overlay(self.real, self.sim_state)
                     if self.mode == REPORT else self.real)
        self.limits = rules.limits_for(sum(not j.hidden for j in self.jobs))
        self.counts.update(self.limits._asdict())
        self.counts["still_hidden"] = sum(j.hidden for j in self.jobs)
        self.hosts = Hosts(prior_hosts, self.today_hosts)
        return gate

    def skip(self, reason):
        self.counts.pop("runner", None)
        self.counts.update(skip_reason=reason, alerts=[reason])
        with self.tx() as cur:
            self._save(cur, "state = 'skipped', finished_at = %(at)s, counts = %(c)s",
                       at=self.now(), c=_j(self.counts))
        return _outcome("skipped")

    # -- fetching
    def fetch_until(self):
        until = self.started + rules.RUN_LIMIT
        if self.mail_deadline is not None:
            until = min(until, self.mail_deadline - rules.MAIL_MARGIN)
        return until

    def out_of_time(self) -> bool:
        return self.mail_gone or self.hung or self.now() >= self.fetch_until()

    def fetch(self, item):
        """A CheckResult, or None when the checker itself failed."""
        self._still_going()
        checker = self.checker or job_check.check_job
        try:
            result = call_checker(checker, item.target, self.session, item.plan,
                                  self.may_continue)
        except Interrupted:
            raise
        except CheckHung:
            logger.error("[job_check] a check on %s hung; fetching ends for today",
                         item.plan.host)
            self.hung = True
            return None
        except Exception as exc:
            self.errors_in_row += 1
            logger.warning("[job_check] checker failed on job %s (%s)", item.job.id,
                           type(exc).__name__)
            if self.errors_in_row >= MAX_CHECKER_ERRORS:
                raise
            return None
        self.errors_in_row = 0
        return result

    def _entry(self, item, result) -> dict:
        fetched = rules.attempted(result.outcome, result.fetched)
        verdict = result.verdict
        if verdict not in (job_check.OPEN, job_check.CLOSED, job_check.UNKNOWN):
            verdict = job_check.UNKNOWN
        if result.outcome in (job_check.REFUSED, job_check.NETWORK, job_check.ERROR):
            verdict = job_check.UNKNOWN
        return {"id": item.job.id, "source_id": item.job.source_id, "verdict": verdict,
                "outcome": result.outcome, "reason": str(result.reason or "")[:80],
                "url": item.job.apply_url, "at": rules.iso(self.now()), "fetched": fetched,
                "was_hidden": item.job.hidden, "system": item.plan.system,
                "validated": bool(item.plan.validated),
                "host": item.plan.host, "link_status": _link(verdict, result.link_status),
                "seen": rules.iso(item.job.seen_at)}

    def _count(self, entry):
        if entry["fetched"]:
            sid = entry["source_id"]
            self.per_source_used[sid] = self.per_source_used.get(sid, 0) + 1

    def record(self, item, result, *, store=True):
        entry = self._entry(item, result)
        if store:
            self._count(entry)
            if entry["fetched"]:
                self.used += 1
                self.hosts.reset.add(item.job.id)
            self.hosts.note(item.plan.host, entry["outcome"], entry["fetched"], item.plan)
            if item.plan.needs_lock and entry["fetched"]:
                lock = self.hosts.lock(item)
                lock["checked_at"] = entry["at"]
                if entry["outcome"] == job_check.REFUSED:
                    lock["refused_at"] = entry["at"]
            with self.tx() as cur:
                self._save(cur, "pending = pending || %(e)s::jsonb, checks_used = %(u)s,"
                           " hosts = %(h)s", e=_j([entry]), u=self.used,
                           h=_j(self.hosts.today))
            self.progress += 1
        self.pending.append(entry)
        return entry

    def _no_fetch(self, item, reason):
        self.record(item, job_check.CheckResult(
            verdict=job_check.UNKNOWN, outcome=job_check.NO_FETCH, reason=reason,
            link_status="inconclusive", fetched=False), store=False)

    def _take_lock(self, item) -> bool:
        sid = item.job.source_id
        if sid in self.locks:
            return True
        if sid in self.blocked:
            return False
        self._release_locks()
        with self.tx() as cur:
            locked_at, why = job_check_lock.take(cur, sid, self.now())
            if why:
                self.conn.rollback()
        if why:
            self.blocked[sid] = why
            self.hosts.lock(item)["outcome"] = why
            return False
        self.locks[sid] = (locked_at, item)
        return True

    def _release_locks(self, finished=True):
        for sid, (locked_at, item) in list(self.locks.items()):
            try:
                with self.tx() as cur:
                    job_check_lock.release(cur, sid, locked_at)
            except Exception as exc:
                logger.warning("[job_check] lock not released (%s); it expires by itself",
                               type(exc).__name__)
            del self.locks[sid]
            if finished:
                self.hosts.lock(item)["outcome"] = "done"

    def _limited(self, item, day_number, reason):
        if day_number >= rules.LIMITED_FROM_DAY:
            self._no_fetch(item, reason)

    def check_all(self):
        now = self.now()
        copies = job_check_select.copies_by_source(self.jobs, now)
        done = {e["id"] for e in self.pending}
        self.due = {}
        queue = []
        for job in self.jobs:
            if not rules.is_due(job, self.day):
                continue
            src = self.sources[job.source_id]
            item, copy = rules.try_plan_copy(job, copies, now,
                                             src.read_within(now, rules.READ_RECENTLY))
            if item is None:
                self.unplanned.append(job)
                continue
            self.due[job.id] = item
            if job.id in done:
                continue
            if copy:
                self.record(item, job_check.superseded_result(), store=False)
            elif not item.plan.fetch:
                self.record(item, job_check.no_fetch_result(item.plan), store=False)
            else:
                queue.append(item)
        for entry in self.pending:
            if entry["id"] in done:
                self._count(entry)
                item = self.due.get(entry["id"])
                self.hosts.note(entry.get("host", ""), entry["outcome"], entry["fetched"],
                                item.plan if item else None)
                if entry["fetched"]:
                    self.hosts.reset.add(entry["id"])
        order = rules.check_order(queue)
        # A locked source's checks run together, so its lock is held briefly.
        grouped, seen = [], set()
        for item in order:
            if not item.plan.needs_lock:
                grouped.append(item)
            elif item.job.source_id not in seen:
                seen.add(item.job.source_id)
                grouped.extend(i for i in order if i.plan.needs_lock
                               and i.job.source_id == item.job.source_id)
        try:
            self._work(grouped)
        except BaseException:
            self._release_locks(finished=False)
            raise
        self._release_locks()

    def _work(self, items):
        """Check in order. A group out of budget moves behind the others and waits."""
        queue = deque(items)
        deferred: dict[str, list] = {}
        ready: dict[str, datetime] = {}
        while True:
            while queue:
                item = queue.popleft()
                if self.locks and item.job.source_id not in self.locks:
                    self._release_locks()
                self._still_going()
                group = _group(item)
                if group in deferred:
                    deferred[group].append(item)
                elif self.check_one(item) == _DEFER:
                    deferred[group] = [item]
                    ready[group] = self.now() + timedelta(seconds=BUDGET_WAIT_SECONDS)
            if not deferred:
                return
            self._release_locks()
            group = min(deferred, key=lambda g: ready[g])
            wait = max(0.0, (ready[group] - self.now()).total_seconds())
            if self.waited + wait > BUDGET_WAIT_TOTAL_SECONDS:
                self.budget_spent.add(group)
            elif self.now() + timedelta(seconds=wait) >= self.fetch_until():
                # Spent, not dropped: checks that need no fetch still run.
                self.alerts.add("time_limit")
                self.budget_spent.add(group)
            else:
                self._pause(wait)
            queue.extend(deferred.pop(group))

    def _pause(self, seconds):
        self.waited += seconds
        while seconds > 0:
            self._still_going()
            step = min(1.0, seconds)
            self.sleep(step)
            seconds -= step

    def check_one(self, item):
        host, sid, plan = item.plan.host, item.job.source_id, item.plan
        src = self.sources[sid]
        if self.out_of_time():
            self.alerts.add("time_limit")
            return
        if (self.used >= self.limits.cap
                or self.per_source_used.get(sid, 0) >= self.limits.source_cap):
            self.alerts.add("cap")
            return
        if src.refused:
            self._limited(item, self.hosts.note_listing(host, src, plan), "listing_refused")
            return
        streak = self.hosts.streak(host, src)
        if self.hosts.refused_today(host):
            self._limited(item, streak + 1, "host_refused")
            return
        if streak + 1 >= rules.LIMITED_FROM_DAY and self.hosts.probe_failed(host):
            self._no_fetch(item, "host_refused")
            return
        if plan.fixed_limit and self.hosts.used(host) >= plan.fixed_limit:
            self._limited(item, self.hosts.hold_back(item), "held_back")
            return
        group = _group(item)
        if group in self.budget_spent:
            return
        if plan.needs_lock and not self._take_lock(item):
            self._limited(item, self.hosts.hold_back(item), "held_back")
            return
        result = self.fetch(item)
        if result is None:
            if self.hung:
                self.alerts.add("time_limit")
            return
        if result.outcome == job_check.OWN_LIMIT:
            if result.reason != BUDGET_REASON or plan.needs_lock:
                return
            self.budget_misses[group] += 1
            if self.budget_misses[group] > BUDGET_RETRIES:
                self.budget_spent.add(group)
                return
            return _DEFER
        self.budget_misses[group] = 0
        self.record(item, result)

    # -- deciding
    def _judge(self, job, entry):
        """(action, guarded) for a stored verdict on the job as it is now."""
        if entry.get("reason") == rules.INTERNAL_ERROR:
            return False, None, False
        if (job is None or job.source_id in self.busy
                or job.source_id != entry["source_id"]
                or job.apply_url != entry["url"] or job.hidden != entry["was_hidden"]
                or entry.get("seen", rules.iso(job.seen_at)) != rules.iso(job.seen_at)
                or not rules.is_due(job, self.day)):
            return False, None, False
        action, needs_guard = rules.decide(job, entry["verdict"], self.day)
        if needs_guard:
            src = self.sources[job.source_id]
            if src.uses_listing_guard and not rules.guard_allows(
                    job.seen_at, src.attempt_at, self.now(),
                    long_window=src.long_window):
                return True, None, True
        return True, action, False

    def _controls(self):
        stored = self.counts.setdefault("controls", [])
        tried = {c["host"] for c in stored}
        now = self.now()
        until = now + rules.CONTROLS_LIMIT
        if self.mail_deadline is not None and not self.mail_gone:
            until = min(until, self.mail_deadline - rules.CONTROLS_MARGIN)
        pool = []
        for job in self.real:
            if job.hidden or now - job.seen_at > timedelta(days=1):
                continue
            src = self.sources[job.source_id]
            if src.status != "active" or src.refused:
                continue
            item = rules.try_plan(job, True)
            if item is None:
                continue
            plan = item.plan
            if (not plan.validated or not plan.fetch or plan.fixed_limit or plan.needs_lock
                    or plan.system in job_check.FIXED_HOST_LIMITS
                    or self.hosts.refused_today(plan.host)
                    or self.hosts.prior_streak(plan.host)):
                continue
            pool.append(item)
        pool.sort(key=lambda i: hashlib.sha1(f"{self.day}{i.job.id}".encode()).hexdigest())
        # Prefer different systems, then any other host.
        systems = {c.get("system") for c in stored}
        spare = 3
        for distinct in (True, False):
            for item in pool:
                if len(stored) >= rules.CONTROLS:
                    return
                host = item.plan.host
                if host in tried or (distinct and item.plan.system in systems):
                    continue
                if self.now() >= until:
                    if sum(c["verdict"] == job_check.OPEN for c in stored) < (
                            rules.CONTROLS_NEEDED):
                        self.alerts.add("time_limit")
                    return
                tried.add(host)
                result = self.fetch(item)
                if result is None or result.outcome == job_check.OWN_LIMIT:
                    spare -= 1
                    if self.hung or spare < 0:
                        return
                    continue
                systems.add(item.plan.system)
                stored.append({"id": item.job.id, "host": host, "system": item.plan.system,
                               "verdict": result.verdict, "outcome": result.outcome})
                if result.outcome == job_check.REFUSED:
                    self._extra_refusal(item)
                with self.tx() as cur:
                    self._save(cur, "counts = %(c)s, hosts = %(h)s", c=_j(self.counts),
                               h=_j(self.hosts.today))

    def _extra_refusal(self, item):
        """A refusal on a control or validation fetch: reported, outside the streaks."""
        e = self.hosts.entry(item.plan.host, item.plan)
        e["extra_refused"] = e.get("extra_refused", 0) + 1

    def _validate(self):
        if self.simulation["report_day"] > job_check_report.VALIDATION_DAYS:
            return
        done = self.simulation["validation"]
        if self.out_of_time():
            return
        with self.tx() as cur:
            samples = job_check_report.validation_candidates(
                cur, self.now(), exclude=TRIAL_JOB_IDS | {c["id"] for c in done},
                used=self.used_validation, jobs=self.real, sources=self.sources)
        for expected, item in samples:
            if sum(c["expected"] == expected for c in done) >= (
                    job_check_report.VALIDATION_PER_KIND):
                continue
            if self.out_of_time():
                self.alerts.add("time_limit")
                return
            e = self.hosts.today.get(item.plan.host) or {}
            if e.get("refused") or e.get("extra_refused"):
                continue
            result = self.fetch(item)
            if result is None or result.outcome == job_check.OWN_LIMIT:
                continue
            if result.outcome == job_check.REFUSED:
                self._extra_refusal(item)
            done.append({"id": item.job.id, "source_id": item.job.source_id,
                         "system": item.plan.system, "validated": bool(item.plan.validated),
                         "expected": expected, "verdict": result.verdict,
                         "outcome": result.outcome, "reason": str(result.reason or "")[:80]})
            self.progress += 1
            with self.tx() as cur:
                self._save(cur, "simulation = %(s)s, hosts = %(h)s", s=_j(self.simulation),
                           h=_j(self.hosts.today))

    def _lock_rows(self, cur, ids):
        now = self.now()
        locked = {j.id: j for j in job_check_select.load_jobs(cur, now, ids=ids, lock=True)}
        missing = [i for i in ids if i not in locked]
        if missing:
            busy = [j.id for j in job_check_select.load_jobs(cur, now, ids=missing)]
            if busy:
                self.sleep(LOCK_RETRY_SECONDS)
                for j in job_check_select.load_jobs(cur, now, ids=busy, lock=True):
                    locked[j.id] = j
        return locked

    def finish(self):
        current = {j.id: j for j in self.jobs}
        fetched = [(e["outcome"], e.get("system")) for e in self.pending if e["fetched"]]
        self.counts["network_failures"] = sum(o == job_check.NETWORK for o, _ in fetched)
        discard = []
        if rules.network_outage(fetched):
            discard.append("network")
        elif any(self._judge(current.get(e["id"]), e)[1] in rules.REMOVALS
                 for e in self.pending):
            self._controls()
            controls = self.counts.get("controls", [])
            self.counts["controls_fetched"] = len(controls)
            self.counts["controls_open"] = sum(c["verdict"] == job_check.OPEN
                                               for c in controls)
            if self.counts["controls_open"] < rules.CONTROLS_NEEDED:
                discard.append("controls")
        if self.mode == REPORT:
            self._validate()
        self._still_going()
        with self.tx() as cur:
            cur.execute(f"SELECT 1 FROM job_check_days WHERE {_OWNED} FOR UPDATE", self._key())
            if cur.fetchone() is None or self.now().date() != self.day:
                raise Interrupted()
            if self.mode == LIVE and self.pending:
                current = self._lock_rows(cur, [e["id"] for e in self.pending])
                self.sources = job_check_select.load_sources(cur, self.now())
            # A crawl may be about to record a sighting: leave its jobs for tomorrow.
            self.busy = job_check_select.busy_sources(
                cur, [e["source_id"] for e in self.pending], self.now())
            judged = [(e, current.get(e["id"]), *self._judge(current.get(e["id"]), e))
                      for e in self.pending]
            removals = [e["source_id"] for e, _j_, ok, action, _g in judged
                        if ok and action in rules.REMOVALS]
            allowance = rules.allowance_for(self.day, self.allowances)
            brake = rules.judge_brake(removals, self.prior_week, self.limits, allowance)
            if not discard:
                discard = list(brake.alerts)
            if not brake.allowance_removals:
                allowance = None
            out = self._apply(cur, judged, bool(discard), allowance)
            self.alerts.update(discard)
            self.counts.update(removals_proposed=len(removals),
                               week_removals=brake.week_removals)
            if self.counts["guarded"]:
                self.alerts.add("guarded")
            self.counts["alerts"] = [a for a in rules.ALERTS if a in self.alerts]
            self.counts.pop("runner", None)
            state = "braked" if discard else "applied"
            if self.mode == REPORT:
                self.simulation["jobs"] = self.sim_state
                self.simulation["projection"] = job_check_report.projection(
                    self.real, self.sim_state, self.day, now=self.now(),
                    sources=self.sources)
            self._save(cur, "state = %(st)s, finished_at = %(at)s, checks_used = %(u)s,"
                       " counts = %(c)s, per_source = %(p)s, hosts = %(h)s,"
                       " pending = %(pe)s, applied = %(a)s, simulation = %(s)s",
                       st=state, at=self.now(), u=self.used, c=_j(self.counts),
                       p=_j(self.per_source), h=_j(self.hosts.finish(self.jobs, self.sources)),
                       pe=_j(self.pending), a=_j(out["applied"]), s=_j(self.simulation))
        if self.mode == REPORT:
            return _outcome(state, progress=self.progress)
        return _outcome(state, expired_ids=out[rules.EXPIRE], hidden_ids=out[rules.HIDE],
                        restored_ids=out[rules.RESTORE], progress=self.progress)

    def _apply(self, cur, judged, discard, allowance):
        c = self.counts
        self.per_source = {}
        out = {rules.EXPIRE: [], rules.HIDE: [], rules.RESTORE: [], "applied": []}

        def bump(sid, system, key):
            c[key] += 1
            if key in rules.SOURCE_KEYS:
                row = self.per_source.setdefault(
                    sid, dict(dict.fromkeys(rules.SOURCE_KEYS, 0), system=system))
                row[key] += 1

        for item in self.due.values():
            bump(item.job.source_id, item.plan.system, "due")
        at = self.now()
        seen = set()
        stored = {e["id"] for e, *_ in judged}
        for job in self.unplanned:
            if job.id not in stored:
                bump(job.source_id, "other", "due")
                bump(job.source_id, "other", "waiting")
        for e, job, ok, action, guarded in judged:
            sid, system = e["source_id"], e.get("system") or "other"
            seen.add(e["id"])
            if e["id"] not in self.due:
                bump(sid, system, "due")
            if e["fetched"]:
                bump(sid, system, "checked")
            if e["verdict"] == job_check.UNKNOWN:
                bump(sid, system, "cant_tell_no_fetch" if e["outcome"] == job_check.NO_FETCH
                     else "cant_tell")
            elif e["outcome"] == job_check.NO_FETCH:
                bump(sid, system, "superseded")
            if e.get("reason") == rules.INTERNAL_ERROR:
                c["internal_errors"] += 1
                self.alerts.add("error")
            if not ok:
                bump(sid, system, "waiting")
                continue
            withheld = guarded or (discard and action in rules.REMOVALS)
            if guarded:
                bump(sid, system, "guarded")
            elif withheld:
                c["removals_discarded"] += 1
            if withheld:
                action = None
            if self.mode == REPORT:
                job_check_report.remember(self.sim_state, job, e["verdict"], action, at,
                                          advance=not withheld)
            elif not withheld:
                link = e.get("link_status") or _link(e["verdict"], None)
                cur.execute(_write_sql(action, job.hidden), {
                    "id": job.id, "source": sid, "url": job.apply_url, "seen": job.seen_at,
                    "day": self.day, "at": at, "link": link, "marker": HIDDEN_REASON})
                if cur.fetchone() is None:
                    bump(sid, system, "waiting")
                    continue
                if action:
                    out["applied"].append({"id": job.id, "action": action, "prior": job.row,
                                           "after": _after(job, action, at, link)})
            if not action:
                continue
            bump(sid, system, rules.ACTION_COUNT[action])
            if action in rules.REMOVALS and allowance is not None and allowance.covers(sid):
                c["allowance_removals"] += 1
            if action in out:
                out[action].append(job.id)
            if action == rules.HIDE:
                c["still_hidden"] += 1
            elif job.hidden:
                c["still_hidden"] -= 1
        for jid, item in self.due.items():
            if jid not in seen:
                bump(item.job.source_id, item.plan.system, "waiting")
        return out

    # -- failure
    def failed(self) -> dict:
        failures = int(self.counts.get("failures") or 0) + 1
        # Drop anything a failed write had counted.
        kept = {k: self.counts[k] for k in ("runner", "controls", "gate", "outage_reasons",
                                            *rules.Limits._fields) if k in self.counts}
        self.counts = dict(rules.empty_counts(), **kept)
        give_up = (self.mode == REPORT or failures >= MAX_FAILURES or self.mail_gone
                   or self.now() >= self.fetch_until())
        if not self.owned:
            if give_up:
                return _outcome("skipped")
            return _outcome("running", left=True, error=True)
        self.counts["failures"] = failures
        try:
            if give_up:
                self.skip("error")
                return _outcome("skipped")
            with self.tx() as cur:
                self._save(cur, "counts = %(c)s", c=_j(self.counts))
        except Interrupted:
            return _outcome("running")
        except Exception as exc:
            logger.error("[job_check] could not record the failure (%s)", type(exc).__name__)
            if self.mode == REPORT:
                return _outcome("skipped")
        return _outcome("running", left=True, error=True, progress=self.progress)


def run_day(connect, *, mode: str, clock=_now, checker=None, may_continue=lambda: True,
            mail_deadline: datetime | None = None, mail_gone: bool = False,
            allowances=None, sleep=time.sleep) -> dict:
    """Run or resume today's checks. Returns state, left, error, progress and the ids
    expired, hidden and restored (always empty in report mode)."""
    if mode not in (REPORT, LIVE):
        raise ValueError(f"no run in mode {mode!r}")
    run = _Run(connect, mode, clock, checker, may_continue, mail_deadline, mail_gone,
               allowances, sleep)
    try:
        early = run.claim()
        if early is not None:
            return early
        gate = run.load()
        if not gate["passed"]:
            return run.skip("outage")
        run.session = job_check.CheckSession()
        run.check_all()
        return run.finish()
    except Interrupted:
        logger.info("[job_check] run for %s interrupted", run.day)
        return _outcome("running", left=True, progress=run.progress)
    except Exception as exc:
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        logger.error("[job_check] %s run for %s failed (%s in %s:%s)", mode, run.day,
                     type(exc).__name__, frame.name, frame.lineno)
        return run.failed()
    finally:
        run.close()
