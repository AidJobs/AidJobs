"""Package R: central remote / home-based modality detector."""
from __future__ import annotations

from app.title_facts import DESCRIPTION_PREFIX_LIMIT, facts_of
from contracts.remote_modality import (
    apply_remote_modality,
    remote_from_texts,
    text_says_remote_modality,
)


def test_full_jd_home_based_past_prefix_is_remote():
    padding = "x" * (DESCRIPTION_PREFIX_LIMIT + 50)
    description = padding + " This consultancy is home-based with occasional travel."
    assert text_says_remote_modality("Specialist", description) is True
    assert facts_of("Specialist", description)["remote"] is True
    assert remote_from_texts("Specialist", description) is True


def test_remote_area_and_sensing_are_not_modality():
    assert text_says_remote_modality("Officer", "Hardship posting in a remote area.") is False
    assert text_says_remote_modality("Officer", "Travel to remote communities.") is False
    assert text_says_remote_modality("Remote Sensing Analyst") is False
    assert facts_of("Officer", "Hardship posting in a remote area.")["remote"] is False


def test_clear_modality_phrases():
    assert text_says_remote_modality("Officer (Remote)") is True
    assert text_says_remote_modality(None, "Fully remote working arrangement.") is True
    assert text_says_remote_modality(None, "Le poste est en télétravail.") is True
    assert text_says_remote_modality(None, "Work from home; report to Nairobi hub.") is True


def test_apply_or_true_never_clears():
    row = {"title": "Driver", "description": "Office-based in Juba.", "is_remote": True}
    apply_remote_modality(row)
    assert row["is_remote"] is True
    quiet = {"title": "Driver", "description": "Office-based in Juba."}
    apply_remote_modality(quiet)
    assert quiet.get("is_remote") is not True
    late = {"title": "Consultant", "description": "x" * 600 + " Role is remote working."}
    apply_remote_modality(late)
    assert late["is_remote"] is True


def test_html_description_is_scanned():
    html = "<p>" + ("y" * 520) + "</p><p>This role is <strong>remote</strong>.</p>"
    assert text_says_remote_modality("Specialist", html) is True
