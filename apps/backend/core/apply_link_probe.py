"""Paced Apply-link live probe.

Uses the shared outbound fetch policy and contracts.apply_url_probe labels.
The probe loop itself does not expire jobs. An optional ``write_health``
callback persists each probed label; the admin route supplies the named helper.
The CLI path leaves the callback unset and stays read-only.
"""
from __future__ import annotations

import asyncio
import time
from collections import Counter
from typing import Any, Awaitable, Callable, Mapping, Sequence
from urllib.parse import urlparse

import httpcore

from contracts.apply_url_probe import DEFINITIVE_LABELS, classify_probe
from contracts.open_job import open_jobs_sql
from contracts.outbound import FetchError, FetchResult, fetch_url

OPEN_JOBS_SQL = f"""
    SELECT
        j.id::text AS id,
        j.title,
        j.apply_url,
        COALESCE(s.org_name, j.org_name, '(unknown)') AS org_name
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    WHERE {open_jobs_sql("j")}
      AND j.apply_url IS NOT NULL
      AND j.apply_url <> ''
    ORDER BY org_name, j.title, j.id
"""

DEFAULT_LIMIT = 25
MAX_LIMIT = 30
DEFAULT_PER_HOST = 2
MAX_PER_HOST = 5
DEFAULT_DELAY_S = 1.0
MIN_DELAY_S = 0.75
MAX_DELAY_S = 5.0
TIME_BUDGET_S = 55.0
PROBE_TIMEOUT_S = 12.0
PROBE_TOTAL_TIMEOUT_S = 20.0
# Characters of the fetched page handed to classify_probe. The fetch itself uses the default
# MAX_RESPONSE_BYTES: fetch_url rejects a larger response instead of truncating it.
BODY_BYTES = 8000
DEFINITIVE_LIST_CAP = 40
# Expected fetch failures. Cancellation and unexpected errors still propagate.
_PROBE_FAILURES = (
    httpcore.TimeoutException,
    httpcore.NetworkError,
    httpcore.ProtocolError,
    TimeoutError,
    OSError,
    ValueError,
)

FetchFn = Callable[..., Awaitable[FetchResult]]

_busy = False
_busy_lock = asyncio.Lock()


class ProbeBusyError(RuntimeError):
    """Another Apply-link probe is already running in this process."""


async def try_begin_probe() -> None:
    global _busy
    async with _busy_lock:
        if _busy:
            raise ProbeBusyError("Apply-link probe already running")
        _busy = True


async def end_probe() -> None:
    global _busy
    async with _busy_lock:
        _busy = False


def reset_probe_busy_for_tests() -> None:
    """Test helper: clear the in-process busy flag."""
    global _busy
    _busy = False


def clamp_caps(
    *,
    limit: int | None = None,
    per_host: int | None = None,
    delay_s: float | None = None,
) -> tuple[int, int, float]:
    lim = DEFAULT_LIMIT if limit is None else int(limit)
    host = DEFAULT_PER_HOST if per_host is None else int(per_host)
    delay = DEFAULT_DELAY_S if delay_s is None else float(delay_s)
    lim = max(1, min(MAX_LIMIT, lim))
    host = max(1, min(MAX_PER_HOST, host))
    delay = max(MIN_DELAY_S, min(MAX_DELAY_S, delay))
    return lim, host, delay


async def _probe_one(url: str, fetch: FetchFn) -> tuple[str, int | None, str]:
    try:
        result = await fetch(
            url,
            method="GET",
            headers={"Accept": "text/html,*/*"},
            timeout=PROBE_TIMEOUT_S,
            total_timeout=PROBE_TOTAL_TIMEOUT_S,
        )
        body = result.text[:BODY_BYTES]
        label = classify_probe(int(result.status_code), result.url or url, body)
        return label, int(result.status_code), result.url or url
    except FetchError:
        return "inconclusive", None, url
    except _PROBE_FAILURES:
        return "inconclusive", None, url


async def run_apply_link_probe(
    rows: Sequence[Mapping[str, Any]],
    *,
    limit: int = DEFAULT_LIMIT,
    per_host: int = DEFAULT_PER_HOST,
    delay_s: float = DEFAULT_DELAY_S,
    fetch: FetchFn | None = None,
    time_budget_s: float = TIME_BUDGET_S,
    sleep: Callable[[float], Awaitable[None]] | None = None,
    write_health: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """Probe a paced sample of open-job Apply URLs.

    When ``write_health`` is set, each probed row with an id is persisted
    (ok / hard_404 / soft_404 / inconclusive). Host-cap skips are not probed
    and are not written. The callback must not expire jobs.
    """
    lim, host_cap, delay = clamp_caps(limit=limit, per_host=per_host, delay_s=delay_s)
    fetch_fn = fetch or fetch_url
    sleep_fn = sleep or asyncio.sleep
    counts: Counter[str] = Counter()
    host_seen: Counter[str] = Counter()
    definitive: list[dict[str, Any]] = []
    probed = 0
    wrote = 0
    stopped = "complete"
    started = time.monotonic()

    def _persist(row: Mapping[str, Any], label: str) -> None:
        nonlocal wrote
        job_id = row.get("id")
        if write_health is None or not job_id:
            return
        write_health(str(job_id), label)
        wrote += 1

    for row in rows:
        if probed >= lim:
            break
        if time.monotonic() - started >= time_budget_s:
            stopped = "time_budget"
            break
        url = (row.get("apply_url") or "").strip()
        try:
            host = (urlparse(url).hostname or "").lower()
        except ValueError:
            host = ""
        if not host:
            counts["inconclusive"] += 1
            probed += 1
            _persist(row, "inconclusive")
            continue
        if host_seen[host] >= host_cap:
            continue
        host_seen[host] += 1
        label, status, final = await _probe_one(url, fetch_fn)
        counts[label] += 1
        probed += 1
        _persist(row, label)
        if label in DEFINITIVE_LABELS and len(definitive) < DEFINITIVE_LIST_CAP:
            definitive.append(
                {
                    "id": row.get("id"),
                    "org_name": row.get("org_name"),
                    "title": row.get("title"),
                    "apply_url": url[:2048],
                    "label": label,
                    "status_code": status,
                    "final_url": (final or url)[:2048],
                }
            )
        if delay > 0 and probed < lim:
            await sleep_fn(delay)

    return {
        "open_jobs": len(rows),
        "probed": probed,
        "counts": {
            "ok": int(counts.get("ok", 0)),
            "hard_404": int(counts.get("hard_404", 0)),
            "soft_404": int(counts.get("soft_404", 0)),
            "inconclusive": int(counts.get("inconclusive", 0)),
        },
        "stopped": stopped,
        "definitive": definitive,
        "wrote": wrote,
        "caps": {"limit": lim, "per_host": host_cap, "delay_s": delay},
    }