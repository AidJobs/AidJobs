"""W-39 PR3: daily crawl-health composition, claim, and send (D1)."""
from __future__ import annotations

import inspect
import io
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock
from urllib import error

import pytest

from app import crawl_health as ch
from orchestrator import CrawlerOrchestrator


def _row(**kwargs):
    base = {
        "org_name": "Example",
        "status": "active",
        "org_type": "un",
        "crawl_frequency_days": 3,
        "next_run_at": None,
        "last_crawl_status": "ok",
        "last_crawl_message": "Found 10",
        "listing_complete": True,
        "listing_stop": None,
        "counted": True,
        "matched_active": 10,
        "active_at_start": 10,
        "found": 10,
        "valid_count": 10,
        "observed": 0,
        "prev_valid_count": None,
        "prev_observed": None,
    }
    base.update(kwargs)
    return base


_BUCKET_KEYS = (
    "failed",
    "partial",
    "refused_challenge",
    "overdue",
    "half_matched",
    "zero_jobs_sharp_drop",
    "infrastructure",
)


def _conn_with_cursor(cur):
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn


def test_classify_failed_partial_refused_overdue_half_matched():
    now = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
    overdue_run = datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc)  # > 0.5d for un
    rows = [
        _row(org_name="FailedOrg", last_crawl_status="failed", listing_complete=None),
        _row(org_name="PartialOrg", last_crawl_status="warn", listing_complete=False),
        _row(
            org_name="RefusedOrg",
            last_crawl_status="failed",
            last_crawl_message="refused: HTTP 202 (AWS WAF challenge)",
            listing_complete=None,
        ),
        _row(org_name="OverdueOrg", next_run_at=overdue_run, org_type="un"),
        _row(
            org_name="HalfOrg",
            listing_complete=True,
            counted=False,
            matched_active=2,
            active_at_start=10,
        ),
        _row(org_name="HealthyOrg"),
        _row(org_name="DeletedOrg", status="deleted", last_crawl_status="failed"),
    ]
    buckets = ch.classify_sources(rows, now=now)
    assert buckets["failed"] == ["FailedOrg", "RefusedOrg"]
    assert "PartialOrg" in buckets["partial"]
    assert buckets["refused_challenge"] == ["RefusedOrg"]
    assert any(item.startswith("OverdueOrg") for item in buckets["overdue"])
    assert any(item.startswith("HalfOrg") for item in buckets["half_matched"])
    assert buckets["zero_jobs_sharp_drop"] == []
    assert "HealthyOrg" not in str(buckets)
    assert "DeletedOrg" not in str(buckets)


def test_classify_zero_jobs_and_sharp_drop_dedicated_section():
    """T2-06: empty / half-drop leave Partial; hard fails stay under Failed only."""
    rows = [
        _row(
            org_name="EmptyOrg",
            last_crawl_status="warn",
            last_crawl_message="No jobs found",
            found=0,
            valid_count=0,
            observed=0,
            listing_complete=True,
        ),
        _row(
            org_name="DropOrg",
            last_crawl_status="ok",
            last_crawl_message="Found 2 jobs; listing complete",
            found=2,
            valid_count=2,
            observed=0,
            prev_valid_count=10,
            prev_observed=0,
            listing_complete=True,
        ),
        _row(
            org_name="CanaryPhraseOrg",
            last_crawl_status="ok",
            last_crawl_message="Found 3 jobs; canary: kept rows 3 less than half of previous 10",
            found=3,
            valid_count=None,
            observed=None,
            listing_complete=True,
        ),
        _row(
            org_name="FetchFailOrg",
            last_crawl_status="failed",
            last_crawl_message="No jobs found",
            found=0,
            listing_complete=None,
        ),
        _row(
            org_name="PartialOnlyOrg",
            last_crawl_status="warn",
            last_crawl_message="Found 4 jobs; listing partial",
            found=4,
            valid_count=4,
            listing_complete=False,
        ),
    ]
    buckets = ch.classify_sources(rows)
    zero_labels = " ".join(buckets["zero_jobs_sharp_drop"])
    assert "EmptyOrg" in zero_labels and "zero jobs" in zero_labels
    assert "DropOrg" in zero_labels and "sharp drop" in zero_labels
    assert "CanaryPhraseOrg" in zero_labels
    assert "EmptyOrg" not in buckets["partial"]
    assert "DropOrg" not in buckets["partial"]
    assert "CanaryPhraseOrg" not in buckets["partial"]
    assert "PartialOnlyOrg" in buckets["partial"]
    assert "FetchFailOrg" in buckets["failed"]
    assert "FetchFailOrg" not in zero_labels


def test_classify_infrastructure_separate_from_failed():
    rows = [
        _row(
            org_name="InfraOrg",
            last_crawl_status="fail",
            last_crawl_message="connection refused (infra)",
        ),
        _row(
            org_name="SourceFailOrg",
            last_crawl_status="failed",
            last_crawl_message="unknown source type",
        ),
    ]
    buckets = ch.classify_sources(rows)
    assert buckets["infrastructure"] == ["InfraOrg"]
    assert buckets["failed"] == ["SourceFailOrg"]


def test_compose_message_lists_none_when_empty():
    text = ch.compose_message(
        {
            "failed": [],
            "partial": ["Oxfam GB"],
            "refused_challenge": [],
            "overdue": [],
            "half_matched": [],
            "zero_jobs_sharp_drop": [],
            "infrastructure": [],
        },
        day=date(2026, 11, 22),
    )
    assert "AidJobs crawl health — 2026-11-22 UTC" in text
    assert "Partial (listing incomplete or warn):\n  - Oxfam GB" in text
    assert "Failed:\n  (none)" in text
    assert "Infrastructure:\n  (none)" in text
    assert "Zero jobs / sharp drop:\n  (none)" in text
    assert "No crawl-health issues" not in text


def test_compose_message_zero_jobs_section_and_duplicate_lines_hook():
    """T2-06 section ships; optional duplicate_lines pass-through leaves T2-07 intact."""
    text = ch.compose_message(
        {
            "failed": [],
            "partial": [],
            "refused_challenge": [],
            "overdue": [],
            "half_matched": [],
            "zero_jobs_sharp_drop": ["EmptyOrg (zero jobs)"],
            "infrastructure": [],
        },
        day=date(2026, 12, 18),
        duplicate_lines=["Agent B duplicate block:", "  - SourceX 4.0%"],
    )
    assert "Zero jobs / sharp drop:\n  - EmptyOrg (zero jobs)" in text
    assert "Agent B duplicate block:" in text
    assert "SourceX 4.0%" in text
    assert "No crawl-health issues" not in text


def test_compose_message_all_clear():
    text = ch.compose_message(
        {k: [] for k in _BUCKET_KEYS},
        day=date(2026, 11, 22),
    )
    assert "No crawl-health issues for active sources today." in text
    assert "Zero jobs / sharp drop:\n  (none)" in text


def test_compose_message_appends_duplicate_lines_after_d7():
    text = ch.compose_message(
        {k: [] for k in _BUCKET_KEYS},
        day=date(2026, 12, 18),
        d7_lines=["D-7 / closing (today, database day):", "  - Expired: 1"],
        duplicate_lines=[
            "Duplicate rate (org+title+place, open):",
            "  (none above 3%)",
        ],
    )
    d7_at = text.index("D-7 / closing")
    dup_at = text.index("Duplicate rate (org+title+place, open):")
    assert d7_at < dup_at
    assert "(none above 3%)" in text


def test_compose_message_duplicate_section_when_empty_alert_list():
    text = ch.compose_message(
        {k: [] for k in _BUCKET_KEYS},
        day=date(2026, 12, 18),
        duplicate_lines=[
            "Duplicate rate (org+title+place, open):",
            "  (none above 3%)",
        ],
    )
    assert "Duplicate rate (org+title+place, open):" in text
    assert "(none above 3%)" in text


def _patch_duplicate_metrics(monkeypatch, lines=None):
    """Avoid MagicMock cursor hanging inside load_duplicate_mail_lines."""
    monkeypatch.setattr(
        "contracts.duplicate_metrics.load_duplicate_mail_lines",
        lambda cur: lines
        if lines is not None
        else ["Duplicate rate (org+title+place, open):", "  (none above 3%)"],
    )



def test_run_crawl_health_skips_when_day_already_claimed(monkeypatch):
    cur = MagicMock()
    conn = _conn_with_cursor(cur)
    cur.fetchone.return_value = None  # ON CONFLICT DO NOTHING

    assert ch.run_crawl_health_once(conn) is None
    conn.rollback.assert_called_once()
    conn.commit.assert_not_called()


def test_run_crawl_health_log_only_without_key(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("AIDJOBS_HEALTH_TO", raising=False)
    monkeypatch.setattr(ch, "utc_today", lambda: date(2026, 11, 22))
    monkeypatch.setattr(ch, "load_source_health_rows", lambda cur: [])
    _patch_duplicate_metrics(monkeypatch)
    monkeypatch.setattr(
        ch,
        "send_resend",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("must not send")),
    )

    cur = MagicMock()
    conn = _conn_with_cursor(cur)
    cur.fetchone.return_value = {"attempted_on": date(2026, 11, 22)}

    result = ch.run_crawl_health_once(conn)
    assert result["delivery"] == "log_only"
    assert result["http_status"] is None
    assert conn.commit.call_count >= 2  # pending claim, then log_only


def test_run_crawl_health_commits_claim_before_send(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    monkeypatch.setattr(ch, "utc_today", lambda: date(2026, 11, 22))
    monkeypatch.setattr(ch, "load_source_health_rows", lambda cur: [])
    _patch_duplicate_metrics(monkeypatch)

    order = []

    def fake_send(**kwargs):
        order.append("send")
        return 200

    monkeypatch.setattr(ch, "send_resend", fake_send)

    cur = MagicMock()
    conn = _conn_with_cursor(cur)
    cur.fetchone.return_value = {"attempted_on": date(2026, 11, 22)}

    def tracking_commit():
        order.append("commit")

    conn.commit.side_effect = tracking_commit

    result = ch.run_crawl_health_once(conn)
    assert result["delivery"] == "sent"
    assert order[0] == "commit"  # pending claim before HTTP
    assert "send" in order
    assert order.index("commit") < order.index("send")


def test_run_crawl_health_sent_logs_status_only(monkeypatch, caplog):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    monkeypatch.setattr(ch, "utc_today", lambda: date(2026, 11, 22))
    monkeypatch.setattr(ch, "load_source_health_rows", lambda cur: [])
    _patch_duplicate_metrics(monkeypatch)
    monkeypatch.setattr(ch, "send_resend", lambda **kwargs: 200)

    cur = MagicMock()
    conn = _conn_with_cursor(cur)
    cur.fetchone.return_value = {"attempted_on": date(2026, 11, 22)}

    with caplog.at_level("INFO", logger="app.crawl_health"):
        result = ch.run_crawl_health_once(conn)
    assert result["delivery"] == "sent"
    assert result["http_status"] == 200
    joined = " ".join(r.message for r in caplog.records)
    assert "http_status=200" in joined
    assert "re_test_key" not in joined
    assert "Authorization" not in joined
    assert "Bearer" not in joined


def test_run_crawl_health_provider_failure_still_claims_day(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    monkeypatch.setattr(ch, "utc_today", lambda: date(2026, 11, 22))
    monkeypatch.setattr(ch, "load_source_health_rows", lambda cur: [])
    _patch_duplicate_metrics(monkeypatch)
    monkeypatch.setattr(ch, "send_resend", lambda **kwargs: 429)

    cur = MagicMock()
    conn = _conn_with_cursor(cur)
    cur.fetchone.return_value = {"attempted_on": date(2026, 11, 22)}

    result = ch.run_crawl_health_once(conn)
    assert result["delivery"] == "failed"
    assert result["http_status"] == 429
    assert conn.commit.call_count >= 2


def test_run_crawl_health_send_exception_marks_failed(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    monkeypatch.setattr(ch, "utc_today", lambda: date(2026, 11, 22))
    monkeypatch.setattr(ch, "load_source_health_rows", lambda cur: [])
    _patch_duplicate_metrics(monkeypatch)

    def boom(**kwargs):
        raise error.URLError("timed out")

    monkeypatch.setattr(ch, "send_resend", boom)

    cur = MagicMock()
    conn = _conn_with_cursor(cur)
    cur.fetchone.return_value = {"attempted_on": date(2026, 11, 22)}

    result = ch.run_crawl_health_once(conn)
    assert result["delivery"] == "failed"
    assert result["http_status"] is None


def test_send_resend_refuses_redirects(monkeypatch):
    seen = {"auth_on_request": False}

    def fake_open(req, timeout=None):
        # Authorization must be unredirected (not in req.headers that follow redirects).
        assert req.get_header("Authorization") is None or "Authorization" in getattr(
            req, "unredirected_hdrs", {}
        )
        seen["auth_on_request"] = "Authorization" in getattr(req, "unredirected_hdrs", {})
        raise error.HTTPError(ch.RESEND_URL, 302, "Found", {}, None)

    monkeypatch.setattr(ch._RESEND_OPENER, "open", fake_open)
    status = ch.send_resend(
        api_key="re_x",
        to_addr="a@b.c",
        from_addr=ch.DEFAULT_FROM,
        subject="s",
        text="t",
    )
    assert status == 302
    assert seen["auth_on_request"] is True


def test_send_resend_never_returns_body(monkeypatch):
    class _Resp:
        status = 202

        def read(self):
            return b'{"id":"secret-body"}'

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(ch._RESEND_OPENER, "open", lambda *a, **k: _Resp())
    assert ch.send_resend(
        api_key="re_x",
        to_addr="a@b.c",
        from_addr=ch.DEFAULT_FROM,
        subject="s",
        text="t",
    ) == 202


def test_send_resend_sends_explicit_user_agent(monkeypatch):
    # Resend refused the default Python-urllib User-Agent with HTTP 403 (Q-4).
    seen = {}

    class _Resp:
        status = 200

        def read(self):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_open(req, timeout=None):
        seen["user_agent"] = req.get_header("User-agent")
        seen["authorization"] = req.get_header("Authorization")
        seen["content_type"] = req.get_header("Content-type")
        return _Resp()

    monkeypatch.setattr(ch._RESEND_OPENER, "open", fake_open)
    assert ch.send_resend(
        api_key="test-key",
        to_addr="a@b.c",
        from_addr=ch.DEFAULT_FROM,
        subject="s",
        text="t",
    ) == 200
    assert seen["user_agent"] == "AidJobs-crawl-health/1.0"
    assert seen["user_agent"] == ch.RESEND_USER_AGENT
    assert seen["authorization"] == "Bearer test-key"
    assert seen["content_type"] == "application/json"


@pytest.mark.parametrize(
    "body, label",
    [
        (
            b'{"statusCode":403,"name":"invalid_api_key","message":"API key is invalid"}',
            "invalid_api_key",
        ),
        (b"error code: 1010", "cloudflare_1010"),
        (b"<html>not json test-key</html>", "unknown"),
        (b'{"name":"Not A Safe Label test-key"}', "unknown"),
    ],
)
def test_send_resend_error_logs_only_safe_label(monkeypatch, caplog, body, label):
    def fake_open(req, timeout=None):
        raise error.HTTPError(ch.RESEND_URL, 403, "Forbidden", {}, io.BytesIO(body))

    monkeypatch.setattr(ch._RESEND_OPENER, "open", fake_open)
    with caplog.at_level("DEBUG", logger="app.crawl_health"):
        status = ch.send_resend(
            api_key="test-key",
            to_addr="a@b.c",
            from_addr=ch.DEFAULT_FROM,
            subject="s",
            text="t",
        )
    assert status == 403
    messages = [r.getMessage() for r in caplog.records]
    assert messages == [
        f"[resend] provider error; http_status=403; error_label={label}"
    ]
    assert "test-key" not in caplog.text
    assert "Bearer" not in caplog.text


def test_send_resend_success_logs_nothing(monkeypatch, caplog):
    class _Resp:
        status = 200

        def read(self):
            return b'{"id":"x"}'

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(ch._RESEND_OPENER, "open", lambda *a, **k: _Resp())
    with caplog.at_level("DEBUG", logger="app.crawl_health"):
        assert ch.send_resend(
            api_key="test-key",
            to_addr="a@b.c",
            from_addr=ch.DEFAULT_FROM,
            subject="s",
            text="t",
        ) == 200
    assert caplog.records == []


def test_scheduler_calls_crawl_health_without_stopping_on_error():
    # C-7: in the daily task, apart from the crawls, so a mail failure cannot skip them.
    source = inspect.getsource(CrawlerOrchestrator._daily_report)
    assert "crawl_health_once" in source
    assert "Crawl-health error" in source
    assert "paused_retry_once" in source
    assert source.index("paused_retry_once") < source.index("crawl_health_once")
    assert "crawl_health_once" not in inspect.getsource(CrawlerOrchestrator.scheduler_loop)


# New, ongoing and paused ---------------------------------------------------------------------

_NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
_DAY = date(2026, 12, 29)
_RUN_KEYS = ("listing_complete", "listing_stop", "counted", "matched_active",
             "active_at_start", "found", "valid_count", "observed")


def _run(days_ago, status="ok", message="Found 10", **kwargs):
    run = {
        "ran_at": _NOW - timedelta(days=days_ago),
        "status": status,
        "message": message,
        "listing_complete": True,
        "listing_stop": None,
        "counted": True,
        "matched_active": 10,
        "active_at_start": 10,
        "found": 10,
        "valid_count": 10,
        "observed": 0,
    }
    run.update(kwargs)
    return run


def _partial(days_ago, stop="pager not followed"):
    return _run(days_ago, "warn", "Found 10 jobs; listing partial",
                listing_complete=False, listing_stop=stop, counted=False)


def _empty(days_ago, **kwargs):
    fields = {"found": 0, "valid_count": 0, "counted": False, "matched_active": 0,
              "active_at_start": 0}
    fields.update(kwargs)
    return _run(days_ago, "warn", "No jobs found", **fields)


def _live(name, runs, **kwargs):
    """The source row load_source_health_rows would give for these runs (newest first)."""
    latest = runs[0]
    fields = {key: latest[key] for key in _RUN_KEYS}
    fields.update(id=name, org_name=name, last_crawl_status=latest["status"],
                  last_crawl_message=latest["message"], last_run_at=latest["ran_at"])
    if len(runs) > 1:
        fields.update(prev_valid_count=runs[1]["valid_count"],
                      prev_observed=runs[1]["observed"])
    fields.update(kwargs)
    return _row(**fields)


def _split(sources, **overrides):
    rows = [_live(name, runs, **overrides.get(name, {})) for name, runs in sources.items()]
    return ch.split_health_issues(rows, sources, now=_NOW)


def test_an_issue_held_for_two_runs_since_three_days_ago_is_ongoing():
    split = _split({
        "British Red Cross": [_partial(1), _partial(3), _run(5)],
        "Fresh": [_partial(0), _partial(2), _run(9)],
        "Single": [_partial(10), _run(12)],
    })
    assert split["ongoing"] == ["British Red Cross — partial since 2026-12-26 (2 runs)"]
    assert split["new"]["partial"] == ["Fresh", "Single"]


def test_a_partial_streak_needs_the_same_listing_stop():
    split = _split({"Changed": [_partial(1), _partial(5, "no stated total")]})
    assert split["ongoing"] == []
    assert split["new"]["partial"] == ["Changed"]


def test_each_kind_of_issue_is_walked_back_with_its_own_rule():
    half = {"counted": False, "matched_active": 1, "active_at_start": 3}
    split = _split({
        "Down": [_run(1, "failed", "HTTP 404", listing_complete=None),
                 _run(4, "failed", "HTTP 500", listing_complete=None)],
        "Empty": [_empty(1), _empty(4), _run(8)],
        "Half": [_run(1, **half), _run(4, **half)],
        "Walled": [_run(1, "failed", "HTTP 429", listing_complete=None),
                   _run(4, "failed", "HTTP 429", listing_complete=None)],
    })
    assert split["ongoing"] == [
        "Down — failed since 2026-12-25 (2 runs)",
        "Walled — failed since 2026-12-25 (2 runs)",
        "Empty — zero jobs since 2026-12-25 (2 runs)",
        "Walled — refused / challenge since 2026-12-25 (2 runs)",
        "Half — half-matched since 2026-12-25 (2 runs)",
    ]
    assert not any(split["new"].values())


def test_a_sharp_drop_streak_uses_each_runs_previous_kept_count():
    def kept(days_ago, n):
        return _run(days_ago, found=n, valid_count=n)

    split = _split({"Dropping": [kept(1, 2), kept(4, 5), kept(7, 20)]})
    assert split["ongoing"] == ["Dropping — sharp drop since 2026-12-25 (2 runs)"]
    # A sharp drop before a zero-jobs run is a different issue.
    split = _split({"Mixed": [_empty(1), kept(4, 2), kept(7, 20)]})
    assert split["ongoing"] == []
    assert split["new"]["zero_jobs_sharp_drop"][0].startswith("Mixed (zero jobs")


def test_the_empty_listing_escalation_is_the_zero_jobs_streak():
    incomplete = {"listing_complete": False, "listing_stop": "no stated total"}
    escalated = {"last_crawl_status": "fail",
                 "last_crawl_message": "No jobs found; Empty listing three times in a row"}
    split = _split(
        {"Heal the Bay": [_empty(0, **incomplete), _empty(5, **incomplete),
                          _empty(10, **incomplete)]},
        **{"Heal the Bay": escalated},
    )
    assert split["ongoing"] == ["Heal the Bay — zero jobs since 2026-12-19 (3 runs)"]
    assert not any(split["new"].values())

    # Too recent to be ongoing: one zero-jobs entry, neither Failed nor Partial.
    split = _split(
        {"Recent": [_empty(0, **incomplete), _empty(1, **incomplete),
                    _empty(2, **incomplete)]},
        Recent=escalated,
    )
    assert split["ongoing"] == []
    assert split["new"]["zero_jobs_sharp_drop"] == ["Recent (zero jobs)"]
    assert split["new"]["failed"] == [] and split["new"]["partial"] == []


def test_a_real_failure_after_empty_runs_stays_a_failure():
    split = _split({"Broken": [_run(0, "failed", "HTTP 404", listing_complete=None, found=0),
                               _empty(4), _empty(8)]})
    assert split["new"]["failed"] == ["Broken"]
    assert split["ongoing"] == []


def test_infrastructure_and_overdue_stay_in_the_main_sections():
    fails = [_run(1, "failed", "connection reset", listing_complete=None),
             _run(5, "failed", "connection reset", listing_complete=None)]
    split = _split(
        {"Infra": fails, "Late": [_run(1), _run(5)]},
        Infra={"last_crawl_message": "connection reset (infra)"},
        Late={"next_run_at": _NOW - timedelta(days=20)},
    )
    assert split["new"]["infrastructure"] == ["Infra"]
    assert split["new"]["overdue"][0].startswith("Late")
    assert split["ongoing"] == []


def test_a_streak_that_fills_the_window_is_marked_as_at_least():
    runs = [_partial(i) for i in range(ch.HISTORY_RUNS + 1)]
    split = _split({"Long": runs})
    since = (_NOW - timedelta(days=ch.HISTORY_RUNS - 1)).date().isoformat()
    assert split["ongoing"] == [
        f"Long — partial since {since} or earlier (at least {ch.HISTORY_RUNS} runs)"
    ]
    split = _split({"Exact": runs[: ch.HISTORY_RUNS]})
    assert split["ongoing"] == [f"Exact — partial since {since} ({ch.HISTORY_RUNS} runs)"]


def test_changing_counts_in_a_listing_stop_keep_the_partial_streak():
    split = _split({
        "Offsets": [_partial(1, "total changed from 22 to 0 on https://x.org/?startrow=117"),
                    _partial(4, "total changed from 9 to 7 on https://x.org/?startrow=50")],
        "Codes": [_partial(1, "HTTP 503 on https://x.org/?page=2"),
                  _partial(4, "HTTP 404 on https://x.org/?page=2")],
    })
    assert split["ongoing"] == ["Offsets — partial since 2026-12-25 (2 runs)"]
    assert split["new"]["partial"] == ["Codes"]


def test_an_interrupted_run_neither_counts_nor_breaks_a_streak():
    stopped = _run(2, "interrupted", "Interrupted: shutdown", listing_complete=None, found=0)
    split = _split({"Restarted": [_partial(1), stopped, _partial(4)]})
    assert split["ongoing"] == ["Restarted — partial since 2026-12-25 (2 runs)"]


def test_an_earlier_infrastructure_failure_does_not_extend_a_failed_streak():
    split = _split({"Down": [
        _run(1, "fail", "HTTP 404", listing_complete=None),
        _run(4, "fail", "OperationalError: could not connect to server", listing_complete=None),
    ]})
    assert split["ongoing"] == []
    assert split["new"]["failed"] == ["Down"]


def test_the_weekly_retry_message_keeps_an_escalation_as_zero_jobs():
    from orchestrator import WEEKLY_PAUSED_RETRY_MESSAGE

    assert ch._WEEKLY_RETRY == WEEKLY_PAUSED_RETRY_MESSAGE
    retry = {"last_crawl_status": "fail", "last_crawl_message": WEEKLY_PAUSED_RETRY_MESSAGE}
    split = _split({"Back": [_empty(8), _empty(12)]}, Back=retry)
    assert split["ongoing"] == ["Back — zero jobs since 2026-12-17 (2 runs)"]
    assert not any(split["new"].values())


def test_an_escalation_whose_latest_run_is_not_zero_jobs_stays_failed():
    stopped = _run(0, "interrupted", "Interrupted: no free crawl slot",
                   listing_complete=None, found=0)
    escalated = {"last_crawl_status": "fail",
                 "last_crawl_message": "No jobs found; Empty listing three times in a row"}
    split = _split({"Queued": [stopped, _empty(1), _empty(5)]}, Queued=escalated)
    assert split["new"]["failed"] == ["Queued"]
    assert split["ongoing"] == []


def test_a_run_finished_between_the_two_reads_is_left_out():
    runs = [_partial(1), _partial(4)]
    row = _live("Raced", runs)
    split = ch.split_health_issues([row], {"Raced": [_run(0), *runs]}, now=_NOW)
    assert split["ongoing"] == ["Raced — partial since 2026-12-25 (2 runs)"]


def test_a_zero_jobs_run_does_not_extend_a_sharp_drop_streak():
    phrase = "less than half of previous"
    latest = _run(1, "warn", phrase, found=3, valid_count=3)
    split = _split({"Bounce": [latest, _empty(4), _run(7, found=20, valid_count=20)]})
    assert split["ongoing"] == []
    assert split["new"]["zero_jobs_sharp_drop"] == ["Bounce (sharp drop kept 3 of previous 0)"]


def test_paused_sources_have_their_own_section_only():
    runs = [_run(3, "failed", "Refused: HTTP 202", listing_complete=None),
            _run(6, "failed", "Refused: HTTP 202", listing_complete=None)]
    rows = [
        _live("Oxfam GB", runs, status="paused",
              last_crawl_message="Refused: HTTP 202 (auto-paused after 5 failures)"),
        _row(id="never", org_name="Never", status="paused", last_crawl_message=None),
    ]
    split = ch.split_health_issues(rows, {"Oxfam GB": runs}, now=_NOW)
    assert split["paused"] == [
        "Oxfam GB — last crawl 2026-12-26: Refused: HTTP 202 (auto-paused after 5 failures)",
        "Never — last crawl unknown: (no message)",
    ]
    assert split["auto_paused"] == split["paused"]
    assert split["lasting_pause"] == []
    assert split["ongoing"] == []
    assert not any(split["new"].values())


def test_only_flagged_unpaused_sources_need_history():
    rows = [
        _row(id="a", org_name="A", last_crawl_status="failed", listing_complete=None),
        _row(id="b", org_name="B"),
        _row(id="c", org_name="C", status="paused", last_crawl_status="failed"),
        _row(id="d", org_name="D", last_crawl_status="fail",
             last_crawl_message="reset (infra)", listing_complete=None),
        _row(id="e", org_name="E", next_run_at=_NOW - timedelta(days=20)),
    ]
    assert ch.sources_needing_history(rows, now=_NOW) == ["a"]


def test_the_split_message_has_new_ongoing_and_paused_sections():
    split = {"new": {k: [] for k in _BUCKET_KEYS},
             "ongoing": ["Old — partial since 2026-12-02 (19 runs)"],
             "paused": ["Off — last crawl 2026-12-26: HTTP 404"]}
    split["new"]["failed"] = ["Fresh"]
    text = ch.compose_split_message(
        split, day=_DAY, d7_lines=["D-7 block"], duplicate_lines=["Dup block"])
    order = ["AidJobs crawl health — 2026-12-29 UTC", "New issues", "Failed:\n  - Fresh",
             "Infrastructure:\n  (none)", "Ongoing (unchanged):\n  - Old — partial",
             "Auto-paused sources:\n  - Off", "Lasting pause:\n  (none)",
             "D-7 block", "Dup block"]
    positions = [text.index(part) for part in order]
    assert positions == sorted(positions)
    assert "No crawl-health issues" not in text and "No new crawl-health issues" not in text


@pytest.mark.parametrize("ongoing, paused, expected", [
    ([], [], "No crawl-health issues for active sources today."),
    (["Old — failed since 2026-12-01 (4 runs)"], [],
     "No new crawl-health issues today; ongoing issues are listed below."),
    ([], ["Off — last crawl unknown: (no message)"],
     "No crawl-health issues for active sources today; paused sources are listed below."),
    (["Old — failed since 2026-12-01 (4 runs)"], ["Off — last crawl unknown: (no message)"],
     "No new crawl-health issues today; ongoing issues and paused sources are listed below."),
])
def test_the_all_clear_sentence_fits_what_is_listed(ongoing, paused, expected):
    split = {"new": {k: [] for k in _BUCKET_KEYS}, "ongoing": ongoing, "paused": paused}
    text = ch.compose_split_message(split, day=_DAY)
    assert expected in text
    if not ongoing:
        assert "Ongoing (unchanged):\n  (none)" in text
    if not paused:
        assert "Auto-paused sources:\n  (none)" in text
        assert "Lasting pause:\n  (none)" in text


class _FakeCursor:
    def __init__(self):
        self.statements = []

    def execute(self, query, params=None):
        self.statements.append(" ".join(query.split()))

    def fetchone(self):
        return {"attempted_on": _DAY}


def _patch_sources(monkeypatch, sources):
    rows = [_live(name, runs) for name, runs in sources.items()]
    monkeypatch.setattr(ch, "utc_today", lambda: _DAY)
    monkeypatch.setattr(ch, "load_source_health_rows", lambda cur: rows)
    _patch_duplicate_metrics(monkeypatch, ["Dup block"])
    return rows


def test_the_preview_composes_without_claiming_or_sending(monkeypatch):
    sources = {"Old": [_partial(1), _partial(5)]}
    _patch_sources(monkeypatch, sources)
    monkeypatch.setattr(ch, "load_crawl_history", lambda cur, ids: sources)
    monkeypatch.setattr(
        ch, "send_resend", lambda **kwargs: (_ for _ in ()).throw(AssertionError("sent")))
    cur = _FakeCursor()
    body = ch.compose_crawl_health_body(cur, now=_NOW)
    assert "Old — partial since 2026-12-24 (2 runs)" in body
    assert "Dup block" in body
    assert cur.statements == ["SAVEPOINT crawl_health_history",
                              "RELEASE SAVEPOINT crawl_health_history"]


def test_a_history_failure_sends_the_old_layout(monkeypatch, caplog):
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_not_real_0123456789")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "ops@example.org")
    rows = _patch_sources(monkeypatch, {"Old": [_partial(1), _partial(5)]})
    rows.append(_row(id="p", org_name="Off", status="paused", last_crawl_status="failed",
                     listing_complete=None))

    def broken(cur, ids):
        raise RuntimeError("history broke")

    monkeypatch.setattr(ch, "load_crawl_history", broken)
    sent = {}
    monkeypatch.setattr(ch, "send_resend", lambda **kwargs: sent.update(kwargs) or 200)
    cur = _FakeCursor()
    with caplog.at_level("WARNING", logger="app.crawl_health"):
        result = ch.run_crawl_health_once(_conn_with_cursor(cur))
    expected = ch.compose_message(ch.classify_sources(rows), day=_DAY,
                                  duplicate_lines=["Dup block"])
    assert sent["text"] == expected
    assert "ROLLBACK TO SAVEPOINT crawl_health_history" in cur.statements
    assert "history" in caplog.text
    assert set(result) == {"day", "delivery", "http_status", "buckets"}
    assert result["buckets"] == ch.classify_sources(rows)


def test_lasting_pause_is_listed_apart_from_auto_pause():
    rows = [
        _row(id="auto", org_name="Auto", status="paused",
             last_crawl_message="HTTP 404 (auto-paused after 5 failures)"),
        _row(id="hand", org_name="Hand", status="paused", lasting_pause=True,
             last_crawl_message="Found 3 jobs"),
    ]
    split = ch.split_health_issues(rows, {}, now=_NOW)
    assert split["auto_paused"] == [
        "Auto — last crawl unknown: HTTP 404 (auto-paused after 5 failures)"]
    assert split["lasting_pause"] == ["Hand — last crawl unknown: Found 3 jobs"]
    text = ch.compose_split_message(split, day=_DAY)
    assert "Auto-paused sources:\n  - Auto" in text
    assert "Lasting pause:\n  - Hand" in text
    assert "weekly retry" not in text.lower()
