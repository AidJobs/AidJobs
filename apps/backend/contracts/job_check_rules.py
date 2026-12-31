"""Rules of the per-job confirmation run (contract §6, amendment of 31 December 2026).

Pure functions: no database, no fetch, no clock. Days are UTC calendar days. The plan is
docs/architecture/per-job-check-trial-2026-12-30.md section 8.
"""
from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, NamedTuple

from contracts import job_check
from contracts.job_check_mode import (
    CHECK_AFTER_DAYS,
    EXPIRE_AFTER_DAYS,
    HIDDEN_RECHECK_DAYS,
    HIDE_AFTER_DAYS,
)

logger = logging.getLogger(__name__)

UTC = timezone.utc

RUN_LIMIT = timedelta(minutes=45)
MAIL_MARGIN = timedelta(minutes=5)
# Control fetches stop starting this long before the mail deadline, or after this long.
CONTROLS_MARGIN = timedelta(minutes=2)
CONTROLS_LIMIT = timedelta(minutes=5)
RETENTION_DAYS = 90
# From this refusal day, or this held-back day, a job is can't tell without a fetch.
LIMITED_FROM_DAY = 3
# An error on a probe moves the probe to the next job; the third error ends probing.
PROBE_ERRORS = 3
CONTROLS = 3
CONTROLS_NEEDED = 2
NETWORK_SYSTEMS = 3
GUARD_MARGIN = timedelta(minutes=10)
GUARD_WINDOW = timedelta(days=4)
GUARD_WINDOW_PAUSED = timedelta(days=10)
READ_RECENTLY = timedelta(days=4)
UNREAD = timedelta(hours=78)  # as the mail's "sources not read"
GATE_READ_WINDOW = timedelta(hours=96)
GATE_PAUSED_WINDOW = timedelta(days=14)
GATE_OVERDUE = timedelta(hours=6)

ALLOWANCE_MAX_DAYS = 7
ALLOWANCE_MAX_PERCENT = 25

ALERTS = ("brake_day", "brake_week", "outage", "network", "controls", "guarded", "late",
          "time_limit", "cap", "error")
INTERNAL_ERROR = "internal_error"
COUNT_KEYS = ("open_jobs", "due", "checked", "kept", "removed", "hidden", "restored",
              "cant_tell", "cant_tell_no_fetch", "superseded", "waiting", "guarded",
              "still_hidden", "network_failures", "controls_fetched", "controls_open",
              "removals_proposed", "removals_discarded", "allowance_removals", "cap",
              "internal_errors",
              "source_cap", "brake_day", "brake_week", "week_removals")
SOURCE_KEYS = ("due", "checked", "kept", "removed", "hidden", "restored", "cant_tell",
               "cant_tell_no_fetch", "waiting", "guarded")

CONFIRM, RESTORE, EXPIRE, HIDE = "confirm", "restore", "expire", "hide"
REMOVALS = (EXPIRE, HIDE)
ACTION_COUNT = {CONFIRM: "kept", RESTORE: "restored", EXPIRE: "removed", HIDE: "hidden"}

# Copies of orchestrator.py's auto-pause and weekly retry marks.
AUTO_PAUSE_FAILURES = 5
AUTO_PAUSE_MARK = "(auto-paused after"
PAUSED_RETRY_MESSAGE = "weekly paused retry"
FAILED = ("fail", "failed")


# --- time -----------------------------------------------------------------------------------


def utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def utc_day(value: datetime) -> date:
    return utc(value).date()


def iso(value: datetime | None) -> str | None:
    return None if value is None else utc(value).isoformat()


def parse(value) -> datetime | None:
    if not value:
        return None
    return utc(datetime.fromisoformat(value))


def age_days(confirmed: datetime, day: date) -> int:
    return (day - utc_day(confirmed)).days


# --- jobs -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Job:
    id: str
    source_id: str
    title: str
    apply_url: str
    careers_url: str
    source_status: str
    seen_at: datetime
    confirmed_at: datetime | None = None
    checked_at: datetime | None = None
    hidden_at: datetime | None = None
    deadline: date | None = None
    row: dict = field(default_factory=dict, compare=False, repr=False)

    @property
    def effective(self) -> datetime:
        if self.confirmed_at is not None and self.confirmed_at > self.seen_at:
            return self.confirmed_at
        return self.seen_at

    @property
    def hidden(self) -> bool:
        return self.hidden_at is not None


def is_due(job: Job, day: date) -> bool:
    age = age_days(job.effective, day)
    if age < CHECK_AFTER_DAYS:
        return False
    if not job.hidden:
        return True
    if job.checked_at is None or job.checked_at < job.hidden_at:
        return True
    if age_days(job.checked_at, day) >= HIDDEN_RECHECK_DAYS:
        return True
    # The first run after hiding that falls on or after day 30. A job hidden on or after
    # day 30 is therefore checked again the next day.
    return age >= EXPIRE_AFTER_DAYS and (
        job.checked_at <= job.hidden_at
        or age_days(job.effective, utc_day(job.checked_at)) < EXPIRE_AFTER_DAYS)


class Decision(NamedTuple):
    action: str | None
    guard: bool  # needs a recent listing crawl attempt


def decide(job: Job, verdict: str, day: date) -> Decision:
    if verdict == job_check.OPEN:
        return Decision(RESTORE if job.hidden else CONFIRM, False)
    if verdict == job_check.CLOSED:
        return Decision(EXPIRE, False)
    age = age_days(job.effective, day)
    if job.hidden:
        return Decision(EXPIRE, True) if age >= EXPIRE_AFTER_DAYS else Decision(None, False)
    return Decision(HIDE, True) if age >= HIDE_AFTER_DAYS else Decision(None, False)


def guard_allows(seen_at, attempt_at, now, *, long_window: bool) -> bool:
    if attempt_at is None:
        return False
    window = GUARD_WINDOW_PAUSED if long_window else GUARD_WINDOW
    return attempt_at > seen_at + GUARD_MARGIN and now - attempt_at <= window


# --- limits and brakes ----------------------------------------------------------------------


class Limits(NamedTuple):
    open_jobs: int
    cap: int
    source_cap: int
    brake_day: int
    brake_week: int


def limits_for(open_jobs: int) -> Limits:
    cap = max(200, open_jobs * 5 // 100)
    return Limits(open_jobs, cap, max(50, cap // 4), max(40, open_jobs * 15 // 1000),
                  max(80, open_jobs * 3 // 100))


@dataclass(frozen=True)
class Allowance:
    """Releases the brake on the named UTC days (both included), for at most `maximum`
    removals a day and never more than 25% of open jobs. `sources` limits it to those ids."""
    first: date
    last: date
    maximum: int
    sources: tuple = ()

    def __post_init__(self):
        if not (isinstance(self.first, date) and isinstance(self.last, date)):
            raise ValueError("an allowance needs dates")
        span = (self.last - self.first).days + 1
        if not 1 <= span <= ALLOWANCE_MAX_DAYS:
            raise ValueError(f"an allowance covers 1 to {ALLOWANCE_MAX_DAYS} days")
        if not isinstance(self.maximum, int) or self.maximum <= 0:
            raise ValueError("an allowance needs a positive maximum")
        object.__setattr__(self, "sources", tuple(str(s) for s in self.sources))

    def covers(self, source_id) -> bool:
        return not self.sources or str(source_id) in self.sources

    def limit(self, open_jobs: int) -> int:
        return min(self.maximum, allowance_ceiling(open_jobs))


def allowance_ceiling(open_jobs: int) -> int:
    return open_jobs * ALLOWANCE_MAX_PERCENT // 100


# Set only by an approved pull request, for example:
# (Allowance(date(2027, 1, 13), date(2027, 1, 15), 60),)
ALLOWANCES: tuple[Allowance, ...] = ()


def allowance_for(day: date, allowances: Iterable[Allowance] | None = None):
    for allowance in ALLOWANCES if allowances is None else allowances:
        if allowance.first <= day <= allowance.last:
            return allowance
    return None


class Brake(NamedTuple):
    braked: bool
    alerts: list
    week_removals: int
    allowance_removals: int


def judge_brake(removals, prior_week: int, limits: Limits, allowance=None) -> Brake:
    """`removals` holds one source id per proposed removal; `prior_week` the ordinary
    removals of the six days before. Covered removals answer to the allowance alone, and
    with any of them the day's total stays within the ceiling."""
    covered = [s for s in removals if allowance is not None and allowance.covers(s)]
    ordinary = len(removals) - len(covered)
    week = prior_week + ordinary
    alerts = []
    over = bool(covered) and (len(covered) > allowance.limit(limits.open_jobs)
                              or len(removals) > allowance_ceiling(limits.open_jobs))
    if over or ordinary > limits.brake_day:
        alerts.append("brake_day")
    if ordinary and week > limits.brake_week:
        alerts.append("brake_week")
    if alerts and covered:
        # An allowance smaller than the ordinary brakes never makes them stricter.
        plain = judge_brake(removals, prior_week, limits)
        if not plain.braked:
            return plain
    return Brake(bool(alerts), alerts, week, len(covered))


# --- outage ---------------------------------------------------------------------------------


def gate_reasons(*, sources_with_jobs, sources_read, active_sources, crawls, failed,
                 overdue) -> list[str]:
    reasons = []
    if sources_read * 100 < sources_with_jobs * 75:
        reasons.append("read_share")
    if crawls * 100 < active_sources * 15:
        reasons.append("crawl_volume")
    if crawls and failed * 2 >= crawls:
        reasons.append("failure_rate")
    if overdue * 100 > active_sources * 20:
        reasons.append("overdue")
    return reasons


def attempted(outcome: str, fetched: bool) -> bool:
    """Whether a check reached for the network. An unreachable robots.txt counts even when
    the classifier marks it unfetched."""
    return bool(fetched) or outcome in (job_check.FETCHED, job_check.REFUSED, job_check.NETWORK)


def network_outage(checks) -> bool:
    """`checks`: (outcome, system) of each fetched check."""
    failed = [system for outcome, system in checks if outcome == job_check.NETWORK]
    return len(failed) * 2 > len(checks) and len(set(failed)) >= NETWORK_SYSTEMS


# --- sources --------------------------------------------------------------------------------


def listing_refused(status, message) -> bool:
    if status not in FAILED:
        return False
    from app.failure_class import FAILURE_REFUSAL, classify_failure_class

    return classify_failure_class(status=status, message=message) == FAILURE_REFUSAL


def auto_paused(status, message, failures) -> bool:
    """Paused by orchestrator._update_source. An interrupted manual run overwrites the
    message and keeps the failure count."""
    if status != "paused":
        return False
    return AUTO_PAUSE_MARK in (message or "") or (failures or 0) >= AUTO_PAUSE_FAILURES


def awaiting_retry(status, message, failures) -> bool:
    """Reactivated by the weekly paused retry and not crawled since."""
    return (status == "active" and message == PAUSED_RETRY_MESSAGE
            and (failures or 0) >= AUTO_PAUSE_FAILURES - 1)


# --- planning -------------------------------------------------------------------------------


class Item(NamedTuple):
    job: Job
    target: object
    plan: object


def plan_for(job: Job, read_recently: bool = False) -> Item:
    target = job_check.CheckTarget(
        job_id=job.id, source_id=job.source_id, title=job.title or "",
        apply_url=job.apply_url or "", careers_url=job.careers_url or "",
        source_read_recently=read_recently)
    return Item(job, target, job_check.plan_check(target))


def superseded_by(item: Item, others, now) -> str | None:
    """The id of a newer copy, on validated systems and UN Careers only."""
    system = item.plan.system
    if not (item.plan.validated or system in job_check.NO_FETCH_SYSTEMS) or not others:
        return None
    target = job_check.CopyRow(job_id=item.job.id, apply_url=item.job.apply_url or "",
                               last_seen_at=item.job.seen_at)
    return job_check.find_superseded(system, target, others, now=now)


def try_plan(job: Job, read_recently: bool = False) -> Item | None:
    """plan_for, or None when this one job cannot be planned."""
    try:
        return plan_for(job, read_recently)
    except Exception as exc:
        logger.warning("[job_check] no plan for job %s (%s)", job.id, type(exc).__name__)
        return None


def try_plan_copy(job: Job, copies: dict, now, read_recently: bool = False):
    """(item, newer copy's id or None), or (None, None) when either test fails."""
    item = try_plan(job, read_recently)
    if item is None:
        return None, None
    try:
        return item, superseded_by(item, copies.get(job.source_id), now)
    except Exception as exc:
        logger.warning("[job_check] no copy test for job %s (%s)", job.id,
                       type(exc).__name__)
        return None, None


def _priority(item: Item):
    job = item.job
    first = 0 if (item.plan.fixed_limit and job.confirmed_at is not None) else 1
    checked = job.checked_at.timestamp() if job.checked_at else float("-inf")
    return (first, checked, job.id)


def check_order(items) -> list[Item]:
    """Never-checked first, then the oldest attempt, taking turns across sources and
    avoiding the same host twice in a row."""
    queues: dict[str, deque] = {}
    for item in sorted(items, key=_priority):
        queues.setdefault(item.job.source_id, deque()).append(item)
    order: list[Item] = []
    last_host = None
    while queues:
        waiting = list(queues)
        turn: list[str] = []
        while waiting:
            pick = next((s for s in waiting if queues[s][0].plan.host != last_host), waiting[0])
            waiting.remove(pick)
            item = queues[pick].popleft()
            order.append(item)
            last_host = item.plan.host
            if queues[pick]:
                turn.append(pick)
            else:
                del queues[pick]
        queues = {s: queues[s] for s in turn}
    return order


def empty_counts() -> dict:
    counts = dict.fromkeys(COUNT_KEYS, 0)
    counts.update(alerts=[], skip_reason=None, outage_reasons=[], gate={})
    return counts
