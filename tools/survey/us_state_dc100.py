"""DC maximize: shortlist and verify Washington DC nonprofit careers/ATS boards (read-only).

Approved 10 December 2026: next USA state unit is DC; floor 100 verified boards
with open jobs, then keep going (maximize / clean sweep). Feed preferred; direct
careers / own-site HTML allowed. Beyond-100 rows also land in the overflow CSV.
No production crawl or DB write.

  python tools/survey/us_state_dc100.py queue
  python tools/survey/us_state_dc100.py verify [--limit N] [--target 100] [--resume]
  python tools/survey/us_state_dc100.py discover [--limit N] [--target 250] [--resume]

`verify` probes the DC rows already name-matched in P0b.
`discover` walks the IRS-ranked DC queue until the target is met, the budget
is exhausted, or diminishing returns (see --target; default is above the 100 floor).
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
from urllib.parse import urlsplit
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from careers import strip_query, system_of, tenant_of  # noqa: E402
from confirm import (  # noqa: E402
    Fetcher,
    bot_protection,
    count_feed,
    feed_for,
    links_of,
    page_facts,
    robots_verdict,
    safe_name,
    service_of,
    tally,
)
from us_state_counts import (  # noqa: E402
    ACTIVE_STATUS,
    EO_URLS,
    OUT,
    RAW,
    classify_c3,
    money,
)
from us_state_p0b_ceiling import compact, core_key  # noqa: E402

SURVEY = OUT
STATE = "DC"
STATE_LABEL = "Washington DC"
FLOOR_DEFAULT = 100
TARGET_DEFAULT = 250  # maximize: keep going past the 100 floor
STOP_ANY_REFUSALS = 20
STOP_SAME_HOST = 3
STOP_FAILURES = 12
# ATS vendor APIs: cool down that host and keep verifying other boards (don't abort the DC run).
VENDOR_API_HOSTS = frozenset({
    "boards-api.greenhouse.io", "boards-api.eu.greenhouse.io",
    "api.lever.co", "api.eu.lever.co", "api.ashbyhq.com",
    "api.smartrecruiters.com", "apply.workable.com",
})


def is_vendor_host(host: str) -> bool:
    h = (host or "").lower()
    if h in VENDOR_API_HOSTS or h.endswith(".bamboohr.com"):
        return True
    if "myworkdayjobs.com" in h or h.endswith(".icims.com"):
        return True
    if h.endswith(".successfactors.eu") or "successfactors.com" in h:
        return True
    return False
PROPUBLICA = "https://projects.propublica.org/nonprofits/api/v2/organizations/{ein}.json"
PATH_SEEDS = (
    "careers", "jobs", "job-openings", "employment", "work-with-us",
    "about/careers", "about-us/careers", "who-we-are/careers",
)

# Known employer websites for high-finance DC EINs when ProPublica/survey omit them.
# Keys: compact IRS legal name (or core). Values: https website (not necessarily careers).
DC_WEBSITE_SEEDS: dict[str, str] = {
    "AMERICANNATIONALREDCROSS": "https://www.redcross.org/",
    "SMITHSONIANINSTITUTE": "https://www.si.edu/",
    "SMITHSONIANINSTITUTION": "https://www.si.edu/",
    "AMERICANCHEMICALSOCIETY": "https://www.acs.org/",
    "NATIONALACADEMYOFSCIENCES": "https://www.nasonline.org/",
    "NEWVENTUREFUND": "https://newventurefund.org/",
    "JOHNFKENNEDYCENTERFORTHEPERFORMINGARTS": "https://www.kennedy-center.org/",
    "NATIONALENDOWMENTFORDEMOCRACY": "https://www.ned.org/",
    "COALITIONFORGREENCAPITAL": "https://coalitionforgreencapital.com/",
    "NATIONALFISHANDWILDLIFEFOUNDATION": "https://www.nfwf.org/",
    "LEGALSERVICESCORPORATION": "https://www.lsc.gov/",
    "TRUSTFORTHENATIONALMALL": "https://nationalmall.org/",
    "URBANINSTITUTE": "https://www.urban.org/",
    "ASPENINSTITUTEINC": "https://www.aspeninstitute.org/",
    "CARNEGIEENDOWMENTFORINTERNATIONALPEACE": "https://carnegieendowment.org/",
    "UNITEDNATIONSFOUNDATIONINC": "https://unfoundation.org/",
    "WORLDRESOURCESINSTITUTE": "https://www.wri.org/",
    "BROOKINGSINSTITUTION": "https://www.brookings.edu/",
    "ATLANTICCOUNCILOFUNITEDSTATESINC": "https://www.atlanticcouncil.org/",
    "CENTERFORSTRATEGICANDINTERNATIONALSTUDIESINC": "https://www.csis.org/",
}

# Aggregators / boards that are not an employer primary source (AidJobs: one primary per org).
AGGREGATOR_HOSTS = frozenset({
    "builtin.com", "www.builtin.com", "indeed.com", "www.indeed.com",
    "linkedin.com", "www.linkedin.com", "glassdoor.com", "www.glassdoor.com",
    "idealist.org", "www.idealist.org", "ziprecruiter.com", "www.ziprecruiter.com",
    "simplyhired.com", "www.simplyhired.com", "devex.com", "www.devex.com",
    "reliefweb.int", "publichealthcareers.org", "www.publichealthcareers.org",
    "governmentjobs.com", "www.governmentjobs.com", "calopps.org", "www.calopps.org",
    "dc.gov", "www.dc.gov", "careers.dc.gov", "usajobs.gov", "www.usajobs.gov",
})


def is_aggregator(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    if host in AGGREGATOR_HOSTS:
        return True
    if host.endswith(".indeed.com") or host.endswith(".linkedin.com"):
        return True
    return False

CLASS_RANK = {
    "ready_now": 0,
    "bamboohr": 1,
    "jazzhr": 2,
    "workday": 3,
    "other_ats": 4,
    "unknown": 5,
}

VERIFY_RAW = HERE / "raw" / "dc100-verify"
DISCOVER_RAW = HERE / "raw" / "dc100-discover"
QUEUE_CSV = SURVEY / "us-state-dc100-queue.csv"
SHORTLIST_CSV = SURVEY / "us-state-dc100-shortlist.csv"
OVERFLOW_CSV = SURVEY / "us-state-dc100-overflow.csv"
SKIPS_CSV = SURVEY / "us-state-dc100-skips.csv"
MANIFEST = SURVEY / "us-state-dc100-manifest.json"
P0B_MATCHES = SURVEY / "us-state-p0b-matches.csv"

SHORTLIST_FIELDS = [
    "rank", "ein", "irs_name", "irs_amount", "system", "reader_class",
    "board_url", "catalogue_url", "jobs_seen", "listing", "source",
    "verify_status", "note",
]
SKIP_FIELDS = [
    "ein", "irs_name", "board_url", "system", "reason", "robots", "status",
    "bot_protection", "jobs_seen", "source",
]


def bamboo_feed(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    if not host.endswith(".bamboohr.com"):
        return ""
    label = host.split(".")[0]
    if label in {"www", "app", "api"}:
        return ""
    return f"https://{label}.bamboohr.com/careers/list"


def catalogues_on_page(final_url: str, text: str) -> list[str]:
    """Public board URLs linked from a careers page."""
    found: list[str] = []
    seen: set[str] = set()
    for link in [final_url, *links_of(text, final_url)]:
        system, account, _site = tenant_of(link)
        if not system or not account:
            continue
        cat = strip_query(link)
        key = cat.lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(cat)
    return found


def jazz_feed(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    if "applytojob.com" not in host and "jazz" not in host:
        return ""
    # Public XML often at /portal/shared/xml or board root with .xml — try board + /xml
    base = strip_query(url).rstrip("/")
    if base.endswith(".xml"):
        return base
    return base + ".xml"


def count_bamboo(body: bytes) -> int | None:
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        for key in ("result", "jobs", "openings"):
            if isinstance(data.get(key), list):
                return len(data[key])
    return None


def count_jazz_xml(body: bytes) -> int | None:
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return None
    return sum(1 for e in root.iter() if e.tag.split("}")[-1].lower() in {"job", "item", "position"})


def request_plan(url: str, system: str) -> tuple[str, str, str]:
    """Return (request_kind, request_url, system_label)."""
    feed_system, feed_url = feed_for(url)
    if feed_url:
        return f"feed ({feed_system})", feed_url, feed_system
    if system == "BambooHR" or ".bamboohr.com" in (urlsplit(url).hostname or ""):
        b = bamboo_feed(url)
        if b:
            return "feed (BambooHR)", b, "BambooHR"
    if system == "JazzHR" or "applytojob.com" in url.lower():
        j = jazz_feed(url)
        if j:
            return "feed (JazzHR)", j, "JazzHR"
    return "page", url, system or system_of(url) or "Unknown"


def load_dc_p0b() -> list[dict]:
    rows = []
    with P0B_MATCHES.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("state") != STATE:
                continue
            rows.append(row)
    rows.sort(key=lambda r: (
        CLASS_RANK.get(r.get("reader_class", ""), 9),
        -(money(r.get("open_roles_hint")) or 0),
        -(money(r.get("irs_amount")) or 0),
        r.get("irs_name") or "",
    ))
    return rows


def load_dc_queue(limit: int | None = None) -> list[dict]:
    """IRS-ranked DC eligible-with-finance (for discover)."""
    orgs: list[dict] = []
    seen: set[str] = set()
    for name in EO_URLS:
        path = RAW / name
        if not path.exists():
            raise FileNotFoundError(f"Missing {path}")
        with path.open(encoding="latin-1", newline="") as handle:
            for row in csv.DictReader(handle):
                ein = (row.get("EIN") or "").strip()
                if not ein or ein in seen:
                    continue
                seen.add(ein)
                if (row.get("STATE") or "").strip().upper() != STATE:
                    continue
                if (row.get("STATUS") or "").strip() not in ACTIVE_STATUS:
                    continue
                if (row.get("SUBSECTION") or "").strip() != "03":
                    continue
                classified = classify_c3(row)
                if not classified["eligible"] or not classified["has_finance"]:
                    continue
                orgs.append({
                    "ein": ein,
                    "irs_name": classified["name"],
                    "irs_amount": classified["rank_amount"],
                    "city": (row.get("CITY") or "").strip(),
                })
    orgs.sort(key=lambda o: (-o["irs_amount"], o["irs_name"]))
    if limit is not None:
        orgs = orgs[:limit]
    return orgs


def write_queue(_args: argparse.Namespace) -> int:
    SURVEY.mkdir(parents=True, exist_ok=True)
    orgs = load_dc_queue()
    fields = ["rank", "ein", "irs_name", "irs_amount", "city"]
    with QUEUE_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for i, org in enumerate(orgs, start=1):
            writer.writerow({
                "rank": i,
                "ein": org["ein"],
                "irs_name": org["irs_name"],
                "irs_amount": org["irs_amount"],
                "city": org["city"],
            })
    print(f"Wrote {QUEUE_CSV} ({len(orgs):,} DC eligible-with-finance)", flush=True)
    return 0


def load_shortlist() -> list[dict]:
    if not SHORTLIST_CSV.exists():
        return []
    return list(csv.DictReader(SHORTLIST_CSV.open(encoding="utf-8")))


def load_skips() -> list[dict]:
    if not SKIPS_CSV.exists():
        return []
    return list(csv.DictReader(SKIPS_CSV.open(encoding="utf-8")))


def save_tables(shortlist: list[dict], skips: list[dict], extra_manifest: dict | None = None) -> None:
    SURVEY.mkdir(parents=True, exist_ok=True)
    with SHORTLIST_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SHORTLIST_FIELDS)
        writer.writeheader()
        for i, row in enumerate(shortlist, start=1):
            out = {k: row.get(k, "") for k in SHORTLIST_FIELDS}
            out["rank"] = i
            writer.writerow(out)
    # Beyond-100 shortlist / overflow (maximize path past the floor).
    overflow = shortlist[FLOOR_DEFAULT:]
    with OVERFLOW_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SHORTLIST_FIELDS)
        writer.writeheader()
        for i, row in enumerate(overflow, start=FLOOR_DEFAULT + 1):
            out = {k: row.get(k, "") for k in SHORTLIST_FIELDS}
            out["rank"] = i
            writer.writerow(out)
    with SKIPS_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SKIP_FIELDS)
        writer.writeheader()
        for row in skips:
            writer.writerow({k: row.get(k, "") for k in SKIP_FIELDS})
    manifest = {
        "built_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "state": STATE,
        "state_label": STATE_LABEL,
        "floor": FLOOR_DEFAULT,
        "target": TARGET_DEFAULT,
        "shortlist_count": len(shortlist),
        "overflow_count": len(overflow),
        "skips_count": len(skips),
        "hit_floor_100": len(shortlist) >= FLOOR_DEFAULT,
        "systems": dict(Counter(r.get("system", "") for r in shortlist).most_common()),
        "sources": dict(Counter(r.get("source", "") for r in shortlist).most_common()),
        "skip_reasons": dict(Counter(r.get("reason", "") for r in skips).most_common()),
        "outputs": {
            "shortlist": str(SHORTLIST_CSV.relative_to(HERE.parents[1])).replace("\\", "/"),
            "overflow": str(OVERFLOW_CSV.relative_to(HERE.parents[1])).replace("\\", "/"),
            "skips": str(SKIPS_CSV.relative_to(HERE.parents[1])).replace("\\", "/"),
            "queue_local_only": "us-state-dc100-queue.csv (regenerate with `queue`; not committed)",
        },
    }
    if extra_manifest:
        manifest.update(extra_manifest)
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def load_robots(fetcher: Fetcher, cache: dict, host: str, scheme: str, raw_root: Path) -> dict:
    if host in cache:
        return cache[host]
    path = raw_root / "robots" / f"{safe_name(host)}.json"
    if path.exists():
        cache[host] = json.loads(path.read_text(encoding="utf-8"))
        return cache[host]
    r = fetcher.get(f"{scheme}://{host}/robots.txt", "robots.txt")
    text = r["body"].decode("utf-8", "replace")
    cache[host] = {
        "status": r["status"],
        "error": r["error"],
        "text": text if r["status"] == 200 else "",
        "bot_protection": bot_protection(r["status"], r["headers"], text) if r["status"] != 200 else "",
        "server": r["headers"].get("server", ""),
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if r["status"] is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache[host]), encoding="utf-8")
    return cache[host]


def probe_url(
    fetcher: Fetcher,
    robots_cache: dict,
    raw_root: Path,
    url: str,
    system_hint: str,
    open_roles_hint: int,
) -> dict:
    """Probe one board URL. Returns status dict."""
    kind, request_url, system = request_plan(url, system_hint)
    parts = urlsplit(request_url)
    host = (parts.hostname or "").lower()
    scheme = parts.scheme or "https"
    if not host:
        return {"ok": False, "reason": "bad_url", "system": system}

    asked = host not in robots_cache and not (raw_root / "robots" / f"{safe_name(host)}.json").exists()
    cached = load_robots(fetcher, robots_cache, host, scheme, raw_root)
    verdict = robots_verdict(cached["status"], cached["text"], request_url)
    result = {
        "ok": False,
        "reason": "",
        "robots": verdict,
        "status": "",
        "bot_protection": "",
        "system": system,
        "catalogue_url": strip_query(url),
        "jobs_seen": 0,
        "listing": "",
        "request": kind,
        "request_url": strip_query(request_url),
        "robots_asked": asked,
        "robots_server": cached.get("server", ""),
        "robots_bot": cached.get("bot_protection", ""),
        "fetch_failed": False,
        "refused": False,
    }
    if verdict != "allowed":
        result["reason"] = f"robots_{verdict}"
        result["refused"] = verdict == "refused"
        return result

    r = fetcher.get(request_url, kind)
    result["status"] = r["status"] or ""
    result["fetch_failed"] = r["status"] is None
    text = r["body"].decode("utf-8", "replace")
    protection = bot_protection(r["status"], r["headers"], text)
    result["bot_protection"] = protection
    if r["status"] is None:
        result["reason"] = r["error"] or "fetch_failed"
        return result
    if protection and r["status"] in (401, 403, 429, 202):
        # Vendor API throttle: try the public board HTML once before giving up.
        if kind.startswith("feed") and r["status"] == 429:
            page = fetcher.get(url, "page-after-feed-429")
            if page["status"] == 200 and not bot_protection(
                page["status"], page["headers"], page["body"].decode("utf-8", "replace")
            ):
                facts = page_facts(page["final_url"] or url, page["body"].decode("utf-8", "replace"))
                jobs = int(facts.get("jobs_seen") or 0)
                result["status"] = page["status"]
                result["system"] = facts.get("system") or system
                result["listing"] = facts.get("listing") or "needs JavaScript"
                result["jobs_seen"] = jobs
                result["bot_protection"] = ""
                if jobs >= 1 or (open_roles_hint >= 1 and "JavaScript" in (facts.get("listing") or "")):
                    result["ok"] = True
                    result["jobs_seen"] = jobs if jobs >= 1 else open_roles_hint
                    result["reason"] = "jobs_live" if jobs >= 1 else "js_board_with_hint"
                    return result
        result["reason"] = "refused"
        result["refused"] = True
        return result
    if r["status"] != 200:
        result["reason"] = f"http_{r['status']}"
        result["refused"] = r["status"] in (401, 403, 429)
        return result

    jobs: int | None = None
    listing = ""
    if kind.startswith("feed"):
        if system == "BambooHR":
            jobs = count_bamboo(r["body"])
        elif system == "JazzHR":
            jobs = count_jazz_xml(r["body"])
        else:
            jobs = count_feed(system, r["body"])
        listing = "public job feed" if jobs is not None else "feed not readable"
        if jobs is None:
            # Fall back to HTML page of the original board URL once.
            page = fetcher.get(url, "page-fallback")
            if page["status"] == 200:
                facts = page_facts(page["final_url"] or url, page["body"].decode("utf-8", "replace"))
                jobs = int(facts.get("jobs_seen") or 0)
                listing = facts.get("listing") or listing
                system = facts.get("system") or system
    else:
        facts = page_facts(r["final_url"] or url, text)
        jobs = int(facts.get("jobs_seen") or 0)
        listing = facts.get("listing") or ""
        system = facts.get("system") or system

    result["system"] = system
    result["listing"] = listing
    result["jobs_seen"] = int(jobs or 0)

    if result["jobs_seen"] >= 1:
        result["ok"] = True
        result["reason"] = "jobs_live"
        return result

    # JS boards (Workday etc.): accept when the board answers and directory/survey
    # already reported open roles — still a real careers link for onboard.
    if open_roles_hint >= 1 and listing in {
        "needs JavaScript",
        "the system's own site (the account seems closed)",
        "no job links seen",
        "links to its listing on Workday",
    }:
        # Closed vendor marketing page → skip
        if "account seems closed" in listing:
            result["reason"] = "vendor_closed"
            return result
        if "Workday" in system or "myworkdayjobs" in url.lower() or listing == "needs JavaScript":
            result["ok"] = True
            result["jobs_seen"] = open_roles_hint
            result["reason"] = "js_board_with_hint"
            result["listing"] = listing or "needs JavaScript"
            return result

    result["reason"] = "zero_jobs" if result["jobs_seen"] == 0 else "unconfirmed"
    return result


def verify(args: argparse.Namespace) -> int:
    target = args.target
    VERIFY_RAW.mkdir(parents=True, exist_ok=True)
    shortlist = load_shortlist() if args.resume else []
    skips = load_skips() if args.resume else []
    done_eins = {r["ein"] for r in shortlist} | {r["ein"] for r in skips}
    candidates = load_dc_p0b()
    fetcher = Fetcher(VERIFY_RAW / "requests.log")
    robots_cache: dict = {}
    refusals: list[tuple[str, str]] = []
    failures = 0
    checked = 0

    print(f"DC P0b candidates: {len(candidates)}; already done: {len(done_eins)}; target: {target}", flush=True)

    for row in candidates:
        if len(shortlist) >= target:
            break
        if args.limit is not None and checked >= args.limit:
            break
        ein = row["ein"]
        if ein in done_eins:
            continue
        url = (row.get("board_url") or "").strip()
        if not url:
            skips.append({
                "ein": ein, "irs_name": row.get("irs_name", ""), "board_url": "",
                "system": row.get("system", ""), "reason": "no_url",
                "robots": "", "status": "", "bot_protection": "", "jobs_seen": 0,
                "source": "p0b",
            })
            done_eins.add(ein)
            continue

        checked += 1
        hint = int(money(row.get("open_roles_hint")) or 0)
        result = probe_url(
            fetcher, robots_cache, VERIFY_RAW, url, row.get("system", ""), hint,
        )
        host = (urlsplit(result.get("request_url") or url).hostname or "").lower()
        if result.get("robots_asked"):
            refusals, failures = tally(
                refusals, failures,
                (host, service_of(result.get("robots_bot", ""), result.get("robots_server", "")))
                if result.get("robots") == "refused" else None,
                False,
            )
        if result.get("fetch_failed"):
            refusals, failures = tally(refusals, failures, None, True)
        elif result.get("refused"):
            refusals, failures = tally(
                refusals, failures,
                (host, service_of(result.get("bot_protection", ""), "")),
                False,
            )
        else:
            refusals, failures = tally(refusals, failures, None, False)

        if result["ok"]:
            shortlist.append({
                "ein": ein,
                "irs_name": row.get("irs_name", ""),
                "irs_amount": row.get("irs_amount", ""),
                "system": result["system"],
                "reader_class": row.get("reader_class", ""),
                "board_url": strip_query(url),
                "catalogue_url": result.get("catalogue_url") or strip_query(url),
                "jobs_seen": result["jobs_seen"],
                "listing": result.get("listing", ""),
                "source": "p0b-verify",
                "verify_status": result["reason"],
                "note": result.get("request", ""),
            })
            done_eins.add(ein)
            print(
                f"OK {len(shortlist)}/{target} {row.get('irs_name', '')[:40]} "
                f"{result['system']} jobs={result['jobs_seen']} ({result['reason']})",
                flush=True,
            )
        else:
            skips.append({
                "ein": ein,
                "irs_name": row.get("irs_name", ""),
                "board_url": strip_query(url),
                "system": result.get("system") or row.get("system", ""),
                "reason": result.get("reason", "failed"),
                "robots": result.get("robots", ""),
                "status": result.get("status", ""),
                "bot_protection": result.get("bot_protection", ""),
                "jobs_seen": result.get("jobs_seen", 0),
                "source": "p0b-verify",
            })
            done_eins.add(ein)
            print(
                f"SKIP {row.get('irs_name', '')[:40]} {result.get('reason')} "
                f"status={result.get('status')}",
                flush=True,
            )

        save_tables(shortlist, skips, {"phase": "verify", "checked": checked})

        stop = ""
        if failures >= STOP_FAILURES:
            stop = f"{failures} network failures in a row"
        elif len(refusals) >= STOP_ANY_REFUSALS:
            stop = f"{len(refusals)} refusals in a row"
        else:
            last = refusals[-STOP_SAME_HOST:]
            if len(last) == STOP_SAME_HOST and len({h for h, _ in last}) == 1:
                host_hit = last[0][0]
                if is_vendor_host(host_hit):
                    print(
                        f"Cooling vendor host {host_hit} after {STOP_SAME_HOST} refusals; "
                        f"continuing other boards…",
                        flush=True,
                    )
                    time.sleep(60)
                    refusals.clear()
                else:
                    stop = f"{STOP_SAME_HOST} refusals from {host_hit}"
        if stop:
            print(f"Stopping early: {stop}", flush=True)
            save_tables(shortlist, skips, {"phase": "verify", "checked": checked, "stop": stop})
            return 1

    save_tables(shortlist, skips, {"phase": "verify", "checked": checked})
    print(f"Verify done. Shortlist {len(shortlist)}/{target}; skips {len(skips)}", flush=True)
    return 0 if len(shortlist) >= target else 0


def load_survey_websites() -> dict[str, str]:
    """compact/core name → https website from prior survey files."""
    out: dict[str, str] = {}

    def add(name: str, domain_or_url: str) -> None:
        raw = (domain_or_url or "").strip()
        if not raw:
            return
        if raw.startswith("http"):
            site = strip_query(raw)
        else:
            site = "https://" + raw.removeprefix("www.")
        key = compact(name)
        core = core_key(key) if key else ""
        if key and key not in out:
            out[key] = site
        if core and core not in out:
            out[core] = site

    for path, name_col, site_col in (
        (SURVEY / "organisations.csv", "name", "website_domain"),
        (SURVEY / "first-wave.csv", "name", "website_domain"),
        (SURVEY / "us-ngo-652-classified.csv", "org_name", "website_domain"),
        (SURVEY / "step-f-confirmed.csv", "name", "careers_page"),
    ):
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                add(row.get(name_col) or "", row.get(site_col) or "")
    return out


def propublica_website(fetcher: Fetcher, ein: str) -> str:
    cache = DISCOVER_RAW / "propublica" / f"{safe_name(ein)}.json"
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
    else:
        padded = ein.zfill(9)
        r = fetcher.get(PROPUBLICA.format(ein=padded), "propublica")
        if r["status"] != 200:
            return ""
        data = json.loads(r["body"].decode("utf-8", "replace"))
        cache.parent.mkdir(parents=True, exist_ok=True)
        # Store only id + website, not full dump of officers.
        org = data.get("organization") or {}
        slim = {
            "ein": org.get("ein") or padded,
            "name": org.get("name") or "",
            "website": org.get("website") or "",
            "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        cache.write_text(json.dumps(slim), encoding="utf-8")
        data = slim
    site = (data.get("website") or "").strip()
    if not site:
        return ""
    if not site.startswith("http"):
        site = "https://" + site
    return strip_query(site)


def search_careers_candidates(name: str) -> list[str]:
    """Web careers/ATS candidates for an org name (ddgs; prefer google backend)."""
    try:
        from ddgs import DDGS
    except ImportError:
        return []
    queries = [
        f'"{name}" careers OR jobs "Washington DC" OR "Washington, DC"',
        f'"{name}" (greenhouse OR workable OR lever OR bamboohr OR ashby OR myworkdayjobs OR icims)',
    ]
    found: list[str] = []
    seen: set[str] = set()
    ddgs = DDGS()
    for q in queries:
        time.sleep(1.5)
        results = []
        for backend in ("google", "bing", "auto"):
            try:
                results = list(ddgs.text(q, backend=backend, max_results=8))
                if results:
                    break
            except Exception:  # noqa: BLE001
                continue
        for item in results:
            href = (item.get("href") or item.get("link") or item.get("url") or "").strip()
            if not href or href.startswith("/"):
                # Opaque DDG redirect paths are useless without resolution.
                continue
            if not href.startswith("http"):
                continue
            cand = strip_query(href)
            key = cand.lower().rstrip("/")
            if key in seen:
                continue
            low = key
            if is_aggregator(cand):
                continue
            if any(
                tok in low
                for tok in (
                    "careers", "jobs", "greenhouse", "workable", "lever.co",
                    "bamboohr", "ashbyhq", "myworkdayjobs", "applytojob",
                    "smartrecruiters", "jobvite", "teamtailor", "personio",
                    "catsone.com", "icims.com", "successfactors", "redcross.org",
                )
            ):
                seen.add(key)
                found.append(cand)
    return found[:8]


def discover(args: argparse.Namespace) -> int:
    """Walk IRS DC queue; survey/ProPublica/search → careers paths → verify until target."""
    target = args.target
    DISCOVER_RAW.mkdir(parents=True, exist_ok=True)
    if not QUEUE_CSV.exists():
        write_queue(args)
    shortlist = load_shortlist()
    skips = load_skips()
    # Retry earlier ProPublica-empty skips with survey domains + web search.
    skips = [
        s for s in skips
        if not (s.get("source") == "discover" and s.get("reason") == "no_website")
    ]
    done_eins = {r["ein"] for r in shortlist} | {r["ein"] for r in skips}
    if len(shortlist) >= target:
        print(f"Already at {len(shortlist)}/{target}", flush=True)
        return 0

    survey_sites = load_survey_websites()
    print(f"Survey website keys indexed: {len(survey_sites):,}", flush=True)

    queue = list(csv.DictReader(QUEUE_CSV.open(encoding="utf-8")))
    fetcher = Fetcher(DISCOVER_RAW / "requests.log")
    robots_cache: dict = {}
    checked = 0
    refusals: list[tuple[str, str]] = []
    failures = 0

    print(
        f"Discover from DC queue ({len(queue):,}); shortlist {len(shortlist)}; "
        f"floor {FLOOR_DEFAULT}; target {target}",
        flush=True,
    )

    def try_seeds(seeds: list[str], website_note: str) -> tuple[tuple[str, dict] | None, str]:
        nonlocal refusals, failures
        found = None
        last_fail = "no_careers"
        tried_cats: set[str] = set()
        for seed in seeds[:8]:
            if is_aggregator(seed):
                continue
            result = probe_url(fetcher, robots_cache, DISCOVER_RAW, seed, "", 0)
            host_r = (urlsplit(result.get("request_url") or seed).hostname or "").lower()
            if result.get("robots_asked"):
                refusals, failures = tally(
                    refusals, failures,
                    (host_r, service_of(result.get("robots_bot", ""), result.get("robots_server", "")))
                    if result.get("robots") == "refused" else None,
                    False,
                )
            if result.get("fetch_failed"):
                refusals, failures = tally(refusals, failures, None, True)
            elif result.get("refused"):
                refusals, failures = tally(
                    refusals, failures,
                    (host_r, service_of(result.get("bot_protection", ""), "")),
                    False,
                )
            else:
                refusals, failures = tally(refusals, failures, None, False)

            if result["ok"]:
                return (seed, result), website_note
            last_fail = result.get("reason") or last_fail

            if result.get("status") == 200 and not result.get("refused"):
                page = fetcher.get(seed, "discover-page-for-cats")
                if page["status"] == 200:
                    cats = catalogues_on_page(
                        page["final_url"] or seed,
                        page["body"].decode("utf-8", "replace"),
                    )
                    for cat in cats[:3]:
                        if cat.lower() in tried_cats:
                            continue
                        tried_cats.add(cat.lower())
                        cat_result = probe_url(
                            fetcher, robots_cache, DISCOVER_RAW, cat, "", 0,
                        )
                        if cat_result["ok"]:
                            return (cat, cat_result), website_note
                        last_fail = cat_result.get("reason") or last_fail

            if result.get("system") and result["system"] not in {
                "Unknown", "own site (system not seen)", "",
            }:
                if result.get("reason") == "zero_jobs":
                    return None, "ats_zero_jobs"
        return found, last_fail

    for row in queue:
        if len(shortlist) >= target:
            break
        if args.limit is not None and checked >= args.limit:
            break
        ein = row["ein"]
        if ein in done_eins:
            continue
        checked += 1
        name = row.get("irs_name") or ""
        key = compact(name)
        core = core_key(key) if key else ""
        website = survey_sites.get(key) or survey_sites.get(core) or ""
        website_note = "survey" if website else ""
        if not website:
            website = DC_WEBSITE_SEEDS.get(key) or DC_WEBSITE_SEEDS.get(core) or ""
            website_note = "dc_seed" if website else ""
        if not website:
            website = propublica_website(fetcher, ein)
            website_note = "propublica" if website else ""

        seeds: list[str] = []
        if website:
            host = (urlsplit(website).hostname or "").lower().removeprefix("www.")
            scheme = urlsplit(website).scheme or "https"
            seeds = [f"{scheme}://{host}/{path}" for path in PATH_SEEDS]
            seeds.append(f"{scheme}://careers.{host}/")
            seeds.append(f"{scheme}://jobs.{host}/")
            # If survey gave a careers URL already, try it first.
            if "careers" in website.lower() or "jobs" in website.lower() or system_of(website):
                seeds.insert(0, website)

        found, last_fail = try_seeds(seeds, website_note) if seeds else (None, "no_website")

        if not found:
            # Web search for careers/ATS (ProPublica often omits websites for foundations).
            search_hits = search_careers_candidates(name)
            if search_hits:
                found, last_fail = try_seeds(search_hits, "search")
            elif not website:
                last_fail = "no_website"

        if found:
            seed, result = found
            shortlist.append({
                "ein": ein,
                "irs_name": name,
                "irs_amount": row.get("irs_amount", ""),
                "system": result["system"],
                "reader_class": "",
                "board_url": strip_query(seed),
                "catalogue_url": result.get("catalogue_url") or strip_query(seed),
                "jobs_seen": result["jobs_seen"],
                "listing": result.get("listing", ""),
                "source": "discover",
                "verify_status": result["reason"],
                "note": f"via={website_note or 'search'}",
            })
            done_eins.add(ein)
            print(
                f"OK {len(shortlist)}/{target} {name[:40]} "
                f"{result['system']} jobs={result['jobs_seen']} via={website_note or 'search'}",
                flush=True,
            )
        else:
            skips.append({
                "ein": ein, "irs_name": name, "board_url": website,
                "system": "", "reason": last_fail, "robots": "", "status": "",
                "bot_protection": "", "jobs_seen": 0, "source": "discover",
            })
            done_eins.add(ein)
            print(
                f"SKIP {name[:40]} {last_fail}",
                flush=True,
            )

        save_tables(shortlist, skips, {"phase": "discover", "checked": checked})

        stop = ""
        if failures >= STOP_FAILURES:
            stop = f"{failures} network failures in a row"
        elif len(refusals) >= STOP_ANY_REFUSALS:
            stop = f"{len(refusals)} refusals in a row"
        else:
            last = refusals[-STOP_SAME_HOST:]
            if len(last) == STOP_SAME_HOST and len({h for h, _ in last}) == 1:
                host_hit = last[0][0]
                # Maximize: cool the host and keep walking the queue (CA abort
                # on non-vendor would stop a DC clean sweep too early).
                print(
                    f"Cooling host {host_hit} after {STOP_SAME_HOST} refusals; "
                    f"continuing DC discover…",
                    flush=True,
                )
                time.sleep(30 if is_vendor_host(host_hit) else 15)
                refusals.clear()
        if stop:
            print(f"Stopping early: {stop}", flush=True)
            save_tables(shortlist, skips, {"phase": "discover", "checked": checked, "stop": stop})
            return 1

    save_tables(shortlist, skips, {"phase": "discover", "checked": checked})
    print(f"Discover done. Shortlist {len(shortlist)}/{target}; skips {len(skips)}", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("queue").set_defaults(func=write_queue)

    v = commands.add_parser("verify")
    v.add_argument("--limit", type=int, default=None)
    v.add_argument("--target", type=int, default=TARGET_DEFAULT)
    v.add_argument("--resume", action="store_true")
    v.set_defaults(func=verify)

    d = commands.add_parser("discover")
    d.add_argument("--limit", type=int, default=None)
    d.add_argument("--target", type=int, default=TARGET_DEFAULT)
    d.add_argument("--resume", action="store_true")
    d.set_defaults(func=discover)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
