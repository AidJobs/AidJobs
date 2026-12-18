"""
Visitor vs edge rate limiting for public endpoints (T6-04).

Trust ``X-AidJobs-Client-Ip`` only when ``X-AidJobs-Edge-Key`` matches
``AIDJOBS_EDGE_RATE_SECRET``. Never trust client IP headers from unauthenticated
callers. Do not reuse ``INTERNAL_API_KEY``.
"""
from __future__ import annotations

import hmac
import ipaddress
import logging
import os
from typing import Optional

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

EDGE_KEY_HEADER = "X-AidJobs-Edge-Key"
CLIENT_IP_HEADER = "X-AidJobs-Client-Ip"
WEBSITE_KEY = "website:aidjobs"

RATE_LIMIT_SEARCH = os.getenv(
    "RATE_LIMIT_SEARCH",
    "60/minute" if os.getenv("AIDJOBS_ENV") == "dev" else "120/minute",
)
RATE_LIMIT_WEBSITE = os.getenv("RATE_LIMIT_WEBSITE", "600/minute")
RATE_LIMIT_SUBMIT = os.getenv(
    "RATE_LIMIT_SUBMIT",
    "10/minute" if os.getenv("AIDJOBS_ENV") == "dev" else "20/minute",
)
RATE_LIMIT_LOGIN = "10/minute"

logger = logging.getLogger(__name__)


def _edge_secret() -> str:
    return (os.getenv("AIDJOBS_EDGE_RATE_SECRET") or "").strip()


def edge_secret_matches(provided: Optional[str]) -> bool:
    """Constant-time compare against the configured edge secret (never log values)."""
    expected = _edge_secret()
    if not expected or not provided:
        return False
    left = provided.encode("utf-8")
    right = expected.encode("utf-8")
    if len(left) != len(right):
        return False
    return hmac.compare_digest(left, right)


def parse_single_client_ip(raw: Optional[str]) -> Optional[str]:
    """Accept one IPv4/IPv6 address only; reject lists, empties, and non-IP shapes."""
    if raw is None:
        return None
    candidate = raw.strip()
    if not candidate or "," in candidate or any(ch.isspace() for ch in candidate):
        return None
    # Strip optional brackets used for IPv6 literals in some proxies.
    if candidate.startswith("[") and candidate.endswith("]"):
        candidate = candidate[1:-1]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def rate_limit_key_class(key: str) -> str:
    if key.startswith("visitor:"):
        return "visitor"
    if key.startswith("website:"):
        return "website"
    return "direct"


def rate_limit_key(request: Request) -> str:
    """
    Key classes:
    - visitor:<ip> — valid edge secret + usable client IP
    - website:aidjobs — valid edge secret, no usable client IP (SSR/sitemap)
    - direct:<host> — missing/invalid secret; use TCP/proxy peer only
    """
    provided = request.headers.get(EDGE_KEY_HEADER)
    if edge_secret_matches(provided):
        client_ip = parse_single_client_ip(request.headers.get(CLIENT_IP_HEADER))
        if client_ip:
            key = f"visitor:{client_ip}"
        else:
            key = WEBSITE_KEY
        logger.debug("rate_limit key_class=%s", rate_limit_key_class(key))
        return key

    # Unauthenticated: ignore X-Forwarded-For / X-Real-IP / X-AidJobs-Client-Ip.
    remote = get_remote_address(request) or "unknown"
    key = f"direct:{remote}"
    logger.debug("rate_limit key_class=direct")
    return key


limiter = Limiter(key_func=rate_limit_key)
