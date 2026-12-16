"""The offline country lookup: countries read from a job's location text, with no network call.

The table is the public site's (`apps/frontend/lib/site/countries.ts`), so a stored code has the
name the site shows; tests/test_countries.py fails when the two tables differ. A change to the
table is made there first, then here. The rule differs from the site's fallback for a location
with no stored code: the site takes the last part that names a country, this stores none when
several are named.
"""
from __future__ import annotations

import html
import re
import unicodedata

from contracts.captured import CONTACT_REMOVED, CONTACT_REMOVED_LEGACY, clean_short_text
from contracts.iso3 import ISO3_TO_ISO2
from contracts.places import (
    AMBIGUOUS_PLACES,
    GEORGIA_US_CITIES,
    GLOBAL_LOCATION_RE,
    NON_CITY_ALIASES,
    TITLE_GLOBAL_ROSTER_RE,
    US_STATE_CODES,
    US_STATE_CODES_COLLIDING,
    is_admin_region,
    is_region_only,
    place_iso,
    subphrase_isos,
    us_state_pair_iso,
    verified_city,
)

# English country names by ISO code (CLDR, frozen in the frontend).
COUNTRY_NAMES = {
    'AC': 'Ascension Island',
    'AD': 'Andorra',
    'AE': 'United Arab Emirates',
    'AF': 'Afghanistan',
    'AG': 'Antigua & Barbuda',
    'AI': 'Anguilla',
    'AL': 'Albania',
    'AM': 'Armenia',
    'AO': 'Angola',
    'AQ': 'Antarctica',
    'AR': 'Argentina',
    'AS': 'American Samoa',
    'AT': 'Austria',
    'AU': 'Australia',
    'AW': 'Aruba',
    'AX': 'Åland Islands',
    'AZ': 'Azerbaijan',
    'BA': 'Bosnia & Herzegovina',
    'BB': 'Barbados',
    'BD': 'Bangladesh',
    'BE': 'Belgium',
    'BF': 'Burkina Faso',
    'BG': 'Bulgaria',
    'BH': 'Bahrain',
    'BI': 'Burundi',
    'BJ': 'Benin',
    'BL': 'St. Barthélemy',
    'BM': 'Bermuda',
    'BN': 'Brunei',
    'BO': 'Bolivia',
    'BQ': 'Caribbean Netherlands',
    'BR': 'Brazil',
    'BS': 'Bahamas',
    'BT': 'Bhutan',
    'BV': 'Bouvet Island',
    'BW': 'Botswana',
    'BY': 'Belarus',
    'BZ': 'Belize',
    'CA': 'Canada',
    'CC': 'Cocos (Keeling) Islands',
    'CD': 'Congo - Kinshasa',
    'CF': 'Central African Republic',
    'CG': 'Congo - Brazzaville',
    'CH': 'Switzerland',
    'CI': 'Côte d’Ivoire',
    'CK': 'Cook Islands',
    'CL': 'Chile',
    'CM': 'Cameroon',
    'CN': 'China',
    'CO': 'Colombia',
    'CR': 'Costa Rica',
    'CU': 'Cuba',
    'CV': 'Cape Verde',
    'CW': 'Curaçao',
    'CX': 'Christmas Island',
    'CY': 'Cyprus',
    'CZ': 'Czechia',
    'DE': 'Germany',
    'DJ': 'Djibouti',
    'DK': 'Denmark',
    'DM': 'Dominica',
    'DO': 'Dominican Republic',
    'DZ': 'Algeria',
    'EC': 'Ecuador',
    'EE': 'Estonia',
    'EG': 'Egypt',
    'EH': 'Western Sahara',
    'ER': 'Eritrea',
    'ES': 'Spain',
    'ET': 'Ethiopia',
    'EU': 'European Union',
    'FI': 'Finland',
    'FJ': 'Fiji',
    'FK': 'Falkland Islands',
    'FM': 'Micronesia',
    'FO': 'Faroe Islands',
    'FR': 'France',
    'GA': 'Gabon',
    'GB': 'United Kingdom',
    'GD': 'Grenada',
    'GE': 'Georgia',
    'GF': 'French Guiana',
    'GG': 'Guernsey',
    'GH': 'Ghana',
    'GI': 'Gibraltar',
    'GL': 'Greenland',
    'GM': 'Gambia',
    'GN': 'Guinea',
    'GP': 'Guadeloupe',
    'GQ': 'Equatorial Guinea',
    'GR': 'Greece',
    'GS': 'South Georgia & South Sandwich Islands',
    'GT': 'Guatemala',
    'GU': 'Guam',
    'GW': 'Guinea-Bissau',
    'GY': 'Guyana',
    'HK': 'Hong Kong SAR China',
    'HM': 'Heard & McDonald Islands',
    'HN': 'Honduras',
    'HR': 'Croatia',
    'HT': 'Haiti',
    'HU': 'Hungary',
    'IC': 'Canary Islands',
    'ID': 'Indonesia',
    'IE': 'Ireland',
    'IL': 'Israel',
    'IM': 'Isle of Man',
    'IN': 'India',
    'IO': 'British Indian Ocean Territory',
    'IQ': 'Iraq',
    'IR': 'Iran',
    'IS': 'Iceland',
    'IT': 'Italy',
    'JE': 'Jersey',
    'JM': 'Jamaica',
    'JO': 'Jordan',
    'JP': 'Japan',
    'KE': 'Kenya',
    'KG': 'Kyrgyzstan',
    'KH': 'Cambodia',
    'KI': 'Kiribati',
    'KM': 'Comoros',
    'KN': 'St. Kitts & Nevis',
    'KP': 'North Korea',
    'KR': 'South Korea',
    'KW': 'Kuwait',
    'KY': 'Cayman Islands',
    'KZ': 'Kazakhstan',
    'LA': 'Laos',
    'LB': 'Lebanon',
    'LC': 'St. Lucia',
    'LI': 'Liechtenstein',
    'LK': 'Sri Lanka',
    'LR': 'Liberia',
    'LS': 'Lesotho',
    'LT': 'Lithuania',
    'LU': 'Luxembourg',
    'LV': 'Latvia',
    'LY': 'Libya',
    'MA': 'Morocco',
    'MC': 'Monaco',
    'MD': 'Moldova',
    'ME': 'Montenegro',
    'MF': 'St. Martin',
    'MG': 'Madagascar',
    'MH': 'Marshall Islands',
    'MK': 'North Macedonia',
    'ML': 'Mali',
    'MM': 'Myanmar (Burma)',
    'MN': 'Mongolia',
    'MO': 'Macao SAR China',
    'MP': 'Northern Mariana Islands',
    'MQ': 'Martinique',
    'MR': 'Mauritania',
    'MS': 'Montserrat',
    'MT': 'Malta',
    'MU': 'Mauritius',
    'MV': 'Maldives',
    'MW': 'Malawi',
    'MX': 'Mexico',
    'MY': 'Malaysia',
    'MZ': 'Mozambique',
    'NA': 'Namibia',
    'NC': 'New Caledonia',
    'NE': 'Niger',
    'NF': 'Norfolk Island',
    'NG': 'Nigeria',
    'NI': 'Nicaragua',
    'NL': 'Netherlands',
    'NO': 'Norway',
    'NP': 'Nepal',
    'NR': 'Nauru',
    'NU': 'Niue',
    'NZ': 'New Zealand',
    'OM': 'Oman',
    'PA': 'Panama',
    'PE': 'Peru',
    'PF': 'French Polynesia',
    'PG': 'Papua New Guinea',
    'PH': 'Philippines',
    'PK': 'Pakistan',
    'PL': 'Poland',
    'PM': 'St. Pierre & Miquelon',
    'PN': 'Pitcairn Islands',
    'PR': 'Puerto Rico',
    'PS': 'Palestinian Territories',
    'PT': 'Portugal',
    'PW': 'Palau',
    'PY': 'Paraguay',
    'QA': 'Qatar',
    'RE': 'Réunion',
    'RO': 'Romania',
    'RS': 'Serbia',
    'RU': 'Russia',
    'RW': 'Rwanda',
    'SA': 'Saudi Arabia',
    'SB': 'Solomon Islands',
    'SC': 'Seychelles',
    'SD': 'Sudan',
    'SE': 'Sweden',
    'SG': 'Singapore',
    'SH': 'St. Helena',
    'SI': 'Slovenia',
    'SJ': 'Svalbard & Jan Mayen',
    'SK': 'Slovakia',
    'SL': 'Sierra Leone',
    'SM': 'San Marino',
    'SN': 'Senegal',
    'SO': 'Somalia',
    'SR': 'Suriname',
    'SS': 'South Sudan',
    'ST': 'São Tomé & Príncipe',
    'SV': 'El Salvador',
    'SX': 'Sint Maarten',
    'SY': 'Syria',
    'SZ': 'Eswatini',
    'TA': 'Tristan da Cunha',
    'TC': 'Turks & Caicos Islands',
    'TD': 'Chad',
    'TF': 'French Southern Territories',
    'TG': 'Togo',
    'TH': 'Thailand',
    'TJ': 'Tajikistan',
    'TK': 'Tokelau',
    'TL': 'Timor-Leste',
    'TM': 'Turkmenistan',
    'TN': 'Tunisia',
    'TO': 'Tonga',
    'TR': 'Türkiye',
    'TT': 'Trinidad & Tobago',
    'TV': 'Tuvalu',
    'TW': 'Taiwan',
    'TZ': 'Tanzania',
    'UA': 'Ukraine',
    'UG': 'Uganda',
    'UM': 'U.S. Outlying Islands',
    'US': 'United States',
    'UY': 'Uruguay',
    'UZ': 'Uzbekistan',
    'VA': 'Vatican City',
    'VC': 'St. Vincent & Grenadines',
    'VE': 'Venezuela',
    'VG': 'British Virgin Islands',
    'VI': 'U.S. Virgin Islands',
    'VN': 'Vietnam',
    'VU': 'Vanuatu',
    'WF': 'Wallis & Futuna',
    'WS': 'Samoa',
    'XK': 'Kosovo',
    'YE': 'Yemen',
    'YT': 'Mayotte',
    'ZA': 'South Africa',
    'ZM': 'Zambia',
    'ZW': 'Zimbabwe',
}

# Plainer names where the CLDR name reads oddly in a job list.
DISPLAY = {
    'CD': 'DR Congo',
    'CG': 'Congo',
    'HK': 'Hong Kong',
    'MM': 'Myanmar',
    'MO': 'Macao',
    'PS': 'State of Palestine',
}

# Other spellings employers use, mostly the official UN names, matched after name_key.
ALIASES = {
    'uk': 'GB',
    'britain': 'GB',
    'great britain': 'GB',
    'united kingdom of great britain and northern ireland': 'GB',
    'england': 'GB',
    'scotland': 'GB',
    'wales': 'GB',
    'northern ireland': 'GB',
    'usa': 'US',
    'us': 'US',
    'united states of america': 'US',
    'uae': 'AE',
    'ivory coast': 'CI',
    'palestine': 'PS',
    'state of palestine (sop)': 'PS',
    'occupied palestinian territory': 'PS',
    'palestinian territory': 'PS',
    'gaza': 'PS',
    'west bank': 'PS',
    'burma': 'MM',
    'syrian arab republic': 'SY',
    'united republic of tanzania': 'TZ',
    "lao people's democratic republic": 'LA',
    'lao pdr': 'LA',
    'democratic republic of the congo': 'CD',
    'democratic republic of congo': 'CD',
    'drc': 'CD',
    'republic of the congo': 'CG',
    'republic of congo': 'CG',
    'congo-brazzaville': 'CG',
    'iran (islamic republic of)': 'IR',
    'islamic republic of iran': 'IR',
    'venezuela (bolivarian republic of)': 'VE',
    'bolivia (plurinational state of)': 'BO',
    'republic of moldova': 'MD',
    'republic of korea': 'KR',
    "democratic people's republic of korea": 'KP',
    'viet nam': 'VN',
    'turkey': 'TR',
    'czech republic': 'CZ',
    'russian federation': 'RU',
    'cabo verde': 'CV',
    'swaziland': 'SZ',
    'macedonia': 'MK',
    'east timor': 'TL',
    'micronesia (federated states of)': 'FM',
    'saint lucia': 'LC',
    'saint kitts and nevis': 'KN',
    'saint vincent and the grenadines': 'VC',
    'hong kong sar': 'HK',
    'macau': 'MO',
    'brunei darussalam': 'BN',
    'kyrgyz republic': 'KG',
    'slovak republic': 'SK',
}

_MARKS = re.compile(r"[\u0300-\u036f]")
_APOSTROPHES = re.compile(r"[\u2018\u2019\u0060\u00b4]")
_SPACES = re.compile(r"\s+")
_SPACED_DASH = re.compile(r"\s+[-–—]\s+")
# Exclusion parentheticals dropped before reading places: "(excluding Kingston, Jamaica)".
_EXCLUSION_PAREN = re.compile(
    r"\(\s*(?:exclud(?:ing|ed)|except|not\s+(?:in|available\s+in))\b[^)]*\)",
    re.IGNORECASE,
)
_PAREN_GROUP = re.compile(r"\(([^()]*)\)")
# Additive international/global clauses mean multi-country/global, never a single country.
_MULTI_GLOBAL_CLAUSE = re.compile(
    r"(?:\+|&|\band\b)\s*(?:international|global(?:ly)?|worldwide)\b",
    re.IGNORECASE,
)
# Work-style qualifiers stripped when reading a single part: "US Remote", "UK Hybrid".
_QUALIFIER = re.compile(
    r"\b(?:remote|hybrid|on[- ]?site|onsite|home[- ]?based|work(?:ing)? from home|wfh"
    r"|telecommut\w*|telework\w*|virtual|in[- ]?person|flexible)\b",
    re.IGNORECASE,
)
# Leading unambiguous country acronyms in unpunctuated strings: "DRC GOMA".
_LEADING_COUNTRY_TOKEN = re.compile(r"^(DRC|USA|UK|UAE)\b", re.IGNORECASE)
_CONJUNCTION_SPLIT = re.compile(r"\s+(?:and|or)\s+|\s*&\s*", re.IGNORECASE)
# Duty-station / office prefixes used by UN and similar employers: "HQ Amman", "FO Syria",
# and hyphenated "FO-Syria" (must not be read as Faroe Islands + city).
_OFFICE_PREFIX = re.compile(
    r"^(?:(?:hq|fo)(?:\s+|-)|(?:field\s+office|country\s+office|area\s+office)\s+)",
    re.IGNORECASE,
)
# Trailing HQ / Head Office on a place token (only when another comma segment is present —
# see _strip_office_suffixes). Bare "Office" is omitted so "Post Office, Ghana" is untouched.
_OFFICE_SUFFIX = re.compile(
    r"\s+(?:hq|head\s+office)\s*$",
    re.IGNORECASE,
)
# ATS form "US-VA-Harrisonburg" / "US-NJ-Jersey City" (one comma segment; city has no comma).
_US_ATS_CITY = re.compile(r"^US-([A-Z]{2})-(.+)$")
# Unambiguous country-code city form "ET-Gode". City must be Title Case and must not contain
# hyphens (so "PHNOM-PENH", "ST-LOUIS", "AD-DAMAZIN" stay for place_iso / stay unplaced).
_ISO2_CITY = re.compile(r"^([A-Z]{2})-([A-Z][a-z]+(?:[ '][A-Za-z][a-z]*)*)$")
# ISO-2 codes that are office tokens or common Saint/Arabic place-name prefixes; never used
# as bare ISO2 or ISO2-City (FO field-office; ST/AD/AS/AT as St-/Ad-/As-/At-).
_ISO2_CITY_BLOCKED = frozenset({"FO", "ST", "AD", "AS", "AT", "NA"})
# ISO-3166-1 alpha-3 (or UN feed tokens) with an "Other cities" remainder.
_ISO3_OTHER_CITIES = re.compile(
    r"^([A-Za-z]{3})\s*[-–—]\s*Other(?:\s+cities)?\s*$",
    re.IGNORECASE,
)
_NEGATION_PREFIX = frozenset({
    "non", "ex", "anti", "outside", "pre", "post", "pan", "sub", "trans",
})
# The second half of an inverted official name, "Congo, Democratic Republic of the", compared
# after name_key and the short forms below.
_INVERTED = re.compile(
    r"^(?:democratic|islamic|united|plurinational|bolivarian|federated|federal|people's"
    r"|republic|kingdom|state|states|former)\b|\bof(?: the)?$"
)
# Short forms in official lists: "Congo, Dem. Rep.", "Iran, Islamic Rep.".
_SHORT_FORMS = (
    (re.compile(r"\bdem\.?\s*rep\b\.?(?:\s+of(?:\s+the)?)?"), "democratic republic of the"),
    (re.compile(r"\brep\b\.?"), "republic of"),
)
# Names that, alone before such a half, may mean another country.
_AMBIGUOUS_ALONE = frozenset({"congo"})
# Words that mark a remote job in a location, matched as whole words.
_REMOTE = re.compile(
    r"\b(?:remote|home[- ]?based|work(?:ing)? from home|wfh|telecommut\w*|telework\w*"
    r"|virtual|online|anywhere)\b",
    re.IGNORECASE,
)
# Stricter remote marker for titles when location_raw is blank: excludes domain terms like
# "Online Communications", "Virtual Learning", and "Remote Sensing".
_TITLE_REMOTE = re.compile(
    r"\b(?:remote(?!\s+sensing\b)|home[- ]based|work(?:ing)?\s+from\s+home"
    r"|wfh|telecommut\w*)\b",
    re.IGNORECASE,
)
# Structured location lines inspected only in the first 3,000 chars of plain-text descriptions
# when location_raw is blank.
_DESC_BLOCK_TAG = re.compile(r"</?(?:br|p|div|li|tr|h[1-6]|section|article)\b[^>]*>", re.IGNORECASE)
_DESC_TAG = re.compile(r"<[^>]+>")
_DESC_LOCATION_LINE = re.compile(
    r"(?:^|\n)\s*(?:duty\s+station|work\s+location|job\s+location|primary\s+location"
    r"|office\s+location|location|based\s+in|country)\s*:\s*([^\n]{2,120})",
    re.IGNORECASE,
)
_DESC_SENTENCE_CUT = re.compile(
    r"(?<!\bSt)(?<!\bU\.S)(?<!\bD\.C)\.\s+[A-Z]|\bdeadline\s*:",
    re.IGNORECASE,
)
_TITLE_SEGMENTS = re.compile(r"\s+[-–—]\s+|[;|():]")
# Non-city global/multi-site/placeholder cues for city validation. Deliberately omits bare
# "region" so strings like "Dakar, Dakar Region, Senegal" still resolve Dakar.
_NON_CITY_LOCATION = re.compile(
    r"(?:\b(?:various(?:\s+(?:sites|contexts|locations?|countries|offices?))?"
    r"|multiple(?:\s+(?:locations?|countries|sites|offices?|duty\s+stations?))?"
    r"|global(?:ly)?(?:\s+(?:field\s+)?deployment)?"
    r"|worldwide|international|multi[- ]?country|nationwide|countrywide"
    r"|roster|talent\s+pool|all\s+(?:locations?|offices?|sites)"
    r"|tbd|tba|tbc|none|unknown|unspecified|unlisted|flexible|negotiable|other"
    r"|to\s+be\s+(?:determined|confirmed|decided|agreed|announced)"
    r"|not\s+(?:specified|applicable|disclosed|listed|known)"
    r"|any\s+(?:location|city|office|country|where)"
    r"|see\s+(?:description|below|details|advert|job)"
    r"|field(?:\s+(?:based|office|location|site))?|headquarters|hq"
    r"|(?:country|regional|national|main|home|branch|central|project|head)\s+office"
    r"|sub[- ]?office)\b"
    r"|(?<!\w)n/a(?!\w)|(?<!\w)n\.a\.(?!\w))",
    re.IGNORECASE,
)
# Administrative-unit words rejected when they appear inside the city candidate itself.
_ADMIN_UNIT_RE = re.compile(
    r"(?:\b(?:state|province|region|district|county|counties|department|departement"
    r"|governorate|prefecture|oblast|canton|territory|territories|shire"
    r"|municipality|commune|zone|division|sub[- ]?county|lga|ward|parish|fct)\b"
    r"|(?<!\w)f\.c\.t\.?(?!\w))",
    re.IGNORECASE,
)
_PAREN_MULTI_RE = re.compile(r"(?:\b(?:or|and)\b|[&,;/|+])", re.IGNORECASE)
_UNVERIFIED_CONJ_RE = re.compile(r"\b(?:and|or)\b", re.IGNORECASE)
_DIRECTIONAL_PREFIX_RE = re.compile(
    r"^(?:greater|northern|southern|eastern|western|central|north|south|east|west)\s+",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"(?:https?://|www\.)", re.IGNORECASE)
_HAS_DIGIT = re.compile(r"\d")
_MULTI_PLACE_SEPS = ";/|"


def name_key(name: str) -> str:
    """Lower case, without accents, straight apostrophes, "and" for "&", no leading "The" or
    trailing full stop: the frontend's nameKey."""
    text = _MARKS.sub("", unicodedata.normalize("NFD", name))
    text = _APOSTROPHES.sub("'", text).replace("&", " and ")
    text = _SPACES.sub(" ", text).strip().lower()
    if text.startswith("the "):
        text = text[4:]
    return text.rstrip(".")


def _strip_office_suffixes(text: str) -> str:
    """Strip trailing HQ / Head Office only when another comma segment can name a country.

    Alone, office-only labels stay as written; ``Jeddah HQ, SA`` strips to ``Jeddah, SA``.
    """
    parts = [part.strip() for part in text.split(",") if part.strip()]
    if len(parts) < 2:
        return text
    rewritten: list[str] = []
    for part in parts:
        stripped = _OFFICE_SUFFIX.sub("", part).strip()
        rewritten.append(stripped or part)
    return ", ".join(rewritten)


def _iso2_city_safe(code: str, original: str) -> bool:
    """True when ``{ISO2}-{City}`` should expand; false for place names / office codes."""
    if code not in COUNTRY_NAMES or code in US_STATE_CODES or code in _ISO2_CITY_BLOCKED:
        return False
    spaced = name_key(original.replace("-", " "))
    if spaced in AMBIGUOUS_PLACES:
        return False
    if place_iso(spaced) is not None:
        return False
    # Also try the hyphenated key (country-scoped tables often store "at-ta'mim").
    hyphen_key = name_key(original)
    if hyphen_key != spaced and place_iso(hyphen_key) is not None:
        return False
    # Refuse when the city alone is an unambiguous place in a different country
    # (e.g. ET-Nairobi, ES-Salt, ER-Riyadh).
    city_match = _ISO2_CITY.match(original.strip())
    if city_match:
        city_iso = place_iso(name_key(city_match.group(2)))
        if city_iso and city_iso != code:
            return False
    return True


def _expand_code_form_segment(segment: str) -> str:
    """Expand US-ST-City or unambiguous ISO2-City within one comma segment."""
    text = segment.strip()
    if not text:
        return text
    us_ats = _US_ATS_CITY.match(text)
    if us_ats and us_ats.group(1) in US_STATE_CODES:
        city = us_ats.group(2).strip()
        if city:
            # Keep the US- prefix meaning even when the city collides (Berlin/DE, Toronto/CA).
            return f"{city}, {us_ats.group(1)}, United States"
    iso2_city = _ISO2_CITY.match(text)
    if iso2_city:
        code = iso2_city.group(1)
        city = iso2_city.group(2).strip()
        if city and _iso2_city_safe(code, text):
            named = country_name(code)
            if named:
                return f"{city}, {named}"
    return text


def normalise_location_text(location: str) -> str:
    """Central pre-parse for duty-station and ATS code forms used on every crawl path.

    Strips leading ``HQ`` / ``FO`` / field-office prefixes and trailing HQ suffixes when a
    country signal shares the string, expands ``US-VA-Harrisonburg`` (forced US) and
    unambiguous Title-Case ``ET-Gode`` hyphen forms per comma segment, then expands
    ``LEB - Other cities`` (ISO-3 / UN tokens) to the country English name. Does not change
    stored ``location_raw``.
    """
    text = location.strip()
    if not text:
        return text
    while True:
        stripped = _OFFICE_PREFIX.sub("", text, count=1).strip()
        if stripped == text:
            break
        text = stripped
    parts = [part.strip() for part in text.split(",") if part.strip()]
    if parts:
        # Expand code forms only when a single place-like segment remains (qualifiers such as
        # Remote/Hybrid may share the string). Multi-place rows stay multi / unplaced.
        place_like = [part for part in parts if _strip_qualifiers(part)]
        if len(place_like) <= 1:
            text = ", ".join(_expand_code_form_segment(part) for part in parts)
        else:
            text = ", ".join(parts)
    other = _ISO3_OTHER_CITIES.match(text)
    if other:
        iso2 = ISO3_TO_ISO2.get(other.group(1).upper())
        if iso2:
            named = country_name(iso2)
            if named:
                return named
    return _strip_office_suffixes(text)


_ISO_BY_NAME = {
    **{name_key(name): code for code, name in COUNTRY_NAMES.items()},
    **{name_key(name): code for code, name in DISPLAY.items()},
    **{name_key(name): code for name, code in ALIASES.items()},
}


def country_name(iso: str | None) -> str | None:
    """The English name the public site shows for a code, "&" written "and"."""
    if not iso:
        return None
    code = iso.upper()
    name = DISPLAY.get(code) or COUNTRY_NAMES.get(code)
    return name.replace(" & ", " and ") if name else None


def iso_from_name(name: str) -> str | None:
    return _ISO_BY_NAME.get(name_key(name))


def _inverted_half(text: str) -> str | None:
    """The second half of an inverted name, short forms written out; None if it is not one."""
    if not text or iso_from_name(text) is not None:
        return None
    key = name_key(text)
    for pattern, full in _SHORT_FORMS:
        key = pattern.sub(full, key)
    return key if _INVERTED.search(key) else None


def _strip_qualifiers(text: str) -> str:
    return _QUALIFIER.sub(" ", text).strip(" \t-–—,:/")


def _split_outside_parens(text: str, seps: str) -> list[str]:
    """Split text on any character in `seps`, ignoring separators inside parentheses."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch in seps:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def _append_unique(target: list[str], codes: list[str]) -> None:
    for code in codes:
        if code and code not in target:
            target.append(code)


def _country_isos_for_segment(text: str) -> list[str]:
    """Match explicit country name(s) in one comma/dash segment."""
    direct = iso_from_name(text)
    if direct:
        return [direct]
    cleaned = _strip_qualifiers(text)
    if cleaned and cleaned != text:
        by_clean = iso_from_name(cleaned)
        if by_clean:
            return [by_clean]
    # Bare ISO-2 is handled only for whole-location tokens in `_countries_in_plain_entry`
    # (never as a trailing segment: "Pristina, GB" must not become the United Kingdom).
    if "-" in text and place_iso(name_key(text)) is None:
        head, tail = text.rsplit("-", 1)
        head_key = name_key(head)
        head_iso = iso_from_name(head) or place_iso(head_key)
        tail_iso = iso_from_name(tail) or iso_from_name(_strip_qualifiers(tail))
        if head_iso and tail_iso:
            return [head_iso] if head_iso == tail_iso else [head_iso, tail_iso]
        if not head_iso and tail_iso and head_key not in _NEGATION_PREFIX:
            return [tail_iso]
    stripped = text.strip()
    lead = _LEADING_COUNTRY_TOKEN.match(stripped)
    if lead:
        lead_iso = iso_from_name(lead.group(1))
        if not lead_iso:
            return []
        if _CONJUNCTION_SPLIT.search(stripped):
            found: list[str] = []
            for side in _CONJUNCTION_SPLIT.split(stripped):
                side = side.strip()
                side_iso = (
                    iso_from_name(side)
                    or iso_from_name(_strip_qualifiers(side))
                    or place_iso(name_key(side))
                )
                if side_iso:
                    _append_unique(found, [side_iso])
            return found if found else [lead_iso]
        rest = stripped[lead.end():].strip(" \t-–—,:/")
        found = [lead_iso]
        if rest:
            rest_iso = iso_from_name(rest) or place_iso(name_key(rest))
            if rest_iso:
                _append_unique(found, [rest_iso])
            else:
                _append_unique(found, subphrase_isos(name_key(rest)))
        return found
    return []


def _countries_in_plain_entry(entry: str) -> list[str]:
    """Resolve one entry (no parentheticals, no ';', '/', '|') to country ISO codes.

    Precedence within an entry:
    1. Explicit country names (with inverted UN names and Georgia-US disambiguation).
    2. US '<Place>, <ST>' pairs (with ISO-2 collision protection).
    3. Offline subdivisions and unambiguous cities.
    4. Multi-word place sub-phrases in unpunctuated strings.
    """
    text = entry.strip()
    if not text:
        return []
    direct = iso_from_name(text)
    if direct:
        return [direct]

    parts = [part.strip() for part in text.split(",") if part.strip()]
    if not parts:
        return []

    # Whole-location bare uppercase ISO-2 only (e.g. "ET", "SA"). Never AL/CA/GA/FO/NA/…
    if len(parts) == 1:
        bare = _strip_qualifiers(parts[0]) or parts[0].strip()
        if (
            re.fullmatch(r"[A-Z]{2}", bare)
            and bare in COUNTRY_NAMES
            and bare not in US_STATE_CODES
            and bare not in _ISO2_CITY_BLOCKED
        ):
            return [bare]

    # A code form beside another place (e.g. "ET-Gode, Nairobi") must not collapse to one country.
    place_like = [part for part in parts if _strip_qualifiers(part)]
    if len(place_like) > 1 and any(
        _US_ATS_CITY.match(part) or _ISO2_CITY.match(part) for part in parts
    ):
        return []

    # Check if any later part explicitly names US, so "Georgia, USA" resolves as US, not GE+US.
    has_explicit_us = any(_country_isos_for_segment(p) == ["US"] for p in parts)

    explicit: list[str] = []
    index = 0
    while index < len(parts):
        part = parts[index]
        half = _inverted_half(parts[index + 1]) if index + 1 < len(parts) else None
        joined = half and (iso_from_name(f"{half} {part}") or iso_from_name(f"{part} ({half})"))
        if joined:
            _append_unique(explicit, [joined])
            index += 2
            continue
        if half and name_key(part) in _AMBIGUOUS_ALONE:
            index += 2
            continue

        part_key = name_key(part)
        if part_key == "georgia" and (
            has_explicit_us
            or (index > 0 and name_key(parts[index - 1]) in GEORGIA_US_CITIES)
        ):
            _append_unique(explicit, ["US"])
            index += 1
            continue

        isos = _country_isos_for_segment(part)
        if isos:
            _append_unique(explicit, isos)
        elif _SPACED_DASH.search(part):
            for sub in _SPACED_DASH.split(part):
                _append_unique(explicit, _country_isos_for_segment(sub))
        index += 1

    if explicit:
        return explicit

    # US '<Place>, <ST>' pair check (e.g. 'Austin, TX', 'Chicago, IL', 'Berlin, DE').
    for idx in range(len(parts) - 1, 0, -1):
        code_raw = _strip_qualifiers(parts[idx]) or parts[idx].strip()
        place_key = name_key(parts[idx - 1])
        pair_iso = us_state_pair_iso(place_key, code_raw)
        if pair_iso:
            return [pair_iso]
        if code_raw in US_STATE_CODES_COLLIDING:
            trailing_only_qualifiers = all(not _strip_qualifiers(p) for p in parts[idx + 1:])
            if idx == 1 and trailing_only_qualifiers:
                return []

    # Offline subdivisions and unambiguous cities.
    by_place: list[str] = []
    for part in parts:
        iso = place_iso(name_key(part))
        if not iso:
            cleaned = _strip_qualifiers(part)
            if cleaned and cleaned != part:
                iso = place_iso(name_key(cleaned))
        if iso:
            _append_unique(by_place, [iso])
        elif _SPACED_DASH.search(part):
            for sub in _SPACED_DASH.split(part):
                sub_iso = place_iso(name_key(sub)) or place_iso(name_key(_strip_qualifiers(sub)))
                if sub_iso:
                    _append_unique(by_place, [sub_iso])
    if by_place:
        return by_place

    return subphrase_isos(name_key(text))


def _countries_in_entry(entry: str) -> list[str]:
    text = entry.strip()
    if not text:
        return []
    direct = iso_from_name(text)
    if direct:
        return [direct]
    inner_chunks = [m.strip() for m in _PAREN_GROUP.findall(text) if m.strip()]
    if not inner_chunks:
        return _countries_in_plain_entry(text)
    outer = _expand_code_form_segment(_PAREN_GROUP.sub(" ", text).strip())
    inner_isos: list[str] = []
    for chunk in inner_chunks:
        for sub in _split_outside_parens(chunk, ";/|"):
            # Expand code forms inside parentheses too (e.g. "US-NY-Rochester (ET-Gode)").
            _append_unique(
                inner_isos,
                _countries_in_plain_entry(_expand_code_form_segment(sub.strip())),
            )
    if name_key(outer) == "georgia" and inner_isos == ["US"]:
        return ["US"]
    found: list[str] = []
    for sub in _split_outside_parens(outer, ";/|"):
        _append_unique(found, _countries_in_plain_entry(sub))
    _append_unique(found, inner_isos)
    return found


def countries_named(location: str | None) -> list[str]:
    """Every country a location names, in order, each once.

    "Congo, Democratic Republic of the" is read as one name. Exclusion parentheticals like
    "(excluding Kingston, Jamaica)" and additive international/global clauses like
    "United States + International" never produce a single country.
    """
    if not isinstance(location, str) or not location.strip():
        return []
    cleaned = _EXCLUSION_PAREN.sub(" ", location)
    if _MULTI_GLOBAL_CLAUSE.search(cleaned):
        return []
    found: list[str] = []
    for entry in _split_outside_parens(cleaned, ";/|"):
        _append_unique(found, _countries_in_entry(normalise_location_text(entry)))
    return found


def is_explicitly_multi_or_excluded(location: str | None) -> bool:
    """True when a location explicitly means multi-country/global or only names excluded places."""
    if not isinstance(location, str) or not location.strip():
        return False
    cleaned = _EXCLUSION_PAREN.sub(" ", location)
    if _MULTI_GLOBAL_CLAUSE.search(cleaned):
        return True
    named = countries_named(location)
    if len(named) >= 2:
        return True
    return bool(_EXCLUSION_PAREN.search(location) and not named)


def _is_us_state_token(text: str) -> bool:
    return bool(re.fullmatch(r"([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?", text.strip())) and (
        text.strip()[:2] in US_STATE_CODES
    )


def _part_names_other_verified_city(part: str, iso: str, chosen_city: str) -> bool:
    """True when another comma part or its parenthetical names a different city in `iso`."""
    for group in _PAREN_GROUP.findall(part):
        g_city = verified_city(name_key(group), iso)
        if g_city is not None and g_city != chosen_city:
            return True
    cleaned = _SPACES.sub(" ", _PAREN_GROUP.sub(" ", part)).strip(" \t-–—,:/")
    cleaned = _strip_qualifiers(cleaned)
    if not cleaned:
        return False
    if iso_from_name(cleaned) is not None:
        return False
    if iso == "US" and _is_us_state_token(cleaned):
        return False
    if _ADMIN_UNIT_RE.search(part):
        return False
    other_key = name_key(cleaned)
    if is_admin_region(other_key, iso):
        return False
    other_city = verified_city(other_key, iso)
    return other_city is not None and other_city != chosen_city


def validate_published_city(
    locality: str | None,
    country_iso: str | None,
) -> str | None:
    """Validate an employer-published structured locality (Tier 1) against `country_iso`.

    Rejects country names, region-only subdivisions, metro aliases, admin-unit labels,
    remote/placeholder values, multi-place strings, digits, URLs, and recruiter contacts.
    Returns the canonical English name when verified, or the cleaned employer spelling
    for genuine smaller towns/localities.
    """
    if not isinstance(country_iso, str) or not country_iso.strip():
        return None
    if not isinstance(locality, str) or not locality.strip():
        return None
    iso = country_iso.strip().upper()
    cleaned = clean_short_text(locality)
    if (
        not cleaned
        or CONTACT_REMOVED in cleaned
        or CONTACT_REMOVED_LEGACY in cleaned
        or len(cleaned) > 80
    ):
        return None
    if (
        _HAS_DIGIT.search(cleaned)
        or _URL_RE.search(cleaned)
        or any(sep in cleaned for sep in ",;/|+&")
        or _SPACED_DASH.search(cleaned)
    ):
        return None
    if is_explicitly_multi_or_excluded(cleaned) or _NON_CITY_LOCATION.search(cleaned):
        return None

    if _PAREN_GROUP.search(cleaned):
        groups = _PAREN_GROUP.findall(cleaned)
        for group in groups:
            if _PAREN_MULTI_RE.search(group) or _NON_CITY_LOCATION.search(group):
                return None
            if any(code != iso for code in countries_named(group)):
                return None
        outer = _SPACES.sub(" ", _PAREN_GROUP.sub(" ", cleaned)).strip(" \t-–—,:/")
        if (
            not outer
            or _ADMIN_UNIT_RE.search(outer)
            or _REMOTE.search(outer)
            or _NON_CITY_LOCATION.search(outer)
            or iso_from_name(outer) is not None
        ):
            return None
        matched = verified_city(name_key(outer), iso)
        if matched:
            if any(verified_city(name_key(g), iso) not in (None, matched) for g in groups):
                return None
            return matched
        if all(not _strip_qualifiers(group) for group in groups):
            cleaned = outer
        else:
            return None

    if (
        _REMOTE.search(cleaned)
        or _NON_CITY_LOCATION.search(cleaned)
        or _ADMIN_UNIT_RE.search(cleaned)
    ):
        return None
    stripped = _strip_qualifiers(cleaned)
    if not stripped:
        return None
    if stripped != cleaned:
        if iso_from_name(stripped) is not None:
            return None
        return verified_city(name_key(stripped), iso)

    if iso_from_name(cleaned) is not None:
        return None
    key = name_key(cleaned)
    if len(key) < 2 or key in NON_CITY_ALIASES:
        return None
    matched = verified_city(key, iso)
    if matched:
        return matched
    if is_region_only(key, iso):
        return None
    if _UNVERIFIED_CONJ_RE.search(cleaned) or _DIRECTIONAL_PREFIX_RE.match(cleaned):
        return None
    named = countries_named(cleaned)
    if len(named) > 1 or any(code != iso for code in named):
        return None
    other_iso = place_iso(key)
    if other_iso and other_iso != iso:
        return None
    return cleaned


def read_city(
    location: str | None,
    country_iso: str | None,
    locations: list[str] | None = None,
) -> str | None:
    """Read a verified city from a single-location `location_raw` string (Tier 2).

    Inspects only the single city slot: `parts[1]` for 2-part country-first strings
    ('Jordan, Amman'), otherwise only `parts[0]` ('Abuja (F.c.t.), Federal Capital Territory,
    Nigeria' -> 'Abuja'; 'Afijio, Oyo, Nigeria' -> None). Rejects multi-city strings and
    accepts only verified cities in `country_iso`, returning their canonical English name.
    """
    if not isinstance(country_iso, str) or not country_iso.strip():
        return None
    if not isinstance(location, str) or not location.strip():
        return None
    if isinstance(locations, list):
        non_empty = [loc for loc in locations if isinstance(loc, str) and loc.strip()]
        if len(non_empty) > 1:
            return None
    iso = country_iso.strip().upper()
    location = normalise_location_text(location)
    if any(sep in location for sep in _MULTI_PLACE_SEPS):
        return None
    if is_explicitly_multi_or_excluded(location) or _NON_CITY_LOCATION.search(location):
        return None

    parts = [part.strip() for part in _split_outside_parens(location, ",") if part.strip()]
    if not parts:
        return None
    if len(parts) == 2 and (
        iso_from_name(parts[0]) == iso or iso_from_name(_strip_qualifiers(parts[0])) == iso
    ):
        cand_idx = 1
        candidate = parts[1]
    else:
        cand_idx = 0
        candidate = parts[0]
        if len(parts) == 1 and _SPACED_DASH.search(candidate):
            sides = [side.strip() for side in _SPACED_DASH.split(candidate) if side.strip()]
            if len(sides) != 2:
                return None
            s0_country = (
                iso_from_name(sides[0]) == iso
                or iso_from_name(_strip_qualifiers(sides[0])) == iso
            )
            s1_country = (
                iso_from_name(sides[1]) == iso
                or iso_from_name(_strip_qualifiers(sides[1])) == iso
            )
            s0_qual_only = not _strip_qualifiers(sides[0])
            s1_qual_only = not _strip_qualifiers(sides[1])
            if s0_country and not s1_country:
                candidate = sides[1]
            elif (
                (s1_country or (s1_qual_only and not _REMOTE.search(sides[1])))
                and not s0_country
            ):
                candidate = sides[0]
            elif s0_qual_only and not s1_country and not _REMOTE.search(sides[0]):
                candidate = sides[1]
            else:
                return None

    if _NON_CITY_LOCATION.search(candidate):
        return None
    cand_groups: list[str] = []
    if _PAREN_GROUP.search(candidate):
        cand_groups = _PAREN_GROUP.findall(candidate)
        if any(
            _PAREN_MULTI_RE.search(group) or _NON_CITY_LOCATION.search(group)
            for group in cand_groups
        ):
            return None
        outer = _SPACES.sub(" ", _PAREN_GROUP.sub(" ", candidate)).strip(" \t-–—,:/")
        if not outer or _REMOTE.search(outer) or _ADMIN_UNIT_RE.search(outer):
            return None
        candidate = outer
    if _ADMIN_UNIT_RE.search(candidate):
        return None
    stripped = _strip_qualifiers(candidate)
    if not stripped:
        return None
    if stripped != candidate:
        candidate = stripped
    if iso_from_name(candidate) is not None:
        return None
    city = verified_city(name_key(candidate), iso)
    if city is None:
        return None
    if any(verified_city(name_key(g), iso) not in (None, city) for g in cand_groups):
        return None
    for idx, other in enumerate(parts):
        if idx != cand_idx and _part_names_other_verified_city(other, iso, city):
            return None
    return city


def read_location(location: str | None) -> dict | None:
    """Country, verified city, and remote marker read from a location; None when blank.

    A country is stored only when the location names exactly one. City is populated only
    when the single location slot matches a verified city in that resolved country.
    """
    if not isinstance(location, str) or not location.strip():
        return None
    named = countries_named(location)
    iso = named[0] if len(named) == 1 else None
    return {
        "country": country_name(iso),
        "country_iso": iso,
        "city": read_city(location, iso) if iso else None,
        "is_remote": bool(_REMOTE.search(location)),
    }


# Spelled US state names. Bare "washington" is omitted: in free text it is also D.C.
_US_STATE_NAME_TO_CODE = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington state": "WA",
    "state of washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
    "district of columbia": "DC",
}

_US_POSTAL_TAIL = re.compile(
    r",\s*([A-Za-z]{2})(?:\s+\d{5}(?:-\d{4})?)?(?=\s*(?:,|$))"
)
_US_POSTAL_PREFIX = re.compile(r"^US-([A-Za-z]{2})(?:-|$)", re.I)
_US_POSTAL_ZIP_ONLY = re.compile(r"^([A-Za-z]{2})\s+\d{5}(?:-\d{4})?$")
_US_NAME_SPLIT = re.compile(r",|\s[-–—]\s")


def _us_compact(text: str) -> str:
    collapsed = text.lower().replace(".", " ").replace(",", " ")
    return re.sub(r"\s+", " ", collapsed).strip()


def _is_dc_form(text: str) -> bool:
    """Washington, D.C. and the district's spelled forms. Not the state of Washington."""
    compact = _us_compact(text)
    if compact in {
        "dc",
        "d c",
        "district of columbia",
        "washington dc",
        "washington d c",
    }:
        return True
    return compact.endswith(
        (" district of columbia", " washington dc", " washington d c")
    )


def _postal_code(token: str) -> str | None:
    code = token.upper()
    if code in US_STATE_CODES:
        return code
    return None


def _location_postal(location: str) -> str | None:
    """US-ST prefix or a postal tail. Two different tails stay unresolved."""
    text = location.strip()
    prefix_match = _US_POSTAL_PREFIX.match(text)
    prefix = _postal_code(prefix_match.group(1)) if prefix_match else None
    tails = []
    for match in _US_POSTAL_TAIL.finditer(text):
        code = _postal_code(match.group(1))
        if code:
            tails.append(code)
    # Two tails are two places, even when both name the same state.
    if len(tails) > 1:
        return None
    if prefix and tails and prefix != tails[0]:
        return None
    if tails:
        return tails[0]
    if prefix:
        return prefix
    whole = _postal_code(text) if re.fullmatch(r"[A-Za-z]{2}", text) else None
    if whole:
        return whole
    zipped = _US_POSTAL_ZIP_ONLY.match(text)
    if zipped:
        return _postal_code(zipped.group(1))
    return None


def _location_name(location: str) -> str | None:
    """A spelled state or a D.C. form. City names that contain a state word do not count."""
    if _is_dc_form(location):
        return "DC"
    parts = [
        re.sub(r"\s+", " ", part).strip()
        for part in _US_NAME_SPLIT.split(location.lower().replace(".", " "))
        if part.strip()
    ]
    found: list[str] = []
    for part in parts:
        if part == "washington":
            # Beside another segment this is the state. Alone it is also D.C.
            if len(parts) > 1 and "WA" not in found:
                found.append("WA")
            continue
        code = _US_STATE_NAME_TO_CODE.get(part)
        if code and code not in found:
            found.append(code)
    if len(found) == 1:
        return found[0]
    return None


def _structured_region_code(region: str) -> str | None:
    """A state field the employer published. Bare Washington here is the state, not D.C."""
    if _is_dc_form(region):
        return "DC"
    compact = _us_compact(region)
    if compact in {"washington", "washington state", "state of washington"}:
        return "WA"
    named = _US_STATE_NAME_TO_CODE.get(compact)
    if named:
        return named
    return _location_postal(region)


def read_us_state(
    country_iso: str | None,
    location_raw: str | None,
    structured_region: str | None = None,
    multi_location: bool = False,
) -> tuple[str | None, str | None]:
    """(postal code, basis) for one US place, or (None, None).

    Order: country must already be US; a multi-place job stays empty; an employer
    region wins over a conflicting tail; then a postal tail or US-ST code; then a
    spelled state or D.C. form. Remote with no state named stays empty. Never
    invents a country and never reads an employer, EIN, or organisation state.
    """
    iso = country_iso.strip().upper() if isinstance(country_iso, str) else ""
    if iso != "US":
        return (None, None)
    if multi_location:
        return (None, None)
    if isinstance(location_raw, str) and any(sep in location_raw for sep in ";/|"):
        return (None, None)
    region = structured_region.strip() if isinstance(structured_region, str) else ""
    if region:
        code = _structured_region_code(region)
        if code:
            return (code, "employer_region")
        return (None, None)
    text = location_raw.strip() if isinstance(location_raw, str) else ""
    if not text:
        return (None, None)
    postal = _location_postal(text)
    if postal:
        return (postal, "location_postal")
    named = _location_name(text)
    if named:
        return (named, "location_name")
    return (None, None)


def _plain_text_prefix(html_or_text: str, limit: int = 3000) -> str:
    text = _DESC_BLOCK_TAG.sub("\n", html_or_text)
    text = _DESC_TAG.sub(" ", text)
    return html.unescape(text)[:limit]


def _countries_from_title(title: str) -> list[str]:
    """Read explicit country names or '<US Place>, <ST>' pairs from structured title segments.

    Bare city/subdivision matching is intentionally not run on titles so phrases like
    'Paris Agreement Advisor' or 'Geneva Conventions Officer' never map to a country.
    """
    cleaned = _EXCLUSION_PAREN.sub(" ", title)
    if _MULTI_GLOBAL_CLAUSE.search(cleaned):
        return []
    found: list[str] = []
    for seg in _TITLE_SEGMENTS.split(cleaned):
        seg = seg.strip()
        if not seg:
            continue
        parts = [p.strip() for p in re.split(r"[,/]", seg) if p.strip()]
        has_us = any(_country_isos_for_segment(p) == ["US"] for p in parts)
        index = 0
        while index < len(parts):
            part = parts[index]
            half = _inverted_half(parts[index + 1]) if index + 1 < len(parts) else None
            joined = half and (
                iso_from_name(f"{half} {part}") or iso_from_name(f"{part} ({half})")
            )
            if joined:
                _append_unique(found, [joined])
                index += 2
                continue
            if half and name_key(part) in _AMBIGUOUS_ALONE:
                index += 2
                continue
            if name_key(part) == "georgia" and (
                has_us or (index > 0 and name_key(parts[index - 1]) in GEORGIA_US_CITIES)
            ):
                _append_unique(found, ["US"])
                index += 1
                continue
            iso = iso_from_name(part) or iso_from_name(_strip_qualifiers(part))
            if iso:
                _append_unique(found, [iso])
            elif index > 0:
                code_raw = _strip_qualifiers(part) or part
                pair = us_state_pair_iso(name_key(parts[index - 1]), code_raw)
                if pair:
                    _append_unique(found, [pair])
            index += 1
    return found


def read_location_fallback(
    title: str | None,
    description: str | None = None,
) -> dict | None:
    """Fallback location reader used ONLY when location_raw is blank.

    Checks line-anchored structured location labels in the first 3,000 characters of
    plain-text description, then explicit countries and remote markers in title.
    Never fabricates location_raw or city.
    """
    if isinstance(description, str) and description.strip():
        snippet = _plain_text_prefix(description)
        for match in _DESC_LOCATION_LINE.finditer(snippet):
            candidate = _DESC_SENTENCE_CUT.split(match.group(1), maxsplit=1)[0].strip(" .;,:")
            if not candidate or len(candidate) > 100 or len(candidate.split()) > 12:
                continue
            reading = read_location(candidate)
            if reading and (reading["country_iso"] or reading["is_remote"]):
                return {**reading, "city": None}

    if isinstance(title, str) and title.strip():
        named = _countries_from_title(title)
        iso = named[0] if len(named) == 1 else None
        remote = bool(_TITLE_REMOTE.search(title))
        if iso or remote:
            return {
                "country": country_name(iso),
                "country_iso": iso,
                "city": None,
                "is_remote": remote,
            }
    return None


_JUNK_LOCATION_KEYS = frozenset(
    {
        "other",
        "n/a",
        "na",
        "tbd",
        "unknown",
        "city, country",
        "location",
        "locations",
    }
)


def is_blank_or_junk_location(location_raw: str | None) -> bool:
    """True when location text is empty or a non-place token (not "Other places")."""
    if not isinstance(location_raw, str):
        return True
    text = " ".join(location_raw.strip().lower().split())
    return not text or text in _JUNK_LOCATION_KEYS


def classify_location_scope(
    location_raw: str | None,
    title: str | None = None,
    *,
    is_remote: bool = False,
    country_iso: str | None = None,
) -> str:
    """Classify a job for filters: country, remote, global_roster, other_places, or unlisted.

    Remote is its own bucket (separate from multi-country / global / roster). Place text
    without a trusted country is other_places; blank or junk tokens are unlisted.
    """
    if country_iso:
        return "country"
    text = location_raw.strip() if isinstance(location_raw, str) else ""
    title_text = title.strip() if isinstance(title, str) else ""
    remote_signal = bool(
        is_remote
        or (text and _REMOTE.search(text))
        or (not text and title_text and _TITLE_REMOTE.search(title_text))
    )
    if remote_signal:
        return "remote"
    if text:
        if len(countries_named(text)) >= 2:
            return "global_roster"
        if GLOBAL_LOCATION_RE.search(text):
            return "global_roster"
        if not is_blank_or_junk_location(text):
            return "other_places"
        return "unlisted"
    if title_text and TITLE_GLOBAL_ROSTER_RE.search(title_text):
        return "global_roster"
    return "unlisted"
