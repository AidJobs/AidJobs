"""T2-07 / D-8: per-source duplicate rate fixtures. No database."""
from __future__ import annotations

import pytest

from contracts.count_dedupe import CountDedupeAlgorithmMismatch
from contracts.duplicate_metrics import (
    DUPLICATE_ALERT_THRESHOLD,
    format_duplicate_mail_lines,
    heuristics_flag_mail_line,
    per_source_duplicate_stats,
)


def _job(**kwargs):
    base = {
        "id": "1",
        "source_id": "s-a",
        "source_org_name": "Source A",
        "organisation_id": "org-1",
        "org_name": "Org",
        "title": "Officer",
        "location_raw": "Nairobi",
    }
    base.update(kwargs)
    return base


def test_threshold_is_three_percent():
    assert DUPLICATE_ALERT_THRESHOLD == 0.03


def test_source_at_one_percent_not_flagged_five_percent_is():
    # Source A: 100 open, 1 extra → 1%
    rows_a = [
        _job(id=str(i), source_id="s-a", source_org_name="Source A", title=f"T{i}")
        for i in range(99)
    ]
    rows_a.append(
        _job(
            id="dup-a",
            source_id="s-a",
            source_org_name="Source A",
            title="T0",
            location_raw="Nairobi",
        )
    )
    # Source B: 20 open, 1 extra → 5%
    rows_b = [
        _job(id=f"b{i}", source_id="s-b", source_org_name="Source B", title=f"B{i}")
        for i in range(19)
    ]
    rows_b.append(
        _job(
            id="dup-b",
            source_id="s-b",
            source_org_name="Source B",
            title="B0",
            location_raw="Nairobi",
        )
    )
    stats = per_source_duplicate_stats(rows_a + rows_b)
    by_label = {s["label"]: s for s in stats}
    assert abs(by_label["Source A"]["rate"] - 0.01) < 1e-9
    assert abs(by_label["Source B"]["rate"] - 0.05) < 1e-9
    lines = format_duplicate_mail_lines(stats)
    body = "\n".join(lines)
    assert "Duplicate rate (org+title+place, open):" in body
    assert "Source B" in body
    assert "5.0%" in body
    assert "Source A" not in "\n".join(lines[1:])  # not in alert list


def test_empty_open_no_divide_by_zero():
    assert per_source_duplicate_stats([]) == []
    lines = format_duplicate_mail_lines([])
    assert lines[0] == "Duplicate rate (org+title+place, open):"
    assert lines[1] == "  (none above 3%)"


def test_format_lines_stable_when_none_above():
    rows = [_job(id="1", title="Only")]
    stats = per_source_duplicate_stats(rows)
    assert stats[0]["rate"] == 0.0
    assert format_duplicate_mail_lines(stats) == [
        "Duplicate rate (org+title+place, open):",
        "  (none above 3%)",
    ]


def test_cross_source_duplicates_do_not_inflate_per_source_rate():
    # Same org+title+place on two sources: each source rate is 0.
    rows = [
        _job(id="1", source_id="s-a", source_org_name="A"),
        _job(id="2", source_id="s-b", source_org_name="B"),
    ]
    stats = per_source_duplicate_stats(rows)
    assert all(s["rate"] == 0.0 for s in stats)


def test_algorithm_mismatch_refuses():
    with pytest.raises(CountDedupeAlgorithmMismatch):
        per_source_duplicate_stats([_job()], algorithm_id="wrong")
    with pytest.raises(CountDedupeAlgorithmMismatch):
        format_duplicate_mail_lines([], algorithm_id="wrong")


def test_heuristics_flag_soft_pin():
    assert heuristics_flag_mail_line(env_value=None) is None
    assert heuristics_flag_mail_line(env_value="true") is None
    assert heuristics_flag_mail_line(env_value="1") is None
    line = heuristics_flag_mail_line(env_value="false")
    assert line is not None
    assert "Identity heuristics flag mismatch" in line
    assert "false" in line
