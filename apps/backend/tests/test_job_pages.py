"""Which job pages a crawl opens (W-09, W-36) and the observation path (W-36). No database."""
import sys
from datetime import date, datetime, timezone

import pytest

from contracts.admission import page_verdicts
from contracts.expiry import RETURN_ON_SIGHT_SQL
from contracts.persist import observation_link, observe_known
from crawler_v2 import job_pages
from crawler_v2.job_pages import (
    ROTATION_CRAWLS,
    SITES_WAF_BLANK_DESC_ENRICH_CAP,
    SITES_WAF_EARLY_STOP_KNOWN_CAP,
    SITES_WAF_ENRICH_QUIET_SECONDS,
    SITES_WAF_LISTING_PAGE_SKIP,
    STRIP_WHITESPACE,
    PagePlan,
    api_detail_reads,
    blank_desc_enrich_candidate,
    choose_pages,
    is_unicef_sites_careers_url,
    keep_saved_row,
    link_key,
    rotation_bucket,
    saved_job,
    saved_listing_match,
    select_blank_desc_jobs,
    sites_waf_known_cap,
    sites_waf_skip_job_pages,
    skip_saved_detail,
)

TODAY = date(2026, 11, 11)
WHEN = datetime(2026, 11, 11, 9, 0, tzinfo=timezone.utc)


def _row(n, **fields):
    return {"title": f"Officer {n}", "apply_url": f"https://jobs.example/job/{n}/officer", **fields}


def _plan(rows, saved=None, *, verdicts=None, run_number=0, **caps) -> PagePlan:
    verdicts = page_verdicts(rows, "html") if verdicts is None else verdicts
    by_link = {}
    for url, job in (saved or {}).items():
        by_link.setdefault(observation_link(url), []).append(job)
    return choose_pages(rows, verdicts, by_link, today=TODAY, run_number=run_number, **caps)


def _never_in_turn(job_id_prefix, run_number):
    """A job id whose rotation bucket is not this run's turn."""
    n = 0
    while rotation_bucket(f"{job_id_prefix}{n}") == run_number % ROTATION_CRAWLS:
        n += 1
    return f"{job_id_prefix}{n}"


# ---------------------------------------------------------------------------
# Admission's verdicts, without stamping a row.
# ---------------------------------------------------------------------------


def test_page_verdicts_name_admitted_and_thin_rows_and_leave_out_junk():
    rows = [
        _row(1, location_raw="Nairobi, Kenya"),
        _row(2),
        {"title": "About us", "apply_url": "https://jobs.example/about"},
        {"title": "Careers home", "apply_url": "https://jobs.example/"},
    ]
    before = [dict(row) for row in rows]
    assert page_verdicts(rows, "html") == {0: "admitted", 1: "thin_vacancy"}
    assert rows == before, "no row is stamped or changed"


# ---------------------------------------------------------------------------
# New vacancies.
# ---------------------------------------------------------------------------


def test_new_vacancies_are_opened_up_to_the_cap():
    rows = [_row(n) for n in range(1, 6)]
    plan = _plan(rows, new_cap=3)
    assert len(plan.open) == 3
    assert plan.open | plan.unconfirmed == {0, 1, 2, 3, 4}
    assert not plan.open & plan.unconfirmed, "thin and over the cap: held back"
    assert plan.listing_only == plan.saved == set()


def test_no_new_vacancy_waits_behind_the_same_others_every_crawl():
    rows = [_row(n) for n in range(1, 21)]
    opened = set()
    for run_number in range(7):  # ceil(20 / 3) crawls
        opened |= _plan(rows, run_number=run_number, new_cap=3).open
    assert opened == set(range(20))


def test_a_structured_posting_without_its_fields_is_a_row_its_page_can_cure():
    rows = [{"title": "Officer", "apply_url": "https://jobs.example/careers/officer",
             "record_class": "job_posting"}]
    assert page_verdicts(rows, "html") == {0: "thin_vacancy"}
    assert _plan(rows).open == {0}


def test_a_new_vacancy_over_the_cap_the_listing_admits_is_saved_from_the_listing():
    rows = [_row(1), _row(2, deadline="2026-12-01")]
    for run_number in range(2):
        plan = _plan(rows, run_number=run_number, new_cap=1)
        assert len(plan.open) == 1
        assert 1 not in plan.unconfirmed, "admitted by its listing: saved from it, never held"
        assert plan.unconfirmed == {0} - plan.open, "thin and over the cap: held back"
        assert 1 not in plan.listing_only, "new, so not a saved job read from its listing"


def test_junk_rows_are_never_opened():
    rows = [{"title": "About us", "apply_url": "https://jobs.example/about"}, _row(1)]
    plan = _plan(rows)
    assert plan.open == {1}
    assert 0 not in plan.unconfirmed | plan.listing_only


# ---------------------------------------------------------------------------
# Saved jobs.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("deadline", ["2026-11-08", "2026-11-11", "2026-11-14"])
def test_a_saved_jobs_page_is_reopened_within_three_days_of_its_deadline(deadline):
    job = saved_job(_never_in_turn("near-", 0), deadline, hidden=False)
    plan = _plan([_row(1)], {_row(1)["apply_url"]: job})
    assert plan.open == {0}


@pytest.mark.parametrize("deadline", ["2026-11-07", "2026-11-15", None, "not a date"])
def test_a_saved_jobs_page_is_otherwise_read_from_the_listing(deadline):
    job = saved_job(_never_in_turn("far-", 0), deadline, hidden=False)
    plan = _plan([_row(1)], {_row(1)["apply_url"]: job})
    assert plan.open == set()
    assert plan.listing_only == {0}


def test_the_rotation_reopens_each_saved_job_once_in_seven_crawls():
    rows = [_row(n) for n in range(1, 30)]
    saved = {row["apply_url"]: saved_job(f"job-{i}", None, hidden=False)
             for i, row in enumerate(rows)}
    opened = {index: 0 for index in range(len(rows))}
    for run_number in range(100, 100 + ROTATION_CRAWLS):
        plan = _plan(rows, saved, run_number=run_number, known_cap=len(rows))
        for index in plan.open:
            opened[index] += 1
        assert plan.open | plan.listing_only == set(range(len(rows)))
    assert set(opened.values()) == {1}


@pytest.mark.parametrize("run_number", [0, 1, 6, 7, 13, 700])
def test_a_saved_job_is_reopened_exactly_on_its_rotation_turn(run_number):
    rows = [_row(n) for n in range(1, 15)]
    saved = {row["apply_url"]: saved_job(f"turn-{i}", None, hidden=False)
             for i, row in enumerate(rows)}
    plan = _plan(rows, saved, run_number=run_number, known_cap=len(rows))
    expected = {i for i in range(len(rows))
                if rotation_bucket(f"turn-{i}") == run_number % ROTATION_CRAWLS}
    assert plan.open == expected
    assert plan.saved == set(range(len(rows)))


@pytest.mark.parametrize("count", [21, 39])
def test_no_saved_job_waits_behind_the_same_others_when_its_turn_is_over_the_cap(count):
    # 21 rows with a cap of 3: a start moved on every crawl rather than every turn would move
    # 7 x 3 = 21 places a turn, back to where it was, and reach only three of them.
    rows = [_row(n) for n in range(1, count + 1)]
    ids = [next(f"cap-{i}-{k}" for k in range(1000) if rotation_bucket(f"cap-{i}-{k}") == 0)
           for i in range(len(rows))]
    saved = {row["apply_url"]: saved_job(ids[i], None, hidden=False)
             for i, row in enumerate(rows)}
    opened = set()
    for turn in range(-(-count // 3)):  # ceil(count / 3) of the bucket's turns
        opened |= _plan(rows, saved, run_number=turn * ROTATION_CRAWLS, known_cap=3).open
    assert opened == set(range(len(rows)))


def test_the_saved_jobs_cap_takes_deadlines_before_the_rotation():
    rows = [_row(n) for n in range(1, 4)]
    turn = 3
    in_turn = next(f"rot-{n}" for n in range(500) if rotation_bucket(f"rot-{n}") == turn)
    saved = {
        rows[0]["apply_url"]: saved_job(in_turn, None, hidden=False),
        rows[1]["apply_url"]: saved_job(_never_in_turn("a-", turn), "2026-11-12", hidden=False),
        rows[2]["apply_url"]: saved_job(_never_in_turn("b-", turn), "2026-11-10", hidden=False),
    }
    plan = _plan(rows, saved, run_number=turn, known_cap=2)
    assert plan.open == {1, 2}
    assert plan.listing_only == {0}


def test_blank_description_saved_jobs_open_before_deadline_and_rotation():
    rows = [_row(n) for n in range(1, 4)]
    turn = 3
    in_turn = next(f"rot-{n}" for n in range(500) if rotation_bucket(f"rot-{n}") == turn)
    saved = {
        rows[0]["apply_url"]: saved_job(in_turn, None, hidden=False),
        rows[1]["apply_url"]: saved_job(
            _never_in_turn("near-", turn), "2026-11-12", hidden=False
        ),
        rows[2]["apply_url"]: saved_job(
            _never_in_turn("blank-", turn),
            None,
            hidden=False,
            description_blank=True,
        ),
    }
    plan = _plan(rows, saved, run_number=turn, known_cap=1)
    assert plan.open == {2}
    assert plan.listing_only == {0, 1}


def test_blank_description_saved_jobs_rotate_within_the_known_cap():
    rows = [_row(n) for n in range(1, 6)]
    saved = {
        row["apply_url"]: saved_job(
            f"blank-{i}", None, hidden=False, description_blank=True
        )
        for i, row in enumerate(rows)
    }
    opened = set()
    for run_number in range(5):
        opened |= _plan(rows, saved, run_number=run_number, known_cap=1).open
    assert opened == set(range(5))


# C-1: the page plan asks the database "is the description blank" with
# btrim(description, STRIP_WHITESPACE) = '' instead of reading the description. The rule it
# replaced was Python's: not (isinstance(description, str) and description.strip()).
DESCRIPTIONS = [
    None, "", " ", "   ", "\t\n\r", "\x0b\x0c", "\x1c\x1d\x1e\x1f", "\x85", "\u00a0",
    "\u1680", "\u2000\u2005\u200a", "\u2028\u2029", "\u202f\u205f\u3000",
    "\u200b", "\ufeff", "\u180e", "Duties", "  Duties\n", "\u00a0x\u00a0", "\u3000.\u3000",
]


def _python_blank(description) -> bool:
    return not (isinstance(description, str) and description.strip())


def _sql_blank(description) -> bool:
    """What (description IS NULL OR btrim(description, STRIP_WHITESPACE) = '') answers."""
    return description is None or description.strip(STRIP_WHITESPACE) == ""


def test_strip_whitespace_is_exactly_what_python_strip_removes():
    every_space = "".join(c for c in map(chr, range(sys.maxunicode + 1)) if c.isspace())
    assert STRIP_WHITESPACE == every_space
    assert "\x00" not in STRIP_WHITESPACE  # PostgreSQL text cannot hold NUL


@pytest.mark.parametrize("description", DESCRIPTIONS)
def test_the_sql_blank_rule_is_the_python_rule(description):
    assert _sql_blank(description) is _python_blank(description)


def test_the_page_plan_makes_the_same_choices_with_the_sql_blank_rule():
    rows = [_row(n) for n in range(1, len(DESCRIPTIONS) + 1)]

    def plan(rule):
        saved = {
            row["apply_url"]: saved_job(f"c1-{i}", None, hidden=False,
                                        description_blank=rule(description))
            for i, (row, description) in enumerate(zip(rows, DESCRIPTIONS))
        }
        return [_plan(rows, saved, run_number=n, known_cap=3) for n in range(4)]

    assert plan(_sql_blank) == plan(_python_blank)
    blank = {i for i, d in enumerate(DESCRIPTIONS) if _python_blank(d)}
    assert blank == set(range(13))
    for one in plan(_sql_blank):
        assert one.open <= blank


def test_sites_waf_skip_job_pages_from_listing_length():
    assert SITES_WAF_LISTING_PAGE_SKIP == 4
    assert sites_waf_skip_job_pages(None) is False
    assert sites_waf_skip_job_pages(0) is False
    assert sites_waf_skip_job_pages(3) is False
    assert sites_waf_skip_job_pages(4) is True
    assert sites_waf_skip_job_pages(6) is True


def test_sites_waf_known_cap_only_on_early_stop():
    assert sites_waf_known_cap(early_stop=False) is None
    assert sites_waf_known_cap(early_stop=True) == SITES_WAF_EARLY_STOP_KNOWN_CAP
    assert SITES_WAF_EARLY_STOP_KNOWN_CAP == 3


def test_sites_early_stop_known_cap_limits_blank_description_opens():
    rows = [_row(n) for n in range(1, 8)]
    saved = {
        row["apply_url"]: saved_job(
            f"blank-{i}", None, hidden=False, description_blank=True
        )
        for i, row in enumerate(rows)
    }
    plan = _plan(rows, saved, known_cap=SITES_WAF_EARLY_STOP_KNOWN_CAP)
    assert len(plan.open) == SITES_WAF_EARLY_STOP_KNOWN_CAP
    assert len(plan.listing_only) == len(rows) - SITES_WAF_EARLY_STOP_KNOWN_CAP


def test_sites_waf_budget_wired_in_simple_crawler():
    source = (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "crawler_v2"
        / "simple_crawler.py"
    ).read_text(encoding="utf-8")
    assert "sites_waf_skip_job_pages" in source
    assert "sites_waf_known_cap" in source
    assert "job pages skipped: Sites WAF volume" in source
    assert 'LISTING_READER.get() == "sites-engine"' in source
    assert "enrich_blank_descriptions" in source
    assert "blank-desc enrich:" in source


def test_unicef_sites_host_gate():
    assert is_unicef_sites_careers_url("https://jobs.unicef.org/en-us/listing/")
    assert is_unicef_sites_careers_url("https://JOBS.UNICEF.ORG/jobs/x")
    assert not is_unicef_sites_careers_url("https://careers.unicef.org/listing/")
    assert not is_unicef_sites_careers_url("https://example.com/")
    assert not is_unicef_sites_careers_url(None)


def test_select_blank_desc_jobs_caps_and_rotates():
    assert SITES_WAF_BLANK_DESC_ENRICH_CAP == 3
    assert SITES_WAF_ENRICH_QUIET_SECONDS == 3600
    rows = [
        {"title": f"T{i}", "apply_url": f"https://jobs.unicef.org/jobs/{i}/x"}
        for i in range(10)
    ]
    first = select_blank_desc_jobs(rows, run_number=0, cap=3)
    second = select_blank_desc_jobs(rows, run_number=1, cap=3)
    assert len(first) == 3
    assert len(second) == 3
    assert {r["apply_url"] for r in first} != {r["apply_url"] for r in second}
    opened = set()
    for run_number in range(4):
        opened |= {
            r["apply_url"] for r in select_blank_desc_jobs(rows, run_number=run_number, cap=3)
        }
    assert len(opened) == 10


def test_blank_desc_enrich_candidate_keeps_stored_identity_and_skips_empty_detail():
    stored = {
        "title": "Programme Officer",
        "apply_url": "https://jobs.unicef.org/jobs/abc/programme-officer",
        "source_id": "src-1",
        "org_name": "UNICEF",
        "deadline": "2026-12-15",
        "location_raw": "Nairobi, Kenya",
        "country": "Kenya",
        "country_iso": "KE",
        "city": "Nairobi",
    }
    detail = {
        "title": "Should not replace",
        "apply_url": "https://evil.example/other",
        "description": "Full JD text here",
        "deadline": "",
        "location_raw": None,
        "posted_on": "2026-12-01",
        "is_remote": False,
        "city": "Other City",
    }
    candidate = blank_desc_enrich_candidate(stored, detail)
    assert candidate["title"] == "Programme Officer"
    assert candidate["apply_url"] == stored["apply_url"]
    assert candidate["admitted"] is True
    assert candidate["description"] == "Full JD text here"
    assert candidate["posted_on"] == "2026-12-01"
    assert candidate["deadline"] == "2026-12-15"
    assert candidate["location_raw"] == "Nairobi, Kenya"
    assert candidate["country_iso"] == "KE"
    assert candidate["city"] == "Nairobi"
    assert "is_remote" not in candidate


def test_a_hidden_saved_job_is_not_reopened():
    job = saved_job("hidden-1", "2026-11-11", hidden=True)
    plan = _plan([_row(1)], {_row(1)["apply_url"]: job})
    assert plan.open == set()
    assert plan.listing_only == {0}


def test_saved_jobs_are_matched_on_the_normalised_link():
    job = saved_job(_never_in_turn("norm-", 0), None, hidden=False)
    stored = "https://JOBS.example/job/1/officer/"
    row = {"title": "Officer 1", "apply_url": "https://jobs.example/job/1/officer?utm_source=x"}
    plan = _plan([row], {stored: job})
    assert plan.listing_only == {0}, "known, not new"


def test_a_stored_deadline_is_read_as_its_day():
    assert saved_job("a", date(2026, 11, 12), hidden=False).deadline == "2026-11-12"
    assert saved_job("a", "2026-11-12", hidden=False).deadline == "2026-11-12"
    assert saved_job("a", None, hidden=False).deadline is None


# ---------------------------------------------------------------------------
# API readers: skipping saved jobs' detail downloads (C-4).
# ---------------------------------------------------------------------------


def _by_link(*pairs):
    by_link = {}
    for url, job in pairs:
        by_link.setdefault(link_key(url), []).append(job)
    return by_link


def test_the_page_plan_keeps_working_without_the_api_readers_fields():
    job = saved_job("a", None, hidden=False)
    assert (job.title, job.has_posted_on) == (None, False)
    full = saved_job("a", None, hidden=False, title="Officer", has_posted_on=1)
    assert (full.title, full.has_posted_on) == ("Officer", True)


def test_a_listing_row_matches_the_one_visible_saved_job_by_its_normalised_link():
    job = saved_job("a", None, hidden=False, title="Officer")
    saved = _by_link(("https://JOBS.example/job/1/officer/", job))
    assert saved_listing_match(saved, "https://jobs.example/job/1/officer") == job
    assert saved_listing_match(saved, "https://jobs.example/job/2/officer") is None
    assert saved_listing_match({}, "https://jobs.example/job/1/officer") is None
    assert saved_listing_match(None, "https://jobs.example/job/1/officer") is None


def test_hidden_only_or_two_visible_saved_jobs_are_no_match():
    url = "https://jobs.example/job/1/officer"
    hidden = saved_job("h", None, hidden=True, title="Officer")
    visible = saved_job("v", None, hidden=False, title="Officer")
    other = saved_job("w", None, hidden=False, title="Officer")
    assert saved_listing_match(_by_link((url, hidden)), url) is None
    assert saved_listing_match(_by_link((url, visible), (url, other)), url) is None
    assert saved_listing_match(_by_link((url, visible), (url, hidden)), url) == visible


def test_a_saved_job_with_a_title_and_a_description_skips_its_detail():
    job = saved_job("a", None, hidden=False, title="Officer")
    assert skip_saved_detail(job, today=TODAY) is True
    assert skip_saved_detail(None, today=TODAY) is False


@pytest.mark.parametrize("title", [None, "", "   "])
def test_a_saved_job_without_a_stored_title_reads_its_detail(title):
    assert skip_saved_detail(saved_job("a", None, hidden=False, title=title), today=TODAY) is False


def test_a_saved_job_with_a_blank_description_reads_its_detail():
    job = saved_job("a", None, hidden=False, description_blank=True, title="Officer")
    assert skip_saved_detail(job, today=TODAY) is False


@pytest.mark.parametrize("deadline, skip", [
    ("2026-11-15", True),   # 4 days ahead: outside the window
    ("2026-11-14", False),  # 3 days ahead: inside
    ("2026-11-11", False),  # today
    ("2026-10-01", False),  # passed: the job is still listed, so it may have been extended
    (None, True),
    ("not a day", False),
])
def test_a_deadline_only_on_the_detail_is_read_again_near_or_after_it(deadline, skip):
    job = saved_job("a", deadline, hidden=False, title="Officer")
    assert skip_saved_detail(job, today=TODAY, deadline_on_detail=True) is skip
    # A board whose listing carries the deadline (Cornerstone) does not read it again.
    assert skip_saved_detail(job, today=TODAY) is True


@pytest.mark.parametrize("chars, skip", [
    (12, False),        # the excerpt itself (a crawl whose detail failed saved it)
    (12 + 40, False),   # within the margin
    (12 + 41, True),    # a full advert
    (None, False),      # length unknown
])
def test_a_stored_description_no_longer_than_the_listing_excerpt_is_read_again(chars, skip):
    job = saved_job("a", None, hidden=False, title="Officer", description_chars=chars)
    assert skip_saved_detail(job, today=TODAY, listing_description=" Short advert ") is skip
    # Without a listing excerpt (Cornerstone), the length is not compared.
    assert skip_saved_detail(job, today=TODAY) is True


@pytest.mark.parametrize("stored, listed, skip", [
    ("2027-01-31", "2027-01-31", True),
    ("2027-01-15", "2027-01-31", False),  # the stored day may come from the full advert
    (None, "2027-01-31", False),
    ("2027-01-31", None, True),           # no listing deadline: the stored one stays
])
def test_a_listing_deadline_that_is_not_the_stored_day_is_read_again(stored, listed, skip):
    job = saved_job("a", stored, hidden=False, title="Officer")
    assert skip_saved_detail(job, today=TODAY, listing_deadline=listed) is skip


def test_api_detail_reads_splits_required_rows_from_the_rotation(monkeypatch):
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 2)
    jobs = [{"apply_url": f"https://jobs.example/job/{i}"} for i in range(1, 6)]
    saved = {
        link_key(job["apply_url"]): [saved_job(f"s{i}", None, hidden=False, title="Officer",
                                               description_chars=900)]
        for i, job in enumerate(jobs[:4], start=1)
    }
    seen = set()
    for turn in range(2):
        required, rotation = api_detail_reads(
            jobs, {"saved_jobs": saved, "saved_jobs_turn": turn, "saved_jobs_day": TODAY}
        )
        assert required == [jobs[4]]
        assert len(rotation) == 2 and jobs[4] not in rotation
        seen.update(job["apply_url"] for job in rotation)
    assert seen == {job["apply_url"] for job in jobs[:4]}
    monkeypatch.setattr(job_pages, "API_ROTATION_CAP", 0)
    assert api_detail_reads(jobs, {"saved_jobs": saved}) == ([jobs[4]], [])
    assert api_detail_reads(jobs, {"saved_jobs": None}) == (jobs, [])


def test_a_kept_saved_row_takes_the_stored_title_and_drops_the_listing_excerpt():
    known = saved_job("a", None, hidden=False, title="Senior Finance Officer (P4)")
    row = {"title": "Finance Officer", "apply_url": "https://jobs.example/job/1",
           "description": "Short advert", "description_snippet": "Short",
           "location_raw": "Kenya"}
    keep_saved_row(row, known)
    assert row == {"title": "Senior Finance Officer (P4)", "apply_url": "https://jobs.example/job/1",
                   "location_raw": "Kenya", "page_not_read": True}


def test_a_kept_saved_row_with_a_blank_stored_description_keeps_the_listing_excerpt():
    known = saved_job("a", None, hidden=False, description_blank=True, title="Officer")
    row = {"title": "Officer", "apply_url": "https://jobs.example/job/1",
           "description": "Short advert"}
    keep_saved_row(row, known)
    assert row["description"] == "Short advert"
    assert row["page_not_read"] is True


def test_a_kept_saved_row_without_a_stored_title_keeps_the_listing_title():
    known = saved_job("a", None, hidden=False, title=None)
    row = {"title": "Officer", "apply_url": "https://jobs.example/job/1"}
    keep_saved_row(row, known)
    assert row["title"] == "Officer"


# ---------------------------------------------------------------------------
# The observation path in the writer.
# ---------------------------------------------------------------------------


class FakeCursor:
    def __init__(self):
        self.statements = []

    def execute(self, sql, params=None):
        self.statements.append((" ".join(sql.split()), params))

    def fetchone(self):
        return None


def _saved(job_id="job-1", url=None, **fields):
    row = {"id": job_id, "apply_url": url or _row(1)["apply_url"], "status": "active",
           "deadline": None, "deleted_at": None}
    row.update(fields)
    return row


def _observe(rows, row=None, **kwargs):
    by_link = {}
    for saved in rows:
        by_link.setdefault(observation_link(saved["apply_url"]), []).append(saved)
    cursor, seen, not_open = FakeCursor(), [], []
    outcome = observe_known(
        cursor, row or _row(1), by_link, observed_at=WHEN, source_id="src-1",
        open_on=TODAY, seen=seen, not_open=not_open, **kwargs,
    )
    return outcome, cursor.statements, seen, not_open


def test_a_thin_row_of_one_saved_open_job_updates_only_its_last_seen_time():
    outcome, statements, seen, not_open = _observe([_saved()])
    assert outcome == "observed"
    assert statements == [("UPDATE jobs SET last_seen_at = %s WHERE id = %s", (WHEN, "job-1"))]
    assert (seen, not_open) == (["job-1"], [])


def test_a_job_expired_by_absence_is_observed_but_was_not_open():
    outcome, statements, seen, not_open = _observe([_saved(status="expired")])
    assert outcome == "observed"
    assert statements[0][0].startswith("UPDATE jobs SET last_seen_at")
    assert [sql for sql, _p in statements[1:]] == [
        " ".join(RETURN_ON_SIGHT_SQL.split())
    ], "then the return on sight (contracts.expiry), nothing else"
    assert (seen, not_open) == ([], ["job-1"])


@pytest.mark.parametrize("fields", [
    {"deleted_at": WHEN},
    {"deadline": date(2026, 11, 10)},
    {"status": "expired", "deadline": "2026-11-01"},
    {"status": "archived"},
])
def test_hidden_passed_or_other_jobs_are_not_observed(fields):
    outcome, statements, seen, not_open = _observe([_saved(**fields)])
    assert outcome == "ineligible"
    assert statements == []
    assert (seen, not_open) == ([], [])


def test_two_eligible_saved_jobs_with_the_link_observe_nothing():
    rows = [_saved("job-1"), _saved("job-2", url=_row(1)["apply_url"] + "/")]
    outcome, statements, seen, not_open = _observe(rows)
    assert outcome == "ambiguous"
    assert statements == []
    assert (seen, not_open) == ([], [])


def test_one_eligible_and_one_hidden_job_with_the_link_observes_the_eligible_one():
    rows = [_saved("job-1"), _saved("job-2", deleted_at=WHEN)]
    outcome, statements, seen, _not_open = _observe(rows)
    assert outcome == "observed"
    assert statements[0][1] == (WHEN, "job-1")


def test_an_unknown_link_observes_nothing():
    outcome, statements, _seen, _not_open = _observe([_saved()], row=_row(9))
    assert (outcome, statements) == ("unknown", [])


def test_a_deadline_today_is_still_open():
    outcome, _statements, seen, _not_open = _observe([_saved(deadline="2026-11-11")])
    assert (outcome, seen) == ("observed", ["job-1"])
