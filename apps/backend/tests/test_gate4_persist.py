"""Gate 4 persistence. A fake cursor, no database connection."""
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from contracts.d7 import set_d7_columns_ready_for_tests
from contracts.identity import algorithm_a, algorithm_b, write_key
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
    updates = [sql for sql, _ in _writes(cursor) if sql.startswith("UPDATE jobs")]
    assert updates == ["UPDATE jobs SET last_seen_at = %s WHERE id = %s"], (
        "stored work_modality, advert_language and country are kept, not rewritten or nulled"
    )
    assert "changed fields: none" in caplog.text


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
