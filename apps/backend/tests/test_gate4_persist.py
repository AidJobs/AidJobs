"""Gate 4 persistence. A fake cursor, no database connection."""
import hashlib
import json
import logging
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from contracts.d7 import set_d7_columns_ready_for_tests
from contracts.identity import algorithm_a, algorithm_b, both_keys, write_key
from contracts.organisations import set_organisation_id_columns_ready_for_tests
from contracts.persist import LOAD_COLUMNS, persist_candidate

ROOT = Path(__file__).resolve().parents[1]
TITLE = "Programme Officer"
URL = "https://example.org/jobs/1?utm_source=newsletter"
REFERENCE = "REF-1"
WHEN = datetime(2026, 10, 5, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _d7_columns_off():
    set_d7_columns_ready_for_tests(False)
    set_organisation_id_columns_ready_for_tests(False)
    yield
    set_d7_columns_ready_for_tests(None)
    set_organisation_id_columns_ready_for_tests(None)


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []
        self._sql = ""

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        self._sql = sql

    def fetchall(self):
        if self._sql.lstrip().upper().startswith("SELECT"):
            return list(self.rows)
        return []

    def fetchone(self):
        return None


def _stored(**overrides):
    row = {name: None for name in LOAD_COLUMNS}
    row.update(
        {
            "id": "row-1",
            "canonical_hash": algorithm_a(TITLE, URL),
            "title": TITLE,
            "apply_url": URL,
            "description_snippet": "Keep me",
            "advert_language": "en",
            "work_modality": "unknown",
            "status": "active",
            "source_id": "src-1",
            "org_name": "Example",
        }
    )
    row.update(overrides)
    return row


def _writes(cursor):
    return [
        (sql, params)
        for sql, params in cursor.statements
        if not sql.lstrip().upper().startswith("SELECT")
    ]


def _sql(cursor) -> str:
    return "\n".join(sql for sql, _ in cursor.statements)


def _candidate(**overrides):
    payload = {"title": TITLE, "apply_url": URL, "admitted": True}
    payload.update(overrides)
    return payload


def test_stored_under_a_matches_when_current_flag_would_write_b():
    stored_hash = algorithm_a(TITLE, URL)
    assert stored_hash != algorithm_b(TITLE, URL, REFERENCE)
    cursor = FakeCursor([_stored(canonical_hash=stored_hash)])
    outcome = persist_candidate(
        cursor,
        _candidate(latitude=1.25, quality_score=0.9),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "unchanged"
    writes = _writes(cursor)
    assert len(writes) == 1
    sql, params = writes[0]
    assert sql == "UPDATE jobs SET last_seen_at = %s WHERE id = %s"
    assert "canonical_hash" not in sql
    assert "latitude" not in sql
    assert "quality" not in sql
    assert algorithm_b(TITLE, URL, REFERENCE) not in params
    assert stored_hash not in params
    assert "deleted_at = NULL" not in _sql(cursor)
    assert "jobs_side" not in _sql(cursor)


def test_stored_under_b_matches_when_current_flag_would_write_a():
    stored_hash = algorithm_b(TITLE, URL, REFERENCE)
    assert stored_hash != algorithm_a(TITLE, URL)
    cursor = FakeCursor([_stored(canonical_hash=stored_hash)])
    outcome = persist_candidate(
        cursor,
        _candidate(),
        observed_at=WHEN,
        heuristics=False,
        reference=REFERENCE,
    )
    assert outcome == "unchanged"
    sql, params = _writes(cursor)[0]
    assert "canonical_hash" not in sql
    assert write_key(TITLE, URL, REFERENCE, heuristics=False) not in params
    assert stored_hash not in params


def test_apply_url_change_does_not_replace_stored_hash():
    clean = "https://example.org/jobs/1"
    stored_hash = algorithm_b(TITLE, URL, REFERENCE)
    assert stored_hash == algorithm_b(TITLE, clean, REFERENCE)
    assert stored_hash != algorithm_a(TITLE, clean)
    cursor = FakeCursor([_stored(canonical_hash=stored_hash, apply_url=URL)])
    outcome = persist_candidate(
        cursor,
        _candidate(apply_url=clean),
        observed_at=WHEN,
        heuristics=False,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    sql, params = _writes(cursor)[0]
    assert "apply_url = %s" in sql
    assert "canonical_hash" not in sql
    assert stored_hash not in params
    assert algorithm_a(TITLE, clean) not in params
    assert "deleted_at" not in sql
    assert "last_checked_at = CASE WHEN apply_url IS DISTINCT FROM %s" in sql
    assert "link_status = CASE WHEN apply_url IS DISTINCT FROM %s" in sql
    assert params.count(clean) >= 2


def test_unstamped_candidate_is_rejected_before_sql():
    cursor = FakeCursor([])
    outcome = persist_candidate(
        cursor,
        {"title": TITLE, "apply_url": URL},
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "rejected"
    assert cursor.statements == []


def test_suppressed_row_is_not_reactivated():
    cursor = FakeCursor([_stored(deleted_at=WHEN, status="suppressed", city="Nairobi")])
    outcome = persist_candidate(
        cursor,
        _candidate(city="Mombasa", latitude=9.0),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "seen_again"
    sql, _params = _writes(cursor)[0]
    assert sql == "UPDATE jobs SET last_seen_at = %s WHERE id = %s"
    assert "status" not in sql
    assert "deleted_at" not in sql
    assert "NULL" not in sql
    assert "latitude" not in sql


def test_identity_conflict_writes_nothing():
    first = _stored(id="row-1", canonical_hash=algorithm_a(TITLE, URL))
    second = _stored(id="row-2", canonical_hash=algorithm_b(TITLE, URL, REFERENCE))
    cursor = FakeCursor([first, second])
    outcome = persist_candidate(
        cursor,
        _candidate(),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "identity_conflict"
    assert _writes(cursor) == []


def test_removed_html_prefilter_cases_are_rejected_without_sql():
    """The HTML emergency filter is gone. These cases reach persist and stop there."""
    source = (ROOT / "crawler_v2" / "simple_crawler.py").read_text(encoding="utf-8")
    assert "EMERGENCY_GUARD" not in source
    cases = (
        {"apply_url": "mailto:jobs@example.org"},
        {"apply_url": "https://example.org/jobs?page=2"},
        {"apply_url": "https://example.org/careers"},
        {"apply_url": "https://www.unicef.org/careers"},
        {"apply_url": "https://www.unicef.org"},
        {"apply_url": "https://twitter.com/unicef"},
        {"apply_url": "https://www.linkedin.com/company/unicef/life"},
        {"apply_url": "https://www.youtube.com/c/UNICEFCareers"},
        {"apply_url": "https://www.facebook.com/UNICEFCareers"},
        {"apply_url": "https://www.pageuppeople.com/powered-by-pageup"},
        {"quality_score": 0.24},
    )
    for overrides in cases:
        cursor = FakeCursor([])
        outcome = persist_candidate(
            cursor,
            _candidate(**overrides),
            observed_at=WHEN,
            heuristics=True,
            reference=REFERENCE,
        )
        assert outcome == "rejected"
        assert cursor.statements == []


def test_placeholder_is_rejected_without_insert():
    cursor = FakeCursor([])
    outcome = persist_candidate(
        cursor,
        _candidate(apply_url="https://placeholder.missing-url/abc"),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "rejected"
    assert cursor.statements == []


def test_create_omits_deleted_at_and_writes_supplementary_once():
    cursor = FakeCursor([])
    outcome = persist_candidate(
        cursor,
        _candidate(latitude=1.5, quality_score=0.8),
        observed_at=WHEN,
        heuristics=False,
        reference=REFERENCE,
    )
    assert outcome == "created"
    sql, params = _writes(cursor)[0]
    assert sql.startswith("INSERT INTO jobs ")
    assert "deleted_at" not in sql
    assert "organisation_id" not in sql  # Gate 8 columns off by default
    assert "jobs_side" not in sql
    assert "latitude" in sql
    assert algorithm_a(TITLE, URL) in params
    assert algorithm_b(TITLE, URL, REFERENCE) not in params


def test_create_writes_organisation_id_when_provided():
    set_organisation_id_columns_ready_for_tests(True)
    cursor = FakeCursor([])
    outcome = persist_candidate(
        cursor,
        _candidate(),
        observed_at=WHEN,
        heuristics=False,
        reference=REFERENCE,
        organisation_id="org-1",
    )
    assert outcome == "created"
    sql, params = _writes(cursor)[0]
    assert "organisation_id" in sql
    assert "org-1" in params


def test_update_fills_null_organisation_id():
    set_organisation_id_columns_ready_for_tests(True)
    cursor = FakeCursor([_stored(organisation_id=None, city="Nairobi")])
    outcome = persist_candidate(
        cursor,
        _candidate(city="Mombasa"),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
        organisation_id="org-1",
    )
    assert outcome == "updated"
    sql, params = _writes(cursor)[0]
    assert "organisation_id = %s" in sql
    assert "org-1" in params


def test_real_update_stores_supplementary_and_not_the_hash():
    cursor = FakeCursor([_stored(city="Nairobi")])
    outcome = persist_candidate(
        cursor,
        _candidate(city="Mombasa", latitude=-1.2),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    sql, params = _writes(cursor)[0]
    assert "city = %s" in sql
    assert "latitude = %s" in sql
    assert "canonical_hash" not in sql
    assert "Mombasa" in params
    assert -1.2 in params


def test_missing_validated_key_is_not_a_change():
    cursor = FakeCursor([_stored(description_snippet="Keep me")])
    outcome = persist_candidate(
        cursor,
        _candidate(),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "unchanged"
    assert "description_snippet" not in _writes(cursor)[0][0]


def test_explicit_none_is_a_change():
    cursor = FakeCursor([_stored(description_snippet="Keep me")])
    outcome = persist_candidate(
        cursor,
        _candidate(description_snippet=None),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    sql, params = _writes(cursor)[0]
    assert "description_snippet = %s" in sql
    assert None in params
    assert "canonical_hash" not in sql


def test_postgres_date_matches_the_same_calendar_text():
    cursor = FakeCursor([_stored(deadline=date(2026, 6, 1))])
    outcome = persist_candidate(
        cursor,
        _candidate(deadline="2026-06-01", latitude=4.0, quality_grade="A"),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "unchanged"
    sql, _params = _writes(cursor)[0]
    assert "deadline" not in sql
    assert "latitude" not in sql
    assert "quality_grade" not in sql


def test_tuple_row_matches_without_rewriting_hash():
    stored = _stored()
    cursor = FakeCursor([tuple(stored[name] for name in LOAD_COLUMNS)])
    outcome = persist_candidate(
        cursor,
        _candidate(),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "unchanged"
    assert "canonical_hash" not in _writes(cursor)[0][0]


def _bound(sql: str, params) -> dict:
    if sql.startswith("INSERT"):
        columns = sql.split("(", 1)[1].split(")", 1)[0].split(", ")
        return dict(zip(columns, params))
    set_clause = sql.split(" SET ", 1)[1].split(" WHERE ", 1)[0]
    names = [part.split(" = ", 1)[0] for part in set_clause.split(", ")]
    return dict(zip(names, params))


def test_quality_issues_stay_a_list_on_insert_and_update():
    """TEXT[] must not be JSON-encoded. JSONB factors stay serialized."""
    factors = {"description": 0.0, "org_name": 0.0, "country": 0.0}
    created = FakeCursor([])
    assert persist_candidate(
        created,
        _candidate(quality_factors=factors, quality_issues=[], needs_review=True),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    ) == "created"
    inserted = _bound(*_writes(created)[0])
    assert inserted["quality_issues"] == []
    assert isinstance(inserted["quality_issues"], list)
    assert inserted["quality_factors"] == json.dumps(factors)

    issues = ["Location present but country missing"]
    updated = FakeCursor([_stored(city="Nairobi")])
    assert persist_candidate(
        updated,
        _candidate(city="Mombasa", quality_issues=issues),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    ) == "updated"
    changed = _bound(*_writes(updated)[0])
    assert changed["quality_issues"] == issues
    assert isinstance(changed["quality_issues"], list)


# --- Q-3: a crawl that did not read the full description keeps the text-derived fields ------

FULL_ADVERT = (
    "<p>Chargé de suivi et évaluation pour le Tchad.</p>"
    "<p>Hybrid role: two days a week in the office.</p>"
    "<p>Duty Station: Addis Ababa, Ethiopia</p>"
)
FROM_FULL_ADVERT = {
    "description": FULL_ADVERT,
    "work_modality": "hybrid",
    "advert_language": "fr",
    "country": "Ethiopia",
    "country_iso": "ET",
    "description_snippet": "Location: Bosnia & Herzegovina",
}


def _save_through_crawler(monkeypatch, cursor, jobs):
    """The real save step and writer over a fake cursor; returns the save's counts."""
    from crawler_v2 import simple_crawler

    class Context:
        def __enter__(self):
            return cursor

        def __exit__(self, *exc):
            return False

    class Connection:
        def cursor(self):
            return Context()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    crawler = simple_crawler.SimpleCrawler("postgresql://example")
    crawler._get_db_conn = Connection
    crawler.extraction_logger = None
    monkeypatch.setattr(simple_crawler, "confirm_running", lambda *args, **kwargs: None)
    monkeypatch.setattr(simple_crawler, "commit_and_schedule", lambda *args, **kwargs: None)
    return crawler.save_jobs(jobs, "src-1", "Example", run_token="run-1")


def _listing_only_job(**overrides):
    """A saved job's listing row the crawl did not open the page for (choose_pages marks it)."""
    job = {
        "title": TITLE,
        "apply_url": URL,
        "description_snippet": FROM_FULL_ADVERT["description_snippet"],
        "page_not_read": True,
        "admitted": True,
    }
    job.update(overrides)
    return job


def test_listing_only_crawl_of_a_saved_job_is_not_an_update(monkeypatch, caplog):
    import logging

    from crawler_v2.simple_crawler import enrich_jobs

    cursor = FakeCursor([_stored(**FROM_FULL_ADVERT)])
    job = _listing_only_job()
    enrich_jobs([job])
    with caplog.at_level(logging.INFO, logger="crawler_v2.simple_crawler"):
        counts = _save_through_crawler(monkeypatch, cursor, [job])
    assert counts["updated"] == 0
    from contracts.persist import SIGHTINGS_SQL

    updates = [sql for sql, _ in _writes(cursor) if sql.startswith("UPDATE jobs")]
    assert updates == [SIGHTINGS_SQL], (
        "stored work_modality, advert_language and country are kept, not rewritten or nulled;"
        " the save writes only the sighting (C-3: in its one sightings UPDATE)"
    )
    assert "changed fields: none" in caplog.text


def test_an_api_row_whose_saved_detail_was_skipped_is_only_a_sighting(monkeypatch):
    # C-4: an Oracle / Cornerstone listing row for a saved job whose detail was not downloaded.
    # The listing title differs from the detail title the job was saved under and the listing
    # carries only an excerpt; keep_saved_row puts the stored title back and drops the excerpt.
    from contracts.persist import SIGHTINGS_SQL
    from crawler_v2.job_pages import keep_saved_row, saved_job
    from crawler_v2.simple_crawler import enrich_jobs

    def listing_row():
        return {"title": "Officer", "apply_url": URL, "reference": REFERENCE,
                "record_class": "api", "description": "Short advert", "admitted": True}

    known = saved_job("row-1", None, hidden=False, title=TITLE, description_chars=len(FULL_ADVERT))
    job = listing_row()
    keep_saved_row(job, known)
    enrich_jobs([job])
    cursor = FakeCursor([_stored(**FROM_FULL_ADVERT)])
    counts = _save_through_crawler(monkeypatch, cursor, [job])
    assert (counts["inserted"], counts["updated"], counts["failed"]) == (0, 0, 0)
    writes = _writes(cursor)
    assert not any(sql.lstrip().upper().startswith("INSERT INTO JOBS") for sql, _ in writes)
    assert [sql for sql, _ in writes if sql.startswith("UPDATE jobs")] == [SIGHTINGS_SQL], (
        "same identity keys, the stored description and derived fields kept: only the sighting"
    )
    assert "Short advert" not in repr([params for _sql, params in writes])

    # Without the safeguards the listing title is a different identity: a new row.
    cursor = FakeCursor([])
    counts = _save_through_crawler(monkeypatch, cursor, [listing_row()])
    assert counts["inserted"] == 1


def test_listing_only_text_never_replaces_the_stored_text_derived_fields():
    cursor = FakeCursor([_stored(**FROM_FULL_ADVERT)])
    outcome = persist_candidate(
        cursor,
        _candidate(description_snippet=FROM_FULL_ADVERT["description_snippet"]),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "unchanged"
    [(sql, _params)] = _writes(cursor)
    assert sql == "UPDATE jobs SET last_seen_at = %s WHERE id = %s"


def test_a_real_change_on_a_listing_only_crawl_is_one_update_of_that_field_only():
    changed = {}
    cursor = FakeCursor([_stored(**FROM_FULL_ADVERT)])
    outcome = persist_candidate(
        cursor,
        _candidate(title=TITLE.lower(), deadline="2026-12-31"),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
        changed_fields=changed,
    )
    assert outcome == "updated"
    [(sql, params)] = _writes(cursor)
    assert "title = %s" in sql and "deadline = %s" in sql
    for name in ("work_modality", "advert_language", "country", "description"):
        assert f"{name} =" not in sql, name
    assert TITLE.lower() in params
    assert changed == {"title": 1, "deadline": 1}


def test_a_real_title_change_through_the_save_step_is_exactly_one_update(monkeypatch, caplog):
    import logging

    from crawler_v2.simple_crawler import enrich_jobs

    cursor = FakeCursor([_stored(**FROM_FULL_ADVERT)])
    job = _listing_only_job(title=TITLE.upper())
    enrich_jobs([job])
    with caplog.at_level(logging.INFO, logger="crawler_v2.simple_crawler"):
        counts = _save_through_crawler(monkeypatch, cursor, [job])
    assert counts["updated"] == 1
    [update] = [sql for sql, _ in _writes(cursor) if sql.startswith("UPDATE jobs")]
    assert "title = %s" in update
    for name in ("work_modality", "advert_language", "country"):
        assert f"{name} =" not in update, name
    assert "changed fields: title=1" in caplog.text


def test_a_full_description_still_recomputes_the_text_derived_fields():
    changed = {}
    stale = dict(FROM_FULL_ADVERT, work_modality="unknown", advert_language="en")
    cursor = FakeCursor([_stored(**stale)])
    outcome = persist_candidate(
        cursor,
        _candidate(description=FULL_ADVERT,
                   description_snippet=FROM_FULL_ADVERT["description_snippet"]),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
        changed_fields=changed,
    )
    assert outcome == "updated"
    changes = _bound(*_writes(cursor)[0])
    assert changes["work_modality"] == "hybrid"
    assert changes["advert_language"] == "fr"
    assert changed == {"is_remote": 1, "work_modality": 1, "advert_language": 1}


def test_a_listing_only_crawl_fills_a_null_text_derived_field_once():
    cursor = FakeCursor([_stored(**dict(FROM_FULL_ADVERT, work_modality=None))])
    outcome = persist_candidate(
        cursor,
        _candidate(description_snippet=FROM_FULL_ADVERT["description_snippet"]),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    changes = _bound(*_writes(cursor)[0])
    assert changes["work_modality"] == "unknown"
    assert "advert_language" not in changes


def test_a_published_advert_language_is_still_compared_without_a_description():
    cursor = FakeCursor([_stored(**FROM_FULL_ADVERT)])
    outcome = persist_candidate(
        cursor,
        _candidate(advert_language="es-ES",
                   description_snippet=FROM_FULL_ADVERT["description_snippet"]),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    changes = _bound(*_writes(cursor)[0])
    assert changes["advert_language"] == "es"
    assert "work_modality" not in changes


def test_a_listing_location_turning_remote_re_derives_work_modality_without_a_description():
    changed = {}
    stored = _stored(location_raw="Nairobi, Kenya", work_modality="onsite", is_remote=False,
                     advert_language="fr")
    cursor = FakeCursor([stored])
    outcome = persist_candidate(
        cursor,
        _candidate(location_raw="Remote"),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
        changed_fields=changed,
    )
    assert outcome == "updated"
    [(sql, params)] = _writes(cursor)
    changes = _bound(sql, params)
    assert changes["work_modality"] == "remote"
    assert changes["is_remote"] is True
    assert "advert_language" not in changes
    assert changed == {"location_raw": 1, "is_remote": 1, "work_modality": 1}


def test_listing_locations_changing_re_derives_work_modality_without_a_description():
    stored = _stored(locations=["Nairobi, Kenya"], work_modality="onsite")
    cursor = FakeCursor([stored])
    outcome = persist_candidate(
        cursor,
        _candidate(locations=["Remote, United States"]),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    assert _bound(*_writes(cursor)[0])["work_modality"] == "remote"


def test_a_location_format_change_without_a_description_keeps_work_modality():
    """Detail reader and listing write the same place differently after a rotation read."""
    changed = {}
    cursor = FakeCursor([_stored(location_raw="COLOMBIA", work_modality="hybrid")])
    outcome = persist_candidate(
        cursor,
        _candidate(location_raw="Bogota, Colombia"),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
        changed_fields=changed,
    )
    assert outcome == "updated"
    assert "work_modality" not in _bound(*_writes(cursor)[0])
    assert changed == {"location_raw": 1}


def test_reordered_locations_without_a_description_keep_work_modality():
    cursor = FakeCursor([_stored(locations=["Nairobi, Kenya", "Geneva"],
                                 work_modality="hybrid")])
    outcome = persist_candidate(
        cursor,
        _candidate(locations=["Geneva", "Nairobi, Kenya"]),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    assert "work_modality" not in _bound(*_writes(cursor)[0])


def test_a_snippet_saying_remote_without_a_description_keeps_work_modality():
    """is_remote set from snippet text is not the listing's own remote marker."""
    cursor = FakeCursor([_stored(is_remote=None, work_modality="hybrid",
                                 description_snippet="This is a remote role.")])
    outcome = persist_candidate(
        cursor,
        _candidate(description_snippet="This is a remote role."),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    changes = _bound(*_writes(cursor)[0])
    assert changes["is_remote"] is True
    assert "work_modality" not in changes


def test_a_listing_remote_marker_without_a_description_re_derives_work_modality():
    cursor = FakeCursor([_stored(is_remote=False, work_modality="onsite")])
    outcome = persist_candidate(
        cursor,
        _candidate(is_remote=True),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "updated"
    changes = _bound(*_writes(cursor)[0])
    assert changes["is_remote"] is True
    assert "work_modality" in changes


def test_an_unchanged_listing_location_without_a_description_keeps_work_modality():
    stored = _stored(location_raw="Nairobi, Kenya", locations=["Nairobi, Kenya"],
                     work_modality="hybrid", advert_language="fr")
    cursor = FakeCursor([stored])
    outcome = persist_candidate(
        cursor,
        _candidate(location_raw="Nairobi, Kenya", locations=["Nairobi, Kenya"]),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "unchanged"
    [(sql, _params)] = _writes(cursor)
    assert sql == "UPDATE jobs SET last_seen_at = %s WHERE id = %s"


def test_a_new_job_without_a_description_still_gets_its_derived_fields():
    cursor = FakeCursor([])
    outcome = persist_candidate(
        cursor,
        _candidate(title="Programme Officer (Remote)"),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
    )
    assert outcome == "created"
    inserted = _bound(*_writes(cursor)[0])
    assert inserted["work_modality"] == "remote"
    assert inserted["advert_language"] == "en"


def test_the_field_change_count_names_fields_never_values(caplog):
    import logging

    changed = {"city": 2}
    cursor = FakeCursor([_stored(city="Nairobi")])
    with caplog.at_level(logging.DEBUG, logger="contracts.persist"):
        persist_candidate(
            cursor,
            _candidate(city="Mombasa"),
            observed_at=WHEN,
            heuristics=True,
            reference=REFERENCE,
            changed_fields=changed,
        )
    assert changed == {"city": 3}
    [record] = [r for r in caplog.records if r.name == "contracts.persist"]
    assert record.levelno == logging.DEBUG
    assert record.getMessage() == "Job row-1 updated: city"
    for value in ("Mombasa", "Nairobi", TITLE, URL):
        assert value not in caplog.text, value
    unchanged = {}
    persist_candidate(
        FakeCursor([_stored(city="Nairobi")]),
        _candidate(city="Nairobi"),
        observed_at=WHEN,
        heuristics=True,
        reference=REFERENCE,
        changed_fields=unchanged,
    )
    assert unchanged == {}


# --- C-3: one bulk read and one sightings write per save -------------------------------------


class KeyedCursor(FakeCursor):
    """Answers the identity reads by key (md5 of the description for the save's bulk read) and
    raises once on each statement a fail predicate picks. Ids in gone were hard-deleted after the
    bulk read: the sightings write does not return them and the per-row write updates 0 rows."""

    def __init__(self, rows, fail=(), gone=()):
        super().__init__(rows)
        self.fail = list(fail)
        self.gone = set(gone)
        self._result = []
        self.rowcount = -1

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        self._sql = sql
        self._result = []
        self.rowcount = -1
        for check in list(self.fail):
            if check(sql, params):
                self.fail.remove(check)
                raise RuntimeError("test failure")
        if sql.startswith("UPDATE jobs AS j") and "RETURNING j.id" in sql:
            self._result = [(job_id,) for job_id in params[0] if job_id not in self.gone]
            return
        if sql == "UPDATE jobs SET last_seen_at = %s WHERE id = %s":
            self.rowcount = 0 if params[1] in self.gone else 1
            return
        if sql.lstrip().upper().startswith("SELECT") and "canonical_hash = ANY" in sql:
            keys = set(params[0])
            for row in self.rows:
                if row.get("canonical_hash") not in keys:
                    continue
                row = dict(row)
                if "md5(description)" in sql and row.get("description") is not None:
                    row["description"] = hashlib.md5(row["description"].encode()).hexdigest()
                self._result.append(row)

    def fetchall(self):
        return list(self._result)


def _job_n(n, **overrides):
    """A saved job's listing row as the save step receives it."""
    job = {"title": f"{TITLE} {n}", "apply_url": f"https://example.org/jobs/{n}", "admitted": True}
    job.update(overrides)
    return job


def _stored_n(n, **overrides):
    title, url = f"{TITLE} {n}", f"https://example.org/jobs/{n}"
    return _stored(id=f"row-{n}", title=title, apply_url=url,
                   canonical_hash=algorithm_a(title, url), description_snippet=None,
                   **overrides)


def _bulk_reads(cursor):
    return [(sql, p) for sql, p in cursor.statements
            if sql.lstrip().startswith("SELECT") and "md5(description)" in sql]


def _job_reads(cursor):
    return [(sql, p) for sql, p in cursor.statements
            if sql.lstrip().startswith("SELECT") and "canonical_hash = ANY" in sql
            and "md5(description)" not in sql]


def _job_updates(cursor):
    return [(sql, p) for sql, p in cursor.statements if sql.lstrip().startswith("UPDATE jobs")]


def test_c3_a_save_of_unchanged_jobs_is_one_read_and_one_sightings_write(monkeypatch):
    cursor = KeyedCursor([_stored_n(n) for n in (1, 2, 3)])
    counts = _save_through_crawler(monkeypatch, cursor, [_job_n(n) for n in (1, 2, 3)])
    assert (counts["inserted"], counts["updated"], counts["failed"]) == (0, 0, 0)
    assert len(_bulk_reads(cursor)) == 1, "one bulk read for the whole save"
    assert _job_reads(cursor) == [], "no per-job read for an unchanged job"
    updates = _job_updates(cursor)
    assert len(updates) == 1, "one sightings write instead of one UPDATE per job"
    from contracts.persist import SIGHTINGS_SQL

    sql, (ids, seen_at) = updates[0]
    assert sql == SIGHTINGS_SQL
    assert ids == ["row-1", "row-2", "row-3"]
    assert len(seen_at) == 3 and all(isinstance(t, datetime) for t in seen_at)
    assert seen_at == sorted(seen_at), "each job keeps its own sighting time"
    assert counts["seen_active"] == ["row-1", "row-2", "row-3"]
    [(_bulk, (keys,))] = _bulk_reads(cursor)
    for n in (1, 2, 3):
        title, url = f"{TITLE} {n}", f"https://example.org/jobs/{n}"
        assert {algorithm_a(title, url), algorithm_b(title, url)} <= set(keys)


def test_c3_new_and_changed_jobs_still_take_the_per_job_read_and_writes(monkeypatch):
    cursor = KeyedCursor([_stored_n(1), _stored_n(2, location_raw="Nairobi")])
    jobs = [_job_n(1), _job_n(2, location_raw="Geneva"), _job_n(3)]
    counts = _save_through_crawler(monkeypatch, cursor, jobs)
    assert (counts["inserted"], counts["updated"]) == (1, 1)
    assert len(_bulk_reads(cursor)) == 1
    assert [p[0] for _, p in _job_reads(cursor)] == [
        list(both_keys(f"{TITLE} {n}", f"https://example.org/jobs/{n}", None)) for n in (2, 3)
    ], "only the changed and the new job are read again, one by one, as before"
    from contracts.persist import SIGHTINGS_SQL

    updates = _job_updates(cursor)
    assert [sql for sql, _ in updates if sql == SIGHTINGS_SQL] == [SIGHTINGS_SQL]
    assert updates[-1] == (SIGHTINGS_SQL, (["row-1"], updates[-1][1][1]))
    [field_update] = [u for u in updates if u[0] != SIGHTINGS_SQL]
    assert "location_raw = %s" in field_update[0] and field_update[1][-1] == "row-2"
    assert sum(sql.startswith("INSERT INTO jobs") for sql, _ in _writes(cursor)) == 1


def test_c3_the_description_is_compared_by_its_digest(monkeypatch):
    from contracts.captured import clean_description

    text = clean_description("Duties: résumé, Kigali – 日本語 ✓\nLine two\u00a0and   more")
    same = KeyedCursor([_stored_n(1, description=text)])
    _save_through_crawler(monkeypatch, same, [_job_n(1, description=text)])
    assert _job_reads(same) == [], "an unchanged description needs no per-job read"
    assert len(_job_updates(same)) == 1
    changed = KeyedCursor([_stored_n(1, description=text)])
    counts = _save_through_crawler(monkeypatch, changed, [_job_n(1, description=text + ".")])
    assert counts["updated"] == 1
    assert len(_job_reads(changed)) == 1
    [(sql, _params)] = _job_updates(changed)
    assert "description = %s" in sql


@pytest.mark.parametrize(
    "stored, job",
    [
        ({"status": "expired"}, {}),
        ({"deleted_at": WHEN}, {}),
        ({"location_raw": "Nairobi"}, {"location_raw": "Geneva"}),
        ({}, {"apply_url": "https://example.org/jobs/1#apply"}),
    ],
    ids=["returning-expired", "hidden-seen-again", "changed", "new-key"],
)
def test_c3_every_job_that_is_not_plainly_unchanged_writes_exactly_as_before(
    stored, job, monkeypatch
):
    """With the batch, a job that needs more than a sighting takes today's read and writes."""
    import uuid

    from contracts import upsert as upsert_module
    from contracts.persist import SaveBatch, batch_keys

    fixed = uuid.UUID("00000000-0000-4000-8000-000000000001")
    monkeypatch.setattr(upsert_module.uuid, "uuid4", lambda: fixed)

    def run(with_batch):
        cursor = KeyedCursor([_stored_n(1, **stored)])
        candidate = dict(_job_n(1, **job), source_id="src-1", org_name="Example")
        batch = None
        if with_batch:
            batch = SaveBatch.load(cursor, batch_keys([candidate], careers_url=None))
            cursor.statements.clear()
        seen, not_open, returned, recorded = [], [], [], []
        outcome = persist_candidate(
            cursor, candidate, observed_at=WHEN, heuristics=True, source_id="src-1",
            seen=seen, not_open=not_open, returned=returned, recorded=recorded, batch=batch,
        )
        if batch is not None:
            assert batch.pending() == {}
        return outcome, cursor.statements, seen, not_open, returned, recorded

    assert run(True) == run(False)


def test_c3_organisation_fill_and_apply_url_heal_write_exactly_as_before():
    from contracts.persist import SaveBatch, batch_keys

    set_organisation_id_columns_ready_for_tests(True)
    board = "https://nature.wd108.myworkdayjobs.com/ExternalCareers"
    bad = "https://nature.wd108.myworkdayjobs.com/job/City/Role_JR1"

    def run(with_batch, stored, candidate, careers_url=None):
        cursor = KeyedCursor([stored])
        batch = None
        if with_batch:
            batch = SaveBatch.load(cursor, batch_keys([candidate], careers_url=careers_url))
            cursor.statements.clear()
        outcome = persist_candidate(cursor, dict(candidate), observed_at=WHEN, heuristics=True,
                                    careers_url=careers_url, batch=batch)
        return outcome, cursor.statements

    org = (_stored_n(1, organisation_id=None),
           dict(_job_n(1), source_id="src-1", organisation_id="org-1"))
    assert run(True, *org) == run(False, *org)
    assert run(True, *org)[0] == "updated"
    heal = (_stored(id="row-9", title=TITLE, apply_url=bad, canonical_hash=algorithm_a(TITLE, bad),
                    organisation_id="org-1"),
            {"title": TITLE, "apply_url": bad, "admitted": True, "source_id": "src-1"})
    assert run(True, *heal, careers_url=board) == run(False, *heal, careers_url=board)
    outcome, statements = run(True, *heal, careers_url=board)
    assert outcome == "updated"
    assert any("canonical_hash = %s" in sql for sql, _ in statements)


def test_c3_a_sighting_then_a_write_of_the_same_job_leaves_only_the_write(monkeypatch):
    cursor = KeyedCursor([_stored_n(1, location_raw="Nairobi", locations=["Nairobi"])])
    jobs = [_job_n(1, location_raw="Nairobi"), _job_n(1, location_raw="Geneva")]
    counts = _save_through_crawler(monkeypatch, cursor, jobs)
    assert counts["updated"] == 1
    from contracts.persist import SIGHTINGS_SQL

    updates = _job_updates(cursor)
    assert [sql for sql, _ in updates if sql == SIGHTINGS_SQL] == [], (
        "the later write carries the later last_seen_at; the earlier sighting is not replayed"
    )
    assert len(updates) == 1 and "location_raw = %s" in updates[0][0]


def test_c3_a_job_that_fails_after_its_sighting_drops_that_sighting(monkeypatch):
    released = []

    def second_release(sql, _params):
        if sql == "RELEASE SAVEPOINT job_save":
            released.append(sql)
            return len(released) == 2
        return False

    cursor = KeyedCursor([_stored_n(n) for n in (1, 2, 3)], fail=[second_release])
    counts = _save_through_crawler(monkeypatch, cursor, [_job_n(n) for n in (1, 2, 3)])
    assert counts["failed"] == 1
    assert counts["seen_active"] == ["row-1", "row-3"]
    [(_sql_text, (ids, _times))] = _job_updates(cursor)
    assert ids == ["row-1", "row-3"]


def test_c3_a_failed_sightings_write_falls_back_to_one_write_per_job(monkeypatch):
    from contracts.persist import SIGHTINGS_SQL

    def bulk(sql, _params):
        return sql == SIGHTINGS_SQL

    def second_job(sql, params):
        return sql == "UPDATE jobs SET last_seen_at = %s WHERE id = %s" and params[1] == "row-2"

    cursor = KeyedCursor([_stored_n(n) for n in (1, 2, 3)], fail=[bulk, second_job])
    counts = _save_through_crawler(monkeypatch, cursor, [_job_n(n) for n in (1, 2, 3)])
    assert counts["failed"] == 1, "a database error loses only that job's sighting"
    assert counts["seen_active"] == ["row-1", "row-3"]
    sql = [s for s, _ in cursor.statements]
    assert sql.index("ROLLBACK TO SAVEPOINT job_sightings") > sql.index(SIGHTINGS_SQL)
    assert [p[1] for s, p in _job_updates(cursor) if s != SIGHTINGS_SQL] == [
        "row-1", "row-2", "row-3"
    ]
    assert sql.count("ROLLBACK TO SAVEPOINT job_sighting") == 1


def test_c3_a_failed_bulk_read_falls_back_to_the_per_job_path(monkeypatch):
    def bulk_read(sql, _params):
        return "md5(description)" in sql

    cursor = KeyedCursor([_stored_n(n) for n in (1, 2)], fail=[bulk_read])
    counts = _save_through_crawler(monkeypatch, cursor, [_job_n(n) for n in (1, 2)])
    assert counts["failed"] == 0
    sql = [s for s, _ in cursor.statements]
    assert "ROLLBACK TO SAVEPOINT job_batch_read" in sql
    assert len(_job_reads(cursor)) == 2
    assert [s for s, _ in _job_updates(cursor)] == [
        "UPDATE jobs SET last_seen_at = %s WHERE id = %s"
    ] * 2


def test_c3_an_error_in_the_batch_decision_saves_the_job_through_the_per_job_path(
    monkeypatch, caplog
):
    """The batch is only a shortcut: if deciding on its rows raises, the job is read and
    written one by one, as without it, and the save does not count a failure."""
    import contracts.persist as persist_module

    real_upsert = persist_module.upsert

    def upsert_that_fails_on_batch_rows(catalog, *args, **kwargs):
        if any(isinstance(row.get("description"), persist_module._TextDigest) for row in catalog):
            raise KeyError("unexpected")
        return real_upsert(catalog, *args, **kwargs)

    monkeypatch.setattr(persist_module, "upsert", upsert_that_fails_on_batch_rows)
    text = "Duties for this post."
    cursor = KeyedCursor([_stored_n(n, description=text) for n in (1, 2)])
    with caplog.at_level(logging.WARNING, logger="contracts.persist"):
        counts = _save_through_crawler(
            monkeypatch, cursor, [_job_n(n, description=text) for n in (1, 2)]
        )
    assert counts["failed"] == 0 and counts["attempted"] == 2
    assert counts["seen_active"] == ["row-1", "row-2"]
    assert len(_bulk_reads(cursor)) == 1
    assert len(_job_reads(cursor)) == 2, "each job is read again, one by one"
    assert [s for s, _ in _job_updates(cursor)] == [
        "UPDATE jobs SET last_seen_at = %s WHERE id = %s"
    ] * 2
    warnings = [r for r in caplog.records if r.name == "contracts.persist"]
    assert len(warnings) == 1, "one warning per save, not one per job"
    assert "KeyError" in warnings[0].getMessage()
    assert "unexpected" not in warnings[0].getMessage()


def test_c3_the_description_digest_never_raises_and_is_not_a_security_hash(monkeypatch):
    import contracts.persist as persist_module

    digest = persist_module._TextDigest(hashlib.md5(b"text").hexdigest())

    class Unreadable(str):
        def encode(self, *args, **kwargs):
            raise ValueError("cannot encode")

    assert (digest == Unreadable("text")) is False
    assert (digest == "\ud800") is False
    assert digest == "text" and digest != "other"
    calls = []

    class Hashlib:
        @staticmethod
        def md5(data, **kwargs):
            calls.append(kwargs)
            return hashlib.md5(data, **kwargs)

    monkeypatch.setattr(persist_module, "hashlib", Hashlib)
    assert digest == "text"
    assert calls == [{"usedforsecurity": False}]


def test_c3_the_sightings_write_locks_rows_in_id_order(monkeypatch):
    from datetime import timedelta

    from contracts.persist import SIGHTINGS_SQL
    from crawler_v2 import simple_crawler

    class Clock(datetime):
        calls = 0

        @classmethod
        def now(cls, tz=None):
            cls.calls += 1
            return WHEN + timedelta(seconds=cls.calls)

    monkeypatch.setattr(simple_crawler, "datetime", Clock)
    cursor = KeyedCursor([_stored_n(n) for n in (1, 2, 3)])
    _save_through_crawler(monkeypatch, cursor, [_job_n(n) for n in (3, 1, 2)])
    [(sql, (ids, seen_at))] = _job_updates(cursor)
    assert sql == SIGHTINGS_SQL
    assert ids == ["row-1", "row-2", "row-3"], "a stable lock order whatever the listing order"
    by_id = dict(zip(ids, seen_at))
    assert by_id["row-3"] < by_id["row-1"] < by_id["row-2"], "each job keeps its own time"


@pytest.mark.parametrize("bulk_fails", [False, True], ids=["one-write", "per-row-fallback"])
def test_c3_a_job_hard_deleted_during_the_save_is_not_counted_seen(
    bulk_fails, monkeypatch, caplog
):
    """A row deleted outright after the bulk read (admin hard delete) gets no sighting; it is
    dropped from seen, logged, and not counted as a failed save."""
    from contracts.persist import SIGHTINGS_SQL

    fail = [lambda sql, _params: sql == SIGHTINGS_SQL] if bulk_fails else []
    cursor = KeyedCursor([_stored_n(n) for n in (1, 2, 3)], fail=fail, gone={"row-2"})
    with caplog.at_level(logging.WARNING):
        counts = _save_through_crawler(monkeypatch, cursor, [_job_n(n) for n in (1, 2, 3)])
    assert counts["seen_active"] == ["row-1", "row-3"]
    assert counts["failed"] == 0
    assert any("row-2" in r.getMessage() and "no longer" in r.getMessage()
               for r in caplog.records)


def test_persist_source_has_no_second_writer():
    text = (ROOT / "contracts" / "persist.py").read_text(encoding="utf-8")
    assert "jobs_side" not in text
    assert "FOR UPDATE" not in text
    assert ".commit(" not in text
    assert ".rollback(" not in text
    assert "deleted_at = NULL" not in text
    assert "deleted_at=NULL" not in text.replace(" ", "")


def test_three_crawlers_use_one_helper_and_do_not_reactivate():
    html = (ROOT / "crawler_v2" / "simple_crawler.py").read_text(encoding="utf-8")
    assert "persist_candidate" in html
    assert "jobs_side" not in html
    collapsed = html.lower().replace(" ", "")
    assert "deleted_at=null" not in collapsed
    assert "hashlib" not in html
    # W-35 3b: RSS and API delegate to the one HTML save step (no private persist copy).
    for name in ("rss_crawler.py", "api_crawler.py"):
        text = (ROOT / "crawler_v2" / name).read_text(encoding="utf-8")
        assert "SimpleCrawler(self.db_url).save_jobs" in text
        assert "persist_candidate" not in text
        assert "jobs_side" not in text
        collapsed = text.lower().replace(" ", "")
        assert "deleted_at=null" not in collapsed
        assert "hashlib" not in text


def test_manual_crawl_still_uses_the_single_orchestrator():
    admin = (ROOT / "app" / "crawler_admin.py").read_text(encoding="utf-8")
    assert "get_orchestrator" in admin
    assert "SimpleOrchestrator" not in admin
    orchestrator = (ROOT / "orchestrator.py").read_text(encoding="utf-8")
    assert "self.rss_crawler.crawl_source" in orchestrator
    assert "self.api_crawler.crawl_source" in orchestrator
    assert "self.html_crawler.crawl_source" in orchestrator


def test_production_extractor_does_not_insert():
    html = (ROOT / "crawler_v2" / "simple_crawler.py").read_text(encoding="utf-8")
    assert "enable_storage=False" in html
    assert "shadow_mode=False" in html
    extractor = (ROOT / "pipeline" / "extractor.py").read_text(encoding="utf-8")
    guard = "if db_url and (enable_storage is None or enable_storage):"
    assert guard in extractor
    db_url = "postgresql://example"
    enable_storage = False
    assert not (db_url and (enable_storage is None or enable_storage))
    for name in ("rss_crawler.py", "api_crawler.py"):
        text = (ROOT / "crawler_v2" / name).read_text(encoding="utf-8")
        # W-35 3b: feed/JSON readers; dead pipeline.extractor calls removed.
        assert "pipeline.extractor" not in text
        assert "Extractor(" not in text
        assert "db_insert" not in text
        assert "SimpleCrawler(self.db_url).save_jobs" in text
        assert "read_listing" in text
