"""UX-11 PR 2: PublicSite-parity in-memory search index."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app import public_search_index as psi


def _job(
    *,
    id: str,
    title: str,
    org: str,
    location: str | None = None,
    country_iso: str | None = None,
    is_remote: bool = False,
    deadline: str | None = None,
    last_seen_at: str | None = None,
    org_type: str | None = None,
    facts: dict | None = None,
) -> dict:
    raw = {
        "id": id,
        "title": title,
        "org_name": org,
        "location_raw": location,
        "country_iso": country_iso,
        "is_remote": is_remote,
        "deadline": deadline,
        "apply_url": f"https://example.test/{id}",
        "last_seen_at": last_seen_at,
        "org_type": org_type,
        "facts": facts or {},
    }
    return psi.enrich_index_row(raw)


TODAY = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def _pin_server_day(monkeypatch):
    """The sample jobs' deadlines are fixed days after TODAY, so the server's day is TODAY too.

    Without this the file passed only while the real date was still inside the sample deadlines;
    from 13 December 2026 the "soon" jobs counted as past and two tests failed. The file was not
    run by CI, so nobody saw it (T1-06, ledger W-61).
    """
    monkeypatch.setattr(psi, "_server_today", lambda: TODAY)


@pytest.fixture
def sample_jobs() -> list[dict]:
    soon = (TODAY + timedelta(days=5)).isoformat()
    month = (TODAY + timedelta(days=20)).isoformat()
    later = (TODAY + timedelta(days=45)).isoformat()
    fresh = datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat()
    stale = datetime(2026, 10, 1, tzinfo=timezone.utc).isoformat()
    return [
        _job(
            id="ke-1",
            title="Programme Officer",
            org="UNICEF",
            location="Nairobi, Kenya",
            country_iso="KE",
            deadline=soon,
            last_seen_at=fresh,
            org_type="un",
            facts={
                "sectors": ["Education"],
                "contract": "Fixed term",
                "level": "Mid-career",
                "remote": False,
            },
        ),
        _job(
            id="remote-1",
            title="Remote Sensing Analyst",
            org="Plan International",
            location="Remote",
            is_remote=True,
            deadline=month,
            last_seen_at=fresh,
            org_type="ingo",
            facts={
                "sectors": ["Climate"],
                "remote": True,
                "modality": "Home-based",
                "rolling": False,
            },
        ),
        _job(
            id="roster-1",
            title="Global Roster Consultant",
            org="UNDP",
            location="Multiple countries",
            deadline=None,
            last_seen_at=fresh,
            org_type="un",
            facts={"sectors": ["Humanitarian"], "rolling": True, "openTo": "International"},
        ),
        _job(
            id="stale-1",
            title="Old Listing",
            org="UNICEF",
            location="Kampala, Uganda",
            country_iso="UG",
            deadline=later,
            last_seen_at=stale,
            org_type="un",
            facts={"sectors": ["Health"], "language": "French"},
        ),
        _job(
            id="other-1",
            title="Field Coordinator",
            org="Local NGO",
            location="Somewhereville",
            deadline=soon,
            last_seen_at=fresh,
            org_type="ngo",
            facts={"sectors": ["Education"], "level": "Entry"},
        ),
    ]


def test_location_scope_package_a_no_remote_bucket():
    remote_only = _job(
        id="r",
        title="Advisor",
        org="Org",
        location="Remote",
        is_remote=True,
        facts={"remote": True},
    )
    assert remote_only["location_scope"] == "unlisted"
    assert remote_only["country_filter_key"] == psi.NONE_KEY
    assert psi.is_remote_modality(remote_only) is True

    with_iso = _job(
        id="k",
        title="Advisor",
        org="Org",
        location="Nairobi (Remote)",
        country_iso="KE",
        is_remote=True,
        facts={"remote": True},
    )
    assert with_iso["location_scope"] == "country"
    assert with_iso["country_filter_key"] == "KE"


def test_matches_text_and_tokens(sample_jobs):
    ke = next(j for j in sample_jobs if j["id"] == "ke-1")
    remote = next(j for j in sample_jobs if j["id"] == "remote-1")
    assert psi.matches_text(ke, "programme unicef") is True
    assert psi.matches_text(ke, "climate") is False
    assert psi.matches_text(remote, "home-based") is True

    assert psi.job_matches_mentions(ke, [("org", "UNICEF")]) is True
    assert psi.job_matches_mentions(ke, [("org", "UNICEF"), ("sector", "Education")]) is True
    assert psi.job_matches_mentions(ke, [("org", "UNICEF"), ("sector", "Climate")]) is False
    # AND across kinds, OR within kind
    assert psi.job_matches_mentions(ke, [("org", "UNICEF"), ("org", "UNDP")]) is True
    assert psi.job_matches_mentions(remote, [("work", "Remote")]) is True
    roster = next(j for j in sample_jobs if j["id"] == "roster-1")
    assert psi.job_matches_mentions(roster, [("hub", "un")]) is True
    assert psi.job_matches_mentions(roster, [("hub", "humanitarian")]) is True


def test_deadline_buckets(sample_jobs):
    filters = psi.DiscoveryFilters(deadlines=["soon"], today=TODAY.isoformat())
    matched = [j for j in sample_jobs if psi.job_matches(j, filters)]
    assert {j["id"] for j in matched} == {"ke-1", "other-1"}

    rolling = psi.DiscoveryFilters(deadlines=["rolling"], today=TODAY.isoformat())
    assert [j["id"] for j in sample_jobs if psi.job_matches(j, rolling)] == ["roster-1"]


def test_country_and_work_filters(sample_jobs):
    country = psi.DiscoveryFilters(countries=["KE"], today=TODAY.isoformat())
    assert [j["id"] for j in sample_jobs if psi.job_matches(j, country)] == ["ke-1"]

    global_f = psi.DiscoveryFilters(countries=[psi.GLOBAL_ROSTER_KEY], today=TODAY.isoformat())
    assert [j["id"] for j in sample_jobs if psi.job_matches(j, global_f)] == ["roster-1"]

    other = psi.DiscoveryFilters(countries=[psi.OTHER_PLACES_KEY], today=TODAY.isoformat())
    assert [j["id"] for j in sample_jobs if psi.job_matches(j, other)] == ["other-1"]

    none = psi.DiscoveryFilters(countries=[psi.NONE_KEY], today=TODAY.isoformat())
    assert [j["id"] for j in sample_jobs if psi.job_matches(j, none)] == ["remote-1"]

    work = psi.DiscoveryFilters(work=["Remote"], today=TODAY.isoformat())
    assert [j["id"] for j in sample_jobs if psi.job_matches(j, work)] == ["remote-1"]


def test_facet_skip_semantics(sample_jobs):
    filters = psi.DiscoveryFilters(
        orgs=["UNICEF"],
        include_facets=True,
        today=TODAY.isoformat(),
    )
    facets = psi.build_facets(sample_jobs, filters)
    # Org menu skips org filter → both UNICEF and others appear
    assert facets["org"]["UNICEF"] == 2
    assert facets["org"]["Plan International"] == 1
    # Country counts still apply org filter
    assert facets["country"].get("KE") == 1
    assert facets["country"].get("UG") == 1
    assert "Plan International" not in (
        {j["org_name"] for j in sample_jobs if psi.job_matches(j, filters)}
    )


def test_recommended_order_interleaves_orgs(sample_jobs):
    ordered = psi.recommended_order(sample_jobs, TODAY)
    ids = [j["id"] for j in ordered]
    # Stale UNICEF last among deadline sorts for stale block
    assert ids[-1] == "stale-1"
    # Fresh UNICEF should not occupy three consecutive slots when others remain
    fresh_ids = [i for i in ids if i != "stale-1"]
    for i in range(len(fresh_ids) - 2):
        window = fresh_ids[i : i + 3]
        orgs = [
            next(j["org_name"] for j in sample_jobs if j["id"] == fid)
            for fid in window
        ]
        if orgs[0] == orgs[1] == orgs[2]:
            pytest.fail(f"three consecutive same org: {orgs}")


def test_search_index_paging_stable(sample_jobs):
    filters = psi.DiscoveryFilters(sort="closing", today=TODAY.isoformat())
    page1 = psi.search_index(sample_jobs, filters, page=1, size=2, view="card")
    page2 = psi.search_index(sample_jobs, filters, page=2, size=2, view="card")
    ids = [i["id"] for i in page1["items"]] + [i["id"] for i in page2["items"]]
    assert len(ids) == len(set(ids))
    assert page1["total"] == 5
    assert set(page1["items"][0].keys()) >= {
        "id",
        "title",
        "org_name",
        "location_raw",
        "facts",
    }


def test_wants_discovery_path_preserves_legacy_unfiltered():
    assert psi.wants_discovery_path() is False
    assert psi.wants_discovery_path(sort="newest") is False
    assert psi.wants_discovery_path(countries=["KE"]) is False
    assert psi.wants_discovery_path(sort="recommended") is True
    assert psi.wants_discovery_path(orgs=["UNICEF"]) is True
    assert psi.wants_discovery_path(countries=["__global"]) is True
    assert psi.wants_discovery_path(facets=True) is True
    assert psi.wants_discovery_path(discovery=True) is True


def test_open_to_facet_folds_nationals(sample_jobs):
    filters = psi.DiscoveryFilters(open_to=["International"], today=TODAY.isoformat())
    matched = [j["id"] for j in sample_jobs if psi.job_matches(j, filters)]
    assert matched == ["roster-1"]
    none_pick = psi.DiscoveryFilters(open_to=[psi.NONE_KEY], today=TODAY.isoformat())
    assert "roster-1" not in [
        j["id"] for j in sample_jobs if psi.job_matches(j, none_pick)
    ]


def test_query_discovery_uses_cache(monkeypatch, sample_jobs):
    monkeypatch.setattr(psi, "get_live_index", lambda: sample_jobs)
    filters = psi.DiscoveryFilters(
        sectors=["Education"],
        sort="closing",
        today=TODAY.isoformat(),
        include_open_count=True,
        include_facets=True,
    )
    result = psi.query_discovery(filters, page=1, size=10, view="card")
    assert result["source"] == "index"
    assert result["total"] == 2
    assert result["open_count"] == 5
    assert "Education" in result["facets"]["sector"]
    assert {i["id"] for i in result["items"]} == {"ke-1", "other-1"}


def test_query_discovery_warming_does_not_wait(monkeypatch):
    """Cold path must return immediately with source=warming (no 30s stack under load)."""
    spawned = {"n": 0}

    def fake_spawn(*, loop=None):
        spawned["n"] += 1

    with psi._cv:
        psi._index = []
        psi._built = False
        psi._rebuilding = False
        psi._rebuild_pending = False
        psi._tombstones.clear()
    monkeypatch.setattr(psi, "_spawn_rebuild_task", fake_spawn)
    filters = psi.DiscoveryFilters(
        today=TODAY.isoformat(),
        include_open_count=True,
        include_facets=True,
    )
    result = psi.query_discovery(filters, page=2, size=10, view="card")
    assert result == {
        "items": [],
        "total": 0,
        "page": 2,
        "size": 10,
        "source": "warming",
        "open_count": 0,
        "facets": {},
    }
    assert spawned["n"] == 1
    # Second call while rebuild claimed must not stack another spawn.
    with psi._cv:
        psi._rebuilding = True
    result2 = psi.query_discovery(filters, page=1, size=5)
    assert result2["source"] == "warming"
    assert spawned["n"] == 1


def test_index_ready_flag():
    with psi._cv:
        psi._built = False
    assert psi.index_ready() is False
    with psi._cv:
        psi._built = True
    assert psi.index_ready() is True


def test_past_deadline_not_soon_and_dropped_from_open_set():
    past = _job(
        id="past-1",
        title="Closed Yesterday",
        org="Org",
        deadline=(TODAY - timedelta(days=1)).isoformat(),
        last_seen_at=datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat(),
        facts={},
    )
    assert past["_deadline_date"] is not None
    days = psi.days_left(past["_deadline_date"], TODAY)
    assert days == -1
    assert psi.matches_deadline_bucket(days=days, rolling=False, bucket="soon") is False
    assert psi.is_still_open(past, server_today=TODAY) is False

    filters = psi.DiscoveryFilters(sort="closing", today=TODAY.isoformat(), include_open_count=True)
    result = psi.search_index([past], filters, page=1, size=10, view="card")
    assert result["total"] == 0
    assert result["open_count"] == 0


def test_visitor_today_hides_utc_still_open_deadlines():
    """East-of-UTC visitors: server UTC still open for deadline=UTC-today; local clock is next day.

    Recommended sort puts soonest first, so page 1 was all visitor-past rows and PublicSite
    emptied the list with client isOpen — side panel / @ search looked broken.
    """
    utc_today = TODAY
    visitor_today = TODAY + timedelta(days=1)
    utc_closing = _job(
        id="utc-today",
        title="Closes on UTC today",
        org="Org",
        deadline=utc_today.isoformat(),
        last_seen_at=datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat(),
        facts={},
    )
    still_open = _job(
        id="later",
        title="Closes later",
        org="Org",
        deadline=(visitor_today + timedelta(days=5)).isoformat(),
        last_seen_at=datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat(),
        facts={},
    )
    assert psi.is_still_open(utc_closing, server_today=utc_today) is True
    assert (
        psi.is_open_for_visitor(
            utc_closing, visitor_today=visitor_today, server_today=utc_today
        )
        is False
    )
    assert (
        psi.is_open_for_visitor(
            still_open, visitor_today=visitor_today, server_today=utc_today
        )
        is True
    )

    monkey_today = utc_today

    def _fixed_server_today() -> date:
        return monkey_today

    import app.public_search_index as mod

    original = mod._server_today
    mod._server_today = _fixed_server_today
    try:
        filters = psi.DiscoveryFilters(
            sort="recommended",
            today=visitor_today.isoformat(),
            include_open_count=True,
            include_facets=True,
        )
        result = psi.search_index(
            [utc_closing, still_open], filters, page=1, size=10, view="card"
        )
    finally:
        mod._server_today = original

    assert result["total"] == 1
    assert result["open_count"] == 1
    assert result["items"][0]["id"] == "later"
    assert result["facets"]["deadline"]["soon"] == 1


def test_drop_ids_removes_from_cache(monkeypatch):
    row = _job(id="gone", title="X", org="Y", facts={})
    with psi._cv:
        psi._index = [row]
        psi._built = True
        psi._tombstones.clear()
    assert psi.drop_ids(["gone"]) == 1
    assert psi.get_cached_index() == []
    with psi._cv:
        assert psi._built is True
        assert "gone" in psi._tombstones


def _open_row(job_id: str, title: str) -> dict:
    return {
        "id": job_id,
        "title": title,
        "org_name": "Org",
        "location_raw": "Nairobi, Kenya",
        "country_iso": "KE",
        "is_remote": False,
        "deadline": None,
        "apply_url": f"https://ex.test/{job_id}",
        "last_seen_at": datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat(),
        "org_type": "ngo",
        "facts": {},
    }


def test_rebuild_excludes_ids_tombstoned_during_load(monkeypatch):
    kept = _job(id="keep", title="Keep", org="Org", country_iso="KE", facts={})
    ghost = _job(id="ghost", title="Ghost", org="Org", country_iso="KE", facts={})

    def fake_load():
        # Delete commits while SELECT is in flight.
        psi.drop_ids(["ghost"])
        return [_open_row("keep", "Keep"), _open_row("ghost", "Ghost")]

    monkeypatch.setattr(psi, "load_open_landing_jobs", fake_load)
    with psi._cv:
        psi._index = [kept, ghost]
        psi._built = True
        psi._tombstones.clear()
    n = psi.rebuild_sync()
    assert n == 1
    assert {j["id"] for j in psi.get_cached_index()} == {"keep"}
    with psi._cv:
        assert "ghost" in psi._tombstones


def test_rebuild_publishes_restored_id_after_prior_tombstone(monkeypatch):
    """Admin restore: id was tombstoned, then open again before this load — must reappear."""
    row = _job(id="back", title="Back", org="Org", country_iso="KE", facts={})

    def fake_load():
        return [_open_row("back", "Back")]

    monkeypatch.setattr(psi, "load_open_landing_jobs", fake_load)
    with psi._cv:
        psi._index = []
        psi._built = True
        psi._tombstones = {"back"}
    n = psi.rebuild_sync()
    assert n == 1
    assert {j["id"] for j in psi.get_cached_index()} == {"back"}
    with psi._cv:
        assert "back" not in psi._tombstones
    assert row["id"] == "back"


def test_facet_skip_limits_returned_facets(sample_jobs):
    filters = psi.DiscoveryFilters(
        orgs=["UNICEF"],
        include_facets=True,
        facet_skip=["org"],
        today=TODAY.isoformat(),
    )
    facets = psi.build_facets(sample_jobs, filters)
    assert set(facets.keys()) == {"org"}
    assert facets["org"]["UNICEF"] == 2


def test_full_facets_include_composer_catalog_dims(sample_jobs):
    """UX-11 PR 3: unfiltered facets carry role/function/hub/title for the composer catalog."""
    filters = psi.DiscoveryFilters(include_facets=True, today=TODAY.isoformat())
    facets = psi.build_facets(sample_jobs, filters)
    assert "org" in facets
    assert "role" in facets
    assert "function" in facets
    assert "hub" in facets
    assert "title" in facets


def test_work_mention_requires_remote_key(sample_jobs):
    remote = next(j for j in sample_jobs if j["id"] == "remote-1")
    assert psi.job_matches_mentions(remote, [("work", "Remote")]) is True
    assert psi.job_matches_mentions(remote, [("work", "On-site")]) is False


def test_q_and_filter_caps():
    long_q = "x" * 500
    filters = psi.DiscoveryFilters(
        q=long_q,
        orgs=[f"Org{i}" for i in range(100)],
        today=TODAY.isoformat(),
    )
    assert len(filters.q) == psi.MAX_Q_LEN
    assert len(filters.orgs) == psi.MAX_FILTER_VALUES
