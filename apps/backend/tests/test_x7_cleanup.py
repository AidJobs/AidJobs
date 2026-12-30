"""X-7: dead routes, the Meilisearch leftovers and the legacy SQL search are gone.

Every /api/search/query request is answered by the in-memory index, and a router that fails to
import stops startup. No network, no database.
"""
from __future__ import annotations

import inspect
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient

import main as main_module
from app import crawler_admin
from app import public_search_index as psi
from app import search as search_module
from tests.signed_in import session_headers

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
ID = "00000000-0000-0000-0000-000000000000"

REMOVED_ROUTES = [
    ("GET", "/api/capabilities"),
    ("GET", "/api/search/status"),
    ("GET", "/api/search/facets"),
    ("GET", "/api/admin/search/status"),
    ("GET", "/api/admin/search/settings"),
    ("POST", "/api/admin/search/init"),
    ("POST", "/api/admin/search/reindex"),
    ("POST", "/api/admin/meilisearch/sync"),
    ("GET", "/api/admin/robots/example.org"),
    ("GET", "/api/admin/domain_policies/example.org"),
    ("POST", "/api/admin/domain_policies/example.org"),
    ("POST", "/api/admin/link-validation/validate"),
    ("GET", "/api/admin/link-validation/stats"),
    ("POST", f"/api/admin/link-validation/validate-job/{ID}"),
    ("GET", "/api/admin/observability/coverage"),
    ("GET", "/api/admin/observability/coverage/sources"),
    ("GET", "/api/admin/observability/coverage/issues"),
    ("GET", "/api/admin/observability/extraction/stats"),
    ("GET", "/api/admin/observability/failed-inserts"),
    ("GET", "/api/admin/observability/test"),
    ("POST", "/api/admin/crawl/run_due"),
    ("POST", "/api/admin/crawl/cleanup_expired"),
    ("GET", "/_internal/jobs"),
    ("GET", f"/_internal/jobs/{ID}"),
]

KEPT_ROUTES = [
    ("GET", "/api/healthz"),
    ("GET", "/api/db/status"),
    ("GET", "/api/search/query"),
    ("GET", "/api/jobs/{job_id}"),
    ("GET", "/api/jobs/{job_id}/public"),
    ("GET", "/api/public/landings"),
    ("GET", "/api/public/landings/{kind}/{slug}"),
    ("GET", "/api/sitemap/jobs"),
    ("POST", "/api/sitemap/anomaly"),
    ("GET", "/api/admin/db/status"),
    ("GET", "/api/admin/setup/status"),
    ("GET", "/api/admin/session"),
    ("GET", "/api/admin/sources"),
    ("GET", "/api/admin/jobs/search"),
    ("POST", "/api/admin/crawl/run"),
    ("POST", "/api/admin/crawl/enrich_blank"),
    ("GET", "/api/admin/crawl/status"),
    ("GET", "/api/admin/crawl/logs"),
    ("GET", "/api/admin/crawl/review/{log_id}"),
    ("GET", "/api/admin/data-quality/source/{source_id}"),
    ("GET", "/api/admin/data-quality/global"),
    ("POST", "/api/admin/data-quality/apply-link-probe"),
    ("GET", "/api/admin/observability/validation-errors"),
]

LEGACY_PARAMS = (
    "level_norm", "international_eligible", "mission_tags", "work_modality", "career_type",
    "org_type", "crisis_type", "response_phase", "humanitarian_cluster", "benefits",
    "policy_flags", "donor_context", "impact_domain", "functional_role", "experience_level",
)

# What apps/frontend/lib/site/discoverySearch.ts builds.
FRONTEND_PARAMS = {
    "q", "page", "size", "view", "discovery", "sort", "org", "country", "deadline", "sector",
    "contract", "level", "open_to", "work", "language", "mention", "day", "today", "facets",
    "facet_skip", "include_open_count",
}


def _registered() -> set[tuple[str, str]]:
    return {
        (method, context.path)
        for context in iter_route_contexts(main_module.app.routes)
        for method in (context.methods or ())
    }


@pytest.mark.parametrize("method, path", REMOVED_ROUTES)
def test_removed_routes_answer_404(monkeypatch, method, path):
    def no_database(*args, **kwargs):
        raise AssertionError("a removed route reached the database")

    monkeypatch.setattr(crawler_admin, "get_db_conn", no_database)
    monkeypatch.setattr(crawler_admin, "get_db_url", no_database)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    response = client.request(method, path, headers=session_headers(monkeypatch),
                              json={} if method == "POST" else None)
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_kept_routes_remain():
    registered = _registered()
    missing = [route for route in KEPT_ROUTES if route not in registered]
    assert not missing, missing
    observability = {path for _, path in registered if path.startswith("/api/admin/observability")}
    assert observability == {"/api/admin/observability/validation-errors"}


def test_setup_status_drops_only_the_meili_field(monkeypatch):
    monkeypatch.setattr(main_module.db_config, "get_connection_params", lambda: None)
    response = TestClient(main_module.app).get("/api/admin/setup/status",
                                               headers=session_headers(monkeypatch))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert set(body["data"]) == {"database", "ai", "timestamp"}
    assert body["data"]["database"] == "warn"


def test_removed_modules_and_stubs_stay_gone():
    for relative in ("app/pipeline_api.py", "app/config.py", "core/link_validator.py"):
        assert not (ROOT / relative).exists(), relative
    for name in ("meili_enabled", "meili_client", "get_search_status", "get_search_settings",
                 "reindex_jobs", "_init_meilisearch", "get_facets", "_get_database_facets",
                 "_get_database_facets_sync", "_search_database", "_search_database_sync",
                 "_normalize_filters", "_compute_reasons", "_lookup_country_from_db"):
        assert not hasattr(search_module.SearchService, name), name
    for name in ("robots_router", "policies_router", "link_validation_router",
                 "meilisearch_router", "run_due", "cleanup_expired", "RUN_DUE_WEB"):
        assert not hasattr(crawler_admin, name), name
    assert not hasattr(psi, "wants_discovery_path")
    for relative in ("main.py", "app/search.py", "app/crawler_admin.py"):
        assert "meili" not in (ROOT / relative).read_text(encoding="utf-8").lower(), relative


@pytest.mark.parametrize("name", ["requirements.in", "requirements.txt", "requirements-test.txt"])
def test_meilisearch_is_not_a_dependency(name):
    assert "meilisearch" not in (ROOT / name).read_text(encoding="utf-8").lower()


def test_frontend_no_longer_forwards_removed_routes():
    frontend = REPO / "apps" / "frontend"
    assert not (frontend / "app" / "api" / "search" / "status" / "route.ts").exists()
    proxy = (frontend / "app" / "api" / "search" / "[...path]" / "route.ts").read_text(
        encoding="utf-8")
    assert "'facets'" not in proxy
    assert "/api/capabilities" not in (frontend / "next.config.js").read_text(encoding="utf-8")


# --- search ---------------------------------------------------------------------------------

TODAY = date(2026, 12, 8)


def _job(job_id, title, org, country):
    return psi.enrich_index_row({
        "id": job_id, "title": title, "org_name": org, "location_raw": country,
        "country_iso": country, "is_remote": False, "deadline": "2026-12-20",
        "apply_url": f"https://example.test/{job_id}",
        "last_seen_at": "2026-12-07T00:00:00+00:00", "org_type": "ngo", "facts": {},
    })


@pytest.fixture
def index(monkeypatch):
    jobs = [_job("a", "Health Officer", "Alpha", "KE"), _job("b", "Finance Lead", "Beta", "US")]
    monkeypatch.setattr(psi, "_server_today", lambda: TODAY)
    monkeypatch.setattr(psi, "get_live_index", lambda: list(jobs))
    monkeypatch.setattr(main_module.app.state.limiter, "enabled", False)

    def no_database(*args, **kwargs):
        raise AssertionError("public search reached the database")

    monkeypatch.setattr(search_module.psycopg2, "connect", no_database)
    monkeypatch.setattr(main_module.search_service, "db_enabled", True)
    psi.clear_result_cache()
    yield jobs
    psi.clear_result_cache()


def _search(query: str) -> dict:
    response = TestClient(main_module.app).get(f"/api/search/query?{query}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    return body["data"]


@pytest.mark.parametrize("query, ids", [
    ("", {"a", "b"}),
    ("page=1&size=20", {"a", "b"}),
    ("size=100&page=1&view=card", {"a", "b"}),
    ("q=health&size=20", {"a"}),
    ("country=KE", {"a"}),
    ("sort=newest", {"a", "b"}),
    ("discovery=false", {"a", "b"}),
    ("level_norm=senior&org_type=ngo", {"a", "b"}),
])
def test_every_search_request_uses_the_index(index, query, ids):
    data = _search(query)
    assert data["source"] == "index"
    assert {item["id"] for item in data["items"]} == ids
    assert data["total"] == len(ids)


@pytest.mark.parametrize("query, filters", [
    ("size=100&page=1&view=card&discovery=true&sort=recommended", {"sort": "recommended"}),
    ("size=1&page=2&view=card&discovery=true&sort=closing&today=2026-12-08&facets=true"
     "&include_open_count=true",
     {"sort": "closing", "today": "2026-12-08", "include_facets": True,
      "include_open_count": True, "page": 2, "size": 1}),
    ("size=100&page=1&view=card&discovery=true&sort=recommended&q=health&org=Alpha&country=KE"
     "&deadline=month&facet_skip=country&facets=true",
     {"sort": "recommended", "q": "health", "orgs": ["Alpha"], "countries": ["KE"],
      "deadlines": ["month"], "facet_skip": ["country"], "include_facets": True}),
])
def test_frontend_searches_answer_as_the_index_does(index, query, filters):
    filters = dict(filters)
    page, size = filters.pop("page", 1), filters.pop("size", 100)
    expected = psi.search_index(index, psi.DiscoveryFilters(**filters), page=page, size=size,
                                view="card")
    assert _search(query) == json.loads(json.dumps(expected))


# Each route parameter on its own: (parameter, query value, index field, value the index gets).
FORWARDED = [
    ("q", "health", "q", "health"),
    ("org", "Alpha", "orgs", ["Alpha"]),
    ("country", "KE", "countries", ["KE"]),
    ("deadline", "soon", "deadlines", ["soon"]),
    ("sector", "Health", "sectors", ["Health"]),
    ("contract", "Fixed", "contract", ["Fixed"]),
    ("level", "Senior", "level", ["Senior"]),
    ("open_to", "International", "open_to", ["International"]),
    ("work", "Remote", "work", ["Remote"]),
    ("language", "French", "language", ["French"]),
    ("day", "2026-12-10", "day", "2026-12-10"),
    ("mention", "org:Alpha", "mentions", [("org", "Alpha")]),
    ("today", "2026-12-11", "today", date(2026, 12, 11)),
    ("sort", "closing", "sort", "closing"),
    ("facets", "true", "include_facets", True),
    ("facet_skip", "org", "facet_skip", {"org"}),
    ("include_open_count", "true", "include_open_count", True),
    ("page", "2", "page", 2),
    ("size", "1", "size", 1),
    ("view", "card", "view", "card"),
]

# The jobs each narrowing filter leaves, out of "a" and "b".
NARROWED = {
    "q": ["a"], "org": ["a"], "country": ["a"], "deadline": ["a"], "sector": ["a"],
    "contract": ["a"], "level": ["a"], "open_to": ["a"], "work": ["a"], "language": ["a"],
    "day": ["a"], "mention": ["a"], "today": ["b"],
}


def test_every_forwarded_search_parameter_is_covered():
    # discovery is accepted from the website and has no effect.
    assert {row[0] for row in FORWARDED} == FRONTEND_PARAMS - {"discovery"}


@pytest.mark.parametrize("param, value, field, expected", FORWARDED,
                         ids=[row[0] for row in FORWARDED])
def test_each_search_parameter_reaches_the_index(index, monkeypatch, param, value, field,
                                                 expected):
    first = psi.enrich_index_row({
        **_job("a", "Health Officer", "Alpha", "KE"),
        "deadline": "2026-12-10", "is_remote": True,
        "facts": {"sectors": ["Health"], "contract": "Fixed", "level": "Senior",
                  "openTo": "International", "language": "French"},
    })
    jobs = [first, _job("b", "Finance Lead", "Beta", "US")]
    monkeypatch.setattr(psi, "get_live_index", lambda: list(jobs))
    seen = []
    real = psi.query_discovery

    def spy(filters, **kwargs):
        seen.append({**{name: getattr(filters, name) for name in filters.__slots__}, **kwargs})
        return real(filters, **kwargs)

    monkeypatch.setattr(psi, "query_discovery", spy)
    plain = _search("")
    assert sorted(item["id"] for item in plain["items"]) == ["a", "b"]
    assert seen[-1][field] != expected
    data = _search(f"{param}={value}")
    assert seen[-1][field] == expected
    if param in NARROWED:
        assert [item["id"] for item in data["items"]] == NARROWED[param]


def test_search_while_warming_stays_a_warming_page(index, monkeypatch):
    monkeypatch.setattr(psi, "get_live_index", lambda: None)
    for query in ("", "discovery=true&sort=recommended"):
        assert _search(query) == {"items": [], "total": 0, "page": 1, "size": 20,
                                  "source": "warming"}


def test_a_failing_index_query_is_an_error_answer(index, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("index down")

    monkeypatch.setattr(psi, "query_discovery", broken)
    body = TestClient(main_module.app).get("/api/search/query").json()
    assert body["status"] == "error"
    assert body["data"]["source"] == "none"
    assert body["error"] == "Search temporarily unavailable"


def test_search_parameters_are_the_frontends_only():
    for function in (main_module.search_query, search_module.SearchService.search_query):
        names = set(inspect.signature(function).parameters) - {"request", "self"}
        assert not names & set(LEGACY_PARAMS)
        assert names == FRONTEND_PARAMS


# --- router imports and startup -------------------------------------------------------------

_KEPT_ENV = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "HOME",
             "USERPROFILE", "PYTHONPATH")


def _child(code: str, role: str = "all"):
    env = {k: os.environ[k] for k in _KEPT_ENV if k in os.environ}
    env.update(AIDJOBS_DISABLE_SCHEDULER="true", AIDJOBS_ENV="production",
               AIDJOBS_PROCESS_ROLE=role, COOKIE_SECRET="test-secret-for-x7-checks",
               PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    script = "import dotenv\ndotenv.load_dotenv = lambda *args, **kwargs: False\n" + code
    return subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=300)


@pytest.mark.parametrize("module", ["app.crawler_admin", "app.job_management"])
def test_a_failed_router_import_stops_startup(module):
    done = _child(f"import sys\nsys.modules[{module!r}] = None\nimport main\nprint('STARTED')\n")
    assert done.returncode != 0
    assert "STARTED" not in done.stdout
    assert module in done.stderr


_STARTUP = """
import asyncio, json
from app import catalogue_rebuild, crawler_watch
async def no_pass(*args, **kwargs):
    pass
async def idle(*args, **kwargs):
    await asyncio.sleep(3600)
catalogue_rebuild.ensure_startup_pass = no_pass
catalogue_rebuild.catalogue_signal_loop = idle
crawler_watch.watch_loop = idle
import main
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
with TestClient(main.app) as client:
    status = client.get("/api/healthz").status_code
paths = {c.path for c in iter_route_contexts(main.app.routes)}
wanted = ("/api/admin/session", "/api/admin/sources", "/api/admin/crawl/status",
          "/api/admin/data-quality/global", "/api/admin/observability/validation-errors",
          "/api/admin/jobs/search")
print("RESULT=" + json.dumps({"role": main.PROCESS_ROLE, "healthz": status,
                              "missing": [p for p in wanted if p not in paths]}))
"""


@pytest.mark.parametrize("role", ["all", "web"])
def test_the_website_starts_with_every_router_in_each_role(role):
    done = _child(_STARTUP, role)
    assert done.returncode == 0, done.stderr[-3000:]
    line = [ln for ln in done.stdout.splitlines() if ln.startswith("RESULT=")][-1]
    assert json.loads(line[len("RESULT="):]) == {"role": role, "healthz": 200, "missing": []}
