"""Package R: central remote / home-based modality detector."""
from __future__ import annotations

from app.title_facts import DESCRIPTION_PREFIX_LIMIT, facts_of
from contracts.remote_modality import (
    apply_remote_modality,
    classify_work_modality_kinds,
    modality_chip_label,
    modality_from_texts,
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


def test_negated_remote_is_not_modality():
    assert text_says_remote_modality(
        "Officer",
        "This role is not remote; based in Nairobi.",
    ) is False
    assert text_says_remote_modality(None, "Remote work is not available for this post.") is False
    assert text_says_remote_modality(
        None,
        "Staff cannot work remotely from another country.",
    ) is False
    assert text_says_remote_modality(
        None,
        "This position does not offer remote work arrangements.",
    ) is False
    assert text_says_remote_modality(
        None,
        "The employer does not permit remote work for this post.",
    ) is False
    # Strong positive cue still wins when negation is about something else.
    assert text_says_remote_modality(
        None,
        "Home-based role. Travel to remote areas may be required.",
    ) is True


def test_location_remote_text_is_caught_at_persist_not_place_job():
    from crawler_v2.simple_crawler import place_job

    job = {"title": "Officer", "location_raw": "Remote, Kenya", "description": "Office support."}
    place_job(job)
    assert "is_remote" not in job
    apply_remote_modality(job)
    assert job["is_remote"] is True

def test_clear_modality_phrases():
    assert text_says_remote_modality("Officer (Remote)") is True
    assert text_says_remote_modality(None, "Fully remote working arrangement.") is True
    assert text_says_remote_modality(None, "Le poste est en télétravail.") is True
    assert text_says_remote_modality(None, "Work from home; report to Nairobi hub.") is True

def test_apply_or_true_never_clears():
    row = {"title": "Driver", "description": "Office-based in Juba.", "is_remote": True}
    apply_remote_modality(row)
    assert row["is_remote"] is True
    quiet = {"title": "Driver", "description": "Office-based in Juba.", "is_remote": False}
    apply_remote_modality(quiet)
    assert "is_remote" not in quiet
    late = {"title": "Consultant", "description": "x" * 600 + " Role is remote working."}
    apply_remote_modality(late)
    assert late["is_remote"] is True


def test_upsert_does_not_clear_stored_remote_on_silent_recrawl():
    from datetime import datetime, timezone

    from contracts.identity import both_keys
    from contracts.models import CrawlRun
    from contracts.upsert import upsert

    observed = datetime(2026, 12, 2, tzinfo=timezone.utc)
    title = "Programme Officer"
    apply_url = "https://example.org/jobs/1"
    keys = list(both_keys(title, apply_url, None))
    catalog = [
        {
            "id": "job-1",
            "canonical_hash": keys[0],
            "title": title,
            "apply_url": apply_url,
            "is_remote": True,
            "deleted_at": None,
        }
    ]
    candidate = {
        "title": title,
        "apply_url": apply_url,
        "description": "Office-based in Juba with field travel.",
        "is_remote": False,
    }
    apply_remote_modality(candidate)
    assert "is_remote" not in candidate
    crawl = CrawlRun(source_id="src")
    upsert(
        catalog,
        candidate,
        crawl,
        observed_at=observed,
        heuristics=False,
    )
    # Other fields may update; is_remote must not be cleared by a silent False.
    assert catalog[0]["is_remote"] is True


def test_html_description_is_scanned():
    html = "<p>" + ("y" * 520) + "</p><p>This role is <strong>remote</strong>.</p>"
    assert text_says_remote_modality("Specialist", html) is True


def test_benefits_boilerplate_is_not_modality():
    boilerplate = (
        "You’ll get: • Flexible working: Remote and hybrid working, flexitime, "
        "compressed hours, and more."
    )
    assert text_says_remote_modality("Shop Assistant", boilerplate) is False
    assert text_says_remote_modality(
        "Case Aide",
        "…or even connecting remotely from your home on fundraising campaigns.",
    ) is False
    assert facts_of("Shop Assistant", boilerplate)["remote"] is False


def test_home_based_survives_hybrid_addition():
    assert "home_based" in classify_work_modality_kinds(
        None,
        "This consultancy is home-based with travel.",
    )
    assert modality_from_texts(None, "This consultancy is home-based with travel.") == "Home-based"
    assert facts_of("Specialist", "Home-based role for 6 months.")["modality"] == "Home-based"


def test_hybrid_and_combined_chip_labels():
    assert "hybrid" in classify_work_modality_kinds(None, "Hybrid working arrangement.")
    assert modality_chip_label(frozenset({"hybrid"})) == "Hybrid"
    assert modality_chip_label(frozenset({"remote", "hybrid"})) == "Remote / Hybrid"
    assert modality_chip_label(frozenset({"home_based", "hybrid"})) == "Home-based / Hybrid"
    assert facts_of("Officer", "This is a hybrid role based in Nairobi.")["remote"] is True
    assert facts_of("Officer", "This is a hybrid role based in Nairobi.")["modality"] == "Hybrid"
