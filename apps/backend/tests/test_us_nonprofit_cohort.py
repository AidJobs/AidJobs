"""T2-05 Slice D: EIN-gated US domestic nonprofit cohort."""
from contracts.us_nonprofit_cohort import (
    is_us_domestic_nonprofit,
    organisation_ein_verified,
)


def test_organisation_ein_verified_requires_ein_without_exclusion():
    assert organisation_ein_verified("123456789", None) is True
    assert organisation_ein_verified("123456789", "") is True
    assert organisation_ein_verified("123456789", "university") is False
    assert organisation_ein_verified(None, None) is False
    assert organisation_ein_verified("", None) is False
    assert organisation_ein_verified("   ", None) is False


def test_is_us_domestic_nonprofit_ein_gate():
    assert (
        is_us_domestic_nonprofit(
            country_iso="US",
            org_type="ingo",
            ein="123456789",
            excluded_reason=None,
            org_name="Nature Conservancy",
        )
        is True
    )
    # Soft org_type / name patterns alone do not claim nonprofit.
    assert (
        is_us_domestic_nonprofit(
            country_iso="US",
            org_type="ingo",
            ein=None,
            excluded_reason=None,
            org_name="Nature Conservancy",
        )
        is False
    )
    assert (
        is_us_domestic_nonprofit(
            country_iso="US",
            org_type="un",
            ein="123456789",
            excluded_reason=None,
            org_name="United Nations",
        )
        is False
    )
    assert (
        is_us_domestic_nonprofit(
            country_iso="KE",
            org_type="ingo",
            ein="123456789",
            excluded_reason=None,
        )
        is False
    )
    assert (
        is_us_domestic_nonprofit(
            country_iso="US",
            org_type="ingo",
            ein="123456789",
            excluded_reason="hospital",
        )
        is False
    )
