"""Public landing-page catalog (UX-25 first landings).

Kinds: organisation, country, hub, sector, function, role (role chips), state
(US postal code from stored ``jobs.us_state`` after T2-04 backfill).
Free-text job-title pages are deferred. Indexable when open-job count >= INDEX_ON.

The nonprofit hub is the US-domestic cohort only (US location, not UN-system,
verified EIN on the organisation with no excluded_reason). See
docs/architecture/us-domestic-nonprofit-cohort.md.

Detail payloads keep the true open-job ``count`` but return at most
``JOBS_ON_LANDING`` cards (newest ``last_seen_at`` first). An in-memory catalog
cache is rebuilt on startup and after each successful crawl finish (same pattern
as title_facts_cache).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from app.job_url import slugify_job_title
from app.title_facts import FUNCTIONS
from app.title_facts_cache import attach_facts
from contracts import job_check_mode
from contracts.open_job import open_jobs_sql
from contracts.us_nonprofit_cohort import is_us_domestic_nonprofit, organisation_ein_verified
from core.browse_sectors import BROWSE_SECTORS
from core.sector_classifier import _NON_PROGRAMMATIC_ROLES

logger = logging.getLogger(__name__)

INDEX_ON = 3
# Cap cards on a landing response / in the cached catalog (count stays full).
JOBS_ON_LANDING = 100
STARTUP_REBUILD_TIMEOUT_S = 45.0

_lock = threading.Lock()
_catalog: Optional[list[dict[str, Any]]] = None
_rebuilding = False
_rebuild_pending = False

KIND_ORG = "org"
KIND_COUNTRY = "country"
KIND_HUB = "hub"
KIND_SECTOR = "sector"
KIND_FUNCTION = "function"
KIND_ROLE = "role"
KIND_STATE = "state"

KINDS = (
    KIND_ORG,
    KIND_COUNTRY,
    KIND_HUB,
    KIND_SECTOR,
    KIND_FUNCTION,
    KIND_ROLE,
    KIND_STATE,
)

# Fixed hub list (growth plan + J2 mid-tails). Slug → display label.
HUBS: tuple[tuple[str, str], ...] = (
    ("un", "UN"),
    ("ngo", "NGO"),
    ("nonprofit", "Nonprofit"),
    ("charity", "Charity"),
    ("foundation", "Foundation"),
    ("remote-nonprofit", "Remote nonprofit"),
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
    "us_state",
    "is_remote",
    "deadline",
    "apply_url",
    "last_seen_at",
    "facts",
)

_CHARITY_RE = re.compile(r"\bcharit(?:y|ies)\b", re.I)
_HUMANITARIAN_RE = re.compile(r"\bhumanitarian\b|\bemergency response\b", re.I)
_INTL_DEV_RE = re.compile(
    r"\binternational development\b|\bsustainable development\b|"
    r"\bdevelopment (?:programme|program|cooperation)\b",
    re.I,
)

# US-ST-City / trailing ", ST" / ", ST ZIP" — only used when country_iso is already US.
_US_STATE_PREFIX_RE = re.compile(r"^US-([A-Za-z]{2})(?:-|$)", re.I)
_US_STATE_TRAIL_RE = re.compile(
    r",\s*([A-Za-z]{2})(?:\s+\d{5}(?:-\d{4})?)?\s*$",
)

# Display labels for /state/{slug} (postal code lowercased).
US_STATE_LABELS: dict[str, str] = {
    "al": "Alabama",
    "ak": "Alaska",
    "az": "Arizona",
    "ar": "Arkansas",
    "ca": "California",
    "co": "Colorado",
    "ct": "Connecticut",
    "dc": "District of Columbia",
    "de": "Delaware",
    "fl": "Florida",
    "ga": "Georgia",
    "hi": "Hawaii",
    "id": "Idaho",
    "il": "Illinois",
    "in": "Indiana",
    "ia": "Iowa",
    "ks": "Kansas",
    "ky": "Kentucky",
    "la": "Louisiana",
    "me": "Maine",
    "md": "Maryland",
    "ma": "Massachusetts",
    "mi": "Michigan",
    "mn": "Minnesota",
    "ms": "Mississippi",
    "mo": "Missouri",
    "mt": "Montana",
    "ne": "Nebraska",
    "nv": "Nevada",
    "nh": "New Hampshire",
    "nj": "New Jersey",
    "nm": "New Mexico",
    "ny": "New York",
    "nc": "North Carolina",
    "nd": "North Dakota",
    "oh": "Ohio",
    "ok": "Oklahoma",
    "or": "Oregon",
    "pa": "Pennsylvania",
    "ri": "Rhode Island",
    "sc": "South Carolina",
    "sd": "South Dakota",
    "tn": "Tennessee",
    "tx": "Texas",
    "ut": "Utah",
    "vt": "Vermont",
    "va": "Virginia",
    "wa": "Washington",
    "wv": "West Virginia",
    "wi": "Wisconsin",
    "wy": "Wyoming",
}


def us_state_slug_from_location(
    location_raw: str | None,
    country_iso: str | None,
) -> str | None:
    """Legacy regex slug from location text (dry-run / comparison only).

    Live catalog pages use ``us_state_slug_from_stored`` after T2-04 backfill.
    """
    from contracts.places import US_STATE_CODES

    iso = (country_iso or "").strip().upper()
    if iso != "US":
        return None
    raw = (location_raw or "").strip()
    if not raw:
        return None
    prefix = _US_STATE_PREFIX_RE.match(raw)
    if prefix:
        code = prefix.group(1).upper()
        if code in US_STATE_CODES:
            return code.lower()
    trail = _US_STATE_TRAIL_RE.search(raw)
    if trail:
        code = trail.group(1).upper()
        if code in US_STATE_CODES:
            return code.lower()
    return None


def us_state_slug_from_stored(us_state: str | None) -> str | None:
    """Lowercase postal slug from stored ``jobs.us_state``, or None."""
    code = (us_state or "").strip().upper()
    if not code:
        return None
    slug = code.lower()
    if slug in US_STATE_LABELS:
        return slug
    return None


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
    if kind == KIND_STATE:
        return f"/state/{slug}"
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


def _job_seen_sort_key(job: dict[str, Any]) -> datetime:
    return _as_datetime(job.get("last_seen_at")) or datetime.min.replace(tzinfo=timezone.utc)


def cap_landing_jobs(
    jobs: list[dict[str, Any]],
    *,
    limit: int = JOBS_ON_LANDING,
) -> list[dict[str, Any]]:
    """Newest-first; at most ``limit`` cards. Full count stays on the landing entry."""
    if limit < 1:
        return []
    ordered = sorted(jobs, key=_job_seen_sort_key, reverse=True)
    if len(ordered) <= limit:
        return ordered
    return ordered[:limit]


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
    country_iso: str | None = None,
    is_remote: bool = False,
    ein: str | None = None,
    excluded_reason: str | None = None,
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
    if ot == "foundation":
        hubs.add("foundation")
    domestic = is_us_domestic_nonprofit(
        country_iso=country_iso,
        org_type=org_type,
        ein=ein,
        excluded_reason=excluded_reason,
    )
    if domestic:
        hubs.add("nonprofit")
        if is_remote:
            hubs.add("remote-nonprofit")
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
        lambda: {
            "count": 0,
            "orgs": set(),
            "last_seen_at": None,
            "label": "",
            "jobs": [],
        }
    )


def build_catalog_from_jobs(
    jobs: list[dict[str, Any]],
    *,
    index_on: int = INDEX_ON,
    jobs_on_landing: int = JOBS_ON_LANDING,
) -> list[dict[str, Any]]:
    """
    Pure catalog builder. Each job must already carry facts (or empty).
    Expected job keys: id, title, org_name, country_iso, last_seen_at,
    org_type (from sources), plus list card fields.

    Each entry keeps the true ``count`` but stores at most ``jobs_on_landing``
    cards under ``_jobs`` (newest last_seen first).
    """
    org_slugs = assign_org_slugs(j.get("org_name") or "" for j in jobs)
    org_buckets = _bucket_key_jobs()
    country_buckets = _bucket_key_jobs()
    hub_buckets = _bucket_key_jobs()
    sector_buckets = _bucket_key_jobs()
    function_buckets = _bucket_key_jobs()
    role_buckets = _bucket_key_jobs()
    state_buckets = _bucket_key_jobs()

    for job in jobs:
        org_name = (job.get("org_name") or "").strip()
        if not org_name:
            continue
        facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
        seen = _as_datetime(job.get("last_seen_at"))
        card = {k: job.get(k) for k in _LIST_FIELDS}

        def _touch(bucket: dict[str, Any], *, label: str) -> None:
            bucket["label"] = label
            bucket["count"] += 1
            bucket["orgs"].add(org_name)
            bucket["last_seen_at"] = _max_seen(bucket["last_seen_at"], seen)
            bucket["jobs"].append(card)

        # Organisation
        oslug = org_slugs[org_name]
        _touch(org_buckets[oslug], label=org_name)

        # Country
        iso = (job.get("country_iso") or "").strip().upper()
        if len(iso) == 2 and iso.isalpha():
            _touch(country_buckets[country_slug(iso)], label=iso)

        # US state pages = US-domestic nonprofit cohort with a stored state
        # (same predicate as /hubs/nonprofit — titles say nonprofit jobs).
        state_slug = us_state_slug_from_stored(
            str(job.get("us_state") or "") or None,
        )
        ein = job.get("ein")
        excluded_reason = job.get("excluded_reason")
        if state_slug and is_us_domestic_nonprofit(
            country_iso=iso or None,
            org_type=str(job.get("org_type") or ""),
            ein=str(ein) if ein else None,
            excluded_reason=str(excluded_reason) if excluded_reason else None,
        ):
            _touch(state_buckets[state_slug], label=US_STATE_LABELS[state_slug])

        browse = _browse_sectors_of(facts)
        remote = bool(job.get("is_remote"))
        for hub in hub_membership(
            org_type=str(job.get("org_type") or ""),
            org_name=org_name,
            title=str(job.get("title") or ""),
            browse_sectors=browse,
            country_iso=iso or None,
            is_remote=remote,
            ein=str(ein) if ein else None,
            excluded_reason=str(excluded_reason) if excluded_reason else None,
        ):
            _touch(hub_buckets[hub], label=HUB_LABELS.get(hub, hub))

        for sector in browse:
            if sector not in BROWSE_SECTORS:
                continue
            _touch(sector_buckets[slugify_label(sector)], label=sector)

        for fn in facts.get("functions") or []:
            if not isinstance(fn, str) or fn not in FUNCTIONS:
                continue
            _touch(function_buckets[slugify_label(fn)], label=fn)

        for role in facts.get("roles") or []:
            if not isinstance(role, str) or role not in ROLE_LABELS:
                continue
            _touch(role_buckets[slugify_label(role)], label=role)

    entries: list[dict[str, Any]] = []

    def flush(kind: str, buckets: dict[str, dict[str, Any]]) -> None:
        for slug, data in buckets.items():
            count = int(data["count"])
            if count < 1:
                continue
            last = data["last_seen_at"]
            orgs = data.get("orgs") or set()
            entries.append(
                {
                    "kind": kind,
                    "slug": slug,
                    "label": data["label"],
                    "count": count,
                    "org_count": len(orgs),
                    "indexable": count >= index_on,
                    "path": path_for(kind, slug),
                    "last_seen_at": last.isoformat() if isinstance(last, datetime) else None,
                    "_jobs": cap_landing_jobs(data["jobs"], limit=jobs_on_landing),
                }
            )

    flush(KIND_ORG, org_buckets)
    flush(KIND_COUNTRY, country_buckets)
    flush(KIND_HUB, hub_buckets)
    flush(KIND_STATE, state_buckets)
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
            "org_count": int(e.get("org_count") or 0),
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
                "org_count": int(e.get("org_count") or 0),
                "indexable": e["indexable"],
                "path": e["path"],
                "last_seen_at": e["last_seen_at"],
                "jobs": list(e.get("_jobs") or []),
            }
    return None


# The columns load_open_landing_jobs reads, for the change-only pass (R-3).
OPEN_JOB_COLUMNS_SQL = """
                        j.id::text AS id,
                        j.title,
                        j.org_name,
                        j.location_raw,
                        j.country_iso,
                        j.us_state,
                        j.is_remote,
                        j.deadline,
                        j.apply_url,
                        j.last_seen_at,
                        j.posted_on,
                        j.first_seen_at,
                        j.created_at,
                        j.source_id::text AS source_id,
                        s.org_type AS org_type,
                        o.ein AS ein,
                        o.excluded_reason AS excluded_reason"""


def last_seen_column_sql(alias: str = "j") -> str:
    """The public last_seen_at of a jobs row. With the per-job rule on (live or hold) it is
    the later of the sighting and the last per-job confirmation; otherwise the sighting."""
    if job_check_mode.rule_switched_on():
        return f"{job_check_mode.confirmed_at_sql(alias)} AS last_seen_at"
    return f"{alias}.last_seen_at" if alias else "last_seen_at"


def open_job_columns_sql() -> str:
    """OPEN_JOB_COLUMNS_SQL for the mode in force, chosen at call time."""
    return OPEN_JOB_COLUMNS_SQL.replace("j.last_seen_at", last_seen_column_sql("j"))


def load_open_landing_jobs() -> list[dict[str, Any]]:
    """Read every open job + source.org_type + org EIN fields; attach title facts."""
    import psycopg2
    from psycopg2.extras import RealDictCursor

    from app.db_config import db_config

    # The aliased predicate must stay the same rule as the bare one.
    predicate = open_jobs_sql("j")
    if predicate.replace("j.", "") != open_jobs_sql():
        raise RuntimeError("open job SQL drifted; update landings")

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
                    SELECT{open_job_columns_sql()}
                    FROM jobs j
                    LEFT JOIN sources s ON s.id = j.source_id
                    LEFT JOIN organisations o ON o.id = j.organisation_id
                    WHERE {predicate}
                    """
                )
                rows = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()

    # Postgres returns rows in no fixed order, and card order on a landing (ties on
    # last_seen_at) and the search index follow input order. A skipped catalogue pass
    # keeps what an earlier load built, so the result must depend only on the rows.
    rows.sort(key=lambda r: str(r.get("id") or ""))

    for row in rows:
        # Public boolean only — never expose EIN / excluded_reason on cards.
        row["ein_verified"] = organisation_ein_verified(
            row.get("ein"),
            row.get("excluded_reason"),
        )
        attach_facts(row)
    return rows


def build_live_catalog(*, index_on: int = INDEX_ON) -> list[dict[str, Any]]:
    """Load open jobs and return the full catalog (includes capped internal _jobs)."""
    jobs = load_open_landing_jobs()
    return build_catalog_from_jobs(jobs, index_on=index_on)


def get_cached_catalog() -> Optional[list[dict[str, Any]]]:
    with _lock:
        return _catalog


def rebuild_from_jobs(
    jobs: list[dict[str, Any]], *, index_on: int = INDEX_ON
) -> int:
    """Replace the landing catalog from an already loaded open-job list."""
    new_catalog = build_catalog_from_jobs(jobs, index_on=index_on)
    with _lock:
        global _catalog
        _catalog = new_catalog
    logger.info("[landings] cache rebuilt: %s entries", len(new_catalog))
    return len(new_catalog)


def publish_catalog(new_catalog: list[dict[str, Any]]) -> int:
    """Replace the landing catalog with one the change-only pass built (R-3)."""
    with _lock:
        global _catalog
        _catalog = new_catalog
    logger.info("[landings] cache rebuilt: %s entries", len(new_catalog))
    return len(new_catalog)


def rebuild_sync(*, index_on: int = INDEX_ON) -> int:
    """
    Replace the whole landing catalog. On failure, keep the previous catalog and
    re-raise. Returns the new entry count.
    """
    return rebuild_from_jobs(load_open_landing_jobs(), index_on=index_on)


def catalog_ready() -> bool:
    """True when the in-memory landing catalog has been built at least once."""
    with _lock:
        return _catalog is not None


def _claim_rebuild_locked() -> bool:
    """Under ``_lock``: claim the rebuild slot, or mark pending if one is running."""
    global _rebuilding, _rebuild_pending
    if _rebuilding:
        _rebuild_pending = True
        return False
    _rebuilding = True
    return True


def get_live_catalog(*, index_on: int = INDEX_ON) -> Optional[list[dict[str, Any]]]:
    """Return the cached catalog, or None while warming.

    Never blocks waiting for a cold rebuild. If the catalog is empty, ensures a
    single-flight rebuild is running (or relies on an in-flight catalogue_rebuild
    pass) and returns None so callers can answer 503 + Retry-After.
    """
    with _lock:
        if _catalog is not None:
            return _catalog
        if _rebuilding:
            return None
        # Coalesce with the W-57 pass when it already holds the worker: do not
        # start a second open-job load; that pass fills ``_catalog``.
        from app.catalogue_rebuild import pass_running

        if pass_running():
            return None
        claimed = _claim_rebuild_locked()
    if claimed:
        _spawn_rebuild_task()
    return None


def _finish_rebuild_locked_state() -> bool:
    """Clear rebuilding; return whether another rebuild was requested."""
    global _rebuilding, _rebuild_pending
    with _lock:
        _rebuilding = False
        pending = _rebuild_pending
        _rebuild_pending = False
        if pending:
            _rebuilding = True
        return pending


def _rebuild_once_keep_previous_on_error() -> None:
    try:
        rebuild_sync()
    except Exception:
        logger.exception("[landings] cache rebuild failed; keeping previous catalog")


def _spawn_rebuild_task(*, loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
    """Run the claimed rebuild without blocking the caller.

    Prefers an asyncio task on the running loop; falls back to a daemon thread when
    called from a worker thread so request handlers never inline a multi-second SELECT.
    """

    async def _run() -> None:
        try:
            while True:
                await asyncio.to_thread(_rebuild_once_keep_previous_on_error)
                if not _finish_rebuild_locked_state():
                    return
        except Exception:
            logger.exception("[landings] scheduled rebuild task failed")
            _finish_rebuild_locked_state()

    if loop is not None:
        try:
            loop.call_soon_threadsafe(lambda: loop.create_task(_run()))
        except RuntimeError:
            logger.warning("[landings] rebuild skipped; the event loop is closed")
            _finish_rebuild_locked_state()
        return

    try:
        running = asyncio.get_running_loop()
        running.create_task(_run())
        return
    except RuntimeError:
        pass

    def _thread_main() -> None:
        try:
            while True:
                _rebuild_once_keep_previous_on_error()
                if not _finish_rebuild_locked_state():
                    return
        except Exception:
            logger.exception("[landings] background rebuild failed")
            _finish_rebuild_locked_state()

    threading.Thread(
        target=_thread_main,
        name="landings-catalog-rebuild",
        daemon=True,
    ).start()


def schedule_rebuild_after_finish(
    succeeded: bool,
    loop: Optional[asyncio.AbstractEventLoop] = None,
) -> None:
    """
    After a crawl finish that committed successfully, rebuild the landing catalog.

    Single-flight: a finish that arrives mid-rebuild queues one follow-up.
    A finish that rolled back (succeeded=False) does not rebuild.
    """
    if not succeeded:
        return

    with _lock:
        if not _claim_rebuild_locked():
            return
    _spawn_rebuild_task(loop=loop)


async def ensure_startup_rebuild(timeout_s: float = STARTUP_REBUILD_TIMEOUT_S) -> None:
    """Await a bounded first catalog rebuild before serving. On timeout/failure, keep going."""
    try:
        await asyncio.wait_for(asyncio.to_thread(rebuild_sync), timeout=timeout_s)
    except asyncio.TimeoutError:
        logger.warning(
            "[landings] startup rebuild timed out after %ss; cold requests degrade with 503",
            timeout_s,
        )
    except Exception:
        logger.exception("[landings] startup rebuild failed; cold requests degrade with 503")
