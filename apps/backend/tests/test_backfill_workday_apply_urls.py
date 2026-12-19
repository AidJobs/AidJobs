"""Unit tests for Workday Apply URL backfill planning (no database)."""
from __future__ import annotations

from contracts.identity import both_keys
from scripts.backfill_workday_apply_urls import (
    UPDATE_SQL,
    evaluate_rows,
    missing_site_shape,
    plan_row,
    reference_from_path,
)


def test_missing_site_shape():
    assert missing_site_shape(
        "https://wri.wd501.myworkdayjobs.com/job/City/Role_JR1"
    )
    assert not missing_site_shape(
        "https://wri.wd501.myworkdayjobs.com/WRI/job/City/Role_JR1"
    )
    assert not missing_site_shape(
        "https://job-boards.greenhouse.io/x/jobs/1"
    )


def test_reference_from_path():
    assert reference_from_path("/job/City/Role_JR104429") == "JR104429"
    assert reference_from_path("/job/City/Intern_2026-JR100590") == "JR100590"
    assert reference_from_path("/job/City/Role") is None


def test_plan_row_wri_and_nature():
    wri = plan_row(
        {
            "id": "a",
            "title": "Intern",
            "apply_url": (
                "https://wri.wd501.myworkdayjobs.com/job/"
                "The-Hague-The-Netherlands/Intern_2026-JR100590"
            ),
            "canonical_hash": "old",
            "careers_url": "https://wri.wd501.myworkdayjobs.com/WRI",
            "org_name": "World Resources Institute",
        }
    )
    assert wri is not None and wri.get("skip") is None
    assert wri["apply_url"] == (
        "https://wri.wd501.myworkdayjobs.com/WRI/job/"
        "The-Hague-The-Netherlands/Intern_2026-JR100590"
    )
    assert wri["canonical_hash"] in both_keys(
        "Intern", wri["apply_url"], "JR100590"
    )

    nature = plan_row(
        {
            "id": "b",
            "title": "Preserve Manager",
            "apply_url": (
                "https://nature.wd108.myworkdayjobs.com/job/"
                "PALMYRA/Preserve-Manager_JR103499-1"
            ),
            "canonical_hash": "old",
            "careers_url": "https://nature.wd108.myworkdayjobs.com/ExternalCareers",
            "org_name": "Nature Conservancy",
        }
    )
    assert nature is not None and nature.get("skip") is None
    assert "/ExternalCareers/job/" in nature["apply_url"]


def test_plan_row_skips_unknown_board():
    plan = plan_row(
        {
            "id": "c",
            "title": "X",
            "apply_url": "https://nature.wd108.myworkdayjobs.com/job/City/Role_JR1",
            "canonical_hash": "old",
            "careers_url": "https://www.example.org/careers",
            "org_name": "X",
        }
    )
    assert plan is not None
    assert plan["skip"] == "unrecognised_source_board"


def test_evaluate_already_ok():
    changes, skipped, tally = evaluate_rows(
        [
            {
                "id": "1",
                "title": "Ok",
                "apply_url": "https://wri.wd501.myworkdayjobs.com/WRI/job/City/Role_JR1",
                "canonical_hash": "h",
                "careers_url": "https://wri.wd501.myworkdayjobs.com/WRI",
                "org_name": "WRI",
            }
        ]
    )
    assert changes == [] and skipped == []
    assert tally["already_ok_shape"] == 1
    assert tally["would_rewrite"] == 0


def test_update_sql_clears_health_when_apply_url_changes():
    assert "apply_url IS DISTINCT FROM %(apply_url)s" in UPDATE_SQL
    assert "last_checked_at" in UPDATE_SQL
    assert "link_status" in UPDATE_SQL
