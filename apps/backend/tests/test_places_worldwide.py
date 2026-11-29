"""Worldwide capitals and regions (docs/architecture/location-coverage-plan.md, sections 5 and 5a).

A capital or first-level region places a job on its own. A town does not: it needs a country or
region in the text. A name that belongs to more than one country is never placed. Curated names
keep their country.
"""

import time

import pytest

from contracts import places, places_worldwide
from contracts.countries import COUNTRY_NAMES, name_key, read_location


def test_generated_tables_have_no_name_in_two_tables():
    capitals = set(places_worldwide.WORLD_CAPITALS)
    regions = set(places_worldwide.WORLD_REGIONS)
    ambiguous = set(places_worldwide.WORLD_AMBIGUOUS)
    assert not capitals & ambiguous
    assert not regions & ambiguous


def test_generated_tables_hold_no_curated_name():
    curated = set(places.SUBDIVISIONS) | set(places.UNAMBIGUOUS_CITIES)
    assert not curated & set(places_worldwide.WORLD_CAPITALS)
    assert not curated & set(places_worldwide.WORLD_REGIONS)


def test_every_generated_country_code_is_stored():
    for table in (places_worldwide.WORLD_CAPITALS, places_worldwide.WORLD_REGIONS):
        for place, iso in table.items():
            assert iso in COUNTRY_NAMES, f"{place!r} -> unknown ISO {iso!r}"


@pytest.mark.parametrize(
    "location, iso",
    [
        ("Chennai", "IN"),  # capital of Tamil Nadu: a capital places on its own
        ("Tamil Nadu", "IN"),  # a first-level region places on its own
        ("Chennai, Tamil Nadu, India", "IN"),
        ("Bengaluru", "IN"),
        ("Salisbury, UK", "GB"),  # the town needs its country in the text
        ("Salisbury, Maryland", "US"),
        ("Salisbury, Zimbabwe", "ZW"),
        ("Canton, China", "CN"),
        ("Canton, Ohio, US", "US"),
        ("Kakuma, Kenya", "KE"),
        ("Tripoli, Libya", "LY"),  # Tripoli is ambiguous on its own, so the country decides
        # Sample cities and regions across continents and aid hubs (plan section 6)
        ("Lagos", "NG"),
        ("Goma", "CD"),
        ("Kabul", "AF"),
        ("Juba", "SS"),
        ("Maiduguri", "NG"),
        ("Port Harcourt", "NG"),
        ("Kinshasa", "CD"),
        ("Lyon", "FR"),
        ("Kathmandu", "NP"),
        ("Montevideo", "UY"),
        ("Canberra", "AU"),
        ("Suva", "FJ"),
    ],
)
def test_worldwide_places_resolve(location, iso):
    assert read_location(location)["country_iso"] == iso


@pytest.mark.parametrize(
    "location, iso",
    [
        # Renamed places (plan section 5a) — both former and current names resolve.
        ("Bombay", "IN"),
        ("Mumbai", "IN"),
        ("Madras", "IN"),
        ("Chennai", "IN"),
        ("Bangalore", "IN"),
        ("Bengaluru", "IN"),
        ("Calcutta", "IN"),
        ("Kolkata", "IN"),
        ("Saigon", "VN"),
        ("Ho Chi Minh City", "VN"),
        ("Rangoon", "MM"),
        ("Yangon", "MM"),
        ("Kiev", "UA"),
        ("Kyiv", "UA"),
        ("Peking", "CN"),
        ("Beijing", "CN"),
        ("Dacca", "BD"),
        ("Dhaka", "BD"),
        ("Jessore", "BD"),
        ("Poona", "IN"),
        ("Pune", "IN"),
        ("Baroda", "IN"),
        ("Trivandrum", "IN"),
        ("Cochin", "IN"),
        ("Benares", "IN"),
        ("Cawnpore", "IN"),
        ("Leopoldville", "CD"),
        ("Constantinople", "TR"),
        ("Stalingrad", "RU"),
        ("Ekaterinoslav", "UA"),
    ],
)
def test_renamed_places_resolve(location, iso):
    assert read_location(location)["country_iso"] == iso


@pytest.mark.parametrize(
    "location, iso",
    [
        # Spelling pairs from the audit (both forms resolve so no spelling is lost).
        ("Berne", "CH"),
        ("Bern", "CH"),
        ("Brussel", "BE"),
        ("Bruxelles", "BE"),
        ("Brussels", "BE"),
        ("Den Haag", "NL"),
        ("The Hague", "NL"),
        ("Koln", "DE"),
        ("Cologne", "DE"),
        ("Munchen", "DE"),
        ("Munich", "DE"),
        ("Praha", "CZ"),
        ("Prague", "CZ"),
    ],
)
def test_spelling_pairs_both_resolve(location, iso):
    assert read_location(location)["country_iso"] == iso


@pytest.mark.parametrize(
    "location",
    [
        # Ambiguous / shared / non-capital towns stay unplaced without context.
        "Salisbury",
        "Canton",
        "Reading",
        "Tripoli",
        "Jerusalem",
        "Windsor",
        "Western",
        "Victoria",
        "Santa Cruz",
        "La Paz",
        "Santiago",
        # Guard against noisy former-name false positives (never placed alone).
        "Erasmus",
        "Ambleside",
        "Babai",
        "Calhoun",
    ],
)
def test_unplaced_without_context(location):
    assert read_location(location)["country_iso"] is None


def test_country_names_win_over_worldwide_regions():
    # "Georgia" is a country and also a US state; the country rules decide.
    assert name_key("Georgia") in places_worldwide.WORLD_AMBIGUOUS
    assert read_location("Georgia")["country_iso"] == "GE"
    assert read_location("Atlanta, Georgia")["country_iso"] == "US"


def test_curated_disagreements_are_ambiguous_now():
    for name in ("reading", "saint louis", "bethlehem", "mandera", "nandi", "shaki"):
        assert name in places.AMBIGUOUS_PLACES
        assert name not in places.UNAMBIGUOUS_CITIES
        assert name not in places.SUBDIVISIONS


def test_lookup_speed_on_long_list():
    samples = [
        "Nairobi, Kenya",
        "Chennai, Tamil Nadu",
        "Salisbury, UK",
        "Bombay",
        "Remote (Global)",
        "Kinshasa, DRC",
        "Atlanta, Georgia",
        "Berne, Switzerland",
        "Unknown Village",
        "Lagos / Abuja",
    ] * 100
    t0 = time.perf_counter()
    for s in samples:
        read_location(s)
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"1,000 lookups took {elapsed:.2f}s"
