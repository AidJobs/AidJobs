"""BambooHR public careers list reader (growth step 6, GET-only).

Bound to `{tenant}.bamboohr.com` and the Wave A + CA expand + DC Pack 2
allowlist (eastwestcenter / civilians / icct plus humanappeal /
globalfundforwomen / edifyorg / ylabs / textileexchange /
globalenergymonitor / savetheredwoods plus refugeesinternational / 350 /
togetherforgirls / luminate). Chosen by host + `/careers` path, never by
organisation name. Still not all BambooHR; further tenants need their own
confirmed cool-down (bamboohr-ca-allowlist-plan.md /
ca-discovery-wave4-plan.md / dc-discovery-wave2-plan.md).

Stored careers_url stays `https://{tenant}.bamboohr.com/careers`; `first_request`
maps it to `GET …/careers/list` with JSON Accept. Listing fields only — no remote
invented from null `isRemote`. `employmentStatusLabel` is kept only when it clearly
looks like an employment label (full-/part-time, intern, contract, …); non-labels
such as RFP are dropped. Nothing here makes a request.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse

# Wave A (PR #334) + CA expand (8 Dec) + Save the Redwoods (wave 4, 9 Dec 2026)
# + DC Pack 2 (refugeesinternational / 350 / togetherforgirls / luminate, 10 Dec 2026).
ELIGIBLE_TENANTS = frozenset(
    {
        "eastwestcenter",
        "civilians",
        "icct",
        "humanappeal",
        "globalfundforwomen",
        "edifyorg",
        "ylabs",
        "textileexchange",
        "globalenergymonitor",
        "savetheredwoods",
        "refugeesinternational",
        "350",
        "togetherforgirls",
        "luminate",
    }
)

_TENANT = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$", re.IGNORECASE)
_JOB_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_EMPLOYMENT_HINT = re.compile(
    r"full[\s-]?time|part[\s-]?time|intern|temporary|contract|permanent|"
    r"casual|seasonal|volunteer|fellow|limited\s+full",
    re.IGNORECASE,
)
_COMPLETE_STOP = "all jobs read"


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split()).strip()


def tenant_from_url(url: str) -> Optional[str]:
    """Tenant slug from `{tenant}.bamboohr.com`; None for marketing www or other hosts."""
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").rstrip(".").lower()
    if not host.endswith(".bamboohr.com"):
        return None
    tenant = host[: -len(".bamboohr.com")]
    if not tenant or "." in tenant or tenant == "www":
        return None
    if not _TENANT.fullmatch(tenant):
        return None
    return tenant.lower()


def eligible_careers_url(url: str) -> bool:
    """True for allowlisted `{tenant}.bamboohr.com/careers` listing shapes only."""
    tenant = tenant_from_url(url)
    if tenant is None or tenant not in ELIGIBLE_TENANTS:
        return False
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return False
    parts = [p for p in (parsed.path or "").split("/") if p]
    # /careers or /careers/ — not /careers/{id}, /careers/list, /login.php, bare /.
    return len(parts) == 1 and parts[0].lower() == "careers"


def careers_list_url(tenant: str) -> str:
    """GET target for the public careers widget JSON."""
    return urlunparse(
        ("https", f"{tenant}.bamboohr.com", "/careers/list", "", "", "")
    )


def looks_like_bamboohr(data: Any) -> bool:
    """True when the body is the BambooHR careers list envelope (result array)."""
    if not isinstance(data, dict) or "result" not in data:
        return False
    return isinstance(data.get("result"), list)


def _location_raw(item: Dict) -> Optional[str]:
    loc = item.get("location") if isinstance(item.get("location"), dict) else {}
    ats = item.get("atsLocation") if isinstance(item.get("atsLocation"), dict) else {}
    city = _clean(loc.get("city") or ats.get("city"))
    state = _clean(
        loc.get("state")
        or loc.get("province")
        or ats.get("state")
        or ats.get("province")
    )
    country = _clean(loc.get("country") or ats.get("country"))
    parts = [part for part in (city, state, country) if part]
    return ", ".join(parts) if parts else None


def _employment_type(item: Dict) -> Optional[str]:
    label = _clean(item.get("employmentStatusLabel"))
    if not label:
        return None
    if label.upper() == "RFP":
        return None
    if _EMPLOYMENT_HINT.search(label):
        return label
    return None


def _job_from_item(item: Dict, tenant: str) -> Optional[Dict]:
    if not isinstance(item, dict):
        return None
    job_id = _clean(item.get("id"))
    title = _clean(item.get("jobOpeningName"))
    if not job_id or not title or not _JOB_ID.fullmatch(job_id):
        return None
    job: Dict[str, Any] = {
        "title": title,
        "apply_url": f"https://{tenant}.bamboohr.com/careers/{job_id}",
        "record_class": "api",
        "reference": job_id,
    }
    place = _location_raw(item)
    if place:
        job["location_raw"] = place
        job["locations"] = [place]
    employment = _employment_type(item)
    if employment:
        job["employment_type"] = employment
    # Do not invent is_remote from null isRemote / opaque locationType.
    return job


def jobs_from_bamboohr(data: Dict, tenant: str) -> Tuple[List[Dict], Dict]:
    """Candidates from a BambooHR /careers/list body, plus a completeness report (W-39)."""
    jobs: List[Dict] = []
    raw_items = [item for item in (data.get("result") or []) if isinstance(item, dict)]
    for item in raw_items:
        job = _job_from_item(item, tenant)
        if job:
            jobs.append(job)
    return jobs, bamboohr_report(jobs, data, raw_item_count=len(raw_items))


def bamboohr_report(
    jobs: List[Dict],
    data: Dict,
    *,
    raw_item_count: Optional[int] = None,
) -> Dict:
    """Completeness: complete when len(jobs) == meta.totalCount (or total absent, all kept)."""
    # Lazy import: crawler_v2.__init__ → readers → this module (same pattern as Greenhouse).
    from crawler_v2.listing_completeness import (
        closed_catalogue_report,
        complete_catalogue,
        incomplete,
        json_has_paging,
    )

    if raw_item_count is None:
        raw_item_count = len(
            [item for item in (data.get("result") or []) if isinstance(item, dict)]
        )
    meta = data.get("meta")
    if isinstance(meta, dict) and "totalCount" in meta:
        total = meta.get("totalCount")
        if isinstance(total, str) and total.isdigit():
            total = int(total)
        if isinstance(total, int) and not isinstance(total, bool) and total >= 0:
            if json_has_paging(data):
                return incomplete("paging not followed", expected=total)
            if len(jobs) == total:
                return complete_catalogue(total, stop=_COMPLETE_STOP)
            if len(jobs) < total:
                return incomplete(
                    f"kept {len(jobs)} of {total}",
                    expected=total,
                )
            return incomplete("more candidates than stated", expected=total)
    if raw_item_count is not None and len(jobs) < raw_item_count:
        return incomplete(
            f"kept {len(jobs)} of {raw_item_count} raw items",
            expected=raw_item_count,
        )
    return closed_catalogue_report(
        jobs, data=data, raw_item_count=raw_item_count
    )


def marks_bamboohr_body(page: str) -> bool:
    """Canary markers weaker than claim: envelope chrome, not the bare word bamboohr."""
    if not page:
        return False
    lower = page.lower()
    if '"jobopeningname"' in lower:
        return True
    if "bamboohr.com/careers" in lower:
        return True
    if '"totalcount"' in lower and '"result"' in lower:
        return True
    return False
