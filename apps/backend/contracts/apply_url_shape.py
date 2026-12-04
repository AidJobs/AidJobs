"""Apply-URL construction shapes (Layer A — no network).

Catches host-specific path mistakes before they reach visitors. Readers remain
the writers; this module only classifies. Soft-404 / HTTP probes live in
``scripts/check_apply_links.py`` (Layer B) and do not expire jobs from here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional
from urllib.parse import urlparse

_WORKDAY_HOST = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.wd[0-9]+\.myworkdayjobs\.com$",
    re.I,
)
_BAMBOO_HOST = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.bamboohr\.com$",
    re.I,
)
_PERSONIO_HOST = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.jobs\.personio\.(com|de)$",
    re.I,
)
_SITE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
_WORKABLE_SHORT = re.compile(r"^[A-Za-z0-9]{4,32}$")
_GH_TOKEN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,99}$", re.I)
_GH_JOB_ID = re.compile(r"^[0-9]{1,12}$")
_BAMBOO_ID = re.compile(r"^[0-9]{1,12}$")
_PERSONIO_ID = re.compile(r"^[0-9]{1,16}$")


@dataclass(frozen=True)
class ShapeIssue:
    """One construction problem on an Apply URL."""

    code: str
    message: str
    severity: str  # "error" | "warning"

    def as_error_text(self) -> str:
        return f"Apply URL shape ({self.code}): {self.message}"


def _segments(path: str) -> List[str]:
    return [part for part in (path or "").split("/") if part]


def classify_family(apply_url: str) -> str:
    """Host family label for reports; ``other`` when unknown or unparseable."""
    try:
        parts = urlparse((apply_url or "").strip())
    except ValueError:
        return "other"
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        return "other"
    if _WORKDAY_HOST.match(host):
        return "workday"
    if host in {"job-boards.greenhouse.io", "boards.greenhouse.io"}:
        return "greenhouse"
    if host in {"apply.workable.com", "www.workable.com", "workable.com"}:
        return "workable"
    if _BAMBOO_HOST.match(host):
        return "bamboohr"
    if _PERSONIO_HOST.match(host):
        return "personio"
    if host.endswith(".teamtailor.com"):
        return "teamtailor"
    if host == "jobs.jobvite.com" or host.endswith(".jobvite.com"):
        return "jobvite"
    if "icims.com" in host:
        return "icims"
    if "successfactors" in host or host.endswith(".jobs2web.com"):
        return "successfactors"
    if host in {"careers.un.org", "www.un.org"} or host.endswith(".un.org"):
        return "un_careers"
    return "other"


def shape_issues(
    apply_url: str,
    *,
    careers_url: Optional[str] = None,
) -> List[ShapeIssue]:
    """Return construction issues for a known ATS Apply URL.

    Empty list means no definitive shape problem (including unknown hosts and
    absolute feed URLs that are not our constructed fallbacks).
    """
    raw = (apply_url or "").strip()
    if not raw:
        return [
            ShapeIssue("missing", "Apply URL is empty", "error"),
        ]
    try:
        parts = urlparse(raw)
    except ValueError:
        return [
            ShapeIssue("unparseable", "Apply URL could not be parsed", "error"),
        ]
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return [
            ShapeIssue("invalid_url", "Apply URL needs an http(s) scheme and host", "error"),
        ]

    family = classify_family(raw)
    host = parts.hostname.rstrip(".").lower()
    segs = _segments(parts.path or "")

    if family == "workday":
        return _workday_issues(segs, careers_url=careers_url)
    if family == "greenhouse" and host == "job-boards.greenhouse.io":
        return _greenhouse_board_issues(segs)
    if family == "workable" and host == "apply.workable.com":
        return _workable_issues(segs)
    if family == "bamboohr":
        return _bamboohr_issues(segs)
    if family == "personio":
        return _personio_issues(segs)
    return []


def error_texts(
    apply_url: str,
    *,
    careers_url: Optional[str] = None,
) -> List[str]:
    """Severity-error messages for data_quality / callers that want strings."""
    return [
        issue.as_error_text()
        for issue in shape_issues(apply_url, careers_url=careers_url)
        if issue.severity == "error"
    ]


def has_error(apply_url: str, *, careers_url: Optional[str] = None) -> bool:
    return bool(error_texts(apply_url, careers_url=careers_url))


def _workday_issues(
    segs: List[str],
    *,
    careers_url: Optional[str],
) -> List[ShapeIssue]:
    issues: List[ShapeIssue] = []
    if not segs:
        issues.append(
            ShapeIssue(
                "workday_empty_path",
                "Workday Apply URL has no path",
                "error",
            )
        )
        return issues
    if segs[0].lower() == "job":
        issues.append(
            ShapeIssue(
                "workday_missing_site",
                "Workday Apply URL is missing the board site slug (path starts with /job/)",
                "error",
            )
        )
        return issues
    # Optional: careers board site must be the first path segment.
    if careers_url:
        from crawler_v2.workday import workday_board

        parsed = workday_board(careers_url)
        if parsed:
            _host, _tenant, site = parsed
            if segs[0].lower() != site.lower():
                issues.append(
                    ShapeIssue(
                        "workday_site_mismatch",
                        f"Workday path should start with /{site}/ from the source board",
                        "error",
                    )
                )
                return issues
    if not _SITE_SEGMENT.match(segs[0]):
        issues.append(
            ShapeIssue(
                "workday_bad_site",
                "Workday first path segment is not a plausible board site",
                "warning",
            )
        )
    return issues


def _greenhouse_board_issues(segs: List[str]) -> List[ShapeIssue]:
    # Canonical constructed fallback: /{token}/jobs/{id}
    if (
        len(segs) >= 3
        and segs[1].lower() == "jobs"
        and _GH_TOKEN.match(segs[0])
        and _GH_JOB_ID.match(segs[2])
    ):
        return []
    if len(segs) == 1 and _GH_TOKEN.match(segs[0]):
        return [
            ShapeIssue(
                "greenhouse_board_root",
                "Greenhouse job-boards URL is the token root, not a job",
                "error",
            )
        ]
    missing_id = len(segs) < 3 or not _GH_JOB_ID.match(segs[2] if len(segs) > 2 else "")
    if len(segs) >= 2 and segs[1].lower() == "jobs" and missing_id:
        return [
            ShapeIssue(
                "greenhouse_missing_job_id",
                "Greenhouse job-boards URL needs /{token}/jobs/{id}",
                "error",
            )
        ]
    if segs and not _GH_TOKEN.match(segs[0]):
        return [
            ShapeIssue(
                "greenhouse_bad_token",
                "Greenhouse job-boards first path segment is not a token",
                "warning",
            )
        ]
    return [
        ShapeIssue(
            "greenhouse_unexpected_path",
            "Greenhouse job-boards path is not /{token}/jobs/{id}",
            "warning",
        )
    ]


def _workable_issues(segs: List[str]) -> List[ShapeIssue]:
    # Canonical: /{account}/j/{shortcode}
    if (
        len(segs) >= 3
        and segs[1].lower() == "j"
        and _GH_TOKEN.match(segs[0])
        and _WORKABLE_SHORT.match(segs[2])
    ):
        return []
    if len(segs) <= 1:
        return [
            ShapeIssue(
                "workable_account_root",
                "Workable Apply URL is the account root, not a job",
                "error",
            )
        ]
    if len(segs) >= 2 and segs[1].lower() != "j":
        return [
            ShapeIssue(
                "workable_missing_j",
                "Workable Apply URL should be /{account}/j/{shortcode}",
                "error",
            )
        ]
    return [
        ShapeIssue(
            "workable_bad_shortcode",
            "Workable Apply URL needs a shortcode after /j/",
            "error",
        )
    ]


def _bamboohr_issues(segs: List[str]) -> List[ShapeIssue]:
    # Canonical: /careers/{id}
    if len(segs) >= 2 and segs[0].lower() == "careers" and _BAMBOO_ID.match(segs[1]):
        return []
    if not segs or (len(segs) == 1 and segs[0].lower() == "careers"):
        return [
            ShapeIssue(
                "bamboohr_careers_root",
                "BambooHR Apply URL is the careers listing, not a job",
                "error",
            )
        ]
    if len(segs) >= 2 and segs[0].lower() == "careers" and segs[1].lower() == "list":
        return [
            ShapeIssue(
                "bamboohr_list_endpoint",
                "BambooHR Apply URL points at /careers/list",
                "error",
            )
        ]
    if len(segs) >= 2 and segs[0].lower() == "careers":
        return [
            ShapeIssue(
                "bamboohr_bad_job_id",
                "BambooHR Apply URL needs /careers/{numeric id}",
                "error",
            )
        ]
    return [
        ShapeIssue(
            "bamboohr_unexpected_path",
            "BambooHR Apply URL path is not /careers/{id}",
            "warning",
        )
    ]


def _personio_issues(segs: List[str]) -> List[ShapeIssue]:
    # Canonical constructed: /job/{id}
    if len(segs) >= 2 and segs[0].lower() == "job" and _PERSONIO_ID.match(segs[1]):
        return []
    if segs and segs[0].lower() == "xml":
        return [
            ShapeIssue(
                "personio_feed_url",
                "Personio Apply URL points at the XML feed, not a job",
                "error",
            )
        ]
    if not segs or (len(segs) == 1 and segs[0].lower() == "job"):
        return [
            ShapeIssue(
                "personio_missing_job_id",
                "Personio Apply URL needs /job/{id}",
                "error",
            )
        ]
    # Absolute feed links may use other paths; only warn.
    return [
        ShapeIssue(
            "personio_unexpected_path",
            "Personio Apply URL path is not /job/{id}",
            "warning",
        )
    ]


def summarise_issues(issues: Iterable[ShapeIssue]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for issue in issues:
        counts[issue.code] = counts.get(issue.code, 0) + 1
    return counts
