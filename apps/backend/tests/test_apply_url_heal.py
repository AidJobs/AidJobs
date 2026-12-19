"""Deterministic Apply-URL heal before persist."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from contracts.apply_url_heal import heal_apply_url, is_healable
from contracts.d7 import set_d7_columns_ready_for_tests
from contracts.identity import algorithm_a, write_key
from contracts.persist import LOAD_COLUMNS, persist_candidate

WHEN = datetime(2026, 12, 5, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _d7_columns_off():
    set_d7_columns_ready_for_tests(False)
    yield
    set_d7_columns_ready_for_tests(None)
NATURE_BOARD = "https://nature.wd108.myworkdayjobs.com/ExternalCareers"
BAD_NATURE = "https://nature.wd108.myworkdayjobs.com/job/City/Role_JR1"
GOOD_NATURE = (
    "https://nature.wd108.myworkdayjobs.com/ExternalCareers/job/City/Role_JR1"
)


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


def _stored(**overrides):
    row = {name: None for name in LOAD_COLUMNS}
    row.update(
        {
            "id": "row-1",
            "canonical_hash": algorithm_a("Programme Officer Role", BAD_NATURE),
            "title": "Programme Officer Role",
            "apply_url": BAD_NATURE,
            "advert_language": "en",
            "work_modality": "unknown",
            "status": "active",
            "source_id": "src-1",
            "org_name": "Nature",
        }
    )
    row.update(overrides)
    return row


def test_workday_missing_site_heals_with_careers():
    result = heal_apply_url(BAD_NATURE, careers_url=NATURE_BOARD)
    assert result.action == "healed"
    assert result.url == GOOD_NATURE


def test_workday_missing_site_rejects_without_careers():
    result = heal_apply_url(BAD_NATURE)
    assert result.action == "reject"
    assert result.code == "workday_needs_careers_url"


def test_workday_good_url_ok():
    result = heal_apply_url(GOOD_NATURE, careers_url=NATURE_BOARD)
    assert result.action == "ok"
    assert result.url == GOOD_NATURE


def test_workday_site_mismatch_heals():
    wrong = "https://nature.wd108.myworkdayjobs.com/WrongSite/job/City/Role_JR1"
    result = heal_apply_url(wrong, careers_url=NATURE_BOARD)
    assert result.action == "healed"
    assert result.url == GOOD_NATURE


def test_greenhouse_missing_id_rejects():
    result = heal_apply_url("https://job-boards.greenhouse.io/oneacrefund/jobs")
    assert result.action == "reject"


def test_workable_rebuilds_from_reference():
    bad = "https://apply.workable.com/wateraid"
    result = heal_apply_url(
        bad,
        careers_url="https://apply.workable.com/wateraid",
        reference="ABC12DEF",
    )
    assert result.action == "healed"
    assert result.url == "https://apply.workable.com/wateraid/j/ABC12DEF"


def test_bamboohr_list_rejects():
    result = heal_apply_url("https://eastwestcenter.bamboohr.com/careers/list")
    assert result.action == "reject"


def test_own_site_untouched():
    url = "https://jobs.unicef.org/en-us/job/596262/consultant"
    result = heal_apply_url(url)
    assert result.action == "ok"


def test_is_healable_helper():
    assert is_healable(BAD_NATURE, careers_url=NATURE_BOARD) is True
    assert is_healable(GOOD_NATURE, careers_url=NATURE_BOARD) is False


def test_persist_heals_workday_and_matches_old_hash():
    title = "Programme Officer Role"
    cursor = FakeCursor([_stored()])
    outcome = persist_candidate(
        cursor,
        {"title": title, "apply_url": BAD_NATURE, "admitted": True},
        observed_at=WHEN,
        heuristics=False,
        careers_url=NATURE_BOARD,
    )
    assert outcome == "updated"
    select = next(
        params
        for sql, params in cursor.statements
        if "FROM jobs WHERE canonical_hash" in sql
    )
    keys = select[0]
    assert algorithm_a(title, BAD_NATURE) in keys
    assert algorithm_a(title, GOOD_NATURE) in keys
    update = next(
        (sql, params)
        for sql, params in cursor.statements
        if sql.lstrip().upper().startswith("UPDATE")
    )
    sql, params = update
    assert "apply_url" in sql
    assert "canonical_hash" in sql
    assert GOOD_NATURE in params
    assert write_key(title, GOOD_NATURE, heuristics=False) in params
    assert "last_checked_at = CASE WHEN apply_url IS DISTINCT FROM %s" in sql
    assert "link_status = CASE WHEN apply_url IS DISTINCT FROM %s" in sql


def test_persist_rejects_unhealable_greenhouse():
    cursor = FakeCursor([])
    outcome = persist_candidate(
        cursor,
        {
            "title": "Programme Officer Role",
            "apply_url": "https://job-boards.greenhouse.io/oneacrefund",
            "admitted": True,
        },
        observed_at=WHEN,
        heuristics=False,
    )
    assert outcome == "rejected"
    assert cursor.statements == []


def test_persist_creates_with_healed_url():
    title = "Programme Officer Role"
    cursor = FakeCursor([])
    outcome = persist_candidate(
        cursor,
        {"title": title, "apply_url": BAD_NATURE, "admitted": True},
        observed_at=WHEN,
        heuristics=False,
        careers_url=NATURE_BOARD,
        source_id="src-1",
        org_name="Nature",
    )
    assert outcome == "created"
    writes = [
        (sql, params)
        for sql, params in cursor.statements
        if sql.lstrip().upper().startswith("INSERT")
    ]
    assert writes
    sql, params = writes[0]
    assert sql.lstrip().upper().startswith("INSERT INTO JOBS")
    assert GOOD_NATURE in params
    assert write_key(title, GOOD_NATURE, heuristics=False) in params
