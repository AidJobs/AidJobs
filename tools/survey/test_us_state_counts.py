"""Unit tests for P0 USA state-coverage eligibility codebook."""
from __future__ import annotations

from us_state_counts import classify_c3, exclusion_reason, money, rank_amount


def test_money_parses_and_rejects_junk():
    assert money("12345") == 12345
    assert money("12345.0") == 12345
    assert money("") is None
    assert money("x") is None


def test_rank_prefers_revenue_then_income_then_assets():
    assert rank_amount({"REVENUE_AMT": "10", "INCOME_AMT": "99", "ASSET_AMT": "1000"}) == (10, "revenue")
    assert rank_amount({"REVENUE_AMT": "", "INCOME_AMT": "99", "ASSET_AMT": "1000"}) == (99, "income")
    assert rank_amount({"REVENUE_AMT": "0", "INCOME_AMT": "", "ASSET_AMT": "1000"}) == (1000, "assets")
    assert rank_amount({}) == (0, "none")


def test_school_foundation_and_ntee_and_name():
    assert exclusion_reason({"FOUNDATION": "11", "NTEE_CD": "", "NAME": "ANY"}) == "school_foundation_11"
    assert exclusion_reason({"FOUNDATION": "15", "NTEE_CD": "B20", "NAME": "ANY"}) == "education_ntee_B"
    assert exclusion_reason({
        "FOUNDATION": "15", "NTEE_CD": "", "NAME": "SPRINGFIELD SCHOOL DISTRICT 1",
    }) == "school_name_heuristic"


def test_hospital_foundation_ntee_name():
    assert exclusion_reason({"FOUNDATION": "12", "NTEE_CD": "", "NAME": "ANY"}) == "hospital_foundation_12"
    assert exclusion_reason({"FOUNDATION": "15", "NTEE_CD": "E22", "NAME": "ANY"}) == "hospital_ntee_E"
    assert exclusion_reason({
        "FOUNDATION": "15", "NTEE_CD": "E91", "NAME": "VALLEY MEDICAL CENTER",
    }) == "hospital_name_heuristic"


def test_church_and_congregation():
    assert exclusion_reason({"FOUNDATION": "10", "NTEE_CD": "", "NAME": "ANY"}) == "church_foundation_10"
    assert exclusion_reason({"FOUNDATION": "15", "NTEE_CD": "X20", "NAME": "ANY"}) == "congregation_ntee_X"


def test_private_foundation_included():
    assert exclusion_reason({
        "FOUNDATION": "04", "NTEE_CD": "T20", "NAME": "SMITH FAMILY FOUNDATION",
    }) is None
    row = classify_c3({
        "EIN": "1", "NAME": "SMITH FAMILY FOUNDATION", "STATE": "CA",
        "FOUNDATION": "04", "NTEE_CD": "T20", "REVENUE_AMT": "", "INCOME_AMT": "5000000",
        "ASSET_AMT": "90000000",
    })
    assert row["eligible"] is True
    assert row["is_private_foundation"] is True
    assert row["has_finance"] is True


def test_operating_charity_kept():
    assert exclusion_reason({
        "FOUNDATION": "15", "NTEE_CD": "Q30", "NAME": "INTERNATIONAL RELIEF INC",
    }) is None


def test_hoa_sports_excluded():
    assert exclusion_reason({
        "FOUNDATION": "15", "NTEE_CD": "L50", "NAME": "OAK HOA",
    }) == "unsuitable_ntee_hoa_sports_fraternal_cemetery"


def test_academy_alone_not_auto_school():
    # Bare ACADEMY is intentionally not a school heuristic (too many false positives).
    assert exclusion_reason({
        "FOUNDATION": "15", "NTEE_CD": "A20", "NAME": "FILM ACADEMY OF THE WEST",
    }) is None
