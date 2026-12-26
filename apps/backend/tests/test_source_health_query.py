"""The scheduler quality query must bind one parameter.

psycopg2 treats a single % as a placeholder. LIKE wildcards have to be
written as %% or execute() raises IndexError before PostgreSQL sees the query.
"""
from app.source_health import SourceHealthScorer


class _Cursor:
    def __init__(self):
        self.query = None
        self.params = None

    def execute(self, query, params=None):
        self.query = query
        self.params = params

    def fetchone(self):
        return {"total_jobs": 0, "null_urls": 0, "listing_urls": 0}


def _placeholder_count(sql: str) -> int:
    count = 0
    index = 0
    while index < len(sql):
        if sql[index] != "%":
            index += 1
            continue
        if index + 1 < len(sql) and sql[index + 1] == "%":
            index += 2
            continue
        count += 1
        index += 1
    return count


SOURCE_ID = "6f1c2a3b-4d5e-4f60-8a71-92b3c4d5e6f7"


def test_quality_query_has_one_bound_placeholder():
    cursor = _Cursor()
    score = SourceHealthScorer("postgres://unused")._calculate_quality(cursor, SOURCE_ID)

    assert score == 50.0
    assert cursor.params == (SOURCE_ID,)
    assert _placeholder_count(cursor.query) == 1
    assert "LIKE '%%/jobs%%'" in cursor.query
    assert "LIKE '%%/careers%%'" in cursor.query
    assert "LIKE '%%/vacancies%%'" in cursor.query
    assert "source_id = %s::uuid" in cursor.query


class _RecordingCursor:
    """Every statement calculate_health_score runs; no rows, so every component falls back."""

    def __init__(self, source_row):
        self.statements = []
        self._source_row = source_row
        self._last = ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        self.statements.append((query, params))
        self._last = query

    def fetchone(self):
        if "FROM sources" in self._last:
            return self._source_row
        return None

    def fetchall(self):
        return []


class _Conn:
    def __init__(self, cursor):
        self._cursor = cursor
        self.closed = False

    def cursor(self, cursor_factory=None):
        return self._cursor

    def close(self):
        self.closed = True


def _run_score(monkeypatch, source_id, source_row=None, source_data=None):
    cursor = _RecordingCursor(source_row)
    scorer = SourceHealthScorer("postgres://unused")
    monkeypatch.setattr(scorer, "_get_db_conn", lambda: _Conn(cursor))
    return scorer.calculate_health_score(source_id, source_data), cursor.statements


def test_every_id_comparison_is_uuid_not_text(monkeypatch):
    """C-2: the uuid columns stay bare (index-usable); the parameter is cast, never the column."""
    row = {"id": SOURCE_ID, "org_type": "ngo", "consecutive_failures": 0}
    _score, statements = _run_score(monkeypatch, SOURCE_ID, row)

    queries = [q for q, _p in statements]
    assert [("FROM sources" in q, "FROM crawl_logs" in q, "FROM jobs" in q) for q in queries] == [
        (True, False, False),
        (False, True, False),
        (False, True, False),
        (False, False, True),
    ]
    for query, params in statements:
        assert "::text" not in query
        assert _placeholder_count(query) == 1
        assert params == (SOURCE_ID,)
        assert all(type(p) is str for p in params)
    assert "WHERE id = %s::uuid" in queries[0]
    for query in queries[1:]:
        assert "WHERE source_id = %s::uuid" in query


def test_a_uuid_object_is_passed_as_its_text(monkeypatch):
    import uuid

    row = {"id": SOURCE_ID, "org_type": "ngo", "consecutive_failures": 0}
    _score, statements = _run_score(monkeypatch, uuid.UUID(SOURCE_ID), row)
    assert [p for _q, p in statements] == [(SOURCE_ID,)] * 4


def test_an_id_that_text_comparison_could_never_match_still_matches_nothing(monkeypatch):
    """id::text only ever equals the lower-case hyphenated form. Any other spelling, or a
    string that is not a uuid, used to match no row; it is now bound as NULL (no row, and no
    cast error), so the rows read stay the same."""
    for other in (
        SOURCE_ID.upper(),
        SOURCE_ID.replace("-", ""),
        "{" + SOURCE_ID + "}",
        "urn:uuid:" + SOURCE_ID,
        "source-1",
        "",
    ):
        score, statements = _run_score(monkeypatch, other)
        assert statements[0][1] == (None,), other
        assert len(statements) == 1, other
        assert score == {
            "score": 0.0,
            "components": {},
            "priority": 1,
            "recommended_frequency_days": 7.0,
        }


def test_given_source_data_a_non_matching_id_reads_no_rows(monkeypatch):
    """The admin route passes the source row; its component queries bind NULL as well."""
    row = {"id": SOURCE_ID, "org_type": "ngo", "consecutive_failures": 0}
    _score, statements = _run_score(monkeypatch, SOURCE_ID.upper(), source_data=row)
    assert len(statements) == 3
    assert all(params == (None,) for _q, params in statements)


def test_null_org_type_does_not_raise_in_priority():
    """SQL NULL arrives as None. A missing type gets no UN/INGO boost."""
    scorer = SourceHealthScorer("postgres://unused")
    priority = scorer._calculate_priority(50, {"org_type": None}, 50)
    assert priority == 5


def test_aware_next_run_at_overdue_hours():
    """TIMESTAMPTZ comes back timezone-aware. Subtracting a naive utcnow() raises."""
    from datetime import datetime, timezone

    from orchestrator import overdue_hours

    next_run_at = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
    now = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)
    assert overdue_hours(next_run_at, now=now) == 48
