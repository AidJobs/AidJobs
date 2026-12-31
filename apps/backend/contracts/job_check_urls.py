"""Addresses for the per-job check: which hiring system, and which employer job.

Pure functions over URL text. No network and no database.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit

SITES_HOSTS = frozenset({"jobs.unicef.org", "careers.worldvision.com.au"})
UN_HOST = "careers.un.org"
GREENHOUSE_API_HOST = "boards-api.greenhouse.io"

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_LOCALE = r"[a-zA-Z]{2}(?:[-_][a-zA-Z]{2,4})?"

_GH_HOSTS = frozenset({"job-boards.greenhouse.io", "boards.greenhouse.io"})
_GH_EU_HOSTS = frozenset({"job-boards.eu.greenhouse.io", "boards.eu.greenhouse.io"})
_GH_BOARD = re.compile(r"/([A-Za-z0-9][A-Za-z0-9_-]*)(?:/jobs(?:/([0-9]{1,15}))?)?/?")
_GH_API = re.compile(r"/v1/boards/([A-Za-z0-9][A-Za-z0-9_-]*)(?:/jobs(?:/([0-9]{1,15}))?)?/?")
_GH_RESERVED = frozenset({"v1", "boards", "jobs", "embed"})

_WORKABLE_BOARD = re.compile(r"/(?:api/v1/widget/accounts/)?([A-Za-z0-9][A-Za-z0-9_-]*)/?")
_WORKABLE_JOB = re.compile(
    r"/(?:([A-Za-z0-9][A-Za-z0-9_-]*)/)?j/([A-Za-z0-9]{6,20})(?:/apply)?/?")
_WORKABLE_RESERVED = frozenset({"api", "j", "jobs", "widget", "accounts"})

_LEVER_HOSTS = frozenset({"jobs.lever.co", "jobs.eu.lever.co"})
_LEVER_BOARD = re.compile(r"/[A-Za-z0-9][A-Za-z0-9_.-]*(?:/.*)?")
_LEVER_JOB = re.compile(rf"/([A-Za-z0-9][A-Za-z0-9_.-]*)/({_UUID})(?:/apply)?/?")

_WORKDAY_HOST = re.compile(rf"({_LABEL})\.wd[0-9]+\.myworkdayjobs\.com")
_WORKDAY_JOB = re.compile(
    rf"(?:/{_LOCALE})?/([A-Za-z0-9][A-Za-z0-9_-]*)/job/(?:[^/]+/)?([^/]+?)(?:/apply)?/?")
_WORKDAY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{2,40}")

_BAMBOO_HOST = re.compile(rf"({_LABEL})\.bamboohr\.com")
_BAMBOO_JOB = re.compile(r"/careers/([0-9]{1,12})/?")
_BAMBOO_DETAIL = re.compile(r"/careers/[^/]+/detail(?:/.*)?", re.I)

_TEAMTAILOR_HOST = re.compile(rf"({_LABEL})(?:\.na)?\.teamtailor\.com")
_TEAMTAILOR_JOB = re.compile(rf"(?:/{_LOCALE})?/jobs/([0-9]{{3,15}})(?:-[^/]*)?/?")

_JOBVITE_JOB = re.compile(r"/(?:careers/)?([A-Za-z0-9][A-Za-z0-9_-]*)/job/([A-Za-z0-9]{6,20})/?")

_CSOD_HOST = re.compile(rf"({_LABEL})\.csod\.com")
_CSOD_PATH = re.compile(r"/ux/ats/careersite/([0-9]+)/home(?:/requisition/([0-9]+))?/?")

_JAZZ_HOST = re.compile(rf"({_LABEL})\.applytojob\.com")
_JAZZ_JOB = re.compile(r"/apply/([A-Za-z0-9]{6,20})(?:/[^/]+)?/?")
_JAZZ_RESERVED = frozenset({"jobs", "confirm", "thanks", "search"})

_PERSONIO_HOST = re.compile(rf"({_LABEL})\.jobs\.personio\.(?:com|de)")
_PERSONIO_JOB = re.compile(r"/job/([0-9]{1,16})/?")

_ASHBY_JOB = re.compile(rf"/([^/]+)/({_UUID})(?:/application)?/?")

_SITES_JOB = re.compile(rf"/jobs/([^/]+)/?|/{_LOCALE}/job/([0-9]+)(?:/[^/]+)?/?")

_SF_HOST = re.compile(rf"{_LABEL}\.jobs2web\.com")
_SF_JOB = re.compile(r"/(?:[A-Za-z0-9_-]+/)?job/([^/]+)/([0-9]{8,12})(?:-[a-z]{2}_[A-Z]{2})?/?")
_SF_GO = re.compile(r"/(?:[A-Za-z0-9_-]+/)?go/[^/]+/[0-9]{5,10}/?")
_SF_SEARCH = re.compile(r"/(?:[A-Za-z0-9_-]+/)?search/?")
_SF_QUERY = frozenset({"locationsearch", "searchby", "startrow"})

_EPLOY_HOST = re.compile(rf"{_LABEL}\.eploy\.net")
_EPLOY_BOARD = re.compile(r"/vacancies/vacancy-[a-z-]+\.aspx", re.I)
_EPLOY_JOB = re.compile(r"/vacancies/([0-9]{1,10})/[^/]+\.html", re.I)

_UN_JOB = re.compile(r"/jobSearchDescription/([0-9]{1,12})/?", re.I)

_TALEO_HOST = re.compile(r"[a-z0-9]+\.tbe\.taleo\.net")
_BREEZY_HOST = re.compile(rf"({_LABEL})\.breezy\.hr")
_ORACLE_HOST = re.compile(rf"{_LABEL}\.fa\.{_LABEL}\.oraclecloud\.com")
_ORACLE_PATH = re.compile(
    r"/hcmUI/CandidateExperience/(?:[A-Za-z]{2}/)?sites/([A-Za-z0-9_]+)"
    r"(?:/(?:jobs|requisitions)|/job/([0-9]+))?/?")
_ORACLE_SITE_NUMBER = re.compile(r"CX(?:_[0-9]+)?")
_ICIMS_HOST = re.compile(rf"({_LABEL})\.icims\.com")

_VENDOR_LABELS = frozenset({
    "www", "api", "app", "apps", "cdn", "mail", "support", "help", "blog", "status", "career",
    "studio", "jazzhr", "apply", "portal", "assets-cdn", "breezy", "login",
})


@dataclass(frozen=True)
class Address:
    host: str
    path: str
    query: tuple[tuple[str, str], ...]

    def values(self, key: str) -> list[str]:
        return [v for k, v in self.query if k.lower() == key]


def parse(url: str | None) -> Address | None:
    """The parts of an http(s) address, or None when it is not one."""
    raw = (url or "").strip() if isinstance(url, str) else ""
    if not raw or any(c.isspace() or ord(c) < 32 for c in raw):
        return None
    try:
        parts = urlsplit(raw)
        parts.port  # noqa: B018  raises on a bad port
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    return Address(host, parts.path or "", tuple(parse_qsl(parts.query, keep_blank_values=True)))


def host_of(url: str | None) -> str:
    address = parse(url)
    return address.host if address else ""


def _tenant(pattern: re.Pattern, host: str) -> str | None:
    match = pattern.fullmatch(host)
    if not match or match.group(1) in _VENDOR_LABELS:
        return None
    return match.group(1)


def _one_id(values: list[str]) -> str | None:
    """The single numeric value of a query key; a repeated equal value is accepted."""
    distinct = set(values)
    if len(distinct) != 1:
        return None
    value = distinct.pop()
    return value if re.fullmatch(r"[0-9]{1,15}", value) else None


def greenhouse_board(address: Address) -> tuple[str, str | None] | None:
    """(board token, job id or None) of an address on Greenhouse's own hosts."""
    if address.host in _GH_HOSTS:
        match = _GH_BOARD.fullmatch(address.path)
    elif address.host == GREENHOUSE_API_HOST:
        match = _GH_API.fullmatch(address.path)
    else:
        return None
    if not match or match.group(1).lower() in _GH_RESERVED:
        return None
    return match.group(1), match.group(2)


def greenhouse_embedded_id(address: Address) -> str | None:
    return _one_id(address.values("gh_jid"))


def cornerstone_parts(address: Address) -> tuple[str, str | None] | None:
    """(career site id, requisition id or None)."""
    if not _CSOD_HOST.fullmatch(address.host):
        return None
    match = _CSOD_PATH.fullmatch(address.path)
    return (match.group(1), match.group(2)) if match else None


def oracle_parts(address: Address) -> tuple[str, str | None] | None:
    """(site path, job id or None)."""
    if not _ORACLE_HOST.fullmatch(address.host):
        return None
    match = _ORACLE_PATH.fullmatch(address.path)
    return (match.group(1), match.group(2)) if match else None


def oracle_site_number(site_path: str) -> str | None:
    return site_path if _ORACLE_SITE_NUMBER.fullmatch(site_path) else None


def is_forbidden_endpoint(address: Address) -> bool:
    """The exploratory endpoints the owner declined on 31 December 2026."""
    if address.host == UN_HOST:
        return True
    return bool(_BAMBOO_HOST.fullmatch(address.host)
                and _BAMBOO_DETAIL.fullmatch(unquote(address.path)))


def _sf_job(address: Address) -> str | None:
    match = _SF_JOB.fullmatch(address.path)
    return match.group(2) if match else None


def _sf_strict_job(address: Address) -> bool:
    """The Career Site Builder job shape, narrow enough to stand without a known host."""
    match = _SF_JOB.fullmatch(address.path)
    return bool(match and 9 <= len(match.group(2)) <= 11
                and address.path.startswith("/job/"))


def _hosted(address: Address) -> str | None:
    """The system an address shows by itself."""
    host, path = address.host, address.path
    if host == UN_HOST:
        return "un"
    if host in SITES_HOSTS:
        return "sites"
    if greenhouse_board(address) or (host in _GH_EU_HOSTS and _GH_BOARD.fullmatch(path)):
        return "greenhouse"
    if host == "apply.workable.com":
        board = _WORKABLE_BOARD.fullmatch(path)
        if _WORKABLE_JOB.fullmatch(path) or (
                board and board.group(1).lower() not in _WORKABLE_RESERVED):
            return "workable"
        return None
    if host in _LEVER_HOSTS:
        return "lever" if _LEVER_BOARD.fullmatch(path) else None
    if host == "jobs.jobvite.com":
        return "jobvite" if path.strip("/") else None
    if host == "jobs.ashbyhq.com":
        return "ashby" if path.strip("/") else None
    if _WORKDAY_HOST.fullmatch(host):
        return "workday"
    if cornerstone_parts(address):
        return "cornerstone"
    if _SF_HOST.fullmatch(host):
        return "successfactors"
    if _EPLOY_HOST.fullmatch(host):
        return "eploy"
    if _PERSONIO_HOST.fullmatch(host):
        return "personio"
    if _TALEO_HOST.fullmatch(host) and not host.startswith("static"):
        return "taleo"
    if oracle_parts(address):
        return "oracle"
    for pattern, name in ((_BAMBOO_HOST, "bamboohr"), (_TEAMTAILOR_HOST, "teamtailor"),
                          (_JAZZ_HOST, "jazzhr"), (_BREEZY_HOST, "breezy"),
                          (_ICIMS_HOST, "icims")):
        if _tenant(pattern, host):
            return name
    return None


def _shaped(address: Address) -> str | None:
    """A system on an employer's own domain, shown by one distinctive address."""
    if _EPLOY_BOARD.fullmatch(address.path) or _EPLOY_JOB.fullmatch(address.path):
        return "eploy"
    if _SF_GO.fullmatch(address.path):
        return "successfactors"
    if _SF_SEARCH.fullmatch(address.path) and any(
            k.lower() in _SF_QUERY for k, _ in address.query):
        return "successfactors"
    return None


def system_of(url: str | None) -> str:
    """The system one address shows by itself, or 'other'."""
    address = parse(url)
    if address is None:
        return "other"
    return _hosted(address) or _shaped(address) or "other"


def system_for(careers_url: str, apply_url: str = "") -> str:
    careers, apply = parse(careers_url), parse(apply_url)
    if (careers and careers.host == UN_HOST) or (apply and apply.host == UN_HOST):
        return "un"
    if careers:
        found = _hosted(careers) or _shaped(careers)
        if found:
            return found
    if apply is None:
        return "other"
    found = _hosted(apply) or _shaped(apply)
    if found:
        return found
    if greenhouse_embedded_id(apply):
        return "greenhouse"
    if _sf_strict_job(apply):
        # A bare /search listing says nothing alone; with this job shape it does.
        if careers is None:
            return "successfactors"
        if careers.host == apply.host and _SF_SEARCH.fullmatch(careers.path):
            return "successfactors"
    return "other"


def job_key(system: str, url: str | None) -> tuple[str, str] | None:
    """(employer scope, job id) when `url` is a job address of `system`; else None."""
    address = parse(url)
    if address is None:
        return None
    host, path = address.host, address.path
    hosted = _hosted(address)

    if system == "greenhouse":
        board = greenhouse_board(address)
        if board:
            return (f"board:{board[0].lower()}", board[1]) if board[1] else None
        if hosted or host.endswith(".greenhouse.io"):
            return None
        embedded = greenhouse_embedded_id(address)
        return (host.removeprefix("www."), embedded) if embedded else None
    if system == "successfactors":
        if hosted not in (None, system):
            return None
        job = _sf_job(address)
        return (host, job) if job else None
    if system == "eploy":
        if hosted not in (None, system):
            return None
        match = _EPLOY_JOB.fullmatch(path)
        return (host, match.group(1)) if match else None
    if hosted != system:
        return None

    if system == "workable":
        match = _WORKABLE_JOB.fullmatch(path)
        return ((match.group(1) or "").lower(), match.group(2).upper()) if match else None
    if system in ("lever", "ashby", "jobvite"):
        match = {"lever": _LEVER_JOB, "ashby": _ASHBY_JOB,
                 "jobvite": _JOBVITE_JOB}[system].fullmatch(path)
        if not match:
            return None
        job = match.group(2) if system == "jobvite" else match.group(2).lower()
        return f"{host}/{unquote(match.group(1)).lower()}", job
    if system == "workday":
        match = _WORKDAY_JOB.fullmatch(path)
        if not match or match.group(1).lower() in ("job", "wday"):
            return None
        slug = unquote(match.group(2))
        _, sep, job = slug.rpartition("_")
        if sep and _WORKDAY_ID.fullmatch(job) and sum(c.isdigit() for c in job) >= 3:
            return _WORKDAY_HOST.fullmatch(host).group(1), job
        return None
    if system == "cornerstone":
        _, job = cornerstone_parts(address)
        return (host, job) if job else None
    if system == "oracle":
        _, job = oracle_parts(address)
        return (host, job) if job else None
    if system == "jazzhr":
        match = _JAZZ_JOB.fullmatch(path)
        if not match or match.group(1).lower() in _JAZZ_RESERVED:
            return None
        return host, match.group(1)
    if system == "sites":
        match = _SITES_JOB.fullmatch(path)
        if not match or (match.group(1) or "").lower() == "search":
            return None
        return host, match.group(1) or match.group(2)
    if system == "taleo":
        job = _one_id(address.values("rid"))
        return (host, job) if job else None
    pattern = {"bamboohr": _BAMBOO_JOB, "teamtailor": _TEAMTAILOR_JOB,
               "personio": _PERSONIO_JOB, "un": _UN_JOB}.get(system)
    match = pattern.fullmatch(path) if pattern else None
    return (host, match.group(1)) if match else None


def is_job_address(system: str, url: str | None) -> bool:
    """Whether `url` is the job page shape of a validated system."""
    if system == "workday":
        address = parse(url)
        if address is None or _hosted(address) != "workday":
            return False
        match = _WORKDAY_JOB.fullmatch(address.path)
        return bool(match and match.group(1).lower() not in ("job", "wday"))
    return job_key(system, url) is not None
