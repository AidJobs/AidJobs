"""Revalidate targets (R-2): which website pages the revalidate hook asks to refresh.

The catalogue pass (role all or web only) digests what the website renders from memory:

* every landing's detail payload (``/api/public/landings/{kind}/{slug}``), keyed by its path;
* the home page's discovery answers (the About stats and llms.txt read a subset of them);
* the sitemap inputs (open job ids and titles, and the indexable landing paths).

Each digest leaves out ``last_seen_at``, as the R-1 fingerprint does (cached pages drop it).
Card order and the 100-card cap are kept, because the page renders them.

Every memory state since the website last answered 2xx may have been cached by the website
(ISR regenerates a page whenever it expires), so the changes of every swap are accumulated, not
only the difference between the told state and the new one. The hook then sends the changed
landing paths and whether home and the sitemaps changed. Anything this module cannot vouch for
asks for a full refresh, which is what every hook did before R-2:

* the first catalogue of a process (the website's state is unknown), unless the startup pass
  finds the website already has this catalogue (R-1's saved fingerprint);
* landings replaced outside the catalogue pass (an on-demand rebuild);
* a digest that failed, or more than ``MAX_TARGETED_LANDINGS`` changed landings.

A search index change outside the pass (``drop_ids``) marks home and the sitemaps changed.

Payload (POST body, JSON; the secret header is unchanged):

    {"schema": 1, "scope": "targeted", "landings": ["/country/ke", ...],
     "home": true, "sitemap": false}
    {"schema": 1, "scope": "full", "reason": "..."}

A website from before R-2 ignores the body and refreshes everything, so either deploy order works.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import date, datetime
from typing import Any, NamedTuple, Optional

logger = logging.getLogger(__name__)

SCHEMA = 1
SCOPE_TARGETED = "targeted"
SCOPE_FULL = "full"
# Above this many changed landings one full refresh is cheaper than the list (about 400 exist).
MAX_TARGETED_LANDINGS = 1000

# The home page's server fetches (app/(site)/page.tsx): the first recommended page with facets
# and the open count, and the first closing-soon page. lib/site/publicStats.ts asks the first of
# them with size 1, so its answer is covered. Keep these in step with the website.
HOME_PAGE_SIZE = 100


class Snapshot(NamedTuple):
    landings: dict[str, str]
    home: str
    sitemap: str
    catalog: object
    index_version: int


class Targets(NamedTuple):
    payload: dict[str, Any]
    seq: int
    landings: frozenset


class _NotBuilt(Exception):
    pass


_lock = threading.Lock()
_last: Optional[Snapshot] = None
_pending_landings: set[str] = set()
# The counter value of each pending landing's latest change.
_landing_changed_at: dict[str, int] = {}
_pending_home = False
_pending_sitemap = False
# Why the next hook must refresh everything; None when targeted is enough.
_pending_full: Optional[str] = "no catalogue observed in this process yet"
# Bumped on every change to the pending state, so an answer only clears what it was sent.
_seq = 0


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=repr)
    return f"{type(value).__name__}:{value}"


def _digest(value: Any) -> str:
    raw = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_json_default
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _without_last_seen(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k != "last_seen_at"}


def landing_digests(catalog: list[dict[str, Any]]) -> dict[str, str]:
    """Path -> digest of the landing detail payload (``landings.find_landing``), last_seen_at
    left out."""
    out: dict[str, str] = {}
    for entry in catalog:
        view = {
            "kind": entry["kind"],
            "slug": entry["slug"],
            "label": entry["label"],
            "count": entry["count"],
            "org_count": int(entry.get("org_count") or 0),
            "indexable": entry["indexable"],
            "path": entry["path"],
            "jobs": [_without_last_seen(card) for card in entry.get("_jobs") or ()],
        }
        out[str(entry["path"])] = _digest(view)
    return out


def _home_queries():
    from app.public_search_index import DiscoveryFilters

    return (
        DiscoveryFilters(sort="recommended", include_facets=True, include_open_count=True),
        DiscoveryFilters(sort="closing", deadlines=["soon"]),
    )


def home_digest(index: list[dict[str, Any]]) -> str:
    """Digest of the home page's discovery answers, as the website asks them (no visitor day)."""
    from app.public_search_index import search_index

    answers = []
    for filters in _home_queries():
        result = search_index(index, filters, page=1, size=HOME_PAGE_SIZE)
        result["items"] = [_without_last_seen(item) for item in result.get("items") or ()]
        answers.append(result)
    return _digest(answers)


def sitemap_digest(index: list[dict[str, Any]], catalog: list[dict[str, Any]]) -> str:
    """Digest of the sitemap inputs: open job ids and titles (``query_sitemap_jobs``) and the
    indexable landing paths (child sitemap 0).

    The sitemap index and every child sitemap read this same sorted list (a count and fixed
    ranges), so one change to the set refreshes all of them through the one sitemap tag."""
    from app.public_search_index import _server_today, is_still_open

    today = _server_today()
    jobs = sorted(
        (str(j.get("id") or ""), j.get("title") or "")
        for j in index
        if is_still_open(j, server_today=today)
    )
    paths = [e["path"] for e in catalog if e.get("indexable")]
    return _digest({"jobs": jobs, "landings": paths})


def take_snapshot(previous: Optional[Snapshot] = None) -> Snapshot:
    """Digest the landings and search index this process serves now."""
    from app import landings, public_search_index

    with landings._lock:
        catalog = landings._catalog
    with public_search_index._cv:
        built = public_search_index._built
        index = list(public_search_index._index)
        version = public_search_index._index_version
    if catalog is None:
        raise _NotBuilt("landings not built")
    if not built:
        raise _NotBuilt("search index not built")
    if previous is not None and previous.catalog is catalog:
        landing_map = previous.landings
    else:
        landing_map = landing_digests(catalog)
    return Snapshot(landing_map, home_digest(index), sitemap_digest(index, catalog), catalog,
                    version)


def _set_full_locked(reason: str) -> None:
    global _pending_full, _seq
    if _pending_full is None:
        _pending_full = reason
    _seq += 1


def _absorb_outside_changes_locked(catalog: object, index_version: int) -> None:
    """Memory replaced since the last snapshot by something other than the catalogue pass.

    Landings replaced there leave no digest to compare with, so the snapshot is dropped."""
    global _last, _pending_home, _pending_sitemap, _seq
    if _last is None:
        return
    if index_version != _last.index_version:
        _pending_home = _pending_sitemap = True
        _seq += 1
        _last = _last._replace(index_version=index_version)
    if catalog is not _last.catalog:
        _set_full_locked("landings replaced outside the catalogue pass")
        _last = None


def _current_identity() -> tuple[object, int]:
    from app import landings, public_search_index

    with landings._lock:
        catalog = landings._catalog
    with public_search_index._cv:
        version = public_search_index._index_version
    return catalog, version


def note_memory_before_swap() -> None:
    """The catalogue pass is about to swap: record changes made outside it since the last
    snapshot, so its own swap is not mistaken for one. Never raises."""
    try:
        catalog, version = _current_identity()
        with _lock:
            _absorb_outside_changes_locked(catalog, version)
    except Exception:
        logger.exception("[catalogue_targets] reading memory before the swap failed")
        with _lock:
            _set_full_locked("memory could not be read before a swap")


def observe_memory(*, after_pass_swap: bool) -> Optional[Snapshot]:
    """Digest memory now and add what changed since the last snapshot to the pending targets.

    ``after_pass_swap`` is True right after the catalogue pass swapped (note_memory_before_swap
    ran first); otherwise a replacement found here was made outside the pass. Never raises.
    """
    global _last, _pending_home, _pending_sitemap, _seq
    with _lock:
        previous = _last
    try:
        snap = take_snapshot(previous)
    except _NotBuilt as exc:
        with _lock:
            _set_full_locked(str(exc))
            _last = None
        return None
    except Exception:
        logger.exception("[catalogue_targets] digesting the catalogue failed; next hook is full")
        with _lock:
            _set_full_locked("catalogue digest failed")
            _last = None
        return None
    with _lock:
        if not after_pass_swap:
            _absorb_outside_changes_locked(snap.catalog, snap.index_version)
        if _last is None:
            _set_full_locked("no earlier catalogue to compare with")
        else:
            old, new = _last.landings, snap.landings
            changed = {p for p in old.keys() | new.keys() if old.get(p) != new.get(p)}
            if changed:
                # A landing already pending can change again while a hook is in flight;
                # bump the counter so that second change is not cleared by the 2xx.
                _pending_landings.update(changed)
                _seq += 1
                _landing_changed_at.update(dict.fromkeys(changed, _seq))
            if snap.home != _last.home:
                _pending_home = True
                _seq += 1
            if snap.sitemap != _last.sitemap:
                _pending_sitemap = True
                _seq += 1
        _last = snap
    return snap


def _payload_locked() -> dict[str, Any]:
    if _pending_full is not None:
        return {"schema": SCHEMA, "scope": SCOPE_FULL, "reason": _pending_full}
    if len(_pending_landings) > MAX_TARGETED_LANDINGS:
        return {
            "schema": SCHEMA,
            "scope": SCOPE_FULL,
            "reason": f"{len(_pending_landings)} landings changed",
        }
    return {
        "schema": SCHEMA,
        "scope": SCOPE_TARGETED,
        "landings": sorted(_pending_landings),
        "home": _pending_home,
        "sitemap": _pending_sitemap,
    }


def targets_for_hook() -> Targets:
    """What the hook about to be called should refresh (memory digested once more first)."""
    observe_memory(after_pass_swap=False)
    with _lock:
        payload = _payload_locked()
        return Targets(payload, _seq, frozenset(_pending_landings))


def acknowledge(sent: Targets) -> None:
    """The website answered 2xx to ``sent``: forget what it refreshed."""
    global _pending_home, _pending_sitemap, _pending_full, _seq
    with _lock:
        if _seq == sent.seq:
            _pending_landings.clear()
            _landing_changed_at.clear()
            _pending_home = _pending_sitemap = False
            _pending_full = None
        else:
            # Something changed while the hook was in flight. A sent landing that did not
            # change since is cleared; one that changed again, and the home, sitemap and
            # full flags, stay for the next hook.
            for path in sent.landings:
                if _landing_changed_at.get(path, 0) <= sent.seq:
                    _pending_landings.discard(path)
                    _landing_changed_at.pop(path, None)
        _seq += 1


def has_pending() -> bool:
    """Whether the next hook would refresh anything."""
    with _lock:
        return bool(_pending_landings) or _pending_home or _pending_sitemap or (
            _pending_full is not None
        )


def adopt_memory() -> None:
    """The startup pass found the website already has this catalogue (R-1): what memory holds
    now is what the website was told, so nothing is pending."""
    global _pending_home, _pending_sitemap, _pending_full, _seq
    if observe_memory(after_pass_swap=False) is None:
        return
    with _lock:
        _pending_landings.clear()
        _landing_changed_at.clear()
        _pending_home = _pending_sitemap = False
        _pending_full = None
        _seq += 1


def describe(payload: dict[str, Any]) -> str:
    """One short log phrase for a payload (no job data)."""
    if payload.get("scope") != SCOPE_TARGETED:
        return f"full refresh ({payload.get('reason') or 'unspecified'})"
    landings = payload.get("landings") or []
    return (
        f"{len(landings)} landing(s), home {'yes' if payload.get('home') else 'no'},"
        f" sitemaps {'yes' if payload.get('sitemap') else 'no'}"
    )


def full_payload(reason: str) -> dict[str, Any]:
    return {"schema": SCHEMA, "scope": SCOPE_FULL, "reason": reason}


def pending_for_tests() -> dict[str, Any]:
    with _lock:
        return {
            "landings": sorted(_pending_landings),
            "home": _pending_home,
            "sitemap": _pending_sitemap,
            "full": _pending_full,
        }


def reset_for_tests() -> None:
    global _last, _pending_home, _pending_sitemap, _pending_full, _seq
    with _lock:
        _last = None
        _pending_landings.clear()
        _landing_changed_at.clear()
        _pending_home = _pending_sitemap = False
        _pending_full = "no catalogue observed in this process yet"
        _seq += 1
