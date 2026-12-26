"""Unit tests for deterministic deadline extraction, rolling detection, and backfill."""
from __future__ import annotations

import re
from datetime import date, datetime

import pytest

from contracts.deadline_text import (
    ROLLING_SQL_PREFILTER_REGEX,
    extract_deadline_from_text,
    extract_deadline_match_from_text,
    is_rolling_deadline,
    normalize_description_lines,
    rolling_match_snippet,
)
from scripts import backfill_deadlines
from scripts.backfill_deadlines import (
    apply_backfill_updates,
    apply_shorten_updates,
    plan_backfill_updates,
    plan_shorten_updates,
)

TODAY = date(2026, 11, 28)


# --- Positive deadline extraction across employers & languages -----------------


def test_reap_program_support_officer_ignores_project_span_and_reads_closing_date():
    desc = (
        "The International Institute of Tropical Agriculture (IITA) invites applications "
        "for the REAP project (2027 to 2031) funded by international partners.\n\n"
        "Duty Station: Oyo State, Nigeria\n"
        "Closing Date: 8 December 2026\n"
    )
    assert (
        extract_deadline_from_text(desc, today=TODAY, posted_on="2026-11-24")
        == "2026-12-08"
    )


@pytest.mark.parametrize(
    "text, expected",
    [
        # IITA Workable variants
        ("Closing Date: 8 December 2026", "2026-12-08"),
        ("Closing Date:- 23 March 2026", "2026-03-23"),
        (
            "Deadline for Submission\n"
            "Applications should be sent no later than 30th April 2026.",
            "2026-04-30",
        ),
        (
            "Expressions of interest should be delivered to the emails below "
            "on or before Monday 12th October 2026 at 16:30 pm.",
            "2026-10-12",
        ),
        # Evidence Action Workable prose
        (
            "This role will be open for applications until 03rd December, 2026. "
            "Please apply at your earliest convenience.",
            "2026-12-03",
        ),
        (
            "This role will be open for applications until, November 25, 2026.",
            "2026-11-25",
        ),
        (
            "This role will be open for applications until 30th October 2027.",
            "2027-10-30",
        ),
        # IMPACT Initiatives Teamtailor
        ("Application Deadline: 30 September 2026", "2026-09-30"),
        # Street Child Workable EN + FR
        ("Deadline: 14 Avril 2026", "2026-04-14"),
        ("Deadline for application: 07th July 2026 at 5:00 PM (South Sudan Time).", "2026-07-07"),
        ("Date limite de soumission: 20 Novembre 2026", "2026-11-20"),
        ("Date de soumission: 20 Novembre 2026.", "2026-11-20"),
        ("Délais limite de soumission: 27.11.2026 à 00h00, heure de Bujumbura.", "2026-11-27"),
        ("Date limite de soumission : Mercredi 20 mai 2026.", "2026-05-20"),
        ("DATE LIMITE ET LIEU DE REMISE DES CANDIDATURES : 28 juin 2026", "2026-06-28"),
        # GiveDirectly Greenhouse EN + FR
        ("Priority Application Deadline: November 9, 2026", "2026-11-09"),
        ("soumettre leurs candidatures jusqu'au 31 Décembre 2026.", "2026-12-31"),
        ("soumettre leurs candidatures au plus tard le Le 8 Octobre 2026 à 17h00", "2026-10-08"),
        # Winrock Greenhouse EN + FR (hard deadline wins over rolling)
        (
            "Interested candidates should apply no later than December 9, 2026. "
            "Applications will be reviewed on a rolling basis.",
            "2026-12-09",
        ),
        ("the deadline to submit applications is December 9, 2026.", "2026-12-09"),
        (
            "DATE DE CLOTURE DE L'ANNONCE : 15 Aout 2026 à 23h45 mn\n"
            "DEBUT DE STAGE : 06 Septembre 2026",
            "2026-08-15",
        ),
        # Technopolis Personio German
        ("Bewerbungsschluss ist der 6. Dezember 2026. Bewerbungsgespräche...", "2026-12-06"),
        ("Bewerbungsschluss ist der 30. November 2026.", "2026-11-30"),
        # GiveWell Greenhouse
        (
            "Update: We will stop accepting new applications for this role on November 26, 2026.",
            "2026-11-26",
        ),
        # Spanish & Portuguese
        ("Fecha límite de postulación: 15 de diciembre de 2026", "2026-12-15"),
        ("Fecha límite para postulaciones: 03 de diciembre 2026", "2026-12-03"),
        ("Fecha límite para solicitudes: 8 de enero de 2027", "2027-01-08"),
        ("Fecha límite para candidaturas: 12 de febrero de 2027", "2027-02-12"),
        ("Prazo de candidatura: 20 de dezembro de 2026", "2026-12-20"),
        ("Prazo de candidatura: 15 de maio de 2026", "2026-05-15"),
        # Same-line multi-column metadata with adjacent Posted / Start Date fields
        (
            "Posted: 2026-11-01 | Closing Date: 15 December 2026 | Start Date: 1 January 2027",
            "2026-12-15",
        ),
        # ISO & unambiguous numeric dates
        ("Closing Date: 2026-12-15", "2026-12-15"),
        ("Deadline: 27/11/2026", "2026-11-27"),
        ("Deadline: 11/27/2026", "2026-11-27"),
        # HTML formatting
        ("<p><strong>Closing Date:</strong> 8 December 2026</p>", "2026-12-08"),
        ("<div><h3>Application Deadline</h3><p>14 December 2026</p></div>", "2026-12-14"),
    ],
)
def test_extracts_genuine_deadlines(text: str, expected: str):
    assert extract_deadline_from_text(text, today=TODAY) == expected


# --- False-positive traps that must return None --------------------------------


@pytest.mark.parametrize(
    "trap",
    [
        # Ambiguous numeric day/month
        "Application Deadline: 06/11/2026",
        # Missing 4-digit year
        "The application deadline is 8th November.",
        # World Relief grant / contract end dates
        "This position is grant-funded until 6/30/2027.",
        "This role has an anticipated end date of September 30, 2027.",
        "Temporary assignment running from December 4, 2026 through February 26, 2027.",
        # Clinton Foundation internship term dates
        "The Spring 2027 internship starts February 1st, 2027, and ends April 9th, 2027.",
        # IMPACT start / publication dates
        "Starting Date: 15/12/2026",
        "Date de commencement : 01.10.2026",
        # Evidence Action spin-out date
        "The programme plans to spin out December 1, 2026 as an independent entity.",
        # Street Child non-deadline dates & rolling-with-first-review
        "Application Deadline: Open until filled - first selection will take place by 15 May 2025",
        "Updated: 15th April 2026 (Until a suitable candidate is appointed)",
        "Date de clôture du Projet : 31 décembre 2026",
        "Arrêté ministériel n° 004 du 29 juillet 2026",
        # IITA non-dates & stale prior year
        "Closing Date: TBA",
        "Closing Date: Two Weeks from the date of this publication",
        "Closing Date: 12th August 2022",
        "The application deadline is 31 March 2025.",
        # Far future (> 730 days from 2026-11-28)
        "Closing Date: 15 January 2030",
        # Empty / None
        "",
        None,
    ],
)
def test_rejects_false_positive_traps(trap):
    assert extract_deadline_from_text(trap, today=TODAY) is None


def test_year_rollover_grace_and_posted_on_guard():
    jan_today = date(2027, 1, 10)
    # Within 30-day year-rollover grace: kept
    assert (
        extract_deadline_from_text("Closing Date: 20 December 2026", today=jan_today)
        == "2026-12-20"
    )
    # More than 30 days in previous year: rejected
    assert extract_deadline_from_text("Closing Date: 15 November 2026", today=jan_today) is None

    # Stale copy-pasted closing date months before posted_on: rejected
    assert (
        extract_deadline_from_text(
            "Closing Date:- 23 March 2026", today=TODAY, posted_on="2026-06-25"
        )
        is None
    )
    # Within 7-day posted_on grace (ATS edit bump): accepted
    assert (
        extract_deadline_from_text(
            "This role will be open for applications until 9 October, 2026.",
            today=TODAY,
            posted_on="2026-10-12",
        )
        == "2026-10-09"
    )
    # datetime objects passed for today / posted_on do not raise TypeError
    assert (
        extract_deadline_from_text(
            "Closing Date: 8 December 2026",
            today=datetime(2026, 11, 28, 14, 30),
            posted_on=datetime(2026, 11, 24, 9, 0),
        )
        == "2026-12-08"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Closing date: 2027-01-31", "2027-01-31"),
        ("Application deadline: 2027-01-31T23:59:00Z", "2027-01-31"),
        # Year-first with slashes is not read here; it must not be read day-first ("27/01/31").
        ("Apply by: 2027/01/31", None),
    ],
)
def test_an_iso_date_in_a_description_is_never_read_day_first(text: str, expected):
    """Q-6: the day-first patterns have digit boundaries, so no "27-01-31" inside an ISO date."""
    assert extract_deadline_from_text(text, today=TODAY) == expected


def test_tier1_label_wins_over_earlier_tier2_prose():
    desc = (
        "Applicants should apply no later than 1 December 2026 for early consideration.\n"
        "Closing Date: 15 December 2026\n"
    )
    match = extract_deadline_match_from_text(desc, today=TODAY)
    assert match is not None
    iso_date, _snippet, tier = match
    assert iso_date == "2026-12-15"
    assert tier == "tier1-label"


def test_normalize_description_lines_strips_scripts_and_splits_blocks():
    html = (
        "<style>.a{}</style><p>Line one</p>"
        "<script>bad()</script><div>Line two<br>Line three</div>"
    )
    assert normalize_description_lines(html) == ["Line one", "Line two", "Line three"]


# --- Rolling / open-until-filled detection -------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "This position will remain open until filled.",
        "Applications will be reviewed on a rolling basis so early applications are encouraged.",
        "Shortlisting will be done on a rolling basis.",
        "We'll review applications on a rolling basis, so it's better to apply early.",
        "Date limite de soumission : Ouverte jusqu'à identification du meilleur candidat",
        "Application Deadline: Open until filled - first selection will take place by 15 May 2025",
        "Updated: 15th April 2026 (Until a suitable candidate is appointed)",
        "Technopolis nimmt jederzeit Initiativbewerbungen an unseren deutschen Standorten an.",
        "Die Stelle bleibt offen bis die Stelle besetzt ist.",
        "Las postulaciones se revisarán de forma continua.",
        "Las postulaciones se revisarán continuamente.",
        "This role is advertised without a set closing date.",
    ],
)
def test_detects_genuine_rolling_roles(text: str):
    assert is_rolling_deadline(text) is True
    assert rolling_match_snippet(text) is not None
    # Parity invariant: every rolling role must also pass the SQL prefilter regex.
    assert re.search(ROLLING_SQL_PREFILTER_REGEX, text, re.I) is not None


@pytest.mark.parametrize(
    "text",
    [
        "We are rolling out a new digital health platform across six states.",
        "Staff provide coaching on an ongoing basis to partner ministries.",
        "The talent pool for GiveWell researchers is diverse and global.",
        "Laufende Administration und Projektcontrolling im Team.",
        "Driver needed for Nairobi office. Valid licence required.",
        "",
        None,
    ],
)
def test_rejects_rolling_false_positives(text):
    assert is_rolling_deadline(text) is False
    assert rolling_match_snippet(text) is None


# --- Backfill planner and transactional apply helper ---------------------------


class _FakeCursor:
    def __init__(self, rowcount_fn=None):
        self.executed = []
        self.rowcount = 0
        self._rowcount_fn = rowcount_fn or (lambda _sql, _params: 1)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        self.rowcount = self._rowcount_fn(sql, params)


class _FakeConn:
    def __init__(self, rowcount_fn=None):
        self.cur = _FakeCursor(rowcount_fn=rowcount_fn)
        self.committed = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.committed += 1
        return False

    def cursor(self):
        return self.cur


def test_backfill_planner_and_apply_invariants():
    rows = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "title": "Program Support Officer",
            "source_name": "IITA",
            "posted_on": date(2026, 11, 24),
            "description": "REAP (2027 to 2031)\nClosing Date: 8 December 2026",
        },
        {
            "id": "22222222-2222-2222-2222-222222222222",
            "title": "Finance Manager",
            "source_name": "CIMMYT",
            "posted_on": date(2026, 11, 20),
            "description": "This position will remain open until filled.",
        },
        {
            "id": "33333333-3333-3333-3333-333333333333",
            "title": "Grant Officer",
            "source_name": "World Relief",
            "posted_on": date(2026, 11, 15),
            "description": "Position funded until 6/30/2027.",
        },
    ]
    updates = plan_backfill_updates(rows, today=TODAY)
    assert len(updates) == 1
    assert updates[0]["id"] == "11111111-1111-1111-1111-111111111111"
    assert updates[0]["deadline"] == "2026-12-08"
    assert updates[0]["upcoming"] is True

    conn = _FakeConn()
    applied = apply_backfill_updates(conn, updates)
    assert applied == 1
    assert conn.committed == 1
    assert len(conn.cur.executed) == 1
    sql, params = conn.cur.executed[0]
    assert "WHERE id = %s::uuid" in sql
    assert "AND status = 'active'" in sql
    assert "AND deleted_at IS NULL" in sql
    assert "AND deadline IS NULL" in sql
    set_clause = sql.lower().split("where", 1)[0]
    assert "status" not in set_clause
    assert params == ("2026-12-08", "11111111-1111-1111-1111-111111111111")

    # Idempotent re-run when deadline is already populated (rowcount=0)
    conn2 = _FakeConn(rowcount_fn=lambda _s, _p: 0)
    assert apply_backfill_updates(conn2, updates) == 0


def test_shorten_planner_and_apply_invariants():
    rows = [
        {
            "id": "0e59ae55-c8fd-4842-94b7-0d35dba03257",
            "title": "Analista Financiera/o",
            "source_name": "Plan International",
            "posted_on": date(2026, 11, 26),
            "deadline": date(2026, 12, 4),
            "description": (
                "Duración del contrato: 1 año\n"
                "Fecha límite para postulaciones: 03 de diciembre 2026\n"
            ),
        },
        {
            "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "title": "Keep earlier structured",
            "source_name": "Example",
            "posted_on": date(2026, 11, 20),
            "deadline": "2026-12-03",
            "description": "Closing Date: 10 December 2026",
        },
        {
            "id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            "title": "No labeled deadline",
            "source_name": "Example",
            "posted_on": date(2026, 11, 20),
            "deadline": "2026-12-20",
            "description": "Contract start date: 1 January 2027.",
        },
    ]
    updates = plan_shorten_updates(rows, today=TODAY)
    assert len(updates) == 1
    assert updates[0]["id"] == "0e59ae55-c8fd-4842-94b7-0d35dba03257"
    assert updates[0]["deadline"] == "2026-12-03"
    assert updates[0]["previous_deadline"] == "2026-12-04"

    conn = _FakeConn()
    applied = apply_shorten_updates(conn, updates)
    assert applied == 1
    assert conn.committed == 1
    sql, params = conn.cur.executed[0]
    assert "AND deadline IS NOT NULL" in sql
    assert "AND deadline > %s::date" in sql
    set_clause = sql.lower().split("where", 1)[0]
    assert "status" not in set_clause
    assert params == (
        "2026-12-03",
        "0e59ae55-c8fd-4842-94b7-0d35dba03257",
        "2026-12-03",
    )

    conn2 = _FakeConn(rowcount_fn=lambda _s, _p: 0)
    assert apply_shorten_updates(conn2, updates) == 0


def test_backfill_main_refuses_apply_on_readonly_session(monkeypatch):
    class _ReadOnlyCur:
        def __init__(self):
            self._last = ""

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, sql, params=None):
            self._last = sql

        def fetchone(self):
            if "transaction_read_only" in self._last:
                return ("on",)
            return ("aidjobs_readonly",)

    class _ReadOnlyConn:
        def __init__(self):
            self.closed = False

        def cursor(self, **_kwargs):
            return _ReadOnlyCur()

        def close(self):
            self.closed = True

    fake_conn = _ReadOnlyConn()
    monkeypatch.setenv("AIDJOBS_DB_URL", "postgresql://aidjobs_readonly@localhost/db")
    monkeypatch.setattr(backfill_deadlines.psycopg2, "connect", lambda _url: fake_conn)

    with pytest.raises(RuntimeError, match="Refusing --apply"):
        backfill_deadlines.main(["--apply", "--today", "2026-11-28"])
    assert fake_conn.closed is True


def test_fill_deadline_and_fast_path(monkeypatch):
    from contracts import deadline_text
    from contracts.deadline_text import fill_deadline

    # Description earlier than structured → prefer earlier (applicant-safer)
    structured = {
        "deadline": "2026-12-20",
        "description": "Closing Date: 10 December 2026",
    }
    fill_deadline(structured, today=TODAY)
    assert structured["deadline"] == "2026-12-10"

    structured_date = {
        "deadline": date(2026, 12, 20),
        "description": "Closing Date: 10 December 2026",
    }
    fill_deadline(structured_date, today=TODAY)
    assert structured_date["deadline"] == "2026-12-10"

    # Structured earlier than description → keep structured
    earlier_structured = {
        "deadline": "2026-12-03",
        "description": "Closing Date: 10 December 2026",
    }
    fill_deadline(earlier_structured, today=TODAY)
    assert earlier_structured["deadline"] == "2026-12-03"

    # Equal dates → leave structured as written
    equal = {
        "deadline": "2026-12-10",
        "description": "Closing Date: 10 December 2026",
    }
    fill_deadline(equal, today=TODAY)
    assert equal["deadline"] == "2026-12-10"

    # Plan International style: listing Dec 4 vs body Dec 3
    plan_style = {
        "deadline": "2026-12-04",
        "posted_on": "2026-11-26",
        "description": (
            "Duración del contrato: 1 año\n"
            "Fecha límite para postulaciones: 03 de diciembre 2026\n"
            "Click en el siguiente enlace para conocer el Descriptor Completo"
        ),
    }
    fill_deadline(plan_style, today=TODAY)
    assert plan_style["deadline"] == "2026-12-03"

    # Non-deadline date in body must not shorten a structured deadline
    noise = {
        "deadline": "2026-12-20",
        "description": "Contract start date: 1 January 2027. Interviews in December 2026.",
    }
    fill_deadline(noise, today=TODAY)
    assert noise["deadline"] == "2026-12-20"

    # Blank, None, or whitespace-only deadline is filled from description
    for initial in (None, "", "   "):
        blank = {
            "deadline": initial,
            "posted_on": "2026-11-20",
            "description": "Closing Date: 10 December 2026",
        }
        fill_deadline(blank, today=TODAY)
        assert blank["deadline"] == "2026-12-10"

    # Empty description does nothing
    empty = {"description": ""}
    fill_deadline(empty, today=TODAY)
    assert "deadline" not in empty

    # Unparseable non-blank structured value is left alone
    garbage = {
        "deadline": "soon",
        "description": "Closing Date: 10 December 2026",
    }
    fill_deadline(garbage, today=TODAY)
    assert garbage["deadline"] == "soon"

    # Fast path: HTML description without any 4-digit year skips BeautifulSoup
    def _boom(_value):
        raise AssertionError("_markup_to_text should not run without a 4-digit year")

    monkeypatch.setattr(deadline_text, "_markup_to_text", _boom)
    no_year = {"description": "<p>Application Deadline: Open until filled.</p>"}
    fill_deadline(no_year, today=TODAY)
    assert "deadline" not in no_year


def test_enrich_jobs_and_simulate_auto_wire_future_readers():
    from crawler_v2.simple_crawler import enrich_jobs
    from crawler_v2.simulate import summarise_jobs

    y = date.today().year + 1
    # Minimal dict as any future reader (e.g. Workday) would return — no deadline key.
    future_job = {
        "title": "Programme Officer",
        "apply_url": "https://org.wd1.myworkdayjobs.com/en-US/Ext/job/123",
        "location_raw": "Nairobi, Kenya",
        "posted_on": f"{y}-06-01",
        "description": f"<p>Application Deadline: 25 June {y}</p>",
    }
    snapshot = dict(future_job)

    # Simulate / probe fills deadline on copies without mutating caller input
    summary = summarise_jobs([snapshot], "api", reader="workday")
    assert "deadline" not in snapshot
    assert summary["admitted"] == 1
    assert summary["rows"][0]["deadline"] == f"{y}-06-25"
    assert summary["fill_rates"]["deadline"]["filled"] == 1

    # Centralized pipeline fills both location and deadline in one step
    enrich_jobs([future_job])
    assert future_job["country_iso"] == "KE"
    assert future_job["deadline"] == f"{y}-06-25"


def test_api_crawler_runs_enrich_jobs_before_scoring_and_admission(monkeypatch):
    import asyncio
    import json

    from contracts.reader import Response
    from crawler_v2 import api_crawler as api_mod
    from crawler_v2.api_crawler import SimpleAPICrawler

    y = date.today().year + 1
    payload = json.dumps(
        {
            "jobs": [
                {
                    "title": "Programme Officer",
                    "url": "https://example.org/jobs/1",
                    "location": "Nairobi, Kenya",
                    "description": f"Closing Date: 25 June {y}",
                }
            ]
        }
    )

    events: list[tuple[str, str | None, str | None]] = []

    class _StubScorer:
        def score_job(self, job):
            events.append(("score", job.get("deadline"), job.get("country_iso")))
            return {
                "score": 100.0,
                "grade": "A",
                "factors": {},
                "issues": [],
                "needs_review": False,
            }

    class _StubRun:
        async def save(self, _save_jobs, admitted, *_args, **_kwargs):
            for job in admitted:
                events.append(("save", job.get("deadline"), job.get("country_iso")))
            return {"inserted": len(admitted), "updated": 0, "skipped": 0, "observed": 0}

    crawler = SimpleAPICrawler(db_url="postgresql://unused")
    crawler.quality_scorer = _StubScorer()
    crawler.extraction_logger = None

    async def _fake_fetch(_url, **_kwargs):
        return Response(200, payload, content_type="application/json")

    monkeypatch.setattr(crawler, "fetch_api_response", _fake_fetch)
    monkeypatch.setattr(api_mod, "log_admission_rejections", lambda *_a, **_k: None)
    monkeypatch.setattr(api_mod, "previous_kept_from_logs", lambda _fn: None)
    monkeypatch.setattr(api_mod, "previous_reader_from_logs", lambda _fn: None)

    result = asyncio.run(
        crawler.crawl_source(
            {
                "id": "src-1",
                "org_name": "Example Org",
                "careers_url": "https://example.org/api/jobs",
            },
            run=_StubRun(),
        )
    )
    assert result["status"] == "ok"
    assert events == [
        ("score", f"{y}-06-25", "KE"),
        ("save", f"{y}-06-25", "KE"),
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Closing Date: 15/12/26", "2026-12-15"),
        ("Application Deadline: 12/15/26", "2026-12-15"),
        ("Bewerbungsfrist: 27.11.26", "2026-11-27"),
        ("Deadline: 15-Dec-26", "2026-12-15"),
        ("Closing Date: 15 Dec 26", "2026-12-15"),
        ("Closing Date: Dec 15, '26", "2026-12-15"),
        ("Closing Date: 15 December 26", "2026-12-15"),
        ("Closing Date: 08/08/27", "2027-08-08"),
    ],
)
def test_extract_two_digit_year_positive(text, expected):
    assert extract_deadline_from_text(text, today=TODAY) == expected


@pytest.mark.parametrize(
    "trap",
    [
        # Ambiguous DMY vs MDY stays rejected even with 2-digit year
        "Closing Date: 06/11/26",
        # Unit word after 2-digit number must not be mistaken for a year
        "Closing Date: 15 Dec, 26 hours per week",
        "Closing Date: 15 Dec, 26 days notice",
        "Closing Date: 15 Dec 26%",
        "Closing Date: 15 Dec 26:00",
        # Out-of-window 2-digit year (e.g. 2010 or 2099) rejected by sanity bounds
        "Closing Date: 15 Dec 10",
        "Closing Date: 15/12/99",
    ],
)
def test_extract_two_digit_year_rejects_traps(trap):
    assert extract_deadline_from_text(trap, today=TODAY) is None
