"""T6-06: light sitemap feed + zero-job alert."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app import public_search_index as psi
from app import sitemap_alert


def _job(
    *,
    id: str,
    title: str,
    deadline: str | None = None,
    last_seen_at: str | None = None,
) -> dict:
    raw = {
        "id": id,
        "title": title,
        "org_name": "Org",
        "location_raw": None,
        "country_iso": None,
        "is_remote": False,
        "deadline": deadline,
        "apply_url": f"https://example.test/{id}",
        "last_seen_at": last_seen_at,
        "org_type": None,
        "facts": {},
    }
    return psi.enrich_index_row(raw)


TODAY = date(2026, 12, 18)


@pytest.fixture(autouse=True)
def _pin_server_day(monkeypatch):
    monkeypatch.setattr(psi, "_server_today", lambda: TODAY)


@pytest.fixture(autouse=True)
def _reset_alert():
    sitemap_alert.reset_dedupe_for_tests()
    yield
    sitemap_alert.reset_dedupe_for_tests()


def test_query_sitemap_jobs_pages_and_orders(monkeypatch):
    soon = (TODAY + timedelta(days=10)).isoformat()
    fresh = datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat()
    jobs = [
        _job(id="b-2", title="Second", deadline=soon, last_seen_at=fresh),
        _job(id="a-1", title="First", deadline=soon, last_seen_at=fresh),
        _job(id="c-3", title="Third", deadline=soon, last_seen_at=fresh),
    ]
    monkeypatch.setattr(psi, "get_live_index", lambda: jobs)

    page1 = psi.query_sitemap_jobs(offset=0, limit=2)
    assert page1["source"] == "index"
    assert page1["total"] == 3
    assert [i["id"] for i in page1["items"]] == ["a-1", "b-2"]
    assert set(page1["items"][0].keys()) == {"id", "title", "last_seen_at"}
    assert page1["next_offset"] == 2

    page2 = psi.query_sitemap_jobs(offset=2, limit=2)
    assert [i["id"] for i in page2["items"]] == ["c-3"]
    assert page2["next_offset"] is None
    assert page2["total"] == 3


def test_query_sitemap_jobs_caps_limit(monkeypatch):
    monkeypatch.setattr(psi, "get_live_index", lambda: [])
    page = psi.query_sitemap_jobs(offset=0, limit=99_999)
    assert page["limit"] == psi.SITEMAP_FEED_MAX_LIMIT
    assert page["source"] == "index"
    assert page["total"] == 0


def test_query_sitemap_jobs_warming(monkeypatch):
    monkeypatch.setattr(psi, "get_live_index", lambda: None)
    page = psi.query_sitemap_jobs(offset=0, limit=10)
    assert page == {
        "items": [],
        "total": 0,
        "offset": 0,
        "limit": 10,
        "next_offset": None,
        "source": "warming",
    }


def test_record_sitemap_anomaly_log_only_and_dedupe(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("AIDJOBS_HEALTH_TO", raising=False)
    first = sitemap_alert.record_sitemap_anomaly(reason="ready_zero", now_mono=100.0)
    assert first["delivery"] == "log_only"
    second = sitemap_alert.record_sitemap_anomaly(reason="ready_zero", now_mono=200.0)
    assert second["delivery"] == "deduped"
    third = sitemap_alert.record_sitemap_anomaly(
        reason="ready_zero", now_mono=100.0 + sitemap_alert.DEDUPE_WINDOW_S + 1
    )
    assert third["delivery"] == "log_only"


def test_record_sitemap_anomaly_sends_resend(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.test")
    calls = []

    def fake_send(**kwargs):
        calls.append({k: v for k, v in kwargs.items() if k != "api_key"})
        return 200

    monkeypatch.setattr(sitemap_alert, "send_resend", fake_send)
    result = sitemap_alert.record_sitemap_anomaly(reason="ready_zero", now_mono=1.0)
    assert result["delivery"] == "sent"
    assert result["http_status"] == 200
    assert len(calls) == 1
    assert "zero" in calls[0]["subject"].lower()
    assert "re_test_key" not in str(calls)
