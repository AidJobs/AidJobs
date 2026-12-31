"""Recommended search order for undated jobs, and roster-title matching.

Owner decision 3 of 30 December 2026; build design section 9 of
docs/architecture/per-job-check-trial-2026-12-30.md, approved 31 December 2026.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

from app import catalogue_incremental as inc
from app import public_job
from app import public_search_index as psi
from contracts.roster import is_roster_title, roster_title_sql

TODAY = date(2026, 12, 31)
FRESH = datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc).isoformat()
STALE = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc).isoformat()


def _row(**over):
    raw = {
        "id": "id-1",
        "title": "Programme Officer",
        "org_name": "Org A",
        "location_raw": "Nairobi, Kenya",
        "country_iso": "KE",
        "is_remote": False,
        "deadline": None,
        "apply_url": "https://example.test/1",
        "last_seen_at": FRESH,
        "org_type": "ngo",
        "facts": {},
        "posted_on": None,
        "first_seen_at": "2026-12-01T00:00:00+00:00",
        "created_at": "2026-11-01T00:00:00+00:00",
    }
    raw.update(over)
    return psi.enrich_index_row(raw)


def _ids(jobs):
    return [j["id"] for j in jobs]


# Shared with apps/frontend/lib/__tests__/siteJobs.test.ts so both sides agree.
AGREE_JOBS = [
    dict(id="d-soon", title="Soon", org="Org A", deadline="2027-01-05",
         last_seen_at=FRESH, posted_on="2026-06-01", first_seen_at="2026-06-02T00:00:00+00:00"),
    dict(id="d-later", title="Later", org="Org B", deadline="2027-02-01",
         last_seen_at=FRESH, posted_on="2026-12-01", first_seen_at="2026-12-01T00:00:00+00:00"),
    dict(id="u-new", title="Vacancy New", org="Org A", deadline=None,
         last_seen_at=FRESH, posted_on="2026-12-20", first_seen_at="2026-12-21T00:00:00+00:00"),
    dict(id="u-old", title="Vacancy Old", org="Org B", deadline=None,
         last_seen_at=FRESH, posted_on="2026-10-01", first_seen_at="2026-10-02T00:00:00+00:00"),
    dict(id="u-roster", title="Talent Pool", org="Org C", deadline=None,
         last_seen_at=FRESH, posted_on="2026-12-25", first_seen_at="2026-12-25T00:00:00+00:00"),
    dict(id="stale-dated", title="Stale Dated", org="Org A", deadline="2027-01-02",
         last_seen_at=STALE, posted_on="2026-01-01", first_seen_at="2026-01-01T00:00:00+00:00"),
    dict(id="stale-vac", title="Stale Vacancy", org="Org B", deadline=None,
         last_seen_at=STALE, posted_on="2026-12-28", first_seen_at="2026-12-28T00:00:00+00:00"),
]
AGREE_ORDER = [
    "d-soon", "d-later", "u-new", "u-old", "u-roster", "stale-dated", "stale-vac",
]


def test_dated_recommended_order_is_unchanged():
    jobs = [
        _row(id="a", title="B Role", org_name="Org A", deadline="2027-01-10"),
        _row(id="b", title="A Role", org_name="Org B", deadline="2027-01-10"),
        _row(id="c", title="C Role", org_name="Org A", deadline="2027-01-05"),
        _row(id="u", title="Undated", org_name="Org C", deadline=None,
             posted_on="2026-12-30"),
    ]
    # Soonest deadline, then title, then id. Undated jobs no longer follow alphabetically.
    assert _ids(psi.recommended_order(jobs, TODAY))[:3] == ["c", "b", "a"]
    assert _ids(psi.sort_by_deadline(jobs, TODAY)) == ["c", "b", "a", "u"]


def test_soonest_deadline_sort_is_unchanged():
    jobs = [
        _row(id="z", title="Zebra", deadline=None, posted_on="2026-12-30"),
        _row(id="a", title="Alpha", deadline=None, posted_on="2026-01-01"),
        _row(id="d", title="Dated", deadline="2027-01-04"),
    ]
    assert _ids(psi.sort_by_deadline(jobs, TODAY)) == ["d", "a", "z"]
    filters = psi.DiscoveryFilters(sort="closing", today=TODAY.isoformat())
    result = psi.search_index(jobs, filters, page=1, size=10)
    assert [i["id"] for i in result["items"]] == ["d", "a", "z"]


def test_undated_vacancies_are_newest_first():
    jobs = [
        _row(id="old", title="Old vacancy", posted_on="2026-09-01",
             first_seen_at="2026-09-02T00:00:00+00:00"),
        _row(id="new", title="New vacancy", posted_on="2026-12-20",
             first_seen_at="2026-12-21T00:00:00+00:00"),
        _row(id="mid", title="Mid vacancy", posted_on="2026-11-01",
             first_seen_at="2026-11-02T00:00:00+00:00"),
        _row(id="dated", title="Dated", deadline="2027-03-01"),
    ]
    assert _ids(psi.recommended_order(jobs, TODAY)) == ["dated", "new", "mid", "old"]


def test_undated_roster_jobs_follow_undated_vacancies():
    jobs = [
        _row(id="roster-new", title="General Application", posted_on="2026-12-28"),
        _row(id="vac-old", title="Finance Officer", posted_on="2026-08-01"),
        _row(id="dated-roster", title="Investigations Officer - (Roster Recruitment)",
             deadline="2027-01-15", posted_on="2026-12-01"),
        _row(id="vac-new", title="Health Officer", posted_on="2026-12-10"),
    ]
    ordered = _ids(psi.recommended_order(jobs, TODAY))
    assert ordered[0] == "dated-roster"
    assert ordered[1:] == ["vac-new", "vac-old", "roster-new"]


def test_jobs_unseen_over_30_days_come_last():
    jobs = [
        _row(id="stale-vac", title="Old listing", last_seen_at=STALE,
             posted_on="2026-12-29"),
        _row(id="fresh-roster", title="Talent Network", posted_on="2026-01-01"),
        _row(id="fresh-vac", title="Officer", posted_on="2026-06-01"),
        _row(id="stale-dated", title="Stale dated", deadline="2027-01-03",
             last_seen_at=STALE),
    ]
    ordered = _ids(psi.recommended_order(jobs, TODAY))
    assert ordered[:2] == ["fresh-vac", "fresh-roster"]
    assert set(ordered[2:]) == {"stale-dated", "stale-vac"}
    assert ordered[-1] in {"stale-dated", "stale-vac"}
    assert ordered.index("fresh-roster") < ordered.index("stale-vac")


def test_listed_on_is_the_earlier_of_posted_on_and_first_seen():
    refreshed = _row(id="r", posted_on="2026-12-20",
                     first_seen_at="2026-10-01T12:00:00+00:00")
    older_post = _row(id="p", posted_on="2026-08-01",
                      first_seen_at="2026-10-01T12:00:00+00:00")
    assert refreshed["listed_on"] == "2026-10-01"
    assert older_post["listed_on"] == "2026-08-01"
    jobs = [refreshed, older_post]
    # The refreshed posting date must not jump the queue.
    assert _ids(psi.recommended_order(jobs, TODAY)) == ["r", "p"]


def test_missing_posted_on_uses_first_seen_then_created_at():
    first = _row(id="fs", posted_on=None, first_seen_at="2026-11-11T00:00:00+00:00",
                 created_at="2026-01-01T00:00:00+00:00")
    created = _row(id="cr", posted_on=None, first_seen_at=None,
                   created_at="2026-12-12T00:00:00+00:00")
    assert first["listed_on"] == "2026-11-11"
    assert created["listed_on"] == "2026-12-12"
    assert _ids(psi.recommended_order([first, created], TODAY)) == ["cr", "fs"]


def test_job_id_breaks_listed_on_ties():
    a = _row(id="aaa", title="Same", posted_on="2026-12-01")
    b = _row(id="bbb", title="Same", posted_on="2026-12-01")
    assert _ids(psi.recommended_order([b, a], TODAY)) == ["aaa", "bbb"]


def test_two_in_a_row_org_limit_applies_inside_each_group():
    jobs = [
        _row(id="d1", title="D1", org_name="Same", deadline="2027-01-02"),
        _row(id="d2", title="D2", org_name="Same", deadline="2027-01-03"),
        _row(id="d3", title="D3", org_name="Same", deadline="2027-01-04"),
        _row(id="d-other", title="Other dated", org_name="Other", deadline="2027-02-01"),
        _row(id="v1", title="V1", org_name="Same", posted_on="2026-12-20"),
        _row(id="v2", title="V2", org_name="Same", posted_on="2026-12-19"),
        _row(id="v3", title="V3", org_name="Same", posted_on="2026-12-18"),
        _row(id="v-other", title="Other vac", org_name="Other", posted_on="2026-01-01"),
        _row(id="r1", title="Talent Pool A", org_name="Same", posted_on="2026-12-20"),
        _row(id="r2", title="Talent Pool B", org_name="Same", posted_on="2026-12-19"),
        _row(id="r3", title="Talent Pool C", org_name="Same", posted_on="2026-12-18"),
        _row(id="r-other", title="General Application", org_name="Other",
             posted_on="2026-01-01"),
    ]
    ordered = psi.recommended_order(jobs, TODAY)
    groups = [
        [j for j in ordered if j.get("deadline")],
        [j for j in ordered if not j.get("deadline") and not j.get("roster_like")],
        [j for j in ordered if not j.get("deadline") and j.get("roster_like")],
    ]
    assert [j["id"] for j in groups[0]][:4] == ["d1", "d2", "d-other", "d3"]
    assert [j["id"] for j in groups[1]] == ["v1", "v2", "v-other", "v3"]
    assert [j["id"] for j in groups[2]] == ["r1", "r2", "r-other", "r3"]
    ids = _ids(ordered)
    assert ids.index("d-other") < ids.index("v1")
    assert ids.index("v-other") < ids.index("r1")


def test_enrich_index_row_sets_listed_on_and_roster_like():
    vac = _row(title="Programme Officer", posted_on="2026-12-01")
    roster = _row(title="Join our Talent Network!", posted_on="2026-12-01")
    assert vac["roster_like"] is False
    assert roster["roster_like"] is True
    card = psi.project_card(roster)
    assert card["listed_on"] == "2026-12-01"
    assert card["roster_like"] is True


def test_public_payload_exposes_listed_on_and_roster_like():
    payload = public_job.public_job_payload({
        "id": "1",
        "title": "Spontaneous application",
        "org_name": "Org",
        "posted_on": "2026-12-20",
        "first_seen_at": "2026-11-01T00:00:00+00:00",
        "created_at": "2026-10-01T00:00:00+00:00",
        "deadline": None,
    })
    assert payload["listed_on"] == "2026-11-01"
    assert payload["roster_like"] is True


def test_digest_key_includes_posted_on_and_first_seen():
    base = inc.DigestRow("abc", FRESH, "ngo", None, None, date(2026, 12, 1),
                         datetime(2026, 12, 2, tzinfo=timezone.utc),
                         datetime(2026, 11, 1, tzinfo=timezone.utc))
    same = inc.DigestRow("abc", STALE, "ngo", None, None, date(2026, 12, 1),
                         datetime(2026, 12, 2, tzinfo=timezone.utc),
                         datetime(2026, 11, 1, tzinfo=timezone.utc))
    moved = inc.DigestRow("abc", FRESH, "ngo", None, None, date(2026, 12, 15),
                          datetime(2026, 12, 2, tzinfo=timezone.utc),
                          datetime(2026, 11, 1, tzinfo=timezone.utc))
    assert base.key() == same.key()
    assert base.key() != moved.key()
    sql = " ".join(inc.digest_rows_sql().split())
    assert "j.posted_on" in sql
    assert "j.first_seen_at" in sql
    assert "j.created_at" in sql


def test_open_job_columns_include_the_sort_dates():
    from app import landings as landings_mod

    cols = " ".join(landings_mod.OPEN_JOB_COLUMNS_SQL.split())
    assert "j.posted_on" in cols
    assert "j.first_seen_at" in cols
    assert "j.created_at" in cols


def test_rules_key_includes_the_roster_pattern():
    key = inc._rules_key()
    from contracts.roster import ROSTER_TITLE_RE

    assert ROSTER_TITLE_RE.pattern in key


def test_python_and_sql_roster_patterns_stay_in_step():
    sql = roster_title_sql("title")
    match = re.search(r"~\* '(.+)'\)\s*$", sql)
    assert match, sql
    pg = match.group(1).replace(r"\y", r"\b")
    compiled = re.compile(pg, re.IGNORECASE)
    titles = [
        "Global Roster: Child Protection",
        "Talent Pool – Communications",
        "General Application",
        "Programme Officer",
        "Call for Expression of Interest (EOI)",
        "General Expression of Interest",
        "General Interest",
        "Spontaneous application",
        "Application Générale",
        "Bolsa de Talento CIMMYT - Postulación General",
        "Initiativbewerbungen",
        "International Consultant Pool",
        "Pitch a Role / General Opportunities",
        "Interested in working at Example?",
        "Global Language Register",
        "On-call Nurse",
        "Substitute Teacher",
        "Instructor General Application",
    ]
    for title in titles:
        assert bool(compiled.search(title)) is is_roster_title(title), title


def test_narrowed_eoi_rule_and_new_roster_patterns():
    assert not is_roster_title("Call for Expression of Interest (EOI)")
    assert not is_roster_title("Call for Expression of Interest")
    assert is_roster_title("General Expression of Interest")
    assert is_roster_title("Speculative Expression of Interest")
    assert is_roster_title("General Interest")
    assert is_roster_title("Spontaneous application")
    assert is_roster_title("Application Générale")
    assert is_roster_title("Bolsa de Talento CIMMYT - Postulación General")
    assert is_roster_title("Initiativbewerbungen")
    assert is_roster_title("International Consultant Pool")
    assert is_roster_title("Pitch a Role / General Opportunities")
    assert is_roster_title("Interested in working at UNICEF?")
    assert is_roster_title("Global Language Register")
    assert not is_roster_title("On-call Nurse")
    assert not is_roster_title("Substitute Teacher")
    assert is_roster_title("RP26 Roster - Finance Analyst")
    assert is_roster_title("Attorney - General Application")


def test_frontend_and_backend_recommended_order_agree():
    jobs = [_row(org_name=j["org"], **{k: v for k, v in j.items() if k != "org"})
            for j in AGREE_JOBS]
    assert _ids(psi.recommended_order(jobs, TODAY)) == AGREE_ORDER


def test_stale_real_vacancy_sits_below_fresh_roster_jobs():
    jobs = [
        _row(id="roster", title="Future Opportunities", posted_on="2026-01-01"),
        _row(id="stale", title="Finance Officer", last_seen_at=STALE,
             posted_on="2026-12-30"),
    ]
    assert _ids(psi.recommended_order(jobs, TODAY)) == ["roster", "stale"]
