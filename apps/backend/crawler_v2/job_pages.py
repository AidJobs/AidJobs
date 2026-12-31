"""Which job pages a crawl opens (crawler plan, C3 and C4 amendment of 30 October 2026; W-09, W-36).

Pages are opened for the listing's new vacancies, up to NEW_PAGE_CAP a crawl. A saved job's page
is reopened when its stored description is blank (priority within KNOWN_PAGE_CAP), when its
deadline is within DEADLINE_WINDOW_DAYS either side of the run's day, so an extension is caught,
or on its turn in a rotation of ROTATION_CRAWLS crawls, up to KNOWN_PAGE_CAP a crawl:
blank-description first, then deadlines, then rotation. When more rows qualify than a cap allows,
the start of their order moves on by the cap each crawl (each turn, for the rotation), so no row
waits behind the same others every time. Every other saved job is read from its listing row
alone; a too-thin row of one is seen through the observation path in the writer. A new vacancy
over the cap that the listing alone leaves too thin is held back as detail_unconfirmed and read
by a later crawl; one the listing already admits is saved from the listing. A row whose rejection
no page can cure is never opened.

Sites engine (WAF volume, 5 December 2026): a listing walk of SITES_WAF_LISTING_PAGE_SKIP or
more pages skips every job-page open that crawl (listing rows still save). On W-39 early-stop
the known-page cap for Sites is SITES_WAF_EARLY_STOP_KNOWN_CAP so a short Sites board can fill
a few blank descriptions without a large detail burst. UNICEF's board is always long enough
that the listing-page skip applies today; blank descriptions are filled by a separate capped
enrich path (no listing walk) after a quiet period.

API readers (C-4, 27 December 2026): Oracle and Cornerstone skip the detail download for a
listing row that matches one visible saved job with a title and a description longer than the
listing's excerpt, whose stored deadline is the listing's (when the listing gives one); Oracle
also reopens one whose stored deadline is within DEADLINE_WINDOW_DAYS or passed, since its
deadline is only on the detail. Up to API_ROTATION_CAP skipped saved jobs a crawl are read again
in turn, within the reader's cap. Greenhouse skips the single-job request for a saved job with a
posting day. A skipped row keeps the stored title and is marked page_not_read, and its listing
description is dropped, so the stored identity and description stay.

No network and no database: the crawler supplies the source's saved jobs and the admission verdicts.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlparse

from contracts.persist import observation_link

NEW_PAGE_CAP = 40
KNOWN_PAGE_CAP = 10
DEADLINE_WINDOW_DAYS = 3
ROTATION_CRAWLS = 7
# API readers (C-4): saved jobs' details read again each crawl, in turn; and the slack over a
# listing excerpt's length below which a stored description may be only that excerpt.
API_ROTATION_CAP = 2
EXCERPT_MARGIN_CHARS = 40

# jobs.unicef.org (Sites) challenges after roughly 6–7 GETs in one short window
# (Render crawl adc660d4 + local burst, 4–5 December 2026).
SITES_WAF_LISTING_PAGE_SKIP = 4
SITES_WAF_EARLY_STOP_KNOWN_CAP = 3
# Separate admin enrich: ≤3 job-page GETs, never in the same window as a listing walk.
SITES_WAF_BLANK_DESC_ENRICH_CAP = SITES_WAF_EARLY_STOP_KNOWN_CAP
SITES_WAF_ENRICH_QUIET_SECONDS = 3600
BLANK_DESC_ENRICH_RUN_KIND = "blank_desc_enrich"
UNICEF_SITES_HOST = "jobs.unicef.org"

# Every character Python's str.strip() removes (str.isspace()), for SQL btrim(description, ...):
# a stored description is blank exactly when it is NULL or made only of these. Plain btrim()
# strips spaces alone, so tabs, newlines and no-break spaces would count as text.
STRIP_WHITESPACE = (
    "\t\n\x0b\x0c\r\x1c\x1d\x1e\x1f \x85\xa0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000"
)

# Detail fields that may fill a stored blank on enrich; never send empty values (would clear).
_BLANK_DESC_ENRICH_FILL_FIELDS = (
    "description",
    "description_snippet",
    "posted_on",
    "location_raw",
    "locations",
    "country",
    "country_iso",
    "city",
    "is_remote",
    "deadline",
    "contract_type",
    "salary_range_text",
    "advert_language",
)


def sites_waf_skip_job_pages(listing_pages: int | None) -> bool:
    """True when a Sites listing walk already used enough pages that job GETs risk WAF."""
    return (listing_pages or 0) >= SITES_WAF_LISTING_PAGE_SKIP


def sites_waf_known_cap(*, early_stop: bool) -> int | None:
    """Known-page cap for Sites on early-stop; None keeps choose_pages default."""
    if early_stop:
        return SITES_WAF_EARLY_STOP_KNOWN_CAP
    return None


def is_unicef_sites_careers_url(url: str | None) -> bool:
    """True only for the UNICEF Sites board host (API gate; UI is not the gate)."""
    host = (urlparse(url or "").hostname or "").lower().rstrip(".")
    return host == UNICEF_SITES_HOST


def select_blank_desc_jobs(
    rows: list[dict],
    *,
    run_number: int,
    cap: int | None = None,
) -> list[dict]:
    """Rotate blank-description rows (by Apply URL digest) and take at most `cap`."""
    limit = SITES_WAF_BLANK_DESC_ENRICH_CAP if cap is None else cap
    if not rows or limit <= 0:
        return []
    indexes = list(range(len(rows)))
    ordered = _this_crawls_order(rows, indexes, run_number, limit)
    return [rows[index] for index in ordered[:limit]]


def blank_desc_enrich_candidate(stored: dict, detail: dict) -> dict:
    """Update-only candidate: stored identity and fields, then non-empty detail fills only.

    Stored deadline/location (when loaded) must be seeded so enrich_jobs() does not treat
    them as blank and invent values from the new JD text.
    """
    candidate = {
        "title": stored.get("title") or "",
        "apply_url": stored.get("apply_url") or "",
        "source_id": stored.get("source_id"),
        "org_name": stored.get("org_name"),
        "admitted": True,
    }
    for name in _BLANK_DESC_ENRICH_FILL_FIELDS:
        value = stored.get(name)
        if value in (None, "", []):
            continue
        if name == "is_remote" and value is not True:
            continue
        candidate[name] = value
    for name in _BLANK_DESC_ENRICH_FILL_FIELDS:
        if name not in detail:
            continue
        value = detail.get(name)
        if value in (None, "", []):
            continue
        if name == "is_remote" and value is not True:
            continue
        # Never replace a stored deadline/location with detail on this path.
        if name in candidate and name in {
            "deadline",
            "location_raw",
            "locations",
            "country",
            "country_iso",
            "city",
            "is_remote",
        }:
            continue
        candidate[name] = value
    return candidate


@dataclass(frozen=True)
class SavedJob:
    id: str
    deadline: str | None  # YYYY-MM-DD, or None
    hidden: bool
    description_blank: bool = False
    # Read only for the API readers that skip saved jobs' detail downloads (C-4).
    title: str | None = None
    has_posted_on: bool = False
    description_chars: int | None = None  # stored description length, whitespace trimmed
    # Hidden only by the per-job confirmation rule while it is on; a crawl can restore it.
    restorable: bool = False
    # Read only for the HTML page plan: carries that rule's marker while it is on, whatever
    # the deadline.
    rule_hidden: bool = False


def saved_job(
    job_id,
    deadline,
    hidden: bool,
    description_blank: bool = False,
    *,
    title: str | None = None,
    has_posted_on: bool = False,
    description_chars: int | None = None,
    restorable: bool = False,
    rule_hidden: bool = False,
) -> SavedJob:
    """A stored row as the page plan reads it; the deadline as a stored DATE or its text."""
    day = deadline.isoformat()[:10] if hasattr(deadline, "isoformat") else deadline
    return SavedJob(
        id=str(job_id),
        deadline=str(day)[:10] if day else None,
        hidden=hidden,
        description_blank=bool(description_blank),
        title=title,
        has_posted_on=bool(has_posted_on),
        description_chars=None if description_chars is None else int(description_chars),
        restorable=bool(restorable),
        rule_hidden=bool(rule_hidden),
    )


# API readers (Oracle, Cornerstone, Greenhouse; C-4). The crawl hands a reader the source's
# saved jobs by link_key; without them (a failed read, a probe, Simulate) every row is new.


def saved_listing_match(saved: dict | None, apply_url) -> SavedJob | None:
    """The one visible saved job with this listing row's link, or, when none is visible, the one
    restorable hidden job. Otherwise None: a new vacancy, or a link only other hidden jobs or
    two or more such jobs have, whose detail is read as before."""
    if not saved:
        return None
    known = saved.get(link_key(apply_url), [])
    visible = [job for job in known if not job.hidden]
    if not visible:
        visible = [job for job in known if job.restorable]
    return visible[0] if len(visible) == 1 else None


def skip_saved_detail(
    known: SavedJob | None,
    *,
    today: date,
    deadline_on_detail: bool = False,
    listing_description: str | None = None,
    listing_deadline: str | None = None,
) -> bool:
    """True when a reader may leave this saved job's detail unread. Read again: a blank stored
    description or a missing stored title; a stored description no longer than the listing's
    excerpt (plus EXCERPT_MARGIN_CHARS), or of unknown length, since the saved job may hold
    only the excerpt from a crawl whose detail failed; a listing deadline that is not the
    stored day, since the detail's description can state an earlier one (fill_deadline).
    deadline_on_detail: the board publishes deadlines only on the detail (Oracle), so a stored
    deadline already passed or within DEADLINE_WINDOW_DAYS is read again, to catch an
    extension."""
    if known is None or known.description_blank or not (known.title or "").strip():
        return False
    excerpt = (listing_description or "").strip()
    if excerpt and (
        known.description_chars is None
        or known.description_chars <= len(excerpt) + EXCERPT_MARGIN_CHARS
    ):
        return False
    if listing_deadline and (known.deadline or "")[:10] != str(listing_deadline)[:10]:
        return False
    if deadline_on_detail and known.deadline:
        try:
            day = date.fromisoformat(known.deadline[:10])
        except ValueError:
            return False
        if (day - today).days <= DEADLINE_WINDOW_DAYS:
            return False
    return True


def api_detail_reads(
    jobs: list[dict], source: dict, *, deadline_on_detail: bool = False
) -> tuple[list[dict], list[dict]]:
    """The listing rows an API reader downloads the detail of (C-4), as (required, rotation).
    required: every row skip_saved_detail does not skip; they count toward the reader's detail
    cap and listing completeness as before. rotation: up to API_ROTATION_CAP skipped saved rows,
    started API_ROTATION_CAP places further on each crawl (source["saved_jobs_turn"], the
    source's crawl count), so each saved job's detail is read again once in
    ceil(saved / API_ROTATION_CAP) crawls; a reader reads them only within its remaining cap."""
    saved = source.get("saved_jobs")
    day = source.get("saved_jobs_day")
    today = day if isinstance(day, date) else date.today()
    required: list[dict] = []
    skipped: list[dict] = []
    for job in jobs:
        known = saved_listing_match(saved, job.get("apply_url"))
        if skip_saved_detail(
            known,
            today=today,
            deadline_on_detail=deadline_on_detail,
            listing_description=job.get("description"),
            listing_deadline=job.get("deadline"),
        ):
            skipped.append(job)
        else:
            required.append(job)
    turn = int(source.get("saved_jobs_turn") or 0)
    order = _this_crawls_order(skipped, list(range(len(skipped))), turn, API_ROTATION_CAP)
    return required, [skipped[index] for index in order[:API_ROTATION_CAP]]


def drop_rotation_read(job: dict, rotating: set[int], detailed: set[int]) -> bool:
    """For a rotation row whose detail read failed other than by refusal: True, and the row is
    no longer counted as read, so the reader keeps it as the saved job's listing row
    (keep_saved_row) and the listing stays complete. False for any other row."""
    if id(job) not in rotating:
        return False
    detailed.discard(id(job))
    return True


def keep_saved_row(job: dict, known: SavedJob) -> None:
    """A saved job's listing row whose detail this crawl did not read: the stored title is kept,
    so the identity keys (title, link, reference) still match the saved job, and a listing excerpt
    never replaces a stored description. page_not_read makes the writer keep what the row lacks."""
    job["page_not_read"] = True
    if (known.title or "").strip():
        job["title"] = known.title
    if not known.description_blank:
        job.pop("description", None)
        job.pop("description_snippet", None)


@dataclass
class PagePlan:
    open: set[int] = field(default_factory=set)
    listing_only: set[int] = field(default_factory=set)
    unconfirmed: set[int] = field(default_factory=set)
    # Every row that is a saved job of the source, opened or not.
    saved: set[int] = field(default_factory=set)


def link_key(url) -> str:
    """The normalised apply link, exactly as the observation path matches it."""
    return observation_link(url)


def _digest(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest(), 16)


def rotation_bucket(job_id: str) -> int:
    """A stable bucket per job, the same in every process: its turn is when the source's crawl
    count modulo ROTATION_CRAWLS equals it."""
    return _digest(str(job_id)) % ROTATION_CRAWLS


def _this_crawls_order(rows: list[dict], indexes: list[int], step: int, cap: int) -> list[int]:
    """The rows in a fixed order (by link), started cap places further on each step, so with an
    unchanged set every row is within the cap at least once in ceil(len / cap) steps."""
    ordered = sorted(indexes, key=lambda index: _digest(link_key(rows[index].get("apply_url"))))
    if not ordered or cap <= 0:
        return ordered
    start = (step * cap) % len(ordered)
    return ordered[start:] + ordered[:start]


def _passed_deadline(deadline: str | None, today: date) -> bool:
    if not deadline:
        return False
    try:
        day = date.fromisoformat(deadline[:10])
    except ValueError:
        return False
    return day < today


def _near_deadline(deadline: str | None, today: date) -> bool:
    if not deadline:
        return False
    try:
        day = date.fromisoformat(deadline[:10])
    except ValueError:
        return False
    return abs((day - today).days) <= DEADLINE_WINDOW_DAYS


def choose_pages(
    rows: list[dict],
    verdicts: dict[int, str],
    saved: dict[str, list[SavedJob]],
    *,
    today: date,
    run_number: int,
    new_cap: int | None = None,
    known_cap: int | None = None,
) -> PagePlan:
    """The plan for one listing.

    verdicts: admission's verdict on each row as the listing gives it ('admitted' or
    'thin_vacancy'); a row without one is junk. saved: the source's saved jobs by link_key.
    run_number: the source's crawl count, which turns the rotation and the order within a cap.
    A job hidden only by the per-job confirmation rule, with no visible job on its link, is
    reopened after every visible job: near its deadline, or on its rotation turn once its
    deadline has passed.
    """
    new_cap = NEW_PAGE_CAP if new_cap is None else new_cap
    known_cap = KNOWN_PAGE_CAP if known_cap is None else known_cap
    plan = PagePlan()
    new_rows: list[int] = []
    blank_desc_rows: list[int] = []
    deadline_rows: list[int] = []
    rotation_rows: list[int] = []
    hidden_rows: list[int] = []
    hidden_rotation_rows: list[int] = []
    turn = run_number % ROTATION_CRAWLS
    for index in sorted(verdicts):
        known = saved.get(link_key(rows[index].get("apply_url")), [])
        if not known:
            new_rows.append(index)
            continue
        plan.saved.add(index)
        visible = [job for job in known if not job.hidden]
        if any(job.description_blank for job in visible):
            blank_desc_rows.append(index)
        elif any(_near_deadline(job.deadline, today) for job in visible):
            deadline_rows.append(index)
        elif any(rotation_bucket(job.id) == turn for job in visible):
            rotation_rows.append(index)
        elif not visible and any(
            job.rule_hidden and _near_deadline(job.deadline, today) for job in known
        ):
            hidden_rows.append(index)
        elif not visible and any(
            job.rule_hidden and _passed_deadline(job.deadline, today)
            and rotation_bucket(job.id) == turn for job in known
        ):
            hidden_rotation_rows.append(index)
        else:
            plan.listing_only.add(index)
    ordered_new = _this_crawls_order(rows, new_rows, run_number, new_cap)
    plan.open.update(ordered_new[:new_cap])
    plan.unconfirmed.update(
        index for index in ordered_new[new_cap:] if verdicts[index] == "thin_vacancy"
    )
    # Blank descriptions first (Sites list-only harvest); then deadlines; a rotation bucket
    # comes round once in ROTATION_CRAWLS crawls, so its order moves on once per turn.
    known_rows = (
        _this_crawls_order(rows, blank_desc_rows, run_number, known_cap)
        + _this_crawls_order(rows, deadline_rows, run_number, known_cap)
        + _this_crawls_order(rows, rotation_rows, run_number // ROTATION_CRAWLS, known_cap)
        + _this_crawls_order(rows, hidden_rows, run_number, known_cap)
        + _this_crawls_order(rows, hidden_rotation_rows, run_number // ROTATION_CRAWLS, known_cap)
    )
    plan.open.update(known_rows[:known_cap])
    plan.listing_only.update(known_rows[known_cap:])
    return plan
