"""T6-06: alert when the sitemap feed is ready with zero open jobs.

Uses the same Resend env pattern as crawl_health. Missing key or recipient →
compose and log only. In-process dedupe (default one hour) so ISR revalidate
does not spam. Never logs the API key, Authorization header, or response body.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.crawl_health import DEFAULT_FROM, send_resend
from app.log_safety import redact_exception

logger = logging.getLogger(__name__)

# At most one outbound attempt per window (process-local; fine for one uvicorn worker).
DEDUPE_WINDOW_S = 3600.0

_lock = threading.Lock()
_last_alert_mono: Optional[float] = None
_last_reason: Optional[str] = None


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def compose_zero_jobs_message(*, reason: str, when: Optional[datetime] = None) -> str:
    stamp = (when or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S UTC")
    return (
        f"AidJobs sitemap anomaly — {stamp}\n"
        f"Reason: {reason}\n"
        "The open-job sitemap feed answered ready with zero jobs (or empty ready set).\n"
        "Production keeps the last good sitemap; investigate the search index / catalogue.\n"
    )


def reset_dedupe_for_tests() -> None:
    """Clear the in-process dedupe window (unit tests only)."""
    global _last_alert_mono, _last_reason
    with _lock:
        _last_alert_mono = None
        _last_reason = None


def record_sitemap_anomaly(
    *,
    reason: str,
    now_mono: Optional[float] = None,
    dedupe_window_s: float = DEDUPE_WINDOW_S,
) -> Dict[str, Any]:
    """Send or log a zero-jobs sitemap alert. Never raises for mail failures.

    Returns a small summary: delivery (sent|log_only|deduped|failed), http_status.
    """
    global _last_alert_mono, _last_reason
    clean_reason = (reason or "").strip() or "ready_zero"
    # Cap length so a client cannot dump a huge body into mail/logs.
    clean_reason = clean_reason[:200]
    mono = time.monotonic() if now_mono is None else now_mono

    with _lock:
        if (
            _last_alert_mono is not None
            and (mono - _last_alert_mono) < dedupe_window_s
        ):
            return {
                "delivery": "deduped",
                "http_status": None,
                "reason": _last_reason or clean_reason,
            }
        _last_alert_mono = mono
        _last_reason = clean_reason

    body = compose_zero_jobs_message(reason=clean_reason)
    api_key = _env("RESEND_API_KEY")
    to_addr = _env("AIDJOBS_HEALTH_TO")
    from_addr = _env("AIDJOBS_HEALTH_FROM") or DEFAULT_FROM
    subject = "AidJobs sitemap — zero open jobs"

    if not api_key or not to_addr:
        logger.info(
            "[sitemap_alert] composed only (missing RESEND_API_KEY or "
            "AIDJOBS_HEALTH_TO); delivery=log_only\n%s",
            body,
        )
        return {"delivery": "log_only", "http_status": None, "reason": clean_reason}

    try:
        status = send_resend(
            api_key=api_key,
            to_addr=to_addr,
            from_addr=from_addr,
            subject=subject,
            text=body,
        )
    except Exception as exc:
        logger.error(
            "[sitemap_alert] send failed (%s); delivery=failed",
            redact_exception(exc),
        )
        return {"delivery": "failed", "http_status": None, "reason": clean_reason}

    if 200 <= status < 300:
        logger.info("[sitemap_alert] sent; http_status=%s", status)
        return {"delivery": "sent", "http_status": status, "reason": clean_reason}

    logger.error("[sitemap_alert] provider rejected; http_status=%s; delivery=failed", status)
    return {"delivery": "failed", "http_status": status, "reason": clean_reason}
