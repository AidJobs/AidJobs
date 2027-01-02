"""Read-only selection and outage gate of the per-job confirmation run.

Every function takes a cursor and an explicit `now`, writes nothing and locks no rows.
`has_column=False` reads NULL in place of jobs.last_confirmed_at, so these run before the
migration is applied. `preview` finds that out by itself.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from contracts import job_check
from contracts import job_check_rules as rules
from contracts.d7 import SUCCESSFUL_READ_CRAWL
from contracts.job_check_mode import (
    EXPIRE_AFTER_DAYS,
    HIDE_AFTER_DAYS,
    SCHEMA_READY_SQL,
    hidden_job_sql,
)
from contracts.open_job import open_jobs_sql

# The canonical open-job test, asked about the run's UTC day.
OPEN_SQL = "(" + open_jobs_sql("j").replace("CURRENT_DATE", "%(day)s::date") + ")"
HIDDEN_SQL = hidden_job_sql("j").replace("CURRENT_DATE", "%(day)s::date")
IN_SCOPE_SQL = f"({OPEN_SQL} OR {HIDDEN_SQL})"
LIVE_SOURCE_SQL = "s.status IN ('active', 'paused')"
SEEN_SQL = "COALESCE(j.last_seen_at, j.created_at)"
# A finished listing crawl attempt.
ATTEMPT_SQL = ("c.run_kind IS NULL AND c.ran_at IS NOT NULL"
               " AND c.status NOT IN ('running', 'interrupted')")

STATE_COLUMNS = ("status", "expired_at", "deleted_at", "deleted_by", "deletion_reason",
                 "last_seen_at", "last_confirmed_at", "last_checked_at", "link_status")


def rows(cursor) -> list[tuple]:
    """Rows as tuples, also from a dict cursor."""
    return [tuple(r.values()) if isinstance(r, dict) else tuple(r) for r in cursor.fetchall()]


def column_exists(cursor) -> bool:
    cursor.execute(SCHEMA_READY_SQL)
    return rows(cursor)[0][0] is True


def _jobs_sql(has_column: bool, extra: str = "") -> str:
    confirmed = "j.last_confirmed_at" if has_column else "NULL::timestamptz"
    return f"""
        SELECT j.id::text AS id, j.source_id::text AS source_id, j.title, j.apply_url,
               s.careers_url, s.status AS source_status, {SEEN_SQL} AS seen_at,
               {confirmed} AS confirmed_at, j.last_checked_at, j.deleted_at, j.deadline,
               j.status, j.expired_at, j.deleted_by, j.deletion_reason, j.last_seen_at,
               j.link_status
        FROM jobs j
        JOIN sources s ON s.id = j.source_id
        WHERE {LIVE_SOURCE_SQL} AND {SEEN_SQL} IS NOT NULL AND {IN_SCOPE_SQL} {extra}
        ORDER BY j.id
    """


def _job(r) -> rules.Job:
    (jid, sid, title, url, careers, sstatus, seen, confirmed, checked, hidden, deadline,
     status, expired, by, reason, last_seen, link) = r
    u = rules.utc
    state = dict(status=status, expired_at=rules.iso(expired), deleted_at=rules.iso(hidden),
                 deleted_by=by, deletion_reason=reason, last_seen_at=rules.iso(last_seen),
                 last_confirmed_at=rules.iso(confirmed), last_checked_at=rules.iso(checked),
                 link_status=link)
    return rules.Job(jid, sid, title or "", url or "", careers or "", sstatus, u(seen),
                     u(confirmed), u(checked), u(hidden), deadline, state)


def load_jobs(cursor, now: datetime, *, has_column: bool = True, source_id=None,
              ids=None, lock: bool = False) -> list[rules.Job]:
    """Open and hidden jobs of active and paused sources. Only the run's final write locks."""
    extra = ""
    params = {"day": rules.utc_day(now)}
    if source_id is not None:
        extra += " AND j.source_id = %(source)s::uuid"
        params["source"] = str(source_id)
    if ids is not None:
        extra += " AND j.id = ANY(%(ids)s::uuid[])"
        params["ids"] = list(ids)
    sql = _jobs_sql(has_column, extra)
    if lock:
        sql += " FOR UPDATE OF j SKIP LOCKED"
    cursor.execute(sql, params)
    return [_job(r) for r in rows(cursor)]


def select_due(cursor, now: datetime, *, has_column: bool = True,
               source_id=None) -> list[rules.Job]:
    day = rules.utc_day(now)
    return [j for j in load_jobs(cursor, now, has_column=has_column, source_id=source_id)
            if rules.is_due(j, day)]


# --- sources --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    id: str
    status: str
    careers_url: str
    failures: int
    message: str
    crawled_at: datetime | None
    next_run_at: datetime | None
    attempt_at: datetime | None
    attempt_status: str | None
    attempt_message: str | None
    read_at: datetime | None
    lasting_pause: bool = False

    @property
    def refused(self) -> bool:
        return rules.listing_refused(self.attempt_status, self.attempt_message)

    @property
    def auto_paused(self) -> bool:
        return rules.auto_paused(self.status, self.message, self.failures)

    @property
    def long_window(self) -> bool:
        if self.lasting_pause:
            return False
        return self.status == "paused" or rules.awaiting_retry(
            self.status, self.message, self.failures)

    @property
    def uses_listing_guard(self) -> bool:
        """Lasting-paused sources hide and expire without a listing-attempt guard."""
        return not self.lasting_pause

    def read_within(self, now, window) -> bool:
        return self.read_at is not None and now - self.read_at <= window


def lasting_pause_ready(cursor) -> bool:
    """True when sources.lasting_pause exists. Missing column is treated as false."""
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'sources'
              AND column_name = 'lasting_pause')
        """
    )
    found = rows(cursor)
    return bool(found and found[0][0] is True)


def _sources_sql(has_lasting_pause: bool) -> str:
    flag = "COALESCE(s.lasting_pause, false)" if has_lasting_pause else "false"
    return f"""
    SELECT s.id::text AS id, s.status, s.careers_url, COALESCE(s.consecutive_failures, 0) AS f,
           s.last_crawl_message, s.last_crawled_at, s.next_run_at,
           a.ran_at AS attempt_at, a.status AS attempt_status, a.message AS attempt_message,
           (SELECT MAX(c.ran_at) FROM crawl_logs c
            WHERE c.source_id = s.id AND c.run_kind IS NULL AND c.ran_at <= %(now)s
              AND {SUCCESSFUL_READ_CRAWL}) AS read_at,
           {flag} AS lasting_pause
    FROM sources s
    LEFT JOIN LATERAL (
        SELECT c.ran_at, c.status, c.message FROM crawl_logs c
        WHERE c.source_id = s.id AND c.ran_at <= %(now)s AND {ATTEMPT_SQL}
        ORDER BY c.ran_at DESC, c.id DESC LIMIT 1
    ) a ON TRUE
    WHERE {LIVE_SOURCE_SQL}
"""


def load_sources(cursor, now: datetime) -> dict[str, Source]:
    cursor.execute(_sources_sql(lasting_pause_ready(cursor)), {"now": now})
    u = rules.utc
    out = {}
    for (sid, status, url, failures, message, crawled, nxt, at, astatus, amsg, read,
         lasting) in rows(cursor):
        out[sid] = Source(sid, status, url or "", failures, message or "", u(crawled), u(nxt),
                          u(at), astatus, amsg, u(read), bool(lasting))
    return out


_CRAWLS_SQL = f"""
    SELECT COUNT(*) AS crawls,
           COUNT(*) FILTER (WHERE c.status IN ('fail', 'failed')) AS failed
    FROM crawl_logs c
    WHERE {ATTEMPT_SQL} AND c.ran_at > %(since)s AND c.ran_at <= %(now)s
"""


# A crawl ends within its time limit, well inside the default 25-minute lock lifetime.
# An older row, or one without a time, is a leftover rather than a running crawl.
BUSY_WINDOW = timedelta(minutes=25)
_BUSY_SQL = """
    SELECT l.source_id::text AS id FROM crawl_locks l
    WHERE l.source_id = ANY(%(ids)s::uuid[]) AND l.locked_at > %(since)s
    UNION
    SELECT c.source_id::text FROM crawl_logs c
    WHERE c.source_id = ANY(%(ids)s::uuid[]) AND c.status = 'running' AND c.ran_at > %(since)s
"""


def busy_sources(cursor, ids, now) -> set[str]:
    """Those of `ids` with a crawl, or a crawl lock, started in the last 25 minutes."""
    ids = sorted(set(ids))
    if not ids:
        return set()
    cursor.execute(_BUSY_SQL, {"ids": ids, "since": rules.utc(now) - BUSY_WINDOW})
    return {r[0] for r in rows(cursor)}


def outage_gate(cursor, now: datetime, *, jobs=None, sources=None) -> dict:
    """{"passed", "reasons", "numbers"}. Needs no migration."""
    now = rules.utc(now)
    if jobs is None:
        jobs = load_jobs(cursor, now, has_column=False)
    if sources is None:
        sources = load_sources(cursor, now)
    cursor.execute(_CRAWLS_SQL, {"now": now, "since": now - timedelta(hours=24)})
    crawls, failed = rows(cursor)[0]
    with_jobs = {j.source_id for j in jobs}
    active = [s for s in sources.values() if s.status == "active"]
    counted = [s for s in sources.values() if s.id in with_jobs and (
        s.status == "active" or (s.auto_paused and s.crawled_at is not None
                                 and now - s.crawled_at <= rules.GATE_PAUSED_WINDOW))]
    numbers = dict(
        sources_with_jobs=len(counted),
        sources_read=sum(s.read_within(now, rules.GATE_READ_WINDOW) for s in counted),
        active_sources=len(active),
        crawls=int(crawls),
        failed=int(failed),
        overdue=sum(s.next_run_at is not None and now - s.next_run_at > rules.GATE_OVERDUE
                    for s in active),
    )
    reasons = rules.gate_reasons(**numbers)
    return {"passed": not reasons, "reasons": reasons, "numbers": numbers}


def copies_by_source(jobs, now) -> dict[str, list]:
    """Open, visible jobs seen in the last 7 days: the possible newer copies."""
    out: dict[str, list] = {}
    for j in jobs:
        if not j.hidden and j.seen_at >= now - timedelta(days=7):
            out.setdefault(j.source_id, []).append(job_check.CopyRow(
                job_id=j.id, apply_url=j.apply_url, last_seen_at=j.seen_at))
    return out


def preview(cursor, now: datetime, *, has_column: bool | None = None) -> dict:
    """What a run at `now` would find. Plain numbers, safe on a read-only connection."""
    now = rules.utc(now)
    day = rules.utc_day(now)
    if has_column is None:
        has_column = column_exists(cursor)
    jobs = load_jobs(cursor, now, has_column=has_column)
    sources = load_sources(cursor, now)
    due = [j for j in jobs if rules.is_due(j, day)]
    open_jobs = sum(not j.hidden for j in jobs)
    limits = rules.limits_for(open_jobs)
    copies = copies_by_source(jobs, now)
    systems: Counter = Counter()
    per_source: dict[str, dict] = {}
    totals: Counter = Counter()
    for j in due:
        src = sources[j.source_id]
        item, copy = rules.try_plan_copy(j, copies, now,
                                         src.read_within(now, rules.READ_RECENTLY))
        system = item.plan.system if item else "other"
        age = rules.age_days(j.effective, day)
        systems[system] += 1
        row = per_source.setdefault(j.source_id, {
            "system": system, "status": src.status, "due": 0, "hidden": 0,
            "at_risk": 0, "guarded": 0, "refused": src.refused})
        row["due"] += 1
        row["hidden"] += j.hidden
        if item is None:
            totals["unplanned"] += 1
        elif copy:
            totals["superseded"] += 1
        elif not item.plan.fetch:
            totals["no_fetch"] += 1
        else:
            totals["to_fetch"] += 1
        if age >= (EXPIRE_AFTER_DAYS if j.hidden else HIDE_AFTER_DAYS):
            row["at_risk"] += 1
            totals["at_risk"] += 1
            if src.uses_listing_guard and not rules.guard_allows(
                    j.seen_at, src.attempt_at, now, long_window=src.long_window):
                row["guarded"] += 1
                totals["guarded"] += 1
    return {
        "day": day.isoformat(),
        "has_column": has_column,
        "open_jobs": open_jobs,
        "hidden_jobs": len(jobs) - open_jobs,
        "due": len(due),
        "due_hidden": sum(j.hidden for j in due),
        "to_fetch": totals["to_fetch"],
        "no_fetch": totals["no_fetch"],
        "superseded": totals["superseded"],
        "unplanned": totals["unplanned"],
        # Due jobs old enough to be hidden or expired on a can't-tell verdict.
        "at_risk": totals["at_risk"],
        "guarded": totals["guarded"],
        "limits": limits._asdict(),
        "gate": outage_gate(cursor, now, jobs=jobs, sources=sources),
        "per_system": dict(systems.most_common()),
        "per_source": per_source,
    }
