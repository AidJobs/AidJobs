"""Search speed: the faster text match, the once-per-request text filter and the answer cache
must give exactly the answers the slower code gave."""
from __future__ import annotations

import re
from datetime import date, timedelta

import pytest

from app import public_search_index as psi
from app.text_match import (
    _WORD_RE,
    _ignorable_query_token,
    _token_variants,
    compile_text_query,
    fold_token,
    haystack_tokens,
    light_stem,
    match_compiled,
    matches_text_query,
)

TODAY = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def _pin_server_day(monkeypatch):
    """The sample deadlines are fixed days after TODAY, so the server's day is TODAY too.

    Without this the file compared answers over a set that shrank as the real date moved on, and
    would have gone empty after 22 January 2027. Not run by CI until T1-06 (ledger W-61).
    """
    monkeypatch.setattr(psi, "_server_today", lambda: TODAY)


def _legacy_matches_text_query(haystack: str, query: str) -> bool:
    """The matcher as it was before the speed-up, kept here as the reference."""
    q = (query or "").strip().lower()
    if not q:
        return True
    hay = (haystack or "").lower().replace("\u2019", "'")
    hay_folded: set[str] = set()
    for m in _WORD_RE.finditer(hay):
        f = fold_token(m.group(0))
        hay_folded.add(f)
        hay_folded.add(light_stem(f))
    for raw in q.split():
        if not raw or _ignorable_query_token(raw):
            continue
        variants = _token_variants(raw)
        ok = any(v in hay_folded or light_stem(v) in hay_folded for v in variants)
        if not ok and "-" in raw:
            escaped = re.escape(raw)
            pattern = rf"(?<![0-9a-z\u00c0-\u024f]){escaped}(?![0-9a-z\u00c0-\u024f])"
            if re.search(pattern, hay, re.I):
                ok = True
        if not ok:
            return False
    return True


HAYSTACKS = [
    "Programme Officer UNICEF Nairobi Kenya Kenya",
    "Remote Sensing Analyst Plan International remote home-based",
    "Global Roster Consultant UNDP global roster",
    "Climate & Resilience Specialist Brazil",
    "Partnerships Officer UNICEF",
    "Consultant Italy Remote / Home-based",
    "Monitoring Officer UNICEF",
    "Senior Adviser Washington DC United States",
    "machines a usage intensif",
    "Responsable de l\u2019organisation Dakar Sénégal",
    "Organization Development Lead Geneva",
    "",
]
QUERIES = [
    "", "   ", "officer", "programme", "program", "monitor", "monitoring", "partnership",
    "home-based", "home based", "climate & resilience", "&", "- -", "usa", "wash",
    "organisation", "organization", "l\u2019organisation", "sénégal", "remote sensing",
    "officer unicef", "officer nowhere", "global roster", "x" * 50,
]


@pytest.mark.parametrize("query", QUERIES)
def test_compiled_match_is_the_same_as_the_legacy_matcher(query):
    compiled = compile_text_query(query)
    for hay in HAYSTACKS:
        expected = _legacy_matches_text_query(hay, query)
        assert matches_text_query(hay, query) is expected, (hay, query)
        assert match_compiled(compiled, hay) is expected, (hay, query)
        assert match_compiled(compiled, hay, haystack_tokens(hay)) is expected, (hay, query)


def _job(id, title, org, location=None, iso=None, deadline=None, facts=None, is_remote=False):
    return psi.enrich_index_row(
        {
            "id": id,
            "title": title,
            "org_name": org,
            "location_raw": location,
            "country_iso": iso,
            "is_remote": is_remote,
            "deadline": deadline,
            "apply_url": f"https://example.test/{id}",
            "last_seen_at": "2026-12-01T00:00:00+00:00",
            "org_type": "ingo",
            "facts": facts or {},
        }
    )


@pytest.fixture
def jobs():
    soon = (TODAY + timedelta(days=5)).isoformat()
    later = (TODAY + timedelta(days=45)).isoformat()
    rows = []
    titles = ["Programme Officer", "WASH Specialist", "Finance Manager", "Field Coordinator"]
    places = [
        ("Nairobi, Kenya", "KE"),
        ("Kampala, Uganda", "UG"),
        ("Remote", None),
        ("Geneva", "CH"),
    ]
    for i in range(40):
        loc, iso = places[i % 4]
        rows.append(
            _job(
                f"j{i}",
                f"{titles[i % 4]} {i}",
                f"Org {i % 5}",
                loc,
                iso,
                soon if i % 2 else later,
                {
                    "sectors": ["Education" if i % 3 else "Health"],
                    "contract": "Fixed term" if i % 2 else None,
                },
                is_remote=(loc == "Remote"),
            )
        )
    return rows


def test_every_index_row_carries_its_search_tokens(jobs):
    for row in jobs:
        assert row["search_tokens"] == haystack_tokens(row["search_haystack"])


CASES = [
    dict(),
    dict(q="officer"),
    dict(q="programme officer", include_facets=True),
    dict(q="officer", countries=["KE"], include_facets=True),
    dict(
        q="wash", orgs=["Org 1"], sectors=["Education"], include_facets=True,
        include_open_count=True,
    ),
    dict(mentions=["country:KE"], include_facets=True),
    dict(q="manager", mentions=["org:Org 2"], include_facets=True),
    dict(q="officer", include_facets=True, facet_skip=["country", "org"]),
    dict(q="nomatchanywhere", include_facets=True),
    dict(deadlines=["soon"], q="field", include_facets=True),
    # Several filters at once, so a job can fail more than one and a group's own filter is skipped.
    dict(countries=["KE", "UG"], orgs=["Org 1", "Org 3"], include_facets=True),
    dict(countries=["KE"], sectors=["Education"], contract=["Fixed term"], include_facets=True),
    dict(
        orgs=["Org 0"], work=["Remote"], deadlines=["soon", "later"], q="specialist",
        include_facets=True,
    ),
    dict(day=(TODAY + timedelta(days=5)).isoformat(), countries=["KE"], include_facets=True),
    dict(open_to=["International"], level=["Entry"], language=["French"], include_facets=True),
]


@pytest.mark.parametrize("kwargs", CASES)
def test_text_filtered_once_gives_the_same_matches_and_facets_as_testing_every_pass(jobs, kwargs):
    filters = psi.DiscoveryFilters(today=TODAY.isoformat(), **kwargs)
    result = psi.search_index(jobs, filters, page=1, size=100)

    # Reference: the slow way, text and mentions re-tested inside every pass.
    open_jobs = [
        j for j in jobs
        if psi.is_open_for_visitor(j, visitor_today=filters.today, server_today=psi._server_today())
    ]
    matched = [j for j in open_jobs if psi.job_matches(j, filters)]
    assert result["total"] == len(matched)
    assert {i["id"] for i in result["items"]} == {j["id"] for j in matched}
    if filters.include_facets:
        assert result["facets"] == psi.build_facets(open_jobs, filters, fast=False)
        # And the fast path agrees whether or not the caller already applied the text test.
        assert result["facets"] == psi.build_facets(open_jobs, filters)


def test_rows_without_precomputed_tokens_still_match(jobs):
    bare = [{k: v for k, v in j.items() if k != "search_tokens"} for j in jobs]
    filters = psi.DiscoveryFilters(q="officer", today=TODAY.isoformat())
    assert psi.search_index(bare, filters)["total"] == psi.search_index(jobs, filters)["total"]


class TestAnswerCache:
    @pytest.fixture(autouse=True)
    def fresh_cache(self):
        psi.clear_result_cache()
        yield
        psi.clear_result_cache()

    def test_repeat_request_is_served_from_the_cache(self, monkeypatch, jobs):
        monkeypatch.setattr(psi, "get_live_index", lambda: jobs)
        calls = {"n": 0}
        real = psi.search_index

        def counting(*a, **k):
            calls["n"] += 1
            return real(*a, **k)

        monkeypatch.setattr(psi, "search_index", counting)
        def f():
            return psi.DiscoveryFilters(q="officer", today=TODAY.isoformat(), include_facets=True)

        first = psi.query_discovery(f(), page=1, size=30, view="card")
        second = psi.query_discovery(f(), page=1, size=30, view="card")
        assert calls["n"] == 1
        assert first == second

    def test_a_different_request_is_not_served_from_the_cache(self, monkeypatch, jobs):
        monkeypatch.setattr(psi, "get_live_index", lambda: jobs)
        def ask(q, page, size):
            filters = psi.DiscoveryFilters(q=q, today=TODAY.isoformat())
            return psi.query_discovery(filters, page=page, size=size)

        a = ask("officer", 1, 30)
        b = ask("wash", 1, 30)
        c = ask("officer", 2, 5)
        assert a["total"] != b["total"] or a["items"] != b["items"]
        assert c["page"] == 2 and c["size"] == 5

    def test_changing_a_returned_answer_does_not_change_the_cached_one(self, monkeypatch, jobs):
        monkeypatch.setattr(psi, "get_live_index", lambda: jobs)
        def filters():
            return psi.DiscoveryFilters(q="officer", today=TODAY.isoformat())

        first = psi.query_discovery(filters(), page=1, size=30)
        first["items"].clear()
        first["total"] = -1
        again = psi.query_discovery(filters(), page=1, size=30)
        assert again["total"] > 0 and again["items"]

    def test_dropping_a_job_is_never_hidden_by_the_cache(self, monkeypatch, jobs):
        with psi._cv:
            psi._index = list(jobs)
            psi._built = True
            psi._tombstones.clear()
        try:
            def filters():
                return psi.DiscoveryFilters(q="officer", today=TODAY.isoformat())

            before = psi.query_discovery(filters(), page=1, size=100)
            victim = before["items"][0]["id"]
            psi.drop_ids([victim])
            after = psi.query_discovery(filters(), page=1, size=100)
            assert victim not in {i["id"] for i in after["items"]}
            assert after["total"] == before["total"] - 1
        finally:
            with psi._cv:
                psi._index = []
                psi._tombstones.clear()

    def test_a_rebuild_is_never_hidden_by_the_cache(self, jobs):
        def raw(j):
            return {
                "id": j["id"], "title": j["title"], "org_name": j["org_name"],
                "location_raw": j["location_raw"], "country_iso": j["country_iso"],
                "deadline": j["deadline"], "facts": j["facts"], "org_type": "ingo",
                "last_seen_at": "2026-12-01T00:00:00+00:00",
            }

        try:
            psi.rebuild_from_jobs([raw(j) for j in jobs])
            def filters():
                return psi.DiscoveryFilters(q="officer", today=TODAY.isoformat())

            before = psi.query_discovery(filters(), page=1, size=100)
            psi.rebuild_from_jobs([raw(j) for j in jobs[4:]])
            after = psi.query_discovery(filters(), page=1, size=100)
            assert after["total"] < before["total"]
        finally:
            with psi._cv:
                psi._index = []
                psi._tombstones.clear()
