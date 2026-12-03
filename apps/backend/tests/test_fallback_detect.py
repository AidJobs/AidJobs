"""Coverage unlock Pillar D: HTML / JobPosting JSON-LD detection (no reader)."""
from __future__ import annotations

from crawler_v2.fallback_detect import (
    count_job_posting_json_ld,
    describe_html_fallback_candidate,
    fallback_note_for_probe,
    looks_like_workday_board_html,
)

JSON_LD_ONE = """
<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"JobPosting","title":"Officer","url":"https://example.org/j/1"}
</script>
</head><body>careers</body></html>
"""

JSON_LD_GRAPH = """
<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
  {"@type":"Organization","name":"Org"},
  {"@type":"JobPosting","title":"A","url":"https://example.org/a"},
  {"@type":"JobPosting","title":"B","url":"https://example.org/b"}
]}
</script>
</head><body></body></html>
"""

WORKDAY_MARKS = """
<html><body>
<ul data-automation-id="jobPostingsList">
  <li data-automation-id="jobPosting">Role</li>
</ul>
</body></html>
"""

CXS_JSON = '{"total": 3, "jobPostings": [{"title": "A"}]}'


def test_counts_single_job_posting_json_ld():
    assert count_job_posting_json_ld(JSON_LD_ONE) == 1


def test_counts_graph_job_postings():
    assert count_job_posting_json_ld(JSON_LD_GRAPH) == 2


def test_ignores_broken_json_ld():
    html = '<script type="application/ld+json">{not json</script>'
    assert count_job_posting_json_ld(html) == 0


def test_workday_board_html_marks():
    assert looks_like_workday_board_html(WORKDAY_MARKS) is True
    assert looks_like_workday_board_html("<html><body>hello</body></html>") is False
    assert looks_like_workday_board_html(CXS_JSON) is False


def test_candidate_when_json_ld_present():
    summary = describe_html_fallback_candidate(JSON_LD_ONE)
    assert summary["candidate"] is True
    assert summary["json_ld_job_postings"] == 1
    assert "do not Activate" in summary["note"]


def test_hold_when_only_workday_spa_marks():
    summary = describe_html_fallback_candidate(WORKDAY_MARKS)
    assert summary["candidate"] is False
    assert summary["workday_board_html"] is True
    assert "hold" in summary["note"].lower()


def test_challenge_never_candidate():
    summary = describe_html_fallback_candidate(JSON_LD_ONE, challenge=True)
    assert summary["candidate"] is False
    assert "challenge" in summary["note"].lower()


def test_probe_note_when_html_missing():
    note = fallback_note_for_probe(None)
    assert note.startswith("Fallback note:")
    assert "no dual-path candidate" in note
