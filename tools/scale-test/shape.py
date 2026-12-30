"""Aggregate shape of production's open catalogue, read on 30 December 2026 (read-only).

Counts, shares and percentiles only. No title, description, organisation name or per-job row.
"""

READ_ON = "2026-12-30"
PROD_OPEN = 2383
PROD_SOURCES = 118
# Rows in jobs that are not open (expired, or active past their deadline), per open job.
CLOSED_PER_OPEN = 1.517
CLOSED_WITH_DESC = 0.61

# Open jobs per source, largest first, without names.
SOURCE_SIZES = (
    427, 200, 129, 119, 83, 76, 63, 55, 53, 51, 45, 42, 41, 38, 37, 34, 32, 32, 29, 28, 27, 26,
    24, 24, 23, 22, 19, 19, 19, 18, 17, 17, 17, 16, 16, 14, 13, 13, 13, 13, 13, 13, 13, 13, 12,
    12, 11, 11, 11, 11, 10, 10, 10, 10, 9, 8, 8, 8, 7, 7, 7, 7, 6, 6, 6, 6, 6, 5, 5, 5, 5, 5, 5,
    5, 5, 5, 4, 4, 4, 4, 4, 4, 4, 4, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 2, 2, 2, 2, 2,
    2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
)

DESC_EMPTY = 0.102
DESC_MEAN = 5757.03
DESC_MEDIAN = 6007
# (quantile, characters) of the non-empty descriptions.
DESC_QUANTILES = (
    (0, 292), (0.01, 310), (0.05, 327), (0.1, 370), (0.2, 746), (0.25, 3617), (0.3, 4588),
    (0.4, 5590), (0.5, 6341), (0.6, 7204), (0.7, 8465), (0.75, 9100), (0.8, 9886), (0.9, 11952),
    (0.95, 13855), (0.99, 17968), (1, 19997),
)
DESC_WIDE_SHARE = 0.797  # holds a character above U+00FF
TEXT_ZLIB_RATIO = 0.425
TEXT_UNIQUE_RATIO = 0.453
TEXT_WORDS_PER_KCHAR = 140.7
TEXT_CHARS_PER_LINE = 75.0
TEXT_VOCAB_300 = 11889

TITLE_MEAN = 45.54
TITLE_DISTINCT = 0.889
TITLE_VOCAB = 2306
TITLE_NONASCII = 0.0659
TITLE_QUANTILES = (
    (0, 6), (0.01, 11), (0.05, 16), (0.1, 19), (0.2, 25), (0.25, 27), (0.3, 29), (0.4, 33),
    (0.5, 37), (0.6, 43), (0.7, 49), (0.75, 53), (0.8, 59), (0.9, 81), (0.95, 107), (0.99, 164),
    (1, 255),
)
LOC_DISTINCT = 0.321
LOC_MEAN = 20.27
URL_MEAN = 75.34
URL_QUANTILES = (
    (0, 30), (0.1, 50), (0.25, 58), (0.5, 62), (0.75, 84), (0.9, 121), (0.99, 199), (1, 260),
)
ORG_MEAN = 21.07

COUNTRIES = (
    ("US", 752), ("", 309), ("GB", 120), ("CH", 70), ("KE", 62), ("CD", 48), ("CA", 43),
    ("ET", 42), ("TH", 39), ("FR", 38), ("MX", 31), ("DE", 31), ("PS", 25), ("NG", 25),
    ("CO", 24), ("IN", 24), ("JO", 22), ("UG", 21), ("BE", 20), ("NL", 20), ("ES", 19),
    ("HT", 19), ("EG", 18), ("ZM", 18), ("SN", 16), ("UA", 16), ("MZ", 16), ("EU", 14),
    ("CU", 13), ("AT", 13), ("IT", 12), ("PE", 12), ("VN", 12), ("SY", 12), ("RW", 12),
    ("BR", 11), ("BG", 11), ("LB", 11), ("SD", 11), ("SE", 11), ("CM", 11), ("FI", 10),
    ("TZ", 10), ("YE", 10), ("HU", 10), ("AF", 10), ("BJ", 9), ("ID", 9), ("CN", 9), ("TD", 8),
    ("HN", 8), ("DK", 8), ("SO", 8), ("SS", 8), ("MY", 7), ("ML", 7), ("VE", 7), ("LA", 7),
    ("PA", 7), ("CF", 7), ("PH", 6), ("NP", 6), ("JP", 6), ("TN", 6), ("LR", 6), ("KH", 6),
    ("DZ", 6), ("BD", 5), ("HK", 5), ("LK", 5), ("PK", 5), ("MG", 5), ("AE", 5), ("BI", 4),
    ("GN", 4), ("IQ", 4), ("GH", 3), ("SL", 3), ("MM", 3), ("FJ", 3), ("SA", 3), ("TR", 3),
    ("MA", 3), ("CI", 3), ("GT", 3), ("SV", 3), ("KR", 3), ("CL", 2), ("TW", 2), ("PG", 2),
    ("CR", 2), ("SG", 2), ("NI", 2), ("EC", 2), ("SB", 2), ("GW", 2), ("AU", 2), ("JM", 2),
    ("GR", 2), ("XK", 2), ("GM", 2), ("IL", 1), ("UZ", 1), ("RU", 1), ("IR", 1), ("LY", 1),
    ("BO", 1), ("LS", 1), ("GE", 1), ("MW", 1), ("AR", 1), ("KG", 1), ("TG", 1), ("KZ", 1),
    ("LC", 1), ("AM", 1), ("CG", 1), ("GA", 1), ("BT", 1), ("ZA", 1), ("BY", 1), ("AL", 1),
    ("DO", 1), ("HR", 1), ("BA", 1), ("IE", 1),
)
US_STATES = (
    ("", 384), ("CA", 136), ("NY", 67), ("DC", 56), ("PA", 19), ("AR", 11), ("TX", 11),
    ("HI", 8), ("MD", 8), ("IL", 7), ("FL", 5), ("MO", 4), ("MN", 4), ("NC", 4), ("WA", 4),
    ("MI", 3), ("AZ", 3), ("WV", 3), ("SD", 2), ("WI", 2), ("ID", 2), ("VA", 2), ("UT", 1),
    ("NJ", 1), ("TN", 1), ("RI", 1), ("KS", 1), ("NV", 1), ("LA", 1),
)
NO_COUNTRY_KINDS = (
    ("blank", 3), ("multi", 35), ("other", 203), ("remote", 68),
)

REMOTE_SHARE = 0.3231
DEADLINE_SHARE = 0.384
DEADLINE_DAYS = (
    (0, 0), (0.01, 0), (0.05, 0), (0.1, 1), (0.2, 2), (0.25, 4), (0.3, 4), (0.4, 6), (0.5, 7),
    (0.6, 11), (0.7, 12), (0.75, 15), (0.8, 18), (0.9, 33), (0.95, 76), (0.99, 365), (1, 733),
)
SEEN_DAYS = (
    (0, 0.0), (0.1, 0.14), (0.25, 0.2), (0.5, 1.04), (0.75, 2.13), (0.9, 2.94), (0.95, 3.41),
    (0.99, 12.6), (1, 29.23),
)

# Jobs by sources.org_type. The two largest sources are the UN ones.
ORG_TYPES = (
    ("ingo", 1291), ("un", 627), ("", 269), ("foundation", 196),
)
ORG_TYPE_SOURCES = (
    ("ingo", 90), ("foundation", 14), ("", 12), ("un", 2),
)
DEADLINE_BY_TYPE = {'ingo': 0.18, 'un': 1.0, '': 0.2, 'foundation': 0.0}
EIN_SHARE = 0.3563

CONTRACT_TYPES = (
    ("", 1592), ("Full-time", 149), ("Fixed Term Appointment", 105), ("Full-Time", 74),
    ("Consultant", 55), ("Temporary Appointment", 51), ("Contract", 38),
    ("Full-Time - Fixed Term Contract", 34), ("Regular, Full-time", 23), ("Permanent", 19),
    ("Full Time Non-Exempt", 15), ("Temporary", 11), ("FULL_TIME", 11),
    ("Full Time Exempt", 11), ("Internship", 10), ("Max term contract", 9), ("Indefinite", 9),
    ("Regular or Limited Full-Time - 40 hours per week", 8),
    ("Indefinite Contract (Permanent)", 8), ("Full Time (Non Exempt)", 8), ("Part-time", 8),
    ("Indefinite.", 8),
)
LANGUAGES = (
    ("en", 2265), ("fr", 84), ("es", 28), ("pt", 4), ("de", 2),
)
NULL_DIGEST_SHARE = 0.9891
ROLLING_PREFILTER_SHARE = 0.0546

# Derived facts in production's saved title-facts cache (counts over PROD_OPEN jobs).
FACTS_JSON_BYTES = 1196
FACTS = {
    "contract": (
    ("", 1408), ("Fixed term", 345), ("Consultancy", 326), ("Internship", 162),
    ("Temporary", 98), ("Fellowship", 44),
),
    "level": (
    ("", 1590), ("Senior", 254), ("Entry", 233), ("Leadership", 207), ("Mid-career", 67),
    ("Support staff", 32),
),
    "openTo": (
    ("", 2175), ("Nationals", 132), ("International", 76),
),
    "modality": (
    ("", 1613), ("Remote", 417), ("Hybrid", 240), ("Remote / Hybrid", 67),
    ("Home-based / Hybrid", 20), ("Home-based", 17), ("Remote / Home-based", 9),
),
    "sector_provenance": (
    ("org", 1492), ("job", 891),
),
    "rolling": (
    ("False", 2343), ("True", 40),
),
    "sectors": (
    ("Humanitarian", 976), ("Peace & governance", 728), ("Education", 470),
    ("Economic opportunity", 452), ("Protection", 394), ("Health", 379),
    ("Food & agriculture", 298), ("Climate & nature", 274), ("Evidence & learning", 178),
    ("WASH & water", 47),
),
    "functions": (
    ("Finance", 91), ("Communications", 86), ("Programme management", 69), ("IT", 68),
    ("Partnerships", 65), ("Fundraising", 56), ("HR", 45), ("Logistics/Supply", 43),
    ("Legal", 38), ("M&E", 20),
),
    "roles": (
    ("Finance, Accounting & Audit", 102), ("Communications & Advocacy", 95),
    ("HR, Admin & Ops", 92), ("Grants / Partnerships / Fundraising", 79),
    ("IT / Digital / Systems", 70), ("Logistics, Supply Chain & Procurement", 43),
    ("Talent pool / Roster", 37), ("Legal / Compliance / Donor Compliance", 23),
    ("Hospitality / Retail / Driver", 22), ("Interpreter / Language support", 11),
    ("Security & Safety", 6), ("Customer success / commercial ops", 1),
),
}
FACTS_GRADE = 0.07
FACTS_DURATION = 0.039
FACTS_AVG = {"sectors": 1.76, "sdgs": 1.56, "functions": 0.24,
             "roles": 0.24, "sector_job": 0.55, "sector_org": 2.52}

# Jobs changed in one 5-minute window with any change, last 7 days (crawl_logs).
CHANGE_BATCH = {"median": 3, "mean": 4.4, "p90": 10, "p99": 37, "max": 84}
