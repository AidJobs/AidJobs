"""Reading one job page for the per-job check. Ported from the trial of 30 December 2026.

Pure functions. No network and no database.
"""
from __future__ import annotations

import difflib
import html
import json
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, unquote, urlsplit

from bs4 import BeautifulSoup

from contracts import job_check_urls as urls

# Bounds on the text compared, so an odd page cannot make matching slow.
_MAX_TITLE = 400
_MAX_CANDIDATE = 600
_MAX_H1 = 10
_SHELL_CHARS = 400
_MAX_CONTROLS = 5000


def norm(value) -> str:
    text = html.unescape(html.unescape(str(value or "")))
    text = unicodedata.normalize("NFKD", text)
    if not text.isascii():
        text = "".join(c for c in text
                       if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")
    text = text.lower().replace("&", " and ")
    return " ".join(re.findall(r"[^\W_]+", text))


def title_matches(title, candidate) -> bool:
    if not isinstance(candidate, str) or not isinstance(title, str):
        return False
    t, c = norm(title[:_MAX_TITLE]), norm(candidate[:_MAX_CANDIDATE])
    if not t or not c:
        return False
    if t == c or f" {t} " in f" {c} ":
        return True
    tw, cw = t.split(), c.split()
    if len(tw) < 3:
        return False
    # A truncated stored title or a minor edit.
    if len(cw) >= 3 and len(c) >= 0.7 * len(t) and f" {c} " in f" {t} ":
        return True
    n = len(tw)
    matcher = difflib.SequenceMatcher(None, t)
    for i in range(0, max(1, len(cw) - n + 1)):
        matcher.set_seq2(" ".join(cw[i:i + n]))
        if (matcher.real_quick_ratio() >= 0.88 and matcher.quick_ratio() >= 0.88
                and matcher.ratio() >= 0.88):
            return True
    return False


_NOUN = (r"(?:job|position|posting|vacancy|role|opening|opportunity|advert|advertisement|post"
         r"|requisition|listing|offer)")
_CLOSED = [re.compile(p) for p in (
    rf"\b(?:this|the) (?:job )?{_NOUN}(?: posting| opening| listing| advert| advertisement)?"
    r"(?: you (?:are|were) looking for| you requested"
    r"| you are trying to (?:view|apply for|access))?"
    r" (?:is|has|was|has been|was already|is already) (?:now |already |been )?"
    r"(?:closed|filled|expired|removed|archived"
    r"|no longer (?:available|open|active|accepting|listed|advertised)"
    r"|not (?:available|found|active|open))",
    rf"\b(?:this|the) (?:job )?{_NOUN}(?: posting)? (?:has )?(?:expired|closed)\b",
    rf"\b(?:this|the) (?:job )?{_NOUN}(?: posting)?(?: that)? you (?:are|were|re) looking for "
    r"(?:does not|doesn t|no longer|cannot|can t|could not|couldn t|is not|isn t|may have)",
    r"\b(?:job|position|posting|vacancy|requisition) (?:not found|no longer available"
    r"|has been filled|has expired|is closed"
    r"|is no longer (?:available|open|active|accepting))",
    r"\bno longer accepting applications\b",
    r"\bapplications? (?:for this (?:job|position|role|vacancy|post) )?(?:are|is|have|has) "
    r"(?:now )?(?:been )?closed\b",
    r"\b(?:we|i) (?:can t|cannot|couldn t|could not|are unable to) find (?:that|this|the) "
    r"(?:job|position|posting|vacancy|page)",
    r"\bthe page you (?:are|were|re) looking for (?:doesn t|does not|cannot|can t|could not"
    r"|couldn t|no longer|isn t|is not|might|may)",
    r"\b(?:this|the) page (?:doesn t|does not|no longer) exist",
    r"\b(?:cette offre|ce poste|cette annonce|l offre)(?: d emploi)? "
    r"(?:n est plus (?:disponible|en ligne|active)|est (?:pourvue|pourvu|expir|clotur|ferme)"
    r"|a expir)",
    r"\b(?:esta oferta|este puesto|esta vacante) (?:ya no est|ha expirado|est cerrad)",
)]
_SORRY_START = re.compile(r"\b(?:sorry|unfortunately|oops)\b")
_SORRY = re.compile(
    r"(?:sorry|unfortunately|oops)\b.{0,80}\b(?:job|position|posting|vacancy)\b.{0,60}"
    r"\b(?:filled|closed|expired|no longer|not available|removed)")
_HEAD_CLOSED = re.compile(
    r"\b(?:page not found|404|not found|job expired|expired job|vacancy closed|job closed"
    r"|position filled|position closed)\b")

# --- live Apply controls -------------------------------------------------------------------

_APPLY_TEXT = re.compile(
    r"(?:(?:i want to |i m interested |click here to |click to )?"
    r"(?:easy |quick |one click )?apply"
    r"(?: now| online| here| today| manually"
    r"| (?:for|to)(?: (?:this|the))?(?: (?:job|position|role|vacancy|post|opening|opportunity"
    r"|posting|advert))?(?: now)?"
    r"| (?:with|using|via) (?:linkedin|indeed|seek|resume|cv))?"
    r"|(?:start|submit|begin|send)(?: (?:my|your|an|the))? application"
    r"|(?:je )?(?:postuler|postulez|postule|candidater)(?: (?:maintenant|en ligne|ici"
    r"|(?:a|pour|sur) (?:ce|cette|cet|l) (?:poste|offre|emploi|annonce)))?"
    r"|(?:deposer|envoyer|soumettre) (?:ma |une |votre )?candidature"
    r"|(?:postular|postularse|postulate|postula|postule|aplicar|aplica|inscribirse"
    r"|inscribete|candidate se|candidatar se|candidatar|candidata te|inscreva se)"
    r"(?: ahora| agora| ya| online| en linea|(?:a|para) (?:esta|este) (?:oferta|puesto"
    r"|vacante|vaga|empleo))?"
    r"|enviar (?:mi )?(?:solicitud|candidatura)"
    r"|(?:jetzt |online |hier )?bewerben|(?:jetzt |online )?bewerbung (?:absenden|starten))")
_APPLY_CLASS = re.compile(r"dialogapplybtn|jv-button-apply$|applybutton|apply-button|btn-apply")
_NOT_APPLY = re.compile(
    r"\b(?:how|later|process|faq|faqs|general|spontaneous|speculative|filter|filters|search"
    r"|tips|guide|guidance|comment|como|wie)\b")
_SF_APPLY = re.compile(r"/talentcommunity/apply/[0-9]+")
_JOB_APPLY = re.compile(r"/(?:[^/]*[0-9][^/]*)/(?:apply|applications/new)/?$")


def _attr(tag, name: str) -> str:
    value = tag.get(name)
    if isinstance(value, list):
        return " ".join(value)
    return value or ""


def _disabled(tag) -> bool:
    classes = _attr(tag, "class").lower()
    return (tag.has_attr("disabled") or tag.has_attr("hidden")
            or _attr(tag, "aria-disabled").lower() == "true"
            or "disabled" in classes.split() or "btn-disabled" in classes
            or "display:none" in _attr(tag, "style").replace(" ", "").lower())


def _label(tag) -> str:
    parts, size = [], 0
    for piece in tag.stripped_strings:
        parts.append(piece)
        size += len(piece)
        if size > 80:
            break
    return " ".join(parts)


def _is_apply(tag) -> bool:
    if tag.name == "input":
        if _attr(tag, "type").lower() not in ("submit", "button"):
            return False
        label = _attr(tag, "value")
    else:
        label = _label(tag) or _attr(tag, "aria-label") or _attr(tag, "title")
    if len(label) > 80:
        return False
    text = norm(label)
    if _NOT_APPLY.search(text) or _disabled(tag):
        return False
    if _APPLY_TEXT.fullmatch(text):
        return True
    classes = _attr(tag, "class").lower().split()
    if any("later" in c for c in classes):
        return False
    if any(_APPLY_CLASS.search(c) for c in classes):
        return True
    href = _attr(tag, "href").split("?", 1)[0].split("#", 1)[0]
    return bool(_SF_APPLY.search(href) or _JOB_APPLY.search(href))


def _has_apply(soup) -> bool:
    controls = soup.find_all(["a", "button", "input"], limit=_MAX_CONTROLS)
    controls += soup.find_all(attrs={"role": "button"}, limit=_MAX_CONTROLS)
    if len(controls) >= _MAX_CONTROLS:
        return True  # too many to rule one out
    return any(_is_apply(tag) for tag in controls)


# --- page facts ----------------------------------------------------------------------------


@dataclass
class Page:
    title: str = ""
    og_title: str = ""
    h1: list[str] = field(default_factory=list)
    postings: list[str] = field(default_factory=list)
    text: str = ""
    noindex: bool = False
    has_apply: bool = False


def _walk_ld(node, out: list[str], depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(node, list):
        for item in node:
            _walk_ld(item, out, depth + 1)
    elif isinstance(node, dict):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "JobPosting" in kinds:
            title = node.get("title")
            out.append(title if isinstance(title, str) else "")
        for key in ("@graph", "mainEntity", "itemListElement", "item"):
            if key in node:
                _walk_ld(node[key], out, depth + 1)


def _postings(soup) -> list[str]:
    out: list[str] = []
    for script in soup.find_all("script", type=re.compile(r"ld\+json", re.I)):
        raw = script.string or script.get_text()
        try:
            _walk_ld(json.loads(raw, strict=False), out)
        except (ValueError, RecursionError):
            if "JobPosting" in raw:
                match = re.search(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
                if match:
                    try:
                        out.append(json.loads(f'"{match.group(1)}"'))
                    except ValueError:
                        out.append(match.group(1))
    return out


def _closed_phrase(page: Page) -> bool:
    text = norm(" ".join([page.text, page.title, page.og_title, *page.h1]))
    if any(pattern.search(text) for pattern in _CLOSED):
        return True
    return any(_SORRY.match(text, m.start()) for m in _SORRY_START.finditer(text))


def _head_closed(page: Page, title: str) -> bool:
    return any(_HEAD_CLOSED.search(norm(h)) and not title_matches(title, h)
               for h in [page.title, *page.h1])


def read_page(body: str, title: str) -> tuple[Page, str]:
    """The page's facts and the closed notice it carries ('' when none)."""
    soup = BeautifulSoup(body, "lxml")
    page = Page()
    if soup.title:
        page.title = soup.title.get_text(" ", strip=True)[:_MAX_CANDIDATE]
    for meta in soup.find_all("meta"):
        key = (_attr(meta, "property") or _attr(meta, "name")).strip().lower()
        content = _attr(meta, "content")
        if key == "og:title" and not page.og_title:
            page.og_title = content[:_MAX_CANDIDATE]
        elif key == "robots" and "noindex" in content.lower():
            page.noindex = True
    page.postings = _postings(soup)
    page.h1 = [h.get_text(" ", strip=True)[:_MAX_CANDIDATE]
               for h in soup.find_all("h1", limit=_MAX_H1)]
    for tag in soup(["script", "style", "noscript", "template", "svg", "head"]):
        tag.decompose()
    page.text = " ".join(soup.get_text(" ").split())
    notice = ""
    if _head_closed(page, title):
        notice = "closed_heading"
    elif _closed_phrase(page):
        notice = "closed_phrase"
    if notice:
        page.has_apply = _has_apply(soup)
    return page, notice


# --- redirects -----------------------------------------------------------------------------

_LISTING = frozenset({
    "jobs", "careers", "career", "vacancies", "vacancy", "search", "searchresults", "apply",
    "openings", "opportunities", "positions", "home", "job-openings", "current-openings",
    "job-search", "search-results", "en", "en-us", "fr", "es", "index", "jobsearch",
    "open-positions", "job", "listing", "listings", "vacancy-search-results",
})
_ERROR = frozenset({
    "404", "410", "error", "errors", "errorpage", "error-page", "404-error", "error404",
    "error-404", "page-404", "notfound", "not-found", "pagenotfound", "page-not-found",
    "jobnotfound", "job-not-found", "vacancy-not-found", "vacancynotfound",
    "position-not-found", "posting-not-found", "invalidurl", "invalid-url", "expired",
    "jobexpired", "job-expired", "expired-job", "vacancy-expired", "closed", "jobclosed",
    "job-closed", "vacancy-closed", "position-closed", "position-filled", "job-filled",
})
_LOGIN = frozenset({
    "login", "log-in", "signin", "sign-in", "sso", "auth", "oauth", "oauth2", "authenticate",
    "authentication", "saml", "saml2", "maintenance", "site-maintenance", "captcha",
    "challenge", "cdn-cgi",
})
_LOGIN_HOSTS = frozenset({"login", "signin", "sso", "auth", "maintenance"})
_ERROR_KEYS = frozenset({"error", "notfound", "jobnotfound", "expired", "jobexpired",
                         "jobclosed", "pagenotfound"})
_OFF = frozenset({"", "false", "0", "no"})
_ID_KEYS = frozenset({"gh_jid", "rid", "id", "jobid", "jid", "req"})


def _segments(path: str) -> list[str]:
    return [unquote(s).lower() for s in path.split("/") if s]


def _marker(segment: str) -> str:
    return re.sub(r"\.(?:html?|aspx?|php|jsp|do)$", "", segment).replace("_", "-")


def _query(query: str) -> dict[str, str]:
    return {k.lower(): v for k, v in parse_qsl(query, keep_blank_values=True)}


def _keeps_id(job_id: str, segments: list[str], query: dict[str, str]) -> bool:
    job_id = job_id.lower()
    if job_id in (v.lower() for k, v in query.items() if k in _ID_KEYS):
        return True
    for segment in segments:
        if segment == job_id:
            return True
        if len(job_id) >= 5 and re.search(
                rf"(?<![a-z0-9]){re.escape(job_id)}(?![a-z0-9])", segment):
            return True
    return False


def redirect_kind(system: str, start: str, final: str) -> str | None:
    """None for the same job page; else 'error', 'login', 'listing' or 'other'."""
    if not final or final == start:
        return None
    try:
        a, b = urlsplit(start), urlsplit(final)
        host_b = (b.hostname or "").lower()
    except ValueError:
        return "other"
    sa, sb = _segments(a.path), _segments(b.path)
    qa, qb = _query(a.query), _query(b.query)
    if sa == sb and (a.query == b.query or not a.query or a.query in b.query):
        return None

    new = [_marker(s) for s in sb if s not in sa]
    if any(s in _ERROR for s in new) or any(
            re.sub(r"[-_]", "", k) in _ERROR_KEYS and v.lower() not in _OFF and qa.get(k) != v
            for k, v in qb.items()):
        return "error"
    if any(s in _LOGIN for s in new) or (
            host_b != (a.hostname or "").lower() and host_b.split(".")[0] in _LOGIN_HOSTS):
        return "login"

    key = urls.job_key(system, start)
    ids_a = {k: v for k, v in qa.items() if k in _ID_KEYS}
    if ids_a and all(qb.get(k) == v for k, v in ids_a.items()):
        return None
    if key and system != "sites":
        if _keeps_id(key[1], sb, qb):
            return None
    else:
        tokens = [t for s in sa for t in re.findall(r"[a-z0-9]{6,}|\d{3,}", s)
                  if re.search(r"\d", t)]
        if any(_keeps_id(t, sb, qb) for t in tokens):
            return None
        if not tokens and not ids_a and sa and sb and sa[-1] == sb[-1]:
            return None
    if (not sb or _marker(sb[-1]) in _LISTING
            or (len(sb) < len(sa) and sa[:len(sb)] == sb)
            or (ids_a and not qb)):
        return "listing"
    return "other"


# --- verdict -------------------------------------------------------------------------------

_WORKDAY_FLAG = re.compile(r"postingAvailable:\s*(true|false)")


def _is_json(body: str) -> bool:
    if body.lstrip()[:1] not in ("{", "["):
        return False
    try:
        json.loads(body)
    except (ValueError, RecursionError):
        return False
    return True


def judge(system: str, validated: bool, title: str, start: str, final: str,
          headers: dict[str, str], body: str) -> tuple[str, str]:
    """(verdict, reason) for an HTTP 200 page."""

    def closed(reason: str) -> tuple[str, str]:
        return ("closed", reason) if validated else ("unknown", "unvalidated_closed")

    kind = redirect_kind(system, start, final)
    if kind == "error":
        return closed("redirect_error")
    if kind == "login":
        return "unknown", "redirect_login"
    if _is_json(body):
        return "unknown", "unexpected_body"

    page, notice = read_page(body, title)
    if system == "workday" and not page.postings:
        flag = _WORKDAY_FLAG.search(body)
        if flag and flag.group(1) == "false":
            return closed("workday_unavailable")
    if kind == "listing":
        return closed("redirect_listing")
    if notice:
        if validated and page.has_apply:
            return "unknown", "closed_with_apply"
        return closed(notice)

    posted = any(title_matches(title, p) for p in page.postings)
    if kind == "other":
        if not (posted and len(page.postings) == 1):
            return "unknown", "redirect_other"
        reason = "moved_posting"
    elif posted:
        if len(page.postings) > 2:
            return "unknown", "many_postings"
        reason = "posting"
    elif any(title_matches(title, h) for h in (page.title, page.og_title, *page.h1)):
        reason = "title"
    elif len(page.text) < _SHELL_CHARS:
        return "unknown", "empty_shell"
    else:
        return "unknown", "no_evidence"

    if system == "lever" and (page.noindex
                              or "noindex" in headers.get("x-robots-tag", "").lower()):
        return "unknown", "lever_noindex"
    return "open", reason
