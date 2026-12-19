"""Persist Apply-link Layer B health on one job row.

Named writer for T2-08. Updates only ``link_status`` and ``last_checked_at``.
Does not expire jobs, change ``status``, or set ``needs_review``.
"""
from __future__ import annotations

from contracts.apply_url_probe import PROBE_LABELS

UPDATE_JOB_LINK_HEALTH_SQL = """
UPDATE jobs
   SET link_status = %s,
       last_checked_at = NOW()
 WHERE id::text = %s
"""


def persist_job_link_health(cursor, job_id: str | None, label: str) -> bool:
    """Write the last probe label for one job. Returns True when a row was targeted."""
    job_id = (job_id or "").strip()
    if not job_id:
        return False
    if label not in PROBE_LABELS:
        raise ValueError(f"unsupported apply-link label: {label}")
    cursor.execute(UPDATE_JOB_LINK_HEALTH_SQL, (label, job_id))
    return True
