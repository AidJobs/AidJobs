"""D-8 / T2-07: per-source open-job duplicate rate (org + title + place).

Addendum M measured duplicates *inside one source*. The daily crawl-health mail
lists sources at or above ``DUPLICATE_ALERT_THRESHOLD`` (3%). Does not pause
sources (T2-06 owns empty/drop/pause).
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Mapping, Optional, Sequence

from contracts.count_dedupe import (
    COUNT_DEDUPE_ALGORITHM_ID,
    count_key,
    org_key,
    place_key,
    require_count_dedupe_algorithm,
)
from contracts.identity import EXTRACTION_GLOBAL_HEURISTICS
from contracts.open_job import open_jobs_sql

DUPLICATE_ALERT_THRESHOLD = 0.03

# Soft pin (mail line only): identity heuristics are always on. Do not rewrite hashes.
EXPECTED_EXTRACTION_GLOBAL_HEURISTICS = True

OPEN_JOBS_FOR_DUPLICATE_RATE_SQL = f"""
SELECT
  j.id::text AS id,
  j.source_id::text AS source_id,
  COALESCE(s.org_name, '') AS source_org_name,
  j.organisation_id::text AS organisation_id,
  j.org_name,
  j.title,
  j.location_raw,
  j.apply_url
FROM jobs j
JOIN sources s ON s.id = j.source_id
WHERE {open_jobs_sql("j")}
  AND s.status IS DISTINCT FROM 'deleted'
ORDER BY j.source_id, j.id
"""


def _row_get(row: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        if name in row:
            return row[name]
    return None


def per_source_duplicate_stats(
    rows: Sequence[Mapping[str, Any]],
    *,
    algorithm_id: str = COUNT_DEDUPE_ALGORITHM_ID,
) -> List[Dict[str, Any]]:
    """Compute open_n, unique keys, extra_rows, and rate per source_id.

    Rate = extra_rows / open_n (0 when open_n is 0). Extra = open_n − unique
    (org, title, place) **within that source**.

    Beside the D-8 rate: distinct_url_extras sums, per duplicate group, its distinct
    non-empty apply URLs minus one; shared_apply_url_rows counts the source's open rows
    whose non-empty apply URL another open row of that source also uses.
    """
    require_count_dedupe_algorithm(algorithm_id)
    by_source: Dict[str, List[Mapping[str, Any]]] = {}
    labels: Dict[str, str] = {}
    for row in rows:
        sid = _row_get(row, "source_id")
        if sid is None:
            continue
        key = str(sid)
        by_source.setdefault(key, []).append(row)
        if key not in labels:
            label = (_row_get(row, "source_org_name") or _row_get(row, "org_name") or "").strip()
            labels[key] = label or key

    stats: List[Dict[str, Any]] = []
    for sid, group in sorted(by_source.items(), key=lambda item: labels[item[0]].casefold()):
        keys = set()
        group_sizes: Counter = Counter()
        group_urls: Dict[tuple, set] = {}
        url_uses: Counter = Counter()
        for row in group:
            key = count_key(
                org_key(_row_get(row, "organisation_id"), _row_get(row, "org_name")),
                _row_get(row, "title"),
                place_key(_row_get(row, "location_raw", "location")),
            )
            keys.add(key)
            group_sizes[key] += 1
            url = str(_row_get(row, "apply_url") or "").strip()
            if url:
                group_urls.setdefault(key, set()).add(url)
                url_uses[url] += 1
        open_n = len(group)
        unique_n = len(keys)
        extra = open_n - unique_n
        rate = 0.0 if open_n == 0 else extra / open_n
        distinct_url_extras = sum(
            min(len(urls) - 1, group_sizes[key] - 1) for key, urls in group_urls.items()
        )
        shared_apply_url_rows = sum(uses for uses in url_uses.values() if uses > 1)
        stats.append(
            {
                "source_id": sid,
                "label": labels[sid],
                "open_n": open_n,
                "unique_n": unique_n,
                "extra_rows": extra,
                "rate": rate,
                "distinct_url_extras": distinct_url_extras,
                "shared_apply_url_rows": shared_apply_url_rows,
            }
        )
    return stats


def format_duplicate_mail_lines(
    stats: Sequence[Mapping[str, Any]],
    *,
    threshold: float = DUPLICATE_ALERT_THRESHOLD,
    algorithm_id: str = COUNT_DEDUPE_ALGORITHM_ID,
) -> List[str]:
    """Always emit a duplicate-rate block; list sources at or above threshold."""
    require_count_dedupe_algorithm(algorithm_id)
    lines = [
        "Duplicate rate (org+title+place, open):",
    ]
    flagged = [
        s
        for s in stats
        if float(s.get("rate") or 0) >= threshold and int(s.get("open_n") or 0) > 0
    ]
    flagged.sort(key=lambda s: (-float(s.get("rate") or 0), str(s.get("label") or "")))
    if not flagged:
        lines.append("  (none above 3%)")
        return lines
    for s in flagged:
        rate = float(s.get("rate") or 0)
        pct = rate * 100.0
        lines.append(
            f"  - {s.get('label') or s.get('source_id')}: "
            f"{pct:.1f}% "
            f"(extra {int(s.get('extra_rows') or 0)} of {int(s.get('open_n') or 0)} open); "
            f"{int(s.get('distinct_url_extras') or 0)} extras with distinct apply URLs; "
            f"{int(s.get('shared_apply_url_rows') or 0)} open rows share an apply URL"
        )
    return lines


def load_open_jobs_for_duplicate_rate(cur) -> List[Dict[str, Any]]:
    """Read-only SELECT of open jobs needed for per-source duplicate metrics."""
    cur.execute(OPEN_JOBS_FOR_DUPLICATE_RATE_SQL)
    return [dict(row) for row in cur.fetchall()]


def heuristics_flag_mail_line(
    *,
    current: bool = EXTRACTION_GLOBAL_HEURISTICS,
    expected: bool = EXPECTED_EXTRACTION_GLOBAL_HEURISTICS,
) -> Optional[str]:
    """Soft pin: one mail line when identity's EXTRACTION_GLOBAL_HEURISTICS ≠ expected.

    Does not rewrite identity hashes.
    """
    if current is expected:
        return None
    return (
        f"Identity heuristics flag mismatch: EXTRACTION_GLOBAL_HEURISTICS="
        f"{current!r} (expected {expected!r}); hashes not rewritten."
    )


def load_duplicate_mail_lines(cur) -> List[str]:
    """Load metrics + format mail lines (including optional heuristics soft pin)."""
    rows = load_open_jobs_for_duplicate_rate(cur)
    stats = per_source_duplicate_stats(rows)
    lines = format_duplicate_mail_lines(stats)
    pin = heuristics_flag_mail_line()
    if pin:
        lines.append(pin)
    return lines


__all__ = [
    "DUPLICATE_ALERT_THRESHOLD",
    "EXPECTED_EXTRACTION_GLOBAL_HEURISTICS",
    "OPEN_JOBS_FOR_DUPLICATE_RATE_SQL",
    "per_source_duplicate_stats",
    "format_duplicate_mail_lines",
    "load_open_jobs_for_duplicate_rate",
    "heuristics_flag_mail_line",
    "load_duplicate_mail_lines",
]
