"""Batch admission. One function, no family counting inside the writer."""
import re
from urllib.parse import parse_qs, urlparse

from contracts.validate import destination_rejection

_NUMERIC_ID = re.compile(r"^\d+$")
_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_REPEAT_MIN = 2
_PAGE_SEGMENTS = frozenset({"page", "pages"})
_VACANCY_TOKENS = frozenset(
    {
        "job",
        "jobs",
        "vacancy",
        "vacancies",
        "position",
        "positions",
        "requisition",
        "requisitions",
        "opening",
        "openings",
    }
)
_JOB_POSTING_FIELDS = ("location_raw", "deadline", "employment_type")
_RSS_FIELDS = ("deadline",)
_API_FIELDS = ("deadline", "location_raw")
_NON_VACANCY_WORDS = frozenset(
    {
        "membership",
        "profile",
        "myprofile",
        "account",
        "accounts",
        "payment",
        "payments",
        "advertise",
        "advertising",
        "advertisement",
        "advertisements",
    }
)
# Words of a page about the visitor rather than a job (my-profile, edit-account).
_PAGE_WORDS = frozenset({"my", "edit", "view", "manage", "your"})
# UI / hub crumbs in a slug or code segment (own-site volume unlock, 3 December 2026).
_UI_SLUG_WORDS = frozenset(
    {
        "search",
        "results",
        "handler",
        "filter",
        "login",
        "register",
        "saved",
        "map",
        "grid",
        "list",
        "page",
        "pages",
        "archive",
        "category",
        "categories",
        "feed",
        "rss",
        "api",
        "embed",
        "print",
        "share",
        "employer",
        "alert",
        "webresource",
        "viewstate",
        "about",
        "contact",
        "apply",
        "application",
        "volunteer",
        "working",
        "expression",
        "interest",
    }
)
_ALLOWED_VACANCY_EXT = frozenset({"html", "htm"})
_DENIED_VACANCY_EXT = frozenset(
    {
        "aspx",
        "ashx",
        "pdf",
        "doc",
        "docx",
        "xls",
        "xlsx",
        "zip",
        "rar",
        "csv",
        "xml",
        "json",
        "js",
        "css",
    }
)
# Exact path stems that may carry a numeric job_id query (not bare /jobs roots).
_JOB_ID_DETAIL_STEMS = frozenset(
    {
        "jobdescription",
        "job-details",
        "jobdetails",
        "career",
        "careers",
        "position-details",
        "opening-details",
    }
)
# Careers / jobs roots from validate._ROOT_PATHS (keep in sync for A4).
_ROOT_PATHS = frozenset({"", "/careers", "/jobs", "/job", "/vacancies", "/opportunities"})
# Short locale segments allowed between a vacancy token and the final match.
_LOCALE_SEGMENT = re.compile(r"^[a-z]{2}(?:-[a-z]{2})?$", re.IGNORECASE)
_EMPLOYER_CODE = re.compile(
    r"^(?:"
    r"[A-Za-z]{1,6}-\d{2,8}"
    r"|[A-Za-z]{1,8}\d{2,6}(?:-[A-Za-z0-9]{1,8}){1,3}"
    r")$"
)
_JOB_SUFFIX_ID = re.compile(r"(?i)_job_\d{3,8}$")


def _segments(url: str) -> list[str]:
    return [segment for segment in urlparse(url).path.split("/") if segment]


def family_key(url: str) -> str | None:
    """Collapse numeric segments to {id} and hyphenated UUIDs to {uuid}."""
    segments = _segments(url)
    if not any(_NUMERIC_ID.match(segment) or _UUID.match(segment) for segment in segments):
        return None
    normalized: list[str] = []
    seen_id = False
    collapsed_rest = False
    for segment in segments:
        if _NUMERIC_ID.match(segment):
            normalized.append("{id}")
            seen_id = True
        elif _UUID.match(segment):
            normalized.append("{uuid}")
            seen_id = True
        elif seen_id:
            if not collapsed_rest:
                normalized.append("{rest}")
                collapsed_rest = True
        else:
            normalized.append(segment.lower())
    return "/".join(normalized)


def _present(job: dict, names: tuple[str, ...]) -> bool:
    for name in names:
        value = job.get(name)
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return True
    return False


def _segment_words(segment: str) -> list[str]:
    stem = segment.rsplit(".", 1)[0]
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", stem)
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    return [word.lower() for word in re.split(r"[^A-Za-z0-9]+", spaced) if word]


def _title_slug(segment: str) -> bool:
    """No dot, at least three words joined by hyphens, one of them neither a deny word nor a
    page word."""
    if "." in segment:
        return False
    words = [word.lower() for word in segment.split("-") if word]
    return len(words) >= 3 and any(
        word not in _NON_VACANCY_WORDS and word not in _PAGE_WORDS for word in words
    )


def _title_slug_positions(segments: list[str]) -> set[int]:
    """The single segment taken for a job's own title slug: the one directly before the first
    numeric id after a vacancy token if it is a slug, otherwise the one directly after; never
    the token itself (crawler plan, C3 point 1, amended W-44)."""
    for index, segment in enumerate(segments):
        if segment.lower() not in _VACANCY_TOKENS:
            continue
        for later in range(index + 1, len(segments)):
            if _NUMERIC_ID.match(segments[later]):
                for position in (later - 1, later + 1):
                    if index < position < len(segments) and _title_slug(segments[position]):
                        return {position}
                return set()
    return set()


def _non_vacancy_path(url: str) -> bool:
    """Membership, profile, account, payment, advertising, and event-submission paths. A job's
    own title slug next to its id is not read for them."""
    segments = _segments(url)
    slugs = _title_slug_positions(segments)
    for position, segment in enumerate(segments):
        if position in slugs:
            continue
        words = _segment_words(segment)
        compact = "".join(words)
        if any(word in _NON_VACANCY_WORDS for word in words):
            return True
        if compact.endswith("membership") or compact in {"profile", "myprofile"}:
            return True
        if "eventsubmission" in compact or ("event" in words and "submission" in words):
            return True
    return False


def _stem_ext(segment: str) -> tuple[str, str | None]:
    if "." not in segment:
        return segment, None
    stem, ext = segment.rsplit(".", 1)
    return stem, ext.lower()


def _hyphen_words(stem: str) -> list[str]:
    return [word.lower() for word in stem.split("-") if word]


def _ui_denied_stem(stem: str) -> bool:
    return any(word in _UI_SLUG_WORDS for word in _hyphen_words(stem))


def _extension_allowed_for_new_shape(ext: str | None) -> bool:
    if ext is None:
        return True
    if ext in _DENIED_VACANCY_EXT:
        return False
    return ext in _ALLOWED_VACANCY_EXT


def _intervening_ok(segments: list[str], token_index: int, final_index: int) -> bool:
    """Segments strictly between the vacancy token and the final match: numeric id or short
    locale only; a UI-deny word in an intervening stem kills the shape."""
    for position in range(token_index + 1, final_index):
        stem, _ext = _stem_ext(segments[position])
        if _NUMERIC_ID.match(stem):
            continue
        if _LOCALE_SEGMENT.match(stem) and not _ui_denied_stem(stem):
            continue
        return False
    return True


def _single_numeric_job_id_values(url: str) -> list[str] | None:
    values: list[str] = []
    for key, items in parse_qs(urlparse(url).query, keep_blank_values=True).items():
        if key.lower() == "job_id":
            values.extend(items)
    if len(values) != 1 or not _NUMERIC_ID.match(values[0]):
        return None
    return values


def _numeric_job_id(url: str) -> bool:
    """A single numeric job_id counts only on jobdescription.aspx."""
    segments = _segments(url)
    if not segments:
        return False
    stem = segments[-1].rsplit(".", 1)[0].lower()
    if stem != "jobdescription":
        return False
    return _single_numeric_job_id_values(url) is not None


def _detail_job_id(url: str) -> bool:
    """Single numeric job_id on an explicit detail-like path segment (not a bare careers root).

    Path membership is by whole segment stem (job-details, career, jobdescription, …), never a
    raw substring, so jobseeker / job-sectors / bare /jobs?job_id= do not qualify.
    """
    if _single_numeric_job_id_values(url) is None:
        return False
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    if path in _ROOT_PATHS:
        return False
    segments = _segments(url)
    if not segments:
        return False
    for segment in segments:
        stem, _ext = _stem_ext(segment)
        lowered = stem.lower()
        if lowered.startswith("jobseeker") or "jobseeker" in lowered:
            return False
        if lowered in _JOB_ID_DETAIL_STEMS:
            return True
    return False


def _new_vacancy_match(stem: str, ext: str | None) -> bool:
    """Title slug, employer code, or _job_N suffix on a final segment (volume unlock)."""
    if not _extension_allowed_for_new_shape(ext):
        return False
    if _ui_denied_stem(stem):
        return False
    if _JOB_SUFFIX_ID.search(stem):
        return True
    if _EMPLOYER_CODE.match(stem):
        return True
    return _title_slug(stem)


def _vacancy_shape(url: str) -> bool:
    """One vacancy URL. The slug collapse is classification only."""
    if _numeric_job_id(url) or _detail_job_id(url):
        return True
    segments = _segments(url)
    if not segments:
        return False
    for index, segment in enumerate(segments):
        if segment.lower() not in _VACANCY_TOKENS:
            continue
        # Existing C3 shape: vacancy token then a pure numeric id somewhere later.
        if any(_NUMERIC_ID.match(later) for later in segments[index + 1 :]):
            return True
        # Own-site unlock: final segment only; intervening numeric id or short locale.
        final_index = len(segments) - 1
        if final_index <= index:
            continue
        if not _intervening_ok(segments, index, final_index):
            continue
        stem, ext = _stem_ext(segments[final_index])
        if _new_vacancy_match(stem, ext):
            return True
    return False


def _structured(job: dict, record_class: str) -> bool:
    # A platform reader's job card is a structured record like a posting (crawler plan, C3,
    # amendment of 11 November 2026): its link need carry no job number.
    if record_class in ("job_posting", "reader_card"):
        return _present(job, _JOB_POSTING_FIELDS)
    if record_class == "rss":
        return _present(job, _RSS_FIELDS)
    if record_class == "api":
        return _present(job, _API_FIELDS)
    return False


def admit_batch(jobs: list[dict], record_class: str) -> tuple[list[dict], list[tuple[dict, str]]]:
    """Admit a candidate list. Stamp survivors. Do not count families per row later."""
    rejected: list[tuple[dict, str]] = []
    pool: list[dict] = []
    for job in jobs:
        job.pop("admitted", None)
        reason = destination_rejection(job)
        segments = _segments(str(job.get("apply_url") or ""))
        if reason is None and any(segment.lower() in _PAGE_SEGMENTS for segment in segments):
            reason = "pagination_path"
        klass = str(job.get("record_class") or record_class)
        apply_url = str(job.get("apply_url") or "")
        if reason is None and klass == "html" and _non_vacancy_path(apply_url):
            reason = "non_vacancy_destination"
        if reason is not None:
            rejected.append((job, reason))
        else:
            pool.append(job)

    groups: dict[str, list[dict]] = {}
    for job in pool:
        key = family_key(str(job.get("apply_url") or ""))
        if key is None:
            continue
        groups.setdefault(key, []).append(job)

    admitted: list[dict] = []
    for job in pool:
        klass = str(job.get("record_class") or record_class)
        key = family_key(str(job.get("apply_url") or ""))
        family = groups.get(key or "", [])
        repeated = key is not None and len(family) >= _REPEAT_MIN
        segments = _segments(str(job.get("apply_url") or ""))
        if klass == "html" and _vacancy_shape(str(job.get("apply_url") or "")):
            if _present(job, _JOB_POSTING_FIELDS):
                job["admitted"] = True
                admitted.append(job)
            else:
                rejected.append((job, "thin_vacancy"))
            continue
        numeric = (
            repeated
            and key is not None
            and "{id}" in key
            and any(segment.lower() in _VACANCY_TOKENS for segment in segments)
        )
        uuid = repeated and key is not None and "{uuid}" in key
        if numeric or uuid or _structured(job, klass):
            job["admitted"] = True
            admitted.append(job)
        elif klass == "html":
            rejected.append((job, "no_qualifying_family"))
        else:
            rejected.append((job, "no_qualifying_structured_evidence"))
    return admitted, rejected


def too_thin(job: dict, reason: str) -> bool:
    """A rejection a job page can cure, because the page may supply the location, deadline or
    contract type it lacks: a vacancy link with none of them ('thin_vacancy'), or a structured
    posting read from the listing without them. Every other rejection stands whatever the page
    says. These are the rows the observation path may match to a saved job (W-36)."""
    if reason == "thin_vacancy":
        return True
    return (
        reason == "no_qualifying_structured_evidence"
        and job.get("record_class") in ("job_posting", "reader_card")
    )


def page_verdicts(jobs: list[dict], record_class: str) -> dict[int, str]:
    """Admission's verdict on each row as the listing gives it, to choose which job pages to open
    (C4): the index of every row admitted ('admitted') or too thin ('thin_vacancy', see too_thin).
    A row with any other rejection is junk and absent. Copies are judged, so no row is stamped;
    admit_batch on the finished list still decides what is saved.
    """
    copies = [dict(job) for job in jobs]
    position = {id(copy): index for index, copy in enumerate(copies)}
    admitted, rejected = admit_batch(copies, record_class)
    verdicts = {position[id(job)]: "admitted" for job in admitted}
    for job, reason in rejected:
        if too_thin(job, reason):
            verdicts[position[id(job)]] = "thin_vacancy"
    return verdicts


def extraction_logger_for(db_url: str):
    """Existing failed-insert logger. A missing logger does not block admission."""
    try:
        from core.extraction_logger import ExtractionLogger
        return ExtractionLogger(db_url)
    except Exception:
        return None


def log_admission_rejections(extraction_logger, rejected, source_id: str) -> None:
    """Record admission rejects on the existing failed-insert log. Do not raise."""
    if extraction_logger is None or not rejected:
        return
    for job, reason in rejected:
        payload = {
            key: str(value)[:200]
            for key, value in job.items()
            if key != "admitted"
        }
        try:
            extraction_logger.log_failed_insert(
                source_url=str(job.get("apply_url") or ""),
                error=reason,
                source_id=source_id,
                payload=payload,
                operation="reject",
            )
        except Exception:
            continue
