"""D-8 / T2-07: collapse same organisation + title + place for the 3,000-gate count.

Identity (``contracts.identity``) is unchanged. This helper sits beside it so the
beta gate can count one row per real posting (Addendum M / decision D-8).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Sequence

COUNT_DEDUPE_ALGORITHM_ID = "d8-org-title-place-v1"


class CountDedupeAlgorithmMismatch(ValueError):
    """Caller passed an algorithm id other than the pinned D-8 formula."""


def require_count_dedupe_algorithm(algorithm_id: str) -> None:
    """Refuse (fail closed) when the caller is not on the pinned count formula."""
    if algorithm_id != COUNT_DEDUPE_ALGORITHM_ID:
        raise CountDedupeAlgorithmMismatch(
            f"count dedupe algorithm mismatch: expected {COUNT_DEDUPE_ALGORITHM_ID!r}, "
            f"got {algorithm_id!r}"
        )


def place_key(location_raw: Any) -> str:
    """Normalise place for the de-dupe key: trim + casefold.

    Empty / blank location becomes ``\"\"`` and still participates in the key
    (two blank-place rows with the same org+title collapse).
    """
    if location_raw is None:
        return ""
    return str(location_raw).strip().casefold()


def org_key(organisation_id: Any, org_name: Any) -> str:
    """Prefer a non-null organisation id string; else trimmed org name.

    Trim matches Gate 8 organisations (strip; blank → empty string for the key).
    """
    if organisation_id is not None:
        oid = str(organisation_id).strip()
        if oid:
            return f"id:{oid}"
    if org_name is None:
        return "name:"
    name = str(org_name).strip()
    return f"name:{name}"


def title_key(title: Any) -> str:
    if title is None:
        return ""
    return str(title).strip().casefold()


def count_key(org: str, title: Any, place: str) -> tuple[str, str, str]:
    return (org, title_key(title), place)


def _row_get(row: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        if name in row:
            return row[name]
    return None


def _sort_key(row: Mapping[str, Any]) -> tuple:
    """Stable keep rule: earliest first_seen_at, then earliest last_seen_at, then id."""
    first = _row_get(row, "first_seen_at")
    last = _row_get(row, "last_seen_at")
    rid = _row_get(row, "id")
    first_ord: tuple = (1, "")
    if isinstance(first, datetime):
        first_ord = (0, first.isoformat())
    elif first is not None:
        first_ord = (0, str(first))
    last_ord: tuple = (1, "")
    if isinstance(last, datetime):
        last_ord = (0, last.isoformat())
    elif last is not None:
        last_ord = (0, str(last))
    id_ord = "" if rid is None else str(rid)
    return (first_ord, last_ord, id_ord)


def row_count_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return count_key(
        org_key(_row_get(row, "organisation_id"), _row_get(row, "org_name")),
        _row_get(row, "title"),
        place_key(_row_get(row, "location_raw", "location")),
    )


def dedupe_open_jobs(
    rows: Sequence[Mapping[str, Any]],
    *,
    algorithm_id: str = COUNT_DEDUPE_ALGORITHM_ID,
) -> list[Mapping[str, Any]]:
    """Keep one row per org+title+place (cross-source; ignores source_id).

    Among duplicates, keep the earliest by first_seen_at / last_seen_at / id.
    """
    require_count_dedupe_algorithm(algorithm_id)
    best: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows:
        key = row_count_key(row)
        prev = best.get(key)
        if prev is None or _sort_key(row) < _sort_key(prev):
            best[key] = row
    # Stable output order: sort by the keep sort key so fixtures are deterministic.
    return sorted(best.values(), key=_sort_key)


def deduped_count(
    rows: Sequence[Mapping[str, Any]],
    *,
    algorithm_id: str = COUNT_DEDUPE_ALGORITHM_ID,
) -> int:
    return len(dedupe_open_jobs(rows, algorithm_id=algorithm_id))


__all__ = [
    "COUNT_DEDUPE_ALGORITHM_ID",
    "CountDedupeAlgorithmMismatch",
    "require_count_dedupe_algorithm",
    "place_key",
    "org_key",
    "title_key",
    "count_key",
    "row_count_key",
    "dedupe_open_jobs",
    "deduped_count",
]
