"""US NGO URL truth pass: find real careers/job-board URLs for no-ATS orgs.

Approved 6 December 2026: for every remaining no_ats_found org, web-search (results
only) then confirm under the step F fetch policy. Thorough: several queries per org,
rank ATS and careers URLs, fetch and extract until a board is confirmed or candidates
are exhausted.

  python tools/survey/us_ngo_truth.py search [--limit N]
  python tools/survey/us_ngo_truth.py confirm [--limit N]
  python tools/survey/us_ngo_truth.py classify
  python tools/survey/us_ngo_truth.py probe

Raw under tools/survey/raw/us-ngo-truth/ (git-ignored). Outputs:
  docs/architecture/source-survey/us-ngo-truth-*.csv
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
from urllib.parse import urlsplit, urlunsplit

HERE = Path(__file__).resolve().parent
SURVEY = HERE.parents[1] / "docs" / "architecture" / "source-survey"
RAW = HERE / "raw" / "us-ngo-truth"
DISCOVERED = SURVEY / "us-ngo-discover-results.csv"
sys.path.insert(0, str(HERE))

import confirm  # noqa: E402
from careers import strip_query, system_of  # noqa: E402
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
from us_ngo_discover import (  # noqa: E402
    ATS_IN_HTML,
    READY_READERS,
    ALLOWLIST_READERS,
    NEW_READERS,
    SUPPORTED_COOLDOWN,
    bulk_run_stop,
    catalogue_from_url,
    careerish_path,
    extract_catalogues,
    status_bucket,
    STOP_FAILURES,
    JUNK_LINK,
)

SEARCH_CSV = SURVEY / "us-ngo-truth-search.csv"
CONFIRM_CSV = SURVEY / "us-ngo-truth-confirm.csv"
RESULTS_CSV = SURVEY / "us-ngo-truth-results.csv"
WAVE_CSV = SURVEY / "us-ngo-truth-wave-ready.csv"
PROBE_CSV = SURVEY / "us-ngo-truth-probe.csv"

SEARCH_FIELDS = [
    "org_id", "org_name", "website_domain", "query", "rank", "title", "href",
    "snippet", "score", "picked",
]
CONFIRM_FIELDS = [
    "org_id", "org_name", "website_domain", "candidate_url", "source", "robots",
    "status", "final_url", "system", "catalogue_url", "listing", "jobs_seen",
    "bot_protection", "error",
]
RESULT_FIELDS = [
    "org_id", "org_name", "website_domain", "careers_url", "catalogue_url", "system",
    "listing", "jobs_seen_on_page", "feed_jobs", "status_bucket", "evidence",
    "search_hits", "pages_confirmed", "bot_protection", "note",
]

SKIP_HOSTS = re.compile(
    r"(?:^|\.)(?:linkedin\.com|indeed\.com|glassdoor\.com|ziprecruiter\.com|"
    r"simplyhired\.com|talent\.com|jooble\.org|google\.com|facebook\.com|"
    r"twitter\.com|x\.com|instagram\.com|youtube\.com|wikipedia\.org|"
    r"crunchbase\.com|bloomberg\.com|forbes\.com|guidestar\.org|causiq\.com|"
    r"idealist\.org|devex\.com|reliefweb\.int|unjobs\.org|impactpool\.org)$",
    re.I,
)
SEARCH_INTERVAL = 0.8
MAX_CONFIRM_PER_ORG = 8
MAX_SEARCH_RESULTS_PER_QUERY = 8


def load_targets() -> list[dict]:
    rows = list(csv.DictReader(DISCOVERED.open(encoding="utf-8")))
    return [r for r in rows if r.get("status_bucket") == "no_ats_found"]


def search_path(org_id: str) -> Path:
    return RAW / "search" / f"{safe_name(org_id)}.json"


def confirm_path(org_id: str) -> Path:
    return RAW / "confirm" / f"{safe_name(org_id)}.json"


def name_tokens(name: str) -> list[str]:
    stop = {
        "the", "and", "for", "inc", "ltd", "llc", "org", "fund", "foundation",
        "international", "institute", "association", "center", "centre", "global",
        "united", "states", "america", "american",
    }
    return [
        t for t in re.split(r"[^a-z0-9]+", name.lower())
        if len(t) > 3 and t not in stop
    ][:5]


def score_href(href: str, domain: str, name: str) -> int:
    if not href or not href.startswith("http"):
        return -100
    parts = urlsplit(href)
    host = (parts.hostname or "").lower()
    path = parts.path.lower()
    if SKIP_HOSTS.search(host or ""):
        return -100
    if path.endswith((".pdf", ".png", ".jpg", ".css", ".js")):
        return -100
    dom = domain.lower().removeprefix("www.")
    on_domain = host == dom or host.endswith("." + dom) or host == "www." + dom
    tokens = name_tokens(name)
    blob = f"{host}{path}"
    token_hits = sum(1 for t in tokens if t in blob)
    # Domain label without TLD often matches the org (acumen.org -> acumen).
    label = dom.split(".")[0] if dom else ""
    label_hit = bool(label and len(label) > 3 and label in blob)

    sys = system_of(href)
    score = 0
    if sys:
        # Off-domain ATS only counts when the account/path looks like this org.
        if not on_domain and token_hits == 0 and not label_hit:
            return -50
        if sys in READY_READERS:
            score += 100
        elif sys in ALLOWLIST_READERS | SUPPORTED_COOLDOWN:
            score += 80
        elif sys in NEW_READERS or sys:
            score += 70
        score += 15 * token_hits
        if label_hit:
            score += 20
        segs = [s for s in path.split("/") if s]
        if len(segs) <= 2:
            score += 10
        if len(segs) >= 4:
            score -= 15
        return score

    if on_domain:
        score += 40
        if careerish_path(href):
            score += 35
        if path.rstrip("/") in {"", "/home"}:
            score += 5
    if host.startswith(("careers.", "jobs.", "talent.", "recruiting.")):
        # Subdomain must belong to this org's domain.
        if host.endswith("." + dom):
            score += 40
        else:
            return -40
    if careerish_path(href):
        score += 10
    score += 3 * token_hits
    return score


def normalize_candidate(url: str) -> str:
    u = strip_query(url)
    parts = urlsplit(u)
    # Collapse greenhouse job posts to board root.
    sys, cat = catalogue_from_url(u)
    if cat:
        return cat
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def run_search(args) -> int:
    from ddgs import DDGS

    targets = load_targets()
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / "search").mkdir(parents=True, exist_ok=True)
    done = 0
    for row in targets:
        org_id = row["org_id"]
        out = search_path(org_id)
        if out.exists() and not getattr(args, "force", False):
            continue
        if args.limit is not None and done >= args.limit:
            break
        name = row.get("org_name") or ""
        domain = (row.get("website_domain") or "").lower().removeprefix("www.")
        # Two broad queries first; ATS query only if those did not already surface a board.
        queries = [
            f'"{name}" careers OR jobs',
            f'site:{domain} (careers OR jobs OR vacancies OR employment)',
        ]
        ats_query = (
            f'"{name}" (greenhouse OR workable OR lever OR bamboohr OR ashby '
            f'OR paylocity OR jobvite OR "myworkdayjobs")'
        )
        hits: list[dict] = []
        seen: set[str] = set()
        ddgs = DDGS()
        found_ats = False

        def run_query(q: str) -> None:
            nonlocal found_ats
            time.sleep(SEARCH_INTERVAL)
            try:
                results = list(ddgs.text(q, backend="auto", max_results=MAX_SEARCH_RESULTS_PER_QUERY))
            except Exception as exc:  # noqa: BLE001
                try:
                    results = list(ddgs.text(q, backend="bing", max_results=MAX_SEARCH_RESULTS_PER_QUERY))
                except Exception as exc2:  # noqa: BLE001
                    hits.append({
                        "query": q, "rank": 0, "title": "", "href": "", "snippet": "",
                        "score": -1, "error": f"{type(exc).__name__}/{type(exc2).__name__}",
                    })
                    return
            for i, item in enumerate(results, start=1):
                href = item.get("href") or item.get("link") or ""
                score = score_href(href, domain, name)
                key = normalize_candidate(href).lower().rstrip("/") if href else ""
                hits.append({
                    "query": q, "rank": i,
                    "title": item.get("title") or "",
                    "href": href,
                    "snippet": item.get("body") or item.get("snippet") or "",
                    "score": score,
                })
                if key and score >= 20 and key not in seen:
                    seen.add(key)
                if score >= 70 and system_of(href):
                    found_ats = True

        for q in queries:
            run_query(q)
        if not found_ats:
            run_query(ats_query)

        # Rank unique candidates.
        ranked: list[tuple[int, str, dict]] = []
        uniq: set[str] = set()
        for h in hits:
            href = h.get("href") or ""
            if not href or int(h.get("score") or -1) < 20:
                continue
            cand = normalize_candidate(href)
            key = cand.lower().rstrip("/")
            if key in uniq:
                continue
            uniq.add(key)
            ranked.append((int(h["score"]), cand, h))
        ranked.sort(key=lambda x: -x[0])
        # Always include strong domain fallbacks even if search missed them.
        for extra in (
            f"https://www.{domain}/careers",
            f"https://www.{domain}/jobs",
            f"https://careers.{domain}/",
            f"https://jobs.{domain}/",
        ):
            key = extra.lower().rstrip("/")
            if key not in uniq:
                ranked.append((25, extra, {"query": "fallback", "title": "", "snippet": ""}))
                uniq.add(key)
        picked = [c for _, c, _ in ranked[:12]]

        record = {
            "org_id": org_id,
            "org_name": name,
            "website_domain": domain,
            "searched_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "hits": hits,
            "candidates": [
                {"url": c, "score": s, "query": meta.get("query", "")}
                for s, c, meta in ranked[:12]
            ],
            "picked": picked,
        }
        out.write_text(json.dumps(record, indent=1), encoding="utf-8")
        done += 1
        top = picked[0] if picked else "-"
        print(f"{done} {org_id}: candidates={len(picked)} top={top}", flush=True)
    print(f"{done} organisations searched")
    return 0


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


def run_confirm(args) -> int:
    targets = {r["org_id"]: r for r in load_targets()}
    fetcher = Fetcher(RAW / "requests.log")
    robots_cache: dict[str, dict] = {}
    refusals: list[tuple[str, str]] = []
    failures = done = 0
    (RAW / "confirm").mkdir(parents=True, exist_ok=True)
    (RAW / "bodies").mkdir(parents=True, exist_ok=True)

    search_files = sorted((RAW / "search").glob("*.json"))
    for sp in search_files:
        rec = json.loads(sp.read_text(encoding="utf-8"))
        org_id = rec["org_id"]
        if org_id not in targets:
            continue
        out = confirm_path(org_id)
        if out.exists() and not getattr(args, "force", False):
            continue
        if args.limit is not None and done >= args.limit:
            break

        domain = rec.get("website_domain") or ""
        base = targets[org_id]
        candidates = list(rec.get("picked") or [])
        attempts: list[dict] = []
        catalogues: list[tuple[str, str, str]] = []
        careers_url = ""
        stop_reason = ""
        pages = 0
        qi = 0
        tried: set[str] = set()

        while qi < len(candidates) and pages < MAX_CONFIRM_PER_ORG:
            if catalogues and careers_url:
                break
            url = candidates[qi]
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
            asked = host not in robots_cache and not (
                RAW / "robots" / f"{safe_name(host)}.json"
            ).exists()
            cached = load_robots(fetcher, robots_cache, host, scheme)
            verdict = robots_verdict(cached["status"], cached["text"], url)
            attempt = {
                "candidate_url": strip_query(url),
                "source": "search",
                "robots": verdict,
                "status": "",
                "final_url": "",
                "system": "",
                "catalogue_url": "",
                "listing": "",
                "jobs_seen": "",
                "bot_protection": "",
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
                continue

            pages += 1
            r = fetcher.get(url, org_id)
            body = r.pop("body")
            text = body.decode("utf-8", "replace")
            protection = bot_protection(r["status"], r["headers"], text)
            (RAW / "bodies" / f"{safe_name(org_id)}__{len(attempts)}.bin").write_bytes(body)
            refused = r["status"] in (403, 429) or bool(protection)
            refusals, failures = tally(
                refusals, failures,
                (host, service_of(protection, r["headers"].get("server", "")))
                if refused else None,
                r["status"] is None and bool(r["error"]),
            )
            facts: dict = {}
            cats: list[tuple[str, str, str]] = []
            if r["status"] == 200 and not protection:
                final = r.get("final_url") or url
                facts = page_facts(final, text)
                cats = extract_catalogues(final, text)
                if cats:
                    catalogues.extend(cats)
                    attempt["catalogue_url"] = cats[0][1]
                if careerish_path(final) or system_of(final) or cats:
                    if not careers_url:
                        careers_url = strip_query(final)
                # Queue same-site careerish links and any ATS URLs found in HTML.
                insert_at = qi
                for link in links_of(text, final):
                    if JUNK_LINK.search(link):
                        continue
                    if system_of(link) or (
                        careerish_path(link)
                        and (urlsplit(link).hostname or "").lower().endswith(domain)
                    ):
                        cand = normalize_candidate(link)
                        lk = cand.lower().rstrip("/")
                        if lk not in tried and all(
                            lk != strip_query(u).lower().rstrip("/") for u in candidates
                        ):
                            candidates.insert(insert_at, cand)
                            insert_at += 1
                for m in ATS_IN_HTML.finditer(text):
                    cand = normalize_candidate(m.group(0))
                    lk = cand.lower().rstrip("/")
                    if lk not in tried and lk not in {
                        strip_query(u).lower().rstrip("/") for u in candidates
                    }:
                        candidates.insert(qi, cand)

            attempt.update(
                status=r.get("status") or "",
                final_url=strip_query(r.get("final_url") or ""),
                system=facts.get("system", ""),
                listing=facts.get("listing", ""),
                jobs_seen=facts.get("jobs_seen", ""),
                bot_protection=protection,
                error=r.get("error") or "",
            )
            attempts.append(attempt)
            why = bulk_run_stop(refusals)
            if why or failures >= STOP_FAILURES:
                stop_reason = why or f"{failures} network failures in a row"
                break
            if refused:
                candidates = [
                    u for u in candidates
                    if (urlsplit(u).hostname or "").lower() != host
                ]

        record = {
            "org_id": org_id,
            "org_name": rec.get("org_name") or base.get("org_name", ""),
            "website_domain": domain,
            "confirmed_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "careers_url": careers_url,
            "catalogues": [
                {"system": s, "catalogue_url": c, "evidence": e} for s, c, e in catalogues
            ],
            "attempts": attempts,
            "stop_reason": stop_reason,
        }
        out.write_text(json.dumps(record, indent=1), encoding="utf-8")
        done += 1
        cat = catalogues[0][1] if catalogues else "-"
        print(
            f"{done} {org_id}: pages={pages} careers={careers_url or '-'} "
            f"cat={cat} stop={stop_reason or 'ok'}",
            flush=True,
        )
        if stop_reason and ("refusals" in stop_reason or "failures" in stop_reason):
            # Persist progress; caller can resume after a pause.
            print(f"stopped: {stop_reason}")
            return 1
    print(f"{done} organisations confirmed")
    return 0


def _write(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fields})


def classify(_args=None) -> int:
    targets = {r["org_id"]: r for r in load_targets()}
    search_rows = []
    confirm_rows = []
    results = []
    missing_search = missing_confirm = 0
    for org_id, base in targets.items():
        sp = search_path(org_id)
        cp = confirm_path(org_id)
        if not sp.exists():
            missing_search += 1
            continue
        srec = json.loads(sp.read_text(encoding="utf-8"))
        for i, h in enumerate(srec.get("hits") or [], start=1):
            search_rows.append({
                "org_id": org_id,
                "org_name": srec.get("org_name", ""),
                "website_domain": srec.get("website_domain", ""),
                "query": h.get("query", ""),
                "rank": h.get("rank", i),
                "title": h.get("title", ""),
                "href": h.get("href", ""),
                "snippet": h.get("snippet", ""),
                "score": h.get("score", ""),
                "picked": "yes" if (h.get("href") and normalize_candidate(h["href"]) in (srec.get("picked") or [])) else "",
            })
        if not cp.exists():
            missing_confirm += 1
            results.append({
                "org_id": org_id,
                "org_name": base.get("org_name", ""),
                "website_domain": base.get("website_domain", ""),
                "careers_url": "",
                "catalogue_url": "",
                "system": "",
                "listing": "",
                "jobs_seen_on_page": "",
                "feed_jobs": "",
                "status_bucket": "search_only_unconfirmed",
                "evidence": "",
                "search_hits": len(srec.get("hits") or []),
                "pages_confirmed": 0,
                "bot_protection": "",
                "note": "confirm not run",
            })
            continue
        crec = json.loads(cp.read_text(encoding="utf-8"))
        for a in crec.get("attempts") or []:
            confirm_rows.append({
                "org_id": org_id,
                "org_name": crec.get("org_name", ""),
                "website_domain": crec.get("website_domain", ""),
                "candidate_url": a.get("candidate_url", ""),
                "source": a.get("source", ""),
                "robots": a.get("robots", ""),
                "status": a.get("status", ""),
                "final_url": a.get("final_url", ""),
                "system": a.get("system", ""),
                "catalogue_url": a.get("catalogue_url", ""),
                "listing": a.get("listing", ""),
                "jobs_seen": a.get("jobs_seen", ""),
                "bot_protection": a.get("bot_protection", ""),
                "error": a.get("error", ""),
            })
        cats = crec.get("catalogues") or []
        system = cats[0]["system"] if cats else ""
        catalogue = cats[0]["catalogue_url"] if cats else ""
        evidence = cats[0]["evidence"] if cats else ""
        listing = ""
        jobs_seen = ""
        protection = ""
        for a in crec.get("attempts") or []:
            if a.get("listing") and not listing:
                listing = a.get("listing") or ""
            if a.get("jobs_seen") != "" and jobs_seen == "":
                jobs_seen = a.get("jobs_seen")
            if a.get("bot_protection") and not protection:
                protection = a.get("bot_protection")
        careers = crec.get("careers_url") or ""
        if catalogue and not careers:
            careers = catalogue
        bucket = status_bucket(system, catalogue, None)
        if not catalogue and careers:
            bucket = "careers_url_no_ats"
        elif not catalogue and not careers:
            bucket = "no_careers_url_found"
        results.append({
            "org_id": org_id,
            "org_name": crec.get("org_name") or base.get("org_name", ""),
            "website_domain": crec.get("website_domain") or base.get("website_domain", ""),
            "careers_url": careers,
            "catalogue_url": catalogue,
            "system": system,
            "listing": listing,
            "jobs_seen_on_page": jobs_seen,
            "feed_jobs": "",
            "status_bucket": bucket,
            "evidence": evidence,
            "search_hits": len(srec.get("hits") or []),
            "pages_confirmed": len(crec.get("attempts") or []),
            "bot_protection": protection,
            "note": crec.get("stop_reason") or (
                "; ".join(f"{c['system']}:{c['catalogue_url']}" for c in cats[1:])
                if len(cats) > 1 else ""
            ),
        })

    _write(SEARCH_CSV, SEARCH_FIELDS, search_rows)
    _write(CONFIRM_CSV, CONFIRM_FIELDS, confirm_rows)
    _write(RESULTS_CSV, RESULT_FIELDS, results)
    print(f"results {len(results)}; missing search {missing_search}; missing confirm {missing_confirm}")
    print("buckets:", dict(Counter(r["status_bucket"] for r in results)))
    print("systems:", dict(Counter((r["system"] or "(none)") for r in results).most_common()))
    return 0


def probe(_args=None) -> int:
    if not RESULTS_CSV.exists():
        print("run classify first")
        return 1
    rows = list(csv.DictReader(RESULTS_CSV.open(encoding="utf-8")))
    fetcher = Fetcher(RAW / "probe-requests.log")
    out = []
    wave = []
    for row in rows:
        system = row.get("system") or ""
        cat = row.get("catalogue_url") or ""
        if system not in READY_READERS or not cat:
            out.append(row)
            continue
        _sys, feed = feed_for(cat)
        if not feed:
            row = {**row, "status_bucket": "ready_reader_unprobed", "note": (row.get("note") or "") + "; no feed"}
            out.append(row)
            continue
        r = fetcher.get(feed, f"feed:{row['org_id']}")
        body = r.pop("body")
        note = row.get("note") or ""
        if r.get("status") == 200:
            n = confirm.count_feed(_sys or system, body)
            bucket = status_bucket(system, cat, n)
            feed_jobs = "" if n is None else n
        else:
            feed_jobs = ""
            bucket = "ready_reader_feed_error"
            note = (note + f"; feed {r.get('status') or r.get('error')}").strip("; ")
        updated = {**row, "feed_jobs": feed_jobs, "status_bucket": bucket, "note": note}
        out.append(updated)
        if bucket == "ready_to_onboard":
            wave.append(updated)
        print(f"probe {row['org_name'][:40]}: {system} jobs={feed_jobs} -> {bucket}", flush=True)
    _write(RESULTS_CSV, RESULT_FIELDS, out)
    _write(PROBE_CSV, RESULT_FIELDS, [r for r in out if r.get("system") in READY_READERS])
    _write(WAVE_CSV, RESULT_FIELDS, wave)
    print(f"wave ready {len(wave)}")
    print("buckets:", dict(Counter(r["status_bucket"] for r in out)))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("search", "confirm"):
        p = sub.add_parser(name)
        p.add_argument("--limit", type=int, default=None)
        p.add_argument("--force", action="store_true")
    sub.add_parser("classify")
    sub.add_parser("probe")
    args = parser.parse_args()
    if args.command == "search":
        return run_search(args)
    if args.command == "confirm":
        return run_confirm(args)
    if args.command == "classify":
        return classify(args)
    if args.command == "probe":
        return probe(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
