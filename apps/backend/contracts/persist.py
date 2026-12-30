"""Apply the contract upsert inside the caller's database transaction.

This module does not open a connection, commit, roll back, or take a lock.
The crawler that already owns the transaction calls it and keeps that boundary.
"""
import hashlib
import json
import logging
from datetime import date, datetime, timezone

from contracts import job_check_mode, job_check_restore
from contracts.advert_language import apply_advert_language, map_advert_language
from contracts.apply_url_heal import heal_apply_url
from contracts.apply_url_shape import has_error as apply_url_has_shape_error
from contracts.expiry import past_description_retention, return_on_sight, returns_on_sight
from contracts.identity import both_keys, write_key
from contracts.models import CrawlRun
from contracts.open_job import is_open
from contracts.organisations import organisation_id_columns_ready
from contracts.remote_modality import apply_remote_modality, classify_work_modality, plain_text
from contracts.upsert import calendar_day, compared_fields, upsert
from contracts.us_state import us_state_columns_ready
from contracts.validate import rejection_reason
from core.extraction_heuristics import normalize_url

logger = logging.getLogger(__name__)

# Read set for the match. Geocoding and quality are not loaded and are not
# part of the unchanged-versus-updated decision.
LOAD_COLUMNS = (
    "id",
    "canonical_hash",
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
    "source_id",
    "org_name",
    "deleted_at",
    "deleted_by",
    "deletion_reason",
    "status",
    "created_at",
    "fetched_at",
    "last_seen_at",
    "updated_at",
    "expired_at",
)

# Present only after w69_d7_first_seen.sql is applied (see d7.d7_columns_ready).
_D7_LOAD_COLUMNS = ("first_seen_at", "working_end_at")

# Present only after held t204_us_state.sql is applied (see us_state.us_state_columns_ready).
_US_STATE_LOAD_COLUMNS = ("us_state", "us_state_basis")

# Present only after Gate 8 (see organisations.organisation_id_columns_ready).
_ORG_ID_LOAD_COLUMNS = ("organisation_id",)

# Written on create and on a real field update only. Never on an unchanged crawl.
SUPPLEMENTARY_FIELDS = (
    "latitude",
    "longitude",
    "geocoding_source",
    "geocoded_at",
    "quality_score",
    "quality_grade",
    "quality_factors",
    "quality_issues",
    "needs_review",
    "quality_scored_at",
)

_JSON_FIELDS = frozenset({"quality_factors"})

# Derived at persist from the advert's text (title, location, description or snippet). Without
# a full description a matched job keeps its stored value; a published advert_language is not
# derived and is still compared (Q-3).
TEXT_DERIVED_FIELDS = ("work_modality", "advert_language")


def persist_candidate(
    cursor,
    candidate: dict,
    *,
    observed_at: datetime,
    heuristics: bool,
    reference: str | None = None,
    source_id: str | None = None,
    org_name: str | None = None,
    organisation_id: str | None = None,
    careers_url: str | None = None,
    recorded: list | None = None,
    seen: list | None = None,
    not_open: list | None = None,
    open_on: date | None = None,
    returned: list | None = None,
    update_only: bool = False,
    changed_fields: dict | None = None,
    batch: "SaveBatch | None" = None,
) -> str:
    """Validate, decide with the contract upsert, then write that decision.

    seen, when given, receives the id of a matched job of this candidate's source that was open
    before this write (active, not hidden, its deadline not before open_on): the crawl's evidence
    that it read the source's open jobs (contract §6). not_open receives the other matched jobs
    of the source. open_on is the run's first day as the database dates it, so the writer and
    the run's start count read "passed" on the same calendar; without it, the UTC day.
    A job reported in seen may still have to be left out by the caller: one this run created, or
    one that was in not_open earlier in the run (a row can change a job's deadline).
    A matched job that was expired returns on sight, after this write (contracts.expiry);
    returned receives its id.

    careers_url is the source board URL used to heal deterministic Apply-URL shape
    mistakes before identity (apply-link auto-heal plan).
    update_only: when True, a hash miss is not inserted (blank-desc enrich must not create).
    changed_fields, when given, counts the field names each update wrote (never their values).
    batch, when given, is the save's SaveBatch (C-3): a job it shows plainly unchanged is decided
    without a query and its last_seen_at waits for the batch's one sightings write; every other
    job is read and written one by one, as without it.

    While the per-job confirmation rule is on, a matched job of the same source hidden only by
    that rule is decided as unchanged or updated and keeps its marker (contract §8 Case C). Its
    id goes to not_open. recorded and returned leave it out: the run's finish reports it if it
    restores the job, and a job that stays hidden must not be announced as updated.
    """
    if candidate.get("admitted") is not True:
        return "rejected"
    if rejection_reason(candidate):
        return "rejected"

    payload = dict(candidate)
    payload.pop("admitted", None)
    if source_id is not None and "source_id" not in payload:
        payload["source_id"] = source_id
    if org_name is not None and "org_name" not in payload:
        payload["org_name"] = org_name
    if organisation_id is not None and "organisation_id" not in payload:
        payload["organisation_id"] = organisation_id
    published_language = map_advert_language(payload.get("advert_language"))
    listing_remote = payload.get("is_remote") is True
    full_description = bool(plain_text(payload.get("description")))
    # Package R: one modality detector for every save path (full JD + title + location).
    apply_remote_modality(payload)
    # Package B2: one advert-language detector for every save path (never null).
    apply_advert_language(payload)

    title = payload.get("title") or ""
    original_url = (payload.get("apply_url") or "").strip()
    healed = heal_apply_url(
        original_url, careers_url=careers_url, reference=reference
    )
    if healed.action == "reject":
        return "rejected"
    if healed.action == "healed":
        payload["apply_url"] = healed.url
        # Healed URL must still pass shape rules (no silent bad rewrite).
        if apply_url_has_shape_error(healed.url, careers_url=careers_url):
            return "rejected"
    apply_url = payload.get("apply_url") or ""
    healed_keys = list(both_keys(title, apply_url, reference))
    healed_keyset = set(healed_keys)
    keys = _read_keys(title, apply_url, original_url, healed, reference)
    state_ready = us_state_columns_ready(cursor)
    org_id_ready = organisation_id_columns_ready(cursor)
    load_cols = _load_columns(cursor)
    state_fields = compared_fields(include_us_state=state_ready)

    def decide(catalog: list, payload: dict):
        # Upsert matches only healed keys; alias a sole legacy-hash row so it updates.
        if healed.action == "healed" and original_url and original_url != apply_url:
            original_keyset = set(both_keys(title, original_url, reference))
            if not any(row.get("canonical_hash") in healed_keyset for row in catalog):
                legacy = [
                    row for row in catalog if row.get("canonical_hash") in original_keyset
                ]
                if len(legacy) == 1:
                    legacy[0]["canonical_hash"] = write_key(
                        title, apply_url, reference, heuristics=heuristics
                    )
        if not full_description:
            _keep_stored_derived(
                payload, catalog, healed_keyset, published_language, listing_remote
            )
        _keep_dropped_description(payload, catalog, healed_keyset, _open_on(open_on, observed_at))
        before = {row.get("id"): dict(row) for row in catalog}
        crawl = CrawlRun(source_id=str(payload.get("source_id") or ""))
        kept = {}
        if any(job_check_restore.saves_content(row, payload.get("source_id"))
               for row in catalog if row.get("canonical_hash") in healed_keyset):
            kept["hidden_by_rule"] = True
        decision = upsert(
            catalog,
            payload,
            crawl,
            observed_at=observed_at,
            heuristics=heuristics,
            reference=reference,
            fields=state_fields,
            **kept,
        )
        return decision, before

    if batch is not None:
        sighted = None
        try:
            stored = batch.rows_for(keys, load_cols)
            if stored is not None:
                decision, before = decide(stored, dict(payload))
                if decision == "unchanged":
                    row = _matched_row(stored, healed_keyset)
                    prior = before.get(row["id"]) or {}
                    if (
                        not (healed.action == "healed" and original_url != apply_url)
                        and prior.get("status") != "expired"
                        and prior.get("deleted_at") is None
                        and not _fills_organisation(org_id_ready, payload, prior)
                    ):
                        sighted = (row["id"], prior)
        except Exception as error:
            # Never a failed job: the per-job read below decides it as without the batch.
            batch.fell_back(error)
            sighted = None
        if sighted is not None:
            job_id, prior = sighted
            listed = _note_seen(seen, not_open, prior, payload.get("source_id"),
                                _open_on(open_on, observed_at))
            batch.see(job_id, observed_at, listed, title, apply_url)
            return "unchanged"
        batch.write_keys(keys)

    cursor.execute(
        f"SELECT {', '.join(load_cols)} FROM jobs WHERE canonical_hash = ANY(%s)",
        (keys,),
    )
    catalog = [_as_row(record, load_cols) for record in cursor.fetchall()]
    decision, before = decide(catalog, payload)

    if decision == "identity_conflict":
        return decision
    if decision == "created":
        if update_only:
            # upsert appended a provisional row; drop it and write nothing.
            catalog.pop()
            return "skipped_create"
        if org_id_ready and payload.get("organisation_id") is not None:
            catalog[-1]["organisation_id"] = payload.get("organisation_id")
        _insert(cursor, catalog[-1], payload, state_fields)
        _remember(recorded, decision, catalog[-1].get("id"))
        return decision

    row = _matched_row(catalog, healed_keyset)
    if batch is not None:
        # Every branch below writes this job's last_seen_at, later than a sighting the batch holds.
        batch.wrote(row["id"])

    prior_row = before.get(row["id"]) or {}
    hidden = decision != "seen_again" and prior_row.get("deleted_at") is not None
    if hidden:
        recorded = returned = None

    def write(assignments: dict, **options) -> bool:
        """False only when a hidden job lost its marker or its source since it was read."""
        if hidden:
            return _update(cursor, row["id"], assignments, hidden_of=prior_row["source_id"],
                           **options)
        _update(cursor, row["id"], assignments, **options)
        return True

    def lost_marker() -> str:
        cursor.execute(SIGHTING_SQL, (observed_at, row["id"]))
        _note_seen(seen, not_open, prior_row, payload.get("source_id"),
                   _open_on(open_on, observed_at))
        return "seen_again"

    if decision in ("unchanged", "seen_again"):
        # T2-13: still fill a NULL organisation_id on an otherwise unchanged match.
        resolved_org = payload.get("organisation_id")
        prior_org = before.get(row["id"], {}).get("organisation_id")
        if (
            org_id_ready
            and resolved_org is not None
            and str(resolved_org).strip()
            and prior_org is None
            and not (healed.action == "healed" and original_url != apply_url)
        ):
            if not write(
                {
                    "organisation_id": resolved_org,
                    "last_seen_at": observed_at,
                    "updated_at": observed_at,
                },
            ):
                return lost_marker()
            row["organisation_id"] = resolved_org
            _remember(recorded, "updated", row.get("id"))
            _count_changes(changed_fields, row.get("id"), ("organisation_id",))
            _note_seen(
                seen,
                not_open,
                before.get(row["id"]),
                payload.get("source_id"),
                _open_on(open_on, observed_at),
            )
            _return_if_expired(cursor, before.get(row["id"]), returned)
            return "updated"
        if healed.action == "healed" and original_url != apply_url:
            # Upsert keeps canonical_hash stable on match; heal must rewrite both.
            if not write(
                {
                    "apply_url": apply_url,
                    "canonical_hash": write_key(
                        title, apply_url, reference, heuristics=heuristics
                    ),
                    "last_seen_at": observed_at,
                    "updated_at": observed_at,
                },
                allow_hash=True,
            ):
                return lost_marker()
            _remember(recorded, "updated", row.get("id"))
            _count_changes(changed_fields, row.get("id"), ("apply_url",))
            _note_seen(
                seen,
                not_open,
                before.get(row["id"]),
                payload.get("source_id"),
                _open_on(open_on, observed_at),
            )
            _return_if_expired(cursor, before.get(row["id"]), returned)
            return "updated"
        if hidden:
            if not write({"last_seen_at": observed_at}):
                return lost_marker()
        else:
            cursor.execute(
                "UPDATE jobs SET last_seen_at = %s WHERE id = %s",
                (observed_at, row["id"]),
            )
        if decision == "seen_again":
            _remember(recorded, decision, row.get("id"))
        _note_seen(seen, not_open, before.get(row["id"]), payload.get("source_id"),
                   _open_on(open_on, observed_at))
        _return_if_expired(cursor, before.get(row["id"]), returned)
        return decision

    prior = before[row["id"]]
    if not hidden:
        _note_seen(seen, not_open, prior, payload.get("source_id"),
                   _open_on(open_on, observed_at))
    assignments = {
        name: row.get(name)
        for name in state_fields
        if row.get(name) != prior.get(name)
    }
    changed = list(assignments)
    # T2-13: fill a NULL organisation_id when the crawl resolved one (upsert keeps it frozen).
    resolved_org = payload.get("organisation_id")
    if (
        org_id_ready
        and resolved_org is not None
        and str(resolved_org).strip()
        and prior.get("organisation_id") is None
    ):
        assignments["organisation_id"] = resolved_org
        row["organisation_id"] = resolved_org
        changed.append("organisation_id")
    assignments["last_seen_at"] = observed_at
    assignments["updated_at"] = observed_at
    # D-7: keep working_end_at aligned when the stored deadline appears or clears.
    if "deadline" in assignments:
        from datetime import timedelta

        from contracts.d7 import WORKING_END_DAYS, d7_columns_ready

        if d7_columns_ready(cursor):
            if assignments["deadline"] is not None:
                assignments["working_end_at"] = None
            else:
                anchor = row.get("first_seen_at") or prior.get("first_seen_at") or prior.get(
                    "created_at"
                ) or observed_at
                if hasattr(anchor, "date"):
                    day = anchor.date()
                else:
                    day = anchor
                assignments["working_end_at"] = day + timedelta(days=WORKING_END_DAYS)
    allow_hash = False
    if healed.action == "healed" and original_url != apply_url:
        assignments["apply_url"] = apply_url
        assignments["canonical_hash"] = write_key(
            title, apply_url, reference, heuristics=heuristics
        )
        allow_hash = True
        if "apply_url" not in changed:
            changed.append("apply_url")
    for name in SUPPLEMENTARY_FIELDS:
        if name in payload and payload[name] is not None:
            assignments[name] = payload[name]
    if not write(assignments, allow_hash=allow_hash):
        return lost_marker()
    if hidden:
        _note_seen(seen, not_open, prior, payload.get("source_id"),
                   _open_on(open_on, observed_at))
    _remember(recorded, decision, row.get("id"))
    _count_changes(changed_fields, row.get("id"), changed)
    _return_if_expired(cursor, prior, returned)
    return decision


def _read_keys(title: str, apply_url: str, original_url: str, healed, reference) -> list:
    """The identity keys the match reads: the healed URL's, and the old URL's when healed."""
    keys = list(both_keys(title, apply_url, reference))
    if healed.action == "healed" and original_url and original_url != apply_url:
        for key in both_keys(title, original_url, reference):
            if key not in keys:
                keys.append(key)
    return keys


def _matched_row(catalog: list, keyset: set) -> dict:
    matched = [row for row in catalog if row.get("canonical_hash") in keyset]
    if not matched and catalog:
        matched = [catalog[0]]
    return matched[0]


def _fills_organisation(org_id_ready: bool, payload: dict, prior: dict) -> bool:
    """T2-13: the crawl resolved an organisation_id and the stored one is NULL."""
    resolved = payload.get("organisation_id")
    return bool(
        org_id_ready
        and resolved is not None
        and str(resolved).strip()
        and prior.get("organisation_id") is None
    )


def batch_keys(rows, *, careers_url: str | None = None) -> list:
    """Every identity key persist_candidate will read for these rows (title, apply_url and
    reference as the save step hands them over), for the save's one bulk read (C-3). A row whose
    keys cannot be worked out adds none; its job is then read on its own, as before."""
    keys: list = []
    for row in rows:
        try:
            title = str(row.get("title") or "").strip()
            original_url = str(row.get("apply_url") or "").strip()
            reference = row.get("reference")
            healed = heal_apply_url(original_url, careers_url=careers_url, reference=reference)
            if healed.action == "reject":
                continue
            apply_url = (healed.url if healed.action == "healed" else original_url) or ""
            keys.extend(_read_keys(title, apply_url, original_url, healed, reference))
        except Exception:
            continue
    return keys


class _TextDigest:
    """md5(description) from the bulk read: equal to a text whose UTF-8 MD5 it is (C-3).

    Compared only to decide "unchanged"; a job whose description differs is read again in full.
    """

    __slots__ = ("hexdigest",)

    def __init__(self, hexdigest):
        self.hexdigest = str(hexdigest)

    def __eq__(self, other):
        if isinstance(other, _TextDigest):
            return self.hexdigest == other.hexdigest
        if isinstance(other, str):
            # Not equal is always safe: the job is then read again in full.
            try:
                text = other.encode("utf-8")
                return hashlib.md5(text, usedforsecurity=False).hexdigest() == self.hexdigest
            except Exception:
                return False
        return NotImplemented

    __hash__ = None


# One statement for every unchanged job's sighting; each job keeps its own observed_at. Ids are
# sent sorted, so concurrent writers lock the rows in one order.
SIGHTINGS_SQL = (
    "UPDATE jobs AS j SET last_seen_at = s.seen_at"
    " FROM unnest(%s::uuid[], %s::timestamptz[]) AS s(id, seen_at)"
    " WHERE j.id = s.id RETURNING j.id"
)
SIGHTING_SQL = "UPDATE jobs SET last_seen_at = %s WHERE id = %s"


class SaveBatch:
    """One save's bulk read and its unchanged jobs' sightings (C-3).

    load() reads, in one query, every row the save's rows can match by identity key: exactly
    the rows the per-job reads would return, with md5(description) in place of the description.
    persist_candidate decides on them; a plainly unchanged job costs no query, and its
    last_seen_at waits for flush(): one UPDATE for all of them. A key this save already wrote
    (a created, updated, healed or returned job) is read from the database again.

    The caller runs flush() before anything else reads last_seen_at in the transaction, and
    rolls the log back to mark() when it rolls a job back to its savepoint.
    """

    def __init__(self, columns, keys, rows):
        self.columns = tuple(columns)
        self._covered = frozenset(keys)
        self._by_key = {row.get("canonical_hash"): row for row in rows}
        self._written = set()
        self._log = []
        self.fallbacks = 0

    @classmethod
    def load(cls, cursor, keys) -> "SaveBatch":
        columns = _load_columns(cursor)
        keys = sorted({key for key in keys if key})
        if not keys:
            return cls(columns, keys, [])
        select = ", ".join(
            "md5(description) AS description" if name == "description" else name
            for name in columns
        )
        cursor.execute(f"SELECT {select} FROM jobs WHERE canonical_hash = ANY(%s)", (keys,))
        rows = []
        for record in cursor.fetchall():
            row = _as_row(record, columns)
            if row.get("description") is not None:
                row["description"] = _TextDigest(row["description"])
            rows.append(row)
        return cls(columns, keys, rows)

    def rows_for(self, keys, columns):
        """Copies of the stored rows these keys match, or None when the batch cannot answer."""
        if tuple(columns) != self.columns:
            return None
        if any(key not in self._covered or key in self._written for key in keys):
            return None
        return [dict(self._by_key[key]) for key in dict.fromkeys(keys) if key in self._by_key]

    def write_keys(self, keys) -> None:
        """This job takes the per-job read and writes: read its keys from the database from now."""
        self._written.update(keys)

    def fell_back(self, error) -> None:
        """Deciding a job on the batch rows raised; it is read again one by one. Warns once per
        save, with the error's type only (its text can carry stored values)."""
        self.fallbacks += 1
        if self.fallbacks == 1:
            logger.warning(
                "A saved job was not decided from the save's one read (%s); it and any later"
                " such job are read again one by one",
                type(error).__name__,
            )

    def see(self, job_id, observed_at, listed, title, apply_url) -> None:
        self._log.append(("seen", str(job_id), observed_at, listed, title, apply_url))

    def wrote(self, job_id) -> None:
        self._log.append(("wrote", str(job_id)))

    def mark(self) -> int:
        return len(self._log)

    def rollback_to(self, mark: int) -> None:
        del self._log[mark:]

    def pending(self) -> dict:
        """Job id -> {seen_at, sightings: [(listed, title, apply_url)]} still to write."""
        pending: dict = {}
        for entry in self._log:
            if entry[0] == "wrote":
                pending.pop(entry[1], None)
                continue
            _, job_id, observed_at, listed, title, apply_url = entry
            item = pending.setdefault(job_id, {"seen_at": observed_at, "sightings": []})
            item["seen_at"] = observed_at
            item["sightings"].append((listed, title, apply_url))
        return pending

    def flush(self, cursor) -> dict:
        """Write every pending sighting in one UPDATE. Returns the pending sightings of jobs the
        UPDATE did not find (deleted outright after the bulk read), keyed by job id."""
        pending = self.pending()
        missing: dict = {}
        if pending:
            ids = sorted(pending)
            cursor.execute(SIGHTINGS_SQL, (ids, [pending[job_id]["seen_at"] for job_id in ids]))
            found = {str(_returned_id(record)) for record in cursor.fetchall()}
            missing = {job_id: pending[job_id] for job_id in ids if job_id not in found}
        self._log.clear()
        return missing

    def take(self) -> dict:
        """The pending sightings, removed from the batch (to write them one by one)."""
        pending = self.pending()
        self._log.clear()
        return {job_id: pending[job_id] for job_id in sorted(pending)}


def _returned_id(record):
    return record.get("id") if isinstance(record, dict) else record[0]


def _keep_stored_derived(
    payload: dict, catalog: list, keyset: set, published_language, listing_remote: bool
) -> None:
    """Without a description, a matched job keeps its stored text-derived fields.

    The detectors would otherwise re-derive them from the title and listing snippet alone and
    the compare would rewrite what the full advert gave on every listing-only crawl (Q-3). A
    stored NULL is still filled, once. A new job keeps the derived values: nothing is stored.
    work_modality is still re-derived when the listing's own place now reads as a different
    arrangement, or the listing itself marks the job remote: the public Remote filter reads
    work_modality. A reworded or reordered place, or a snippet saying remote, is not enough.
    """
    matched = [row for row in catalog if row.get("canonical_hash") in keyset]
    if len({row.get("id") for row in matched}) != 1:
        return
    stored = matched[0]
    for name in TEXT_DERIVED_FIELDS:
        if name == "advert_language" and published_language is not None:
            continue
        if name == "work_modality" and _listing_place_changed(payload, stored, listing_remote):
            continue
        value = stored.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        payload.pop(name, None)


def _keep_dropped_description(payload: dict, catalog: list, keyset: set, today: date) -> None:
    """An expired job whose description the 90-day drop cleared does not get it back from a
    sighting that leaves it expired; the daily pass would only clear it again. A sighting that
    reopens the job keeps its description."""
    if "description" not in payload:
        return
    matched = [row for row in catalog if row.get("canonical_hash") in keyset]
    if len({row.get("id") for row in matched}) != 1:
        return
    stored = matched[0]
    if stored.get("status") != "expired":
        return
    held = stored.get("description")
    if held is not None and not (isinstance(held, str) and not held.strip()):
        return
    prior = stored.get("deadline")
    if not past_description_retention("expired", prior, stored.get("expired_at"), today):
        return
    after = payload["deadline"] if "deadline" in payload else prior
    if after is not None and calendar_day(after) is None:
        return
    if returns_on_sight(after, prior, today):
        return
    payload.pop("description")


def _listing_place_changed(payload: dict, stored: dict, listing_remote: bool) -> bool:
    """The listing's place alone classifies differently from the stored place, or the listing
    marks the job remote and the stored row does not."""
    if listing_remote and stored.get("is_remote") is not True:
        return True
    location = payload["location_raw"] if "location_raw" in payload else stored.get("location_raw")
    places = payload["locations"] if "locations" in payload else stored.get("locations")
    return _place_modality(location, places) != _place_modality(
        stored.get("location_raw"), stored.get("locations")
    )


def _place_modality(location, places) -> str:
    """work_modality read from a location and its places only, as apply_remote_modality
    passes them to the classifier."""
    bits = [location]
    if isinstance(places, (list, tuple)):
        bits.extend(place for place in places if place)
    elif isinstance(places, str):
        bits.append(places)
    return classify_work_modality(None, None, location=location, places=bits)


def _count_changes(changed_fields, job_id, names) -> None:
    """Count the field names an update wrote; log them with the job id. Never the values."""
    names = [name for name in names if name]
    if not names:
        return
    logger.debug("Job %s updated: %s", job_id, ", ".join(names))
    if changed_fields is None:
        return
    for name in names:
        changed_fields[name] = changed_fields.get(name, 0) + 1


def _return_if_expired(cursor, prior, returned) -> None:
    """The return on sight, for a matched job that was expired before this write."""
    if not prior or prior.get("status") != "expired" or prior.get("id") is None:
        return
    if return_on_sight(cursor, prior["id"], prior.get("deadline")) and returned is not None:
        returned.append(str(prior["id"]))


_OBSERVABLE_COLUMNS = ("id", "apply_url", "status", "deadline", "deleted_at")


def observation_link(url) -> str:
    """The normalised apply link the observation path matches on (W-36)."""
    return normalize_url(str(url or "").strip())


def observable_jobs(cursor, source_id) -> dict:
    """The source's saved jobs that could be observed (not hidden; active or expired), by
    observation_link, read inside the save's transaction. observe_known applies the deadline.
    While the per-job confirmation rule is on, jobs hidden by that rule are included."""
    cursor.execute(
        f"SELECT {', '.join(_OBSERVABLE_COLUMNS)} FROM jobs"
        " WHERE source_id = %s AND deleted_at IS NULL AND status IN ('active', 'expired')",
        (str(source_id),),
    )
    by_link: dict = {}
    for record in cursor.fetchall():
        row = dict(record) if isinstance(record, dict) else dict(zip(_OBSERVABLE_COLUMNS, record))
        by_link.setdefault(observation_link(row.get("apply_url")), []).append(row)
    if job_check_mode.rule_switched_on():
        for row in job_check_restore.hidden_observable_jobs(cursor, source_id):
            by_link.setdefault(observation_link(row.get("apply_url")), []).append(row)
    return by_link


def observe_known(
    cursor,
    row: dict,
    by_link: dict,
    *,
    observed_at: datetime,
    source_id,
    open_on: date | None = None,
    seen: list | None = None,
    not_open: list | None = None,
    returned: list | None = None,
) -> str:
    """The observation path (crawler plan, C3 and C4 amendment; contract §6; W-36).

    A listing row admission rejected as too thin counts as a saved job seen when its normalised
    apply link matches exactly one job of the same source that is not hidden and is active or
    expired by absence; a job whose stored deadline has passed is expired by its deadline and is
    not matched. Only that job's last_seen_at is written: no other field, no identity, no
    hiding; a job expired by absence returns on sight (contract §6), and returned receives its
    id. Returns 'observed', 'ambiguous' (two or more such jobs: nothing is observed),
    'ineligible' (only hidden, passed or other jobs have the link) or 'unknown'.

    While the per-job confirmation rule is on and no such job matches, the one open job hidden
    only by that rule is observed instead and goes to not_open; the run's finish restores it.
    Two or more such hidden jobs stay 'ineligible', so they never decide whether a run counts.
    """
    day = _open_on(open_on, observed_at)
    matches = by_link.get(observation_link(row.get("apply_url")), [])
    if not matches:
        return "unknown"
    eligible = [
        job for job in matches
        if job.get("deleted_at") is None
        and job.get("status") in ("active", "expired")
        and not _deadline_before(job.get("deadline"), day)
    ]
    if not eligible and job_check_mode.rule_switched_on():
        eligible = [job for job in matches if job_check_restore.is_restorable(job, today=day)]
        if len(eligible) > 1:
            return "ineligible"
    if not eligible:
        return "ineligible"
    if len(eligible) > 1:
        return "ambiguous"
    job = eligible[0]
    cursor.execute("UPDATE jobs SET last_seen_at = %s WHERE id = %s", (observed_at, job["id"]))
    _note_seen(seen, not_open, {**job, "source_id": source_id}, source_id, day)
    _return_if_expired(cursor, job, returned)
    return "observed"


def _deadline_before(deadline, day: date) -> bool:
    stored = calendar_day(deadline)
    return stored is not None and stored < day.isoformat()


def created_ids(recorded) -> list:
    """The ids a save created, from the list persist_candidate records them in."""
    return [entry["job_id"] for entry in recorded or () if entry.get("outcome") == "created"]


def updated_ids(recorded) -> list:
    """The ids a save updated, from the list persist_candidate records them in."""
    return [entry["job_id"] for entry in recorded or () if entry.get("outcome") == "updated"]


def _open_on(open_on, observed_at: datetime) -> date:
    """The run's day when known; otherwise the UTC day of the observation (naive is UTC)."""
    if isinstance(open_on, date) and not isinstance(open_on, datetime):
        return open_on
    if observed_at.tzinfo is None:
        return observed_at.date()
    return observed_at.astimezone(timezone.utc).date()


def _note_seen(seen, not_open, prior, source_id, open_on: date) -> str | None:
    """Add the job to seen or to not_open; returns which ("seen", "not_open") or None."""
    if seen is None or not prior or prior.get("id") is None or source_id is None:
        return None
    # The identity keys ignore the source, so a row can match another source's job.
    if str(prior.get("source_id")) != str(source_id):
        return None
    # A stored deadline already passed makes the job expired under contract §6, so it is not
    # one of the open jobs the run's start counted.
    if is_open(prior, today=open_on):
        seen.append(str(prior["id"]))
        return "seen"
    if not_open is not None:
        not_open.append(str(prior["id"]))
        return "not_open"
    return None


def _remember(recorded, outcome: str, job_id) -> None:
    """Record the id this call wrote. Unchanged, rejected, and conflicts stay out."""
    if recorded is None or job_id is None:
        return
    if outcome not in ("created", "updated", "seen_again"):
        return
    recorded.append({"outcome": outcome, "job_id": str(job_id)})


def _load_columns(cursor) -> list[str]:
    from contracts.d7 import d7_columns_ready

    cols = list(LOAD_COLUMNS)
    if d7_columns_ready(cursor):
        cols.extend(_D7_LOAD_COLUMNS)
    if us_state_columns_ready(cursor):
        cols.extend(_US_STATE_LOAD_COLUMNS)
    if organisation_id_columns_ready(cursor):
        cols.extend(_ORG_ID_LOAD_COLUMNS)
    return cols


def _insert(cursor, row: dict, candidate: dict, fields: tuple[str, ...]) -> None:
    from contracts.d7 import d7_columns_ready

    columns = [
        "id",
        "canonical_hash",
        "source_id",
        "org_name",
        "status",
        "created_at",
        "fetched_at",
        "last_seen_at",
        "updated_at",
    ]
    if d7_columns_ready(cursor):
        columns.extend(_D7_LOAD_COLUMNS)
    if organisation_id_columns_ready(cursor):
        columns.append("organisation_id")
    values = [row.get(name) for name in columns]
    for name in fields:
        columns.append(name)
        values.append(row.get(name))
    for name in SUPPLEMENTARY_FIELDS:
        if name in candidate and candidate[name] is not None:
            columns.append(name)
            values.append(candidate[name])
    placeholders = ", ".join(["%s"] * len(columns))
    bound = [_bind(name, value) for name, value in zip(columns, values)]
    cursor.execute(
        f"INSERT INTO jobs ({', '.join(columns)}) VALUES ({placeholders})",
        bound,
    )


def _update(cursor, row_id, assignments: dict, *, allow_hash: bool = False,
            hidden_of=None) -> bool:
    # Identity hash is normally frozen on match; Apply-URL heal may rewrite it
    # together with apply_url (auto-heal plan) so the next crawl does not duplicate.
    forbidden = {"id", "deleted_at", "deleted_by", "deletion_reason", "status"}
    if not allow_hash:
        forbidden.add("canonical_hash")
    names = [name for name in assignments if name not in forbidden]
    set_parts = [f"{name} = %s" for name in names]
    values = [_bind(name, assignments[name]) for name in names]
    # T2-08: a changed Apply URL invalidates the last Layer B probe result.
    # Compare against the stored URL so a no-op heal rewrite keeps health.
    if "apply_url" in names:
        set_parts.append(
            "last_checked_at = CASE WHEN apply_url IS DISTINCT FROM %s"
            " THEN NULL ELSE last_checked_at END"
        )
        set_parts.append(
            "link_status = CASE WHEN apply_url IS DISTINCT FROM %s"
            " THEN NULL ELSE link_status END"
        )
        values.append(assignments["apply_url"])
        values.append(assignments["apply_url"])
        if job_check_restore.clears_confirmed_at(cursor):
            set_parts.append(job_check_restore.CLEAR_CONFIRMED_SQL)
            values.append(assignments["apply_url"])
    set_clause = ", ".join(set_parts)
    values.append(row_id)
    if hidden_of is not None:
        # Only while the job of source hidden_of still carries the per-job rule's marker.
        values.append(str(hidden_of))
        cursor.execute(f"UPDATE jobs SET {set_clause} WHERE id = %s"
                       + job_check_restore.STILL_HIDDEN_SQL, values)
        return cursor.fetchone() is not None
    cursor.execute(f"UPDATE jobs SET {set_clause} WHERE id = %s", values)
    return True


def _bind(name: str, value):
    if name in _JSON_FIELDS and value is not None and not isinstance(value, str):
        return json.dumps(value)
    return value


def _as_row(record, columns=None) -> dict:
    if isinstance(record, dict):
        return dict(record)
    cols = columns or LOAD_COLUMNS
    return dict(zip(cols, record))
