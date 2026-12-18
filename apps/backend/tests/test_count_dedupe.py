"""T2-07 / D-8: count de-dupe fixtures (org + title + place). No database."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from contracts.count_dedupe import (
    COUNT_DEDUPE_ALGORITHM_ID,
    CountDedupeAlgorithmMismatch,
    count_key,
    dedupe_open_jobs,
    deduped_count,
    org_key,
    place_key,
    require_count_dedupe_algorithm,
)


def test_algorithm_id_is_pinned():
    assert COUNT_DEDUPE_ALGORITHM_ID == "d8-org-title-place-v1"
    require_count_dedupe_algorithm(COUNT_DEDUPE_ALGORITHM_ID)
    with pytest.raises(CountDedupeAlgorithmMismatch):
        require_count_dedupe_algorithm("other-v1")


def test_same_org_title_place_different_urls_count_one():
    rows = [
        {
            "id": "2",
            "organisation_id": "org-1",
            "org_name": "Oxfam",
            "title": "Officer",
            "location_raw": "Nairobi",
            "apply_url": "https://a.example/1",
            "source_id": "s1",
        },
        {
            "id": "1",
            "organisation_id": "org-1",
            "org_name": "Oxfam",
            "title": "Officer",
            "location_raw": "Nairobi",
            "apply_url": "https://a.example/2",
            "source_id": "s1",
        },
    ]
    assert deduped_count(rows) == 1
    kept = dedupe_open_jobs(rows)
    assert kept[0]["id"] == "1"  # earliest id when no first_seen_at


def test_different_place_counts_two():
    rows = [
        {
            "id": "1",
            "organisation_id": "org-1",
            "title": "Officer",
            "location_raw": "Nairobi",
        },
        {
            "id": "2",
            "organisation_id": "org-1",
            "title": "Officer",
            "location_raw": "Kampala",
        },
    ]
    assert deduped_count(rows) == 2


def test_cross_source_same_org_collapses():
    rows = [
        {
            "id": "1",
            "organisation_id": "org-1",
            "title": "Officer",
            "location_raw": "Remote",
            "source_id": "s-a",
        },
        {
            "id": "2",
            "organisation_id": "org-1",
            "title": "Officer",
            "location_raw": "Remote",
            "source_id": "s-b",
        },
    ]
    assert deduped_count(rows) == 1


def test_blank_place_participates_in_key():
    assert place_key(None) == ""
    assert place_key("  ") == ""
    rows = [
        {"id": "1", "organisation_id": "o", "title": "A", "location_raw": None},
        {"id": "2", "organisation_id": "o", "title": "A", "location_raw": "  "},
        {"id": "3", "organisation_id": "o", "title": "B", "location_raw": ""},
    ]
    assert deduped_count(rows) == 2  # A collapses; B separate


def test_case_and_whitespace_normalised():
    assert place_key("  Nairobi ") == "nairobi"
    assert org_key(None, "  Oxfam  ") == "name:Oxfam"
    assert org_key("  uuid-1  ", "ignored") == "id:uuid-1"
    assert count_key(org_key("o", None), "  Officer  ", place_key("NYC")) == (
        "id:o",
        "officer",
        "nyc",
    )
    rows = [
        {
            "id": "1",
            "organisation_id": "o",
            "title": "  Officer ",
            "location_raw": "Nairobi",
        },
        {
            "id": "2",
            "organisation_id": "o",
            "title": "officer",
            "location_raw": "  nairobi ",
        },
    ]
    assert deduped_count(rows) == 1


def test_prefers_earliest_first_seen_at():
    early = datetime(2026, 1, 1, tzinfo=timezone.utc)
    late = datetime(2026, 6, 1, tzinfo=timezone.utc)
    rows = [
        {
            "id": "z",
            "organisation_id": "o",
            "title": "T",
            "location_raw": "X",
            "first_seen_at": late,
        },
        {
            "id": "a",
            "organisation_id": "o",
            "title": "T",
            "location_raw": "X",
            "first_seen_at": early,
        },
    ]
    kept = dedupe_open_jobs(rows)
    assert kept[0]["id"] == "a"


def test_algorithm_mismatch_refuses_count():
    rows = [{"id": "1", "organisation_id": "o", "title": "T", "location_raw": "X"}]
    with pytest.raises(CountDedupeAlgorithmMismatch):
        deduped_count(rows, algorithm_id="wrong")
    with pytest.raises(CountDedupeAlgorithmMismatch):
        dedupe_open_jobs(rows, algorithm_id="wrong")


def test_org_name_fallback_when_no_id():
    rows = [
        {
            "id": "1",
            "organisation_id": None,
            "org_name": "Acme",
            "title": "T",
            "location_raw": "X",
        },
        {
            "id": "2",
            "organisation_id": None,
            "org_name": "Acme",
            "title": "T",
            "location_raw": "X",
        },
        {
            "id": "3",
            "organisation_id": None,
            "org_name": "Other",
            "title": "T",
            "location_raw": "X",
        },
    ]
    assert deduped_count(rows) == 2
