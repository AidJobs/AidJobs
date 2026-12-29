"""The offline country lookup (ledger W-27, W-37): the frontend's table, with no network call."""
import re
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from contracts import countries
from contracts.countries import (
    countries_named,
    country_name,
    iso_from_name,
    name_key,
    read_location,
)
from contracts.models import CrawlRun
from contracts.upsert import upsert

FRONTEND_TABLE = Path(__file__).resolve().parents[2] / "frontend" / "lib" / "site" / "countries.ts"
_ENTRY = re.compile(
    r"""^\s*(?:'(?P<q1>[^']*)'|"(?P<q2>[^"]*)"|(?P<bare>[A-Za-z]+)):\s*"""
    r"""(?:'(?P<v1>[^']*)'|"(?P<v2>[^"]*)"),\s*$"""
)


def _frontend_block(name: str) -> dict:
    source = FRONTEND_TABLE.read_text(encoding="utf-8")
    start = source.index(f"const {name}: Record<string, string> = {{")
    end = source.index("};", start)
    entries = {}
    for line in source[start:end].splitlines()[1:]:
        found = _ENTRY.match(line)
        assert found, f"{name}: a line the test cannot read: {line!r}"
        key = next(found.group(g) for g in ("q1", "q2", "bare") if found.group(g) is not None)
        entries[key] = next(found.group(g) for g in ("v1", "v2") if found.group(g) is not None)
    return entries


@pytest.mark.parametrize("name", ["COUNTRY_NAMES", "DISPLAY", "ALIASES"])
def test_the_table_is_the_public_sites(name):
    assert getattr(countries, name) == _frontend_block(name)


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("  The Gambia. ", "gambia"),
        ("Côte d’Ivoire", "cote d'ivoire"),
        ("Bosnia & Herzegovina", "bosnia and herzegovina"),
        ("São Tomé  &  Príncipe", "sao tome and principe"),
        ("Lao People’s Democratic Republic", "lao people's democratic republic"),
    ],
)
def test_name_key_matches_the_frontend(text, key):
    assert name_key(text) == key


# Location texts stored in production on 8 November 2026 (Verified, read-only). Nominatim had
# stored Zambia for the DR Congo spelling, and nothing for SoP, Renk, Afghanistan or Fiji.
@pytest.mark.parametrize(
    ("location", "iso", "name", "city"),
    [
        ("Italy", "IT", "Italy", None),
        ("Kenya", "KE", "Kenya", None),
        ("Democratic Republic of Congo", "CD", "DR Congo", None),
        ("State of Palestine (SoP)", "PS", "State of Palestine", None),
        ("Lao People’s Democratic Republic", "LA", "Laos", None),
        ("Cote d'Ivoire", "CI", "Côte d’Ivoire", None),
        ("Bosnia & Herzegovina", "BA", "Bosnia and Herzegovina", None),
        ("Türkiye", "TR", "Türkiye", None),
        ("Viet Nam", "VN", "Vietnam", None),
        ("United Republic of Tanzania", "TZ", "Tanzania", None),
        ("Republic of Moldova", "MD", "Moldova", None),
        ("Syrian Arab Republic", "SY", "Syria", None),
        ("Trinidad and Tobago", "TT", "Trinidad and Tobago", None),
        ("Myanmar", "MM", "Myanmar", None),
        ("London, London, United Kingdom", "GB", "United Kingdom", "London"),
        ("Batley, Batley, England", "GB", "United Kingdom", None),
        ("Renk County, Uppernile State, South Sudan", "SS", "South Sudan", None),
        ("Afghanistan, various sites", "AF", "Afghanistan", None),
        ("Fiji/Pacific Island Countries", "FJ", "Fiji", None),
    ],
)
def test_one_country_named(location, iso, name, city):
    assert read_location(location) == {
        "country": name, "country_iso": iso, "city": city, "is_remote": False,
    }


@pytest.mark.parametrize(
    ("location", "named"),
    [
        ("Somalia / Nairobi, Kenya", ["SO", "KE"]),
        ("Belize, Guyana", ["BZ", "GY"]),
        ("Barbados, Trinidad and Tobago", ["BB", "TT"]),
        ("DRC/ Afghanistan/ Ethiopia/ South Sudan/Jerusalem", ["CD", "AF", "ET", "SS"]),
        ("Belgium, Denmark, Italy, Switzerland, United Kingdom, Finland",
         ["BE", "DK", "IT", "CH", "GB", "FI"]),
    ],
)
def test_several_countries_store_none(location, named):
    assert countries_named(location) == named
    reading = read_location(location)
    assert reading["country"] is None and reading["country_iso"] is None


@pytest.mark.parametrize(
    ("location", "named"),
    [
        ("Congo, Democratic Republic of the", ["CD"]),
        ("Kinshasa, Congo, The Democratic Republic of the", ["CD"]),
        ("Congo, Republic of the", ["CG"]),
        ("Congo, Dem. Rep.", ["CD"]),
        ("Congo, Dem. Rep. of the", ["CD"]),
        ("Congo, Former Zaire", []),
        ("Brazzaville, Congo", ["CG"]),
        ("Iran, Islamic Rep.", ["IR"]),
        ("Korea, Rep.", ["KR"]),
        ("Egypt, Arab Rep.", ["EG"]),
        ("Korea, Republic of", ["KR"]),
        ("Korea, Democratic People's Republic of", ["KP"]),
        ("Iran, Islamic Republic of", ["IR"]),
        ("Tanzania, United Republic of", ["TZ"]),
        ("Moldova, Republic of", ["MD"]),
        ("Bolivia, Plurinational State of", ["BO"]),
        ("Venezuela, Bolivarian Republic of", ["VE"]),
        ("Micronesia, Federated States of", ["FM"]),
        ("London, United Kingdom", ["GB"]),
        ("Belgium, United Kingdom", ["BE", "GB"]),
        ("Kenya, United States", ["KE", "US"]),
        ("Gaza, State of Palestine", ["PS"]),
    ],
)
def test_inverted_official_names_are_read_whole(location, named):
    assert countries_named(location) == named


# Found by the re-review: a qualifier that does not complete a known name must not hide the
# country before it.
@pytest.mark.parametrize(
    ("location", "named"),
    [
        ("Kenya, United Nations Office at Nairobi", ["KE"]),
        ("Geneva, Switzerland / United Nations", ["CH"]),
        ("Nigeria, Federal Capital Territory", ["NG"]),
        ("United States, State of New York", ["US"]),
        ("Sudan, State of Khartoum", ["SD"]),
        ("Kenya, Republic of", ["KE"]),
        ("Germany, Federal Republic of", ["DE"]),
        ("Saudi Arabia, Kingdom of", ["SA"]),
        ("Sudan, Republic of the Sudan", ["SD"]),
        ("Ethiopia, Federal Democratic Republic of Ethiopia", ["ET"]),
        ("Somalia / Kenya, United Nations Office at Nairobi", ["SO", "KE"]),
        ("Uganda, Kenya, Republic of", ["UG", "KE"]),
        ("Isle of Man", ["IM"]),
    ],
)
def test_a_qualifier_does_not_hide_the_country_before_it(location, named):
    assert countries_named(location) == named


@pytest.mark.parametrize(
    "location",
    [
        "Global Deployment",
        "Global Field Deployment.",
        "JERUSALEM (JER)",
        "Near & Middle East Region, various contexts",
        "within the Caribbean Multi-Country Office (excluding Kingston, Jamaica)",
    ],
)
def test_no_country_named(location):
    assert read_location(location) == {
        "country": None, "country_iso": None, "city": None, "is_remote": False,
    }


@pytest.mark.parametrize("location", [None, "", "   ", 7])
def test_no_location_reads_nothing(location):
    assert read_location(location) is None


@pytest.mark.parametrize(
    ("location", "remote", "iso"),
    [
        ("Remote", True, None),
        ("Remote / home based", True, None),
        ("Home-based, Kenya", True, "KE"),
        ("Work from home", True, None),
        ("Online", True, None),
        ("Nairobi, Kenya", False, "KE"),
        ("Remotely located, Kenya", False, "KE"),
    ],
)
def test_remote_words_are_whole_words(location, remote, iso):
    reading = read_location(location)
    assert reading["is_remote"] is remote
    assert reading["country_iso"] == iso


def test_names_and_codes():
    assert country_name("cd") == "DR Congo"
    assert country_name("AG") == "Antigua and Barbuda"
    assert country_name("ZZ") is None
    assert country_name(None) is None
    assert iso_from_name("Ivory Coast") == "CI"
    assert iso_from_name("Atlantis") is None


# The crawler's step and the one writer.

def test_place_job_fills_the_fields_from_the_location():
    from crawler_v2.simple_crawler import place_job

    job = {"location_raw": "Democratic Republic of Congo"}
    place_job(job)
    assert job == {
        "location_raw": "Democratic Republic of Congo",
        "country": "DR Congo", "country_iso": "CD", "city": None,
        "us_state": None, "us_state_basis": None,
    }
    assert "is_remote" not in job


def test_place_job_leaves_a_job_without_a_location_alone():
    from crawler_v2.simple_crawler import place_job

    job = {"title": "Officer", "location_raw": "  "}
    place_job(job)
    assert job == {"title": "Officer", "location_raw": "  "}


def test_place_job_keeps_a_country_its_reader_supplied():
    from crawler_v2.simple_crawler import place_job

    job = {"location_raw": "Nairobi, Kenya", "country": "Kenya", "country_iso": "KE",
           "city": "Nairobi"}
    place_job(job)
    assert (job["country"], job["country_iso"], job["city"]) == ("Kenya", "KE", "Nairobi")
    assert "is_remote" not in job


def test_place_job_reads_a_normalised_location_without_setting_remote():
    """Package R: modality is owned by apply_remote_modality at persist, not place_job."""
    from crawler_v2.simple_crawler import place_job

    job = {"location_normalized": {"label": "Kenya", "type": "remote"}}
    place_job(job)
    assert job["country_iso"] == "KE"
    assert "is_remote" not in job


def test_place_job_prefers_the_location_text_and_skips_a_blank_one():
    from crawler_v2.simple_crawler import place_job

    job = {"location_raw": "Kenya", "location_normalized": {"label": "Uganda"}}
    place_job(job)
    assert job["country_iso"] == "KE"
    job = {"location_raw": "  ", "location_normalized": {"label": "Uganda"}}
    place_job(job)
    assert job["country_iso"] == "UG"


def test_place_job_leaves_a_preexisting_remote_flag_alone():
    from crawler_v2.simple_crawler import place_job

    job = {"location_raw": "Kenya", "is_remote": "no"}
    place_job(job)
    assert job["is_remote"] == "no"

def test_place_job_resolves_duty_station_forms_and_leaves_ambiguous_alone():
    """Central normalisation: office prefixes, hyphen/city forms, ISO-3 Other cities."""
    from contracts.countries import classify_location_scope
    from crawler_v2.simple_crawler import place_job

    placed = {
        "HQ Amman": ("JO", "Amman"),
        "FO Syria": ("SY", None),
        "FO West Bank": ("PS", None),
        "FO Jordan": ("JO", None),
        "PHNOM-PENH": ("KH", "Phnom Penh"),
        "INCHEON CITY": ("KR", "Incheon"),
        "LEB - Other cities": ("LB", None),
        "ARG - Other cities": ("AR", None),
        "PAR - Other cities": ("PY", None),
        "Gebze": ("TR", "Gebze"),
        "Huzhou (Deqing)": ("CN", "Huzhou"),
        "NAHARIYA": ("IL", "Nahariya"),
        "APARTADO": ("CO", "Apartado"),
        "BARRANCABERMEJA": ("CO", "Barrancabermeja"),
    }
    for location, (iso, city) in placed.items():
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert (job.get("country_iso"), job.get("city")) == (iso, city), location
        assert classify_location_scope(location, country_iso=job.get("country_iso")) == "country"

    for location in ("SANTIAGO", "VALENCIA", "ABYEI", "Jerusalem"):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") is None, location
        assert classify_location_scope(location, country_iso=None) == "other_places"

    for location in ("OTHER", "City, Country"):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") is None, location
        assert classify_location_scope(location, country_iso=None) == "unlisted"


def test_place_job_resolves_ats_code_forms_and_keeps_ambiguous_unplaced():
    """US-ST-City, unambiguous ISO2-City, bare non-colliding ISO2, office suffix, Redwood City."""
    from contracts.countries import classify_location_scope, normalise_location_text
    from crawler_v2.simple_crawler import place_job

    placed = {
        "US-VA-Harrisonburg": ("US", "Harrisonburg"),
        "US-NJ-Jersey City": ("US", "Jersey City"),
        "US-NY-New York": ("US", "New York City"),
        "US-TX-Houston": ("US", "Houston"),
        "ET-Gode": ("ET", "Gode"),
        "GQ-Bata": ("GQ", "Bata"),
        "GW-Bissau": ("GW", "Bissau"),
        "ET": ("ET", None),
        "SA": ("SA", None),
        "Jeddah HQ, SA": ("SA", "Jeddah"),
        "Redwood City, CA (Hybrid)": ("US", "Redwood City"),
    }
    for location, (iso, city) in placed.items():
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert (job.get("country_iso"), job.get("city")) == (iso, city), location
        assert classify_location_scope(location, country_iso=job.get("country_iso")) == "country"

    assert normalise_location_text("US-VA-Harrisonburg") == "Harrisonburg, VA, United States"
    assert normalise_location_text("ET-Gode") == "Gode, Ethiopia"
    assert normalise_location_text("Jeddah HQ, SA") == "Jeddah, SA"
    # Hyphenated city names must not be mistaken for ISO2-City.
    assert normalise_location_text("PHNOM-PENH") == "PHNOM-PENH"

    for location in ("AL", "CA", "GA", "FO", "NA"):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") is None, location

    # Must not invent countries from Saint/Arabic hyphen forms, colliding US-ST cities,
    # office-only labels, or FO-as-Faroe. Known hyphenated cities keep their prior country.
    restored = {
        "ST-LOUIS": "US",
        "AD-DAMAZIN": "SD",
        "AS-SULAYMANIYAH": "IQ",
        "AT-TA'MIM": "IQ",
    }
    for location, iso in restored.items():
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") == iso, location

    for location in ("US-DE-Berlin", "US-CA-Toronto", "US-IL-Tel Aviv"):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") == "US", location

    for location in (
        "SANTIAGO",
        "VALENCIA",
        "ABYEI",
        "KINGSTON",
        "Jerusalem",
        "East Jerusalem",
        "La Paz",
        "2 Locations",
        "4 Locations",
        "Clinton Presidential Center",
        "Arlington Office",
        "Georgia Office",
        "Nairobi Office",
        "ST-GEORGES",
        "FO",
    ):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") is None, location
        assert classify_location_scope(location, country_iso=None) in {
            "other_places",
            "unlisted",
        }, location

    # Hyphenated FO strips like the spaced form (not Faroe Islands).
    for location, iso, city in (
        ("FO-Syria", "SY", None),
        ("FO-Amman", "JO", "Amman"),
    ):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert (job.get("country_iso"), job.get("city")) == (iso, city), location

    # Title-case Saint/Arabic prefixes must not become São Tomé / Andorra / Austria.
    for location in ("AT-Ta'mim", "AD-Damir", "AT-Bashi", "ST-Augustin"):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") not in {"AT", "AD", "ST"}, location

    # Comma/paren-joined code forms must not collapse to a single country.
    for location in (
        "US-NY-Rochester, ET-Gode",
        "ET-Gode, Nairobi",
        "Nairobi, ET-Gode",
        "ET-Gode (Nairobi)",
        "US-NY-Rochester (ET-Gode)",
    ):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") is None, location

    # City belonging to another country must not take the leading ISO2.
    for location in ("ES-Salt", "ER-Riyadh", "ET-Nairobi"):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") not in {"ES", "ER", "ET"}, location

    # Trailing bare ISO2 must not override a city's country (feed noise like ", GB").
    for location, iso in (("Pristina, GB", "XK"), ("Tashkent, GB", "UZ")):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") == iso, location

    # Region + matching country code stays the prior single country (not multi-clear).
    for location, iso in (
        ("Bucharest, European Union, RO", "EU"),
        ("Madrid, European Union, ES", "EU"),
    ):
        job = {"location_raw": location, "title": "Officer"}
        place_job(job)
        assert job.get("country_iso") == iso, location

    # Hyphenated ambiguous spellings must not fall through to another country.
    alone = {"location_raw": "Saint-Georges", "title": "Officer"}
    place_job(alone)
    assert alone.get("country_iso") is None
    quebec = {"location_raw": "Saint-Georges, Quebec", "title": "Officer"}
    place_job(quebec)
    assert quebec.get("country_iso") == "CA"

    hq_leb = {"location_raw": "HQ LEB - Other cities", "title": "Officer"}
    place_job(hq_leb)
    assert hq_leb.get("country_iso") == "LB"

    european = (
        "Any European country, subject to One Acre Fund's ability "
        "to employ in the proposed location"
    )
    assert classify_location_scope(european, country_iso=None) == "global_roster"
    flexible = "Flexible, Countries of Operations"
    assert classify_location_scope(flexible, country_iso=None) == "global_roster"


class _Run:
    token = "run-1"

    def __init__(self):
        self.saved = []

    async def save(self, save_jobs, jobs, source_id, org_name, **_kwargs):
        self.saved.extend(dict(job) for job in jobs)
        return {"inserted": len(jobs), "updated": 0, "skipped": 0, "failed": 0}


def test_the_crawl_reads_countries_before_saving(monkeypatch):
    import asyncio

    from contracts.outbound import FetchResult, crawl_budget
    from crawler_v2 import simple_crawler

    async def fetch_url(url, **_kwargs):
        return FetchResult(200, {}, b"<html><body>listing</body></html>", url)

    monkeypatch.setattr(simple_crawler, "fetch_url", fetch_url)
    crawler = simple_crawler.SimpleCrawler("postgresql://unused")
    crawler.extraction_logger = None
    crawler.html_storage = None
    crawler.quality_scorer = None
    crawler._saved_jobs_for_pages = lambda source_id, run_token: ({}, 0, None)
    rows = [
        {"title": "Officer", "apply_url": "https://jobs.example/job/1/officer",
         "location_raw": "Democratic Republic of Congo"},
        {"title": "Adviser", "apply_url": "https://jobs.example/job/2/adviser",
         "location_raw": "Belize, Guyana"},
    ]

    async def listing(html, url):
        return [dict(row) for row in rows], None

    async def detail(job, base_url):
        return job

    monkeypatch.setattr(crawler, "_listing_jobs", listing)
    monkeypatch.setattr(crawler, "enrich_job_from_detail_page", detail)
    run = _Run()
    source = {"id": "src-1", "org_name": "Example", "careers_url": "https://jobs.example/",
              "source_type": "html"}

    async def crawl():
        with crawl_budget():
            return await crawler.crawl_source(source, run)

    asyncio.run(crawl())
    saved = {job["title"]: job for job in run.saved}
    assert (saved["Officer"]["country_iso"], saved["Officer"]["country"]) == ("CD", "DR Congo")
    assert saved["Adviser"]["country_iso"] is None and saved["Adviser"]["country"] is None
    for job in run.saved:
        assert job["city"] is None
        assert job.get("is_remote") is not True
        assert "latitude" not in job


def test_the_crawler_sends_no_coordinates_and_clears_a_guessed_city(monkeypatch):
    from crawler_v2 import simple_crawler

    sent = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, *args, **kwargs):
            pass

    class Connection:
        def cursor(self):
            return Cursor()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    def persist(cursor, candidate, **kwargs):
        sent.append(dict(candidate))
        return "updated"

    crawler = simple_crawler.SimpleCrawler("postgresql://example")
    crawler._get_db_conn = Connection
    crawler.extraction_logger = None
    monkeypatch.setattr(simple_crawler, "confirm_running", lambda *args, **kwargs: None)
    monkeypatch.setattr(simple_crawler, "commit_and_schedule", lambda *args, **kwargs: None)
    monkeypatch.setattr(simple_crawler, "persist_candidate", persist)
    jobs = [
        {"title": "Officer", "apply_url": "https://example.org/jobs/1",
         "location_raw": "Italy", "admitted": True},
        {"title": "Adviser", "apply_url": "https://example.org/jobs/2",
         "location_raw": "Belize, Guyana", "admitted": True},
    ]
    for job in jobs:
        simple_crawler.place_job(job)
    crawler.save_jobs(jobs, "src-1", "Example", run_token="run-1")
    assert len(sent) == 2
    one, several = sent
    assert (one["country"], one["country_iso"]) == ("Italy", "IT")
    assert one.get("is_remote") is not True
    assert "city" in one and one["city"] is None
    for name in ("country", "country_iso", "city"):
        assert name in several and several[name] is None
    for candidate in sent:
        for name in ("latitude", "longitude", "geocoding_source", "geocoded_at"):
            assert name not in candidate


def test_a_country_read_offline_scores_as_the_old_coordinates_did():
    from core.data_quality import DataQualityScorer
    from crawler_v2.simple_crawler import place_job

    base = {"title": "Programme Officer", "apply_url": "https://example.org/jobs/1",
            "org_name": "Example", "location_raw": "Kenya"}
    geocoded = dict(base, latitude=-1.29, longitude=36.82, country="Kenya", country_iso="KE")
    offline = dict(base)
    place_job(offline)
    scorer = DataQualityScorer()
    assert scorer.score_job(offline) == scorer.score_job(geocoded)
    several = dict(base, location_raw="Belize, Guyana")
    place_job(several)
    assert scorer.score_job(several)["factors"]["geocoding"] == 0.0


def _stored(**fields):
    row = {
        "id": "job-1", "canonical_hash": None, "title": "Officer",
        "apply_url": "https://example.org/jobs/1", "location_raw": "Italy",
        "country": "Italia", "country_iso": "IT", "city": None, "is_remote": False,
        "deadline": None, "description_snippet": None, "status": "active",
        "deleted_at": None, "deleted_by": None, "deletion_reason": None,
    }
    row.update(fields)
    return row


def _upsert(stored, candidate):
    from contracts.identity import both_keys

    stored["canonical_hash"] = both_keys(stored["title"], stored["apply_url"], None)[0]
    crawl = CrawlRun(source_id="src-1")
    observed = datetime(2026, 11, 9, tzinfo=timezone.utc)
    return upsert([stored], candidate, crawl, observed_at=observed, heuristics=False)


def test_a_stored_local_name_becomes_the_sites_name_on_the_next_crawl():
    from crawler_v2.simple_crawler import place_job

    stored = _stored()
    candidate = {"title": "Officer", "apply_url": "https://example.org/jobs/1",
                 "location_raw": "Italy"}
    place_job(candidate)
    assert _upsert(stored, candidate) == "updated"
    assert (stored["country"], stored["country_iso"]) == ("Italy", "IT")


def test_a_row_without_a_location_keeps_what_is_stored():
    from crawler_v2.simple_crawler import place_job

    stored = _stored(location_raw=None, country="Kenya", country_iso="KE", city="Nairobi")
    candidate = {"title": "Officer", "apply_url": "https://example.org/jobs/1"}
    place_job(candidate)
    assert _upsert(stored, candidate) == "unchanged"
    assert (stored["country"], stored["country_iso"], stored["city"]) == ("Kenya", "KE", "Nairobi")


# Offline gazetteer integrity, place lookup, fallback, scope classification, and backfill script.

def test_places_gazetteer_invariants():
    from contracts.countries import COUNTRY_NAMES
    from contracts.places import (
        AMBIGUOUS_PLACES,
        SUBDIVISIONS,
        UNAMBIGUOUS_CITIES,
        US_STATE_CODES_COLLIDING,
        US_STATE_CODES_UNIQUE,
    )

    assert US_STATE_CODES_UNIQUE.isdisjoint(COUNTRY_NAMES)
    assert US_STATE_CODES_UNIQUE.isdisjoint(US_STATE_CODES_COLLIDING)
    assert AMBIGUOUS_PLACES.isdisjoint(UNAMBIGUOUS_CITIES)
    for table in (SUBDIVISIONS, UNAMBIGUOUS_CITIES):
        for place, code in table.items():
            assert code in COUNTRY_NAMES, f"{place!r} maps to unknown ISO {code!r}"
            assert place == name_key(place), f"{place!r} is not normalised with name_key"


@pytest.mark.parametrize(
    ("location", "iso", "remote"),
    [
        ("United States (Remote)", "US", True),
        ("United States (Remote / Hybrid)", "US", True),
        ("Kenya (Remote / Hybrid)", "KE", True),
        ("Belgium (Policy Consulting)", "BE", False),
        ("Remote (United Kingdom)", "GB", True),
        ("US Remote", "US", True),
        ("CDP Worldwide-Japan", "JP", False),
        ("CDP Global - London", "GB", False),
        ("DRC GOMA", "CD", False),
        ("DRC Kongo Central Bandundu Lukula", "CD", False),
        ("LUKULA AU KONGO CENTRAL", "CD", False),
        ("AYAMA , BOUAKE, VRIDI", "CI", False),
        ("Frankfurt; Berlin", "DE", False),
        ("Brighton; London", "GB", False),
        ("Paris", "FR", False),
        ("Juba", "SS", False),
        ("Addis Ababa", "ET", False),
        ("Maputo", "MZ", False),
        ("Little Rock, Arkansas", "US", False),
        ("New York, New York", "US", False),
        ("London, Ontario, Canada", "CA", False),
        ("Austin, TX", "US", False),
        ("Athens, GA", "US", False),
        ("Carol Stream, IL", "US", False),
        ("Chicago, IL", "US", False),
        ("Chicagoland, IL", "US", False),
        ("Durham, NC", "US", False),
        ("Winston-Salem, NC", "US", False),
        ("Garden Grove, CA", "US", False),
        ("Sacramento, CA", "US", False),
        ("Towson, MD", "US", False),
        ("Greenville, SC", "US", False),
        ("Kent, WA", "US", False),
        ("Richland, WA", "US", False),
        ("Rochester, NY", "US", False),
        ("Spokane, WA", "US", False),
        ("Fort Worth, TX", "US", False),
        ("Paris, TX", "US", False),
        ("London, OH", "US", False),
        ("Berlin, DE", "DE", False),
        ("Berlin, DE 10115", "DE", False),
        ("Jakarta, ID 10110", "ID", False),
        ("Casablanca, MA 20000", "MA", False),
        ("Tel Aviv, IL", "IL", False),
        ("Ottawa, CA", "CA", False),
        ("Chisinau, MD", "MD", False),
        ("Atlanta, Georgia", "US", False),
        ("Atlanta, Georgia, United States", "US", False),
        ("Georgia (USA)", "US", False),
        ("Tbilisi, Georgia", "GE", False),
        ("Georgia", "GE", False),
        ("Guinea-Bissau", "GW", False),
        ("Timor-Leste", "TL", False),
        ("Oyo", "NG", False),
    ],
)
def test_places_and_parser_improvements(location, iso, remote):
    reading = read_location(location)
    assert reading["country_iso"] == iso
    assert reading["is_remote"] is remote


@pytest.mark.parametrize(
    ("location", "expected_iso", "expected_city"),
    [
        # Production and real-world Tier 2 verified cities
        ("Abuja (F.c.t.), Federal Capital Territory, Nigeria", "NG", "Abuja"),
        ("Thies, Thiès Region, Senegal", "SN", "Thiès"),
        ("Boma, Kongo Central, Congo, The Democratic Republic of the", "CD", "Boma"),
        ("Buea, Southwest Region, Cameroon", "CM", "Buea"),
        ("New Delhi, Delhi, India", "IN", "New Delhi"),
        ("Jordan, Amman", "JO", "Amman"),
        ("Morocco, Marrakech", "MA", "Marrakesh"),
        ("United Republic of Tanzania, Dodoma", "TZ", "Dodoma"),
        ("United States, New York", "US", "New York City"),
        ("Chicago, IL", "US", "Chicago"),
        ("Carol Stream, IL", "US", "Carol Stream"),
        ("Towson, MD", "US", "Towson"),
        ("Winston-Salem, NC", "US", "Winston-Salem"),
        ("Durham, NC", "US", "Durham"),
        ("Atlanta, Georgia", "US", "Atlanta"),
        ("Tbilisi, Georgia", "GE", "Tbilisi"),
        ("London, Ontario, Canada", "CA", "London"),
        ("Berlin, DE", "DE", "Berlin"),
        ("Tel Aviv, IL", "IL", "Tel Aviv"),
        ("Nairobi - Kenya", "KE", "Nairobi"),
        ("Kenya - Nairobi", "KE", "Nairobi"),
        ("London (Hybrid)", "GB", "London"),
        # Canonical English display names for aliases and former names
        ("Genève, Switzerland", "CH", "Geneva"),
        ("Berne, Switzerland", "CH", "Bern"),
        ("Bruxelles, Belgium", "BE", "Brussels"),
        ("Den Haag, Netherlands", "NL", "The Hague"),
        ("Kiev, Ukraine", "UA", "Kyiv"),
        ("Bangalore, India", "IN", "Bengaluru"),
        ("Bombay, India", "IN", "Mumbai"),
        ("Saigon, Vietnam", "VN", "Ho Chi Minh City"),
        ("Rangoon, Myanmar", "MM", "Yangon"),
        ("Cox's Bazar, Bangladesh", "BD", "Cox's Bazar"),
        ("Sanaa, Yemen", "YE", "Sana'a"),
        ("McLean, VA", "US", "McLean"),
        ("NYC, NY", "US", "New York City"),
        ("CDMX, Mexico", "MX", "Mexico City"),
        ("Washington, DC", "US", "Washington"),
        ("St Louis, MO", "US", "St. Louis"),
        ("St. Louis, MO", "US", "St. Louis"),
        ("St Paul, MN", "US", "St. Paul"),
        ("St. Paul, MN", "US", "St. Paul"),
        ("Nairobi - Hybrid", "KE", "Nairobi"),
        # Guardrails: must NEVER guess a city
        ("London, Manchester, United Kingdom", "GB", None),
        ("Paris, Lyon, France", "FR", None),
        ("Paris, Lyon", "FR", None),
        ("Nairobi, Eldoret, Kenya", "KE", None),
        ("Berlin, Munich, Germany", "DE", None),
        ("Chicago, Boston, USA", "US", None),
        ("London (Manchester), United Kingdom", "GB", None),
        ("Nairobi - Remote", "KE", None),
        ("Jigawa, Jigawa, Nigeria", "NG", None),
        ("Adamawa, Adamawa, Nigeria", "NG", None),
        ("Ogun, Kwara, Nigeria", "NG", None),
        ("Afijio, Oyo, Nigeria", "NG", None),
        ("Ibadan North, Oyo, Nigeria", "NG", None),
        ("Chongwe District, Lusaka City, Lusaka Province, Zambia", "ZM", None),
        ("Zimbabwe, Masvingo Province, Zimbabwe", "ZW", None),
        ("Chicagoland, IL", "US", None),
        ("Bay Area, CA", "US", None),
        ("Virginia, USA", "US", None),
        ("Montana, USA", "US", None),
        ("Amapá, Brazil", "BR", None),
        ("Thiès Region, Senegal", "SN", None),
        ("Nairobi County, Kenya", "KE", None),
        ("Bambey, Diourbel Region, Senegal", "SN", None),
        ("Frick, Aargau, Switzerland", "CH", None),
        ("Leamington Spa, Warwickshire, United Kingdom", "GB", None),
        ("Nairobi - Mombasa", "KE", None),
        ("Frankfurt; Berlin", "DE", None),
        ("Nairobi / Mombasa, Kenya", "KE", None),
        ("Remote, United States", "US", None),
        ("Remote - Nairobi", "KE", None),
        ("Paris (or Lyon), France", "FR", None),
        ("Singapore", "SG", None),
        ("Georgia", "GE", None),
    ],
)
def test_read_city_tier2_verified_and_guards(location, expected_iso, expected_city):
    reading = read_location(location)
    assert reading is not None
    assert reading["country_iso"] == expected_iso
    assert reading["city"] == expected_city


def test_read_city_rejects_multi_location_list():
    from contracts.countries import read_city

    assert read_city("Nairobi, Kenya", "KE", ["Nairobi, Kenya"]) == "Nairobi"
    assert read_city("Nairobi, Kenya", "KE", ["Nairobi, Kenya", "Mombasa, Kenya"]) is None


@pytest.mark.parametrize(
    ("locality", "iso", "expected"),
    [
        # Valid small towns & verified canonicalizations (Tier 1)
        ("Leamington Spa", "GB", "Leamington Spa"),
        ("Bambey", "SN", "Bambey"),
        ("Frick", "CH", "Frick"),
        ("Afijio", "NG", "Afijio"),
        ("Ibadan North", "NG", "Ibadan North"),
        ("Abuja (F.c.t.)", "NG", "Abuja"),
        ("Geneva (GVA)", "CH", "Geneva"),
        ("Genève", "CH", "Geneva"),
        ("Leamington Spa (Hybrid)", "GB", "Leamington Spa"),
        ("London Hybrid", "GB", "London"),
        ("Lagos", "NG", "Lagos"),
        ("London", "CA", "London"),
        ("Sydney", "CA", "Sydney"),
        ("Cartagena", "ES", "Cartagena"),
        ("Mwanza", "MW", "Mwanza"),
        ("Vancouver", "US", "Vancouver"),
        ("Athens", "US", "Athens"),
        ("Dublin", "US", "Dublin"),
        # Rejected non-cities, regions, countries, placeholders, contacts, multi-place
        ("London (Multiple locations)", "GB", None),
        ("London (Various sites)", "GB", None),
        ("London (TBD)", "GB", None),
        ("London (Worldwide)", "GB", None),
        ("London (Manchester)", "GB", None),
        ("Nairobi and Mombasa", "KE", None),
        ("Nairobi or Mombasa", "KE", None),
        ("Nairobi & Mombasa", "KE", None),
        ("Nairobi + Mombasa", "KE", None),
        ("London - Manchester", "GB", None),
        ("Country Office", "KE", None),
        ("Regional Office", "KE", None),
        ("Sub-office", "KE", None),
        ("To be determined", "KE", None),
        ("Not specified", "KE", None),
        ("Any location", "KE", None),
        ("Homebased", "KE", None),
        ("Telework", "KE", None),
        ("See description", "KE", None),
        ("Greater Nairobi", "KE", None),
        ("Northern Uganda", "UG", None),
        ("FCT", "NG", None),
        ("London www.example.org", "GB", None),
        ("Jigawa", "NG", None),
        ("Adamawa", "NG", None),
        ("Ogun", "NG", None),
        ("Kwara", "NG", None),
        ("Federal Capital Territory", "NG", None),
        ("Virginia", "US", None),
        ("Warwickshire", "GB", None),
        ("Chicagoland", "US", None),
        ("Bay Area", "US", None),
        ("Chongwe District", "ZM", None),
        ("Thiès Region", "SN", None),
        ("Zimbabwe", "ZW", None),
        ("Nigeria", "NG", None),
        ("Remote", "US", None),
        ("Hybrid", "GB", None),
        ("Multiple locations", "KE", None),
        ("Various sites", "AF", None),
        ("TBD", "KE", None),
        ("N/A", "KE", None),
        ("Headquarters", "US", None),
        ("Nairobi, Mombasa", "KE", None),
        ("Nairobi / Kampala", "KE", None),
        ("Paris (or Lyon)", "FR", None),
        ("Remote (London)", "GB", None),
        ("Paris", "GB", None),
        ("10001", "US", None),
        ("Damascus hr@ngo.org", "SY", None),
    ],
)
def test_validate_published_city_tier1_rules(locality, iso, expected):
    from contracts.countries import validate_published_city

    assert validate_published_city(locality, iso) == expected


@pytest.mark.parametrize(
    ("location", "remote"),
    [
        ("Frankfurt; Berlin; Austria", False),
        ("Kenya-Uganda", False),
        ("France-Germany", False),
        ("USA-Canada", False),
        ("UK and Ireland", False),
        ("USA and Canada", False),
        ("DRC and South Sudan", False),
        ("United States + International (Remote)", True),
        ("US + International", False),
        ("Nairobi, Kenya (or Kampala, Uganda)", False),
        ("Non-US", False),
        ("Unknownville, CA", False),
        ("Paris, DE", False),
        ("Paris, DE, Remote", True),
        ("Adamawa", False),
        ("Busia", False),
        ("Surrey, BC", False),
        ("Pemba", False),
        ("Tripoli", False),
        ("Alexandria", False),
        ("San Jose", False),
        ("Santiago", False),
        ("Kingston", False),
        ("Cambridge", False),
        ("Oxford", False),
        ("Durham", False),
        ("Rochester", False),
        ("Kent", False),
        ("Greenville", False),
        ("Hyderabad", False),
        ("Clinton Presidential Center", False),
        ("Arctik", False),
    ],
)
def test_ambiguous_multi_country_and_unplaceable_store_none(location, remote):
    reading = read_location(location)
    assert reading["country_iso"] is None
    assert reading["country"] is None
    assert reading["is_remote"] is remote


def test_fallback_reads_title_and_structured_description_only_when_location_blank():
    from contracts.countries import classify_location_scope, read_location_fallback
    from contracts.remote_modality import apply_remote_modality
    from crawler_v2.simple_crawler import place_job

    florence = {
        "title": (
            "Consultancy - Roster of Foresight Support Services Consultants - "
            "UNICEF Office of Strategy and Evidence, Florence, Italy - Remote/Work from Home"
        ),
        "location_raw": None,
    }
    place_job(florence)
    assert florence["country_iso"] == "IT"
    assert florence["country"] == "Italy"
    assert "is_remote" not in florence  # Package R: place_job does not set modality
    apply_remote_modality(florence)
    assert florence["is_remote"] is True
    assert florence["city"] is None
    assert florence["location_raw"] is None

    roster = {
        "title": (
            "Global Roster: Child Protection Consultants on Child Rights, "
            "Global Programme Division, Remote-based, Req # 597153"
        ),
        "location_raw": None,
    }
    place_job(roster)
    assert roster["country_iso"] is None
    assert "is_remote" not in roster
    apply_remote_modality(roster)
    assert roster["is_remote"] is True
    # place_job also reads description_snippet when description is absent.
    snippet_job = {
        "title": "Field Officer",
        "location_raw": None,
        "description_snippet": "<p>Location: Bosnia &amp; Herzegovina</p>",
    }
    place_job(snippet_job)
    assert snippet_job["country_iso"] == "BA"

    desc = read_location_fallback(
        "Field Officer",
        "<p>Overview</p><p>Duty Station: Addis Ababa, Ethiopia</p>",
    )
    assert desc["country_iso"] == "ET"
    assert desc["city"] is None

    st_lucia = read_location_fallback(
        "Adviser",
        "Location: St. Lucia. Deadline: 2026-12-15.",
    )
    assert st_lucia["country_iso"] == "LC"

    # Guardrails: domain terms ("Online", "Virtual", "Remote Sensing") and prose never guess.
    assert read_location_fallback("Paris Agreement Policy Advisor") is None
    assert read_location_fallback("Geneva Conventions Legal Officer") is None
    assert read_location_fallback("Online Communications Specialist") is None
    assert read_location_fallback("Virtual Learning Coordinator") is None
    assert read_location_fallback("Remote Sensing Specialist") is None
    assert classify_location_scope(None, "Online Communications Specialist") == "unlisted"
    assert classify_location_scope(None, "Remote Sensing Specialist") == "unlisted"
    long_prose = (
        "Location: the selected consultant will work across multiple rural clinics and "
        "coordinate closely with regional ministries throughout the programme lifecycle."
    )
    assert read_location_fallback("Consultant", long_prose) is None


def test_a_saved_job_whose_page_was_not_read_guesses_no_country_from_its_text():
    """Q-3: the stored country stays; a listing's title or snippet never re-guesses it."""
    from crawler_v2.simple_crawler import place_job

    listing = {
        "title": "Field Officer",
        "location_raw": None,
        "description_snippet": "<p>Location: Bosnia &amp; Herzegovina</p>",
        "page_not_read": True,
    }
    place_job(listing)
    assert "country" not in listing and "country_iso" not in listing
    assert listing.get("city") is None

    new_vacancy = {key: value for key, value in listing.items() if key != "page_not_read"}
    place_job(new_vacancy)
    assert new_vacancy["country_iso"] == "BA", "a job not yet saved still gets the guess"

    published = dict(listing, location_raw="Nairobi, Kenya")
    place_job(published)
    assert published["country_iso"] == "KE", "a listing's own location is still read"

    supplied = dict(listing, country="Kenya", country_iso="KE")
    place_job(supplied)
    assert (supplied["country"], supplied["country_iso"]) == ("Kenya", "KE")


@pytest.mark.parametrize(
    ("location", "title", "is_remote", "country_iso", "expected"),
    [
        ("Kenya", "Officer", False, "KE", "country"),
        ("South Africa", "Officer", False, "ZA", "country"),
        ("Frankfurt; Berlin; Austria", "Consultant", False, None, "global_roster"),
        ("Somalia / Nairobi, Kenya", "Adviser", False, None, "global_roster"),
        ("United States + International (Remote)", "Analyst", True, None, "remote"),
        ("Remote", "Engineer", True, None, "remote"),
        ("Global Deployment Option", "Coordinator", False, None, "global_roster"),
        ("West Africa, various contexts", "Delegate", False, None, "global_roster"),
        (None, "Global Roster: Child Protection Consultants, Remote-based", True, None,
         "remote"),
        (None, "Global Roster: Child Protection Consultants", False, None, "global_roster"),
        ("Clinton Presidential Center", "Guide", False, None, "other_places"),
        ("Arctik", "Consultant", False, None, "other_places"),
        ("SANTIAGO", "Officer", False, None, "other_places"),
        ("OTHER", "Officer", False, None, "unlisted"),
        (None, "Programme Officer", False, None, "unlisted"),
    ],
)
def test_classify_location_scope(location, title, is_remote, country_iso, expected):
    from contracts.countries import classify_location_scope

    assert (
        classify_location_scope(
            location, title, is_remote=is_remote, country_iso=country_iso
        )
        == expected
    )


def test_feed_fields_location_pattern_handles_accents_and_stops_at_period(monkeypatch):
    from contracts.deadline_text import fill_deadline
    from crawler_v2 import simple_crawler
    from crawler_v2.feed_fields import job_from_rss_entry
    from crawler_v2.simple_crawler import enrich_jobs

    # The fixed deadline below must stay plausible whatever the real date is.
    monkeypatch.setattr(
        simple_crawler, "fill_deadline", lambda job: fill_deadline(job, today=date(2026, 11, 11))
    )

    entry = {
        "title": "Health Adviser",
        "link": "https://example.org/jobs/42",
        "description": "Location: Côte d'Ivoire (Remote). Deadline: 2026-12-15.",
    }
    job = job_from_rss_entry(entry, "https://example.org/")
    enrich_jobs([job])
    assert job["location_raw"] == "Côte d'Ivoire (Remote)"
    assert job["deadline"] == "2026-12-15"

    st_lucia = job_from_rss_entry(
        {
            "title": "Adviser",
            "link": "https://example.org/jobs/43",
            "description": "Location: St. Lucia<br/>Deadline: 2026-12-15",
        },
        "https://example.org/",
    )
    assert st_lucia["location_raw"] == "St. Lucia"

    prose = job_from_rss_entry(
        {
            "title": "Adviser",
            "link": "https://example.org/jobs/44",
            "description": "In a remote location UNICEF works to support children.",
        },
        "https://example.org/",
    )
    assert "location_raw" not in prose


def test_backfill_compute_change_and_role_guards():
    from scripts import backfill_locations as bf

    # Places a newly recognised city/state and is idempotent afterwards.
    row = {
        "id": 1, "org_name": "World Relief", "title": "Caseworker",
        "location_raw": "Austin, TX", "locations": ["Austin, TX"],
        "description_snippet": None, "country": None, "country_iso": None,
        "city": None, "is_remote": False,
    }
    change = bf.compute_change(row)
    assert change is not None
    assert (
        change["country"], change["country_iso"], change["city"], change["is_remote"]
    ) == ("United States", "US", "Austin", False)
    updated = dict(
        row,
        country=change["country"],
        country_iso=change["country_iso"],
        city=change["city"],
    )
    assert bf.compute_change(updated) is None

    # Preserves an existing detail-page city when location_raw names only a county/region.
    oxfam = dict(
        row,
        location_raw="Warwickshire",
        locations=["Warwickshire"],
        country="United Kingdom",
        country_iso="GB",
        city="Leamington Spa",
    )
    assert bf.compute_change(oxfam) is None

    # Clears old-country city on country change, stale city on same-country multi-location,
    # and invalid/contact pre-existing cities.
    recountry = dict(
        row,
        location_raw="Kongo Central, Democratic Republic of Congo",
        locations=None,
        country="Zambia",
        country_iso="ZM",
        city="Lusaka",
    )
    rc_change = bf.compute_change(recountry)
    assert rc_change is not None
    assert (rc_change["country_iso"], rc_change["city"]) == ("CD", None)

    same_multi = dict(
        row,
        location_raw="Abuja; Lagos, Nigeria",
        locations=["Abuja, Nigeria", "Lagos, Nigeria"],
        country="Nigeria",
        country_iso="NG",
        city="Abuja",
    )
    sm_change = bf.compute_change(same_multi)
    assert sm_change is not None and sm_change["city"] is None

    stale_region = dict(
        row,
        location_raw="Jigawa, Jigawa, Nigeria",
        locations=None,
        country="Nigeria",
        country_iso="NG",
        city="Jigawa",
    )
    sr_change = bf.compute_change(stale_region)
    assert sr_change is not None and sr_change["city"] is None

    stale_contact = dict(
        row,
        location_raw="Syria",
        locations=None,
        country="Syria",
        country_iso="SY",
        city="Damascus [contact removed]",
    )
    sc_change = bf.compute_change(stale_contact)
    assert sc_change is not None and sc_change["city"] is None

    # Clears multi-country and additive-international misplacements (and stale city);
    # preserves venue country.
    multi = dict(row, location_raw="Frankfurt; Berlin; Austria", country="Austria",
                 country_iso="AT", city="Vienna")
    multi_change = bf.compute_change(multi)
    assert multi_change is not None
    assert multi_change["country_iso"] is None and multi_change["city"] is None
    assert multi_change["reason"] == "cleared_multi_country"

    intl = dict(row, location_raw="United States + International (Remote)",
                country="United States", country_iso="US", is_remote=True)
    intl_change = bf.compute_change(intl)
    assert intl_change is not None and intl_change["country_iso"] is None
    assert intl_change["reason"] == "cleared_multi_country"

    venue = dict(row, location_raw="Clinton Presidential Center", country="United States",
                 country_iso="US", is_remote=True)
    assert bf.compute_change(venue) is None

    # Blank location_raw falls back to title/snippet and never sets city.
    fb_row = dict(
        row,
        location_raw=None,
        locations=None,
        title="Consultancy - Office of Evidence, Florence, Italy - Remote/Work from Home",
    )
    fb_change = bf.compute_change(fb_row)
    assert fb_change is not None
    assert (
        fb_change["country_iso"], fb_change["city"], fb_change["is_remote"], fb_change["reason"]
    ) == ("IT", None, True, "placed_from_fallback")

    # Safety guards: missing env var returns exit 2.
    lines: list[str] = []
    assert bf.main(argv=[], environ={}, out=lines.append) == 2
    assert bf.main(argv=["--apply"], environ={}, out=lines.append) == 2

    class FakeCursor:
        def __init__(self, answers, rows=None, fail_update=False):
            self._answers = iter(answers)
            self._rows = rows or []
            self._fail_update = fail_update
            self.description = [
                ("id",), ("org_name",), ("title",), ("location_raw",), ("locations",),
                ("description_snippet",), ("country",), ("country_iso",), ("city",),
                ("is_remote",),
            ]
            self.updates: list[dict] = []

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            if "UPDATE jobs" in sql:
                if self._fail_update:
                    raise RuntimeError("secret-dsn-should-not-leak")
                self.updates.append(dict(params))

        def fetchone(self):
            return (next(self._answers),)

        def fetchall(self):
            return self._rows

    class FakeConn:
        def __init__(self, answers, rows=None, fail_update=False):
            self.cur = FakeCursor(answers, rows=rows, fail_update=fail_update)
            self.readonly = False
            self.committed = 0
            self.rolled_back = 0

        def set_session(self, readonly=False):
            self.readonly = readonly

        def cursor(self):
            return self.cur

        def commit(self):
            self.committed += 1

        def rollback(self):
            self.rolled_back += 1

        def close(self):
            pass

    # Dry-run refuses non-readonly session and wrong role.
    lines.clear()
    rc = bf.main(
        argv=[],
        environ={"AIDJOBS_READONLY_DB_URL": "postgresql://example"},
        connect=lambda *a, **k: FakeConn(["off", "aidjobs_readonly"]),
        out=lines.append,
    )
    assert rc == 1 and any("read-only" in line for line in lines)

    lines.clear()
    rc = bf.main(
        argv=[],
        environ={"AIDJOBS_READONLY_DB_URL": "postgresql://example"},
        connect=lambda *a, **k: FakeConn(["on", "postgres"]),
        out=lines.append,
    )
    assert rc == 1 and any("aidjobs_readonly" in line for line in lines)

    # Apply refuses postgres.
    lines.clear()
    rc = bf.main(
        argv=["--apply"],
        environ={"DATABASE_URL": "postgresql://example"},
        connect=lambda *a, **k: FakeConn(["off", "postgres"]),
        out=lines.append,
    )
    assert rc == 1 and any("aidjobs_app" in line for line in lines)

    # Apply succeeds in a single commit as aidjobs_app and updates only changed rows.
    sample_rows = [
        (
            1, "World Relief", "Caseworker", "Austin, TX", ["Austin, TX"],
            None, None, None, None, False,
        ),
    ]
    conn = FakeConn(["off", "aidjobs_app"], rows=sample_rows)
    lines.clear()
    rc = bf.main(
        argv=["--apply"],
        environ={"DATABASE_URL": "postgresql://example"},
        connect=lambda *a, **k: conn,
        out=lines.append,
    )
    assert rc == 0
    assert conn.committed == 1 and conn.rolled_back == 0
    assert conn.cur.updates == [
        {
            "id": 1,
            "country": "United States",
            "country_iso": "US",
            "city": "Austin",
            "is_remote": False,
        }
    ]

    # Apply rolls back on failure and never leaks raw exception text.
    fail_conn = FakeConn(["off", "aidjobs_app"], rows=sample_rows, fail_update=True)
    lines.clear()
    rc = bf.main(
        argv=["--apply"],
        environ={"DATABASE_URL": "postgresql://example"},
        connect=lambda *a, **k: fail_conn,
        out=lines.append,
    )
    assert rc == 1 and fail_conn.committed == 0 and fail_conn.rolled_back == 1
    assert not any("secret-dsn" in line for line in lines)
