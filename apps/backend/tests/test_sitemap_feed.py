"""T6-06: light sitemap feed + zero-job alert."""
from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest

from app import catalogue_targets, sitemap_alert
from app import public_search_index as psi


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


def _serve(monkeypatch, jobs: list[dict]) -> None:
    """Put ``jobs`` in the in-memory index as a finished build."""
    monkeypatch.setattr(psi, "_index", list(jobs))
    monkeypatch.setattr(psi, "_built", True)
    monkeypatch.setattr(psi, "_index_version", psi._index_version + 1)


def test_query_sitemap_jobs_pages_and_orders(monkeypatch):
    soon = (TODAY + timedelta(days=10)).isoformat()
    fresh = datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat()
    jobs = [
        _job(id="b-2", title="Second", deadline=soon, last_seen_at=fresh),
        _job(id="a-1", title="First", deadline=soon, last_seen_at=fresh),
        _job(id="c-3", title="Third", deadline=soon, last_seen_at=fresh),
    ]
    _serve(monkeypatch, jobs)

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
    _serve(monkeypatch, [])
    page = psi.query_sitemap_jobs(offset=0, limit=99_999)
    assert page["limit"] == psi.SITEMAP_FEED_MAX_LIMIT
    assert page["source"] == "index"
    assert page["total"] == 0


def test_query_sitemap_jobs_warming(monkeypatch):
    calls = []
    monkeypatch.setattr(psi, "_built", False)
    monkeypatch.setattr(psi, "get_live_index", lambda: calls.append(1))
    page = psi.query_sitemap_jobs(offset=0, limit=10)
    assert calls == [1]  # the request still starts the rebuild that ends the warming
    assert page == {
        "items": [],
        "total": 0,
        "offset": 0,
        "limit": 10,
        "next_offset": None,
        "source": "warming",
    }


# --- R-4: one sorted open-job list per index version ---------------------------------------


@pytest.fixture
def live(monkeypatch):
    """The real index swaps (publish_index, drop_ids), restored afterwards."""
    for name in ("_index", "_built", "_tombstones", "_index_version", "_published_generation",
                 "_next_generation"):
        monkeypatch.setattr(psi, name, getattr(psi, name))
    monkeypatch.setattr(psi, "_tombstones", set())
    return psi


def _swap(jobs: list[dict]) -> None:
    psi.publish_index(
        list(jobs), {j["id"] for j in jobs}, tombstones_at_start=set(psi._tombstones),
        generation=psi.begin_rebuild_generation(),
    )


def _count_builds(monkeypatch, delay: float = 0.0) -> dict[str, int]:
    """Count the open-job checks: one build of the sorted list checks each index row once."""
    seen = {"checks": 0}
    real = psi.is_still_open

    def counting(job, *, server_today=None):
        seen["checks"] += 1
        if delay:
            time.sleep(delay)
        return real(job, server_today=server_today)

    monkeypatch.setattr(psi, "is_still_open", counting)
    return seen


def _ids(page: dict) -> list[str]:
    return [i["id"] for i in page["items"]]


def _jobs(n: int, **fields) -> list[dict]:
    return [_job(id=f"job-{i:05d}", title=f"T{i}", **fields) for i in reversed(range(n))]


def test_sorted_list_is_built_once_per_index_version(live, monkeypatch):
    _swap(_jobs(20))
    seen = _count_builds(monkeypatch)
    got = []
    for offset in range(0, 20, 5):
        got += _ids(psi.query_sitemap_jobs(offset=offset, limit=5))
    assert psi.query_sitemap_jobs(offset=0, limit=1)["total"] == 20
    assert got == sorted(got) and len(got) == 20
    assert seen["checks"] == 20


def test_a_swap_invalidates_the_sorted_list(live, monkeypatch):
    _swap(_jobs(3))
    seen = _count_builds(monkeypatch)
    assert psi.query_sitemap_jobs()["total"] == 3
    _swap([_job(id="z-1", title="New")])
    page = psi.query_sitemap_jobs()
    assert _ids(page) == ["z-1"] and page["total"] == 1
    psi.query_sitemap_jobs()
    assert seen["checks"] == 4


def test_drop_ids_invalidates_the_sorted_list(live, monkeypatch):
    _swap(_jobs(3))
    seen = _count_builds(monkeypatch)
    assert psi.query_sitemap_jobs()["total"] == 3
    psi.drop_ids(["job-00001"])
    psi.drop_ids(["job-99999"])  # no such id: the version still moves, so the list is rebuilt
    page = psi.query_sitemap_jobs()
    assert _ids(page) == ["job-00000", "job-00002"] and page["total"] == 2
    psi.query_sitemap_jobs()
    assert seen["checks"] == 5


def test_an_index_replaced_without_a_new_version_is_not_served_stale(monkeypatch):
    _serve(monkeypatch, [_job(id="a", title="A")])
    assert _ids(psi.query_sitemap_jobs()) == ["a"]
    monkeypatch.setattr(psi, "_index", [_job(id="b", title="B")])
    assert _ids(psi.query_sitemap_jobs()) == ["b"]


def test_a_new_day_leaves_out_passed_deadlines_without_a_swap(live, monkeypatch):
    _swap([_job(id="a", title="A", deadline=TODAY.isoformat()), _job(id="b", title="B")])
    assert _ids(psi.query_sitemap_jobs()) == ["a", "b"]
    monkeypatch.setattr(psi, "_server_today", lambda: TODAY + timedelta(days=1))
    assert _ids(psi.query_sitemap_jobs()) == ["b"]


def test_a_swap_during_the_list_build_is_served_next(live, monkeypatch):
    _swap([_job(id="old", title="Old")])
    real = psi.is_still_open
    done = []

    def swapping(job, *, server_today=None):
        if not done:
            done.append(1)
            _swap([_job(id="new", title="New")])  # would deadlock if the build held the index lock
        return real(job, server_today=server_today)

    monkeypatch.setattr(psi, "is_still_open", swapping)
    first = psi.query_sitemap_jobs()
    assert first["total"] == len(first["items"]) == 1
    assert _ids(psi.query_sitemap_jobs()) == ["new"]


def test_concurrent_requests_build_the_list_once(live, monkeypatch):
    _swap(_jobs(10))
    seen = _count_builds(monkeypatch, delay=0.002)
    start = threading.Barrier(8)
    answers: list[list[str]] = []

    def ask():
        start.wait()
        answers.append(_ids(psi.query_sitemap_jobs(offset=2, limit=4)))

    threads = [threading.Thread(target=ask) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert len(answers) == 8
    assert all(a == [f"job-{i:05d}" for i in range(2, 6)] for a in answers)
    assert seen["checks"] == 10


def test_a_caller_cannot_change_the_cached_list(live):
    _swap(_jobs(2))
    page = psi.query_sitemap_jobs()
    page["items"][0]["title"] = "changed"
    page["items"].clear()
    assert [i["title"] for i in psi.query_sitemap_jobs()["items"]] == ["T0", "T1"]


def test_the_pre_r4_website_paging_still_gets_every_job(live):
    """An older website walks next_offset from 0; the answer keeps exactly its old fields."""
    _swap(_jobs(23) + [_job(id="gone", title="Old", deadline="2026-12-01")])
    offset, ids = 0, []
    while offset is not None:
        page = psi.query_sitemap_jobs(offset=offset, limit=5)
        assert set(page) == {"items", "total", "offset", "limit", "next_offset", "source"}
        assert page["total"] == 23 and page["source"] == "index" and page["offset"] == offset
        ids += _ids(page)
        offset = page["next_offset"]
    assert ids == [f"job-{i:05d}" for i in range(23)]


def test_the_count_probe_and_a_range_past_the_end(live):
    """What the R-4 website asks: one item for the count, and a child that emptied meanwhile."""
    _swap(_jobs(7))
    probe = psi.query_sitemap_jobs(offset=0, limit=1)
    assert probe["total"] == 7 and _ids(probe) == ["job-00000"] and probe["next_offset"] == 1
    past = psi.query_sitemap_jobs(offset=10_000, limit=5_000)
    assert past == {"items": [], "total": 7, "offset": 10_000, "limit": 5_000,
                    "next_offset": None, "source": "index"}


def test_sitemap_revalidation_digest_covers_what_the_feed_serves(live, monkeypatch):
    """R-2's sitemap digest is over the same (id, title) list the ranged feed serves."""
    jobs = _jobs(12) + [_job(id="edge", title="Edge", deadline=TODAY.isoformat())]
    jobs[3]["title"] = ""
    _swap(jobs)
    served = []
    offset = 0
    while offset is not None:
        page = psi.query_sitemap_jobs(offset=offset, limit=5)
        served += [(i["id"], i["title"]) for i in page["items"]]
        offset = page["next_offset"]
    catalog = [{"path": "/org/a", "indexable": True}, {"path": "/org/b", "indexable": False}]
    expected = catalogue_targets._digest({"jobs": served, "landings": ["/org/a"]})
    assert catalogue_targets.sitemap_digest(psi.get_cached_index(), catalog) == expected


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
