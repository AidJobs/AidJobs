"""The report-only week of the per-job confirmation rule (plan section 8.13).

Simulated state per job, validation samples and projected switch-on removals. Nothing here
writes; the run stores the result in job_check_days.simulation.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import NamedTuple
from urllib.parse import parse_qs, urlsplit

from contracts import job_check, job_check_select
from contracts import job_check_rules as rules
from contracts.job_check_mode import CHECK_AFTER_DAYS
from contracts.job_check_trial_ids import TRIAL_JOB_IDS
from contracts.open_job import open_jobs_sql

SWITCH_ON_DAY = date(2027, 1, 13)
VALIDATION_DAYS = 7
VALIDATION_PER_KIND = 20
CLOSED_WITHIN = timedelta(days=21)
# Share of each kind's places kept for Greenhouse jobs on employer domains.
EMPLOYER_GREENHOUSE_SHARE = 5

RAN_STATES = ("applied", "braked")


# --- history --------------------------------------------------------------------------------


def report_day(cursor, day: date) -> int:
    """1-based number of this report-only day. Skipped days do not count."""
    cursor.execute("SELECT COUNT(*) FROM job_check_days WHERE mode = 'report'"
                   " AND state IN ('applied', 'braked') AND day < %s", (day,))
    return int(cursor.fetchone()[0]) + 1


def load_state(cursor, day: date) -> dict:
    cursor.execute("SELECT simulation -> 'jobs' FROM job_check_days WHERE mode = 'report'"
                   " AND state IN ('applied', 'braked') AND day < %s"
                   " ORDER BY day DESC LIMIT 1", (day,))
    row = cursor.fetchone()
    return dict(row[0] or {}) if row else {}


def used_validation_ids(cursor, day: date) -> set[str]:
    cursor.execute("SELECT simulation -> 'validation' FROM job_check_days"
                   " WHERE mode = 'report' AND day < %s", (day,))
    return {v["id"] for (found,) in cursor.fetchall() for v in (found or [])}


# --- simulation -----------------------------------------------------------------------------


def _current(job: rules.Job, entry) -> bool:
    """A newer sighting or a new address ends the simulated state."""
    return bool(entry) and entry.get("seen") == rules.iso(job.seen_at) and (
        entry.get("url") == job.apply_url)


def carry(jobs, state: dict) -> dict:
    return {j.id: dict(state[j.id]) for j in jobs if _current(j, state.get(j.id))}


def overlay(jobs, state: dict) -> list[rules.Job]:
    out = []
    for job in jobs:
        entry = state.get(job.id)
        if not _current(job, entry):
            out.append(job)
            continue
        if entry.get("state") == "expired":
            continue
        out.append(replace(
            job,
            hidden_at=rules.parse(entry.get("hidden_at")) if entry.get("state") == "hidden"
            else None,
            confirmed_at=rules.parse(entry.get("confirmed_at")),
            checked_at=rules.parse(entry.get("checked_at"))))
    return out


def remember(state: dict, job: rules.Job, verdict: str, action, at, *, advance: bool) -> None:
    """Record one simulated outcome. `advance` is False when a removal was withheld."""
    entry = {
        "seen": rules.iso(job.seen_at), "url": job.apply_url,
        "state": "hidden" if job.hidden else "visible",
        "hidden_at": rules.iso(job.hidden_at),
        "confirmed_at": rules.iso(job.confirmed_at),
        "checked_at": rules.iso(at if advance else job.checked_at),
        "verdict": verdict,
    }
    if action == rules.EXPIRE:
        entry.update(state="expired", hidden_at=None)
    elif action == rules.HIDE:
        entry.update(state="hidden", hidden_at=rules.iso(at))
    elif action in (rules.CONFIRM, rules.RESTORE):
        entry.update(state="visible", hidden_at=None, confirmed_at=rules.iso(at))
    state[job.id] = entry


# --- projection -----------------------------------------------------------------------------


def _at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 0, 1, tzinfo=rules.UTC)


def _carry_forward(job: rules.Job, action, at: datetime):
    """The job after a projected outcome; None once expired."""
    if action == rules.EXPIRE:
        return None
    if action == rules.HIDE:
        return replace(job, hidden_at=at, checked_at=at)
    if action in (rules.CONFIRM, rules.RESTORE):
        return replace(job, hidden_at=None, confirmed_at=at, checked_at=at)
    return replace(job, checked_at=at)


class _Projection:
    def __init__(self, real_jobs, state: dict, today: date, now, sources):
        self.today = today
        self.now = rules.utc(now) if now is not None else _at(today)
        self.sources = sources or {}
        self.by_id = {j.id: j for j in real_jobs}
        self.copies = job_check_select.copies_by_source(real_jobs, self.now)
        self.jobs, self.known, self.systems = [], {}, {}
        for job in real_jobs:
            if not self._candidate(job):
                continue
            self.jobs.append(job)
            item, copy = rules.try_plan_copy(job, self.copies, self.now)
            if item is None:
                self.known[job.id] = (None, None)
                continue
            self.systems.setdefault(job.source_id, item.plan.system)
            entry = state.get(job.id)
            if not item.plan.fetch:
                verdict = job_check.UNKNOWN
            else:
                verdict = entry.get("verdict") if _current(job, entry) else None
            self.known[job.id] = (verdict, copy)

    def _candidate(self, job) -> bool:
        # A job its source keeps seeing is not expected to fall due. Hidden jobs between
        # weekly checks count as due.
        if rules.age_days(job.effective, self.today) >= CHECK_AFTER_DAYS:
            return True
        src = self.sources.get(job.source_id)
        return src is not None and (src.read_at is None
                                    or self.now - src.read_at >= rules.UNREAD)

    def _alive(self, job, day) -> bool:
        return job.deadline is None or job.deadline >= day

    def day(self, jobs, day: date):
        """(entry, the jobs as that day leaves them)."""
        at = _at(day)
        out = {"day": day.isoformat(), "removed": 0, "hidden": 0, "unknown": 0,
               "per_source": {}}
        after = []
        for job in jobs:
            if not self._alive(job, day):
                continue
            if not rules.is_due(job, day):
                after.append(job)
                continue
            verdict, copy = self.known[job.id]
            if copy and (copy not in self.by_id or self._alive(self.by_id[copy], day)):
                verdict = job_check.CLOSED
            if verdict is None:
                out["unknown"] += 1
                after.append(job)
                continue
            action = rules.decide(job, verdict, day).action
            if action in rules.REMOVALS:
                key = rules.ACTION_COUNT[action]
                out[key] += 1
                out["per_source"].setdefault(
                    job.source_id, {"removed": 0, "hidden": 0})[key] += 1
            left = _carry_forward(job, action, at)
            if left is not None:
                after.append(left)
        return out, after


def projection(real_jobs, state: dict, today: date, *, now: datetime | None = None,
               sources: dict | None = None) -> dict:
    """Projected removals and hides, starting from the stored jobs and taking each job's
    latest verdict. Before caps, guard and brake. `unknown` counts due jobs with no verdict.

    Only jobs already 7 days unconfirmed today, and jobs of sources with no successful read
    for 78 hours, are projected. Superseded copies are judged at `now`.
    `days` and `switch_on`: what a first live run on that day would do.
    `following`: the three days after a switch-on on SWITCH_ON_DAY, carrying forward.
    `systems`: the hiring system of each projected source.
    """
    p = _Projection(real_jobs, state, today, now, sources)
    switch_on, left = p.day(p.jobs, SWITCH_ON_DAY)
    following = []
    for n in (1, 2, 3):
        entry, left = p.day(left, SWITCH_ON_DAY + timedelta(days=n))
        following.append(entry)
    return {
        "days": [p.day(p.jobs, today + timedelta(days=n))[0] for n in (1, 2, 3)],
        "switch_on": switch_on,
        "following": following,
        "systems": p.systems,
    }


# --- validation -----------------------------------------------------------------------------


class Sample(NamedTuple):
    expected: str
    item: rules.Item


def _host(url) -> str:
    try:
        return (urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return ""


def url_key(url) -> str:
    """The trial's comparison key: Greenhouse id, else host, path and query."""
    url = url or ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if "gh_jid" in url or "greenhouse" in url:
        found = parse_qs(parts.query).get("gh_jid")
        if found:
            return found[0]
        match = re.search(r"/jobs/(\d+)", parts.path)
        if match:
            return match.group(1)
    return parts.netloc.lower() + parts.path.rstrip("/").lower() + "?" + parts.query


_ACTIVE_ROW = open_jobs_sql("j").split(" AND ")[0]

_LIVE_SQL = f"""
    SELECT j.source_id::text, j.title, j.apply_url FROM jobs j WHERE {_ACTIVE_ROW}
"""
_LATEST_SQL = """
    SELECT c.source_id::text, MAX(c.ran_at) FROM crawl_logs c
    WHERE c.run_kind IS NULL AND c.status IN ('ok', 'warn')
      AND c.ran_at > %(since)s AND c.ran_at <= %(now)s
    GROUP BY c.source_id
"""
# Expired by absence: the expiry falls inside a counting crawl that expired something.
_CLOSED_SQL = f"""
    SELECT j.id::text, j.source_id::text, j.title, j.apply_url, s.careers_url, s.status,
           {job_check_select.SEEN_SQL}, j.deadline, j.expired_at
    FROM jobs j
    JOIN sources s ON s.id = j.source_id
    WHERE j.status = 'expired' AND j.deleted_at IS NULL
      AND j.expired_at > %(since)s AND j.expired_at <= %(now)s
      AND {job_check_select.SEEN_SQL} <= j.expired_at
      AND (j.deadline IS NULL OR j.deadline >= (j.expired_at AT TIME ZONE 'UTC')::date)
      AND j.apply_url IS NOT NULL AND j.apply_url <> ''
      AND EXISTS (
          SELECT 1 FROM crawl_logs c
          WHERE c.source_id = j.source_id AND c.counted IS TRUE AND c.expired > 0
            AND c.ran_at <= j.expired_at
            AND c.ran_at > j.expired_at - INTERVAL '20 minutes')
"""


def _rank(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()


def _on_employer_domain(item) -> bool:
    return item.plan.system == "greenhouse" and "greenhouse.io" not in _host(item.job.apply_url)


def _spread(items, n: int, salt) -> list:
    """Take turns across systems and, inside each, across sources."""
    by_system: dict[str, dict[str, list]] = {}
    for item in sorted(items, key=lambda i: _rank(salt, i.job.id)):
        by_system.setdefault(item.plan.system, {}).setdefault(item.job.source_id, []).append(
            item)
    queues = {}
    for system, sources in by_system.items():
        lists = [sources[s] for s in sorted(sources, key=lambda s: _rank(salt, s))]
        flat = []
        depth = 0
        while len(flat) < sum(map(len, lists)):
            flat.extend(lst[depth] for lst in lists if depth < len(lst))
            depth += 1
        queues[system] = flat
    order = sorted(queues, key=lambda s: _rank(salt, s))
    out = []
    while len(out) < n and any(queues.values()):
        for system in order:
            if queues[system] and len(out) < n:
                out.append(queues[system].pop(0))
    return out


def _pick(items, used, n: int, salt) -> list:
    chosen: list = []
    for fresh in (True, False):
        pool = [i for i in items if (i.job.id not in used) is fresh]
        room = n - len(chosen)
        if room <= 0:
            break
        own = [i for i in pool if _on_employer_domain(i)]
        first = _spread(own, min(room, max(1, n // EMPLOYER_GREENHOUSE_SHARE)), salt)
        taken = {i.job.id for i in first}
        chosen += first + _spread([i for i in pool if i.job.id not in taken],
                                  room - len(first), salt)
    return chosen


def _eligible(job, sources, now, closed: bool):
    src = sources.get(job.source_id)
    if src is None or src.status != "active" or src.refused or not job.apply_url:
        return None
    item = rules.try_plan(job, src.read_within(now, rules.READ_RECENTLY))
    if item is None:
        return None
    plan = item.plan
    if (not plan.fetch or plan.fixed_limit or plan.needs_lock or plan.system == "icims"
            or plan.system in job_check.FIXED_HOST_LIMITS):
        return None
    # Only validated systems count toward the known-closed criterion.
    if closed and not plan.validated:
        return None
    return item


def validation_candidates(cursor, now: datetime, *, exclude=TRIAL_JOB_IDS, used=(),
                          jobs=None, sources=None) -> list[Sample]:
    """Known-open then known-closed samples, following the trial's selection."""
    now = rules.utc(now)
    day = now.date()
    if jobs is None:
        jobs = job_check_select.load_jobs(cursor, now)
    if sources is None:
        sources = job_check_select.load_sources(cursor, now)
    cursor.execute(_LATEST_SQL, {"now": now, "since": now - timedelta(days=5)})
    latest = {sid: rules.utc(at) for sid, at in cursor.fetchall()}
    opens = []
    for job in jobs:
        at = latest.get(job.source_id)
        if (job.hidden or job.id in exclude or at is None
                or job.seen_at < at - rules.GUARD_MARGIN
                or now - job.seen_at >= timedelta(days=4)
                or (job.deadline is not None and job.deadline <= day + timedelta(days=1))):
            continue
        item = _eligible(job, sources, now, False)
        if item:
            opens.append(item)
    cursor.execute(_CLOSED_SQL, {"now": now, "since": now - CLOSED_WITHIN})
    closed_rows = cursor.fetchall()
    closeds = []
    if closed_rows:
        cursor.execute(_LIVE_SQL)
        live = cursor.fetchall()
        keys = {url_key(url) for _s, _t, url in live}
        titles = {(sid, (title or "").lower().strip()) for sid, title, _u in live}
        for jid, sid, title, url, careers, status, seen, deadline, _exp in closed_rows:
            if (jid in exclude or url_key(url) in keys
                    or (sid, (title or "").lower().strip()) in titles):
                continue
            job = rules.Job(jid, sid, title or "", url, careers or "", status,
                            rules.utc(seen), deadline=deadline)
            item = _eligible(job, sources, now, True)
            if item:
                closeds.append(item)
    n = VALIDATION_PER_KIND
    return ([Sample("open", i) for i in _pick(opens, used, n, day)]
            + [Sample("closed", i) for i in _pick(closeds, used, n, day)])
