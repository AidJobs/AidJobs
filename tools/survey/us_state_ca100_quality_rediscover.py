"""CA-100 quality re-discover (read-only).

Classifies the shortlist with company-tenant / aggregator / gov gates, then
re-searches careers URLs for rejected host rows and foundation EINs whose board
was a false company ATS. Writes:

  docs/architecture/source-survey/us-state-ca100-quality-classify.csv
  docs/architecture/source-survey/us-state-ca100-quality-rediscover.csv
  docs/architecture/source-survey/us-state-ca100-onboard-batch2-candidates.csv

No production probe, activate, crawl, or DB write.
"""
from __future__ import annotations

import csv
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from careers import strip_query, system_of, tenant_of  # noqa: E402
from us_state_ca100 import (  # noqa: E402
    AGGREGATOR_HOSTS,
    SHORTLIST_CSV,
    SURVEY,
    is_aggregator,
    search_careers_candidates,
)
from us_state_p0b_ceiling import compact, core_key  # noqa: E402

BATCH1_CSV = SURVEY / "us-state-ca100-onboard-batch1.csv"
CLASSIFY_CSV = SURVEY / "us-state-ca100-quality-classify.csv"
REDISCOVER_CSV = SURVEY / "us-state-ca100-quality-rediscover.csv"
BATCH2_CSV = SURVEY / "us-state-ca100-onboard-batch2-candidates.csv"

# Already live on AidJobs (Batch 1 or earlier waves).
ALREADY_LIVE_TENANTS = frozenset({
    "mozilla", "chanzuckerberginitiative", "omidyarnetwork",
    "streetchildcareers", "midpenhousing", "bluestarfamilies", "abilitypath",
    "recidiviz", "westcoastchildrensclinic", "granum", "mercyforanimals",
    "pacificlegalfoundation", "imagineworldwide", "thorn", "missionbit",
    "tippingpointcommunity", "harriett-buhai-center-for-family-law", "unitary",
    "newsrevenuehub", "access-services-3", "centerforeldersindependence",
    "dnwest",
})

# For-profit / vendor boards wrongly glued to foundation EINs (spot-check).
COMPANY_TENANTS = frozenset({
    "gitlab", "airbnb", "opentable", "mercury", "clear", "checkr", "greenhouse",
    "gofundme", "shopmonkey", "erasca", "blend", "maravailifesciences",
    "urbancompass", "agency", "coast", "freenow", "lincoln", "galileo",
    "reflective", "rclco", "knock", "weave", "essential", "solmentalhealth",
    "ayana", "oldmill", "humanmade", "marcusmillichap", "langara", "enterprise",
    "broadinstitute",  # Broad Institute ≠ Broad Foundation board
})

BLOCK_HOST_SUBSTR = (
    "cdcr.ca.gov", "cdss.ca.gov", "calcareers.ca.gov", "calopps.org",
    "governmentjobs.com", "socalnonprofitjobs.org", "impactjobs.org",
    "wellfound.com", "councilofnonprofits.org", "jobsatheadstart.org",
    "govhealthjobs.com", "dreamworkhq.com", "workforcesandiego.com",
    "builtin.com", "indeed.com", "linkedin.com", "idealist.org",
    "publichealthcareers.org", "kaiserpermanentejobs.org",
    "commonspirit.careers", "gainwelltechnologies.com",
)

# Hospitals / plans / regional centers — product-unfit even with a real board.
PRODUCT_UNFIT_NAME = re.compile(
    r"HEALTH PLAN|MEDICAL CARE|REGIONAL CENTER|DEVELOPMENTAL (DISABILIT|SERVICE)"
    r"|KAISER FOUNDATION HEALTH|CEDARS-SINAI|SCRIPPS HEALTH|CLINICAS DE SALUD",
    re.I,
)

READY_SYSTEMS = frozenset({
    "Greenhouse", "Workable", "Lever", "Personio",
})
GATED_SYSTEMS = frozenset({"BambooHR", "Jobvite"})  # need allowlist expand


def _tenant(url: str) -> str:
    system, account, _site = tenant_of(url)
    if account:
        return account.lower()
    host = (urlsplit(url).hostname or "").lower()
    if host.endswith(".bamboohr.com"):
        return host.split(".")[0]
    if "personio" in host:
        return host.split(".")[0].lower()
    path = urlsplit(url).path.strip("/").split("/")[0].lower()
    return path


def _name_slug_fit(irs_name: str, url: str) -> tuple[bool, str]:
    """Require some token overlap between IRS name and board tenant/host."""
    tenant = _tenant(url)
    host = (urlsplit(url).hostname or "").lower()
    name_c = core_key(compact(irs_name))
    slug = tenant or host.split(".")[0]
    slug_c = core_key(compact(slug.replace("-", " ").replace("_", " ").replace(".", " ")))
    if not name_c or not slug_c:
        return False, "empty_key"
    if slug_c and slug_c in name_c:
        return True, "slug_in_name"
    if name_c and len(name_c) >= 6 and name_c in slug_c:
        return True, "name_in_slug"
    # Word tokens ≥4 letters from original strings.
    name_tokens = {
        t for t in re.findall(r"[a-z0-9]{4,}", (irs_name or "").lower())
        if t not in {
            "foundation", "fund", "incorporated", "corporation", "association",
            "charitable", "family", "organization", "organisation", "inc", "corp",
        }
    }
    slug_tokens = set(re.findall(r"[a-z0-9]{4,}", (slug + " " + host).lower()))
    if name_tokens & slug_tokens:
        return True, "token_overlap"
    blob = f"{tenant} {host}".lower()
    aliases = (
        ("sandberg", "sgff"),
        ("earthjustice", "earthjustice"),
        ("textile", "textile"),
        ("global energy", "globalenergy"),
        ("human appeal", "humanappeal"),
        ("global fund for women", "globalfundforwomen"),
        ("youth development", "ylabs"),
        ("valhalla", "valhalla"),
        ("marin community", "marincf"),
        ("healthright", "healthright"),
        ("public land", "tpl"),
        ("crystal stairs", "crystalstairs"),
        ("jwch", "jwch"),
        ("samueli", "samueli"),
        ("1-stopasia", "1-stopasia"),
        ("stopasia", "1-stopasia"),
        ("petersen", "petersen"),
        ("rural communities", "rural"),
        ("baker street", "bakerstreet"),
        ("mypath", "mypath"),
        ("primed", "primed"),
    )
    name_l = (irs_name or "").lower()
    for needle, mark in aliases:
        if needle in name_l and mark in blob:
            return True, f"alias:{mark}"
    if "paylocity.com" in host and "north bay" in name_l:
        return True, "paylocity_path"
    if "catsone.com" in host and "public land" in name_l:
        return True, "alias:tpl"
    return False, "no_overlap"


def classify_row(row: dict, batch1_urls: set[str]) -> tuple[str, str]:
    url = (row.get("board_url") or "").strip()
    host = (urlsplit(url).hostname or "").lower()
    tenant = _tenant(url)
    name = row.get("irs_name") or ""
    key = url.rstrip("/").lower()

    if key in batch1_urls or any(key.startswith(b) for b in batch1_urls):
        return "batch1_done", "already onboarded Batch 1"
    if tenant in ALREADY_LIVE_TENANTS:
        return "already_live", f"tenant {tenant} already live"
    if any(b in host for b in BLOCK_HOST_SUBSTR) or host in AGGREGATOR_HOSTS:
        return "bad_host", f"gov/aggregator host {host}"
    if is_aggregator(url):
        return "bad_host", "aggregator"
    if tenant in COMPANY_TENANTS:
        return "company_tenant", f"blocked tenant {tenant}"
    if PRODUCT_UNFIT_NAME.search(name):
        return "product_unfit", "health plan / hospital / regional center"
    fit, why = _name_slug_fit(name, url)
    if not fit:
        return "name_mismatch", why
    system = row.get("system") or system_of(url) or "unknown"
    if system in READY_SYSTEMS:
        return "ready_candidate", why
    if system in GATED_SYSTEMS or host.endswith(".bamboohr.com") or "jobvite.com" in host:
        return "gated_candidate", "needs allowlist expand + cool-down"
    if "myworkdayjobs.com" in host:
        return "workday_candidate", "existing Workday reader; robots/cool-down risk"
    if "rippling.com" in host or "paylocity.com" in host or "recruitee.com" in host:
        return "needs_reader", system or host
    if "catsone.com" in host or "applicantpro.com" in host or "inline.group" in host:
        return "html_candidate", "own-site / niche ATS via general reader"
    if system.startswith("own site") or not system:
        return "html_candidate", "own-site HTML"
    return "other_candidate", system or why


def load_batch1_urls() -> set[str]:
    if not BATCH1_CSV.exists():
        return set()
    rows = list(csv.DictReader(BATCH1_CSV.open(encoding="utf-8")))
    return {r["board_url"].rstrip("/").lower() for r in rows if r.get("board_url")}


def classify_all() -> list[dict]:
    batch1 = load_batch1_urls()
    rows = list(csv.DictReader(SHORTLIST_CSV.open(encoding="utf-8")))
    out = []
    for r in rows:
        bucket, note = classify_row(r, batch1)
        out.append({
            **{k: r.get(k, "") for k in (
                "rank", "ein", "irs_name", "irs_amount", "system", "reader_class",
                "board_url", "catalogue_url", "jobs_seen", "source",
            )},
            "quality_bucket": bucket,
            "quality_note": note,
        })
    return out


def pick_rediscover_targets(classified: list[dict]) -> list[dict]:
    """Re-search orgs whose shortlist URL was wrong but EIN may still be useful."""
    want = {"bad_host", "company_tenant", "name_mismatch"}
    # Skip obvious product-unfit and CDCR-noise regional centers already tagged.
    targets = []
    for r in classified:
        if r["quality_bucket"] not in want:
            continue
        if PRODUCT_UNFIT_NAME.search(r["irs_name"] or ""):
            continue
        # Skip pure CDCR false positives with tiny jobs_seen=1 and prison-host glue
        # only when name itself is not a known NP brand — still try foundations.
        targets.append(r)
    # Prefer larger finance + foundations/NGOs with real names; cap for rate limits.
    targets.sort(key=lambda r: -int(float(r.get("irs_amount") or 0)))
    return targets[:40]


def rediscover_one(row: dict) -> dict:
    name = row["irs_name"]
    ein = row["ein"]
    candidates = search_careers_candidates(name)
    kept = []
    for cand in candidates:
        host = (urlsplit(cand).hostname or "").lower()
        if any(b in host for b in BLOCK_HOST_SUBSTR) or is_aggregator(cand):
            continue
        tenant = _tenant(cand)
        if tenant in COMPANY_TENANTS or tenant in ALREADY_LIVE_TENANTS:
            continue
        fit, why = _name_slug_fit(name, cand)
        if not fit:
            continue
        system = system_of(cand) or ""
        kept.append({
            "url": cand,
            "system": system,
            "tenant": tenant,
            "fit": why,
        })
    best = kept[0] if kept else None
    return {
        "ein": ein,
        "irs_name": name,
        "irs_amount": row.get("irs_amount", ""),
        "old_url": row.get("board_url", ""),
        "old_bucket": row.get("quality_bucket", ""),
        "candidates_n": len(candidates),
        "kept_n": len(kept),
        "best_url": best["url"] if best else "",
        "best_system": best["system"] if best else "",
        "best_fit": best["fit"] if best else "",
        "all_kept": " | ".join(k["url"] for k in kept[:5]),
        "searched_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def propose_batch2(classified: list[dict], rediscovered: list[dict]) -> list[dict]:
    """Batch 2: no new readers; prefer ready feeds; note gated BambooHR/Jobvite."""
    proposals: list[dict] = []

    def add(row: dict, *, system: str, url: str, decision: str, note: str,
            org_type: str = "ingo", source_type: str = "api") -> None:
        proposals.append({
            "rank": row.get("rank", ""),
            "ein": row["ein"],
            "irs_name": row["irs_name"],
            "system": system,
            "board_url": url,
            "jobs_seen": row.get("jobs_seen", ""),
            "org_type": org_type,
            "source_type": source_type,
            "decision": decision,
            "note": note,
        })

    # Ready leftovers from shortlist (after quality).
    for r in classified:
        if r["quality_bucket"] == "ready_candidate":
            url = r["board_url"]
            system = r["system"]
            org_type = "foundation" if re.search(
                r"FOUNDATION|FUND\b", r["irs_name"], re.I
            ) else "ingo"
            add(r, system=system, url=url, decision="batch2_ready",
                note=f"quality ok ({r['quality_note']})", org_type=org_type)

        elif r["quality_bucket"] == "html_candidate":
            # Prefer clear NP own-site with careers path.
            url = r["board_url"]
            host = (urlsplit(url).hostname or "").lower()
            if any(x in host for x in (
                "marincf.org", "healthright360.org", "samueli.org", "valhalla.org",
                "tpl.catsone.com", "crystalstairs", "jwch",
            )):
                add(r, system=r["system"] or "own site", url=url,
                    decision="batch2_html", note=f"own-site/HTML ({r['quality_note']})",
                    source_type="html")

        elif r["quality_bucket"] == "gated_candidate":
            add(r, system=r["system"], url=r["board_url"],
                decision="hold_allowlist",
                note="BambooHR/Jobvite: needs allowlist PR + cool-down before onboard")

        elif r["quality_bucket"] == "workday_candidate":
            # Only keep if name fit already passed and not company.
            if "marcusmillichap" in (r["board_url"] or "").lower():
                continue
            add(r, system="Workday", url=r["board_url"],
                decision="hold_workday",
                note="Workday reader exists; confirm robots + cool-down before onboard")

    # Rediscovered ready boards.
    by_ein = {r["ein"]: r for r in classified}
    for rd in rediscovered:
        if not rd.get("best_url"):
            continue
        url = rd["best_url"]
        system = rd["best_system"] or system_of(url) or "unknown"
        base = by_ein.get(rd["ein"], {"ein": rd["ein"], "irs_name": rd["irs_name"],
                                      "rank": "", "jobs_seen": ""})
        org_type = "foundation" if re.search(
            r"FOUNDATION|FUND\b", rd["irs_name"], re.I
        ) else "ingo"
        if system in ("Greenhouse", "Workable", "Lever", "Personio"):
            add(base, system=system, url=url, decision="batch2_rediscovered",
                note=f"re-discovered; old was {rd['old_bucket']}", org_type=org_type)
        elif system == "BambooHR" or (urlsplit(url).hostname or "").endswith(".bamboohr.com"):
            add(base, system="BambooHR", url=url, decision="hold_allowlist",
                note="re-discovered BambooHR; needs allowlist")
        elif "jobvite.com" in url:
            add(base, system="Jobvite", url=url, decision="hold_allowlist",
                note="re-discovered Jobvite; needs allowlist")
        else:
            add(base, system=system or "own site", url=url, decision="batch2_html",
                note=f"re-discovered non-feed ({system})", source_type="html",
                org_type=org_type)

    # Deduplicate by URL.
    seen: set[str] = set()
    uniq = []
    for p in proposals:
        key = p["board_url"].rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    return uniq


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main() -> int:
    print("Classifying shortlist…", flush=True)
    classified = classify_all()
    write_csv(
        CLASSIFY_CSV,
        classified,
        [
            "rank", "ein", "irs_name", "irs_amount", "system", "reader_class",
            "board_url", "catalogue_url", "jobs_seen", "source",
            "quality_bucket", "quality_note",
        ],
    )
    counts = Counter(r["quality_bucket"] for r in classified)
    print("Quality buckets:", dict(counts), flush=True)

    targets = pick_rediscover_targets(classified)
    print(f"Re-discover targets: {len(targets)} (DDGS, rate-limited)", flush=True)
    rediscovered = []
    for i, row in enumerate(targets, 1):
        print(f"  [{i}/{len(targets)}] {row['irs_name'][:50]}…", flush=True)
        try:
            rediscovered.append(rediscover_one(row))
        except Exception as exc:  # noqa: BLE001
            rediscovered.append({
                "ein": row["ein"],
                "irs_name": row["irs_name"],
                "irs_amount": row.get("irs_amount", ""),
                "old_url": row.get("board_url", ""),
                "old_bucket": row.get("quality_bucket", ""),
                "candidates_n": 0,
                "kept_n": 0,
                "best_url": "",
                "best_system": "",
                "best_fit": f"error:{exc}",
                "all_kept": "",
                "searched_at": datetime.now(UTC).isoformat(timespec="seconds"),
            })
        time.sleep(1.0)

    write_csv(
        REDISCOVER_CSV,
        rediscovered,
        [
            "ein", "irs_name", "irs_amount", "old_url", "old_bucket",
            "candidates_n", "kept_n", "best_url", "best_system", "best_fit",
            "all_kept", "searched_at",
        ],
    )
    hits = [r for r in rediscovered if r.get("best_url")]
    print(f"Re-discover hits with name fit: {len(hits)}/{len(rediscovered)}", flush=True)

    batch2 = propose_batch2(classified, rediscovered)
    write_csv(
        BATCH2_CSV,
        batch2,
        [
            "rank", "ein", "irs_name", "system", "board_url", "jobs_seen",
            "org_type", "source_type", "decision", "note",
        ],
    )
    dec = Counter(r["decision"] for r in batch2)
    print("Batch 2 candidate decisions:", dict(dec), flush=True)
    for r in batch2:
        print(
            f"  {r['decision']:18} {r['system']:12} {r['irs_name'][:40]:40} {r['board_url'][:60]}",
            flush=True,
        )
    print(f"Wrote {CLASSIFY_CSV.name}, {REDISCOVER_CSV.name}, {BATCH2_CSV.name}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
