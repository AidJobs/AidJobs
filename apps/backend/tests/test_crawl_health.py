"""W-39 PR3: daily crawl-health composition, claim, and send (D1)."""
from __future__ import annotations

import inspect
import io
from datetime import date, datetime, timezone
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
    source = inspect.getsource(CrawlerOrchestrator.scheduler_loop)
    assert "crawl_health_once" in source
    assert "Crawl-health error" in source
    assert "paused_retry_once" in source
    # Own try so a mail failure does not skip due crawls.
    assert source.index("paused_retry_once") < source.index("crawl_health_once")
    assert source.index("crawl_health_once") < source.index("run_due_sources_once")
