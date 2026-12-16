"""Public job-page lifecycle and payload shaping (UX-24).

Closed jobs stay readable for CLOSED_GRACE_DAYS (noindex on the site), then 410 Gone.
Structured-data date rules live on the frontend with the fields this module exposes.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from contracts.captured import present_contact_placeholder

CLOSED_GRACE_DAYS = 30

# Whitelist for the public page JSON only. Lifecycle (open/closed/gone) is in the
# response envelope, not in these fields — do not expose status/expired_at here.
_PUBLIC_FIELDS = (
    "id",
    "org_name",
    "title",
    "location_raw",
    "country_iso",
    "is_remote",
    "locations",
    "deadline",
    "apply_url",
    "last_seen_at",
    "posted_on",
    "created_at",
    "first_seen_at",
    "working_end_at",
    "description",
    "contract_type",
    "work_modality",
    "salary_range_text",
    "facts",
)


def _as_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None


def _as_datetime(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            d = _as_date(text)
            if d:
                return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    return None


def is_open_job(job: dict[str, Any], *, today: Optional[date] = None) -> bool:
    """Same eligibility as OPEN_JOBS_SQL / public search."""
    if job.get("deleted_at"):
        return False
    if (job.get("status") or "").lower() != "active":
        return False
    deadline = _as_date(job.get("deadline"))
    day = today or date.today()
    if deadline is not None and deadline < day:
        return False
    return True


def closed_at(job: dict[str, Any]) -> Optional[datetime]:
    """When the vacancy left the open set, for the 30-day grace window."""
    expired = _as_datetime(job.get("expired_at"))
    if expired is not None:
        return expired
    deadline = _as_date(job.get("deadline"))
    if deadline is not None:
        return datetime(deadline.year, deadline.month, deadline.day, tzinfo=timezone.utc)
    return None


def public_job_lifecycle(
    job: dict[str, Any],
    *,
    now: Optional[datetime] = None,
    grace_days: int = CLOSED_GRACE_DAYS,
) -> str:
    """Return open | closed | gone for a non-deleted job row."""
    if is_open_job(job, today=(now or datetime.now(timezone.utc)).date()):
        return "open"
    when = closed_at(job)
    moment = now or datetime.now(timezone.utc)
    if when is None:
        # Expired without a usable close date: treat as gone (do not keep forever).
        return "gone"
    age = moment - when
    if age.total_seconds() <= grace_days * 86_400:
        return "closed"
    return "gone"


def valid_through_for_markup(job: dict[str, Any]) -> Optional[date]:
    """Date for JobPosting validThrough (T2-20 backend): employer deadline, else working end.

    Frontend markup (chat 2) should show this date on the page when emitting it.
    """
    deadline = _as_date(job.get("deadline"))
    if deadline is not None:
        return deadline
    working = _as_date(job.get("working_end_at"))
    if working is not None:
        return working
    # Fallback before migration backfill: first_seen / created_at + 60 days.
    from contracts.d7 import working_end_from_first_seen

    anchor = _as_datetime(job.get("first_seen_at")) or _as_datetime(job.get("created_at"))
    if anchor is None:
        return None
    return working_end_from_first_seen(anchor)


def date_posted_for_markup(job: dict[str, Any]) -> Optional[date]:
    """Date for JobPosting datePosted: employer posted_on, else first_seen / created_at."""
    posted = _as_date(job.get("posted_on"))
    if posted is not None:
        return posted
    first = _as_date(job.get("first_seen_at"))
    if first is not None:
        return first
    return _as_date(job.get("created_at"))


def public_job_payload(job: dict[str, Any]) -> dict[str, Any]:
    """Whitelist fields for the public job page (no admin-only enrichment)."""
    out: dict[str, Any] = {}
    for key in _PUBLIC_FIELDS:
        if key in job:
            value = job[key]
            if key == "description" and isinstance(value, str):
                value = present_contact_placeholder(value)
            out[key] = value
    # T2-20 inputs for chat 2 markup (visible date + validThrough / datePosted).
    vt = valid_through_for_markup(job)
    dp = date_posted_for_markup(job)
    out["valid_through"] = vt.isoformat() if vt else None
    out["date_posted"] = dp.isoformat() if dp else None
    return out
