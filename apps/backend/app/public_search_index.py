"""
UX-11 PR 2: in-memory open-job search index for PublicSite parity.

Process-local (one uvicorn worker). Rebuilt on start-up and after each successful
crawl finish, same single-flight pattern as landings / title_facts_cache.

Legacy unfiltered ``loadOpenJobs`` paging stays on SQL unless the request opts
into discovery (filters, recommended/closing sort, facets, etc.).
"""
from __future__ import annotations

import asyncio
import copy
import logging
import re
import threading
import time
from collections import OrderedDict, defaultdict, deque
from datetime import date, datetime, timezone
from typing import Any, Iterable, Optional

from app.landings import hub_membership, load_open_landing_jobs
from app.text_match import (
    compile_text_query,
    haystack_tokens,
    match_compiled,
    matches_text_query,
)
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
from contracts.open_job import deadline_on_or_after, server_today
from contracts.us_nonprofit_cohort import organisation_ein_verified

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

# Fire-and-forget on start-up: do not hold lifespan (the old Render health check allowed 5s; keep start-up quick).
STARTUP_REBUILD_TIMEOUT_S = 0.0
# Bound discovery filter abuse (in-memory scan over the whole catalogue).
MAX_Q_LEN = 200
MAX_FILTER_VALUES = 50

_index: list[dict[str, Any]] = []
_built = False  # True after a completed rebuild (including an empty open set).
_tombstones: set[str] = set()  # Ids removed after the last DB load; survive rebuild races.
_lock = threading.Lock()
_cv = threading.Condition(_lock)
_rebuilding = False
_rebuild_pending = False
# After a failed load, ``get_live_index`` waits this long before starting another, so a
# database that is down or slow is not hit with a full catalogue read per request (W-57).
RETRY_BACKOFF_S = 60.0
_last_failed_at: Optional[float] = None
_next_generation = 0
_published_generation = 0
# Bumped whenever the index changes (rebuild publish, drop_ids), so cached answers never outlive it.
_index_version = 0

# Finished discovery answers, keyed by the index version and the whole request. The 2 GB host
# has room; identical repeat searches (the page sends several per search) then cost nothing.
RESULT_CACHE_MAX = 256
_result_cache: "OrderedDict[tuple, dict[str, Any]]" = OrderedDict()
_result_cache_version = -1
_result_cache_lock = threading.Lock()


def begin_rebuild_generation() -> int:
    """Assign a generation before a catalogue SELECT so a later start can win."""
    global _next_generation
    with _cv:
        _next_generation += 1
        return _next_generation


def _server_today() -> date:
    """UTC calendar day — the shared open-job clock, not the host's local day."""
    return server_today()


def _cap_list(values: Optional[list[str]], *, limit: int = MAX_FILTER_VALUES) -> list[str]:
    out: list[str] = []
    for value in values or []:
        if not value:
            continue
        out.append(value)
        if len(out) >= limit:
            break
    return out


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


def enrich_index_row(raw: dict[str, Any], *, hubs_of: Any = None) -> dict[str, Any]:
    """Derive PublicSite fields once at rebuild. Facts must already be attached.

    ``hubs_of`` lets the change-only pass (R-3) share the hub answer with the landings;
    without it hub_membership is used.
    """
    title = str(raw.get("title") or "")
    org = str(raw.get("org_name") or "")
    location = raw.get("location_raw")
    location_s = location if isinstance(location, str) else None
    iso = resolve_iso(raw.get("country_iso"), location_s)
    country = country_name(iso)
    place = _build_place(location_s, iso, country)
    scope = classify_location_scope_public(location_s, title, iso)
    facts = raw.get("facts") if isinstance(raw.get("facts"), dict) else {}
    ein = raw.get("ein")
    excluded_reason = raw.get("excluded_reason")
    hubs = sorted(
        (hubs_of or hub_membership)(
            org_type=str(raw.get("org_type") or ""),
            org_name=org,
            title=title,
            browse_sectors=_browse_sectors(facts),
            country_iso=_trusted_iso(raw.get("country_iso")) or iso,
            is_remote=bool(raw.get("is_remote")),
            ein=str(ein) if ein else None,
            excluded_reason=str(excluded_reason) if excluded_reason else None,
        )
    )
    ein_verified = bool(raw.get("ein_verified")) or organisation_ein_verified(
        str(ein) if ein else None,
        str(excluded_reason) if excluded_reason else None,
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
        "ein_verified": ein_verified,
        "facts": facts,
        # Derived (request path)
        "iso": iso,
        "country_name": country,
        "place": place,
        "location_scope": scope,
        "country_filter_key": country_filter_key(iso, scope),
        "hub_slugs": hubs,
        "search_haystack": hay,
        # Folded + stemmed words of the haystack, read once here so a text search is set lookups.
        "search_tokens": haystack_tokens(hay),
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
    """Open-set gate using the server UTC calendar (not the visitor ``today`` param)."""
    today = server_today or _server_today()
    return deadline_on_or_after(job.get("_deadline_date"), today)


def is_open_for_visitor(
    job: dict[str, Any],
    *,
    visitor_today: date,
    server_today: Optional[date] = None,
) -> bool:
    """UTC open-set, then hide deadlines already past on the visitor's calendar (UX-08).

    PublicSite also filters with local ``isOpen``; returning visitor-past rows first
    (recommended = soonest deadline) emptied the interactive list east of UTC.
    """
    if not is_still_open(job, server_today=server_today):
        return False
    days = days_left(job.get("_deadline_date"), visitor_today)
    if days is not None and days < 0:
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
    return matches_text_query(job.get("search_haystack") or "", query)


def job_text_and_mentions_ok(job: dict[str, Any], filters: "DiscoveryFilters") -> bool:
    """The free-text and @mention part of a match (never skipped by any facet group)."""
    if filters.compiled_q.terms:
        hay = job.get("search_haystack") or ""
        tokens = job.get("search_tokens")
        if tokens is None:
            tokens = haystack_tokens(hay)
        if not match_compiled(filters.compiled_q, hay, tokens):
            return False
    return job_matches_mentions(job, filters.mentions)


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
        # Frontend token key is always "Remote" (composerSuggest.tokenFromEntry).
        if key not in ("Remote", "remote"):
            return False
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
        "compiled_q",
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
        self.q = (q or "").strip()[:MAX_Q_LEN]
        self.compiled_q = compile_text_query(self.q)
        self.orgs = _cap_list(orgs)
        self.countries = _cap_list(countries)
        self.deadlines = [d for d in _cap_list(deadlines) if d in DEADLINE_BUCKETS]
        self.sectors = _cap_list(sectors)
        self.contract = _cap_list(contract)
        self.level = _cap_list(level)
        self.open_to = _cap_list(open_to)
        self.work = _cap_list(work)
        self.language = _cap_list(language)
        self.day = (day or "").strip() or None
        self.mentions = parse_mentions(mentions)[:MAX_FILTER_VALUES]
        today_d = _as_date(today) if today else _server_today()
        self.today = today_d or _server_today()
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
    text_checked: bool = False,
) -> bool:
    """AND across dimensions; OR within each multi-select (PublicSite matches).

    ``text_checked`` means the caller already applied the free-text and @mention test
    (``job_text_and_mentions_ok``), so it is not repeated for every facet group.
    """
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
    if not text_checked and not job_text_and_mentions_ok(job, filters):
        return False
    return True


def _failed_dims(job: dict[str, Any], filters: DiscoveryFilters) -> tuple[str, ...]:
    """The filter dimensions this job fails (free text and @mentions excluded).

    Mirrors ``job_matches`` check for check, so a job matches with ``skip=d`` exactly when it
    fails nothing or fails only ``d``.
    """
    failed: list[str] = []
    facts = job.get("facts") if isinstance(job.get("facts"), dict) else {}
    if filters.sectors:
        row_sectors = facts.get("sectors") or []
        if not any(s in row_sectors for s in filters.sectors):
            failed.append("sector")
    if filters.orgs and job.get("org_name") not in filters.orgs:
        failed.append("org")
    if filters.countries and job.get("country_filter_key") not in filters.countries:
        failed.append("country")
    if filters.deadlines:
        days = days_left(job.get("_deadline_date"), filters.today)
        rolling = bool(facts.get("rolling"))
        if not any(
            matches_deadline_bucket(days=days, rolling=rolling, bucket=b)
            for b in filters.deadlines
        ):
            failed.append("deadline")
    picks = _picks_for(filters)
    for dim in FACET_DIMS:
        wanted = picks[dim]
        if wanted and facet_value(job, dim) not in wanted:
            failed.append(dim)
    if filters.day and job.get("deadline") != filters.day:
        failed.append("day")
    return tuple(failed)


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
    # Deque: common path is O(1) popleft; org-break skips without list.pop(0) on every take.
    pool: deque[dict[str, Any]] = deque(fresh)
    out: list[dict[str, Any]] = []
    while pool:
        a = out[-1] if out else None
        b = out[-2] if len(out) >= 2 else None
        if (
            a
            and b
            and a.get("org_name") == b.get("org_name")
            and pool[0].get("org_name") == a.get("org_name")
        ):
            skipped: deque[dict[str, Any]] = deque()
            while pool and pool[0].get("org_name") == a.get("org_name"):
                skipped.append(pool.popleft())
            if pool:
                out.append(pool.popleft())
                while skipped:
                    pool.appendleft(skipped.pop())
            else:
                # Every remaining job is the same org — take the soonest.
                out.append(skipped.popleft())
                while skipped:
                    pool.appendleft(skipped.pop())
        else:
            out.append(pool.popleft())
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
    *,
    text_checked: bool = False,
    fast: bool = True,
) -> dict[str, dict[str, int]]:
    """Facet counts with PublicSite skip semantics.

    When ``facet_skip`` is non-empty, only those dimensions are returned (menu refresh).
    Each returned dimension always skips its own selections while counting.
    ``text_checked``: ``jobs`` already passed the free-text and @mention test.
    ``fast``: work out once, per job, which filters it fails; a facet group then keeps the
    jobs that fail nothing, or fail only its own filter. ``fast=False`` re-runs every filter
    for every group (the original way, kept so tests can prove both agree).
    """
    if fast:
        base = jobs if text_checked else [j for j in jobs if job_text_and_mentions_ok(j, filters)]
        failures = [(j, _failed_dims(j, filters)) for j in base]

        def pool(skip: str) -> list[dict[str, Any]]:
            return [
                j for j, f in failures if not f or (len(f) == 1 and f[0] == skip)
            ]
    else:
        def pool(skip: str) -> list[dict[str, Any]]:
            return [
                j for j in jobs if job_matches(j, filters, skip=skip, text_checked=text_checked)
            ]

    want = filters.facet_skip
    want_all = not want

    def include(dim: str) -> bool:
        return want_all or dim in want

    facets: dict[str, dict[str, int]] = {}

    if include("org"):
        facets["org"] = _count_map(j.get("org_name") or "" for j in pool("org"))
    if include("country"):
        facets["country"] = _count_map(
            j.get("country_filter_key") or "" for j in pool("country")
        )
    if include("sector"):
        facets["sector"] = _count_map(
            s
            for j in pool("sector")
            for s in ((j.get("facts") or {}).get("sectors") or [])
            if isinstance(s, str) and s
        )
    if include("day"):
        facets["day"] = _count_map(
            j.get("deadline") or "" for j in pool("day") if j.get("deadline")
        )
    if include("deadline"):
        deadline_counts = {b: 0 for b in ("soon", "month", "later", "rolling", "none")}
        for j in pool("deadline"):
            facts = j.get("facts") if isinstance(j.get("facts"), dict) else {}
            days = days_left(j.get("_deadline_date"), filters.today)
            rolling = bool(facts.get("rolling"))
            for bucket in deadline_counts:
                if matches_deadline_bucket(days=days, rolling=rolling, bucket=bucket):
                    deadline_counts[bucket] += 1
                    break
        facets["deadline"] = {k: v for k, v in deadline_counts.items() if v > 0}

    for dim in FACET_DIMS:
        if not include(dim):
            continue
        api_key = "open_to" if dim == "openTo" else dim
        facets[api_key] = _count_map(facet_value(j, dim) for j in pool(dim))

    # Composer @ catalog dims (full facets only — not facet_skip menu refresh).
    if want_all:
        role_pool = pool("role")
        facets["role"] = _count_map(
            r
            for j in role_pool
            for r in ((j.get("facts") or {}).get("roles") or [])
            if isinstance(r, str) and r
        )
        function_pool = pool("function")
        facets["function"] = _count_map(
            f
            for j in function_pool
            for f in ((j.get("facts") or {}).get("functions") or [])
            if isinstance(f, str) and f
        )
        hub_pool = pool("hub")
        facets["hub"] = _count_map(
            h for j in hub_pool for h in (j.get("hub_slugs") or []) if isinstance(h, str) and h
        )
        title_counts: dict[str, int] = defaultdict(int)
        title_label: dict[str, str] = {}
        for j in pool("title"):
            for word in _title_words(str(j.get("title") or "")):
                key = word.lower()
                title_counts[key] += 1
                title_label.setdefault(key, word)
        # Cap payload; composer shows top matches only.
        top_titles = sorted(title_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:200]
        facets["title"] = {title_label[k]: n for k, n in top_titles if n > 0}

    return facets


_TITLE_STOP = frozenset(
    {
        "a",
        "an",
        "and",
        "as",
        "at",
        "based",
        "for",
        "from",
        "in",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
        "within",
    }
)
_TITLE_WORD_RE = re.compile(r"[A-Za-z][A-Za-z&/-]{2,}")


def _title_words(title: str) -> list[str]:
    out: list[str] = []
    for part in _TITLE_WORD_RE.findall(title or ""):
        if part.lower() in _TITLE_STOP:
            continue
        out.append(part)
    return out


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
        "ein_verified": bool(job.get("ein_verified")),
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
    # UTC open-set, then visitor calendar: PublicSite hides local-past deadlines (UX-08).
    server_today = _server_today()
    open_jobs = [
        j
        for j in jobs
        if is_open_for_visitor(
            j, visitor_today=filters.today, server_today=server_today
        )
    ]
    # Free text and @mentions are the same for every facet group, so test them once.
    text_ok = [j for j in open_jobs if job_text_and_mentions_ok(j, filters)]
    matched = [j for j in text_ok if job_matches(j, filters, text_checked=True)]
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
        result["facets"] = build_facets(text_ok, filters, text_checked=True)
    return result


def get_cached_index() -> list[dict[str, Any]]:
    with _lock:
        return list(_index)


def index_size() -> int:
    with _lock:
        return len(_index)


def drop_ids(ids: Iterable[str]) -> int:
    """Remove jobs by id immediately; tombstone them so a concurrent rebuild cannot revive them."""
    wanted = {str(i) for i in ids if i}
    if not wanted:
        return 0
    with _cv:
        global _index, _tombstones, _index_version, _sitemap_cache
        before = len(_index)
        _tombstones |= wanted
        _index = [j for j in _index if j.get("id") not in wanted]
        _index_version += 1
        _sitemap_cache = None
        return before - len(_index)


def drop_ids_or_schedule_rebuild(ids: Iterable[str]) -> int:
    """``drop_ids`` with a full rebuild fallback if the in-memory purge fails."""
    try:
        return drop_ids(ids)
    except Exception as exc:
        from app.log_safety import redact_exception

        logger.error(
            "[public_search_index] drop_ids failed; scheduling rebuild: %s",
            redact_exception(exc),
        )
        try:
            from app.catalogue_rebuild import schedule_catalogue_rebuild

            schedule_catalogue_rebuild(True)
        except Exception as schedule_exc:
            logger.error(
                "[public_search_index] rebuild schedule after drop_ids failure also failed: %s",
                redact_exception(schedule_exc),
            )
        return 0


def rebuild_from_jobs(
    jobs: list[dict[str, Any]],
    *,
    tombstones_at_start: Optional[set[str]] = None,
    generation: Optional[int] = None,
) -> int:
    """Replace the whole index from an already loaded open-job list."""
    if generation is None:
        generation = begin_rebuild_generation()
    if tombstones_at_start is None:
        with _cv:
            tombstones_at_start = set(_tombstones)
    loaded_ids = {str(j.get("id") or "") for j in jobs if j.get("id")}
    new_index = build_index_from_jobs(jobs)
    return publish_index(
        new_index, loaded_ids, tombstones_at_start=tombstones_at_start, generation=generation
    )


def publish_index(
    new_index: list[dict[str, Any]],
    loaded_ids: set[str],
    *,
    tombstones_at_start: set[str],
    generation: int,
) -> int:
    """Swap in a built index under the generation and tombstone rules of rebuild_sync."""
    global _index, _built, _tombstones, _published_generation, _index_version, _sitemap_cache
    with _cv:
        if generation < _published_generation:
            logger.info(
                "[public_search_index] skipped stale rebuild generation %s; kept %s",
                generation,
                _published_generation,
            )
            return len(_index)
        during = _tombstones - tombstones_at_start
        if during:
            new_index = [j for j in new_index if j.get("id") not in during]
        _index = new_index
        _index_version += 1
        _sitemap_cache = None
        _built = True
        _published_generation = generation
        # Keep only in-flight tombstones still present in this load (delete-vs-SELECT race).
        _tombstones = {t for t in during if t in loaded_ids}
        _cv.notify_all()
    logger.info("[public_search_index] cache rebuilt: %s jobs", len(new_index))
    return len(new_index)


def rebuild_sync() -> int:
    """Replace the whole index. On failure, keep the previous index.

    Tombstones present *before* this load started are cleared by the DB snapshot:
    if the id is still open (restore / return-on-sight), it is published; if gone, it
    stays out. Only ids tombstoned *during* the load are excluded from the swap, so a
    delete that races the SELECT cannot reappear.
    """
    generation = begin_rebuild_generation()
    with _cv:
        tombstones_at_start = set(_tombstones)
    jobs = load_open_landing_jobs()
    return rebuild_from_jobs(
        jobs, tombstones_at_start=tombstones_at_start, generation=generation
    )


def _claim_rebuild_locked() -> bool:
    """Under ``_cv``: claim the rebuild slot, or mark pending if one is running."""
    global _rebuilding, _rebuild_pending
    if _rebuilding:
        _rebuild_pending = True
        return False
    _rebuilding = True
    return True


def _finish_rebuild_locked_state() -> bool:
    """Clear rebuilding; return whether another rebuild was requested. Notify waiters."""
    global _rebuilding, _rebuild_pending
    with _cv:
        _rebuilding = False
        pending = _rebuild_pending
        _rebuild_pending = False
        if pending:
            _rebuilding = True
        else:
            _cv.notify_all()
        return pending


def _rebuild_once_keep_previous_on_error() -> None:
    global _last_failed_at
    try:
        rebuild_sync()
        _last_failed_at = None
    except Exception as exc:
        from app.log_safety import redact_exception

        _last_failed_at = time.monotonic()
        logger.error(
            "[public_search_index] cache rebuild failed; keeping previous index: %s",
            redact_exception(exc),
        )


def index_ready() -> bool:
    """True after at least one completed rebuild (including an empty open set)."""
    with _lock:
        return _built


def get_live_index() -> Optional[list[dict[str, Any]]]:
    """Return the cached index, or None while warming.

    Never blocks waiting for a cold rebuild. If the index is not ready, ensures a
    single-flight rebuild is running and returns None so callers can degrade fast.
    """
    with _cv:
        if _built:
            return list(_index)
        if _rebuilding:
            return None
        if (
            _last_failed_at is not None
            and time.monotonic() - _last_failed_at < RETRY_BACKOFF_S
        ):
            return None
        claimed = _claim_rebuild_locked()
    if claimed:
        _spawn_rebuild_task()
    return None


def _spawn_rebuild_task(*, loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
    """Run the claimed rebuild without blocking the caller.

    Prefers an asyncio task on the running loop; falls back to a daemon thread when
    called from a worker thread (``asyncio.to_thread``) so request handlers never
    inline a multi-second DB scan.
    """

    async def _run() -> None:
        try:
            while True:
                await asyncio.to_thread(_rebuild_once_keep_previous_on_error)
                if not _finish_rebuild_locked_state():
                    break
        except Exception as exc:
            from app.log_safety import redact_exception

            logger.error(
                "[public_search_index] scheduled rebuild task failed: %s",
                redact_exception(exc),
            )
            _finish_rebuild_locked_state()

    try:
        running = loop or asyncio.get_running_loop()
        running.create_task(_run())
        return
    except RuntimeError:
        pass

    def _thread_main() -> None:
        try:
            while True:
                _rebuild_once_keep_previous_on_error()
                if not _finish_rebuild_locked_state():
                    break
        except Exception as exc:
            from app.log_safety import redact_exception

            logger.error(
                "[public_search_index] background rebuild failed: %s",
                redact_exception(exc),
            )
            _finish_rebuild_locked_state()

    threading.Thread(
        target=_thread_main,
        name="public-search-index-rebuild",
        daemon=True,
    ).start()


def schedule_rebuild_after_finish(
    succeeded: bool,
    *,
    loop: Optional[asyncio.AbstractEventLoop] = None,
) -> None:
    if not succeeded:
        return
    with _cv:
        if not _claim_rebuild_locked():
            return
    _spawn_rebuild_task(loop=loop)


async def ensure_startup_rebuild(timeout_s: float = STARTUP_REBUILD_TIMEOUT_S) -> None:
    """Kick a single-flight rebuild; do not hold lifespan open for it."""
    with _cv:
        if _built:
            return
        if not _claim_rebuild_locked():
            return
    _spawn_rebuild_task()
    if timeout_s <= 0:
        logger.info(
            "[public_search_index] startup rebuild started in background; discovery degrades until ready"
        )
        return
    # Optional brief wait for local/dev; production uses timeout_s=0.
    deadline = asyncio.get_running_loop().time() + timeout_s
    while asyncio.get_running_loop().time() < deadline:
        if index_ready():
            return
        await asyncio.sleep(0.05)
    logger.warning(
        "[public_search_index] startup rebuild still running after %ss; discovery stays degraded until ready",
        timeout_s,
    )


def _warming_discovery_page(
    *,
    page: int,
    size: int,
    include_open_count: bool,
    include_facets: bool,
) -> dict[str, Any]:
    """Fast empty page while the in-memory index is still building."""
    page = max(1, page)
    size = max(1, min(100, size))
    result: dict[str, Any] = {
        "items": [],
        "total": 0,
        "page": page,
        "size": size,
        "source": "warming",
    }
    if include_open_count:
        result["open_count"] = 0
    if include_facets:
        result["facets"] = {}
    return result


# T6-06: light sitemap feed (id / title / last_seen only). Large pages, stable id order.
SITEMAP_FEED_MAX_LIMIT = 5000
SITEMAP_FEED_DEFAULT_LIMIT = 2000


def project_sitemap_item(job: dict[str, Any]) -> dict[str, Any]:
    """Whitelist fields for the public sitemap feed (no descriptions)."""
    return {
        "id": job["id"],
        "title": job.get("title") or "",
        "last_seen_at": job.get("last_seen_at"),
    }


# R-4: the sorted open jobs of one index version. Lists in ``_index`` are replaced, never
# changed in place, so the build runs outside ``_lock``. Lock order: ``_sitemap_lock``, ``_lock``.
_sitemap_lock = threading.Lock()
# (index version, the ``_index`` list itself, server day, sorted open jobs)
_sitemap_cache: Optional[tuple[int, list[dict[str, Any]], date, tuple[dict[str, Any], ...]]] = None


def _sorted_sitemap_jobs() -> Optional[tuple[dict[str, Any], ...]]:
    """Open jobs sorted by id, built once per index version (and per server day, because a
    deadline passes at UTC midnight without a swap). None while the index is warming."""
    global _sitemap_cache
    with _lock:
        built = _built
    if not built:
        # Starts the single-flight rebuild, as every other reader does.
        if get_live_index() is None:
            return None
    with _sitemap_lock:
        with _lock:
            if not _built:
                return None
            index, version, cached = _index, _index_version, _sitemap_cache
        today = _server_today()
        if (
            cached is not None
            and cached[0] == version
            and cached[1] is index
            and cached[2] == today
        ):
            return cached[3]
        rows = sorted(
            (j for j in index if is_still_open(j, server_today=today)),
            key=lambda j: str(j.get("id") or ""),
        )
        open_jobs = tuple(rows)
        with _lock:
            # A swap meanwhile cleared the cache; this list answers only the request that built it.
            if _index is index and _index_version == version:
                _sitemap_cache = (version, index, today, open_jobs)
        return open_jobs


def query_sitemap_jobs(*, offset: int = 0, limit: int = SITEMAP_FEED_DEFAULT_LIMIT) -> dict[str, Any]:
    """Page open jobs from the in-memory index for sitemap builds (W-57 / T6-06).

    Warming returns ``source=warming`` with empty items (never a ready zero while cold).
    Ready answers use ``source=index`` and stable order by id. ``total`` is always the
    full open count so clients can assert completeness across pages.
    """
    offset = max(0, int(offset or 0))
    limit = max(1, min(SITEMAP_FEED_MAX_LIMIT, int(limit or SITEMAP_FEED_DEFAULT_LIMIT)))
    open_jobs = _sorted_sitemap_jobs()
    if open_jobs is None:
        return {
            "items": [],
            "total": 0,
            "offset": offset,
            "limit": limit,
            "next_offset": None,
            "source": "warming",
        }
    total = len(open_jobs)
    page_items = open_jobs[offset : offset + limit]
    items = [project_sitemap_item(j) for j in page_items]
    next_offset = offset + len(items) if offset + len(items) < total else None
    return {
        "items": items,
        "total": total,
        "offset": offset,
        "limit": limit,
        "next_offset": next_offset,
        "source": "index",
    }


def query_discovery(
    filters: DiscoveryFilters,
    *,
    page: int = 1,
    size: int = 20,
    view: Optional[str] = None,
) -> dict[str, Any]:
    """Synchronous discovery search; empty ``source=warming`` until the index is ready."""
    # Read the version first: if the index is swapped after this, the key is merely out of date.
    version = _index_version
    jobs = get_live_index()
    if jobs is None:
        return _warming_discovery_page(
            page=page,
            size=size,
            include_open_count=filters.include_open_count,
            include_facets=filters.include_facets,
        )
    key = _result_cache_key(version, jobs, filters, page=page, size=size, view=view)
    cached = _result_cache_get(key)
    if cached is not None:
        return cached
    result = search_index(jobs, filters, page=page, size=size, view=view)
    _result_cache_put(key, result)
    return copy.deepcopy(result)


def _result_cache_key(
    version: int,
    jobs: list[dict[str, Any]],
    filters: DiscoveryFilters,
    *,
    page: int,
    size: int,
    view: Optional[str],
) -> tuple:
    """Everything the answer depends on: the index (version and identity) and the whole request."""
    return (
        version,
        len(jobs),
        id(jobs[0]) if jobs else 0,
        id(jobs[-1]) if jobs else 0,
        _server_today().isoformat(),
        filters.today.isoformat(),
        filters.q,
        tuple(filters.orgs),
        tuple(filters.countries),
        tuple(filters.deadlines),
        tuple(filters.sectors),
        tuple(filters.contract),
        tuple(filters.level),
        tuple(filters.open_to),
        tuple(filters.work),
        tuple(filters.language),
        filters.day,
        tuple(filters.mentions),
        filters.sort,
        tuple(sorted(filters.facet_skip)),
        filters.include_facets,
        filters.include_open_count,
        page,
        size,
        view,
    )


def _result_cache_get(key: tuple) -> Optional[dict[str, Any]]:
    global _result_cache_version
    with _result_cache_lock:
        if _result_cache_version != key[0]:
            _result_cache.clear()
            _result_cache_version = key[0]
            return None
        hit = _result_cache.get(key)
        if hit is None:
            return None
        _result_cache.move_to_end(key)
    return copy.deepcopy(hit)


def _result_cache_put(key: tuple, result: dict[str, Any]) -> None:
    global _result_cache_version
    with _result_cache_lock:
        if _result_cache_version != key[0]:
            _result_cache.clear()
            _result_cache_version = key[0]
        _result_cache[key] = copy.deepcopy(result)
        _result_cache.move_to_end(key)
        while len(_result_cache) > RESULT_CACHE_MAX:
            _result_cache.popitem(last=False)


def clear_result_cache() -> None:
    with _result_cache_lock:
        _result_cache.clear()
