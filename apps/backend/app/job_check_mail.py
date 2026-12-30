"""The per-job confirmation rule's part of the daily crawl-health mail (contract §6).

Reads today's ``job_check_days`` row, which the daily run writes, and the sources that have
had no successful read for 78 hours. Read-only, inside one savepoint: a failure here never
costs the mail or its day claim. Only totals and source-level lines are shown, never jobs.

* ``off``: nothing is added.
* ``live``: alerts, unread sources, totals and source-level problems lead the mail.
* ``hold``: the hold alert, unread sources and the jobs still hidden lead the mail.
* ``report``: today's mail is kept and a report-only block follows it.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Optional

from app.log_safety import redact_exception
from contracts import job_check_mode
from contracts.d7 import SUCCESSFUL_READ_CRAWL, day_counts
from contracts.open_job import open_jobs_sql

logger = logging.getLogger(__name__)

UNREAD_AFTER = timedelta(hours=78)
# orchestrator.PAUSED_RETRY_MIN_AGE: a paused source is retried this long after its last change.
PAUSED_RETRY_AFTER = timedelta(days=7)
CANT_TELL_MIN = 5
CANT_TELL_SOURCES_SHOWN = 20
REPORT_UNREAD_SHOWN = 20
DAY_SOURCES_SHOWN = 5
SWITCH_ON_SOURCES_SHOWN = 25
SYSTEMS_SHOWN = 8
PROJECTION_DAYS = 3
# Pass marks of the report-only week (plan section 8.13).
OPEN_SAMPLE_NEEDED = 80
CLOSED_SAMPLE_NEEDED = 60
CLOSED_SHARE_NEEDED = 90

_SAVEPOINT = "job_check_mail"
_CODE_RE = re.compile(r"[^a-z0-9_]+")

DAY_SQL = """
    SELECT day, mode, state, started_at, finished_at, checks_used, counts, per_source,
           simulation -> 'report_day' AS report_day,
           simulation -> 'projection' AS projection
    FROM job_check_days
    WHERE day = %s
"""

REPORT_HISTORY_SQL = """
    SELECT day, state, simulation -> 'validation' AS validation
    FROM job_check_days
    WHERE mode = 'report' AND day <= %s
    ORDER BY day
"""

EARLIER_PROJECTION_SQL = """
    SELECT day, simulation -> 'projection' AS projection
    FROM job_check_days
    WHERE mode = 'report' AND day < %s
      AND jsonb_typeof(simulation -> 'projection') = 'object'
      AND simulation -> 'projection' <> '{}'::jsonb
    ORDER BY day DESC
    LIMIT 1
"""

SOURCE_NAMES_SQL = "SELECT id::text AS id, org_name FROM sources"

# Every active or paused source with open or hidden jobs, and its latest successful read.
SOURCE_READS_SQL = f"""
    SELECT s.id::text AS id, s.org_name, s.status, s.created_at, s.updated_at, s.next_run_at,
           n.open_jobs, n.hidden_jobs,
           (SELECT c.ran_at FROM crawl_logs c
             WHERE c.source_id = s.id
               AND {SUCCESSFUL_READ_CRAWL}
               AND (c.run_kind IS NULL OR c.run_kind <> 'blank_desc_enrich')
             ORDER BY c.ran_at DESC
             LIMIT 1) AS last_read_at
    FROM (
        SELECT j.source_id,
               COUNT(*) FILTER (WHERE {open_jobs_sql("j")}) AS open_jobs,
               COUNT(*) FILTER (WHERE {job_check_mode.hidden_job_sql("j")}) AS hidden_jobs
        FROM jobs j
        WHERE j.source_id IS NOT NULL
          AND (({open_jobs_sql("j")}) OR {job_check_mode.hidden_job_sql("j")})
        GROUP BY j.source_id
    ) n
    JOIN sources s ON s.id = n.source_id
    WHERE s.status IN ('active', 'paused')
"""

_TOTALS = (
    ("checked", "checked"),
    ("kept", "kept"),
    ("removed", "removed"),
    ("hidden", "hidden"),
    ("restored", "restored"),
    ("cant_tell", "can't tell"),
    ("cant_tell_no_fetch", "can't tell without fetch"),
    ("waiting", "waiting"),
)

# Most serious first: the first one names the subject.
_ALERT_LABELS = {
    "brake_day": "daily brake",
    "brake_week": "seven-day brake",
    "brake": "brake",
    "outage": "outage",
    "network": "network failures",
    "controls": "control checks failed",
    "error": "run error",
    "late": "run too late",
    "skipped": "day skipped",
    "time_limit": "time limit",
    "cap": "check cap",
    "guarded": "jobs guarded",
}
_OUTAGE_REASONS = {
    "read_share": "too few sources read successfully in 96 hours",
    "crawl_volume": "too few crawls in 24 hours",
    "failure_rate": "half or more of the crawls in 24 hours failed",
    "overdue": "too many sources overdue",
}
_HOLD_ALERT = (
    "on hold",
    "The per-job check is on hold: no checks, hides or expiries. Crawls still restore the"
    " hidden jobs they see, and D-7 stays off.",
)
_UNREADABLE_ALERT = (
    "results unavailable",
    "Today's per-job check results could not be read.",
)


@dataclass
class MailInputs:
    """What one mail needs from the database."""
    row: Optional[dict] = None
    names: dict = field(default_factory=dict)
    reads: list = field(default_factory=list)
    expired_today: int = 0
    still_hidden: int = 0
    history: list = field(default_factory=list)
    earlier_projection: Optional[tuple] = None


@dataclass
class MailSection:
    """Lines for the composers and the alert named in the subject."""
    lead: list = field(default_factory=list)
    tail: list = field(default_factory=list)
    closing: Optional[list] = None
    subject_alert: Optional[str] = None

    def subject(self, base: str) -> str:
        return f"[ALERT: {self.subject_alert}] {base}" if self.subject_alert else base


# --- reading values ---------------------------------------------------------------------------


def _json(value: Any) -> Any:
    if isinstance(value, (str, bytes)):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def _obj(value: Any) -> Mapping:
    value = _json(value)
    return value if isinstance(value, Mapping) else {}


def _list(value: Any) -> list:
    value = _json(value)
    return list(value) if isinstance(value, (list, tuple)) else []


def _int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _code(value: Any) -> str:
    return _CODE_RE.sub("_", str(value or "").strip().lower()).strip("_")[:40]


def _name(value: Any) -> str:
    return " ".join(str(value or "").split()) or "Unnamed source"


def _utc(value: Any) -> Optional[datetime]:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _day_text(value: Any) -> str:
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return "unknown day"


def _label(names: Mapping, source_id: Any) -> str:
    return _name(names[str(source_id)]) if str(source_id) in names else "Unknown source"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# --- loading ----------------------------------------------------------------------------------


def load_inputs(cur, mode: str, day: date) -> MailInputs:
    """Everything the section shows. ``cur`` is a RealDictCursor."""
    inputs = MailInputs()
    cur.execute(SOURCE_READS_SQL)
    inputs.reads = [dict(r) for r in cur.fetchall()]
    inputs.still_hidden = sum(_int(r.get("hidden_jobs")) for r in inputs.reads)
    if mode != job_check_mode.REPORT:
        inputs.expired_today = day_counts(cur)["expired_today"]
    if mode == job_check_mode.HOLD:
        return inputs
    cur.execute(DAY_SQL, (day,))
    row = cur.fetchone()
    inputs.row = dict(row) if row else None
    cur.execute(SOURCE_NAMES_SQL)
    inputs.names = {str(r["id"]): r["org_name"] for r in cur.fetchall()}
    if mode == job_check_mode.REPORT:
        cur.execute(REPORT_HISTORY_SQL, (day,))
        inputs.history = [dict(r) for r in cur.fetchall()]
        if not (inputs.row and inputs.row.get("mode") == mode
                and _obj(inputs.row.get("projection"))):
            cur.execute(EARLIER_PROJECTION_SQL, (day,))
            earlier = cur.fetchone()
            if earlier:
                inputs.earlier_projection = (earlier["day"], _obj(earlier["projection"]))
    return inputs


# --- alerts -----------------------------------------------------------------------------------


def alert_codes(row: Mapping) -> list[str]:
    """The row's alerts, most serious first. A braked or skipped day always has one."""
    counts = _obj(row.get("counts"))
    codes: list[str] = []
    for raw in _list(counts.get("alerts")):
        code = _code(raw)
        if code and code not in codes:
            codes.append(code)
    state = row.get("state")
    if state == "braked" and not {"brake_day", "brake_week"} & set(codes):
        codes.append("brake")
    if state == "skipped":
        reason = _code(counts.get("skip_reason")) or "skipped"
        if reason not in codes:
            codes.append(reason)
    order = list(_ALERT_LABELS)
    return sorted(codes, key=lambda c: order.index(c) if c in order else len(order))


def _alert_label(code: str) -> str:
    return _ALERT_LABELS.get(code, code.replace("_", " "))


def _alert_text(code: str, counts: Mapping) -> str:
    proposed = _int(counts.get("removals_proposed"))
    discarded = _int(counts.get("removals_discarded"))
    held = f" ({discarded} discarded)" if discarded else ""
    if code == "brake_day":
        return (f"Daily brake: {proposed} jobs to remove or hide, limit"
                f" {_int(counts.get('brake_day'))}. None removed or hidden today.")
    if code == "brake_week":
        return (f"Seven-day brake: {proposed} jobs to remove or hide today,"
                f" {_int(counts.get('week_removals'))} counted over seven days, limit"
                f" {_int(counts.get('brake_week'))}. None removed or hidden today.")
    if code == "brake":
        return f"Brake: {proposed} jobs to remove or hide. None removed or hidden today."
    if code == "outage":
        reasons = [_OUTAGE_REASONS.get(_code(r), _code(r).replace("_", " "))
                   for r in _list(counts.get("outage_reasons")) if _code(r)]
        why = f" ({'; '.join(reasons)})" if reasons else ""
        return f"Outage: our crawler or network looks down{why}. Nothing removed or hidden."
    if code == "network":
        return (f"Network failures on {_int(counts.get('network_failures'))} checks."
                f" Today's removals discarded{held}.")
    if code == "controls":
        return (f"Control checks: {_int(counts.get('controls_open'))} of"
                f" {_int(counts.get('controls_fetched'))} recently seen jobs read as open."
                f" Today's removals discarded{held}.")
    if code == "error":
        return "The per-job check run failed."
    if code == "late":
        return "The per-job check run started too late and skipped today."
    if code == "skipped":
        return "The per-job check skipped today."
    if code == "time_limit":
        return (f"Time limit reached: {_plural(_int(counts.get('waiting')), 'job')} waiting,"
                " unchanged.")
    if code == "cap":
        return (f"Check cap reached (daily {_int(counts.get('cap'))}, per source"
                f" {_int(counts.get('source_cap'))}):"
                f" {_plural(_int(counts.get('waiting')), 'job')} waiting, unchanged.")
    if code == "guarded":
        return (f"{_plural(_int(counts.get('guarded')), 'job')} spared: their source had no"
                " recent crawl attempt.")
    return f"Per-job check alert: {_alert_label(code)}."


def _finished(row: Optional[Mapping], mode: str) -> bool:
    return bool(row) and row.get("mode") == mode and row.get("state") != "running"


def _alerts(row: Optional[Mapping], mode: str) -> list[tuple[str, str]]:
    if not row:
        return [("no run today", "No per-job check run was recorded today.")]
    if row.get("mode") != mode:
        return [("no run today",
                 f"Today's per-job check ran in {_code(row.get('mode')) or 'another'} mode;"
                 f" the first {mode} run is tomorrow.")]
    counts = _obj(row.get("counts"))
    out = []
    if row.get("state") == "running":
        started = _utc(row.get("started_at"))
        since = f" (started {started:%H:%M} UTC)" if started else ""
        out.append(("run unfinished",
                    f"Today's per-job check had not finished{since};"
                    f" {_plural(_int(row.get('checks_used')), 'check')} used so far."))
    out.extend((_alert_label(c), _alert_text(c, counts)) for c in alert_codes(row))
    return out


def _subject_alert(alerts: list[tuple[str, str]]) -> Optional[str]:
    if not alerts:
        return None
    more = f" +{len(alerts) - 1} more" if len(alerts) > 1 else ""
    return f"per-job check {alerts[0][0]}{more}"


# --- sections ---------------------------------------------------------------------------------


def _next_due(row: Mapping, now: datetime) -> str:
    if row.get("status") == "paused":
        changed = _utc(row.get("updated_at"))
        if changed is None or changed + PAUSED_RETRY_AFTER <= now:
            return "weekly retry due now"
        return f"weekly retry from {(changed + PAUSED_RETRY_AFTER).date().isoformat()}"
    due = _utc(row.get("next_run_at"))
    if due is None:
        return "next crawl not scheduled"
    if due <= now:
        return f"next crawl overdue since {due.date().isoformat()}"
    return f"next crawl {due.date().isoformat()}"


def unread_lines(reads: Iterable[Mapping], now: datetime) -> list[str]:
    """Sources with open or hidden jobs and no successful read for 78 hours."""
    found = []
    for row in reads:
        at_risk, hidden = _int(row.get("open_jobs")), _int(row.get("hidden_jobs"))
        if not (at_risk or hidden):
            continue
        last = _utc(row.get("last_read_at"))
        since = last or _utc(row.get("created_at"))
        age = now - since if since is not None else None
        if age is not None and age < UNREAD_AFTER:
            continue
        days = age.days if age is not None else 0
        span = f"{_plural(days, 'day')} unread" if last else "never read"
        name = _name(row.get("org_name"))
        if row.get("status") == "paused":
            name += " (paused)"
        found.append(((-at_risk, -hidden, -days, name, str(row.get("id"))),
                      f"{name} — {span}, {at_risk} at risk, {hidden} hidden,"
                      f" {_next_due(row, now)}"))
    return [line for _, line in sorted(found)]


def _capped(lines: list[str], limit: Optional[int], indent: str = "  ") -> list[str]:
    shown = lines if limit is None else lines[:limit]
    out = [f"{indent}- {line}" for line in shown]
    if len(lines) > len(shown):
        out.append(f"{indent}- and {_plural(len(lines) - len(shown), 'more source')}")
    return out


def _unread_block(inputs: MailInputs, now: datetime, limit: Optional[int] = None) -> list[str]:
    lines = unread_lines(inputs.reads, now)
    title = (f"Sources not read for 3 days ({len(lines)}; no successful read in 78 hours,"
             " at risk = open jobs):")
    return [title, *(_capped(lines, limit) or ["  (none)"])]


def _totals_lines(counts: Mapping, still_hidden: int) -> list[str]:
    parts = [f"{label} {_int(counts.get(key))}" for key, label in _TOTALS]
    parts.append(f"still hidden {still_hidden}")
    lines = [f"  - {', '.join(parts)}"]
    extra = []
    if _int(counts.get("due")):
        extra.append(f"due {_int(counts.get('due'))}")
    if _int(counts.get("superseded")):
        extra.append(f"superseded copies {_int(counts.get('superseded'))}")
    if _int(counts.get("allowance_removals")):
        extra.append(f"removals under allowance {_int(counts.get('allowance_removals'))}")
    if extra:
        lines.append(f"  - {', '.join(extra)}")
    return lines


def _source_lines(row: Mapping, names: Mapping, limit: Optional[int] = None) -> list[str]:
    waiting, unclear = [], []
    for source_id, raw in _obj(row.get("per_source")).items():
        src = _obj(raw)
        name = _label(names, source_id)
        n = _int(src.get("waiting"))
        if n:
            waiting.append((-n, name, str(source_id), f"{name} {n}"))
        fetched, unfetched = _int(src.get("cant_tell")), _int(src.get("cant_tell_no_fetch"))
        total = fetched + unfetched
        if total >= CANT_TELL_MIN:
            system = _code(src.get("system"))
            who = f"{name} ({system})" if system else name
            split = f" ({unfetched} without fetch)" if unfetched else ""
            unclear.append((-total, name, str(source_id), f"{who} — {total} can't tell{split}"))
    lines = []
    if waiting:
        lines.append("  - Waiting by source: " + ", ".join(w[3] for w in sorted(waiting)))
    if unclear:
        lines.append(f"  Sources with {CANT_TELL_MIN} or more can't-tell jobs:")
        lines.extend(_capped([u[3] for u in sorted(unclear)], limit, "    "))
    return lines


def _closing_lines(expired_today: Optional[int]) -> list[str]:
    if expired_today is None:
        return []
    return ["Closing (today, database day):",
            f"  - Expired (all reasons, expired_at today): {expired_today}"]


def _validation_lines(history: list[Mapping]) -> list[str]:
    done = sum(1 for h in history if h.get("state") in ("applied", "braked"))
    opened = wrong = closed = found = other_closed = other_found = refused = 0
    systems: dict[str, list[int]] = {}
    for h in history:
        for raw in _list(h.get("validation")):
            v = _obj(raw)
            expected, verdict = v.get("expected"), v.get("verdict")
            system = systems.setdefault(_code(v.get("system")) or "unknown", [0, 0, 0, 0])
            if v.get("outcome") == "refused":
                refused += 1
                system[3] += 1
            if expected == "open":
                opened += 1
                if verdict == "closed":
                    wrong += 1
                    system[0] += 1
            elif expected == "closed":
                if v.get("validated") is True:
                    closed += 1
                    system[1] += 1
                    if verdict == "closed":
                        found += 1
                        system[2] += 1
                else:
                    other_closed += 1
                    other_found += verdict == "closed"
    share = f" ({found * 100 // closed}%)" if closed else ""
    lines = [
        "Validation so far:",
        f"  - Complete days: {done} of {len(history)} recorded (pass: 6 of 7)",
        f"  - Known-open jobs called closed: {wrong} of {opened}"
        f" (pass: 0 in at least {OPEN_SAMPLE_NEEDED})",
        f"  - Known-closed jobs called closed on validated systems: {found} of {closed}{share}"
        f" (pass: {CLOSED_SHARE_NEEDED}% of at least {CLOSED_SAMPLE_NEEDED})",
    ]
    if other_closed:
        lines.append("  - Known-closed jobs called closed on other systems:"
                     f" {other_found} of {other_closed}")
    lines.append(f"  - Validation checks refused: {refused}")
    misses = []
    for name, (bad, n, ok, no) in systems.items():
        bits = []
        if bad:
            bits.append(f"{bad} known-open called closed")
        if n > ok:
            bits.append(f"{n - ok} of {n} known-closed missed")
        if no:
            bits.append(f"{no} refused")
        if bits:
            misses.append(((-bad, -(n - ok), -no, name), f"{name}: {', '.join(bits)}"))
    misses.sort()
    if misses:
        lines.append("  Systems with misses or refusals:")
        lines.extend(f"    - {text}" for _, text in misses[:SYSTEMS_SHOWN])
        if len(misses) > SYSTEMS_SHOWN:
            lines.append(f"    - and {len(misses) - SYSTEMS_SHOWN} more systems")
    return lines


def _projection_entry(entry: Mapping, names: Mapping, limit: int, prefix: str = "") -> list[str]:
    lines = [f"  - {prefix}{_day_text(entry.get('day'))}: removed {_int(entry.get('removed'))},"
             f" hidden {_int(entry.get('hidden'))}"]
    rows = []
    for source_id, raw in _obj(entry.get("per_source")).items():
        src = _obj(raw)
        removed, hidden = _int(src.get("removed")), _int(src.get("hidden"))
        if removed or hidden:
            rows.append((-(removed + hidden), _label(names, source_id), str(source_id),
                         removed, hidden))
    rows.sort()
    lines.extend(f"      {name}: removed {r}, hidden {h}" for _, name, _, r, h in rows[:limit])
    rest = rows[limit:]
    if rest:
        lines.append(f"      and {_plural(len(rest), 'more source')}: removed"
                     f" {sum(x[3] for x in rest)}, hidden {sum(x[4] for x in rest)}")
    return lines


def _projection_lines(projection: Mapping, names: Mapping, made_on: Any = None) -> list[str]:
    title = "Projected removals if switched on that day"
    title += f" (from the run of {_day_text(made_on)}):" if made_on else ":"
    lines = [title]
    for entry in _list(projection.get("days"))[:PROJECTION_DAYS]:
        lines.extend(_projection_entry(_obj(entry), names, DAY_SOURCES_SHOWN))
    switch_on = _obj(projection.get("switch_on"))
    if switch_on:
        lines.extend(_projection_entry(switch_on, names, SWITCH_ON_SOURCES_SHOWN,
                                       "Planned switch-on "))
    return lines if len(lines) > 1 else [title, "  (none recorded)"]


# --- the three layouts ------------------------------------------------------------------------


def _still_hidden(counts: Mapping, fallback: int) -> int:
    value = counts.get("still_hidden")
    return fallback if value is None else _int(value)


def _live(inputs: MailInputs, now: datetime) -> MailSection:
    row = inputs.row
    alerts = _alerts(row, job_check_mode.LIVE)
    lead: list[str] = []
    if alerts:
        lead += ["ALERTS:", *(f"  - {text}" for _, text in alerts), ""]
    lead += [*_unread_block(inputs, now), "", "Per-job checks today:"]
    if _finished(row, job_check_mode.LIVE):
        counts = _obj(row.get("counts"))
        lead += _totals_lines(counts, _still_hidden(counts, inputs.still_hidden))
        lead += _source_lines(row, inputs.names)
    else:
        lead.append(f"  - No results yet; still hidden {inputs.still_hidden}")
    return MailSection(lead=lead, closing=_closing_lines(inputs.expired_today),
                       subject_alert=_subject_alert(alerts))


def _hold(inputs: MailInputs, now: datetime) -> MailSection:
    lead = ["ALERTS:", f"  - {_HOLD_ALERT[1]}", "", *_unread_block(inputs, now), "",
            "Per-job checks today:", f"  - On hold; still hidden {inputs.still_hidden}"]
    return MailSection(lead=lead, closing=_closing_lines(inputs.expired_today),
                       subject_alert=_subject_alert([_HOLD_ALERT]))


def _report(inputs: MailInputs, now: datetime) -> MailSection:
    row = inputs.row
    ours = row if row and row.get("mode") == job_check_mode.REPORT else {}
    number = _int(ours.get("report_day"))
    which = f", day {number}" if number else ""
    tail = [f"Per-job check, REPORT ONLY{which} (no job was changed):"]
    alerts = _alerts(row, job_check_mode.REPORT)
    if alerts:
        tail += ["Alerts:",
                 *(f"  - {text}" for _, text in alerts), ""]
    tail += [*_unread_block(inputs, now, REPORT_UNREAD_SHOWN), "", "What would have happened:"]
    if _finished(row, job_check_mode.REPORT):
        counts = _obj(row.get("counts"))
        tail += _totals_lines(counts, _still_hidden(counts, 0))
        tail += _source_lines(row, inputs.names, CANT_TELL_SOURCES_SHOWN)
    else:
        tail.append("  (no results yet)")
    tail += ["", *_validation_lines(inputs.history), ""]
    projection = _obj(ours.get("projection"))
    if not projection and inputs.earlier_projection:
        made_on, projection = inputs.earlier_projection
        tail += _projection_lines(projection, inputs.names, made_on)
    else:
        tail += _projection_lines(projection, inputs.names)
    return MailSection(tail=tail)


def build_section(mode: str, inputs: MailInputs, now: datetime) -> MailSection:
    now = _utc(now)
    if mode == job_check_mode.LIVE:
        return _live(inputs, now)
    if mode == job_check_mode.HOLD:
        return _hold(inputs, now)
    return _report(inputs, now)


def _fallback(mode: str, d7_counts: Optional[Mapping]) -> MailSection:
    if mode == job_check_mode.REPORT:
        return MailSection(tail=["Per-job check, REPORT ONLY: today's results could not be"
                                 " read."])
    alerts = [_HOLD_ALERT, _UNREADABLE_ALERT] if mode == job_check_mode.HOLD \
        else [_UNREADABLE_ALERT]
    expired = _int(d7_counts.get("expired_today")) if d7_counts else None
    return MailSection(lead=["ALERTS:", *(f"  - {text}" for _, text in alerts)],
                       closing=_closing_lines(expired), subject_alert=_subject_alert(alerts))


def _read(cur, mode: str, day: date, now: datetime) -> MailSection:
    autocommit = getattr(getattr(cur, "connection", None), "autocommit", False) is True
    if not autocommit:
        cur.execute(f"SAVEPOINT {_SAVEPOINT}")
    try:
        job_check_mode.effective_mode(cur)
        section = build_section(mode, load_inputs(cur, mode, day), now)
    except Exception:
        if not autocommit:
            cur.execute(f"ROLLBACK TO SAVEPOINT {_SAVEPOINT}")
            cur.execute(f"RELEASE SAVEPOINT {_SAVEPOINT}")
        raise
    if not autocommit:
        cur.execute(f"RELEASE SAVEPOINT {_SAVEPOINT}")
    return section


def load_section(cur, *, day: date, now: Optional[datetime] = None,
                 d7_counts: Optional[Mapping] = None) -> Optional[MailSection]:
    """The section for today's mail, or None while the rule is off. Never raises."""
    try:
        mode = job_check_mode.configured_mode()
    except Exception as exc:
        logger.warning("[job_check_mail] mode unknown (%s)", redact_exception(exc))
        return _fallback(job_check_mode.LIVE, d7_counts)
    if mode == job_check_mode.OFF:
        return None
    try:
        if mode == job_check_mode.REPORT and job_check_mode.effective_mode(cur) != mode:
            return None
        return _read(cur, mode, day, now or datetime.now(timezone.utc))
    except Exception as exc:
        logger.warning("[job_check_mail] section unavailable in %s mode (%s)",
                       mode, redact_exception(exc))
        return _fallback(mode, d7_counts)
