"""In-memory upsert. This is not a database writer."""
import uuid
from datetime import date, datetime, timedelta

from contracts.d7 import WORKING_END_DAYS
from contracts.identity import both_keys, write_key
from contracts.models import CrawlRun

VALIDATED_FIELDS = (
    "title",
    "apply_url",
    "description_snippet",
    "location_raw",
    "country",
    "country_iso",
    "city",
    "is_remote",
    "work_modality",
    "deadline",
    "description",
    "posted_on",
    "locations",
    "contract_type",
    "salary_range_text",
    "advert_language",
)

# Written and compared only when us_state_columns_ready (T2-04, held until apply).
US_STATE_FIELDS = (
    "us_state",
    "us_state_basis",
)


def compared_fields(*, include_us_state: bool) -> tuple[str, ...]:
    """Validated fields, plus the US state pair when those columns exist."""
    if include_us_state:
        return VALIDATED_FIELDS + US_STATE_FIELDS
    return VALIDATED_FIELDS

UNCHANGED_ON_MATCH = (
    "id",
    "canonical_hash",
    "source_id",
    "org_name",
    "organisation_id",
    "deleted_at",
    "deleted_by",
    "deletion_reason",
    "status",
    "created_at",
    "fetched_at",
    "first_seen_at",
)


def _field(row: dict, name: str):
    return row.get(name)


def calendar_day(value) -> str | None:
    """YYYY-MM-DD for a date, datetime, or that same calendar day as text."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        text = value.strip()
        if len(text) != 10:
            return None
        try:
            return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
        except ValueError:
            return None
    return None


def _equivalent(stored, incoming) -> bool:
    """Same value, including a Postgres date and its YYYY-MM-DD text."""
    if stored == incoming:
        return True
    stored_day = calendar_day(stored)
    incoming_day = calendar_day(incoming)
    return stored_day is not None and stored_day == incoming_day


def _present_changes(existing: dict, candidate: dict, fields: tuple[str, ...]) -> dict:
    """A missing key is not a change. An explicit None is."""
    changes = {}
    for name in fields:
        if name not in candidate:
            continue
        if not _equivalent(existing.get(name), candidate[name]):
            changes[name] = candidate[name]
    return changes


def upsert(
    catalog: list[dict],
    candidate: dict,
    crawl: CrawlRun,
    *,
    observed_at: datetime,
    heuristics: bool,
    reference: str | None = None,
    fields: tuple[str, ...] | None = None,
    hidden_by_rule: bool = False,
) -> str:
    """Match either existing key. A hit does not replace the stored key.

    fields defaults to VALIDATED_FIELDS. Persist passes the US state pair only
    when those columns exist, so a missing column is not a change and is not written.
    hidden_by_rule: the matched row is hidden only by the per-job confirmation rule, which is
    not administrative suppression (contract §8 Case C). It is decided as Case A or B and its
    moderation columns stay.
    """
    title = candidate.get("title") or ""
    apply_url = candidate.get("apply_url") or ""
    keys = set(both_keys(title, apply_url, reference))
    matches = [row for row in catalog if row.get("canonical_hash") in keys]
    match_ids = {row.get("id") for row in matches}

    if len(match_ids) > 1:
        crawl.identity_conflict += 1
        return "identity_conflict"

    names = VALIDATED_FIELDS if fields is None else fields
    if not matches:
        catalog.append(
            _new_row(
                candidate,
                observed_at,
                heuristics=heuristics,
                reference=reference,
                fields=names,
            )
        )
        crawl.created += 1
        return "created"

    existing = matches[0]
    protected = {name: existing.get(name) for name in UNCHANGED_ON_MATCH}
    if existing.get("deleted_at") is not None and not hidden_by_rule:
        existing["last_seen_at"] = observed_at
        _restore(existing, protected)
        crawl.seen_again += 1
        return "seen_again"

    changes = _present_changes(existing, candidate, names)
    if changes:
        existing.update(changes)
        existing["last_seen_at"] = observed_at
        existing["updated_at"] = observed_at
        _restore(existing, protected)
        crawl.updated += 1
        return "updated"

    existing["last_seen_at"] = observed_at
    _restore(existing, protected)
    crawl.unchanged += 1
    return "unchanged"


def _restore(existing: dict, protected: dict) -> None:
    for name, value in protected.items():
        existing[name] = value


def _new_row(
    candidate: dict,
    observed_at: datetime,
    *,
    heuristics: bool,
    reference: str | None,
    fields: tuple[str, ...] | None = None,
) -> dict:
    title = candidate.get("title") or ""
    apply_url = candidate.get("apply_url") or ""
    names = VALIDATED_FIELDS if fields is None else fields
    row = {name: _field(candidate, name) for name in names}
    row.update(
        {
            "id": candidate.get("id") or str(uuid.uuid4()),
            "canonical_hash": write_key(
                title, apply_url, reference, heuristics=heuristics
            ),
            "source_id": candidate.get("source_id"),
            "org_name": candidate.get("org_name"),
            "organisation_id": candidate.get("organisation_id"),
            "deleted_at": None,
            "deleted_by": None,
            "deletion_reason": None,
            "status": "active",
            "created_at": observed_at,
            "first_seen_at": observed_at,
            "fetched_at": observed_at,
            "last_seen_at": observed_at,
            "updated_at": observed_at,
        }
    )
    # D-7: no-deadline jobs get a working end; deadline jobs leave it null.
    if row.get("deadline") is None:
        day = observed_at.date() if isinstance(observed_at, datetime) else observed_at
        row["working_end_at"] = day + timedelta(days=WORKING_END_DAYS)
    else:
        row["working_end_at"] = None
    return row
