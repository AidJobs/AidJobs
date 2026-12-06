"""US NGO careers discovery for the 607 heuristic /careers rows (read-only).

Approved 5 December 2026: fetch employer careers pages under the step F policy, find
recruitment-system catalogue URLs, classify, and probe feeds the crawler can already read.

  python tools/survey/us_ngo_discover.py fetch [--limit N] [--resume]
  python tools/survey/us_ngo_discover.py classify
  python tools/survey/us_ngo_discover.py probe

Raw responses stay under tools/survey/raw/us-ngo-discover/ (git-ignored). Outputs go to
docs/architecture/source-survey/us-ngo-discover-*.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

HERE = Path(__file__).resolve().parent
SURVEY = HERE.parents[1] / "docs" / "architecture" / "source-survey"
RAW = HERE / "raw" / "us-ngo-discover"
sys.path.insert(0, str(HERE))

import confirm  # noqa: E402
from careers import board_url, strip_query, system_of, tenant_of  # noqa: E402
from confirm import (  # noqa: E402
    Fetcher,
    bot_protection,
    feed_for,
    links_of,
    page_facts,
    robots_verdict,
    safe_name,
    service_of,
    tally,
)

# Bulk discovery across hundreds of unrelated hosts: stop only on one host hammering us,
# or a long mixed refusal streak. Do not abort the whole 607 on three Cloudflare sites.
STOP_SAME_HOST = 3
STOP_ANY_REFUSALS = 20
STOP_FAILURES = 15  # DNS/timeout noise across many hosts; higher than step F's 5


def bulk_run_stop(refusals: list[tuple[str, str]]) -> str:
    if len(refusals) >= STOP_ANY_REFUSALS:
        return f"{len(refusals)} refusals in a row"
    last = refusals[-STOP_SAME_HOST:]
    if len(last) == STOP_SAME_HOST and len({host for host, _ in last}) == 1:
        return f"{STOP_SAME_HOST} refusals in a row from {last[0][0]}"
    return ""

CLASSIFIED = SURVEY / "us-ngo-652-classified.csv"
OBS_CSV = SURVEY / "us-ngo-discover-observations.csv"
DISCOVERED_CSV = SURVEY / "us-ngo-discover-results.csv"
PROBE_CSV = SURVEY / "us-ngo-discover-probe-results.csv"
WAVE_CSV = SURVEY / "us-ngo-discover-wave-ready.csv"

# Compact fallbacks when the seed /careers URL 404s or yields no ATS. Thorough, not exhaustive
# spray: same-site career links discovered on the page are followed first.
PATH_FALLBACKS = [
    "jobs", "job-openings", "opportunities", "vacancies", "employment",
    "work-with-us", "work-for-us", "join-us", "join-our-team",
    "about/careers", "about-us/careers", "who-we-are/careers",
    "get-involved/careers", "about/jobs", "about-us/jobs", "our-work/careers",
]
MAX_PAGES_PER_ORG = 4  # robots excluded; enough for seed + follows + one alternate host
JUNK_LINK = re.compile(
    r"\{\{|\}\}|favicon|javascript:|mailto:|tel:|data:|\s|\%7b|\%7d",
    re.IGNORECASE,
)

READY_READERS = {"Greenhouse", "Workable", "Lever"}
ALLOWLIST_READERS = {"BambooHR", "Jobvite"}
NEW_READERS = {"SmartRecruiters", "Ashby", "Recruitee", "Pinpoint", "Zoho Recruit",
               "Breezy", "JazzHR", "Paylocity", "Dayforce", "Cornerstone", "Taleo",
               "Oracle Recruiting Cloud", "UKG UltiPro", "Avature", "Phenom", "PageUp",
               "Oleeo", "Webcruiter", "Talentsoft"}
SUPPORTED_COOLDOWN = {"Workday", "iCIMS", "SuccessFactors", "Teamtailor", "Personio"}

OBS_FIELDS = [
    "org_id", "org_name", "website_domain", "seed_url", "tried_url", "attempt", "robots",
    "status", "final_url", "redirects", "system", "system_evidence", "listing", "jobs_seen",
    "catalogue_url", "bot_protection", "error", "stop_reason",
]
RESULT_FIELDS = [
    "org_id", "org_name", "website_domain", "seed_url", "best_page", "system", "catalogue_url",
    "listing", "jobs_seen_on_page", "feed_jobs", "status_bucket", "evidence", "pages_tried",
    "bot_protection", "note",
]


def load_targets() -> list[dict]:
    rows = list(csv.DictReader(CLASSIFIED.open(encoding="utf-8")))
    return [r for r in rows if r.get("status") == "needs_careers_discovery"]


def org_raw(org_id: str) -> Path:
    return RAW / "orgs" / f"{safe_name(org_id)}.json"


def catalogue_from_url(url: str) -> tuple[str, str]:
    """(system, catalogue board URL) when the address names a recruitment account."""
    path = urlsplit(url).path.lower()
    if path.endswith((".js", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico",
                      ".woff", ".woff2", ".map", ".json")):
        return "", ""
    if "/assets/" in path or "/static/" in path or "/scripts/" in path:
        return "", ""
    system, account, site = tenant_of(url)
    if not system:
        return "", ""
    if account in {"assets", "static", "scripts", "cdn", "www", "app", "api", "embed"}:
        return "", ""
    if system in READY_READERS | ALLOWLIST_READERS | NEW_READERS | SUPPORTED_COOLDOWN | {
        "BambooHR", "Workday", "iCIMS", "Teamtailor", "Personio", "SuccessFactors",
    }:
        # Prefer a board URL built from the account; fall back to stripped URL.
        if account:
            fake = {"tenant": account, "example": url, "sites": site or ""}
            try:
                built = board_url(system, fake)
            except Exception:  # noqa: BLE001
                built = ""
            if built:
                return system, strip_query(built)
        # BambooHR and host-named systems: strip to careers root when possible.
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if system == "BambooHR" and host.endswith(".bamboohr.com"):
            return system, f"https://{host}/careers"
        if system == "Workable" and host == "apply.workable.com":
            segs = [s for s in parts.path.split("/") if s]
            if segs and segs[0] not in ("j", "api"):
                return system, f"https://apply.workable.com/{segs[0]}/"
        if system == "Greenhouse":
            segs = [s for s in parts.path.split("/") if s]
            if segs:
                eu = ".eu" if ".eu." in host else ""
                return system, f"https://job-boards{eu}.greenhouse.io/{segs[0]}"
        if system == "Lever" and "lever.co" in host:
            segs = [s for s in parts.path.split("/") if s]
            if segs:
                return system, f"https://jobs.lever.co/{segs[0]}"
        return system, strip_query(url)
    return system, strip_query(url)


def careerish_path(url: str) -> bool:
    path = urlsplit(url).path.lower()
    return bool(re.search(
        r"/(?:careers?|jobs?|vacancies|employment|work-with-us|work-for-us|join-us|"
        r"recruitment|opportunities|opportunities|nous-rejoindre|karriere|stellen|"
        r"vacatures|empleo|emplois?|trabaja)",
        path,
    ))


def prefer_host(seed: str, domain: str) -> str:
    """Host to use for path fallbacks: prefer the seed's host, else www."""
    host = (urlsplit(seed).hostname or "").lower()
    if host:
        return host
    return f"www.{domain}"


def initial_queue(seed: str, domain: str) -> list[str]:
    """Start with the seed only; fallbacks are added after we see the seed's response."""
    domain = domain.lower().removeprefix("www.")
    seed = seed or f"https://www.{domain}/careers"
    return [strip_query(seed)]


def fallback_queue(seed: str, domain: str, seed_status: int | None, seed_was_ats: bool) -> list[str]:
    """Extra URLs after the seed. Same-site career links from the page are inserted separately."""
    if seed_was_ats:
        return []
    domain = domain.lower().removeprefix("www.")
    host = prefer_host(seed, domain)
    scheme = urlsplit(seed).scheme or "https"
    out: list[str] = []
    seen: set[str] = set()
    seed_key = strip_query(seed).lower().rstrip("/")

    def add(url: str) -> None:
        u = strip_query(url)
        if not u:
            return
        key = u.lower().rstrip("/")
        if key in seen or key == seed_key:
            return
        seen.add(key)
        out.append(u)

    seed_missed = seed_status in (404, 410) or (
        isinstance(seed_status, int) and seed_status >= 400
    )
    seed_unreachable = seed_status is None
    if seed_missed or seed_unreachable:
        # Seed path wrong or host blocked: strongest path alternates + careers host.
        for slug in ("jobs", "about/careers", "about-us/careers", "who-we-are/careers",
                     "work-with-us", "employment"):
            add(f"{scheme}://{host}/{slug}")
        add(f"{scheme}://careers.{domain}/")
        add(f"{scheme}://jobs.{domain}/")
        add(f"{scheme}://{host}/")
    else:
        # Seed answered, no ATS yet: /jobs once + careers subdomain (page links queued first).
        if not seed_key.endswith("/jobs"):
            add(f"{scheme}://{host}/jobs")
        add(f"{scheme}://careers.{domain}/")
    return out


ATS_IN_HTML = re.compile(
    r"https?://(?:job-boards(?:\.eu)?\.greenhouse\.io|boards(?:\.eu)?\.greenhouse\.io)/[a-z0-9-]+"
    r"|https?://apply\.workable\.com/[a-z0-9-]+/?"
    r"|https?://jobs(?:\.eu)?\.lever\.co/[a-z0-9-]+"
    r"|https?://jobs\.ashbyhq\.com/[a-z0-9-]+"
    r"|https?://jobs\.smartrecruiters\.com/[a-z0-9-]+"
    r"|https?://careers\.smartrecruiters\.com/[a-z0-9-]+"
    r"|https?://jobs\.jobvite\.com/[a-z0-9-]+/"
    r"|https?://[a-z0-9-]+\.bamboohr\.com/(?:careers|jobs)"
    r"|https?://[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com/[^\s\"'<>]+"
    r"|https?://careers-[a-z0-9-]+\.icims\.com/[^\s\"'<>]*"
    r"|https?://[a-z0-9-]+\.teamtailor\.com/"
    r"|https?://[a-z0-9-]+\.jobs\.personio\.(?:de|com)/?",
    re.IGNORECASE,
)


def extract_catalogues(final_url: str, text: str) -> list[tuple[str, str, str]]:
    """(system, catalogue_url, evidence) from the final URL, links, and raw ATS URLs in HTML."""
    found: list[tuple[str, str, str]] = []
    seen: set[str] = set()

    def consider(url: str, evidence: str) -> None:
        system, cat = catalogue_from_url(url)
        if not system or not cat:
            return
        key = cat.lower()
        if key in seen:
            return
        seen.add(key)
        found.append((system, cat, evidence))

    consider(final_url, f"final URL on {urlsplit(final_url).hostname}")
    for link in links_of(text, final_url):
        if system_of(link):
            consider(link, f"link to {urlsplit(link).hostname}")
    for match in ATS_IN_HTML.finditer(text):
        consider(match.group(0), "URL in page HTML")
    return found


def load_robots(fetcher: Fetcher, cache: dict[str, dict], host: str, scheme: str) -> dict:
    if host in cache:
        return cache[host]
    path = RAW / "robots" / f"{safe_name(host)}.json"
    if path.exists():
        cache[host] = json.loads(path.read_text(encoding="utf-8"))
        return cache[host]
    r = fetcher.get(f"{scheme}://{host}/robots.txt", "robots.txt")
    text = r["body"].decode("utf-8", "replace")
    cache[host] = {
        "status": r["status"], "error": r["error"],
        "text": text if r["status"] == 200 else "",
        "bot_protection": bot_protection(r["status"], r["headers"], text)
        if r["status"] != 200 else "",
        "server": r["headers"].get("server", ""),
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if r["status"] is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache[host]), encoding="utf-8")
    return cache[host]


def fetch_one(args) -> int:
    targets = load_targets()
    fetcher = Fetcher(RAW / "requests.log")
    robots_cache: dict[str, dict] = {}
    refusals: list[tuple[str, str]] = []
    failures = done = 0
    RAW.mkdir(parents=True, exist_ok=True)

    for row in targets:
        org_id = row["org_id"]
        target = org_raw(org_id)
        if target.exists() and not getattr(args, "force", False):
            continue
        if args.limit is not None and done >= args.limit:
            break

        domain = (row.get("website_domain") or "").lower().removeprefix("www.")
        seed = row.get("careers_url") or f"https://www.{domain}/careers"
        queue = initial_queue(seed, domain)
        attempts: list[dict] = []
        catalogues: list[tuple[str, str, str]] = []
        tried: set[str] = set()
        stop_reason = ""
        pages_fetched = 0
        seeded_fallbacks = False
        qi = 0

        while qi < len(queue):
            if pages_fetched >= MAX_PAGES_PER_ORG:
                stop_reason = "page budget"
                break
            if catalogues:
                break
            url = queue[qi]
            qi += 1
            key = strip_query(url).lower().rstrip("/")
            if key in tried:
                continue
            tried.add(key)

            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
            if not host:
                continue
            scheme = parts.scheme or "https"
            robots_path = RAW / "robots" / f"{safe_name(host)}.json"
            asked = host not in robots_cache and not robots_path.exists()
            cached = load_robots(fetcher, robots_cache, host, scheme)
            verdict = robots_verdict(cached["status"], cached["text"], url)
            attempt = {
                "tried_url": strip_query(url), "robots": verdict, "status": "",
                "final_url": "", "redirects": "", "system": "", "system_evidence": "",
                "listing": "", "jobs_seen": "", "catalogue_url": "", "bot_protection": "",
                "error": cached.get("error") or "",
            }
            if asked:
                refusals, failures = tally(
                    refusals, failures,
                    (host, service_of(cached.get("bot_protection", ""), cached.get("server", "")))
                    if verdict == "refused" else None,
                    cached.get("status") is None and bool(cached.get("error")),
                )
            if verdict != "allowed":
                attempt["error"] = attempt["error"] or f"robots {verdict}"
                attempts.append(attempt)
                why = bulk_run_stop(refusals)
                if why or failures >= STOP_FAILURES:
                    stop_reason = why or f"{failures} network failures in a row"
                    break
                # Same host will keep failing robots; drop it and jump to subdomains/home.
                queue = [u for u in queue if (urlsplit(u).hostname or "").lower() != host]
                if not seeded_fallbacks:
                    seeded_fallbacks = True
                    for extra in fallback_queue(seed, domain, None, False):
                        ek = strip_query(extra).lower().rstrip("/")
                        eh = (urlsplit(extra).hostname or "").lower()
                        if ek not in tried and eh != host:
                            queue.append(extra)
                continue

            pages_fetched += 1
            r = fetcher.get(url, org_id)
            body = r.pop("body")
            text = body.decode("utf-8", "replace")
            protection = bot_protection(r["status"], r["headers"], text)
            r["bot_protection"] = protection
            (RAW / "bodies").mkdir(parents=True, exist_ok=True)
            (RAW / "bodies" / f"{safe_name(org_id)}__{len(attempts)}.bin").write_bytes(body)

            refused = r["status"] in (403, 429) or bool(protection)
            refusals, failures = tally(
                refusals, failures,
                (host, service_of(protection, r["headers"].get("server", "")))
                if refused else None,
                r["status"] is None and bool(r["error"]),
            )
            facts: dict = {}
            if r["status"] == 200 and not protection:
                facts = page_facts(r.get("final_url") or url, text)
                cats = extract_catalogues(r.get("final_url") or url, text)
                if cats:
                    catalogues.extend(cats)
                    attempt["catalogue_url"] = cats[0][1]
                else:
                    insert_at = qi
                    added = 0
                    for link in links_of(text, r.get("final_url") or url):
                        if added >= 3:
                            break
                        if JUNK_LINK.search(link):
                            continue
                        lh = (urlsplit(link).hostname or "").lower()
                        if not ((lh == host or lh.endswith("." + domain) or lh == domain)
                                and careerish_path(link)):
                            continue
                        # Stay on listing roots; skip deep category/job detail paths.
                        path = urlsplit(link).path.lower().rstrip("/")
                        depth = len([p for p in path.split("/") if p])
                        if depth > 3:
                            continue
                        link = strip_query(link)
                        lk = link.lower().rstrip("/")
                        if lk in tried or any(
                            lk == strip_query(u).lower().rstrip("/") for u in queue
                        ):
                            continue
                        queue.insert(insert_at, link)
                        insert_at += 1
                        added += 1
            attempt.update(
                status=r.get("status") or "",
                final_url=strip_query(r.get("final_url") or ""),
                redirects=r.get("redirects") or "",
                system=facts.get("system", ""),
                system_evidence=facts.get("system_evidence", ""),
                listing=facts.get("listing", ""),
                jobs_seen=facts.get("jobs_seen", ""),
                bot_protection=protection,
                error=r.get("error") or "",
            )
            attempts.append(attempt)

            if not seeded_fallbacks:
                seeded_fallbacks = True
                for extra in fallback_queue(
                    seed, domain, r.get("status"), bool(catalogues),
                ):
                    if strip_query(extra).lower().rstrip("/") not in tried:
                        queue.append(extra)

            why = bulk_run_stop(refusals)
            if why or failures >= STOP_FAILURES:
                stop_reason = why or f"{failures} network failures in a row"
                break
            if refused:
                queue = [u for u in queue if (urlsplit(u).hostname or "").lower() != host]
            err = (r.get("error") or "").lower()
            if r.get("status") is None and ("dns" in err or "name or service" in err
                                            or "getaddrinfo" in err or "nodename" in err):
                queue = [u for u in queue if (urlsplit(u).hostname or "").lower() != host]

        record = {
            "org_id": org_id,
            "org_name": row.get("org_name", ""),
            "website_domain": domain,
            "seed_url": seed,
            "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "attempts": attempts,
            "catalogues": [
                {"system": s, "catalogue_url": c, "evidence": e} for s, c, e in catalogues
            ],
            "stop_reason": stop_reason,
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(record, indent=1), encoding="utf-8")
        done += 1
        cat = catalogues[0][1] if catalogues else ""
        print(
            f"{done} {org_id}: pages={len(attempts)} "
            f"system={catalogues[0][0] if catalogues else '-'} "
            f"cat={cat or '-'} stop={stop_reason or 'ok'}",
            flush=True,
        )
        if stop_reason and ("refusals" in stop_reason or "failures" in stop_reason):
            print(f"stopped: {stop_reason}")
            return 1
    print(f"{done} organisations read")
    return 0


def status_bucket(system: str, catalogue: str, feed_jobs: int | None) -> str:
    if not system or not catalogue:
        return "no_ats_found"
    if system in READY_READERS:
        if feed_jobs is None:
            return "ready_reader_unprobed"
        if feed_jobs > 0:
            return "ready_to_onboard"
        return "ready_reader_zero_open"
    if system in ALLOWLIST_READERS:
        return "needs_allowlist_or_cooldown"
    if system in SUPPORTED_COOLDOWN:
        return "supported_needs_cooldown_or_probe"
    if system in NEW_READERS or system_of(catalogue):
        if system.startswith("own"):
            return "own_site_or_unknown"
        return "needs_new_reader"
    if system.startswith("own") or "not seen" in system:
        return "own_site_or_unknown"
    return "needs_new_reader"


def classify(_args=None) -> int:
    targets = {r["org_id"]: r for r in load_targets()}
    results = []
    obs_rows = []
    missing = []
    for org_id, base in targets.items():
        path = org_raw(org_id)
        if not path.exists():
            missing.append(org_id)
            continue
        rec = json.loads(path.read_text(encoding="utf-8"))
        cats = rec.get("catalogues") or []
        best_system = cats[0]["system"] if cats else ""
        best_cat = cats[0]["catalogue_url"] if cats else ""
        evidence = cats[0]["evidence"] if cats else ""
        best_page = ""
        listing = ""
        jobs_seen = ""
        protection = ""
        for i, a in enumerate(rec.get("attempts") or [], start=1):
            obs_rows.append({
                "org_id": org_id,
                "org_name": rec.get("org_name") or base.get("org_name", ""),
                "website_domain": rec.get("website_domain") or base.get("website_domain", ""),
                "seed_url": rec.get("seed_url") or base.get("careers_url", ""),
                "tried_url": a.get("tried_url", ""),
                "attempt": i,
                "robots": a.get("robots", ""),
                "status": a.get("status", ""),
                "final_url": a.get("final_url", ""),
                "redirects": a.get("redirects", ""),
                "system": a.get("system", ""),
                "system_evidence": a.get("system_evidence", ""),
                "listing": a.get("listing", ""),
                "jobs_seen": a.get("jobs_seen", ""),
                "catalogue_url": a.get("catalogue_url", ""),
                "bot_protection": a.get("bot_protection", ""),
                "error": a.get("error", ""),
                "stop_reason": rec.get("stop_reason", ""),
            })
            if a.get("status") == 200 and not best_page:
                best_page = a.get("final_url") or a.get("tried_url") or ""
                listing = a.get("listing", "")
                jobs_seen = a.get("jobs_seen", "")
            if a.get("catalogue_url") and not best_page:
                best_page = a.get("final_url") or a.get("tried_url") or ""
            if a.get("bot_protection") and not protection:
                protection = a.get("bot_protection")
        # Prefer attempt that landed on the catalogue host.
        if best_cat:
            for a in rec.get("attempts") or []:
                if (a.get("catalogue_url") == best_cat
                        or (a.get("final_url") and best_cat in (a.get("final_url") or ""))):
                    best_page = a.get("final_url") or a.get("tried_url") or best_page
                    listing = a.get("listing") or listing
                    jobs_seen = a.get("jobs_seen") if a.get("jobs_seen") != "" else jobs_seen
                    break
        results.append({
            "org_id": org_id,
            "org_name": rec.get("org_name") or base.get("org_name", ""),
            "website_domain": rec.get("website_domain") or base.get("website_domain", ""),
            "seed_url": rec.get("seed_url") or base.get("careers_url", ""),
            "best_page": best_page,
            "system": best_system,
            "catalogue_url": best_cat,
            "listing": listing,
            "jobs_seen_on_page": jobs_seen,
            "feed_jobs": "",
            "status_bucket": status_bucket(best_system, best_cat, None),
            "evidence": evidence,
            "pages_tried": len(rec.get("attempts") or []),
            "bot_protection": protection,
            "note": "; ".join(
                f"{c['system']}:{c['catalogue_url']}" for c in cats[1:]
            ) if len(cats) > 1 else (rec.get("stop_reason") or ""),
        })

    _write(OBS_CSV, OBS_FIELDS, obs_rows)
    _write(DISCOVERED_CSV, RESULT_FIELDS, results)
    print(f"classified {len(results)}; missing raw {len(missing)}")
    print("buckets:", dict(Counter(r["status_bucket"] for r in results)))
    print("systems:", dict(Counter(r["system"] or "(none)" for r in results).most_common()))
    if missing:
        print(f"WARNING: {len(missing)} orgs not fetched yet")
    return 0


def _write(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fields})


def probe(_args=None) -> int:
    if not DISCOVERED_CSV.exists():
        print("run classify first")
        return 1
    rows = list(csv.DictReader(DISCOVERED_CSV.open(encoding="utf-8")))
    fetcher = Fetcher(RAW / "probe-requests.log")
    out = []
    wave = []
    for row in rows:
        system = row.get("system") or ""
        cat = row.get("catalogue_url") or ""
        if system not in READY_READERS or not cat:
            out.append({**row})
            continue
        system_feed, feed = feed_for(cat)
        feed_jobs = ""
        note = row.get("note", "")
        if not feed:
            row = {
                **row,
                "feed_jobs": "",
                "status_bucket": "ready_reader_unprobed",
                "note": (note + "; no feed_for").strip("; "),
            }
            out.append(row)
            continue
        # polite spacing already in Fetcher
        r = fetcher.get(feed, f"feed:{row['org_id']}")
        body = r.pop("body")
        if r.get("status") == 200:
            n = confirm.count_feed(system_feed or system, body)
            feed_jobs = "" if n is None else n
            bucket = status_bucket(system, cat, n)
        else:
            feed_jobs = ""
            bucket = "ready_reader_feed_error"
            note = (note + f"; feed {r.get('status') or r.get('error')}").strip("; ")
        updated = {
            **row,
            "feed_jobs": feed_jobs,
            "status_bucket": bucket,
            "note": note,
        }
        out.append(updated)
        if bucket == "ready_to_onboard":
            wave.append(updated)
        print(
            f"probe {row['org_name'][:40]}: {system} jobs={feed_jobs} -> {bucket}",
            flush=True,
        )
        time.sleep(0)  # Fetcher already spaces

    _write(DISCOVERED_CSV, RESULT_FIELDS, out)
    _write(PROBE_CSV, RESULT_FIELDS, [r for r in out if r.get("system") in READY_READERS])
    _write(WAVE_CSV, RESULT_FIELDS, wave)
    print(f"wave ready {len(wave)}")
    print("buckets:", dict(Counter(r["status_bucket"] for r in out)))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    fetch_p = sub.add_parser("fetch")
    fetch_p.add_argument("--limit", type=int, default=None)
    fetch_p.add_argument("--force", action="store_true")
    sub.add_parser("classify")
    sub.add_parser("probe")
    args = parser.parse_args()
    if args.command == "fetch":
        return fetch_one(args)
    if args.command == "classify":
        return classify(args)
    if args.command == "probe":
        return probe(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
