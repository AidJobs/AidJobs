"""Search-engine notify helpers (UX-24 PR 2; ledger W-66 durable Google queue).

S-2: the Google state file is locked across processes (the lock-file tests near the end).
S-6: delete notices expire and are capped, both id lists share one connection, and the access
token is reused (the tests at the end)."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

import app.search_indexing as indexing

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _reset_notify(monkeypatch):
    monkeypatch.setattr(indexing, "_notify_busy", False)
    monkeypatch.setattr(indexing, "_notify_pending", [])
    monkeypatch.setattr(indexing, "_token_cache", None)
    # Queue ages are measured against a fixed clock; a test may still override it.
    # _pacific_today stays real: the cross-process test relies on the actual Pacific day.
    monkeypatch.setattr(indexing, "_utc_now", lambda: NOW)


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
    monkeypatch.setattr(
        indexing, "_load_job_rows", lambda upd, dele: called.append(upd) or ([], [])
    )
    indexing.notify_job_url_changes(updated_ids=["x"])
    assert called == []


def test_indexnow_posts_batches(monkeypatch):
    monkeypatch.setenv("INDEXNOW_KEY", "testkey")
    monkeypatch.setattr(indexing, "_google_credentials_info", lambda: None)
    monkeypatch.setattr(
        indexing,
        "_load_job_rows",
        lambda upd, dele: (
            [{"id": i, "title": f"Job {i}", "posted_on": "2026-01-01"} for i in upd],
            [],
        ),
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
        lambda upd, dele: ([{"id": "1", "title": "One", "posted_on": "2026-01-01"}], []),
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


# --- S-2: one writer at a time across processes ------------------------------------------------

# Each child queues its own URL_DELETED notices through the real code; the day's quota is full,
# so nothing is sent and every call is one locked read, merge and write of the state file.
_WRITER = r"""
import sys, time
from pathlib import Path
import app.search_indexing as si
si._google_credentials_info = lambda: {"client_email": "sa@example.com"}
si._google_access_token = lambda info: None
name, count, go = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])
while not go.exists():
    time.sleep(0.002)
for i in range(count):
    si._enqueue_and_drain_google(delete_urls=[f"https://www.aidjobs.co/jobs/{name}-{i}"])
"""


def _lock_path(data_dir: Path) -> Path:
    return data_dir / (indexing.STATE_FILENAME + ".lock")


def test_two_processes_writing_the_state_file_lose_no_notice(data_dir, tmp_path):
    path = data_dir / indexing.STATE_FILENAME
    day = indexing._pacific_today().isoformat()
    indexing._save_state(path, {"version": 1, "pacific_day": day, "used": 200, "queue": []})
    go = tmp_path / "go"
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("GOOGLE_INDEXING", "INDEXNOW"))}
    env.update(AIDJOBS_DATA_DIR=str(data_dir), PYTHONPATH=str(BACKEND))
    writers, count = ("a", "b", "c"), 60
    # Files, not pipes: a child blocked on a full pipe would stall with the lock held.
    logs = [tmp_path / f"{name}.log" for name in writers]
    children = []
    for name, log in zip(writers, logs):
        with log.open("w", encoding="utf-8") as err:
            children.append(subprocess.Popen(
                [sys.executable, "-c", _WRITER, name, str(count), str(go)],
                cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=err))
    time.sleep(1.0)  # let every child import and wait at the start line
    go.write_text("go", encoding="utf-8")
    for child in children:
        child.wait(timeout=120)
    errors = [log.read_text(encoding="utf-8") for log in logs]
    assert [child.returncode for child in children] == [0, 0, 0], errors
    assert not [e for e in errors if "could not write Google state file" in e], errors
    queued = {item["url"] for item in _state(data_dir)["queue"]}
    expected = {f"https://www.aidjobs.co/jobs/{n}-{i}" for n in writers for i in range(count)}
    assert queued == expected
    assert _state(data_dir)["used"] == 200 or _state(data_dir)["pacific_day"] != day
    leftovers = [p.name for p in data_dir.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_the_state_lock_is_exclusive_and_waits_only_as_long_as_asked(data_dir):
    path = data_dir / indexing.STATE_FILENAME
    holding, release, outcome = threading.Event(), threading.Event(), {}

    def holder():
        with indexing._state_file_lock(path):
            holding.set()
            release.wait(5)

    thread = threading.Thread(target=holder)
    thread.start()
    assert holding.wait(5)
    started = time.monotonic()
    with pytest.raises(indexing.StateFileBusy):
        with indexing._state_file_lock(path, timeout=0.2):
            outcome["entered"] = True
    waited = time.monotonic() - started
    assert "entered" not in outcome
    assert 0.15 <= waited < 2.0
    release.set()
    thread.join(5)
    with indexing._state_file_lock(path, timeout=0.2):  # free again once released
        outcome["after"] = True
    assert outcome == {"after": True}
    assert _lock_path(data_dir).is_file()  # the lock file is kept; the state file is replaced


def test_a_second_writer_waits_for_the_first_and_then_goes_ahead(data_dir):
    path = data_dir / indexing.STATE_FILENAME
    order = []
    holding = threading.Event()

    def first():
        with indexing._state_file_lock(path):
            holding.set()
            time.sleep(0.2)
            order.append("first done")

    thread = threading.Thread(target=first)
    thread.start()
    assert holding.wait(5)
    with indexing._state_file_lock(path, timeout=5):
        order.append("second in")
    thread.join(5)
    assert order == ["first done", "second in"]


def test_a_busy_state_file_skips_google_this_time_and_writes_nothing(
    monkeypatch, data_dir, google_ready, caplog
):
    path = data_dir / indexing.STATE_FILENAME
    day = indexing._pacific_today().isoformat()
    indexing._save_state(path, {"version": 1, "pacific_day": day, "used": 0, "queue": []})
    before = path.read_bytes()
    monkeypatch.setattr(indexing, "STATE_LOCK_TIMEOUT_S", 0.1)
    monkeypatch.setattr(indexing.httpx, "Client", lambda *a, **k: pytest.fail("sent"))
    holding, release = threading.Event(), threading.Event()

    def holder():
        with indexing._state_file_lock(path):
            holding.set()
            release.wait(5)

    thread = threading.Thread(target=holder)
    thread.start()
    assert holding.wait(5)
    caplog.set_level(logging.WARNING, logger="app.search_indexing")
    try:
        indexing._enqueue_and_drain_google(delete_urls=["https://www.aidjobs.co/jobs/x-1"])
    finally:
        release.set()
        thread.join(5)
    assert path.read_bytes() == before
    messages = [r.getMessage() for r in caplog.records]
    assert any("state file busy" in m for m in messages), messages
    assert not [r for r in caplog.records if r.exc_info]


def test_waiting_for_the_file_lock_never_holds_the_in_process_lock(data_dir, google_ready):
    """The event loop takes _lock in schedule_notify_after_finish; a worker waiting for another
    process must not hold it meanwhile, or every request would stall behind that process."""
    path = data_dir / indexing.STATE_FILENAME
    day = indexing._pacific_today().isoformat()
    indexing._save_state(path, {"version": 1, "pacific_day": day, "used": 200, "queue": []})
    holding, release = threading.Event(), threading.Event()

    def holder():
        with indexing._state_file_lock(path):
            holding.set()
            release.wait(5)

    outside = threading.Thread(target=holder)
    outside.start()
    assert holding.wait(5)
    worker = threading.Thread(
        target=indexing._enqueue_and_drain_google,
        kwargs={"delete_urls": ["https://www.aidjobs.co/jobs/x-1"]},
    )
    worker.start()
    time.sleep(0.2)  # the worker is now waiting for the file lock
    try:
        assert worker.is_alive()
        assert indexing._lock.acquire(timeout=1.0)
        indexing._lock.release()
    finally:
        release.set()
        outside.join(5)
        worker.join(10)
    assert not worker.is_alive()
    assert [i["url"] for i in _state(data_dir)["queue"]] == ["https://www.aidjobs.co/jobs/x-1"]


def test_writing_the_state_file_never_holds_the_in_process_lock(
    monkeypatch, data_dir, google_ready
):
    """schedule_notify_after_finish takes _lock on the event loop, so reading and writing the
    state file must not hold it: only the file lock serialises the writers."""
    path = data_dir / indexing.STATE_FILENAME
    day = indexing._pacific_today().isoformat()
    indexing._save_state(path, {"version": 1, "pacific_day": day, "used": 200, "queue": []})
    writing, release = threading.Event(), threading.Event()
    real_save = indexing._save_state

    def slow_save(target, state):
        writing.set()
        release.wait(5)  # a slow disk
        real_save(target, state)

    monkeypatch.setattr(indexing, "_save_state", slow_save)
    worker = threading.Thread(
        target=indexing._enqueue_and_drain_google,
        kwargs={"delete_urls": ["https://www.aidjobs.co/jobs/x-2"]},
    )
    worker.start()
    try:
        assert writing.wait(5)
        assert indexing._lock.acquire(timeout=0.5)
        indexing._lock.release()
    finally:
        release.set()
        worker.join(10)
    assert [i["url"] for i in _state(data_dir)["queue"]] == ["https://www.aidjobs.co/jobs/x-2"]


def test_threads_writing_the_state_file_take_turns_on_the_file_lock_alone(
    data_dir, google_ready, caplog
):
    """Each call opens its own lock file handle, so threads exclude each other as processes do."""
    path = data_dir / indexing.STATE_FILENAME
    day = indexing._pacific_today().isoformat()
    indexing._save_state(path, {"version": 1, "pacific_day": day, "used": 200, "queue": []})
    caplog.set_level(logging.WARNING)

    def writer(name):
        for i in range(25):
            indexing._enqueue_and_drain_google(
                delete_urls=[f"https://www.aidjobs.co/jobs/{name}-{i}"])

    threads = [threading.Thread(target=writer, args=(f"t{n}",)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    queued = {item["url"] for item in _state(data_dir)["queue"]}
    assert queued == {f"https://www.aidjobs.co/jobs/t{n}-{i}" for n in range(4) for i in range(25)}
    assert not [r for r in caplog.records if "could not write" in r.getMessage()
                or "busy" in r.getMessage()]


@pytest.mark.skipif(os.name != "posix", reason="Windows' byte-range lock keeps read-write")
def test_the_lock_file_is_opened_read_only_where_flock_allows(monkeypatch, data_dir):
    seen = []
    real_open = os.open

    def recording(target, flags, *args, **kwargs):
        if str(target).endswith(".lock"):
            seen.append(flags)
        return real_open(target, flags, *args, **kwargs)

    monkeypatch.setattr(indexing.os, "open", recording)
    with indexing._state_file_lock(data_dir / indexing.STATE_FILENAME):
        pass
    assert seen and seen[0] & os.O_ACCMODE == os.O_RDONLY


def test_a_failed_write_keeps_the_old_state_and_leaves_no_temp_file(monkeypatch, data_dir):
    path = data_dir / indexing.STATE_FILENAME
    old = {"version": 1, "pacific_day": "2026-12-27", "used": 7, "queue": []}
    indexing._save_state(path, old)

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(indexing.os, "replace", broken_replace)
    with pytest.raises(OSError):
        indexing._save_state(path, {**old, "used": 8})
    monkeypatch.undo()
    assert _state(data_dir) == old
    assert sorted(p.name for p in data_dir.iterdir()) == [indexing.STATE_FILENAME]


def test_each_write_uses_its_own_temp_file_beside_the_state_file(monkeypatch, data_dir):
    path = data_dir / indexing.STATE_FILENAME
    temps = []
    real_replace = os.replace

    def recording(src, dst):
        temps.append(Path(src))
        assert Path(dst) == path
        assert json.loads(Path(src).read_text(encoding="utf-8"))["version"] == 1
        real_replace(src, dst)

    monkeypatch.setattr(indexing.os, "replace", recording)
    for used in (1, 2):
        indexing._save_state(
            path, {"version": 1, "pacific_day": "2026-12-27", "used": used, "queue": []}
        )
    assert len(set(temps)) == 2
    assert all(t.parent == data_dir and t.name.endswith(".tmp") for t in temps)
    assert _state(data_dir)["used"] == 2


@pytest.mark.skipif(os.name != "posix", reason="Windows cannot open a directory to flush it")
def test_the_directory_is_flushed_after_the_state_file_is_replaced(monkeypatch, data_dir):
    events, dir_fds = [], set()
    real_open, real_fsync, real_replace = os.open, os.fsync, os.replace

    def rec_open(target, flags, *args, **kwargs):
        fd = real_open(target, flags, *args, **kwargs)
        if Path(target) == data_dir:
            dir_fds.add(fd)
        return fd

    def rec_fsync(fd):
        events.append("dir" if fd in dir_fds else "file")
        real_fsync(fd)

    def rec_replace(src, dst):
        events.append("replace")
        real_replace(src, dst)

    monkeypatch.setattr(indexing.os, "open", rec_open)
    monkeypatch.setattr(indexing.os, "fsync", rec_fsync)
    monkeypatch.setattr(indexing.os, "replace", rec_replace)
    indexing._save_state(
        data_dir / indexing.STATE_FILENAME,
        {"version": 1, "pacific_day": "2026-12-27", "used": 0, "queue": []},
    )
    assert events == ["file", "replace", "dir"]


# --- S-6: delete notices expire and are capped; one connection; the access token is reused ------

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
INFO = {"client_email": "sa@example.com"}


def _delete(name, at):
    return {"url": f"https://www.aidjobs.co/jobs/{name}", "type": "URL_DELETED", "at": at}


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(indexing, "_pacific_today", lambda: date(2026, 12, 20))
    monkeypatch.setattr(indexing, "_utc_now", lambda: NOW)
    return NOW


def _capture_posts(monkeypatch):
    posts = []

    class Capturing(FakeClient):
        def post(self, url, json=None, headers=None):
            posts.append({**json, "auth": (headers or {}).get("Authorization")})
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Capturing)
    return posts


def test_delete_notices_older_than_the_limit_expire_and_are_not_sent(
    monkeypatch, data_dir, google_ready, clock, caplog
):
    posts = _capture_posts(monkeypatch)
    old = (NOW - indexing.DELETE_MAX_AGE - timedelta(hours=1)).isoformat()
    fresh = (NOW - indexing.DELETE_MAX_AGE + timedelta(hours=1)).isoformat()
    indexing._save_state(data_dir / indexing.STATE_FILENAME, {
        "version": 1, "pacific_day": "2026-12-20", "used": 0,
        "queue": [_delete("old-1", old), _delete("fresh-2", fresh)],
    })
    caplog.set_level(logging.INFO, logger="app.search_indexing")
    indexing._enqueue_and_drain_google()
    assert [p["url"] for p in posts] == ["https://www.aidjobs.co/jobs/fresh-2"]
    assert _state(data_dir)["queue"] == []
    assert indexing.DELETE_MAX_AGE == timedelta(days=14)
    messages = [r.getMessage() for r in caplog.records]
    assert any("dropped 1 Google delete notice(s)" in m and "1 older than 14 days" in m
               for m in messages), messages


def test_delete_notices_over_the_cap_drop_the_oldest_and_updates_do_not_count(
    monkeypatch, clock
):
    monkeypatch.setattr(indexing, "DELETE_QUEUE_CAP", 3)
    # Newest first in the file: the cap goes by age, not by position.
    queue = [_delete(f"d-{i}", (NOW - timedelta(hours=i)).isoformat()) for i in range(5)]
    queue.append({"url": "https://www.aidjobs.co/jobs/u-1", "type": "URL_UPDATED",
                  "at": (NOW - timedelta(days=30)).isoformat()})
    queue.append({"url": "https://www.aidjobs.co/jobs/u-2", "type": "URL_UPDATED",
                  "at": NOW.isoformat()})
    merged = indexing._merge_queue(
        queue, update_urls=[], delete_urls=["https://www.aidjobs.co/jobs/d-new"], now=NOW)
    deletes = sorted(i["url"].rsplit("/", 1)[1] for i in merged if i["type"] == "URL_DELETED")
    updates = [i["url"].rsplit("/", 1)[1] for i in merged if i["type"] == "URL_UPDATED"]
    assert deletes == ["d-0", "d-1", "d-new"]
    assert updates == ["u-2"]  # the 30-day-old update expired as before (seven days)


def test_the_cap_is_three_days_of_quota_and_ties_go_by_url(monkeypatch, clock):
    assert indexing.DELETE_QUEUE_CAP == 3 * indexing.GOOGLE_DAILY_PUBLISH_CAP
    monkeypatch.setattr(indexing, "DELETE_QUEUE_CAP", 2)
    same = NOW.isoformat()
    merged = indexing._merge_queue(
        [_delete("c", same), _delete("a", same), _delete("b", same)],
        update_urls=[], delete_urls=[], now=NOW)
    assert sorted(i["url"].rsplit("/", 1)[1] for i in merged) == ["b", "c"]


def test_a_delete_queued_again_keeps_its_first_time_and_still_expires(clock):
    first = (NOW - timedelta(days=10)).isoformat()
    url = "https://www.aidjobs.co/jobs/again-1"
    merged = indexing._merge_queue([_delete("again-1", first)], update_urls=[],
                                   delete_urls=[url], now=NOW)
    assert merged == [{"url": url, "type": "URL_DELETED", "at": first}]
    later = NOW + timedelta(days=5)
    assert indexing._merge_queue(merged, update_urls=[], delete_urls=[url], now=later) == []
    # A reopen still replaces it, and a later delete then starts afresh.
    reopened = indexing._merge_queue(merged, update_urls=[url], delete_urls=[], now=NOW)
    assert reopened[0]["type"] == "URL_UPDATED"
    closed = indexing._merge_queue(reopened, update_urls=[], delete_urls=[url], now=NOW)
    assert closed == [{"url": url, "type": "URL_DELETED", "at": NOW.isoformat()}]


def test_capped_deletes_respect_the_daily_quota_and_a_full_day_asks_for_no_token(
    monkeypatch, data_dir, google_ready, clock
):
    monkeypatch.setattr(indexing, "DELETE_QUEUE_CAP", 4)
    posts = _capture_posts(monkeypatch)
    tokens = []
    monkeypatch.setattr(indexing, "_google_access_token", lambda info: tokens.append(1) or "t")
    path = data_dir / indexing.STATE_FILENAME
    indexing._save_state(path, {
        "version": 1, "pacific_day": "2026-12-20", "used": 198,
        "queue": [_delete(f"d-{i}", (NOW - timedelta(hours=10 - i)).isoformat())
                  for i in range(6)],
    })
    indexing._enqueue_and_drain_google()
    # d-0 and d-1 are the oldest two over the cap of four; of the rest, the oldest go first.
    assert [p["url"].rsplit("/", 1)[1] for p in posts] == ["d-2", "d-3"]
    state = _state(data_dir)
    assert state["used"] == indexing.GOOGLE_DAILY_PUBLISH_CAP
    assert [i["url"].rsplit("/", 1)[1] for i in state["queue"]] == ["d-4", "d-5"]

    indexing._enqueue_and_drain_google(delete_urls=["https://www.aidjobs.co/jobs/d-6"])
    assert len(posts) == 2 and len(tokens) == 1
    assert len(_state(data_dir)["queue"]) == 3


def test_an_old_state_file_of_production_size_loads_and_is_rewritten(
    monkeypatch, data_dir, google_ready, clock
):
    path = data_dir / indexing.STATE_FILENAME
    queue: list = []
    for i in range(230):
        at = NOW - timedelta(days=i % 30, minutes=i)
        queue.append(_delete(f"a-closed-job-title-for-a-programme-{i}-"
                             f"1c0a7d2e-5b6f-4c3d-9e8f-{i:012d}", at.isoformat()))
    queue += [
        {"url": "https://www.aidjobs.co/jobs/no-at", "type": "URL_DELETED"},
        _delete("bad-at", "yesterday"),
        {"url": "https://www.aidjobs.co/jobs/upd", "type": "URL_UPDATED", "at": NOW.isoformat()},
        {"type": "URL_DELETED", "at": NOW.isoformat()},
        "junk",
    ]
    raw = json.dumps({"version": 1, "pacific_day": "2026-12-19", "used": 200, "queue": queue},
                     separators=(",", ":"))
    assert 30_000 < len(raw.encode()) < 60_000  # production's file is about 38 KB
    path.write_text(raw, encoding="utf-8")
    monkeypatch.setattr(indexing, "_google_access_token", lambda info: None)  # send nothing

    indexing._enqueue_and_drain_google()

    state = _state(data_dir)
    assert (state["version"], state["pacific_day"], state["used"]) == (1, "2026-12-20", 0)
    cutoff = NOW - indexing.DELETE_MAX_AGE
    expected = {
        i["url"] for i in queue[:230] if datetime.fromisoformat(i["at"]) >= cutoff
    } | {"https://www.aidjobs.co/jobs/no-at", "https://www.aidjobs.co/jobs/bad-at",
         "https://www.aidjobs.co/jobs/upd"}
    assert 100 < len(expected) < 233
    assert {i["url"] for i in state["queue"]} == expected
    stamped = {i["url"].rsplit("/", 1)[1]: i["at"] for i in state["queue"]
               if i["url"].endswith(("/no-at", "/bad-at"))}
    assert stamped == {"no-at": NOW.isoformat(), "bad-at": NOW.isoformat()}
    assert [p.name for p in data_dir.iterdir() if p.name.endswith(".tmp")] == []

    # A notice with no usable date ages from the day it was first read, so it expires too.
    later = NOW + indexing.DELETE_MAX_AGE + timedelta(days=1)
    monkeypatch.setattr(indexing, "_utc_now", lambda: later)
    indexing._enqueue_and_drain_google()
    assert not [i for i in _state(data_dir)["queue"]
                if i["url"].endswith(("/no-at", "/bad-at"))]


def test_expiry_and_cap_run_inside_the_state_file_lock(monkeypatch, data_dir, google_ready, clock):
    _capture_posts(monkeypatch)
    held = {"n": 0}
    seen = []
    real_lock, real_merge = indexing._state_file_lock, indexing._merge_queue

    @contextlib.contextmanager
    def tracking(path, timeout=None):
        with real_lock(path, timeout):
            held["n"] += 1
            try:
                yield
            finally:
                held["n"] -= 1

    def merge(*args, **kwargs):
        seen.append(held["n"])
        return real_merge(*args, **kwargs)

    monkeypatch.setattr(indexing, "_state_file_lock", tracking)
    monkeypatch.setattr(indexing, "_merge_queue", merge)
    indexing._enqueue_and_drain_google(delete_urls=["https://www.aidjobs.co/jobs/x-1"])
    assert seen == [1]
    assert (data_dir / (indexing.STATE_FILENAME + ".lock")).is_file()


class _FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.ids: list = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.conn.queries.append((sql, params))
        self.ids = list(params[0])

    def fetchall(self):
        return [dict(r) for r in self.conn.rows if r["id"] in self.ids]


class _FakeConn:
    def __init__(self, rows):
        self.rows, self.queries, self.closed = rows, [], False

    def cursor(self, cursor_factory=None):
        return _FakeCursor(self)

    def close(self):
        self.closed = True


class _Conns(list):
    """The (connection, connect kwargs) pairs opened, and whether the D-7 columns exist."""

    d7: bool


OPEN_ID = "11111111-1111-4111-8111-111111111111"
CLOSED_ID = "22222222-2222-4222-8222-222222222222"
BOTH_ID = "33333333-3333-4333-8333-333333333333"


@pytest.fixture(params=[True, False], ids=["d7-columns", "no-d7-columns"])
def fake_db(request, monkeypatch):
    import psycopg2

    import contracts.d7
    from app.db_config import db_config

    rows = [
        {"id": OPEN_ID, "title": "Open", "posted_on": "2026-12-01",
         "first_seen_at": None, "created_at": None},
        {"id": CLOSED_ID, "title": "Closed", "posted_on": None,
         "first_seen_at": None, "created_at": None},
        {"id": BOTH_ID, "title": "Both", "posted_on": "2026-12-02",
         "first_seen_at": None, "created_at": None},
    ]
    conns = _Conns()

    def connect(*args, **kwargs):
        conn = _FakeConn(rows)
        conns.append((conn, kwargs))
        return conn

    monkeypatch.setattr(psycopg2, "connect", connect)
    monkeypatch.setattr(db_config, "get_connection_params", lambda: {"host": "db.invalid"})
    monkeypatch.setattr(contracts.d7, "d7_columns_ready", lambda cur: request.param)
    conns.d7 = request.param
    return conns


def test_both_id_lists_are_read_over_one_connection_and_one_query(fake_db, caplog):
    caplog.set_level(logging.WARNING, logger="app.search_indexing")
    updated, deleted = indexing._load_job_rows(
        [OPEN_ID, BOTH_ID.upper(), "not-a-uuid"],
        [CLOSED_ID, BOTH_ID, OPEN_ID.replace("-", "")])
    assert len(fake_db) == 1
    conn, kwargs = fake_db[0]
    assert conn.closed and kwargs["connect_timeout"] == 5
    assert len(conn.queries) == 1
    sql, params = conn.queries[0]
    assert "::uuid[]" in sql
    assert ("first_seen_at" in sql) is fake_db.d7
    assert sorted(params[0]) == sorted([OPEN_ID, BOTH_ID, CLOSED_ID])
    assert [r["id"] for r in updated] == [OPEN_ID, BOTH_ID]
    assert [r["id"] for r in deleted] == [OPEN_ID, CLOSED_ID, BOTH_ID]
    assert any("skipped 1 job id(s) that are not UUIDs" in r.getMessage()
               for r in caplog.records)


def test_no_ids_open_no_connection(fake_db):
    assert indexing._load_job_rows([], []) == ([], [])
    assert fake_db == []


def test_notify_with_both_lists_opens_one_connection(monkeypatch, fake_db):
    monkeypatch.setenv("INDEXNOW_KEY", "testkey")
    monkeypatch.setattr(indexing, "_google_credentials_info", lambda: None)
    posts = _capture_posts(monkeypatch)
    indexing.notify_job_url_changes(updated_ids=[OPEN_ID], deleted_ids=[CLOSED_ID])
    assert len(fake_db) == 1
    urls = [u for p in posts for u in p["urlList"]]
    assert urls == [f"https://www.aidjobs.co/jobs/open-{OPEN_ID}",
                    f"https://www.aidjobs.co/jobs/closed-{CLOSED_ID}"]


def test_the_one_connection_goes_through_the_db_connect_wrapper(monkeypatch, fake_db):
    import psycopg2

    from app import db_connect

    monkeypatch.setenv(db_connect.POOL_SWITCH, "0")
    monkeypatch.setattr(psycopg2, "connect", db_connect.wrap(psycopg2.connect))
    indexing._load_job_rows([OPEN_ID], [CLOSED_ID])
    assert len(fake_db) == 1
    assert fake_db[0][1]["connection_factory"] is db_connect.RollbackOnCloseConnection


@pytest.fixture
def token_clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(indexing, "_monotonic", lambda: now["t"])
    return now


def _counting_fetch(monkeypatch, expires_in=3599, delay=0.0, fail_first=False):
    calls = []

    def fetch(info):
        calls.append(info["client_email"])
        if delay:
            time.sleep(delay)
        if fail_first and len(calls) == 1:
            return None
        return f"tok-{len(calls)}", expires_in

    monkeypatch.setattr(indexing, "_fetch_google_access_token", fetch)
    return calls


def test_the_access_token_is_reused_for_about_55_minutes_then_refreshed(
    monkeypatch, token_clock
):
    calls = _counting_fetch(monkeypatch)
    assert indexing._google_access_token(INFO) == "tok-1"
    token_clock["t"] += 54 * 60
    assert indexing._google_access_token(INFO) == "tok-1"
    token_clock["t"] += 2 * 60  # 56 minutes after the first request
    assert indexing._google_access_token(INFO) == "tok-2"
    assert len(calls) == 2
    assert indexing.TOKEN_REUSE_S == 55 * 60


def test_a_short_lived_token_is_refreshed_before_google_expires_it(monkeypatch, token_clock):
    calls = _counting_fetch(monkeypatch, expires_in=600)
    assert indexing._google_access_token(INFO) == "tok-1"
    token_clock["t"] += 600 - indexing.TOKEN_EXPIRY_MARGIN_S - 1
    assert indexing._google_access_token(INFO) == "tok-1"
    token_clock["t"] += 2
    assert indexing._google_access_token(INFO) == "tok-2"
    assert len(calls) == 2


def test_a_failed_token_request_is_not_cached(monkeypatch, token_clock):
    calls = _counting_fetch(monkeypatch, fail_first=True)
    assert indexing._google_access_token(INFO) is None
    assert indexing._google_access_token(INFO) == "tok-2"
    assert indexing._google_access_token(INFO) == "tok-2"
    assert len(calls) == 2


def test_a_token_google_says_has_expired_is_not_cached(monkeypatch, token_clock):
    calls = _counting_fetch(monkeypatch, expires_in=0)
    assert indexing._google_access_token(INFO) == "tok-1"
    assert indexing._google_access_token(INFO) == "tok-2"
    assert len(calls) == 2


def test_other_credentials_get_their_own_token(monkeypatch, token_clock):
    calls = _counting_fetch(monkeypatch)
    assert indexing._google_access_token(INFO) == "tok-1"
    assert indexing._google_access_token({"client_email": "other@example.com"}) == "tok-2"
    assert calls == ["sa@example.com", "other@example.com"]


def test_threads_share_one_token_request(monkeypatch):
    calls = _counting_fetch(monkeypatch, delay=0.2)
    barrier = threading.Barrier(8)
    results = []

    def worker():
        barrier.wait(5)
        results.append(indexing._google_access_token(INFO))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert len(calls) == 1
    assert results == ["tok-1"] * 8


def test_waiting_for_a_token_never_holds_the_in_process_notify_lock(monkeypatch):
    fetching, release = threading.Event(), threading.Event()

    def fetch(info):
        fetching.set()
        release.wait(5)
        return "tok", 3599

    monkeypatch.setattr(indexing, "_fetch_google_access_token", fetch)
    worker = threading.Thread(target=indexing._google_access_token, args=(INFO,))
    worker.start()
    try:
        assert fetching.wait(5)
        assert indexing._lock.acquire(timeout=0.5)
        indexing._lock.release()
    finally:
        release.set()
        worker.join(10)


def test_two_drains_within_the_hour_ask_google_for_one_token_and_never_log_it(
    monkeypatch, data_dir, clock, token_clock, caplog
):
    monkeypatch.setattr(indexing, "_google_credentials_info", lambda: INFO)
    calls = _counting_fetch(monkeypatch)
    posts = _capture_posts(monkeypatch)
    caplog.set_level(logging.DEBUG)
    indexing._enqueue_and_drain_google(delete_urls=["https://www.aidjobs.co/jobs/a-1"])
    token_clock["t"] += 30 * 60
    indexing._enqueue_and_drain_google(delete_urls=["https://www.aidjobs.co/jobs/b-2"])
    assert len(calls) == 1
    assert [p["auth"] for p in posts] == ["Bearer tok-1", "Bearer tok-1"]
    assert "tok-1" not in caplog.text


def test_a_rejected_token_is_forgotten_and_the_next_drain_asks_again(
    monkeypatch, data_dir, clock, token_clock
):
    monkeypatch.setattr(indexing, "_google_credentials_info", lambda: INFO)
    calls = _counting_fetch(monkeypatch)
    statuses = [401, 200]
    sent = []

    class Rejecting(FakeClient):
        def post(self, url, json=None, headers=None):
            status = statuses.pop(0)
            if status == 200:
                sent.append((json["url"], headers["Authorization"]))
            return httpx.Response(status, request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", Rejecting)
    indexing._enqueue_and_drain_google(delete_urls=["https://www.aidjobs.co/jobs/a-1"])
    assert [i["url"] for i in _state(data_dir)["queue"]] == ["https://www.aidjobs.co/jobs/a-1"]
    indexing._enqueue_and_drain_google()
    assert len(calls) == 2
    assert sent == [("https://www.aidjobs.co/jobs/a-1", "Bearer tok-2")]
    assert _state(data_dir)["queue"] == []


def test_the_token_request_reads_expires_in_and_never_logs_the_token(monkeypatch, caplog):
    monkeypatch.setattr(indexing, "_google_jwt_assertion", lambda info: "signed-assertion")
    seen = []

    class TokenEndpoint(FakeClient):
        def post(self, url, data=None, **kwargs):
            seen.append((url, data))
            return httpx.Response(
                200, json={"access_token": "test-access-token", "expires_in": 1800},
                request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", TokenEndpoint)
    caplog.set_level(logging.DEBUG)
    assert indexing._fetch_google_access_token(INFO) == ("test-access-token", 1800)
    assert seen[0][0] == "https://oauth2.googleapis.com/token"
    assert seen[0][1]["assertion"] == "signed-assertion"
    assert "test-access-token" not in caplog.text


@pytest.mark.parametrize("body, expires_in", [
    ({"expires_in": 0}, 0), ({}, 3600), ({"expires_in": "soon"}, 3600),
])
def test_the_token_lifetime_defaults_only_when_google_gives_none(monkeypatch, body, expires_in):
    monkeypatch.setattr(indexing, "_google_jwt_assertion", lambda info: "signed-assertion")

    class TokenEndpoint(FakeClient):
        def post(self, url, data=None, **kwargs):
            return httpx.Response(200, json={"access_token": "t", **body},
                                  request=httpx.Request("POST", url))

    monkeypatch.setattr(indexing.httpx, "Client", TokenEndpoint)
    assert indexing._fetch_google_access_token(INFO) == ("t", expires_in)
