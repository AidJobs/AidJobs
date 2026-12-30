"""Unit tests for D-7 / T2-02 (no database)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from app.crawl_health import compose_message
from app.public_job import (
    date_posted_for_markup,
    public_job_payload,
    valid_through_for_markup,
)
from contracts.d7 import (
    SUCCESSFUL_READ_CRAWL,
    UNREAD_SOURCE_DAYS,
    UNREAD_SOURCES_SQL,
    WORKING_END_DAYS,
    format_d7_mail_lines,
    is_successful_read,
    working_end_from_first_seen,
)
from contracts.models import CrawlRun
from contracts.roster import is_roster_title, roster_title_sql
from contracts.upsert import upsert


def test_working_end_is_sixty_days():
    assert WORKING_END_DAYS == 60
    assert UNREAD_SOURCE_DAYS == 7
    assert working_end_from_first_seen(date(2026, 1, 1)) == date(2026, 3, 2)


def test_successful_read_not_counting_crawl():
    assert is_successful_read(status="ok", valid=1, observed=0) is True
    assert is_successful_read(status="warn", valid=0, observed=5) is True
    assert is_successful_read(status="ok", valid=0, observed=0) is False
    assert is_successful_read(status="fail", valid=10, observed=0) is False
    assert is_successful_read(status="failed", valid=10, observed=0) is False
    # Unread SQL keys off successful read, not counted.
    assert "counted IS TRUE" not in UNREAD_SOURCES_SQL
    assert "valid_count" in UNREAD_SOURCES_SQL
    assert "ok" in SUCCESSFUL_READ_CRAWL and "warn" in SUCCESSFUL_READ_CRAWL


def test_roster_titles():
    assert is_roster_title("Global Roster: Child Protection")
    assert is_roster_title("Talent Pool – Communications")
    assert is_roster_title("General Application")
    assert not is_roster_title("Programme Officer")
    sql = roster_title_sql("title")
    assert "roster" in sql.lower()
    assert "talent" in sql.lower()


def test_upsert_sets_first_seen_and_working_end():
    crawl = CrawlRun(
        source_id="s1",
        started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    catalog: list = []
    observed = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
    upsert(
        catalog,
        {
            "source_id": "s1",
            "org_name": "Org",
            "title": "Officer",
            "apply_url": "https://example.org/jobs/1",
        },
        crawl,
        observed_at=observed,
        heuristics=False,
    )
    row = catalog[0]
    assert row["first_seen_at"] == observed
    assert row["working_end_at"] == date(2026, 3, 11)
    # Match must not move first_seen_at.
    protected = row["first_seen_at"]
    upsert(
        catalog,
        {
            "source_id": "s1",
            "org_name": "Org",
            "title": "Officer",
            "apply_url": "https://example.org/jobs/1",
            "description": "Updated",
        },
        crawl,
        observed_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
        heuristics=False,
    )
    assert catalog[0]["first_seen_at"] == protected


def test_upsert_deadline_clears_working_end():
    crawl = CrawlRun(
        source_id="s1",
        started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    catalog: list = []
    observed = datetime(2026, 1, 10, tzinfo=timezone.utc)
    upsert(
        catalog,
        {
            "source_id": "s1",
            "title": "Officer",
            "apply_url": "https://example.org/jobs/2",
            "deadline": date(2026, 6, 1),
        },
        crawl,
        observed_at=observed,
        heuristics=False,
    )
    assert catalog[0]["working_end_at"] is None
    assert catalog[0]["first_seen_at"] == observed


def test_public_job_t220_dates():
    job = {
        "id": "1",
        "title": "X",
        "org_name": "O",
        "status": "active",
        "posted_on": None,
        "deadline": None,
        "first_seen_at": datetime(2026, 1, 5, tzinfo=timezone.utc),
        "created_at": datetime(2026, 1, 5, tzinfo=timezone.utc),
        "working_end_at": date(2026, 3, 6),
    }
    assert date_posted_for_markup(job) == date(2026, 1, 5)
    # Since 31 December 2026 only the employer's deadline is a public end date.
    assert valid_through_for_markup(job) is None
    payload = public_job_payload(job)
    assert payload["date_posted"] == "2026-01-05"
    assert payload["valid_through"] is None
    assert payload["working_end_at"] is None
    assert payload["first_seen_at"] == job["first_seen_at"]


def test_mail_includes_d7_volume():
    lines = format_d7_mail_lines(
        expired_today=85,
        unread_suppressed_today=2,
        unread_suppressed_open=10,
        shelf_expired=1,
        shelf_extended=3,
        shelf_inconclusive=0,
    )
    body = compose_message(
        {
            "failed": [],
            "partial": [],
            "refused_challenge": [],
            "overdue": [],
            "half_matched": [],
            "zero_jobs_sharp_drop": [],
            "infrastructure": [],
        },
        day=date(2026, 12, 15),
        d7_lines=lines,
    )
    assert "85" in body
    assert "URL_DELETED" in body
    assert "Unread-source suppress (new today): 2" in body
    assert "do not change closing rules only for Google quota" in body


def test_mail_labels_d7_inactive_when_columns_absent():
    lines = format_d7_mail_lines(expired_today=12, d7_ready=False)
    body = "\n".join(lines)
    assert "12" in body
    assert "inactive" in body
    assert "Unread-source suppress (new today)" not in body
    assert "Shelf-life re-check" not in body


def test_daily_pass_notifies_deadline_before_shelf_probes(monkeypatch):
    """URL_DELETED for deadline/unread must schedule before outbound shelf probes."""
    import asyncio

    from orchestrator import CrawlerOrchestrator

    orch = CrawlerOrchestrator("postgresql://example")
    order: list = []
    rebuild_calls: list = []

    def prepare():
        return {
            "expired": 1,
            "descriptions_dropped": 0,
            "left": 0,
            "day": date(2026, 12, 15),
            "d7_ready": True,
            "deadline_expired_ids": ["dead-1"],
            "unread_suppressed_ids": ["hide-1"],
            "immediate_deleted_ids": ["dead-1", "hide-1"],
            "unread_suppressed": 1,
            "d7_day_counts": {
                "expired_today": 1,
                "unread_suppressed_today": 1,
                "unread_suppressed_open": 1,
            },
        }

    def apply_shelf(*, d7_ready=True, day=None):
        order.append(("probe", d7_ready))
        return {
            "shelf_expired_ids": ["shelf-1"],
            "shelf_extended_ids": [],
            "shelf_expired": 1,
            "shelf_extended": 0,
            "shelf_inconclusive": 0,
            "shelf_left": False,
        }

    def notify(ids):
        order.append(("notify", list(ids)))

    def schedule_rebuild(*args, **kwargs):
        rebuild_calls.append((args, kwargs))
        order.append(("rebuild", kwargs.get("changed")))

    monkeypatch.setattr(orch, "_daily_pass_prepare", prepare)
    monkeypatch.setattr(orch, "_daily_pass_apply_shelf", apply_shelf)
    monkeypatch.setattr(orch, "_notify_daily_deleted", notify)
    monkeypatch.setattr(
        "app.catalogue_rebuild.schedule_catalogue_rebuild", schedule_rebuild
    )

    outcome = asyncio.run(orch.daily_pass_once())
    assert order[0] == ("notify", ["dead-1", "hide-1"])
    assert order[1] == ("probe", True)
    assert order[2] == ("notify", ["shelf-1"])
    assert order[3] == ("rebuild", True)
    assert outcome["expired_ids"] == ["dead-1", "hide-1", "shelf-1"]
    assert len(rebuild_calls) == 1
    assert rebuild_calls[0][0] == (True,)
    assert rebuild_calls[0][1].get("changed") is True


def test_daily_pass_noop_does_not_schedule_catalogue_rebuild(monkeypatch):
    """A pass with no expired ids and no description drops must not arm a rebuild."""
    import asyncio

    from orchestrator import CrawlerOrchestrator

    orch = CrawlerOrchestrator("postgresql://example")
    rebuild_calls: list = []

    def prepare():
        return {
            "expired": 0,
            "descriptions_dropped": 0,
            "left": 0,
            "day": date(2026, 12, 15),
            "d7_ready": True,
            "deadline_expired_ids": [],
            "unread_suppressed_ids": [],
            "immediate_deleted_ids": [],
            "unread_suppressed": 0,
            "d7_day_counts": {
                "expired_today": 0,
                "unread_suppressed_today": 0,
                "unread_suppressed_open": 0,
            },
        }

    def apply_shelf(*, d7_ready=True, day=None):
        return {
            "shelf_expired_ids": [],
            "shelf_extended_ids": [],
            "shelf_expired": 0,
            "shelf_extended": 0,
            "shelf_inconclusive": 0,
            "shelf_left": False,
        }

    monkeypatch.setattr(orch, "_daily_pass_prepare", prepare)
    monkeypatch.setattr(orch, "_daily_pass_apply_shelf", apply_shelf)
    monkeypatch.setattr(orch, "_notify_daily_deleted", lambda ids: None)
    monkeypatch.setattr(
        "app.catalogue_rebuild.schedule_catalogue_rebuild",
        lambda *a, **k: rebuild_calls.append((a, k)),
    )

    outcome = asyncio.run(orch.daily_pass_once())
    assert outcome["expired_ids"] == []
    assert outcome.get("descriptions_dropped") == 0
    assert rebuild_calls == []
