"""US-domestic nonprofit cohort predicates (T2-05 Slice D / D-3 / D-5).

Public "nonprofit" membership requires a verified EIN on the organisation row
with no ``excluded_reason``. Soft ``org_type`` / name patterns do not claim
nonprofit once this rule is live. Labelling: verified match or say nothing.
"""
from __future__ import annotations


def organisation_ein_verified(
    ein: str | None,
    excluded_reason: str | None,
) -> bool:
    """True when the organisation has a stored EIN and is not D-5-excluded."""
    if excluded_reason is not None and str(excluded_reason).strip():
        return False
    return bool(ein and str(ein).strip())


def is_us_domestic_nonprofit(
    *,
    country_iso: str | None,
    org_type: str,
    ein: str | None = None,
    excluded_reason: str | None = None,
    org_name: str = "",  # kept for call-site compat; unused for classification
) -> bool:
    """US-located + not UN-system + verified EIN (no excluded_reason)."""
    del org_name  # unused; patterns no longer claim nonprofit
    iso = (country_iso or "").strip().upper()
    if iso != "US":
        return False
    if (org_type or "").strip().lower() == "un":
        return False
    return organisation_ein_verified(ein, excluded_reason)
