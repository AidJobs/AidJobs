"""Public landing-page catalog (UX-25 first landings).

Kinds: organisation, country, hub, sector, function, role (role chips).
Free-text job-title pages are deferred. Indexable when open-job count >= INDEX_ON.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from app.job_url import slugify_job_title
from app.title_facts import FUNCTIONS
from app.title_facts_cache import attach_facts, open_jobs_sql_predicate
from core.browse_sectors import BROWSE_SECTORS
from core.sector_classifier import _NON_PROGRAMMATIC_ROLES

INDEX_ON = 5
# Keep landings open-job SQL aligned with title_facts_cache.OPEN_JOBS_SQL.
_OPEN_JOBS_PRED = (
    "j.status = 'active' AND j.deleted_at IS NULL "
    "AND (j.deadline IS NULL OR j.deadline >= CURRENT_DATE)"
)

KIND_ORG = "org"
KIND_COUNTRY = "country"
KIND_HUB = "hub"
KIND_SECTOR = "sector"
KIND_FUNCTION = "function"
KIND_ROLE = "role"

KINDS = (KIND_ORG, KIND_COUNTRY, KIND_HUB, KIND_SECTOR, KIND_FUNCTION, KIND_ROLE)

# Fixed hub list (growth plan). Slug → display label.
HUBS: tuple[tuple[str, str], ...] = (
    ("un", "UN"),
    ("ngo", "NGO"),
    ("nonprofit", "Nonprofit"),
    ("charity", "Charity"),
    ("humanitarian", "Humanitarian"),
    ("international-development", "International development"),
)
HUB_LABELS: dict[str, str] = dict(HUBS)

# Role chips that landings may expose (classifier non-programmatic set).
ROLE_LABELS: tuple[str, ...] = tuple(name for name, _ in _NON_PROGRAMMATIC_ROLES)

_LIST_FIELDS = (
    "id",
    "org_name",
    "title",
    "location_raw",
    "country_iso",
    "is_remote",
    "deadline",
    "apply_url",
    "last_seen_at",
    "facts",
)

_NONPROFIT_RE = re.compile(
    r"\bnon[\s-]?profit\b|\bnot[\s-]?for[\s-]?profit\b|\bNPO\b",
    re.I,
)
_CHARITY_RE = re.compile(r"\bcharit(?:y|ies)\b", re.I)
_HUMANITARIAN_RE = re.compile(r"\bhumanitarian\b|\bemergency response\b", re.I)
_INTL_DEV_RE = re.compile(
    r"\binternational development\b|\bsustainable development\b|"
    r"\bdevelopment (?:programme|program|cooperation)\b",
    re.I,
)


def slugify_label(label: str) -> str:
    """URL slug for a fixed label (sector, function, role, hub)."""
    return slugify_job_title(label)


def country_slug(iso: str) -> str:
    return (iso or "").strip().lower()


def path_for(kind: str, slug: str) -> str:
    if kind == KIND_ORG:
        return f"/org/{slug}"
    if kind == KIND_COUNTRY:
        return f"/country/{slug}"
    if kind == KIND_HUB:
        return f"/hubs/{slug}"
    if kind == KIND_SECTOR:
        return f"/sector/{slug}"
    if kind == KIND_FUNCTION:
        return f"/function/{slug}"
    if kind == KIND_ROLE:
        return f"/role/{slug}"
    raise ValueError(f"unknown landing kind: {kind}")


def _norm_org_type(value: Any) -> str:
    return (str(value or "")).strip().lower()


def _as_datetime(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            return None
    return None


def _max_seen(a: Optional[datetime], b: Optional[datetime]) -> Optional[datetime]:
    if a is None:
        return b
    if b is None:
        return a
    return a if a >= b else b


def assign_org_slugs(org_names: Iterable[str]) -> dict[str, str]:
    """Map exact org_name → slug; colliding bases get a short hash suffix."""
    names = sorted({(n or "").strip() for n in org_names if (n or "").strip()})
    base_owners: dict[str, list[str]] = defaultdict(list)
    for name in names:
        base_owners[slugify_job_title(name)].append(name)
    out: dict[str, str] = {}
    for base, group in base_owners.items():
        if len(group) == 1:
            out[group[0]] = base
            continue
        for name in group:
            digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:6]
            out[name] = f"{base}-{digest}"
    return out


def hub_membership(
    *,
    org_type: str,
    org_name: str,
    title: str,
    browse_sectors: Iterable[str],
) -> set[str]:
    """Which hub slugs include this open job."""
    ot = _norm_org_type(org_type)
    org = org_name or ""
    tit = title or ""
    text = f"{org} {tit}"
    brows = {b for b in browse_sectors if b}
    hubs: set[str] = set()
    if ot == "un":
        hubs.add("un")
    if ot in {"ngo", "ingo"}:
        hubs.add("ngo")
    if ot in {"ngo", "ingo", "foundation"} or _NONPROFIT_RE.search(org):
        hubs.add("nonprofit")
    if ot == "charity" or _CHARITY_RE.search(org):
        hubs.add("charity")
    if "Humanitarian" in brows or _HUMANITARIAN_RE.search(text):
        hubs.add("humanitarian")
    if _INTL_DEV_RE.search(text) or (
        ot in {"ngo", "ingo", "foundation", "un"}
        and brows
        and brows != {"Humanitarian"}
    ):
        hubs.add("international-development")
    return hubs


def _browse_sectors_of(facts: dict[str, Any]) -> list[str]:
    primary = facts.get("sector_primary") or []
    out: list[str] = []
    for row in primary:
        if isinstance(row, dict):
            browse = row.get("browse")
            if isinstance(browse, str) and browse.strip():
                out.append(browse.strip())
        elif isinstance(row, str) and row.strip():
            out.append(row.strip())
    if out:
        return out
    return [s for s in (facts.get("sectors") or []) if isinstance(s, str) and s.strip()]


def _bucket_key_jobs() -> dict[str, dict[str, Any]]:
    return defaultdict(
        lambda: {"count": 0, "last_seen_at": None, "label": "", "jobs": []}
    )


def build_catalog_from_jobs(
    jobs: list[dict[str, Any]],
    *,
    index_on: int = INDEX_ON,
) -> list[dict[str, Any]]:
    """
    Pure catalog builder. Each job must already carry facts (or empty).
    Expected job keys: id, title, org_name, country_iso, last_seen_at,
    org_type (from sources), plus list card fields.
    """
    org_slugs = assign_org_slugs(j.get("org_name") or "" for j in jobs)
    org_buckets = _bucket_key_jobs()
    country_buckets = _bucket_key_jobs()
    hub_buckets = _bucket_key_jobs()
    sector_buckets = _bucket_key_jobs()
    function_buckets = _bucket_key_jobs()
    role_buckets = _bucket_key_jobs()

    for job in jobs:
        org_name = (job.get("org_name") or "").strip()
        if not org_name:
            continue
        facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
        seen = _as_datetime(job.get("last_seen_at"))
        card = {k: job.get(k) for k in _LIST_FIELDS}

        # Organisation
        oslug = org_slugs[org_name]
        ob = org_buckets[oslug]
        ob["label"] = org_name
        ob["count"] += 1
        ob["last_seen_at"] = _max_seen(ob["last_seen_at"], seen)
        ob["jobs"].append(card)

        # Country
        iso = (job.get("country_iso") or "").strip().upper()
        if len(iso) == 2 and iso.isalpha():
            cslug = country_slug(iso)
            cb = country_buckets[cslug]
            cb["label"] = iso
            cb["count"] += 1
            cb["last_seen_at"] = _max_seen(cb["last_seen_at"], seen)
            cb["jobs"].append(card)

        browse = _browse_sectors_of(facts)
        for hub in hub_membership(
            org_type=str(job.get("org_type") or ""),
            org_name=org_name,
            title=str(job.get("title") or ""),
            browse_sectors=browse,
        ):
            hb = hub_buckets[hub]
            hb["label"] = HUB_LABELS.get(hub, hub)
            hb["count"] += 1
            hb["last_seen_at"] = _max_seen(hb["last_seen_at"], seen)
            hb["jobs"].append(card)

        for sector in browse:
            if sector not in BROWSE_SECTORS:
                continue
            sslug = slugify_label(sector)
            sb = sector_buckets[sslug]
            sb["label"] = sector
            sb["count"] += 1
            sb["last_seen_at"] = _max_seen(sb["last_seen_at"], seen)
            sb["jobs"].append(card)

        for fn in facts.get("functions") or []:
            if not isinstance(fn, str) or fn not in FUNCTIONS:
                continue
            fslug = slugify_label(fn)
            fb = function_buckets[fslug]
            fb["label"] = fn
            fb["count"] += 1
            fb["last_seen_at"] = _max_seen(fb["last_seen_at"], seen)
            fb["jobs"].append(card)

        for role in facts.get("roles") or []:
            if not isinstance(role, str) or role not in ROLE_LABELS:
                continue
            rslug = slugify_label(role)
            rb = role_buckets[rslug]
            rb["label"] = role
            rb["count"] += 1
            rb["last_seen_at"] = _max_seen(rb["last_seen_at"], seen)
            rb["jobs"].append(card)

    entries: list[dict[str, Any]] = []

    def flush(kind: str, buckets: dict[str, dict[str, Any]]) -> None:
        for slug, data in buckets.items():
            count = int(data["count"])
            if count < 1:
                continue
            last = data["last_seen_at"]
            entries.append(
                {
                    "kind": kind,
                    "slug": slug,
                    "label": data["label"],
                    "count": count,
                    "indexable": count >= index_on,
                    "path": path_for(kind, slug),
                    "last_seen_at": last.isoformat() if isinstance(last, datetime) else None,
                    "_jobs": data["jobs"],
                }
            )

    flush(KIND_ORG, org_buckets)
    flush(KIND_COUNTRY, country_buckets)
    flush(KIND_HUB, hub_buckets)
    flush(KIND_SECTOR, sector_buckets)
    flush(KIND_FUNCTION, function_buckets)
    flush(KIND_ROLE, role_buckets)

    entries.sort(key=lambda e: (e["kind"], -(e["count"]), e["slug"]))
    return entries


def catalog_public_view(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip internal job lists for the catalog API."""
    return [
        {
            "kind": e["kind"],
            "slug": e["slug"],
            "label": e["label"],
            "count": e["count"],
            "indexable": e["indexable"],
            "path": e["path"],
            "last_seen_at": e["last_seen_at"],
        }
        for e in entries
    ]


def find_landing(
    entries: list[dict[str, Any]],
    kind: str,
    slug: str,
) -> Optional[dict[str, Any]]:
    want = (kind or "").strip().lower()
    slug_l = (slug or "").strip().lower()
    for e in entries:
        if e["kind"] == want and e["slug"].lower() == slug_l:
            return {
                "kind": e["kind"],
                "slug": e["slug"],
                "label": e["label"],
                "count": e["count"],
                "indexable": e["indexable"],
                "path": e["path"],
                "last_seen_at": e["last_seen_at"],
                "jobs": list(e.get("_jobs") or []),
            }
    return None


def load_open_landing_jobs() -> list[dict[str, Any]]:
    """Read every open job + source.org_type; attach title facts. Raises on DB failure."""
    import psycopg2
    from psycopg2.extras import RealDictCursor

    from app.db_config import db_config

    # Guard: landings must use the same open set as search / title-facts cache.
    if "status = 'active'" not in open_jobs_sql_predicate():
        raise RuntimeError("open_jobs_sql_predicate drifted; update landings SQL")

    conn_params = db_config.get_connection_params()
    if not conn_params:
        raise RuntimeError("no database connection params for landings")

    conn = psycopg2.connect(**conn_params, connect_timeout=5)
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SET LOCAL statement_timeout = %s", ("15s",))
                cur.execute(
                    f"""
                    SELECT
                        j.id::text AS id,
                        j.title,
                        j.org_name,
                        j.location_raw,
                        j.country_iso,
                        j.is_remote,
                        j.deadline,
                        j.apply_url,
                        j.last_seen_at,
                        j.source_id::text AS source_id,
                        s.org_type AS org_type
                    FROM jobs j
                    LEFT JOIN sources s ON s.id = j.source_id
                    WHERE {_OPEN_JOBS_PRED}
                    """
                )
                rows = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()

    for row in rows:
        attach_facts(row)
    return rows


def build_live_catalog(*, index_on: int = INDEX_ON) -> list[dict[str, Any]]:
    """Load open jobs and return the full catalog (includes internal _jobs)."""
    jobs = load_open_landing_jobs()
    return build_catalog_from_jobs(jobs, index_on=index_on)
