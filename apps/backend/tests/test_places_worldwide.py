"""Worldwide capitals and regions (docs/architecture/location-coverage-plan.md, sections 5 and 5a).

A capital or first-level region places a job on its own. A town does not: it needs a country or
region in the text. A name that belongs to more than one country is never placed. Curated names
keep their country.
"""

import time

import pytest

from contracts import countries, places, places_worldwide
from contracts.countries import COUNTRY_NAMES, name_key, read_location


def test_generated_tables_have_no_name_in_two_tables():
    capitals = set(places_worldwide.WORLD_CAPITALS)
    regions = set(places_worldwide.WORLD_REGIONS)
    ambiguous = set(places_worldwide.WORLD_AMBIGUOUS)
    assert not capitals & regions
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
        # Positive lookups that MUST come from WORLD_CAPITALS / WORLD_REGIONS (not curated).
        ("Potsdam", "DE"),
        ("Mainz", "DE"),
        ("Shimla", "IN"),
        ("Dehradun", "IN"),
        ("Regina", "CA"),
        ("Whitehorse", "CA"),
        ("Baton Rouge", "US"),
        ("Montgomery", "US"),
        ("Tallahassee", "US"),
        ("Khyber Pakhtunkhwa", "PK"),
        ("Lower Saxony", "DE"),
        ("Agadir", "MA"),
        ("Salta", "AR"),
        ("Pereira", "CO"),
    ],
)
def test_worldwide_only_capitals_and_regions_resolve(location, iso):
    key = name_key(location)
    assert key not in places.UNAMBIGUOUS_CITIES
    assert key not in places.SUBDIVISIONS
    assert read_location(location)["country_iso"] == iso


@pytest.mark.parametrize(
    "location, iso",
    [
        # Manual territory fixes from plan section 5 (FR, TW, XK, GP, MQ, GF, RE).
        ("Ajaccio", "FR"),
        ("Kaohsiung", "TW"),
        ("Prizren", "XK"),
        ("Basse-Terre", "GP"),
        ("Fort-de-France", "MQ"),
        ("Cayenne", "GF"),
        ("Saint-Denis", "RE"),
    ],
)
def test_manual_territory_fixes_resolve(location, iso):
    assert read_location(location)["country_iso"] == iso


@pytest.mark.parametrize(
    "location, iso",
    [
        # <Worldwide Capital>, <ISO-2> pairs where ISO-2 collides with a US state code.
        ("Potsdam, DE", "DE"),
        ("Mainz, DE", "DE"),
        ("Kiel, DE", "DE"),
        ("Shimla, IN", "IN"),
        ("Ranchi, IN", "IN"),
        ("Regina, CA", "CA"),
        ("Yellowknife, CA", "CA"),
        ("Agadir, MA", "MA"),
        ("Salta, AR", "AR"),
        ("Pereira, CO", "CO"),
        # US state capitals in WORLD_CAPITALS paired with colliding US state codes.
        ("Pierre, SD", "US"),
        ("Frankfort, KY", "US"),
        ("Jefferson City, MO", "US"),
    ],
)
def test_worldwide_capitals_with_colliding_two_letter_codes(location, iso):
    assert read_location(location)["country_iso"] == iso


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
        # Context preservation when timezone/directional words appear alongside a real place.
        ("US Remote (EST)", "US"),
        ("Seattle, wa", "US"),
        ("Far North, Queensland", "AU"),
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
        # Guard against short codes, timezones, and generic directional/geographic words.
        "Remote (EST)",
        "Remote - EST",
        "WA",
        "South East Asia",
        "North East Africa",
        "South West England",
        "Far North Queensland",
        "Upper East Side",
        "Upper West Side",
        "City",
        "Gulf",
        "Coast",
        "Delta",
        "Edo",
        "Imo",
        "Federal",
        "Valley",
        "Mountain",
        # Dotted initialisms (e.g. Pakistan F.C.T / F.A.T.A) must never place on their own.
        "F.C.T",
        "F.c.t.",
        "F.A.T.A",
    ],
)
def test_unplaced_without_context(location):
    assert read_location(location)["country_iso"] is None


def test_dotted_initialism_does_not_collide_with_abuja_fct_nigeria():
    # Live regression caught after PR #236: "f.c.t" in WORLD_REGIONS (PK) made
    # "Abuja (F.c.t.), Federal Capital Territory, Nigeria" look multi-country ['NG', 'PK'].
    assert "f.c.t" not in places_worldwide.WORLD_REGIONS
    assert "f.a.t.a" not in places_worldwide.WORLD_REGIONS
    assert "f.c.t" in places_worldwide.WORLD_AMBIGUOUS
    assert "f.a.t.a" in places_worldwide.WORLD_AMBIGUOUS
    res = read_location("Abuja (F.c.t.), Federal Capital Territory, Nigeria")
    assert res["country"] == "Nigeria"
    assert res["country_iso"] == "NG"
    assert res["is_remote"] is False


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


def test_country_scoped_city_and_region_tables_invariants():
    cities_by_country = places_worldwide.WORLD_CITIES_BY_COUNTRY
    regions_only = places_worldwide.WORLD_REGIONS_ONLY_BY_COUNTRY

    assert len(cities_by_country) >= 200
    assert len(regions_only) >= 200
    for iso, mapping in cities_by_country.items():
        assert iso in COUNTRY_NAMES, f"unknown ISO in WORLD_CITIES_BY_COUNTRY: {iso!r}"
        assert mapping
        for key, display in mapping.items():
            assert key == name_key(key) and display.strip()
            assert countries.iso_from_name(display) is None, (iso, key, display)
            assert not countries._ADMIN_UNIT_RE.search(key), (iso, key, display)
            assert not countries._ADMIN_UNIT_RE.search(display), (iso, key, display)
        # Per-country city and region-only tables are strictly disjoint.
        assert not (set(mapping) & regions_only.get(iso, frozenset())), iso

    for iso in regions_only:
        assert iso in COUNTRY_NAMES, f"unknown ISO in WORLD_REGIONS_ONLY_BY_COUNTRY: {iso!r}"

    for (iso, key), display in places.CITY_CANONICAL_DISPLAY.items():
        assert iso in COUNTRY_NAMES, f"unknown ISO in CITY_CANONICAL_DISPLAY: {iso!r}"
        assert key == name_key(key) and display.strip()
        assert places.verified_city(name_key(display), iso) == display, (iso, key, display)

    # Natural Earth display-name sanitation (never a country name or admin-unit suffix).
    assert read_location("Hail, Saudi Arabia")["city"] == "Hail"
    assert read_location("Sunshine Coast, Australia")["city"] == "Sunshine Coast"
    assert read_location("Wamba, Democratic Republic of Congo")["city"] == "Wamba"

    # Tiny same-country-state towns must be region-only, never verified cities.
    for iso, region_key in (
        ("US", "virginia"),
        ("US", "montana"),
        ("BR", "amapa"),
        ("NG", "jigawa"),
        ("NG", "adamawa"),
        ("NG", "ogun"),
        ("NG", "kwara"),
    ):
        assert places.verified_city(region_key, iso) is None
        assert places.is_region_only(region_key, iso) is True

    # Non-city metro aliases never resolve as a verified city.
    for alias in places.NON_CITY_ALIASES:
        assert places.verified_city(alias, "US") is None
        assert places.is_region_only(alias, "US") is True
