"""Search-engine notify helpers (UX-24 PR 2; ledger W-66 durable Google queue)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

import app.search_indexing as indexing


@pytest.fixture(autouse=True)
def _reset_notify(monkeypatch):
    monkeypatch.setattr(indexing, "_notify_busy", False)
    monkeypatch.setattr(indexing, "_notify_pending", [])


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AIDJOBS_DATA_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def google_ready(monkeypatch):
    # Avoid embedding credential JSON in the test file (secret-guard).
    monkeypatch.setattr(
        indexing, "_google_credentials_info", lambda: {"client_email": "sa@example.com"}
    )
    monkeypatch.setattr(indexing, "_google_access_token", lambda info: "token")


def _state(data_dir: Path) -> dict:
    path = data_dir / indexing.STATE_FILENAME
    return json.loads(path.read_text(encoding="utf-8"))


class FakeClient:
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, json=None, headers=None):
        return httpx.Response(200, request=httpx.Request("POST", url))


def test_urls_for_update_need_a_markup_date():
    rows = [
        {"id": "a", "title": "One", "posted_on": "2026-01-01"},
        {"id": "b", "title": "Two", "posted_on": None, "first_seen_at": None, "created_at": None},
        {"id": "c", "title": "Three", "posted_on": None, "created_at": "2026-01-02"},
    ]
    urls = indexing._urls_for_update(rows)
    assert len(urls) == 2
    assert urls[0].endswith("/jobs/one-a")
    assert urls[1].endswith("/jobs/three-c")


def test_merge_queue_reopen_replaces_unsent_delete():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    queue = [
        {
            "url": "https://www.aidjobs.co/jobs/x-1",
            "type": "URL_DELETED",
            "at": now.isoformat(),
        }
    ]
    merged = indexing._merge_queue(
        queue,
        update_urls=["https://www.aidjobs.co/jobs/x-1"],
        delete_urls=[],
        now=now,
    )
    assert len(merged) == 1
    assert merged[0]["type"] == "URL_UPDATED"


def test_urls_for_delete_include_closed_without_posted_on():
    rows = [{"id": "c", "title": "Closed!", "posted_on": None}]
    urls = indexing._urls_for_delete(rows)
    assert urls == ["https://www.aidjobs.co/jobs/closed-c"]


def test_notify_noop_when_unconfigured(monkeypatch):
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_INDEXING_KEY_JSON", raising=False)
    monkeypatch.delenv("GOOGLE_INDEXING_KEY_FILE", raising=False)
    monkeypatch.setattr(indexing, "_google_credentials_info", lambda: None)
    called = []
    monkeypatch.setattr(indexing, "_load_job_rows", lambda ids: called.append(ids) or [])
    indexing.notify_job_url_changes(updated_ids=["x"])
    assert called == []


def test_indexnow_posts_batches(monkeypatch):
    monkeypatch.setenv("INDEXNOW_KEY", "testkey")
    monkeypatch.setattr(indexing, "_google_credentials_info", lambda: None)
    monkeypatch.setattr(
        indexing,
        "_load_job_rows",
        lambda ids: [{"id": i, "title": f"Job {i}", "posted_on": "2026-01-01"} for i in ids],
    )
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append({"url": url, "json": json})
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    indexing.notify_job_url_changes(updated_ids=["1", "2"])
    assert len(posts) == 1
    body = posts[0]["json"]
    assert body["key"] == "testkey"
    assert body["host"] == "www.aidjobs.co"
    assert len(body["urlList"]) == 2


def test_google_publish_respects_daily_cap(monkeypatch, data_dir, google_ready):
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    monkeypatch.setattr(indexing, "_pacific_today", lambda: date(2026, 12, 15))
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    indexing._save_state(
        data_dir / indexing.STATE_FILENAME,
        {"version": 1, "pacific_day": "2026-12-15", "used": 199, "queue": []},
    )
    indexing._enqueue_and_drain_google(
        update_urls=[
            "https://www.aidjobs.co/jobs/a-1",
            "https://www.aidjobs.co/jobs/b-2",
        ]
    )
    assert len(posts) == 1
    state = _state(data_dir)
    assert state["used"] == 200
    assert len(state["queue"]) == 1
    assert state["queue"][0]["url"].endswith("/jobs/b-2")


def test_google_fail_closed_without_data_dir(monkeypatch, google_ready):
    monkeypatch.delenv("AIDJOBS_DATA_DIR", raising=False)
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    indexing._enqueue_and_drain_google(update_urls=["https://www.aidjobs.co/jobs/a-1"])
    assert posts == []


def test_google_fail_closed_when_data_dir_is_a_file(monkeypatch, tmp_path, google_ready):
    not_a_dir = tmp_path / "not-a-dir"
    not_a_dir.write_text("x", encoding="utf-8")
    monkeypatch.setenv("AIDJOBS_DATA_DIR", str(not_a_dir))
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    indexing._enqueue_and_drain_google(update_urls=["https://www.aidjobs.co/jobs/a-1"])
    assert posts == []


def test_deletes_before_updates_and_reopen_replaces_same_url_delete(
    monkeypatch, data_dir, google_ready
):
    monkeypatch.setattr(indexing, "_pacific_today", lambda: date(2026, 12, 15))
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    same = "https://www.aidjobs.co/jobs/same-1"
    indexing._enqueue_and_drain_google(
        update_urls=[same, "https://www.aidjobs.co/jobs/new-2"],
        delete_urls=[same, "https://www.aidjobs.co/jobs/gone-3"],
    )
    types = [p["type"] for p in posts]
    urls = [p["url"] for p in posts]
    # Deletes drain first; same-url update replaces the unsent delete (D-7 unsuppress).
    assert types[0] == "URL_DELETED"
    assert types.count("URL_DELETED") == 1
    assert "https://www.aidjobs.co/jobs/gone-3" in urls
    assert types.count("URL_UPDATED") == 2
    assert same in urls
    assert "https://www.aidjobs.co/jobs/new-2" in urls
    assert _state(data_dir)["queue"] == []


@pytest.mark.parametrize("status", [403, 429])
def test_quota_response_queues_remaining(monkeypatch, data_dir, google_ready, status):
    monkeypatch.setattr(indexing, "_pacific_today", lambda: date(2026, 12, 15))
    calls = {"n": 0}

    class SometimesQuota(FakeClient):
        def post(self, url, json=None, headers=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return httpx.Response(200, request=httpx.Request("POST", url))
            return httpx.Response(status, request=httpx.Request("POST", url), text="quota")

    monkeypatch.setattr(indexing.httpx, "Client", SometimesQuota)
    indexing._enqueue_and_drain_google(
        delete_urls=[
            "https://www.aidjobs.co/jobs/a-1",
            "https://www.aidjobs.co/jobs/b-2",
            "https://www.aidjobs.co/jobs/c-3",
        ]
    )
    state = _state(data_dir)
    assert state["used"] == indexing.GOOGLE_DAILY_PUBLISH_CAP
    assert [q["url"] for q in state["queue"]] == [
        "https://www.aidjobs.co/jobs/b-2",
        "https://www.aidjobs.co/jobs/c-3",
    ]


def test_newest_update_is_sent_when_budget_is_one(monkeypatch, data_dir, google_ready):
    monkeypatch.setattr(indexing, "_pacific_today", lambda: date(2026, 12, 15))
    # The queued updates must stay younger than UPDATE_MAX_AGE whatever today is.
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(indexing, "_utc_now", lambda: now)
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    indexing._save_state(
        data_dir / indexing.STATE_FILENAME,
        {
            "version": 1,
            "pacific_day": "2026-12-15",
            "used": 199,
            "queue": [
                {
                    "url": "https://www.aidjobs.co/jobs/older-1",
                    "type": "URL_UPDATED",
                    "at": "2026-12-15T01:00:00+00:00",
                },
                {
                    "url": "https://www.aidjobs.co/jobs/newer-2",
                    "type": "URL_UPDATED",
                    "at": "2026-12-15T08:00:00+00:00",
                },
            ],
        },
    )
    indexing._enqueue_and_drain_google()
    assert [p["url"] for p in posts] == ["https://www.aidjobs.co/jobs/newer-2"]
    assert [q["url"] for q in _state(data_dir)["queue"]] == ["https://www.aidjobs.co/jobs/older-1"]


def test_queue_survives_restart_and_drains_on_new_pacific_day(monkeypatch, data_dir, google_ready):
    monkeypatch.setattr(indexing, "_pacific_today", lambda: date(2026, 12, 15))
    indexing._save_state(
        data_dir / indexing.STATE_FILENAME,
        {
            "version": 1,
            "pacific_day": "2026-12-15",
            "used": 200,
            "queue": [
                {
                    "url": "https://www.aidjobs.co/jobs/held-1",
                    "type": "URL_DELETED",
                    "at": "2026-12-15T01:00:00+00:00",
                }
            ],
        },
    )
    indexing._enqueue_and_drain_google()
    assert len(_state(data_dir)["queue"]) == 1

    monkeypatch.setattr(indexing, "_pacific_today", lambda: date(2026, 12, 16))
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    indexing._enqueue_and_drain_google()
    assert len(posts) == 1
    assert posts[0]["type"] == "URL_DELETED"
    state = _state(data_dir)
    assert state["pacific_day"] == "2026-12-16"
    assert state["used"] == 1
    assert state["queue"] == []


def test_stale_updates_are_dropped(monkeypatch, data_dir, google_ready):
    monkeypatch.setattr(indexing, "_pacific_today", lambda: date(2026, 12, 15))
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(indexing, "_utc_now", lambda: now)
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    indexing._save_state(
        data_dir / indexing.STATE_FILENAME,
        {
            "version": 1,
            "pacific_day": "2026-12-15",
            "used": 0,
            "queue": [
                {
                    "url": "https://www.aidjobs.co/jobs/old-1",
                    "type": "URL_UPDATED",
                    "at": (now - timedelta(days=8)).isoformat(),
                },
                {
                    "url": "https://www.aidjobs.co/jobs/fresh-2",
                    "type": "URL_UPDATED",
                    "at": now.isoformat(),
                },
            ],
        },
    )
    indexing._enqueue_and_drain_google()
    assert [p["url"] for p in posts] == ["https://www.aidjobs.co/jobs/fresh-2"]
    assert _state(data_dir)["queue"] == []


def test_indexnow_still_runs_when_google_fail_closed(monkeypatch, google_ready):
    monkeypatch.setenv("INDEXNOW_KEY", "testkey")
    monkeypatch.delenv("AIDJOBS_DATA_DIR", raising=False)
    monkeypatch.setattr(
        indexing,
        "_load_job_rows",
        lambda ids: [{"id": "1", "title": "One", "posted_on": "2026-01-01"}],
    )
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append(url)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    indexing.notify_job_url_changes(updated_ids=["1"])
    assert indexing.INDEXNOW_ENDPOINT in posts
    assert indexing.GOOGLE_PUBLISH_URL not in posts


def test_schedule_notify_inline_without_loop(monkeypatch):
    monkeypatch.setenv("INDEXNOW_KEY", "k")
    seen = []

    def fake_notify(*, updated_ids=(), deleted_ids=()):
        seen.append((list(updated_ids), list(deleted_ids)))

    monkeypatch.setattr(indexing, "notify_job_url_changes", fake_notify)
    indexing.schedule_notify_after_finish(updated_ids=["u1"], deleted_ids=["d1"], succeeded=True)
    assert seen == [(["u1"], ["d1"])]
