"""Deterministic deadline and rolling-window extraction from job description text.

No network, no database, no dateparser. Used in the crawl and simulation pipeline to
fill a blank structured deadline from description text, or to shorten a structured
deadline when the description's labeled date is earlier (applicant-safer), and by
title_facts for rolling/open-until-filled detection.
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta
from typing import Optional, Tuple

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

_READ_LIMIT = 80_000
_MAX_FUTURE_DAYS = 730
_YEAR_ROLLOVER_GRACE_DAYS = 30
_POSTED_BEFORE_GRACE_DAYS = 7

_DROPPED_TAGS = frozenset({
    "script", "style", "noscript", "template", "iframe", "object", "embed", "svg", "head",
})
_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt", "figcaption",
    "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main",
    "nav", "ol", "p", "pre", "section", "table", "tbody", "td", "th", "thead", "tr", "ul",
})
_MARKUP_RE = re.compile(
    r"</?(?:p|br|div|li|ul|ol|strong|b|em|span|h[1-6]|table|tr|td|a)\b[^>]*>", re.I
)
_DASH_TRANS = str.maketrans({
    "\u00a0": " ",
    "\u2009": " ",
    "\u202f": " ",
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u2018": "'",
    "\u2019": "'",
})

_MONTHS: dict[str, int] = {
    # English
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
    # French (accented and unaccented)
    "janvier": 1, "janv": 1,
    "février": 2, "fevrier": 2, "févr": 2, "fevr": 2,
    "mars": 3,
    "avril": 4, "avr": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7, "juil": 7,
    "août": 8, "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "décembre": 12, "decembre": 12,
    # German
    "januar": 1,
    "februar": 2,
    "märz": 3, "maerz": 3, "marz": 3,
    "juni": 6,
    "juli": 7,
    "oktober": 10, "okt": 10,
    "dezember": 12, "dez": 12,
    # Spanish
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9, "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
    # Portuguese
    "janeiro": 1,
    "fevereiro": 2,
    "março": 3, "marco": 3,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}

# Longest month tokens first so "september" matches before "sept" / "sep".
_MONTH_ALT = "|".join(
    re.escape(name) for name in sorted(_MONTHS, key=len, reverse=True)
)

_WEEKDAY_PREFIX = re.compile(
    r"^(?:(?:mon|tue(?:s)?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?"
    r"|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche"
    r"|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag"
    r"|lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo"
    r")\.?,?\s+",
    re.I,
)

# Date patterns — accept explicit 4-digit years and safe trailing 2-digit years (20xx).
_TWO_DIGIT_UNIT_GUARD = (
    r"(?!\s*(?:hours?|hrs?|days?|weeks?|months?|years?|%|am\b|pm\b|:))"
)
_YEAR_WORD = rf"(?:(?:19|20)\d{{2}}|'?\d{{2}}{_TWO_DIGIT_UNIT_GUARD})(?!\d)"
_YEAR_DELIM = r"(?:(?:19|20)\d{2}|\d{2})(?!\d)"

_DATE_ISO = re.compile(r"(?<!\d)((?:19|20)\d{2})-(\d{2})-(\d{2})(?!\d)")
_DATE_DMY_WORD = re.compile(
    rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th|er|e|ème|eme)?\.?\s+"
    rf"(?:of\s+|de\s+)?({_MONTH_ALT})\.?,?\s+(?:de\s+)?({_YEAR_WORD})",
    re.I,
)
_DATE_MDY_WORD = re.compile(
    rf"(?<![A-Za-zÀ-ÿ])({_MONTH_ALT})\.?\s+"
    rf"(\d{{1,2}})(?:st|nd|rd|th)?,?\s+({_YEAR_WORD})",
    re.I,
)
_DATE_HYPHEN_WORD = re.compile(
    rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?[-/]({_MONTH_ALT})[-/]({_YEAR_DELIM})",
    re.I,
)
_DATE_DOTTED_DMY = re.compile(
    rf"(?<!\d)(\d{{1,2}})\.(\d{{1,2}})\.({_YEAR_DELIM})"
)
_DATE_NUMERIC = re.compile(
    rf"(?<!\d)(\d{{1,2}})[/-](\d{{1,2}})[/-]({_YEAR_DELIM})"
)
# Fast pre-check before BeautifulSoup: every valid date has a 4-digit year, a
# delimited numeric/hyphen date tail, or a month name.
_HAS_DATE_SIGNAL_RE = re.compile(
    rf"(?<!\d)(?:19|20)\d{{2}}(?!\d)|(?<!\d)\d{{1,2}}[./-]\d{{1,2}}[./-]\d{{2}}(?!\d)"
    rf"|(?:{_MONTH_ALT})\b",
    re.I,
)

# Explicit non-date markers immediately after a deadline label (prevents grabbing
# "first selection will take place by 15 May 2025" after "Open until filled").
_LABEL_NON_DATE_PREFIX = re.compile(
    r"^\s*(?:open\s+until\s+filled|open\s+until\b|until\s+filled|rolling\b"
    r"|applications?\s+(?:will\s+be|are)\s+reviewed\s+on\s+a\s+rolling"
    r"|ouverte?\s+jusqu['']?à|ongoing\b|continuous\b|tba\b|tbd\b|n/?a\b|none\b)",
    re.I,
)

# Boundary where another field starts on the same line after a deadline label.
_NEXT_FIELD_BOUNDARY = re.compile(
    r"\b(?:desired\s+start\s+date|start(?:ing)?\s+date|d[eé]but\s+de\s+stage|"
    r"date\s+de\s+(?:d[eé]but|commencement)|location|duty\s+station|"
    r"annual\s+salary|salary|contract(?:\s+type)?|duration|supervision|"
    r"first\s+selection)\s*[:\-]",
    re.I,
)

# Negative-context guard for non-application dates (contract/project end, start dates, etc.).
_NEGATIVE_CONTEXT_RE = re.compile(
    r"(?:contract\s+end|grant\s+agreement|limited[- ]term|project\s+end|"
    r"anticipated\s+end|cl[oô]ture\s+du\s+projet|cl[oô]ture\s+des\s+cas|"
    r"cl[oô]ture\s+(?:comptable|d['']?audit|des\s+activit[eé]s|des\s+recommandations)|"
    r"start(?:ing)?\s+date|desired\s+start|date\s+de\s+(?:d[eé]but|commencement)|"
    r"d[eé]but\s+de\s+stage|will\s+start|will\s+commence|assignment\s+will\s+commence|"
    r"plans?\s+to\s+spin\s+out|first\s+selection\s+will\s+take\s+place|"
    r"arr[eê]t[eé]\s+n|ordonnance\s+minist[eé]rielle|procurement\s+framework|"
    r"\bupdated\s*:|\blast\s+updated\s*:|\bposted\s*:|\bduration\s*:)",
    re.I,
)

# Tier 1: explicit deadline labels (same line or standalone heading followed by next line).
_TIER1_LABEL_RE = re.compile(
    r"(?<![A-Za-zÀ-ÿ])(?:"
    r"closing\s+date"
    r"|priority\s+application\s+deadline"
    r"|application\s+deadline"
    r"|submission\s+deadline"
    r"|deadline\s+for\s+(?:submitting\s+)?applications?"
    r"|deadline\s+for\s+submissions?"
    r"|deadline\s+to\s+(?:apply|submit\s+applications?)"
    r"|apply\s+by"
    r"|last\s+date\s+(?:to\s+apply|for\s+(?:submitting\s+)?applications?)"
    r"|valid\s+through"
    r"|date\s+limite\s+(?:de\s+soumission|de\s+candidatures?|de\s+d[eé]p[oô]t|d['']?envoi)"
    r"|d[eé]lais?\s+limite\s+de\s+soumission"
    r"|date\s+limite\s+et\s+lieu\s+de\s+remise\s+des\s+candidatures"
    r"|date\s+limite"
    r"|date\s+de\s+soumission"
    r"|date\s+de\s+cl[oô]ture(?:\s+de\s+l['']?annonce|\s+des\s+candidatures)?"
    r"|bewerbungsschluss"
    r"|bewerbungsfrist"
    # "Fecha límite", "… de postulación", "… para postulaciones/solicitudes/candidaturas"
    r"|fecha\s+l[ií]mite(?:\s+(?:de|para)\s+(?:postulaci[oó]n(?:es)?|solicitud(?:es)?|"
    r"presentaci[oó]n(?:es)?|candidaturas?))?"
    r"|plazo\s+de\s+solicitud"
    r"|prazo\s+de\s+candidatura"
    r"|deadline"
    r")(?:\s*[:\-]+|\s+(?:is|ist(?:\s+der)?|endet\s+am)\b)",
    re.I,
)

# Standalone heading line (e.g. "Deadline for Submission" on its own line, date on next line).
_STANDALONE_HEADING_RE = re.compile(
    r"^(?:closing\s+date|application\s+deadline|submission\s+deadline|"
    r"deadline\s+for\s+(?:submitting\s+)?(?:applications?|submissions?)|"
    r"date\s+limite(?:\s+de\s+(?:soumission|candidatures?))?|"
    r"date\s+limite\s+et\s+lieu\s+de\s+remise\s+des\s+candidatures|"
    r"fecha\s+l[ií]mite(?:\s+(?:de|para)\s+(?:postulaci[oó]n(?:es)?|solicitud(?:es)?|"
    r"presentaci[oó]n(?:es)?|candidaturas?))?|"
    r"bewerbungsschluss|bewerbungsfrist)\s*[:\-]*$",
    re.I,
)

# Tier 2: explicit application-closing prose sentences.
_TIER2_PROSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:open|accepted)\s+for\s+applications?\s+until\b[,:\s]*",
        re.I,
    ),
    re.compile(
        r"\b(?:stop|cease)\s+accepting\s+(?:new\s+)?applications?\b[^.\n]{0,45}\bon\b[,:\s]*",
        re.I,
    ),
    re.compile(
        r"\b(?:the\s+)?(?:application\s+)?deadline\s+"
        r"(?:to\s+submit\s+applications?|for\s+(?:submitting\s+)?applications?)\s+is\b[,:\s]*",
        re.I,
    ),
    re.compile(
        r"\b(?:the\s+)?application\s+deadline\s+is\b[,:\s]*",
        re.I,
    ),
    re.compile(
        r"\b(?:applications?|expressions?\s+of\s+interest|proposals?|submissions?)\b"
        r"[^.\n]{0,90}\b(?:on\s+or\s+before|no\s+later\s+than|by|before|until)\b[,:\s]*",
        re.I,
    ),
    re.compile(
        r"\b(?:apply|submit\s+(?:your\s+)?application)\b"
        r"[^.\n]{0,65}\b(?:no\s+later\s+than|on\s+or\s+before|by|before)\b[,:\s]*",
        re.I,
    ),
    re.compile(
        r"\b(?:soumettre|envoyer|d[eé]poser|postuler)\b"
        r"[^.\n]{0,95}\b(?:au\s+plus\s+tard\s+(?:le\s+){1,2}|jusqu['']?au\s+|avant\s+le\s+)",
        re.I,
    ),
)

# High-precision rolling / open-until-filled patterns (must name applications/hiring/vacancy).
_ROLLING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:remain(?:s)?\s+)?open\s+until\s+filled\b",
        re.I,
    ),
    re.compile(
        r"\b(?:remain(?:s)?\s+)?open\s+until\s+(?:the\s+)?(?:position|role|vacancy|post)\s+is\s+filled\b",
        re.I,
    ),
    re.compile(
        r"\buntil\s+a\s+suitable\s+candidate\s+is\s+(?:appointed|found|identified|selected|hired)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:applications?|candidates?|cvs?|resumes?|shortlisting)\s+"
        r"(?:are|will\s+be|is)\s+"
        r"(?:reviewed|considered|assessed|screened|shortlisted|processed|evaluated|done)\s+"
        r"(?:on\s+a\s+)?rolling(?:\s+basis)?\b",
        re.I,
    ),
    re.compile(
        r"\b(?:review|consider|screen|accept)(?:ing)?\s+applications?\s+"
        r"(?:on\s+a\s+)?rolling(?:\s+basis)?\b",
        re.I,
    ),
    re.compile(
        r"\b(?:applications?|cvs?)\s+(?:are|will\s+be)\s+"
        r"(?:reviewed|assessed|considered|screened)\s+as\s+"
        r"(?:they\s+(?:are\s+)?(?:received|arrive|come\s+in))\b",
        re.I,
    ),
    re.compile(
        r"\bcv\s+review\s+is\s+done\s+as\s+applications?\s+(?:arrive|are\s+received)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:no|without\s+a)\s+(?:fixed\s+|set\s+)?(?:closing\s+date|application\s+deadline)\b",
        re.I,
    ),
    re.compile(
        r"\bouverte?\s+jusqu['']?[àa]\s+(?:identification|recrutement|pourvoi|ce\s+qu['']?un)\b",
        re.I,
    ),
    re.compile(
        r"\bcandidatures?\s+(?:examin[eé]es?|[eé]tudi[eé]es?|trait[eé]es?)\s+"
        r"(?:au\s+fil\s+de\s+l['']?eau|en\s+continu)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:keine\s+bewerbungsfrist|jederzeit\s+initiativbewerbungen|"
        r"bis\s+(?:die\s+)?stelle\s+besetzt\s+ist|"
        r"bewerbungen\s+werden\s+laufend\s+(?:entgegengenommen|gepr[uü]ft))\b",
        re.I,
    ),
    re.compile(
        r"\b(?:(?:postulaciones|solicitudes|candidaturas)\s+(?:se\s+)?"
        r"(?:revisar[aá]n|evaluar[aá]n)\s+(?:de\s+forma\s+continua|continuamente)|"
        r"abierta\s+hasta\s+(?:cubrir|llenar)\s+(?:la\s+vacante|el\s+puesto))\b",
        re.I,
    ),
)

# Coarse SQL regex pre-filter used by title_facts_cache so full descriptions are
# fetched only for the small subset of null-deadline rows with rolling stems.
ROLLING_SQL_PREFILTER_REGEX = (
    r"(rolling|until\s+filled|is\s+filled|suitable\s+candidate|ouverte?\s+jusqu|"
    r"au\s+fil\s+de|en\s+continu|no\s+(?:fixed\s+|set\s+)?(?:closing\s+date|application\s+deadline)|"
    r"without\s+a\s+(?:fixed\s+|set\s+)?(?:closing\s+date|application\s+deadline)|"
    r"as\s+(?:they\s+(?:are\s+)?(?:received|arrive|come\s+in)|applications?\s+(?:arrive|are\s+received))|"
    r"keine\s+bewerbungsfrist|initiativbewerbungen|stelle\s+besetzt\s+ist|"
    r"laufend\s+(?:entgegengenommen|gepr)|forma\s+continua|continuamente|hasta\s+(?:cubrir|llenar))"
)


def normalize_description_lines(text: str | None) -> list[str]:
    """Turn HTML or plain text into clean, bounded non-empty lines."""
    if not isinstance(text, str) or not text.strip():
        return []
    raw = text[:_READ_LIMIT]
    plain = _markup_to_text(raw)
    if _MARKUP_RE.search(plain):
        plain = _markup_to_text(plain)
    plain = plain.translate(_DASH_TRANS).replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for line in plain.split("\n"):
        cleaned = " ".join(line.split())
        if cleaned:
            lines.append(cleaned)
    return lines


def _markup_to_text(value: str) -> str:
    if "<" not in value:
        return html.unescape(value)
    soup = BeautifulSoup(value, "html.parser")
    parts: list[str] = []
    stack: list = list(reversed(list(soup.children)))
    while stack:
        child = stack.pop()
        if isinstance(child, str) and not isinstance(child, NavigableString):
            parts.append(child)
            continue
        if isinstance(child, Comment):
            continue
        if isinstance(child, NavigableString):
            parts.append(str(child))
            continue
        if not isinstance(child, Tag) or child.name in _DROPPED_TAGS:
            continue
        if child.name == "br":
            parts.append("\n")
            continue
        if child.name in _BLOCK_TAGS:
            parts.append("\n")
            stack.append("\n")
        stack.extend(reversed(list(child.children)))
    return "".join(parts)


def _coerce_day(value: date | datetime | str | None) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        m = _DATE_ISO.match(value.strip())
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                return None
    return None


def _expand_year(raw: str) -> int:
    """Turn a 4-digit year or trailing 2-digit year ('26 / 26) into an integer year."""
    digits = raw.lstrip("'")
    year = int(digits)
    return 2000 + year if len(digits) == 2 else year


def _parse_date_candidate(fragment: str) -> Optional[date]:
    """Parse the first unambiguous date (4-digit or safe trailing 2-digit year)."""
    text = fragment.strip().lstrip(",:-–— ")
    text = _WEEKDAY_PREFIX.sub("", text).strip()
    if not text:
        return None
    # Restrict search to a tight window after the cue so trailing body prose cannot match.
    window = text[:55]

    candidates: list[Tuple[int, Optional[date]]] = []

    m = _DATE_ISO.search(window)
    if m:
        candidates.append(
            (m.start(), _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        )

    m = _DATE_DMY_WORD.search(window)
    if m:
        month = _MONTHS.get(m.group(2).lower())
        if month:
            candidates.append(
                (m.start(), _safe_date(_expand_year(m.group(3)), month, int(m.group(1))))
            )

    m = _DATE_MDY_WORD.search(window)
    if m:
        month = _MONTHS.get(m.group(1).lower())
        if month:
            candidates.append(
                (m.start(), _safe_date(_expand_year(m.group(3)), month, int(m.group(2))))
            )

    m = _DATE_HYPHEN_WORD.search(window)
    if m:
        month = _MONTHS.get(m.group(2).lower())
        if month:
            candidates.append(
                (m.start(), _safe_date(_expand_year(m.group(3)), month, int(m.group(1))))
            )

    m = _DATE_DOTTED_DMY.search(window)
    if m:
        candidates.append(
            (m.start(), _safe_date(_expand_year(m.group(3)), int(m.group(2)), int(m.group(1))))
        )

    m = _DATE_NUMERIC.search(window)
    if m:
        a, b, year = int(m.group(1)), int(m.group(2)), _expand_year(m.group(3))
        if a > 12 and 1 <= b <= 12:
            parsed = _safe_date(year, b, a)
        elif b > 12 and 1 <= a <= 12:
            parsed = _safe_date(year, a, b)
        elif a == b and 1 <= a <= 12:
            parsed = _safe_date(year, a, b)
        else:
            parsed = None  # Ambiguous numeric (e.g. 06/11/2026) — do not guess DMY vs MDY
        candidates.append((m.start(), parsed))

    if not candidates:
        return None
    # Pick the earliest match in the window; only accept if it begins within 24 chars
    # of the cue (allows short fillers like "le ", "the ", "der ", "on ", "at ").
    candidates.sort(key=lambda item: item[0])
    pos, parsed = candidates[0]
    if pos > 24:
        return None
    return parsed


def _safe_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _passes_sanity(
    parsed: date,
    ref_today: date,
    posted_day: Optional[date],
) -> bool:
    if parsed.year < ref_today.year and parsed < ref_today - timedelta(
        days=_YEAR_ROLLOVER_GRACE_DAYS
    ):
        return False
    if parsed > ref_today + timedelta(days=_MAX_FUTURE_DAYS):
        return False
    if posted_day is not None and parsed < posted_day - timedelta(
        days=_POSTED_BEFORE_GRACE_DAYS
    ):
        return False
    return True


def _slice_after_label(rest: str) -> str:
    """Trim right-hand text after a label before another field or sentence boundary."""
    boundary = _NEXT_FIELD_BOUNDARY.search(rest)
    if boundary:
        rest = rest[: boundary.start()]
    # Stop at a period followed by whitespace + uppercase letter (next sentence),
    # while keeping dotted dates ("27.11.2026") and German ordinals ("6. Dezember").
    sent = re.search(r"(?<!\d)\.\s+[A-ZÀ-Ý]", rest)
    if sent:
        rest = rest[: sent.start()]
    return rest.strip()


def extract_deadline_match_from_text(
    text: str | None,
    *,
    today: date | None = None,
    posted_on: date | str | None = None,
) -> Optional[Tuple[str, str, str]]:
    """Return (iso_date, matched_snippet, tier) when a clear application deadline is found."""
    if not isinstance(text, str) or not _HAS_DATE_SIGNAL_RE.search(text[:_READ_LIMIT]):
        return None
    lines = normalize_description_lines(text)
    if not lines:
        return None

    ref_today = _coerce_day(today) or date.today()
    posted_day = _coerce_day(posted_on)

    # Pass 1: Tier-1 explicit deadline labels (highest precision, header wins over footer).
    for idx, line in enumerate(lines):
        # Standalone heading line ("Deadline for Submission") -> inspect immediate next line.
        if _STANDALONE_HEADING_RE.match(line):
            if idx + 1 < len(lines):
                nxt = lines[idx + 1]
                if not _LABEL_NON_DATE_PREFIX.match(nxt) and not _NEGATIVE_CONTEXT_RE.search(nxt):
                    parsed = _parse_date_candidate(nxt)
                    if parsed is None:
                        # Next line may be prose ("Applications should be sent no later than...")
                        for prose_re in _TIER2_PROSE_PATTERNS:
                            pm = prose_re.search(nxt)
                            if pm:
                                parsed = _parse_date_candidate(nxt[pm.end() :])
                                if parsed is not None:
                                    break
                    if parsed is not None and _passes_sanity(parsed, ref_today, posted_day):
                        return (parsed.isoformat(), f"{line} / {nxt}"[:180], "tier1-heading")
            continue

        for match in _TIER1_LABEL_RE.finditer(line):
            prefix = line[max(0, match.start() - 40) : match.end()]
            # Do not let an earlier column ("Posted: 2026-11-01 | Closing Date: ...") poison prefix.
            for sep in ("|", ";", "\t"):
                if sep in prefix:
                    prefix = prefix.rsplit(sep, 1)[-1]
            rest_raw = line[match.end() :]
            # Guard against "Application Deadline: Open until filled - first selection..."
            if _LABEL_NON_DATE_PREFIX.match(rest_raw):
                continue
            rest = _slice_after_label(rest_raw)
            if not rest:
                continue
            # Guard against "date de clôture du projet", "contract end", "desired start date", etc.
            if _NEGATIVE_CONTEXT_RE.search(prefix + rest[:35]):
                continue
            parsed = _parse_date_candidate(rest)
            if parsed is not None and _passes_sanity(parsed, ref_today, posted_day):
                snippet = line[max(0, match.start() - 15) : min(len(line), match.end() + 90)]
                return (parsed.isoformat(), snippet[:180], "tier1-label")

    # Pass 2: Tier-2 explicit application-closing prose sentences.
    for line in lines:
        for prose_re in _TIER2_PROSE_PATTERNS:
            for match in prose_re.finditer(line):
                local = line[max(0, match.start() - 45) : min(len(line), match.end() + 70)]
                if _NEGATIVE_CONTEXT_RE.search(local):
                    continue
                rest_raw = line[match.end() :]
                if _LABEL_NON_DATE_PREFIX.match(rest_raw):
                    continue
                rest = _slice_after_label(rest_raw)
                parsed = _parse_date_candidate(rest)
                if parsed is not None and _passes_sanity(parsed, ref_today, posted_day):
                    snippet = line[max(0, match.start() - 20) : min(len(line), match.end() + 85)]
                    return (parsed.isoformat(), snippet[:180], "tier2-prose")

    return None


def extract_deadline_from_text(
    text: str | None,
    *,
    today: date | None = None,
    posted_on: date | str | None = None,
) -> Optional[str]:
    """Return YYYY-MM-DD when description clearly states an application deadline, else None."""
    result = extract_deadline_match_from_text(text, today=today, posted_on=posted_on)
    return result[0] if result is not None else None


def structured_deadline_iso(value) -> str | None:
    """Parse a structured deadline to YYYY-MM-DD, or None when blank/unparseable."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text[:10]).isoformat()
        except ValueError:
            return None
    return None


def fill_deadline(job: dict, *, today: date | None = None) -> None:
    """Fill a blank deadline from description, or shorten when description is earlier.

    When the description has an explicit labeled application deadline earlier than the
    structured field, store the earlier day (applicant-safer). Structured wins when
    description has no clear labeled date, or when description is later or equal.
    Unparseable non-blank structured values are left alone.
    """
    description = job.get("description")
    if not isinstance(description, str) or not description.strip():
        return
    extracted = extract_deadline_from_text(
        description, today=today, posted_on=job.get("posted_on")
    )
    if not extracted:
        return

    existing = job.get("deadline")
    # Blank / whitespace-only: fill from description.
    if existing is None or (isinstance(existing, str) and not existing.strip()):
        job["deadline"] = extracted
        return

    existing_iso = structured_deadline_iso(existing)
    if existing_iso is None:
        # Non-blank but unparseable (or unsupported type): do not overwrite.
        return
    if extracted < existing_iso:
        job["deadline"] = extracted


def rolling_match_snippet(text: str | None) -> Optional[str]:
    """Return the matched line snippet when text explicitly states rolling / open-until-filled."""
    lines = normalize_description_lines(text)
    if not lines:
        return None
    for line in lines:
        for pattern in _ROLLING_PATTERNS:
            match = pattern.search(line)
            if match:
                start = max(0, match.start() - 35)
                end = min(len(line), match.end() + 75)
                return line[start:end][:180]
    return None


def is_rolling_deadline(text: str | None) -> bool:
    """True when description explicitly states rolling review or open-until-filled."""
    return rolling_match_snippet(text) is not None
