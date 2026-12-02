"""Search-engine notify helpers (UX-24 PR 2)."""
from __future__ import annotations

import json

import httpx
import pytest

import app.search_indexing as indexing


@pytest.fixture(autouse=True)
def _reset_quota(monkeypatch):
    monkeypatch.setattr(indexing, "_google_day", None)
    monkeypatch.setattr(indexing, "_google_used", 0)
    monkeypatch.setattr(indexing, "_notify_busy", False)
    monkeypatch.setattr(indexing, "_notify_pending", [])


def test_urls_for_update_require_posted_on():
    rows = [
        {"id": "a", "title": "One", "posted_on": "2026-01-01"},
        {"id": "b", "title": "Two", "posted_on": None},
    ]
    urls = indexing._urls_for_update(rows)
    assert len(urls) == 1
    assert urls[0].endswith("/jobs/one-a")


def test_urls_for_delete_include_closed_without_posted_on():
    rows = [{"id": "c", "title": "Closed!", "posted_on": None}]
    urls = indexing._urls_for_delete(rows)
    assert urls == ["https://www.aidjobs.co/jobs/closed-c"]


def test_notify_noop_when_unconfigured(monkeypatch):
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_INDEXING_CREDENTIALS_JSON", raising=False)
    monkeypatch.delenv("GOOGLE_INDEXING_CREDENTIALS_FILE", raising=False)
    called = []
    monkeypatch.setattr(indexing, "_load_job_rows", lambda ids: called.append(ids) or [])
    indexing.notify_job_url_changes(updated_ids=["x"])
    assert called == []


def test_indexnow_posts_batches(monkeypatch):
    monkeypatch.setenv("INDEXNOW_KEY", "testkey")
    monkeypatch.delenv("GOOGLE_INDEXING_CREDENTIALS_JSON", raising=False)
    monkeypatch.delenv("GOOGLE_INDEXING_CREDENTIALS_FILE", raising=False)
    monkeypatch.setattr(
        indexing,
        "_load_job_rows",
        lambda ids: [
            {"id": i, "title": f"Job {i}", "posted_on": "2026-01-01"} for i in ids
        ],
    )
    posts = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            posts.append({"url": url, "json": json})
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", FakeClient)
    indexing.notify_job_url_changes(updated_ids=["1", "2"])
    assert len(posts) == 1
    body = posts[0]["json"]
    assert body["key"] == "testkey"
    assert body["host"] == "www.aidjobs.co"
    assert len(body["urlList"]) == 2


def test_google_publish_respects_daily_cap(monkeypatch):
    creds = {
        "type": "service_account",
        "client_email": "sa@example.iam.gserviceaccount.com",
        "private_key": "unused",
    }
    monkeypatch.setenv("GOOGLE_INDEXING_CREDENTIALS_JSON", json.dumps(creds))
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    monkeypatch.setattr(indexing, "_google_access_token", lambda info: "token")
    monkeypatch.setattr(indexing, "_google_day_budget", lambda: 1)
    consumed = []
    monkeypatch.setattr(indexing, "_consume_google_budget", lambda n: consumed.append(n))

    posts = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            posts.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", FakeClient)
    indexing._publish_google(
        ["https://www.aidjobs.co/jobs/a-1", "https://www.aidjobs.co/jobs/b-2"],
        "URL_UPDATED",
    )
    assert len(posts) == 1
    assert consumed == [1]


def test_schedule_notify_inline_without_loop(monkeypatch):
    monkeypatch.setenv("INDEXNOW_KEY", "k")
    seen = []

    def fake_notify(*, updated_ids=(), deleted_ids=()):
        seen.append((list(updated_ids), list(deleted_ids)))

    monkeypatch.setattr(indexing, "notify_job_url_changes", fake_notify)
    indexing.schedule_notify_after_finish(
        updated_ids=["u1"], deleted_ids=["d1"], succeeded=True
    )
    assert seen == [(["u1"], ["d1"])]
