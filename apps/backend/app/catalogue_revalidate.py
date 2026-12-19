"""Notify the website to refresh catalogue ISR after a successful changed rebuild.

Does not crawl, reindex, or invalidate job-leaf URLs. Missing secret skips the call
so a deploy can land before the env is set. Failures are logged and never raise.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_FRONTEND_ORIGIN = "https://www.aidjobs.co"
REVALIDATE_PATH = "/api/internal/revalidate-catalogue"
SECRET_HEADER = "x-aidjobs-revalidate-secret"
NOTIFY_TIMEOUT_S = 5.0


def notify_frontend_catalogue_revalidate(
    *,
    secret: Optional[str] = None,
    origin: Optional[str] = None,
    post_impl=None,
) -> bool:
    """POST the named revalidate hook. Returns True only on HTTP 2xx.

    Unset secret or origin: log and return False. Never raises.
    """
    raw_secret = secret if secret is not None else os.environ.get("AIDJOBS_REVALIDATE_SECRET", "")
    token = raw_secret.strip()
    base = (
        origin
        if origin is not None
        else os.environ.get("AIDJOBS_FRONTEND_ORIGIN", DEFAULT_FRONTEND_ORIGIN)
    )
    base = (base or "").strip().rstrip("/")
    if not token:
        logger.warning("[catalogue_revalidate] AIDJOBS_REVALIDATE_SECRET unset; skip")
        return False
    if not base:
        logger.warning("[catalogue_revalidate] AIDJOBS_FRONTEND_ORIGIN empty; skip")
        return False
    url = f"{base}{REVALIDATE_PATH}"
    try:
        if post_impl is not None:
            status = int(post_impl(url, token))
        else:
            import httpx

            with httpx.Client(timeout=NOTIFY_TIMEOUT_S) as client:
                response = client.post(url, headers={SECRET_HEADER: token})
            status = int(response.status_code)
        if 200 <= status < 300:
            logger.info("[catalogue_revalidate] frontend answered %s", status)
            return True
        logger.warning("[catalogue_revalidate] frontend answered %s", status)
        return False
    except Exception:
        logger.exception("[catalogue_revalidate] frontend notify failed")
        return False
