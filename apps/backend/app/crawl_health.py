"""Daily crawl-health message (W-39 / growth plan §4.1 item 6, decision D1).

Composes failed / partial / refused-challenge / overdue / half-matched sources and
sends via Resend when secrets are set. Missing key or recipient → compose and log
only. Never raises into the crawl scheduler. Logs HTTP status codes and, on an
error, a short safe label — never the API key, Authorization header, or provider
response body.

T2-06: dedicated Zero jobs / sharp drop section (Agent C). T2-07 duplicate-rate
lines (Agent B) append via duplicate_lines — do not invent those metrics here.

The mail splits into new issues, ongoing issues and paused sources, using only sources
and crawl_logs. When the crawl history cannot be read, compose_message's layout is sent.

app.job_check_mail adds the per-job confirmation rule's section while that rule is not off.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib import error, request

from app.log_safety import redact_exception

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
DEFAULT_FROM = "AidJobs Health <onboarding@resend.dev>"
# Resend refuses urllib's default Python-urllib/x.y User-Agent with HTTP 403.
RESEND_USER_AGENT = "AidJobs-crawl-health/1.0"
# Error bodies are only inspected for a short label; never logged whole.
_ERROR_BODY_LIMIT = 2048
_RESEND_ERROR_NAME_RE = re.compile(r"[a-z_]{1,40}")

_REFUSAL_RE = re.compile(
    r"refus(ed|al)|challenge|aws\s*waf|\bHTTP\s+202\b|\bHTTP\s+429\b",
    re.IGNORECASE,
)

# Canary half-drop phrase (contracts/canary.py); string match is a fallback when
# previous kept counts are unavailable on the row.
_SHARP_DROP_RE = re.compile(
    r"less than half of previous",
    re.IGNORECASE,
)
_NO_JOBS_RE = re.compile(r"\bNo jobs found\b", re.IGNORECASE)
_INFRA_TAG_RE = re.compile(r"\(infra\)", re.IGNORECASE)
_MIN_PREVIOUS_KEPT = 5

# orchestrator._update_source records every third empty listing as fail on the source only;
# crawl_logs keeps the run's own warn/ok status.
_EMPTY_ESCALATION = "Empty listing three times in a row"
# orchestrator.WEEKLY_PAUSED_RETRY_MESSAGE replaces that note before the daily mail.
_WEEKLY_RETRY = "weekly paused retry"
# Offsets and counts inside listing_stop change from run to run; HTTP codes are kept.
_STOP_NUMBER_RE = re.compile(r"(HTTP\s+\d+)|\d+", re.IGNORECASE)

HISTORY_RUNS = 30
ONGOING_MIN_RUNS = 2
ONGOING_MIN_AGE = timedelta(days=3)
_HISTORY_SAVEPOINT = "crawl_health_history"
_PAUSED_MESSAGE_LIMIT = 200

_SECTIONS = (
    ("failed", "Failed"),
    ("infrastructure", "Infrastructure"),
    ("partial", "Partial (listing incomplete or warn)"),
    ("zero_jobs_sharp_drop", "Zero jobs / sharp drop"),
    ("refused_challenge", "Refused / challenge"),
    ("overdue", "Overdue vs target"),
    ("half_matched", "Half-matched (did not count)"),
)
# Infrastructure's (infra) tag is not in crawl_logs and Overdue depends on next_run_at,
# so neither has a history to walk; both stay in the main sections.
_ONGOING_LABELS = {
    "failed": "failed",
    "partial": "partial",
    "zero_jobs_sharp_drop": "zero jobs",
    "refused_challenge": "refused / challenge",
    "half_matched": "half-matched",
}
_RUN_FIELDS = (
    "listing_complete", "listing_stop", "counted", "matched_active", "active_at_start",
    "found", "valid_count", "observed",
)


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _source_label(row: Dict[str, Any]) -> str:
    name = (row.get("org_name") or "").strip() or "Unnamed source"
    return name


def _as_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _current_kept(row: Dict[str, Any]) -> Optional[int]:
    """valid_count + observed for the latest finished run; None when valid_count unknown."""
    valid = _as_int(row.get("valid_count"))
    if valid is None:
        return None
    observed = _as_int(row.get("observed")) or 0
    return max(0, valid) + max(0, observed)


def _previous_kept(row: Dict[str, Any]) -> Optional[int]:
    """Previous finished run kept count; None when previous valid_count unknown."""
    valid = _as_int(row.get("prev_valid_count"))
    if valid is None:
        return None
    observed = _as_int(row.get("prev_observed")) or 0
    return max(0, valid) + max(0, observed)


def is_zero_jobs_row(row: Dict[str, Any]) -> bool:
    """Successful listing read with zero jobs (not a hard fetch failure)."""
    status = (row.get("last_crawl_status") or "").lower()
    if status in ("fail", "failed"):
        return False
    found = _as_int(row.get("found"))
    message = row.get("last_crawl_message") or ""
    if found == 0 and status in ("ok", "warn", ""):
        return True
    if status in ("ok", "warn") and _NO_JOBS_RE.search(message):
        return True
    return False


def is_sharp_drop_row(row: Dict[str, Any]) -> bool:
    """Half-drop vs previous kept (recompute preferred; canary phrase as fallback)."""
    status = (row.get("last_crawl_status") or "").lower()
    if status in ("fail", "failed"):
        return False
    previous = _previous_kept(row)
    current = _current_kept(row)
    if previous is not None and current is not None:
        if previous >= _MIN_PREVIOUS_KEPT and current * 2 < previous:
            return True
    message = row.get("last_crawl_message") or ""
    return bool(_SHARP_DROP_RE.search(message))


def classify_sources(
    rows: List[Dict[str, Any]], *, now: Optional[datetime] = None
) -> Dict[str, List[str]]:
    """Bucket active sources into health categories (a source may appear in several).

    Zero-job / sharp-drop rows get a dedicated section and are excluded from Partial
    so the mail stays scannable (T2-06).
    """
    # Late import: orchestrator calls this module from the scheduler loop.
    from orchestrator import overdue_hours, resolve_base_freq_days

    if now is None:
        now = datetime.now(timezone.utc)
    buckets: Dict[str, List[str]] = {
        "failed": [],
        "partial": [],
        "refused_challenge": [],
        "overdue": [],
        "half_matched": [],
        "zero_jobs_sharp_drop": [],
        "infrastructure": [],
    }
    for row in rows:
        if (row.get("status") or "") == "deleted":
            continue
        label = _source_label(row)
        status = (row.get("last_crawl_status") or "").lower()
        message = row.get("last_crawl_message") or ""
        listing_complete = row.get("listing_complete")
        listing_stop = row.get("listing_stop") or ""
        counted = row.get("counted")
        matched = row.get("matched_active")
        active_at_start = row.get("active_at_start")

        zero_jobs = is_zero_jobs_row(row)
        sharp_drop = is_sharp_drop_row(row)
        if zero_jobs or sharp_drop:
            tags = []
            if zero_jobs:
                tags.append("zero jobs")
            if sharp_drop:
                prev = _previous_kept(row)
                cur = _current_kept(row)
                if prev is not None and cur is not None:
                    tags.append(f"sharp drop kept {cur} of previous {prev}")
                else:
                    tags.append("sharp drop")
            buckets["zero_jobs_sharp_drop"].append(f"{label} ({'; '.join(tags)})")

        infra_fail = status in ("fail", "failed") and bool(_INFRA_TAG_RE.search(message))
        if infra_fail:
            buckets["infrastructure"].append(label)
        elif status in ("fail", "failed"):
            buckets["failed"].append(label)

        # Partial: listing incomplete / other warns — not the dedicated empty/drop set.
        if (status == "warn" or listing_complete is False) and not (
            zero_jobs or sharp_drop
        ):
            buckets["partial"].append(label)

        if _REFUSAL_RE.search(message) or _REFUSAL_RE.search(listing_stop):
            buckets["refused_challenge"].append(label)

        next_run = row.get("next_run_at")
        if next_run is not None and (row.get("status") or "") == "active":
            if getattr(next_run, "tzinfo", None) is None:
                next_run = next_run.replace(tzinfo=timezone.utc)
            target_days = resolve_base_freq_days(
                row.get("crawl_frequency_days"), row.get("org_type")
            )
            # Overdue vs target: past due by more than one full target interval.
            if overdue_hours(next_run, now=now) > (target_days * 24.0):
                buckets["overdue"].append(
                    f"{label} (target {target_days:g}d, overdue "
                    f"{overdue_hours(next_run, now=now) / 24.0:.1f}d)"
                )

        # Half-matched non-counting: complete listing that did not reach the half-match bar.
        if (
            listing_complete is True
            and counted is False
            and matched is not None
            and active_at_start is not None
            and active_at_start > 0
            and matched * 2 < active_at_start
        ):
            buckets["half_matched"].append(
                f"{label} (matched {matched} of {active_at_start} open at start)"
            )

    return buckets


def _lead_lines(job_check: Any) -> List[str]:
    """The per-job check's lines that open the mail (app.job_check_mail.MailSection)."""
    return [*job_check.lead, ""] if job_check is not None and job_check.lead else []


def _closing_lines(d7_lines: Optional[List[str]], job_check: Any) -> Optional[List[str]]:
    """D-7's lines, or the per-job check's once it replaces D-7."""
    if job_check is not None and job_check.closing is not None:
        return job_check.closing
    return d7_lines


def _tail_lines(job_check: Any) -> List[str]:
    return [*job_check.tail, ""] if job_check is not None and job_check.tail else []


def compose_message(
    buckets: Dict[str, List[str]],
    *,
    day: date,
    d7_lines: Optional[List[str]] = None,
    # T2-07 (Agent B): duplicate-rate appendix. Do not rename; T2-06 (Agent C) adds its
    # own empty/drop/pause section parameters alongside this hook without replacing it.
    duplicate_lines: Optional[List[str]] = None,
    job_check: Any = None,
) -> str:
    """Plain-text crawl-health body. Empty categories are stated so silence is not ambiguous."""
    sections = [
        ("Failed", buckets.get("failed") or []),
        ("Infrastructure", buckets.get("infrastructure") or []),
        ("Partial (listing incomplete or warn)", buckets.get("partial") or []),
        ("Zero jobs / sharp drop", buckets.get("zero_jobs_sharp_drop") or []),
        ("Refused / challenge", buckets.get("refused_challenge") or []),
        ("Overdue vs target", buckets.get("overdue") or []),
        ("Half-matched (did not count)", buckets.get("half_matched") or []),
        # T2-06 (Agent C): insert empty / sharp-drop / pause sections here (or via
        # dedicated kwargs), without changing duplicate_lines below.
    ]
    lines = [f"AidJobs crawl health — {day.isoformat()} UTC", "", *_lead_lines(job_check)]
    d7_lines = _closing_lines(d7_lines, job_check)
    any_issue = False
    for title, items in sections:
        lines.append(f"{title}:")
        if items:
            any_issue = True
            for item in items:
                lines.append(f"  - {item}")
        else:
            lines.append("  (none)")
        lines.append("")
    if not any_issue:
        lines.append("No crawl-health issues for active sources today.")
        lines.append("")
    if d7_lines:
        lines.extend(d7_lines)
        lines.append("")
    # T2-07: always after D-7 when present (Agent C: append your sections without
    # moving or renaming this block).
    if duplicate_lines:
        lines.extend(duplicate_lines)
        lines.append("")
    lines.extend(_tail_lines(job_check))
    return "\n".join(lines).rstrip() + "\n"


def load_source_health_rows(cur) -> List[Dict[str, Any]]:
    """Latest finished crawl per source, plus scheduling columns, for classification.

    Includes found / valid_count / observed and the previous finished run's kept inputs
    so Zero jobs / sharp drop can recompute without string-matching alone (T2-06).
    """
    lasting = "false"
    try:
        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'sources'
                  AND column_name = 'lasting_pause')
            """
        )
        found = cur.fetchone()
        flag = None
        if found is not None:
            flag = found["exists"] if isinstance(found, dict) else found[0]
        if flag is True:
            lasting = "COALESCE(s.lasting_pause, false)"
    except Exception:
        lasting = "false"
    sql = f"""
        SELECT s.id, s.org_name, s.status, s.org_type, s.crawl_frequency_days,
               s.next_run_at, s.last_crawl_status, s.last_crawl_message,
               s.last_crawled_at, r.ran_at AS last_run_at,
               {lasting} AS lasting_pause,
               r.listing_complete, r.listing_stop, r.counted,
               r.matched_active, r.active_at_start,
               r.found, r.valid_count, r.observed,
               p.valid_count AS prev_valid_count, p.observed AS prev_observed
        FROM sources s
        LEFT JOIN LATERAL (
            SELECT listing_complete, listing_stop, counted, matched_active, active_at_start,
                   found, valid_count, observed, ran_at
            FROM crawl_logs
            WHERE source_id = s.id
              AND status IS DISTINCT FROM 'running'
              AND (run_kind IS NULL OR run_kind <> 'blank_desc_enrich')
            ORDER BY ran_at DESC
            LIMIT 1
        ) r ON TRUE
        LEFT JOIN LATERAL (
            SELECT valid_count, observed
            FROM crawl_logs
            WHERE source_id = s.id
              AND status IS DISTINCT FROM 'running'
              AND (run_kind IS NULL OR run_kind <> 'blank_desc_enrich')
              AND (r.ran_at IS NULL OR ran_at < r.ran_at)
            ORDER BY ran_at DESC
            LIMIT 1
        ) p ON TRUE
        WHERE s.status IS DISTINCT FROM 'deleted'
        ORDER BY s.org_name NULLS LAST, s.id
        """
    cur.execute(sql)
    return [dict(row) for row in cur.fetchall()]


def load_crawl_history(cur, source_ids: Sequence[Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Recent finished runs per source, newest first, with load_source_health_rows' filters.

    One run beyond HISTORY_RUNS is read so the oldest run in the window still has its
    previous kept count for the sharp-drop check.
    """
    ids = [str(source_id) for source_id in source_ids]
    if not ids:
        return {}
    cur.execute(
        """
        SELECT s.id::text AS source_id, r.*
        FROM unnest(%s::uuid[]) AS s(id)
        JOIN LATERAL (
            SELECT ran_at, status, message, listing_complete, listing_stop, counted,
                   matched_active, active_at_start, found, valid_count, observed
            FROM crawl_logs
            WHERE source_id = s.id
              AND status IS DISTINCT FROM 'running'
              AND (run_kind IS NULL OR run_kind <> 'blank_desc_enrich')
            ORDER BY ran_at DESC
            LIMIT %s
        ) r ON TRUE
        ORDER BY s.id, r.ran_at DESC
        """,
        (ids, HISTORY_RUNS + 1),
    )
    history: Dict[str, List[Dict[str, Any]]] = {}
    for row in cur.fetchall():
        run = dict(row)
        history.setdefault(str(run.pop("source_id")), []).append(run)
    return history


def _utc(value: Any) -> Optional[datetime]:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _run_row(row: Dict[str, Any], runs: List[Dict[str, Any]], index: int) -> Dict[str, Any]:
    """The source as it stood after runs[index], using that run's own status and message."""
    run = runs[index]
    previous = runs[index + 1] if index + 1 < len(runs) else {}
    view = dict(row)
    for field in _RUN_FIELDS:
        view[field] = run.get(field)
    view.update(
        last_crawl_status=run.get("status"),
        last_crawl_message=run.get("message"),
        prev_valid_count=previous.get("valid_count"),
        prev_observed=previous.get("observed"),
        next_run_at=None,
    )
    return view


def _is_empty_escalation(row: Dict[str, Any]) -> bool:
    status = (row.get("last_crawl_status") or "").lower()
    message = row.get("last_crawl_message") or ""
    return status in ("fail", "failed") and (
        _EMPTY_ESCALATION in message or message == _WEEKLY_RETRY
    )


def _stop_shape(stop: Any) -> str:
    return _STOP_NUMBER_RE.sub(lambda m: m.group(1) or "#", stop or "")


def _issue_kind(row: Dict[str, Any], bucket: str) -> str:
    if bucket == "zero_jobs_sharp_drop":
        return "zero jobs" if is_zero_jobs_row(row) else "sharp drop"
    return _ONGOING_LABELS[bucket]


def _same_issue(row: Dict[str, Any], bucket: str, kind: str, view: Dict[str, Any],
                now: datetime) -> bool:
    if bucket == "zero_jobs_sharp_drop":
        if kind == "zero jobs":
            return is_zero_jobs_row(view)
        return is_sharp_drop_row(view) and not is_zero_jobs_row(view)
    if bucket == "partial" and _stop_shape(view.get("listing_stop")) != _stop_shape(
        row.get("listing_stop")
    ):
        return False
    return bool(classify_sources([view], now=now)[bucket])


def _is_infra_failure(run: Dict[str, Any]) -> bool:
    """crawl_logs has no (infra) tag; recover the failures its markers identify."""
    from app.failure_class import FAILURE_INFRA, classify_failure_class

    status = (run.get("status") or "").lower()
    return status in ("fail", "failed") and classify_failure_class(
        status=status, message=run.get("message")
    ) == FAILURE_INFRA


def _streak(row: Dict[str, Any], bucket: str, kind: str, runs: List[Dict[str, Any]],
            now: datetime) -> Tuple[int, Optional[datetime], bool]:
    """Runs in the streak, the earliest one's time, and whether it may go further back.

    Interrupted runs neither count nor break a streak.
    """
    count = 0
    since: Optional[datetime] = None
    for index in range(min(len(runs), HISTORY_RUNS)):
        run = runs[index]
        ran_at = _utc(run.get("ran_at"))
        if ran_at is None:
            return count, since, False
        if (run.get("status") or "").lower() == "interrupted":
            continue
        if bucket == "failed" and index > 0 and _is_infra_failure(run):
            return count, since, False
        if not _same_issue(row, bucket, kind, _run_row(row, runs, index), now):
            return count, since, False
        count += 1
        since = ran_at
    return count, since, len(runs) > HISTORY_RUNS


def _paused_line(row: Dict[str, Any]) -> str:
    last = _utc(row.get("last_run_at")) or _utc(row.get("last_crawled_at"))
    when = last.date().isoformat() if last else "unknown"
    message = " ".join((row.get("last_crawl_message") or "").split()) or "(no message)"
    if len(message) > _PAUSED_MESSAGE_LIMIT:
        message = message[: _PAUSED_MESSAGE_LIMIT - 1].rstrip() + "…"
    return f"{_source_label(row)} — last crawl {when}: {message}"


def sources_needing_history(
    rows: List[Dict[str, Any]], *, now: Optional[datetime] = None
) -> List[Any]:
    """Ids of unpaused sources flagged in a section that has a history to walk."""
    if now is None:
        now = datetime.now(timezone.utc)
    ids = []
    for row in rows:
        if (row.get("status") or "") in ("paused", "deleted") or row.get("id") is None:
            continue
        buckets = classify_sources([row], now=now)
        if any(buckets[bucket] for bucket in _ONGOING_LABELS):
            ids.append(row["id"])
    return ids


def split_health_issues(
    rows: List[Dict[str, Any]],
    history: Dict[str, List[Dict[str, Any]]],
    *,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """New issues (the usual sections), ongoing issues and paused sources.

    An issue is ongoing when the same classification has held for at least ONGOING_MIN_RUNS
    consecutive runs and the first of them ran at least ONGOING_MIN_AGE ago. The empty-listing
    escalation is classified from its crawl_logs run, so it is one zero-jobs issue.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    now = _utc(now)
    new: Dict[str, List[str]] = classify_sources([], now=now)
    ongoing: Dict[str, List[str]] = {bucket: [] for bucket in _ONGOING_LABELS}
    paused: List[str] = []
    auto_paused: List[str] = []
    lasting_pause: List[str] = []
    for row in rows:
        status = row.get("status") or ""
        if status == "deleted":
            continue
        if status == "paused":
            line = _paused_line(row)
            paused.append(line)
            if row.get("lasting_pause"):
                lasting_pause.append(line)
            else:
                auto_paused.append(line)
            continue
        runs = history.get(str(row.get("id"))) or []
        last_run = _utc(row.get("last_run_at"))
        if last_run is not None:
            # A crawl that finished between the two reads is not part of this row's streak.
            runs = [run for run in runs
                    if _utc(run.get("ran_at")) is None or _utc(run.get("ran_at")) <= last_run]
        current = row
        if runs and _is_empty_escalation(row):
            latest = _run_row(row, runs, 0)
            if is_zero_jobs_row(latest):
                current = dict(row, last_crawl_status=latest["last_crawl_status"],
                               last_crawl_message=latest["last_crawl_message"])
        buckets = classify_sources([current], now=now)
        for bucket, items in buckets.items():
            if not items:
                continue
            if bucket not in _ONGOING_LABELS:
                new[bucket].extend(items)
                continue
            kind = _issue_kind(current, bucket)
            count, since, beyond = _streak(current, bucket, kind, runs, now)
            if count >= ONGOING_MIN_RUNS and since is not None and now - since >= ONGOING_MIN_AGE:
                day = since.date().isoformat()
                if beyond:
                    span = f"since {day} or earlier (at least {count} runs)"
                else:
                    span = f"since {day} ({count} runs)"
                ongoing[bucket].append(f"{_source_label(row)} — {kind} {span}")
            else:
                new[bucket].extend(items)
    return {
        "new": new,
        "ongoing": [line for bucket in _ONGOING_LABELS for line in ongoing[bucket]],
        "paused": paused,
        "auto_paused": auto_paused,
        "lasting_pause": lasting_pause,
    }


def compose_split_message(
    split: Dict[str, Any],
    *,
    day: date,
    d7_lines: Optional[List[str]] = None,
    duplicate_lines: Optional[List[str]] = None,
    job_check: Any = None,
) -> str:
    """Plain-text body with new issues, ongoing issues and paused sources."""
    new = split.get("new") or {}
    ongoing = split.get("ongoing") or []
    paused = split.get("paused") or []
    auto_paused = split.get("auto_paused")
    lasting_pause = split.get("lasting_pause")
    if auto_paused is None and lasting_pause is None:
        auto_paused = paused
        lasting_pause = []
    else:
        auto_paused = auto_paused or []
        lasting_pause = lasting_pause or []
    d7_lines = _closing_lines(d7_lines, job_check)
    lines = [
        f"AidJobs crawl health — {day.isoformat()} UTC",
        "",
        *_lead_lines(job_check),
        "New issues (Infrastructure and Overdue are always listed here):",
        "",
    ]

    def section(title: str, items: List[str]) -> None:
        lines.append(f"{title}:")
        lines.extend([f"  - {item}" for item in items] or ["  (none)"])
        lines.append("")

    any_new = False
    for bucket, title in _SECTIONS:
        items = new.get(bucket) or []
        any_new = any_new or bool(items)
        section(title, items)
    if not any_new:
        if ongoing and paused:
            note = ("No new crawl-health issues today; ongoing issues and paused sources "
                    "are listed below.")
        elif ongoing:
            note = "No new crawl-health issues today; ongoing issues are listed below."
        elif paused or auto_paused or lasting_pause:
            note = ("No crawl-health issues for active sources today; paused sources "
                    "are listed below.")
        else:
            note = "No crawl-health issues for active sources today."
        lines.extend([note, ""])
    section("Ongoing (unchanged)", ongoing)
    section("Auto-paused sources", auto_paused)
    section("Lasting pause", lasting_pause)
    if d7_lines:
        lines.extend(d7_lines)
        lines.append("")
    if duplicate_lines:
        lines.extend(duplicate_lines)
        lines.append("")
    lines.extend(_tail_lines(job_check))
    return "\n".join(lines).rstrip() + "\n"


def _split_with_history(
    cur, rows: List[Dict[str, Any]], now: datetime
) -> Optional[Dict[str, Any]]:
    """The split, or None when the history could not be read. A savepoint keeps a failed
    history query from aborting the surrounding transaction (the day claim)."""
    autocommit = getattr(getattr(cur, "connection", None), "autocommit", False) is True
    if not autocommit:
        cur.execute(f"SAVEPOINT {_HISTORY_SAVEPOINT}")
    try:
        ids = sources_needing_history(rows, now=now)
        history = load_crawl_history(cur, ids) if ids else {}
        split = split_health_issues(rows, history, now=now)
    except Exception as exc:
        if not autocommit:
            cur.execute(f"ROLLBACK TO SAVEPOINT {_HISTORY_SAVEPOINT}")
        logger.warning(
            "[crawl_health] crawl history skipped (%s); using the unsplit layout",
            redact_exception(exc),
        )
        split = None
    if not autocommit:
        cur.execute(f"RELEASE SAVEPOINT {_HISTORY_SAVEPOINT}")
    return split


def _job_check_section(cur, day: date, now: Optional[datetime] = None,
                       d7_counts: Optional[Dict[str, Any]] = None) -> Any:
    """The per-job check's section, or None while that rule is off. Read before the rest of
    the body, under its own savepoint, so a failure there cannot cost the mail."""
    try:
        from app import job_check_mail
    except Exception as exc:
        logger.warning("[crawl_health] per-job check section skipped (%s)",
                       redact_exception(exc))
        return None
    return job_check_mail.load_section(cur, day=day, now=now, d7_counts=d7_counts)


def _compose_body(
    cur,
    *,
    day: date,
    now: Optional[datetime] = None,
    d7_lines: Optional[List[str]] = None,
    job_check: Any = None,
) -> Tuple[str, Dict[str, List[str]]]:
    if now is None:
        now = datetime.now(timezone.utc)
    rows = load_source_health_rows(cur)
    buckets = classify_sources(rows, now=now)
    # Before the duplicate metrics, so a recovered history failure cannot cost them.
    split = _split_with_history(cur, rows, now)
    # T2-07 (Agent B): duplicate-rate metrics. T2-06 (Agent C): load empty/drop/pause
    # lines separately; do not replace this hook.
    duplicate_lines = None
    try:
        from contracts.duplicate_metrics import load_duplicate_mail_lines

        duplicate_lines = load_duplicate_mail_lines(cur)
    except Exception as exc:
        logger.warning(
            "[crawl_health] duplicate metrics skipped (%s)",
            redact_exception(exc),
        )
    extra = {} if job_check is None else {"job_check": job_check}
    if split is None:
        body = compose_message(buckets, day=day, d7_lines=d7_lines,
                               duplicate_lines=duplicate_lines, **extra)
    else:
        body = compose_split_message(split, day=day, d7_lines=d7_lines,
                                     duplicate_lines=duplicate_lines, **extra)
    return body, buckets


def compose_crawl_health_body(
    cur,
    *,
    day: Optional[date] = None,
    now: Optional[datetime] = None,
    d7_lines: Optional[List[str]] = None,
) -> str:
    """Compose the crawl-health body from a RealDictCursor without claiming the day or
    sending mail. Read-only: safe on a read-only transaction."""
    day = day or utc_today()
    job_check = _job_check_section(cur, day, now)
    extra = {} if job_check is None else {"job_check": job_check}
    body, _buckets = _compose_body(cur, day=day, now=now, d7_lines=d7_lines, **extra)
    return body


def claim_utc_day(cur, day: date) -> bool:
    """Insert today's claim. True when this process owns the attempt; False if already claimed."""
    cur.execute(
        """
        INSERT INTO crawl_health_mail (attempted_on, delivery)
        VALUES (%s, 'pending')
        ON CONFLICT (attempted_on) DO NOTHING
        RETURNING attempted_on
        """,
        (day,),
    )
    return cur.fetchone() is not None


def finish_claim(cur, day: date, *, delivery: str, http_status: Optional[int]) -> None:
    cur.execute(
        """
        UPDATE crawl_health_mail
        SET delivery = %s, http_status = %s, attempted_at = NOW()
        WHERE attempted_on = %s
        """,
        (delivery, http_status, day),
    )


class _NoRedirect(request.HTTPRedirectHandler):
    """Refuse redirects so a Bearer token is never replayed to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_RESEND_OPENER = request.build_opener(_NoRedirect())


def resend_error_label(body: bytes) -> str:
    """Short safe label for an error body: Resend's JSON `name`, a Cloudflare 1010, or unknown."""
    text = (body or b"")[:_ERROR_BODY_LIMIT].decode("utf-8", errors="replace")
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        name = parsed.get("name")
        if isinstance(name, str) and _RESEND_ERROR_NAME_RE.fullmatch(name):
            return name
    if "error code: 1010" in text:
        return "cloudflare_1010"
    return "unknown"


def send_resend(*, api_key: str, to_addr: str, from_addr: str, subject: str, text: str) -> int:
    """POST to Resend. Returns the HTTP status code. Never logs the key or response body;
    a non-2xx status logs only the status and resend_error_label(body).

    Redirects are refused (3xx becomes HTTPError). Authorization is unredirected as a
    second defence so a future opener change cannot copy the Bearer token.
    """
    payload = json.dumps(
        {"from": from_addr, "to": [to_addr], "subject": subject, "text": text}
    ).encode("utf-8")
    req = request.Request(
        RESEND_URL,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": RESEND_USER_AGENT,
        },
    )
    # Unredirected: even if redirects were allowed, the key would not follow.
    req.add_unredirected_header("Authorization", f"Bearer {api_key}")
    body = b""
    try:
        with _RESEND_OPENER.open(req, timeout=30) as resp:
            # Drained; only used for the error label, never logged.
            body = resp.read()
            status = int(resp.status)
    except error.HTTPError as exc:
        try:
            body = exc.read(_ERROR_BODY_LIMIT)
        except Exception:
            pass
        status = int(exc.code)
    if not 200 <= status < 300:
        logger.warning(
            "[resend] provider error; http_status=%s; error_label=%s",
            status,
            resend_error_label(body),
        )
    # Treat any redirect status as failure even if a custom opener returned it.
    if 300 <= status < 400:
        return status
    return status


def run_crawl_health_once(
    conn, *, d7_counts: Optional[Dict[str, Any]] = None, expected_day: Optional[date] = None
) -> Optional[Dict[str, Any]]:
    """One attempt per UTC day. Returns a summary, or None when today's attempt already exists.

    The day claim is committed as `pending` before any HTTP call, so a restart after a
    successful send cannot double-mail. Never raises for mail failures: the claim is
    finished as failed/log_only and the scheduler continues. Database errors still
    propagate so the caller can log them.

    d7_counts (optional): closing/hide volume from the daily pass so over-closing stays
    visible in the mail (D-7 / W-69).

    expected_day (optional): claim only this UTC day; None, unclaimed, when today is another.
    """
    day = utc_today()
    if expected_day is not None and day != expected_day:
        return None
    from psycopg2.extras import RealDictCursor  # local import keeps module import light

    d7_lines = None
    if d7_counts:
        from contracts.d7 import format_d7_mail_lines

        d7_lines = format_d7_mail_lines(
            expired_today=int(d7_counts.get("expired_today") or 0),
            unread_suppressed_today=int(d7_counts.get("unread_suppressed_today") or 0),
            unread_suppressed_open=int(d7_counts.get("unread_suppressed_open") or 0),
            shelf_expired=int(d7_counts.get("shelf_expired") or 0),
            shelf_extended=int(d7_counts.get("shelf_extended") or 0),
            shelf_inconclusive=int(d7_counts.get("shelf_inconclusive") or 0),
            d7_ready=bool(d7_counts.get("d7_ready", True)),
        )

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        if not claim_utc_day(cur, day):
            conn.rollback()
            return None
        job_check = _job_check_section(cur, day, d7_counts=d7_counts)
        extra = {} if job_check is None else {"job_check": job_check}
        body, buckets = _compose_body(cur, day=day, d7_lines=d7_lines, **extra)
        # Commit the claim before any provider call (survives kill/restart).
        conn.commit()

    api_key = _env("RESEND_API_KEY")
    to_addr = _env("AIDJOBS_HEALTH_TO")
    from_addr = _env("AIDJOBS_HEALTH_FROM") or DEFAULT_FROM
    subject = f"AidJobs crawl health — {day.isoformat()} UTC"
    if job_check is not None:
        subject = job_check.subject(subject)

    def _finish(delivery: str, http_status: Optional[int]) -> None:
        with conn.cursor() as cur:
            finish_claim(cur, day, delivery=delivery, http_status=http_status)
        conn.commit()

    if not api_key or not to_addr:
        _finish("log_only", None)
        logger.info(
            "[crawl_health] %s UTC: composed only (missing RESEND_API_KEY or "
            "AIDJOBS_HEALTH_TO); delivery=log_only\n%s",
            day.isoformat(),
            body,
        )
        return {
            "day": day.isoformat(),
            "delivery": "log_only",
            "http_status": None,
            "buckets": buckets,
        }

    try:
        status = send_resend(
            api_key=api_key,
            to_addr=to_addr,
            from_addr=from_addr,
            subject=subject,
            text=body,
        )
    except Exception as exc:
        _finish("failed", None)
        logger.error(
            "[crawl_health] %s UTC: send failed (%s); delivery=failed",
            day.isoformat(),
            redact_exception(exc),
        )
        return {
            "day": day.isoformat(),
            "delivery": "failed",
            "http_status": None,
            "buckets": buckets,
        }

    if 200 <= status < 300:
        _finish("sent", status)
        logger.info(
            "[crawl_health] %s UTC: sent; http_status=%s",
            day.isoformat(),
            status,
        )
        return {
            "day": day.isoformat(),
            "delivery": "sent",
            "http_status": status,
            "buckets": buckets,
        }

    _finish("failed", status)
    logger.error(
        "[crawl_health] %s UTC: provider refused; http_status=%s; delivery=failed",
        day.isoformat(),
        status,
    )
    return {
        "day": day.isoformat(),
        "delivery": "failed",
        "http_status": status,
        "buckets": buckets,
    }


__all__ = [
    "classify_sources",
    "compose_crawl_health_body",
    "compose_message",
    "compose_split_message",
    "load_crawl_history",
    "split_health_issues",
    "is_sharp_drop_row",
    "is_zero_jobs_row",
    "run_crawl_health_once",
    "utc_today",
    "DEFAULT_FROM",
]
