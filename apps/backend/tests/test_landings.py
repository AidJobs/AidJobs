"""UX-25 first landings: catalog rules (org/country/hub/sector/function/role)."""
import asyncio
import threading
import time

import httpx

from app import landings as landings_mod
from app.landings import (
    INDEX_ON,
    JOBS_ON_LANDING,
    assign_org_slugs,
    build_catalog_from_jobs,
    catalog_public_view,
    find_landing,
    get_live_catalog,
    hub_membership,
    path_for,
    rebuild_sync,
    schedule_rebuild_after_finish,
    slugify_label,
)


def _job(
    *,
    job_id: str,
    title: str,
    org: str,
    iso: str | None = "KE",
    org_type: str = "ingo",
    sectors: list[str] | None = None,
    functions: list[str] | None = None,
    roles: list[str] | None = None,
    last_seen: str = "2026-12-01T12:00:00+00:00",
    ein: str | None = None,
    excluded_reason: str | None = None,
):
    browse = sectors or []
    return {
        "id": job_id,
        "title": title,
        "org_name": org,
        "country_iso": iso,
        "location_raw": "Nairobi",
        "is_remote": False,
        "deadline": None,
        "apply_url": "https://example.org/apply",
        "last_seen_at": last_seen,
        "org_type": org_type,
        "ein": ein,
        "excluded_reason": excluded_reason,
        "facts": {
            "sectors": browse,
            "sector_primary": [{"browse": b, "label": b, "id": b} for b in browse],
            "functions": functions or [],
            "roles": roles or [],
        },
    }


def test_slugify_and_paths():
    assert slugify_label("WASH & water") == "wash-water"
    assert slugify_label("Finance, Accounting & Audit") == "finance-accounting-audit"
    assert path_for("org", "unicef") == "/org/unicef"
    assert path_for("country", "ke") == "/country/ke"
    assert path_for("hub", "un") == "/hubs/un"
    assert path_for("sector", "health") == "/sector/health"
    assert path_for("function", "finance") == "/function/finance"
    assert path_for("role", "finance-accounting-audit") == "/role/finance-accounting-audit"


def test_org_slug_collision_gets_suffix():
    slugs = assign_org_slugs(["ACME (Kenya)", "ACME Kenya"])
    assert slugs["ACME (Kenya)"] != slugs["ACME Kenya"]
    assert slugs["ACME (Kenya)"].startswith("acme-kenya")
    assert slugs["ACME Kenya"].startswith("acme-kenya")


def test_hub_membership_un_and_humanitarian():
    hubs = hub_membership(
        org_type="un",
        org_name="United Nations",
        title="Humanitarian Affairs Officer",
        browse_sectors=["Humanitarian"],
        country_iso="US",
    )
    assert "un" in hubs
    assert "humanitarian" in hubs
    # Pure Humanitarian browse alone does not force international-development.
    assert "international-development" not in hubs
    # UN roles in the US stay off the US-domestic nonprofit hub.
    assert "nonprofit" not in hubs

    hubs_dev = hub_membership(
        org_type="ingo",
        org_name="Plan International",
        title="Education Specialist",
        browse_sectors=["Education"],
        country_iso="KE",
    )
    assert "ngo" in hubs_dev
    assert "nonprofit" not in hubs_dev
    assert "international-development" in hubs_dev

    hubs_us = hub_membership(
        org_type="ingo",
        org_name="Nature Conservancy",
        title="Program Manager",
        browse_sectors=["Environment"],
        country_iso="US",
        ein="123456789",
    )
    assert "nonprofit" in hubs_us
    assert "ngo" in hubs_us
    assert "remote-nonprofit" not in hubs_us

    hubs_unverified = hub_membership(
        org_type="ingo",
        org_name="Nature Conservancy",
        title="Program Manager",
        browse_sectors=["Environment"],
        country_iso="US",
    )
    assert "nonprofit" not in hubs_unverified
    assert "ngo" in hubs_unverified

    hubs_foundation = hub_membership(
        org_type="foundation",
        org_name="Clinton Foundation",
        title="Program Officer",
        browse_sectors=["Education"],
        country_iso="US",
        is_remote=True,
        ein="987654321",
    )
    assert "foundation" in hubs_foundation
    assert "nonprofit" in hubs_foundation
    assert "remote-nonprofit" in hubs_foundation
    assert "ngo" not in hubs_foundation


def test_us_state_slug_and_catalog():
    from app.landings import us_state_slug_from_location, us_state_slug_from_stored

    assert us_state_slug_from_location("US-CA-Oakland", "US") == "ca"
    assert us_state_slug_from_location("Austin, TX", "US") == "tx"
    assert us_state_slug_from_location("Berlin, DE", "DE") is None
    assert us_state_slug_from_location("Remote", "US") is None
    assert us_state_slug_from_stored("CA") == "ca"
    assert us_state_slug_from_stored("tx") == "tx"
    assert us_state_slug_from_stored(None) is None
    assert us_state_slug_from_stored("XX") is None

    jobs = [
        _job(
            job_id=f"00000000-0000-0000-0000-00000000010{i}",
            title=f"Advisor {i}",
            org="MidPen Housing",
            iso="US",
            org_type="ingo",
            sectors=["Housing"],
            ein="555555555",
        )
        for i in range(5)
    ]
    for j in jobs:
        j["location_raw"] = "San Francisco, CA"
        j["us_state"] = "CA"
    # Location text alone must not put a job on a state page after T2-04.
    location_only = _job(
        job_id="00000000-0000-0000-0000-000000000188",
        title="Location Only",
        org="MidPen Housing",
        iso="US",
        org_type="ingo",
        sectors=["Housing"],
        ein="555555555",
    )
    location_only["location_raw"] = "San Francisco, CA"
    location_only["us_state"] = None
    jobs.append(location_only)
    # Soft-pattern US job without EIN stays off state / nonprofit hubs.
    unverified = _job(
        job_id="00000000-0000-0000-0000-000000000177",
        title="Unverified Advisor",
        org="MidPen Housing",
        iso="US",
        org_type="ingo",
        sectors=["Housing"],
    )
    unverified["location_raw"] = "San Francisco, CA"
    unverified["us_state"] = "CA"
    jobs.append(unverified)
    # US UN role in CA must not enter state or nonprofit hubs.
    un_job = _job(
        job_id="00000000-0000-0000-0000-000000000199",
        title="Humanitarian Affairs Officer",
        org="United Nations",
        iso="US",
        org_type="un",
        sectors=["Humanitarian"],
        ein="111111111",
    )
    un_job["location_raw"] = "San Francisco, CA"
    un_job["us_state"] = "CA"
    jobs.append(un_job)

    catalog = build_catalog_from_jobs(jobs)
    state = next(e for e in catalog if e["kind"] == "state" and e["slug"] == "ca")
    assert state["indexable"] is True
    assert state["count"] == 5
    assert state["path"] == "/state/ca"
    assert state["label"] == "California"
    assert all(j["org_name"] != "United Nations" for j in state["_jobs"])
    nonprofit = next(e for e in catalog if e["kind"] == "hub" and e["slug"] == "nonprofit")
    # 5 verified state jobs + location_only (no state) still counts for nonprofit hub.
    assert nonprofit["count"] == 6
    assert nonprofit["org_count"] == 1
    # Two cohort jobs in a state stay below INDEX_ON (3).
    thin = build_catalog_from_jobs(jobs[:2])
    thin_state = next(e for e in thin if e["kind"] == "state" and e["slug"] == "ca")
    assert thin_state["indexable"] is False
    assert thin_state["count"] == 2


def test_catalog_threshold_and_kinds():
    jobs = []
    # Five UNICEF Health/Finance jobs → org + sector + function indexable
    for i in range(5):
        jobs.append(
            _job(
                job_id=f"00000000-0000-0000-0000-00000000000{i}",
                title=f"Finance Officer {i}",
                org="UNICEF",
                org_type="un",
                sectors=["Health"],
                functions=["Finance"],
                roles=["Finance, Accounting & Audit"],
            )
        )
    # One thin org
    jobs.append(
        _job(
            job_id="00000000-0000-0000-0000-000000000099",
            title="Intern",
            org="Tiny NGO",
            org_type="ngo",
            sectors=["Education"],
            functions=["HR"],
            roles=["HR, Admin & Ops"],
        )
    )

    entries = build_catalog_from_jobs(jobs, index_on=INDEX_ON)
    public = catalog_public_view(entries)
    assert all("_jobs" not in e for e in public)

    by = {(e["kind"], e["slug"]): e for e in entries}
    unicef = by[("org", "unicef")]
    assert unicef["count"] == 5
    assert unicef["org_count"] == 1
    assert unicef["indexable"] is True
    tiny = by[("org", "tiny-ngo")]
    assert tiny["count"] == 1
    assert tiny["org_count"] == 1
    assert tiny["indexable"] is False

    assert by[("country", "ke")]["count"] == 6
    assert by[("sector", "health")]["count"] == 5
    assert by[("sector", "education")]["count"] == 1
    assert by[("function", "finance")]["count"] == 5
    assert by[("role", "finance-accounting-audit")]["count"] == 5
    assert by[("hub", "un")]["count"] == 5

    detail = find_landing(entries, "org", "unicef")
    assert detail is not None
    assert len(detail["jobs"]) == 5
    assert detail["jobs"][0]["apply_url"].startswith("https://")
    assert find_landing(entries, "org", "missing") is None


def test_blank_country_skipped():
    jobs = [
        _job(
            job_id="00000000-0000-0000-0000-000000000001",
            title="Remote Role",
            org="World Relief",
            iso=None,
            sectors=["Humanitarian"],
        )
    ]
    entries = build_catalog_from_jobs(jobs)
    assert not any(e["kind"] == "country" for e in entries)
    assert any(e["kind"] == "org" and e["slug"] == "world-relief" for e in entries)


def test_landing_jobs_capped_newest_first_count_preserved():
    jobs = []
    for i in range(JOBS_ON_LANDING + 20):
        day = 1 + (i % 28)
        jobs.append(
            _job(
                job_id=f"00000000-0000-0000-0000-{i:012d}",
                title=f"Officer {i}",
                org="Big Org",
                last_seen=f"2026-11-{day:02d}T12:00:00+00:00",
            )
        )
    entries = build_catalog_from_jobs(jobs)
    detail = find_landing(entries, "org", "big-org")
    assert detail is not None
    assert detail["count"] == JOBS_ON_LANDING + 20
    assert len(detail["jobs"]) == JOBS_ON_LANDING
    seen = [j["last_seen_at"] for j in detail["jobs"]]
    assert seen == sorted(seen, reverse=True)
    assert detail["jobs"][0]["last_seen_at"] >= detail["jobs"][-1]["last_seen_at"]


def test_get_live_catalog_uses_cache(monkeypatch):
    """Warm path returns the cached list; rebuild_sync refreshes it (T6-03 cold is async)."""
    calls = []

    def fake_load():
        calls.append("load")
        return [
            _job(
                job_id="00000000-0000-0000-0000-000000000001",
                title="Cached Role",
                org="Cached Org",
            )
        ]

    monkeypatch.setattr(landings_mod, "load_open_landing_jobs", fake_load)
    with landings_mod._lock:
        landings_mod._catalog = None
        landings_mod._rebuilding = False
        landings_mod._rebuild_pending = False

    rebuild_sync()
    first = get_live_catalog()
    second = get_live_catalog()
    assert calls == ["load"]
    assert first is not None
    assert first is second
    assert find_landing(first, "org", "cached-org") is not None

    rebuild_sync()
    assert calls == ["load", "load"]


def test_get_live_catalog_cold_returns_none_and_single_flights(monkeypatch):
    """T6-03: cold miss never inlines rebuild_sync; one spawn; concurrent callers share it."""
    spawned = {"n": 0}

    def fake_spawn(*, loop=None):
        spawned["n"] += 1

    with landings_mod._lock:
        landings_mod._catalog = None
        landings_mod._rebuilding = False
        landings_mod._rebuild_pending = False

    monkeypatch.setattr(landings_mod, "_spawn_rebuild_task", fake_spawn)
    monkeypatch.setattr(
        "app.catalogue_rebuild.pass_running", lambda: False, raising=False
    )

    assert get_live_catalog() is None
    assert get_live_catalog() is None
    assert spawned["n"] == 1
    with landings_mod._lock:
        assert landings_mod._rebuilding is True


def test_get_live_catalog_cold_coalesces_with_catalogue_pass(monkeypatch):
    """When the W-57 pass is already running, do not claim a landings-only rebuild."""
    spawned = {"n": 0}

    monkeypatch.setattr(
        landings_mod, "_spawn_rebuild_task", lambda *, loop=None: spawned.__setitem__("n", spawned["n"] + 1)
    )
    monkeypatch.setattr("app.catalogue_rebuild.pass_running", lambda: True)

    with landings_mod._lock:
        landings_mod._catalog = None
        landings_mod._rebuilding = False
        landings_mod._rebuild_pending = False

    assert get_live_catalog() is None
    assert spawned["n"] == 0
    with landings_mod._lock:
        assert landings_mod._rebuilding is False


def test_landings_schedule_skips_when_finish_failed(monkeypatch):
    calls = []

    def boom():
        calls.append("rebuild")
        return 0

    monkeypatch.setattr(landings_mod, "rebuild_sync", boom)
    schedule_rebuild_after_finish(False)
    assert calls == []


def test_landings_http_warming_is_503_with_retry_after(monkeypatch):
    """T6-03: public landings routes answer 503 + Retry-After while the catalog is cold."""
    from fastapi.testclient import TestClient

    import main as main_module

    monkeypatch.setattr(landings_mod, "get_live_catalog", lambda: None)
    client = TestClient(main_module.app)
    catalog = client.get("/api/public/landings")
    assert catalog.status_code == 503
    assert catalog.headers.get("retry-after") == "5"
    assert catalog.json() == {"detail": "Landing catalog warming"}

    detail = client.get("/api/public/landings/org/any-org")
    assert detail.status_code == 503
    assert detail.headers.get("retry-after") == "5"
    assert detail.json() == {"detail": "Landing catalog warming"}


def test_landings_http_unknown_slug_is_404_when_ready(monkeypatch):
    """Ready catalog + unknown slug stays 404 (never a false 404 while warming)."""
    from fastapi.testclient import TestClient

    import main as main_module

    monkeypatch.setattr(landings_mod, "get_live_catalog", lambda: [])
    client = TestClient(main_module.app)
    res = client.get("/api/public/landings/org/does-not-exist")
    assert res.status_code == 404
    assert res.json() == {"detail": "Landing not found"}


def test_healthz_answers_while_landings_catalog_warms(monkeypatch):
    """T6-03: a slow background rebuild must not stall /api/healthz; landings stay 503."""
    from main import app

    started = threading.Event()
    release = threading.Event()

    def slow_rebuild(*, index_on: int = landings_mod.INDEX_ON) -> int:
        started.set()
        release.wait(5)
        return landings_mod.rebuild_from_jobs(
            [
                _job(
                    job_id="00000000-0000-0000-0000-000000000099",
                    title="Warm Role",
                    org="Warm Org",
                )
            ],
            index_on=index_on,
        )

    with landings_mod._lock:
        landings_mod._catalog = None
        landings_mod._rebuilding = False
        landings_mod._rebuild_pending = False
    monkeypatch.setattr(landings_mod, "rebuild_sync", slow_rebuild)
    monkeypatch.setattr("app.catalogue_rebuild.pass_running", lambda: False)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            landings_task = asyncio.create_task(client.get("/api/public/landings"))
            for _ in range(300):
                if started.is_set():
                    break
                await asyncio.sleep(0.01)
            began = time.monotonic()
            health = await client.get("/api/healthz")
            health_after = time.monotonic() - began
            landings_while = await client.get("/api/public/landings")
            release.set()
            first = await landings_task
            return health, health_after, landings_while, first

    try:
        health, health_after, landings_while, first = asyncio.run(scenario())
    finally:
        release.set()
        with landings_mod._lock:
            landings_mod._catalog = None
            landings_mod._rebuilding = False
            landings_mod._rebuild_pending = False

    assert started.is_set()
    assert health.status_code == 200
    assert health_after < 1.0, f"/api/healthz took {health_after:.2f} s"
    assert landings_while.status_code == 503
    assert landings_while.headers.get("retry-after") == "5"
    assert first.status_code == 503
