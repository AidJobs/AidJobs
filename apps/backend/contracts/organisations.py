"""Plan an organisation backfill. This module does not touch a database.

Identical trimmed source names become one organisation. Other spellings stay
separate. Stored source and job names are not rewritten.

T2-13 writers also live here: ``lookup_organisation_id`` and a column-ready
probe (same savepoint pattern as ``contracts.us_state``) so a schema without
Gate 8 ``organisation_id`` columns does not abort crawls or ownership CI.
"""
from __future__ import annotations

import re
import uuid

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://aidjobs.local/organisation")

_organisation_id_columns_ready: bool | None = None


def organisation_id_columns_ready(cursor) -> bool:
    """True when Gate 8 org id columns and the organisations table exist."""
    global _organisation_id_columns_ready
    if _organisation_id_columns_ready is not None:
        return _organisation_id_columns_ready
    try:
        cursor.execute("SAVEPOINT organisation_id_columns_ready_check")
        try:
            cursor.execute(
                """
                SELECT
                  (
                    SELECT COUNT(*) FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND (
                        (table_name = 'jobs' AND column_name = 'organisation_id')
                        OR (table_name = 'sources' AND column_name = 'organisation_id')
                      )
                  ) AS col_count,
                  EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = 'organisations'
                  ) AS has_orgs
                """
            )
            row = cursor.fetchone()
            if row is None:
                ready = False
            elif isinstance(row, dict):
                ready = int(row.get("col_count") or 0) == 2 and bool(row.get("has_orgs"))
            else:
                ready = int(row[0] or 0) == 2 and bool(row[1])
            cursor.execute("RELEASE SAVEPOINT organisation_id_columns_ready_check")
        except Exception:
            cursor.execute("ROLLBACK TO SAVEPOINT organisation_id_columns_ready_check")
            ready = False
    except Exception:
        ready = False
    _organisation_id_columns_ready = ready
    return ready


def reset_organisation_id_columns_ready_for_tests() -> None:
    global _organisation_id_columns_ready
    _organisation_id_columns_ready = None


def set_organisation_id_columns_ready_for_tests(ready: bool | None) -> None:
    """Pin the column-ready cache in unit tests (avoids SAVEPOINT noise on fakes)."""
    global _organisation_id_columns_ready
    _organisation_id_columns_ready = ready


def plan_backfill(sources, jobs) -> dict:
    """Return organisation rows and the ids to copy onto sources and jobs."""
    grouped: dict[str, dict] = {}
    unmapped_source_ids = []
    for source in sources:
        name = _trimmed(source.get("org_name"))
        if name is None:
            unmapped_source_ids.append(source.get("id"))
            continue
        group = grouped.setdefault(name, {"types": set(), "source_ids": []})
        org_type = _trimmed(source.get("org_type"))
        if org_type is not None:
            group["types"].add(org_type)
        group["source_ids"].append(source.get("id"))

    slug_counts: dict[str, int] = {}
    organisations = []
    organisation_id_by_name = {}
    for name in sorted(grouped):
        group = grouped[name]
        base = _slug_base(name)
        slug_counts[base] = slug_counts.get(base, 0) + 1
        suffix = slug_counts[base]
        slug = base if suffix == 1 else f"{base}-{suffix}"
        org_type = next(iter(group["types"])) if len(group["types"]) == 1 else None
        organisation_id = str(uuid.uuid5(_NAMESPACE, name))
        organisations.append(
            {
                "id": organisation_id,
                "name": name,
                "slug": slug,
                "type": org_type,
                "website_url": None,
                "status": "active",
                # EIN / IRS fields stay NULL until a separate match pipeline writes them.
                "ein": None,
                "irs_subsection": None,
                "ein_match_basis": None,
                "ein_matched_at": None,
                "excluded_reason": None,
            }
        )
        organisation_id_by_name[name] = organisation_id

    source_organisation_id = {
        source_id: None for source_id in unmapped_source_ids
    }
    for name, group in grouped.items():
        for source_id in group["source_ids"]:
            source_organisation_id[source_id] = organisation_id_by_name[name]

    sources_by_id = {source.get("id"): source for source in sources}
    job_organisation_id = {}
    mismatches = []
    unmapped_job_ids = []
    for job in jobs:
        source_id = job.get("source_id")
        organisation_id = None
        if source_id is not None:
            organisation_id = source_organisation_id.get(source_id)
        job_organisation_id[job.get("id")] = organisation_id
        if organisation_id is None:
            unmapped_job_ids.append(job.get("id"))
            continue
        source = sources_by_id.get(source_id)
        if source is not None and job.get("org_name") != source.get("org_name"):
            mismatches.append(job.get("id"))

    return {
        "organisations": organisations,
        "source_organisation_id": source_organisation_id,
        "job_organisation_id": job_organisation_id,
        "mismatches": mismatches,
        "counts": {
            "organisations": len(organisations),
            "mapped_sources": sum(
                1 for value in source_organisation_id.values() if value is not None
            ),
            "unmapped_sources": len(unmapped_source_ids),
            "mapped_jobs": sum(
                1 for value in job_organisation_id.values() if value is not None
            ),
            "unmapped_jobs": len(unmapped_job_ids),
            "name_mismatches": len(mismatches),
        },
    }


def _trimmed(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _slug_base(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "org"


def _as_scalar(row, key: str | int = 0):
    """First column from a tuple/list row, or named key from a mapping."""
    if row is None:
        return None
    if isinstance(row, dict):
        return row.get(key if isinstance(key, str) else "id")
    if isinstance(row, (list, tuple)):
        idx = key if isinstance(key, int) else 0
        return row[idx] if len(row) > idx else None
    return None


def _fetchall(cursor):
    """Return rows from fetchall, or [] when the cursor stub omits it."""
    fetchall = getattr(cursor, "fetchall", None)
    if not callable(fetchall):
        return []
    return list(fetchall() or [])


def lookup_organisation_id(cursor, *, source_id=None, org_name=None):
    """Resolve an existing organisation id. Never invents a row.

    Prefer ``sources.organisation_id`` when present; otherwise exact trimmed
    name match against ``organisations.name`` (Gate 8 backfill semantics).
    Ambiguous or missing names return None.

    When Gate 8 columns are absent, returns None without querying them
    (ownership CI / pre-Gate-8 schemas).

    Uses ``fetchall`` only (some test cursors omit ``fetchone``).
    """
    if not organisation_id_columns_ready(cursor):
        return None
    if source_id is not None:
        cursor.execute(
            "SELECT organisation_id FROM sources WHERE id = %s LIMIT 1",
            (source_id,),
        )
        rows = _fetchall(cursor)
        if rows:
            oid = _as_scalar(rows[0], "organisation_id")
            if oid is not None and str(oid).strip():
                return str(oid)

    name = _trimmed(org_name)
    if name is None:
        return None
    cursor.execute(
        "SELECT id FROM organisations WHERE name = %s LIMIT 2",
        (name,),
    )
    rows = _fetchall(cursor)
    if len(rows) != 1:
        return None
    oid = _as_scalar(rows[0], "id")
    if oid is None or not str(oid).strip():
        return None
    return str(oid)
