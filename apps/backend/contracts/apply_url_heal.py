"""Deterministic Apply-URL heal before persist (auto-heal plan).

Runs on every crawl save via ``persist_candidate``. Rewrites only when the
correct URL is known from the board / reference; otherwise leaves the URL
alone or rejects the candidate. No HTTP. Soft-404 expiry is out of scope (§6).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

from contracts.apply_url_shape import classify_family, shape_issues


@dataclass(frozen=True)
class HealResult:
    """Outcome of one heal attempt."""

    url: str
    action: str  # "ok" | "healed" | "reject"
    code: Optional[str] = None


def heal_apply_url(
    apply_url: str,
    *,
    careers_url: Optional[str] = None,
    reference: Optional[str] = None,
) -> HealResult:
    """Return ok / healed URL / reject for a candidate Apply URL."""
    raw = (apply_url or "").strip()
    if not raw:
        return HealResult("", "reject", "missing")

    issues = shape_issues(raw, careers_url=careers_url)
    errors = [i for i in issues if i.severity == "error"]
    if not errors:
        return HealResult(raw, "ok")

    family = classify_family(raw)
    if family == "workday":
        return _heal_workday(raw, careers_url=careers_url)
    if family == "workable":
        return _heal_workable(raw, careers_url=careers_url, reference=reference)
    if family in {"greenhouse", "bamboohr", "personio"}:
        return HealResult(raw, "reject", errors[0].code)

    return HealResult(raw, "reject", errors[0].code)


def _heal_workday(apply_url: str, *, careers_url: Optional[str]) -> HealResult:
    if not careers_url:
        return HealResult(apply_url, "reject", "workday_needs_careers_url")
    # Lazy import: contracts.persist → heal must not import crawler_v2 at module load.
    from crawler_v2.workday import _apply_url, workday_board

    parsed = workday_board(careers_url)
    if not parsed:
        return HealResult(apply_url, "reject", "workday_bad_careers_url")
    host, _tenant, site = parsed
    try:
        path = urlparse(apply_url).path or ""
    except ValueError:
        return HealResult(apply_url, "reject", "unparseable")
    segs = [p for p in path.split("/") if p]
    if not segs:
        return HealResult(apply_url, "reject", "workday_empty_path")
    if segs[0].lower() == site.lower():
        return HealResult(apply_url, "ok")
    if segs[0].lower() == "job":
        external = path
    elif "job" in [s.lower() for s in segs]:
        job_at = next(i for i, s in enumerate(segs) if s.lower() == "job")
        external = "/" + "/".join(segs[job_at:])
    else:
        return HealResult(apply_url, "reject", "workday_unhealable_path")

    healed = _apply_url(host, site, external)
    if not healed:
        return HealResult(apply_url, "reject", "workday_heal_failed")
    if healed == apply_url:
        return HealResult(apply_url, "ok")
    return HealResult(healed, "healed", "workday_missing_site")


def _heal_workable(
    apply_url: str,
    *,
    careers_url: Optional[str],
    reference: Optional[str],
) -> HealResult:
    from crawler_v2.ats_feeds import workable_account

    account = workable_account(careers_url or "") if careers_url else None
    shortcode = (reference or "").strip()
    if account and shortcode:
        healed = f"https://apply.workable.com/{account}/j/{shortcode}"
        if healed != apply_url:
            return HealResult(healed, "healed", "workable_rebuilt")
        return HealResult(apply_url, "ok")
    issues = shape_issues(apply_url, careers_url=careers_url)
    code = next(
        (i.code for i in issues if i.severity == "error"),
        "workable_unhealable",
    )
    return HealResult(apply_url, "reject", code)


def is_healable(
    apply_url: str,
    *,
    careers_url: Optional[str] = None,
    reference: Optional[str] = None,
) -> bool:
    """True when heal would rewrite (for operator reports)."""
    return (
        heal_apply_url(
            apply_url, careers_url=careers_url, reference=reference
        ).action
        == "healed"
    )
