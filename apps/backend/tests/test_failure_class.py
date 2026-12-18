"""T2-06 failure class and empty-listing helpers."""
from __future__ import annotations

from app.failure_class import (
    FAILURE_INFRA,
    FAILURE_REFUSAL,
    FAILURE_SOURCE,
    classify_failure_class,
    is_empty_listing,
)


def test_refusal_flag_and_message():
    assert (
        classify_failure_class(status="failed", message="x", refused=True)
        == FAILURE_REFUSAL
    )
    assert (
        classify_failure_class(
            status="failed", message="refused: HTTP 202 (AWS WAF challenge)"
        )
        == FAILURE_REFUSAL
    )


def test_infra_markers_and_explicit():
    assert (
        classify_failure_class(
            status="fail", message="OperationalError: could not connect to server"
        )
        == FAILURE_INFRA
    )
    # Must not treat DB "connection refused" as employer WAF refusal.
    assert (
        classify_failure_class(status="fail", message="connection refused")
        == FAILURE_INFRA
    )
    assert (
        classify_failure_class(
            status="fail", message="boom", explicit=FAILURE_INFRA
        )
        == FAILURE_INFRA
    )


def test_lock_expiry_message_counts_as_source_failure():
    """Ownership: lost-run takeover must still increment consecutive_failures."""
    assert (
        classify_failure_class(status="fail", message="Lock expired, cause unknown")
        == FAILURE_SOURCE
    )


def test_source_markers_and_default_crawler_fail():
    assert (
        classify_failure_class(
            status="fail", message="Empty listing three times in a row"
        )
        == FAILURE_SOURCE
    )
    assert (
        classify_failure_class(status="failed", message="unknown source type")
        == FAILURE_SOURCE
    )
    assert classify_failure_class(status="failed", message="nope") == FAILURE_SOURCE


def test_is_empty_listing():
    assert is_empty_listing(found=0, status="warn", message="No jobs found")
    assert is_empty_listing(found=0, status="ok", message="Found 0 jobs")
    assert not is_empty_listing(found=0, status="failed", message="No jobs found")
    assert not is_empty_listing(found=3, status="warn", message="listing partial")
