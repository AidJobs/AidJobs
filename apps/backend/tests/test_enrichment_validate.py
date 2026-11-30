"""validate_enrichment_response must drop bad confidence keys without crashing."""

from __future__ import annotations

from app.enrichment import validate_enrichment_response


def test_validate_drops_multiple_invalid_impact_confidences():
    data = {
        "impact_domain": ["Public Health & Primary Health Care"],
        "impact_confidences": {
            "Public Health & Primary Health Care": 0.9,
            "bad_high": 2.0,
            "bad_low": -0.1,
            "bad_type": "high",
        },
        "functional_role": ["Finance / Accounting / Audit"],
        "functional_confidences": {
            "Finance / Accounting / Audit": 0.8,
            "bad_role": 1.5,
        },
        "experience_level": None,
        "confidence_overall": 0.8,
    }

    # Old code deleted while iterating .items() and raised RuntimeError here.
    ok = validate_enrichment_response(data, "job-1")

    assert ok is False
    assert data["impact_confidences"] == {
        "Public Health & Primary Health Care": 0.9,
    }
    assert data["functional_confidences"] == {
        "Finance / Accounting / Audit": 0.8,
    }


def test_validate_accepts_in_range_confidences():
    data = {
        "impact_domain": ["Education (Access & Quality)"],
        "impact_confidences": {"Education (Access & Quality)": 0.75},
        "functional_role": [],
        "functional_confidences": {},
        "experience_level": None,
        "confidence_overall": 0.7,
    }

    assert validate_enrichment_response(data, "job-2") is True
    assert data["impact_confidences"] == {"Education (Access & Quality)": 0.75}
