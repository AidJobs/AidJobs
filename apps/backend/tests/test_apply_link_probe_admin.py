"""Admin Apply-link probe: caps, lock, classifier path; persist labels; no network."""
import asyncio
import functools
import gzip
from pathlib import Path

import httpcore
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import orchestrator
from app import crawler_admin
from app.apply_link_health import UPDATE_JOB_LINK_HEALTH_SQL, persist_job_link_health
from app.errors import InternalError, internal_error_handler
from contracts import d7_probe, outbound
from contracts.apply_url_probe import classify_probe
from contracts.outbound import MAX_RESPONSE_BYTES, FetchResult
from core import apply_link_probe
from tests.test_outbound_fetch import _redirect, _response, _world

CLI_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_apply_links.py"


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=None):
        self.conn.statements.append((sql, params))

    def fetchall(self):
        return self.conn.rows

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []
        self.commits = 0

    def cursor(self, cursor_factory=None):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def close(self):
        pass


def _app(rows, monkeypatch, fetch=None):
    apply_link_probe.reset_probe_busy_for_tests()
    conn = FakeConnection(rows)
    monkeypatch.setattr(crawler_admin, "get_db_url", lambda: "postgresql://fake")
    monkeypatch.setattr(crawler_admin, "get_db_conn", lambda: conn)
    if fetch is not None:
        monkeypatch.setattr(apply_link_probe, "fetch_url", fetch)
    app = FastAPI()
    app.include_router(crawler_admin.quality_router)
    app.add_exception_handler(InternalError, internal_error_handler)
    app.dependency_overrides[crawler_admin.admin_required] = lambda: "test-admin"
    client = TestClient(app, raise_server_exceptions=False)
    client.fake_conn = conn
    return client


def _row(i, host="jobs.example.org"):
    return {
        "id": f"id-{i}",
        "title": f"Title {i}",
        "apply_url": f"https://{host}/job/{i}",
        "org_name": f"Org {i}",
    }


@pytest.fixture(autouse=True)
def _clear_busy():
    apply_link_probe.reset_probe_busy_for_tests()
    yield
    apply_link_probe.reset_probe_busy_for_tests()


@pytest.fixture
def no_delay(monkeypatch):
    async def no_sleep(_delay):
        return None

    monkeypatch.setattr(apply_link_probe.asyncio, "sleep", no_sleep)


def test_probe_reports_labels_and_persists_each_probed_id(monkeypatch, no_delay):
    async def fake_fetch(url, **kwargs):
        if url.endswith("/1"):
            return FetchResult(404, {}, b"", url, 0)
        if url.endswith("/2"):
            return FetchResult(200, {}, b"This job has been filled.", url, 0)
        if url.endswith("/3"):
            return FetchResult(202, {}, b"challenge", url, 0)
        return FetchResult(200, {}, b"Apply today", url, 0)

    rows = [_row(1), _row(2), _row(3), _row(4)]
    client = _app(rows, monkeypatch, fetch=fake_fetch)
    response = client.post(
        "/api/admin/data-quality/apply-link-probe",
        json={"limit": 10, "per_host": 5, "delay_s": 0.75},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["open_jobs"] == 4
    assert body["probed"] == 4
    assert body["counts"]["hard_404"] == 1
    assert body["counts"]["soft_404"] == 1
    assert body["counts"]["inconclusive"] == 1
    assert body["counts"]["ok"] == 1
    labels = {item["label"] for item in body["definitive"]}
    assert labels == {"hard_404", "soft_404"}
    assert body["wrote"] == 4
    writes = [
        (sql, params)
        for sql, params in client.fake_conn.statements
        if sql.lstrip().upper().startswith("UPDATE")
    ]
    assert len(writes) == 4
    written = {params[1]: params[0] for _sql, params in writes}
    assert written == {
        "id-1": "hard_404",
        "id-2": "soft_404",
        "id-3": "inconclusive",
        "id-4": "ok",
    }
    for sql, _params in writes:
        assert "needs_review" not in sql
        assert "SET status" not in sql
        assert "expired" not in sql.lower()
        assert "deleted_at" not in sql
    assert client.fake_conn.commits == 4


def test_per_host_cap_skips_later_same_host(monkeypatch, no_delay):
    seen = []

    async def fake_fetch(url, **kwargs):
        seen.append(url)
        return FetchResult(200, {}, b"ok", url, 0)

    rows = [_row(i) for i in range(5)]
    client = _app(rows, monkeypatch, fetch=fake_fetch)
    response = client.post(
        "/api/admin/data-quality/apply-link-probe",
        json={"limit": 10, "per_host": 2, "delay_s": 0.75},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["probed"] == 2
    assert body["wrote"] == 2
    assert len(seen) == 2
    writes = [
        params
        for sql, params in client.fake_conn.statements
        if sql.lstrip().upper().startswith("UPDATE")
    ]
    assert {params[1] for params in writes} == {"id-0", "id-1"}


def test_second_probe_while_busy_is_409(monkeypatch, no_delay):
    async def fake_fetch(url, **kwargs):
        return FetchResult(200, {}, b"ok", url, 0)

    rows = [_row(1)]
    client = _app(rows, monkeypatch, fetch=fake_fetch)
    asyncio.run(apply_link_probe.try_begin_probe())
    try:
        response = client.post(
            "/api/admin/data-quality/apply-link-probe",
            json={"limit": 1, "per_host": 1, "delay_s": 0.75},
        )
    finally:
        asyncio.run(apply_link_probe.end_probe())
    assert response.status_code == 409
    assert response.json()["detail"] == "Apply-link probe already running"


def test_requires_session(monkeypatch):
    monkeypatch.setattr(crawler_admin, "get_db_url", lambda: "postgresql://fake")
    app = FastAPI()
    app.include_router(crawler_admin.quality_router)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/api/admin/data-quality/apply-link-probe", json={})
    assert response.status_code == 401


def test_time_budget_stops_early():
    async def fake_fetch(url, **kwargs):
        return FetchResult(200, {}, b"ok", url, 0)

    async def no_sleep(_delay):
        return None

    rows = [_row(i, host=f"h{i}.example.org") for i in range(10)]
    report = asyncio.run(
        apply_link_probe.run_apply_link_probe(
            rows,
            limit=10,
            per_host=5,
            delay_s=0.75,
            fetch=fake_fetch,
            time_budget_s=0.0,
            sleep=no_sleep,
        )
    )
    assert report["stopped"] == "time_budget"
    assert report["probed"] == 0
    assert report["wrote"] == 0


def test_persist_helper_updates_only_health_columns():
    recorded = []

    class Cursor:
        def execute(self, sql, params=None):
            recorded.append((sql, params))

    assert persist_job_link_health(Cursor(), "job-1", "ok") is True
    sql, params = recorded[0]
    assert sql == UPDATE_JOB_LINK_HEALTH_SQL
    assert params == ("ok", "job-1")
    assert "needs_review" not in sql
    assert "expired" not in sql.lower()
    with pytest.raises(ValueError):
        persist_job_link_health(Cursor(), "job-1", "dead")


def test_empty_host_persists_inconclusive(monkeypatch, no_delay):
    async def fake_fetch(url, **kwargs):
        raise AssertionError(f"empty host must not be fetched: {url}")

    rows = [
        {
            "id": "id-empty",
            "title": "Broken",
            "apply_url": "not-a-url",
            "org_name": "Org",
        }
    ]
    client = _app(rows, monkeypatch, fetch=fake_fetch)
    response = client.post(
        "/api/admin/data-quality/apply-link-probe",
        json={"limit": 10, "per_host": 5, "delay_s": 0.75},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["probed"] == 1
    assert body["counts"]["inconclusive"] == 1
    assert body["wrote"] == 1
    writes = [
        params
        for sql, params in client.fake_conn.statements
        if sql.lstrip().upper().startswith("UPDATE")
    ]
    assert writes == [("inconclusive", "id-empty")]


def test_cli_probe_stays_read_only():
    text = CLI_SCRIPT.read_text(encoding="utf-8")
    assert "persist_job_link_health" not in text
    assert "last_checked_at" not in text
    assert "link_status" not in text
    assert "Never writes the" in text


# --- both probes through the real fetch_url, with only the network layer faked ---------------

PROBES = {"d7": d7_probe, "admin": apply_link_probe}
MARKER = "This job has been filled."


def _page(marker_at: int | None = None, size: int = 20_000) -> bytes:
    """An ASCII page of `size` bytes, with the soft-404 marker starting at `marker_at`."""
    text = "<p>Programme Officer vacancy</p>" * (size // 32 + 1)
    text = text[:size]
    if marker_at is not None:
        text = text[:marker_at] + MARKER + text[marker_at + len(MARKER):]
    return text.encode("ascii")


def _probe_through_fetch_url(probe: str, response: bytes, monkeypatch):
    """Run one probe on the real outbound fetch_url. Return its label and the bodies classified."""
    module = PROBES[probe]
    assert module.fetch_url is outbound.fetch_url
    events, resolver, backend_factory, pool_factory = _world([response])
    monkeypatch.setattr(
        module,
        "fetch_url",
        functools.partial(
            outbound.fetch_url,
            resolver=resolver,
            backend_factory=backend_factory,
            pool_factory=pool_factory,
        ),
    )
    classified: list[str] = []

    def spy(status, final_url, body):
        classified.append(body)
        return classify_probe(status, final_url, body)

    monkeypatch.setattr(module, "classify_probe", spy)
    row = _row(1)
    if probe == "d7":
        label = d7_probe.probe_apply_url(row["apply_url"])
    else:
        async def no_sleep(_delay):
            return None

        report = asyncio.run(apply_link_probe.run_apply_link_probe([row], sleep=no_sleep))
        assert report["probed"] == 1
        label = next(name for name, count in report["counts"].items() if count)
    assert ("connect", "8.8.8.8") in events
    return label, classified


@pytest.mark.parametrize("probe", sorted(PROBES))
@pytest.mark.parametrize(("status", "expected"), [(200, "ok"), (404, "hard_404")])
def test_large_page_is_classified_through_real_fetch(probe, status, expected, monkeypatch):
    page = _page()
    assert len(page) > 8000
    label, classified = _probe_through_fetch_url(probe, _response(status, page), monkeypatch)
    assert label == expected
    assert classified == [page[:8000].decode("ascii")]


@pytest.mark.parametrize("probe", sorted(PROBES))
def test_large_gzip_page_is_classified_through_real_fetch(probe, monkeypatch):
    page = _page()
    packed = gzip.compress(page)
    assert len(packed) < 8000 < len(page)
    response = _response(404, packed, {"Content-Encoding": "gzip"}, reason="Not Found")
    label, classified = _probe_through_fetch_url(probe, response, monkeypatch)
    assert label == "hard_404"
    assert classified == [page[:8000].decode("ascii")]


@pytest.mark.parametrize("probe", sorted(PROBES))
@pytest.mark.parametrize(
    ("marker_at", "expected"),
    [
        (100, "soft_404"),
        (8000 - len(MARKER), "soft_404"),
        (8000 - 5, "ok"),
        (8000, "ok"),
        (15_000, "ok"),
    ],
    ids=["early", "ends-at-8000", "straddles-8000", "starts-at-8000", "late"],
)
def test_soft_404_marker_counts_only_in_first_8000_characters(
    probe, marker_at, expected, monkeypatch
):
    page = _page(marker_at)
    assert page.find(MARKER.encode("ascii")) == marker_at
    label, classified = _probe_through_fetch_url(probe, _response(200, page), monkeypatch)
    assert label == expected
    assert classified == [page[:8000].decode("ascii")]


@pytest.mark.parametrize("probe", sorted(PROBES))
def test_page_at_the_normal_response_limit_is_classified(probe, monkeypatch):
    page = b"x" * MAX_RESPONSE_BYTES
    label, classified = _probe_through_fetch_url(probe, _response(404, page), monkeypatch)
    assert label == "hard_404"
    assert classified == ["x" * 8000]


@pytest.mark.parametrize("probe", sorted(PROBES))
def test_page_over_the_normal_response_limit_stays_inconclusive(probe, monkeypatch):
    page = b"x" * (MAX_RESPONSE_BYTES + 1)
    label, classified = _probe_through_fetch_url(probe, _response(404, page), monkeypatch)
    assert label == "inconclusive"
    assert classified == []


@pytest.mark.parametrize("probe", sorted(PROBES))
def test_employer_410_is_hard_404_through_real_fetch(probe, monkeypatch):
    response = _response(410, _page(), reason="Gone")
    label, _classified = _probe_through_fetch_url(probe, response, monkeypatch)
    assert label == "hard_404"


@pytest.mark.parametrize("probe", sorted(PROBES))
def test_redirect_to_vacancy_not_found_is_hard_404_through_real_fetch(probe, monkeypatch):
    module = PROBES[probe]
    events, resolver, backend_factory, pool_factory = _world(
        [_redirect("/vacancies/vacancy-not-found.aspx"), _response(200, _page())]
    )
    monkeypatch.setattr(
        module,
        "fetch_url",
        functools.partial(
            outbound.fetch_url,
            resolver=resolver,
            backend_factory=backend_factory,
            pool_factory=pool_factory,
        ),
    )
    assert _probe_label(probe, _row(1)["apply_url"]) == "hard_404"
    assert events.count(("connect", "8.8.8.8")) == 2


# --- network, protocol and timeout errors from httpcore --------------------------------------

HTTPCORE_FAILURES = [
    httpcore.NetworkError,
    httpcore.ConnectError,
    httpcore.ReadError,
    httpcore.WriteError,
    httpcore.ProtocolError,
    httpcore.RemoteProtocolError,
    httpcore.LocalProtocolError,
    httpcore.TimeoutException,
    httpcore.ConnectTimeout,
    httpcore.ReadTimeout,
    httpcore.WriteTimeout,
    httpcore.PoolTimeout,
]


def _probe_label(probe: str, url: str) -> str:
    if probe == "d7":
        return d7_probe.probe_apply_url(url)
    label, _status, _final = asyncio.run(
        apply_link_probe._probe_one(url, apply_link_probe.fetch_url)
    )
    return label


def _failing_fetch(error: BaseException, failing: str = "/1"):
    """Raise `error` for one job; job 2 is gone and every other job is still there."""
    seen: list[str] = []

    async def fake_fetch(url, **kwargs):
        seen.append(url)
        if url.endswith(failing):
            raise error
        if url.endswith("/2"):
            return FetchResult(404, {}, b"", url, 0)
        return FetchResult(200, {}, b"Apply today", url, 0)

    return fake_fetch, seen


@pytest.mark.parametrize("probe", sorted(PROBES))
@pytest.mark.parametrize("failure", HTTPCORE_FAILURES, ids=lambda failure: failure.__name__)
def test_httpcore_failure_is_inconclusive(probe, failure, monkeypatch):
    fake_fetch, _seen = _failing_fetch(failure("broken"))
    monkeypatch.setattr(PROBES[probe], "fetch_url", fake_fetch)
    assert _probe_label(probe, _row(1)["apply_url"]) == "inconclusive"


@pytest.mark.parametrize("probe", sorted(PROBES))
def test_cut_off_body_is_inconclusive_through_real_fetch(probe, monkeypatch):
    response = _response(200, _page(size=9_000), {"Content-Length": "20000"})
    label, classified = _probe_through_fetch_url(probe, response, monkeypatch)
    assert label == "inconclusive"
    assert classified == []


@pytest.mark.parametrize("probe", sorted(PROBES))
@pytest.mark.parametrize(
    "failure",
    [asyncio.CancelledError, KeyError, httpcore.UnsupportedProtocol],
    ids=lambda failure: failure.__name__,
)
def test_cancellation_and_unexpected_errors_still_propagate(probe, failure, monkeypatch):
    fake_fetch, _seen = _failing_fetch(failure("stop"))
    monkeypatch.setattr(PROBES[probe], "fetch_url", fake_fetch)
    with pytest.raises(failure):
        _probe_label(probe, _row(1)["apply_url"])


@pytest.mark.parametrize(
    "failure",
    [httpcore.ReadError, httpcore.RemoteProtocolError, httpcore.ReadTimeout],
    ids=lambda failure: failure.__name__,
)
def test_one_failing_job_does_not_stop_the_d7_run(failure, monkeypatch):
    rows = [_row(1), _row(2), _row(3)]
    fake_fetch, seen = _failing_fetch(failure("broken"))
    monkeypatch.setattr(d7_probe, "fetch_url", fake_fetch)
    assert orchestrator.probe_apply_url is d7_probe.probe_apply_url
    orch = orchestrator.CrawlerOrchestrator("postgresql://example")
    monkeypatch.setattr(orch, "_get_db_conn", lambda: FakeConnection([]))
    monkeypatch.setattr(orchestrator, "list_shelf_due", lambda cur, **kwargs: list(rows))
    monkeypatch.setattr(orchestrator, "expire_shelf_gone", lambda cur, ids: list(ids))
    monkeypatch.setattr(orchestrator, "extend_shelf_kept", lambda cur, ids: list(ids))

    shelf = orch._daily_pass_apply_shelf(d7_ready=True)

    assert seen == [row["apply_url"] for row in rows]
    assert shelf["shelf_inconclusive"] == 1
    assert shelf["shelf_expired_ids"] == ["id-2"]
    assert shelf["shelf_extended_ids"] == ["id-3"]
    assert shelf["shelf_left"] is False


@pytest.mark.parametrize(
    "failure",
    [httpcore.ReadError, httpcore.RemoteProtocolError, httpcore.ReadTimeout],
    ids=lambda failure: failure.__name__,
)
def test_one_failing_job_does_not_stop_the_admin_probe_run(failure, monkeypatch, no_delay):
    rows = [_row(1), _row(2), _row(3)]
    fake_fetch, seen = _failing_fetch(failure("broken"))
    client = _app(rows, monkeypatch, fetch=fake_fetch)
    response = client.post(
        "/api/admin/data-quality/apply-link-probe",
        json={"limit": 10, "per_host": 5, "delay_s": 0.75},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert seen == [row["apply_url"] for row in rows]
    assert body["probed"] == 3
    assert body["stopped"] == "complete"
    assert body["counts"] == {"ok": 1, "hard_404": 1, "soft_404": 0, "inconclusive": 1}
    written = {
        params[1]: params[0]
        for sql, params in client.fake_conn.statements
        if sql.lstrip().upper().startswith("UPDATE")
    }
    assert written == {"id-1": "inconclusive", "id-2": "hard_404", "id-3": "ok"}