"""Notify the website to refresh catalogue ISR after a successful changed rebuild.

Does not crawl, reindex, or invalidate job-leaf URLs. Missing secret skips the call
so a deploy can land before the env is set. Failures are logged and never raise.

The JSON body names what to refresh (R-2, app.catalogue_targets). A website from before R-2
ignores the body and refreshes the whole catalogue; a website after R-2 refreshes the whole
catalogue when the body is missing or not understood.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Optional

logger = logging.getLogger(__name__)

DEFAULT_FRONTEND_ORIGIN = "https://www.aidjobs.co"
REVALIDATE_PATH = "/api/internal/revalidate-catalogue"
SECRET_HEADER = "x-aidjobs-revalidate-secret"
NOTIFY_TIMEOUT_S = 5.0
_skip_logged = False


def reset_skip_log_for_tests() -> None:
    global _skip_logged
    _skip_logged = False


def _log_skip_once(message: str) -> None:
    global _skip_logged
    if _skip_logged:
        return
    _skip_logged = True
    logger.warning(message)


def notify_frontend_catalogue_revalidate(
    *,
    targets: Optional[dict[str, Any]] = None,
    secret: Optional[str] = None,
    origin: Optional[str] = None,
    post_impl=None,
) -> bool:
    """POST the named revalidate hook with ``targets`` as its JSON body. Returns True only on
    HTTP 2xx. No ``targets`` asks for a full refresh.

    Unset secret or origin: log and return False. Never raises.
    """
    from app.catalogue_targets import describe, full_payload

    payload = targets if targets is not None else full_payload("no targets given")
    raw_secret = secret if secret is not None else os.environ.get("AIDJOBS_REVALIDATE_SECRET", "")
    token = raw_secret.strip()
    base = (
        origin
        if origin is not None
        else os.environ.get("AIDJOBS_FRONTEND_ORIGIN", DEFAULT_FRONTEND_ORIGIN)
    )
    base = (base or "").strip().rstrip("/")
    if not token:
        _log_skip_once("[catalogue_revalidate] AIDJOBS_REVALIDATE_SECRET unset; skip")
        return False
    if not base:
        _log_skip_once("[catalogue_revalidate] AIDJOBS_FRONTEND_ORIGIN empty; skip")
        return False
    url = f"{base}{REVALIDATE_PATH}"
    what = describe(payload)
    try:
        if post_impl is not None:
            status = int(post_impl(url, token, payload))
        else:
            import httpx

            with httpx.Client(timeout=NOTIFY_TIMEOUT_S) as client:
                response = client.post(url, headers={SECRET_HEADER: token}, json=payload)
            status = int(response.status_code)
        if 200 <= status < 300:
            logger.info("[catalogue_revalidate] frontend answered %s (%s)", status, what)
            return True
        logger.warning("[catalogue_revalidate] frontend answered %s (%s)", status, what)
        return False
    except Exception:
        logger.exception("[catalogue_revalidate] frontend notify failed")
        return False
