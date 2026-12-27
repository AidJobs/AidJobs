"""Search-engine notify helpers (UX-24 PR 2; ledger W-66 durable Google queue).

S-2: the Google state file is locked across processes (the lock-file tests near the end)."""

from __future__ import annotations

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
