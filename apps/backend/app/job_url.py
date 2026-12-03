"""Canonical public job URLs (UX-24). Parity with apps/frontend/lib/site/jobPath.ts."""
from __future__ import annotations

import os
import re
import unicodedata
from typing import Optional

_DEFAULT_SITE = "https://www.aidjobs.co"
_COMBINING = re.compile(r"[\u0300-\u036f]")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def public_site_url() -> str:
    """Canonical site origin; no trailing slash."""
    raw = (os.getenv("AIDJOBS_PUBLIC_SITE_URL") or _DEFAULT_SITE).strip().rstrip("/")
    return raw or _DEFAULT_SITE


def slugify_job_title(title: str) -> str:
    """Readable path segment from a job title; never empty."""
    normalized = unicodedata.normalize("NFKD", title or "")
    stripped = _COMBINING.sub("", normalized)
    slug = _NON_ALNUM.sub("-", stripped.lower()).strip("-")[:80].rstrip("-")
    return slug or "job"


def job_path(title: str, job_id: str) -> str:
    return f"/jobs/{slugify_job_title(title)}-{job_id}"


def absolute_job_url(title: str, job_id: str, *, site: Optional[str] = None) -> str:
    origin = (site or public_site_url()).rstrip("/")
    return f"{origin}{job_path(title, job_id)}"
