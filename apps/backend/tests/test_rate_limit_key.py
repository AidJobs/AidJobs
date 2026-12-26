"""T6-04: trusted edge key + visitor/website/direct rate-limit keys."""
from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.responses import PlainTextResponse

from app import rate_limit as rl
from app.rate_limit import (
    CLIENT_IP_HEADER,
    EDGE_KEY_HEADER,
    WEBSITE_KEY,
    edge_secret_matches,
    parse_single_client_ip,
    rate_limit_key,
    rate_limit_key_class,
)

SECRET = "t6-04-test-edge-secret-not-a-real-value"


@pytest.fixture(autouse=True)
def _reset_limiter():
    rl.limiter.reset()
    yield
    rl.limiter.reset()


def test_parse_single_client_ip_accepts_one_address():
    assert parse_single_client_ip("203.0.113.10") == "203.0.113.10"
    assert parse_single_client_ip(" 2001:db8::1 ") == "2001:db8::1"
    assert parse_single_client_ip("[2001:db8::2]") == "2001:db8::2"


def test_parse_single_client_ip_rejects_lists_and_junk():
    assert parse_single_client_ip("") is None
    assert parse_single_client_ip(None) is None
    assert parse_single_client_ip("203.0.113.10, 198.51.100.1") is None
    assert parse_single_client_ip("not-an-ip") is None
    assert parse_single_client_ip("203.0.113.10 198.51.100.1") is None


def test_edge_secret_matches_constant_time(monkeypatch):
    monkeypatch.setenv("AIDJOBS_EDGE_RATE_SECRET", SECRET)
    assert edge_secret_matches(SECRET) is True
    assert edge_secret_matches("wrong-secret-different-len") is False
    assert edge_secret_matches("t6-04-test-edge-secret-WRONG-value") is False
    assert edge_secret_matches(None) is False
    assert edge_secret_matches("") is False


def test_edge_secret_matches_when_unset(monkeypatch):
    monkeypatch.delenv("AIDJOBS_EDGE_RATE_SECRET", raising=False)
    assert edge_secret_matches(SECRET) is False


def _request(headers: dict[str, str] | None = None, client_host: str = "198.51.100.50"):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/search/query",
        "raw_path": b"/api/search/query",
        "query_string": b"",
        "headers": [
            (k.lower().encode("latin-1"), v.encode("latin-1"))
            for k, v in (headers or {}).items()
        ],
        "client": (client_host, 12345),
        "server": ("testserver", 80),
    }
    return Request(scope)


def test_key_func_invalid_secret_ignores_client_ip(monkeypatch):
    monkeypatch.setenv("AIDJOBS_EDGE_RATE_SECRET", SECRET)
    req = _request(
        {
            EDGE_KEY_HEADER: "not-the-secret",
            CLIENT_IP_HEADER: "203.0.113.99",
            "X-Forwarded-For": "203.0.113.99",
            "X-Real-IP": "203.0.113.99",
        },
        client_host="198.51.100.50",
    )
    key = rate_limit_key(req)
    assert key == "direct:198.51.100.50"
    assert rate_limit_key_class(key) == "direct"
    assert "203.0.113.99" not in key


def test_key_func_valid_secret_with_ip_is_visitor(monkeypatch):
    monkeypatch.setenv("AIDJOBS_EDGE_RATE_SECRET", SECRET)
    req = _request(
        {EDGE_KEY_HEADER: SECRET, CLIENT_IP_HEADER: "203.0.113.10"},
        client_host="198.51.100.50",
    )
    key = rate_limit_key(req)
    assert key == "visitor:203.0.113.10"
    assert rate_limit_key_class(key) == "visitor"


def test_key_func_valid_secret_without_ip_is_website(monkeypatch):
    monkeypatch.setenv("AIDJOBS_EDGE_RATE_SECRET", SECRET)
    req = _request({EDGE_KEY_HEADER: SECRET}, client_host="198.51.100.50")
    key = rate_limit_key(req)
    assert key == WEBSITE_KEY
    assert rate_limit_key_class(key) == "website"


def test_key_func_missing_secret_uses_remote(monkeypatch):
    monkeypatch.delenv("AIDJOBS_EDGE_RATE_SECRET", raising=False)
    req = _request(
        {CLIENT_IP_HEADER: "203.0.113.10"},
        client_host="203.0.113.77",
    )
    key = rate_limit_key(req)
    assert key == "direct:203.0.113.77"
    assert "203.0.113.10" not in key


def test_http_burst_isolates_website_and_visitor_buckets(monkeypatch):
    """One key hitting 429 must not starve another key on the same route."""
    monkeypatch.setenv("AIDJOBS_EDGE_RATE_SECRET", SECRET)
    monkeypatch.setenv("AIDJOBS_ENV", "dev")

    app = FastAPI()
    app.state.limiter = rl.limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    @app.get("/probe")
    @rl.limiter.limit("2/minute")
    async def probe(request: Request):
        return PlainTextResponse("ok")

    client = TestClient(app, raise_server_exceptions=False)
    visitor_headers = {
        EDGE_KEY_HEADER: SECRET,
        CLIENT_IP_HEADER: "203.0.113.10",
    }
    website_headers = {EDGE_KEY_HEADER: SECRET}

    assert client.get("/probe", headers=visitor_headers).status_code == 200
    assert client.get("/probe", headers=visitor_headers).status_code == 200
    assert client.get("/probe", headers=visitor_headers).status_code == 429

    # Website bucket still allowed after visitor exhausted.
    assert client.get("/probe", headers=website_headers).status_code == 200
    assert client.get("/probe", headers=website_headers).status_code == 200
    assert client.get("/probe", headers=website_headers).status_code == 429

    # A different visitor is still allowed.
    other = {
        EDGE_KEY_HEADER: SECRET,
        CLIENT_IP_HEADER: "203.0.113.11",
    }
    assert client.get("/probe", headers=other).status_code == 200


VISITOR_IP = "203.0.113.10"
VISITOR_HEADERS = {EDGE_KEY_HEADER: SECRET, CLIENT_IP_HEADER: VISITOR_IP}
WEBSITE_HEADERS = {EDGE_KEY_HEADER: SECRET}


def test_public_limit_gives_website_bucket_the_website_limit():
    assert rl.public_limit(WEBSITE_KEY) == rl.RATE_LIMIT_WEBSITE
    assert rl.public_limit(f"visitor:{VISITOR_IP}") == rl.RATE_LIMIT_SEARCH
    assert rl.public_limit("direct:198.51.100.50") == rl.RATE_LIMIT_SEARCH


@pytest.fixture
def small_limits(monkeypatch):
    """Visitor limit 2, website limit 4, against main's app with its routes stubbed."""
    import app.landings as landings_pkg
    import main as main_module

    async def fake_search(**_kwargs):
        return {"status": "ok", "data": {"items": []}}

    monkeypatch.setenv("AIDJOBS_EDGE_RATE_SECRET", SECRET)
    monkeypatch.setattr(rl, "RATE_LIMIT_SEARCH", "2/minute")
    monkeypatch.setattr(rl, "RATE_LIMIT_WEBSITE", "4/minute")
    monkeypatch.setattr(main_module.search_service, "search_query", fake_search)
    monkeypatch.setattr(landings_pkg, "get_live_catalog", lambda: [])
    return TestClient(main_module.app, raise_server_exceptions=False)


def _allowed_before_429(client, path, headers, ceiling=10):
    for count in range(ceiling):
        if client.get(path, headers=headers).status_code == 429:
            return count
    return ceiling


WEBSITE_LIMITED_PATHS = [
    "/api/search/query",
    "/api/public/landings",
    "/api/public/landings/country/us",
]


@pytest.mark.parametrize("path", WEBSITE_LIMITED_PATHS)
def test_website_bucket_gets_website_limit_visitors_keep_theirs(small_limits, path):
    assert _allowed_before_429(small_limits, path, WEBSITE_HEADERS) == 4
    assert _allowed_before_429(small_limits, path, VISITOR_HEADERS) == 2
    assert _allowed_before_429(small_limits, path, {}) == 2


def test_429_log_names_bucket_and_path_never_address_or_key(small_limits, caplog):
    caplog.set_level(logging.DEBUG)
    for _ in range(3):
        refused = small_limits.get("/api/search/query", headers=VISITOR_HEADERS)
    assert refused.status_code == 429
    assert refused.json() == {"error": "Rate limit exceeded: 2 per 1 minute"}
    for _ in range(5):
        small_limits.get("/api/public/landings", headers=WEBSITE_HEADERS)
    for _ in range(3):
        small_limits.get("/api/public/landings/country/us")

    lines = [r.getMessage() for r in caplog.records if r.name == "app.rate_limit"]
    assert any("bucket=visitor" in m and "path=/api/search/query" in m for m in lines)
    assert any("bucket=website" in m and "path=/api/public/landings" in m for m in lines)
    assert any("bucket=direct" in m and "path=/api/public/landings/country/us" in m for m in lines)
    everything = "\n".join(r.getMessage() for r in caplog.records)
    for leaked in (VISITOR_IP, f"visitor:{VISITOR_IP}", WEBSITE_KEY, "direct:testclient", SECRET):
        assert leaked not in everything
