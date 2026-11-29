"""Build apps/backend/contracts/places_worldwide.py from pinned Natural Earth 1:10m data.

Run once by a developer, then commit the generated file. The crawl never runs this, and makes no
network request. The script reads the three unextracted .zip archives downloaded to --source;
it checks each file's SHA-256 against the pins below before reading it.

    python scripts/build_location_table.py --source <dir with the three .zip archives>

Rules (see docs/architecture/location-coverage-plan.md, sections 4 to 5):
- a name that belongs to more than one country is listed as ambiguous and never placed;
- only NAME, NAME_EN, and NAMEASCII are read (NAMEALT is intentionally omitted because it contains
  noisy/ambiguous historical and local variants; verified former names live in UNAMBIGUOUS_CITIES);
- short (<=2 char), timezone/code, and generic directional/geographic keys are filtered out so
  phrases like "Remote (EST)", "South East Asia", or "Far North Queensland" are never misplaced;
- a name already curated by hand (UNAMBIGUOUS_CITIES, SUBDIVISIONS) keeps its curated country;
  any disagreement is counted and printed for review;
- countries are the ISO point-of-view file, with the fixes in section 5 of the plan.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "backend"))

from contracts.countries import ALIASES, COUNTRY_NAMES, DISPLAY, name_key  # noqa: E402
from contracts.places import (  # noqa: E402
    AMBIGUOUS_PLACES,
    NON_CITY_ALIASES,
    SUBDIVISIONS,
    UNAMBIGUOUS_CITIES,
    US_PLACES,
)

OUT = ROOT / "apps" / "backend" / "contracts" / "places_worldwide.py"

SOURCES = {
    "populated_places": (
        "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_populated_places.zip",
        "cd149186f03d2603e0410da399b980a4357d0ac32d3a2305a49ed3dffcc41d7b",
        "ne_10m_populated_places/ne_10m_populated_places.dbf",
    ),
    "admin_1": (
        "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_1_states_provinces.zip",
        "efc59726337323058f9446210adc96673179cd344e053666ee3d28cb58ba2b05",
        "ne_10m_admin_1_states_provinces/ne_10m_admin_1_states_provinces.dbf",
    ),
    "admin_0_iso": (
        "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries_iso.zip",
        "9a097f5c5fe0cd2e0f1f120a507f9f8e421c6ff7e20a2e4c8621311081b55453",
        "ne_10m_admin_0_countries_iso/ne_10m_admin_0_countries_iso.dbf",
    ),
}

# Section 5 of the plan: country codes the ISO file does not give directly.
TERRITORY_FIXES = {
    "CN-TW": "TW",
    "FR-971": "GP",
    "FR-972": "MQ",
    "FR-973": "GF",
    "FR-974": "RE",
    "FR-976": "YT",
}
EXTRA_CODES = {"XK": "Kosovo"}  # not in the ISO file; added by hand

# Short (3-char) keys that collide with common English/French/Spanish words, timezones, or codes.
# All keys of length <= 2 are also rejected unconditionally.
UNSAFE_SHORT_KEYS: frozenset[str] = frozenset({
    "bar", "bay", "bst", "cat", "cdt", "cet", "cst", "eat", "edo", "edt", "est",
    "gmt", "imo", "ist", "jst", "k.p", "kst", "lac", "leo", "lot", "man", "mdt",
    "mon", "mst", "nan", "oro", "pdt", "pst", "sal", "san", "sat", "uri", "utc",
    "van", "var", "wat",
})

# If every alphabetic word in a Natural Earth name is in this set, the name is too generic to
# place on its own (e.g. "South East", "Far North", "Upper West", "City", "Gulf", "Delta").
GENERIC_GEO_WORDS: frozenset[str] = frozenset({
    "admin", "administrative", "al", "and", "area", "autonomous", "bay", "big", "border",
    "capital", "center", "central", "centre", "centro", "circle", "city", "coast", "commune",
    "county", "de", "del", "delta", "department", "des", "desert", "district", "division",
    "down", "du", "east", "eastern", "edo", "el", "est", "este", "far", "federal", "forest",
    "fort", "front", "grand", "great", "greater", "gulf", "high", "highlands", "imo", "inner",
    "island", "islands", "la", "lake", "lakes", "le", "les", "little", "low", "lower", "lowlands",
    "meridional", "metro", "metropolitan", "middle", "midwest", "mount", "mountain", "mountains",
    "municipality", "national", "new", "nord", "norte", "north", "northeast", "northern",
    "northwest", "occidental", "oeste", "of", "old", "oriental", "ouest", "outer", "parish",
    "plain", "plains", "port", "prefecture", "province", "region", "river", "rural", "saint",
    "sea", "sector", "septentrional", "south", "southeast", "southern", "southwest", "special",
    "state", "sud", "sur", "territory", "the", "town", "upper", "urban", "valley", "village",
    "west", "western", "zone",
})

_ALPHA_RE = re.compile(r"[a-z]+")
_DOTTED_INITIALISM_RE = re.compile(r"^[a-z](?:\.[a-z])+\.?$")
_SKIP_CITY_FEATURES: frozenset[str] = frozenset({"Historic place", "Scientific station"})
# If a populated place shares its name with an admin-1 region of the same country (e.g.
# Virginia, MN vs Virginia state), include it in WORLD_CITIES_BY_COUNTRY only if it is a
# capital, a world city, or has at least this population.
_SAME_COUNTRY_REGION_MIN_POP = 100_000
_ADMIN_UNIT_RE = re.compile(
    r"\b(?:state|province|region|district|county|counties|department|departement"
    r"|governorate|prefecture|oblast|canton|territory|territories|shire"
    r"|municipality|commune|zone|division|sub[- ]?county|lga|ward|parish)\b",
    re.IGNORECASE,
)


def _clean_display(text: str) -> str:
    return " ".join(text.split())


def _clean_city_display(place: dict[str, str], country_names: set[str]) -> str:
    """First clean display name in (NAME_EN, NAME, NAMEASCII) that is not a country/admin unit."""
    for raw in (place["NAME_EN"], place["NAME"], place["NAMEASCII"]):
        cand = _clean_display(raw)
        if not cand:
            continue
        k = name_key(cand)
        if not k or k in country_names or _ADMIN_UNIT_RE.search(cand):
            continue
        return cand
    return ""


def _pop_int(value: str) -> int:
    try:
        return int(float(value or 0))
    except ValueError:
        return 0


def is_unsafe_world_key(key: str) -> bool:
    """True when a Natural Earth key is too short, dotted-initialism, or generic to place alone."""
    if len(key) <= 2 or key in UNSAFE_SHORT_KEYS or _DOTTED_INITIALISM_RE.match(key):
        return True
    words = _ALPHA_RE.findall(key)
    return bool(words) and all(w in GENERIC_GEO_WORDS for w in words)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_dbf(data: bytes, wanted: list[str]) -> list[dict[str, str]]:
    n_records, header_len, rec_len = struct.unpack("<IHH", data[4:12])
    fields: list[tuple[str, int]] = []
    pos = 32
    while data[pos] != 0x0D:
        raw = data[pos:pos + 32]
        fields.append((raw[:11].split(b"\x00")[0].decode("ascii", "replace"), raw[16]))
        pos += 32
    offsets: dict[str, tuple[int, int]] = {}
    off = 1
    for name, flen in fields:
        offsets[name] = (off, flen)
        off += flen
    rows = []
    p = header_len
    for _ in range(n_records):
        rec = data[p:p + rec_len]
        p += rec_len
        if rec[:1] == b"*":
            continue
        row = {}
        for w in wanted:
            if w in offsets:
                o, flen = offsets[w]
                row[w] = rec[o:o + flen].decode("utf-8", "replace").replace("\x00", "").strip()
        rows.append(row)
    return rows


def load(source: Path, key: str) -> bytes:
    url, expected, member = SOURCES[key]
    import zipfile

    archive = source / url.rsplit("/", 1)[1]
    member = member.rsplit("/", 1)[1]
    if not archive.exists():
        raise SystemExit(f"missing {archive}; download {url}")
    actual = sha256(archive)
    if actual != expected:
        raise SystemExit(f"checksum mismatch for {archive.name}: {actual} != {expected}")
    with zipfile.ZipFile(archive) as zf:
        return zf.read(member)


def country_map(rows: list[dict[str, str]]) -> dict[str, str]:
    """Natural Earth's country file keyed by the ISO-2 code it uses (after the fixes)."""
    out: dict[str, str] = {}
    for r in rows:
        code = r["ISO_A2"]
        if code in ("", "-99"):
            code = r.get("ISO_A2_EH", "")
        code = TERRITORY_FIXES.get(code, code)
        if code and code != "-99":
            out[code] = code
    for code in EXTRA_CODES:
        out[code] = code
    return out


def add(index: dict[str, set[str]], names: list[str], iso: str) -> None:
    for name in names:
        key = name_key(name) if name else ""
        if key:
            index[key].add(iso)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument(
        "--audit", type=Path, default=None, help="write the spelling audit list here"
    )
    args = parser.parse_args()

    countries = country_map(read_dbf(load(args.source, "admin_0_iso"), ["ISO_A2", "ISO_A2_EH"]))
    known = set(COUNTRY_NAMES) & set(countries)
    places = read_dbf(
        load(args.source, "populated_places"),
        ["NAME", "NAMEASCII", "NAME_EN", "ISO_A2", "FEATURECLA", "POP_MAX", "WORLDCITY"],
    )
    regions = read_dbf(load(args.source, "admin_1"), ["name", "name_en", "iso_a2"])

    city_index: dict[str, set[str]] = defaultdict(set)
    capital_index: dict[str, set[str]] = defaultdict(set)
    skipped_no_country = 0
    towns = 0
    for p in places:
        iso = TERRITORY_FIXES.get(p["ISO_A2"], p["ISO_A2"])
        if iso not in known:
            skipped_no_country += 1
            continue
        # Every populated place counts for ambiguity. Only capitals are placed on their own;
        # other towns need a country or region in the text, which already gives the country,
        # so they are not emitted (decision of 29 November 2026).
        add(city_index, [p["NAME"], p["NAME_EN"], p["NAMEASCII"]], iso)
        if "capital" in p["FEATURECLA"].lower():
            add(capital_index, [p["NAME"], p["NAME_EN"], p["NAMEASCII"]], iso)
        else:
            towns += 1

    region_index: dict[str, set[str]] = defaultdict(set)
    skipped_regions = 0
    for r in regions:
        iso = TERRITORY_FIXES.get(r["iso_a2"], r["iso_a2"])
        if iso not in known:
            skipped_regions += 1
            continue
        add(region_index, [r["name"], r["name_en"]], iso)

    # Curated tables consulted by place_iso() only (US_PLACES is intentionally excluded because
    # place_iso() does not consult US_PLACES; merging it would suppress US state capitals).
    curated = {**SUBDIVISIONS, **UNAMBIGUOUS_CITIES}

    ambiguous: set[str] = set(AMBIGUOUS_PLACES)
    # A country name (or alias or display name) is never a place: "Georgia" is a country, and also
    # a US state. Listing it as ambiguous leaves it to the country rules.
    country_names = {name_key(n) for n in COUNTRY_NAMES.values()}
    country_names |= {name_key(n) for n in DISPLAY.values()}
    country_names |= {name_key(n) for n in ALIASES}
    conflicts: list[tuple[str, str, str]] = []
    filtered_unsafe = 0
    cities: dict[str, str] = {}
    regions_out: dict[str, str] = {}

    all_keys = set(city_index) | set(region_index)
    for key in sorted(all_keys):
        isos = city_index.get(key, set()) | region_index.get(key, set())
        if key in ambiguous:
            continue
        if key in country_names:
            ambiguous.add(key)
            continue
        if len(isos) > 1:
            ambiguous.add(key)
            continue
        iso = next(iter(isos))
        if key in curated:
            if curated[key] != iso:
                conflicts.append((key, curated[key], iso))
            continue
        if is_unsafe_world_key(key):
            ambiguous.add(key)
            filtered_unsafe += 1
            continue
        if key in capital_index:
            cities[key] = iso
        elif key in region_index:
            regions_out[key] = iso

    # A name listed as a region in one country and a city in another is ambiguous (handled above
    # because both indexes feed the same set). Keep the ambiguous list free of curated names.
    ambiguous -= set(curated)

    # Spelling audit: a curated name that Natural Earth does not list under the same country.
    # Each one is either a spelling Natural Earth writes differently (Berne/Bern) or a place it
    # does not include. Printed and written for review; nothing is changed by it.
    audit: list[tuple[str, str]] = []
    for key, iso in sorted(curated.items()):
        if iso not in city_index.get(key, set()) | region_index.get(key, set()):
            audit.append((key, iso))

    # Build country-scoped city lookup (WORLD_CITIES_BY_COUNTRY) and region-only guard
    # (WORLD_REGIONS_ONLY_BY_COUNTRY) for centralised city extraction (amended W-37).
    regions_by_iso: dict[str, set[str]] = defaultdict(set)
    for r in regions:
        iso = TERRITORY_FIXES.get(r["iso_a2"], r["iso_a2"])
        if iso not in known:
            continue
        for raw_name in (r["name"], r["name_en"]):
            k = name_key(raw_name) if raw_name else ""
            if k:
                regions_by_iso[iso].add(k)
    for k, iso in SUBDIVISIONS.items():
        if iso in known:
            regions_by_iso[iso].add(k)

    ranked_places = sorted(
        places,
        key=lambda p: (
            0 if "capital" in p["FEATURECLA"].lower() else 1,
            -_pop_int(p["POP_MAX"]),
            _clean_display(p["NAME_EN"] or p["NAME"] or p["NAMEASCII"]),
        ),
    )
    cities_by_country: dict[str, dict[str, str]] = defaultdict(dict)
    for p in ranked_places:
        if p["FEATURECLA"] in _SKIP_CITY_FEATURES:
            continue
        iso = TERRITORY_FIXES.get(p["ISO_A2"], p["ISO_A2"])
        if iso not in known:
            continue
        disp = _clean_city_display(p, country_names)
        if not disp:
            continue
        is_cap = "capital" in p["FEATURECLA"].lower()
        is_wc = p["WORLDCITY"] in ("1", "1.0")
        pop = _pop_int(p["POP_MAX"])
        iso_regions = regions_by_iso.get(iso, set())
        for raw_name in (p["NAME_EN"], p["NAME"], p["NAMEASCII"]):
            k = name_key(raw_name) if raw_name else ""
            if not k or k in country_names or is_unsafe_world_key(k) or _ADMIN_UNIT_RE.search(k):
                continue
            if k in iso_regions and not (is_cap or is_wc or pop >= _SAME_COUNTRY_REGION_MIN_POP):
                continue
            if k not in cities_by_country[iso]:
                cities_by_country[iso][k] = disp

    regions_only_by_country: dict[str, set[str]] = {}
    us_city_places = US_PLACES - NON_CITY_ALIASES
    for iso, rkeys in sorted(regions_by_iso.items()):
        iso_cities = cities_by_country.get(iso, {})
        only = {
            k
            for k in rkeys
            if k not in iso_cities
            and k not in country_names
            and UNAMBIGUOUS_CITIES.get(k) != iso
            and not (iso == "US" and k in us_city_places)
        }
        if only:
            regions_only_by_country[iso] = only

    total_country_cities = sum(len(v) for v in cities_by_country.values())
    total_regions_only = sum(len(v) for v in regions_only_by_country.values())

    header = [
        '"""Generated by scripts/build_location_table.py. Do not edit by hand.',
        "",
        "Source: Natural Earth 1:10m, version 5.1.x (public domain). Files and SHA-256 pins:",
    ]
    for key, (url, sha, _member) in SOURCES.items():
        header.append(f"  {key}: {url.rsplit('/', 1)[1]}")
        header.append(f"    sha256={sha}")
    header += [
        f"Counts: capitals {len(cities)}, regions {len(regions_out)}, ambiguous {len(ambiguous)}.",
        (
            f"Country-scoped: cities {total_country_cities} ({len(cities_by_country)} countries), "
            f"regions_only {total_regions_only} ({len(regions_only_by_country)} countries)."
        ),
        f"Towns not emitted for bare country lookup: {towns}.",
        f"Filtered generic/short keys: {filtered_unsafe}.",
        f"Skipped (no usable country): places {skipped_no_country}, regions {skipped_regions}.",
        f"Curated disagreements (curated kept): {len(conflicts)}.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
    ]

    def dump(name: str, mapping: dict[str, str]) -> list[str]:
        lines = [f"{name}: dict[str, str] = {{"]
        lines += [f"    {k!r}: {v!r}," for k, v in sorted(mapping.items())]
        lines.append("}")
        return lines

    def dump_nested(name: str, mapping: dict[str, dict[str, str]]) -> list[str]:
        lines = [f"{name}: dict[str, dict[str, str]] = {{"]
        for iso in sorted(mapping):
            lines.append(f"    {iso!r}: {{")
            for k, disp in sorted(mapping[iso].items()):
                lines.append(f"        {k!r}: {disp!r},")
            lines.append("    },")
        lines.append("}")
        return lines

    def dump_nested_set(name: str, mapping: dict[str, set[str]]) -> list[str]:
        lines = [f"{name}: dict[str, frozenset[str]] = {{"]
        for iso in sorted(mapping):
            lines.append(f"    {iso!r}: frozenset({{")
            for k in sorted(mapping[iso]):
                lines.append(f"        {k!r},")
            lines.append("    }),")
        lines.append("}")
        return lines

    body = header
    body += dump("WORLD_CAPITALS", cities) + [""]
    body += dump("WORLD_REGIONS", regions_out) + [""]
    body += ["WORLD_AMBIGUOUS: frozenset[str] = frozenset({"]
    body += [f"    {k!r}," for k in sorted(ambiguous)]
    body += ["})", ""]
    body += dump_nested("WORLD_CITIES_BY_COUNTRY", cities_by_country) + [""]
    body += dump_nested_set("WORLD_REGIONS_ONLY_BY_COUNTRY", regions_only_by_country) + [""]
    args.out.write_bytes(("\n".join(body)).encode("utf-8"))

    print(f"wrote {args.out}")
    print(
        f"capitals {len(cities)} | regions {len(regions_out)} | ambiguous {len(ambiguous)} "
        f"| filtered {filtered_unsafe} | towns not emitted {towns} "
        f"| cities_by_country {total_country_cities} | regions_only {total_regions_only}"
    )
    print(
        f"skipped (no usable country) places={skipped_no_country} regions={skipped_regions} "
        f"| curated disagreements {len(conflicts)}"
    )
    print(f"spelling audit: {len(audit)} curated names not listed under their country")
    for key, have, got in conflicts[:25]:
        print(f"  curated {key!r}: {have} kept, Natural Earth says {got}")
    if args.audit:
        lines = [f"{key}\t{iso}" for key, iso in audit]
        args.audit.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"wrote audit {args.audit}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
