"""
UX-11 PR 2: in-memory open-job search index for PublicSite parity.

Process-local (one uvicorn worker). Rebuilt on start-up and after each successful
crawl finish, same single-flight pattern as landings / title_facts_cache.

Legacy unfiltered ``loadOpenJobs`` paging stays on SQL unless the request opts
into discovery (filters, recommended/closing sort, facets, etc.).
"""
from __future__ import annotations

import asyncio
import logging
import threading
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any, Iterable, Optional

from app.landings import hub_membership, load_open_landing_jobs
from contracts.countries import (
    COUNTRY_NAMES,
    GLOBAL_LOCATION_RE,
    TITLE_GLOBAL_ROSTER_RE,
    countries_named,
    country_name,
    is_blank_or_junk_location,
)
# Package A: strip remote/hybrid/on-site before place classification (jobs.ts stripQualifiers).
from contracts.countries import _strip_qualifiers as strip_work_qualifiers

logger = logging.getLogger(__name__)

SOON_DAYS = 10
OLD_DAYS = 30
DAY_MS = 86_400_000

NONE_KEY = "__none"
GLOBAL_ROSTER_KEY = "__global"
OTHER_PLACES_KEY = "__other_places"

FACET_DIMS = ("contract", "level", "openTo", "work", "language")
FACET_SKIP_KEYS = frozenset(
    {
        "sector",
        "org",
        "country",
        "deadline",
        "contract",
        "level",
        "openTo",
        "work",
        "language",
        "day",
    }
)
MENTION_KINDS = frozenset(
    {"org", "country", "sector", "role", "function", "hub", "contract", "work"}
)
DEADLINE_BUCKETS = frozenset({"soon", "month", "later", "rolling", "none"})
DISCOVERY_SORTS = frozenset({"recommended", "closing"})

STARTUP_REBUILD_TIMEOUT_S = 30.0

_index: list[dict[str, Any]] = []
_built = False  # True after a completed rebuild (including an empty open set).
_lock = threading.Lock()
_rebuilding = False
_rebuild_pending = False


def _as_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None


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


def _deadline_str(value: Any) -> Optional[str]:
    d = _as_date(value)
    return d.isoformat() if d else None


def _last_seen_str(value: Any) -> Optional[str]:
    dt = _as_datetime(value)
    return dt.isoformat() if dt else None


def _trusted_iso(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    code = raw.strip().upper()
    if len(code) == 2 and code in COUNTRY_NAMES:
        return code
    return None


def _semicolon_entries(location: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in location:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch == ";":
            text = strip_work_qualifiers("".join(buf).strip())
            if text:
                parts.append(text)
            buf = []
        else:
            buf.append(ch)
    text = strip_work_qualifiers("".join(buf).strip())
    if text:
        parts.append(text)
    return parts


def resolve_iso(country_iso: Any, location: Any) -> Optional[str]:
    """Mirror PublicSite normaliseJobs iso: trusted flag code, else single named country."""
    trusted = _trusted_iso(country_iso)
    if trusted:
        return trusted
    if not isinstance(location, str) or not location.strip():
        return None
    named = countries_named(location)
    if len(named) != 1:
        return None
    entries = _semicolon_entries(location)
    if len(entries) >= 2 and any(len(countries_named(entry)) == 0 for entry in entries):
        return None
    return named[0]


def classify_location_scope_public(
    location: Optional[str],
    title: str,
    iso: Optional[str],
) -> str:
    """Package A place scope — no remote place bucket (Remote is Work style only)."""
    if iso:
        return "country"
    text = strip_work_qualifiers((location or "").strip())
    if text:
        if len(countries_named(text)) >= 2:
            return "global_roster"
        if len(_semicolon_entries(text)) >= 2:
            return "global_roster"
        if GLOBAL_LOCATION_RE.search(text):
            return "global_roster"
        if not is_blank_or_junk_location(text):
            return "other_places"
        return "unlisted"
    if title and TITLE_GLOBAL_ROSTER_RE.search(title):
        return "global_roster"
    return "unlisted"


def country_filter_key(iso: Optional[str], location_scope: str) -> str:
    if iso:
        return iso
    if location_scope == "global_roster":
        return GLOBAL_ROSTER_KEY
    if location_scope == "other_places":
        return OTHER_PLACES_KEY
    return NONE_KEY


def is_remote_modality(job: dict[str, Any]) -> bool:
    facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
    return job.get("is_remote") is True or facts.get("remote") is True


def work_modality_label(job: dict[str, Any]) -> Optional[str]:
    if not is_remote_modality(job):
        return None
    facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
    label = (facts.get("modality") or "").strip()
    return label or "Remote"


def _build_place(location: Optional[str], iso: Optional[str], country: Optional[str]) -> Optional[str]:
    if location:
        parts = [p.strip() for p in location.split(",") if p.strip()]
        unique: list[str] = []
        for p in parts:
            if p not in unique:
                unique.append(p)
        place = ", ".join(unique)
        if country and iso and place:
            named = countries_named(place)
            if iso not in named:
                place = f"{place}, {country}"
        return place or None
    if country:
        return country
    return None


def _browse_sectors(facts: dict[str, Any]) -> list[str]:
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


def enrich_index_row(raw: dict[str, Any]) -> dict[str, Any]:
    """Derive PublicSite fields once at rebuild. Facts must already be attached."""
    title = str(raw.get("title") or "")
    org = str(raw.get("org_name") or "")
    location = raw.get("location_raw")
    location_s = location if isinstance(location, str) else None
    iso = resolve_iso(raw.get("country_iso"), location_s)
    country = country_name(iso)
    place = _build_place(location_s, iso, country)
    scope = classify_location_scope_public(location_s, title, iso)
    facts = raw.get("facts") if isinstance(raw.get("facts"), dict) else {}
    hubs = sorted(
        hub_membership(
            org_type=str(raw.get("org_type") or ""),
            org_name=org,
            title=title,
            browse_sectors=_browse_sectors(facts),
        )
    )
    modality = work_modality_label(
        {"is_remote": raw.get("is_remote"), "facts": facts}
    )
    scope_text = ""
    if scope == "global_roster":
        scope_text = "global roster"
    elif scope == "other_places":
        scope_text = "other places"
    elif scope == "unlisted":
        scope_text = "country not listed"
    hay = f"{title} {org} {place or ''} {country or ''} {scope_text} {(modality or '').lower()}".lower()

    row = {
        "id": str(raw.get("id") or ""),
        "title": title,
        "org_name": org,
        "location_raw": location_s,
        "country_iso": _trusted_iso(raw.get("country_iso")) or iso,
        "is_remote": bool(raw.get("is_remote")),
        "deadline": _deadline_str(raw.get("deadline")),
        "apply_url": raw.get("apply_url") or "",
        "last_seen_at": _last_seen_str(raw.get("last_seen_at")),
        "org_type": raw.get("org_type"),
        "facts": facts,
        # Derived (request path)
        "iso": iso,
        "country_name": country,
        "place": place,
        "location_scope": scope,
        "country_filter_key": country_filter_key(iso, scope),
        "hub_slugs": hubs,
        "search_haystack": hay,
        "_deadline_date": _as_date(raw.get("deadline")),
        "_last_seen_dt": _as_datetime(raw.get("last_seen_at")),
    }
    return row


def build_index_from_jobs(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [enrich_index_row(job) for job in jobs if job.get("id") and job.get("org_name")]


def days_left(deadline: Optional[date], today: date) -> Optional[int]:
    if deadline is None:
        return None
    return (deadline - today).days


def seen_days_ago(last_seen: Optional[datetime], today: date) -> Optional[int]:
    if last_seen is None:
        return None
    seen_day = last_seen.astimezone(timezone.utc).date()
    return max(0, (today - seen_day).days)


def matches_deadline_bucket(
    *,
    days: Optional[int],
    rolling: bool,
    bucket: str,
) -> bool:
    if bucket == "rolling":
        return days is None and rolling
    if bucket == "none":
        return days is None and not rolling
    # Past deadlines are not open; never count them in soon/month/later.
    if days is None or days < 0:
        return False
    if bucket == "soon":
        return days <= SOON_DAYS
    if bucket == "month":
        return SOON_DAYS < days <= 30
    if bucket == "later":
        return days > 30
    return False


def is_still_open(job: dict[str, Any], *, server_today: Optional[date] = None) -> bool:
    """Open-set gate using the server calendar (not the visitor ``today`` param)."""
    today = server_today or date.today()
    deadline = job.get("_deadline_date")
    if deadline is not None and deadline < today:
        return False
    return True


def facet_value(job: dict[str, Any], dim: str) -> str:
    facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
    if dim == "contract":
        return facts.get("contract") or NONE_KEY
    if dim == "level":
        return facts.get("level") or NONE_KEY
    if dim == "openTo":
        return "International" if facts.get("openTo") == "International" else NONE_KEY
    if dim == "work":
        return "Remote" if is_remote_modality(job) else NONE_KEY
    if dim == "language":
        return facts.get("language") or NONE_KEY
    return NONE_KEY


def matches_text(job: dict[str, Any], query: str) -> bool:
    q = (query or "").strip().lower()
    if not q:
        return True
    hay = job.get("search_haystack") or ""
    return all(word in hay for word in q.split())


def _match_mention(job: dict[str, Any], kind: str, key: str) -> bool:
    facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
    if kind == "org":
        return job.get("org_name") == key
    if kind == "country":
        return job.get("iso") == key
    if kind == "sector":
        return key in (facts.get("sectors") or [])
    if kind == "role":
        return key in (facts.get("roles") or [])
    if kind == "function":
        return key in (facts.get("functions") or [])
    if kind == "hub":
        return key in (job.get("hub_slugs") or [])
    if kind == "contract":
        return facts.get("contract") == key
    if kind == "work":
        return is_remote_modality(job)
    return True


def job_matches_mentions(job: dict[str, Any], mentions: list[tuple[str, str]]) -> bool:
    if not mentions:
        return True
    by_kind: dict[str, list[str]] = defaultdict(list)
    for kind, key in mentions:
        by_kind[kind].append(key)
    for kind, keys in by_kind.items():
        if not any(_match_mention(job, kind, key) for key in keys):
            return False
    return True


def parse_mentions(raw: Optional[Iterable[str]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for item in raw or []:
        if not isinstance(item, str) or ":" not in item:
            continue
        kind, key = item.split(":", 1)
        kind = kind.strip()
        key = key.strip()
        if kind in MENTION_KINDS and key:
            out.append((kind, key))
    return out


class DiscoveryFilters:
    __slots__ = (
        "q",
        "orgs",
        "countries",
        "deadlines",
        "sectors",
        "contract",
        "level",
        "open_to",
        "work",
        "language",
        "day",
        "mentions",
        "today",
        "sort",
        "facet_skip",
        "include_facets",
        "include_open_count",
    )

    def __init__(
        self,
        *,
        q: Optional[str] = None,
        orgs: Optional[list[str]] = None,
        countries: Optional[list[str]] = None,
        deadlines: Optional[list[str]] = None,
        sectors: Optional[list[str]] = None,
        contract: Optional[list[str]] = None,
        level: Optional[list[str]] = None,
        open_to: Optional[list[str]] = None,
        work: Optional[list[str]] = None,
        language: Optional[list[str]] = None,
        day: Optional[str] = None,
        mentions: Optional[list[str]] = None,
        today: Optional[str] = None,
        sort: Optional[str] = None,
        facet_skip: Optional[list[str]] = None,
        include_facets: bool = False,
        include_open_count: bool = False,
    ) -> None:
        self.q = (q or "").strip()
        self.orgs = [o for o in (orgs or []) if o]
        self.countries = [c for c in (countries or []) if c]
        self.deadlines = [d for d in (deadlines or []) if d in DEADLINE_BUCKETS]
        self.sectors = [s for s in (sectors or []) if s]
        self.contract = [c for c in (contract or []) if c]
        self.level = [lv for lv in (level or []) if lv]
        self.open_to = [o for o in (open_to or []) if o]
        self.work = [w for w in (work or []) if w]
        self.language = [lang for lang in (language or []) if lang]
        self.day = (day or "").strip() or None
        self.mentions = parse_mentions(mentions)
        today_d = _as_date(today) if today else date.today()
        self.today = today_d or date.today()
        self.sort = sort if sort in DISCOVERY_SORTS else "recommended"
        skips = {s for s in (facet_skip or []) if s in FACET_SKIP_KEYS}
        self.facet_skip = skips
        self.include_facets = bool(include_facets)
        self.include_open_count = bool(include_open_count)


def wants_discovery_path(
    *,
    discovery: bool = False,
    sort: Optional[str] = None,
    orgs: Optional[list[str]] = None,
    countries: Optional[list[str]] = None,
    deadlines: Optional[list[str]] = None,
    sectors: Optional[list[str]] = None,
    contract: Optional[list[str]] = None,
    level: Optional[list[str]] = None,
    open_to: Optional[list[str]] = None,
    work: Optional[list[str]] = None,
    language: Optional[list[str]] = None,
    day: Optional[str] = None,
    mentions: Optional[list[str]] = None,
    today: Optional[str] = None,
    facets: bool = False,
    facet_skip: Optional[list[str]] = None,
    include_open_count: bool = False,
) -> bool:
    """True when the request should use the in-memory PublicSite index."""
    if discovery:
        return True
    if sort in DISCOVERY_SORTS:
        return True
    if facets or include_open_count or today or day:
        return True
    if facet_skip:
        return True
    if orgs or deadlines or sectors or mentions:
        return True
    if contract or level or open_to or work or language:
        return True
    if countries:
        if len(countries) > 1:
            return True
        if any(str(c).startswith("__") for c in countries):
            return True
    return False


def _picks_for(filters: DiscoveryFilters) -> dict[str, list[str]]:
    return {
        "contract": filters.contract,
        "level": filters.level,
        "openTo": filters.open_to,
        "work": filters.work,
        "language": filters.language,
    }


def job_matches(
    job: dict[str, Any],
    filters: DiscoveryFilters,
    *,
    skip: Optional[str] = None,
) -> bool:
    """AND across dimensions; OR within each multi-select (PublicSite matches)."""
    facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
    days = days_left(job.get("_deadline_date"), filters.today)

    if skip != "sector" and filters.sectors:
        row_sectors = facts.get("sectors") or []
        if not any(s in row_sectors for s in filters.sectors):
            return False
    if skip != "org" and filters.orgs:
        if job.get("org_name") not in filters.orgs:
            return False
    if skip != "country" and filters.countries:
        if job.get("country_filter_key") not in filters.countries:
            return False
    if skip != "deadline" and filters.deadlines:
        rolling = bool(facts.get("rolling"))
        if not any(
            matches_deadline_bucket(days=days, rolling=rolling, bucket=b)
            for b in filters.deadlines
        ):
            return False
    picks = _picks_for(filters)
    for dim in FACET_DIMS:
        if skip == dim:
            continue
        wanted = picks[dim]
        if not wanted:
            continue
        if facet_value(job, dim) not in wanted:
            return False
    if skip != "day" and filters.day:
        if job.get("deadline") != filters.day:
            return False
    if not matches_text(job, filters.q):
        return False
    if not job_matches_mentions(job, filters.mentions):
        return False
    return True


def sort_by_deadline(jobs: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    def key(j: dict[str, Any]) -> tuple:
        d = days_left(j.get("_deadline_date"), today)
        title = str(j.get("title") or "")
        jid = str(j.get("id") or "")
        if d is None:
            return (1, 0, title, jid)
        return (0, d, title, jid)

    return sorted(jobs, key=key)


def recommended_order(jobs: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    fresh = sort_by_deadline(
        [
            j
            for j in jobs
            if (ago := seen_days_ago(j.get("_last_seen_dt"), today)) is None or ago <= OLD_DAYS
        ],
        today,
    )
    stale = sort_by_deadline(
        [
            j
            for j in jobs
            if (ago := seen_days_ago(j.get("_last_seen_dt"), today)) is not None and ago > OLD_DAYS
        ],
        today,
    )
    pool = list(fresh)
    out: list[dict[str, Any]] = []
    while pool:
        a = out[-1] if out else None
        b = out[-2] if len(out) >= 2 else None
        i = 0
        if (
            a
            and b
            and a.get("org_name") == b.get("org_name")
            and pool[0].get("org_name") == a.get("org_name")
        ):
            other = next(
                (idx for idx, j in enumerate(pool) if j.get("org_name") != a.get("org_name")),
                -1,
            )
            if other > 0:
                i = other
        out.append(pool.pop(i))
    return out + stale


def _count_map(items: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for key in items:
        if key:
            counts[key] += 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def build_facets(
    jobs: list[dict[str, Any]],
    filters: DiscoveryFilters,
) -> dict[str, dict[str, int]]:
    """Facet counts with PublicSite skip semantics."""
    def pool(skip: str) -> list[dict[str, Any]]:
        # PublicSite always skips the dimension whose menu is open.
        return [j for j in jobs if job_matches(j, filters, skip=skip)]

    org_pool = pool("org")
    country_pool = pool("country")
    deadline_pool = pool("deadline")
    sector_pool = pool("sector")
    day_pool = pool("day")

    facets: dict[str, dict[str, int]] = {
        "org": _count_map(j.get("org_name") or "" for j in org_pool),
        "country": _count_map(j.get("country_filter_key") or "" for j in country_pool),
        "sector": _count_map(
            s
            for j in sector_pool
            for s in ((j.get("facts") or {}).get("sectors") or [])
            if isinstance(s, str) and s
        ),
        "day": _count_map(j.get("deadline") or "" for j in day_pool if j.get("deadline")),
    }

    deadline_counts = {b: 0 for b in ("soon", "month", "later", "rolling", "none")}
    for j in deadline_pool:
        facts = j.get("facts") if isinstance(j.get("facts"), dict) else {}
        days = days_left(j.get("_deadline_date"), filters.today)
        rolling = bool(facts.get("rolling"))
        for bucket in deadline_counts:
            if matches_deadline_bucket(days=days, rolling=rolling, bucket=bucket):
                deadline_counts[bucket] += 1
                break
    facets["deadline"] = {k: v for k, v in deadline_counts.items() if v > 0}

    for dim in FACET_DIMS:
        dim_pool = pool(dim)
        api_key = "open_to" if dim == "openTo" else dim
        facets[api_key] = _count_map(facet_value(j, dim) for j in dim_pool)

    # facet_skip from the client is already how PublicSite opens a menu (skip that dim).
    # Extra skips beyond the dimension's own menu are unused today; keep the param for PR3.
    _ = filters.facet_skip

    return facets


def project_card(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": job["id"],
        "org_name": job["org_name"],
        "title": job["title"],
        "location_raw": job.get("location_raw"),
        "country_iso": job.get("country_iso"),
        "is_remote": job.get("is_remote"),
        "deadline": job.get("deadline"),
        "apply_url": job.get("apply_url") or "",
        "last_seen_at": job.get("last_seen_at"),
        "org_type": job.get("org_type"),
        "facts": job.get("facts") or {},
    }


def search_index(
    jobs: list[dict[str, Any]],
    filters: DiscoveryFilters,
    *,
    page: int = 1,
    size: int = 20,
    view: Optional[str] = None,
) -> dict[str, Any]:
    page = max(1, page)
    size = max(1, min(100, size))
    # Drop past-deadline rows using the server clock (visitor ``today`` is sort/buckets only).
    server_today = date.today()
    open_jobs = [j for j in jobs if is_still_open(j, server_today=server_today)]
    matched = [j for j in open_jobs if job_matches(j, filters)]
    if filters.sort == "closing":
        ordered = sort_by_deadline(matched, filters.today)
    else:
        ordered = recommended_order(matched, filters.today)
    start = (page - 1) * size
    page_items = ordered[start : start + size]
    items = [project_card(j) for j in page_items]

    result: dict[str, Any] = {
        "items": items,
        "total": len(matched),
        "page": page,
        "size": size,
        "source": "index",
    }
    if filters.include_open_count:
        result["open_count"] = len(open_jobs)
    if filters.include_facets:
        result["facets"] = build_facets(open_jobs, filters)
    return result


def get_cached_index() -> list[dict[str, Any]]:
    with _lock:
        return list(_index)


def index_size() -> int:
    with _lock:
        return len(_index)


def drop_ids(ids: Iterable[str]) -> int:
    """Remove jobs by id immediately (admin soft/hard delete). Returns how many were dropped."""
    wanted = {str(i) for i in ids if i}
    if not wanted:
        return 0
    with _lock:
        global _index
        before = len(_index)
        _index = [j for j in _index if j.get("id") not in wanted]
        return before - len(_index)


def rebuild_sync() -> int:
    """Replace the whole index. On failure, keep the previous index."""
    jobs = load_open_landing_jobs()
    new_index = build_index_from_jobs(jobs)
    with _lock:
        global _index, _built
        _index = new_index
        _built = True
    logger.info("[public_search_index] cache rebuilt: %s jobs", len(new_index))
    return len(new_index)


def get_live_index() -> list[dict[str, Any]]:
    with _lock:
        if _built:
            return list(_index)
    rebuild_sync()
    with _lock:
        if not _built:
            raise RuntimeError("public search index not built after rebuild")
        return list(_index)


def _finish_rebuild_locked_state() -> bool:
    global _rebuilding, _rebuild_pending
    with _lock:
        _rebuilding = False
        pending = _rebuild_pending
        _rebuild_pending = False
        return pending


def _rebuild_once_keep_previous_on_error() -> None:
    try:
        rebuild_sync()
    except Exception as exc:
        from app.log_safety import redact_exception

        logger.error(
            "[public_search_index] cache rebuild failed; keeping previous index: %s",
            redact_exception(exc),
        )


def schedule_rebuild_after_finish(
    succeeded: bool,
    *,
    loop: Optional[asyncio.AbstractEventLoop] = None,
) -> None:
    if not succeeded:
        return
    global _rebuilding, _rebuild_pending
    with _lock:
        if _rebuilding:
            _rebuild_pending = True
            return
        _rebuilding = True

    async def _run() -> None:
        try:
            while True:
                await asyncio.to_thread(_rebuild_once_keep_previous_on_error)
                if not _finish_rebuild_locked_state():
                    break
                with _lock:
                    global _rebuilding
                    _rebuilding = True
        except Exception:
            logger.exception("[public_search_index] scheduled rebuild task failed")
            _finish_rebuild_locked_state()

    try:
        running = loop or asyncio.get_running_loop()
        running.create_task(_run())
    except RuntimeError:
        try:
            while True:
                _rebuild_once_keep_previous_on_error()
                if not _finish_rebuild_locked_state():
                    break
                with _lock:
                    _rebuilding = True
        except Exception:
            logger.exception("[public_search_index] inline rebuild failed")
            _finish_rebuild_locked_state()


async def ensure_startup_rebuild(timeout_s: float = STARTUP_REBUILD_TIMEOUT_S) -> None:
    try:
        await asyncio.wait_for(asyncio.to_thread(rebuild_sync), timeout=timeout_s)
    except asyncio.TimeoutError:
        logger.warning(
            "[public_search_index] startup rebuild timed out after %ss; cold requests rebuild on demand",
            timeout_s,
        )
    except Exception:
        logger.exception(
            "[public_search_index] startup rebuild failed; cold requests rebuild on demand"
        )


def query_discovery(
    filters: DiscoveryFilters,
    *,
    page: int = 1,
    size: int = 20,
    view: Optional[str] = None,
) -> dict[str, Any]:
    """Synchronous discovery search over the cached index (cold-rebuild if empty)."""
    jobs = get_live_index()
    return search_index(jobs, filters, page=page, size=size, view=view)
