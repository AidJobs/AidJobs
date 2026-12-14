"""Lockstep with apps/frontend/lib/site/textMatch.ts / textMatch.test.ts."""

from app.text_match import fold_token, light_stem, matches_text_query


def test_rejects_wash_inside_washington():
    assert matches_text_query("Senior Adviser Washington DC United States", "wash") is False


def test_accepts_wash_whole_word():
    assert matches_text_query("WASH Specialist Nairobi Kenya", "wash") is True


def test_rejects_uk_inside_ukraine():
    haystack = "Associate Programme Officer United Nations Ukraine KYIV"
    assert matches_text_query(haystack, "uk") is False


def test_rejects_usa_inside_jerusalem_lusaka_usage():
    assert matches_text_query("Officer East Jerusalem State of Palestine", "usa") is False
    assert matches_text_query("Health Specialist Lusaka Zambia", "usa") is False
    assert matches_text_query("machines a usage intensif", "usa") is False


def test_accepts_usa_in_new_york_usa():
    assert matches_text_query("Consultant New York, USA UNICEF", "usa") is True


def test_folds_programme_program():
    assert matches_text_query("Programme Manager UNICEF", "program") is True
    assert matches_text_query("Program Manager UNICEF", "programme") is True


def test_light_stems_partnership():
    assert matches_text_query("Partnerships Officer UNICEF", "partnership") is True
    assert light_stem("Partnerships") == "partnership"


def test_home_based_hyphen():
    assert matches_text_query("Consultant Italy Remote / Home-based", "home-based") is True


def test_fold_token():
    assert fold_token("organization") == "organisation"
    assert fold_token("programme") == "program"
    assert fold_token("civilization") == "civilization"


def test_ignores_ampersand_in_query():
    haystack = "Climate Resilience Specialist Brazil"
    assert matches_text_query(haystack, "Climate & Resilience") is True


def test_stems_monitoring():
    assert matches_text_query("Monitoring Officer UNICEF", "monitor") is True
