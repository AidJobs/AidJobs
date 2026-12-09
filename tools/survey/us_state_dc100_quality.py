"""DC-100 quality classify (read-only).

Classifies the DC shortlist with company-tenant / aggregator / gov / school /
hospital / name↔slug gates. Writes:

  docs/architecture/source-survey/us-state-dc100-quality-classify.csv

No production probe, activate, crawl, or DB write.
"""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from careers import system_of, tenant_of  # noqa: E402
from us_state_dc100 import (  # noqa: E402
    AGGREGATOR_HOSTS,
    SHORTLIST_CSV,
    SURVEY,
    is_aggregator,
)
from us_state_p0b_ceiling import compact, core_key  # noqa: E402

CLASSIFY_CSV = SURVEY / "us-state-dc100-quality-classify.csv"

# For-profit / vendor boards wrongly glued to foundation EINs (spot-check).
COMPANY_TENANTS = frozenset({
    "gitlab", "airbnb", "opentable", "mercury", "clear", "checkr", "greenhouse",
    "gofundme", "shopmonkey", "erasca", "blend", "urbancompass", "agency",
    "coast", "freenow", "lincoln", "galileo", "reflective", "knock", "weave",
    "essential", "danaher", "arrow", "engine",  # company / wrong-entity boards
    "celsius", "blockchain", "fernandez",  # P0b name-glue to vendor boards
})

BLOCK_HOST_SUBSTR = (
    "governmentjobs.com", "usajobs.gov", "dc.gov", "careers.dc.gov",
    "idealist.org", "builtin.com", "indeed.com", "linkedin.com",
    "publichealthcareers.org", "wellfound.com", "councilofnonprofits.org",
    "devex.com", "reliefweb.int",
)

PRODUCT_UNFIT_NAME = re.compile(
    r"HEALTH PLAN|MEDICAL CARE|HOSPITAL|UNIVERSITY|COLLEGE|SCHOOL DISTRICT"
    r"|BOARD OF EDUCATION|KAISER FOUNDATION HEALTH|CHILDREN.?S HOSPITAL",
    re.I,
)

READY_SYSTEMS = frozenset({
    "Greenhouse", "Workable", "Lever", "Personio", "Ashby",
})
GATED_SYSTEMS = frozenset({"BambooHR", "Jobvite", "JazzHR"})


def _tenant(url: str) -> str:
    system, account, _site = tenant_of(url)
    if account:
        return account.lower()
    host = (urlsplit(url).hostname or "").lower()
    if host.endswith(".bamboohr.com"):
        return host.split(".")[0]
    if "personio" in host:
        return host.split(".")[0].lower()
    if "applytojob.com" in host:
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
    name_tokens = {
        t for t in re.findall(r"[a-z0-9]{4,}", (irs_name or "").lower())
        if t not in {
            "foundation", "fund", "incorporated", "corporation", "association",
            "charitable", "family", "organization", "organisation", "inc", "corp",
            "institute", "international", "national", "american", "washington",
        }
    }
    slug_tokens = set(re.findall(r"[a-z0-9]{4,}", (slug + " " + host).lower()))
    if name_tokens & slug_tokens:
        return True, "token_overlap"
    blob = f"{tenant} {host}".lower()
    aliases = (
        ("world central kitchen", "world-central-kitchen"),
        ("world wildlife", "worldwildlifefund"),
        ("national public radio", "nationalpublicradio"),
        ("evidence action", "evidence-action"),
        ("reproductive freedom", "reproductivefreedom"),
        ("american flood", "americanfloodcoalition"),
        ("search for common ground", "sfcg"),
        ("center for civilians", "civilians"),
        ("international council on clean transportation", "icct"),
        ("just vision", "justvision"),
        ("global fishing watch", "globalfishingwatch"),
        ("vital voices", "vitalvoices"),
        ("elizabeth glaser", "elizabethglaser"),
        ("gavi", "gavi"),
        ("brookings", "brookings"),
        ("ocean conservancy", "oceanconservancy"),
        ("refugees international", "refugeesinternational"),
        ("actionaid", "actionaid"),
        ("350", "350"),
        ("c4ads", "c4ads"),
        ("advanced defense", "c4ads"),
        ("aspira", "aspira"),
        ("merit america", "meritamerica"),
        ("american public health", "americanpublichealth"),
        ("one campaign", "onecampaign"),
        ("democracy forward", "democracyforward"),
    )
    name_l = (irs_name or "").lower()
    for needle, mark in aliases:
        if needle in name_l and mark in blob:
            return True, f"alias:{mark}"
    return False, "no_overlap"


def classify_row(row: dict) -> tuple[str, str]:
    url = (row.get("board_url") or "").strip()
    host = (urlsplit(url).hostname or "").lower()
    tenant = _tenant(url)
    name = row.get("irs_name") or ""

    if any(b in host for b in BLOCK_HOST_SUBSTR) or host in AGGREGATOR_HOSTS:
        return "bad_host", f"gov/aggregator host {host}"
    if is_aggregator(url):
        return "bad_host", "aggregator"
    if tenant in COMPANY_TENANTS:
        return "company_tenant", f"blocked tenant {tenant}"
    if PRODUCT_UNFIT_NAME.search(name):
        return "product_unfit", "school / hospital / health plan"
    fit, why = _name_slug_fit(name, url)
    if not fit:
        return "name_mismatch", why
    system = row.get("system") or system_of(url) or "unknown"
    if system in READY_SYSTEMS:
        return "ready_candidate", why
    if system in GATED_SYSTEMS or host.endswith(".bamboohr.com") or "jobvite.com" in host or "applytojob.com" in host:
        return "gated_candidate", "needs allowlist / JazzHR reader + cool-down"
    if "myworkdayjobs.com" in host:
        return "workday_candidate", "Workday; robots/cool-down risk"
    if "rippling.com" in host or "paylocity.com" in host or "recruitee.com" in host:
        return "needs_reader", system or host
    if "icims.com" in host:
        return "ready_candidate", "iCIMS reader Live (NRDC path)"
    if "smartrecruiters.com" in host:
        return "other_ats_candidate", system or host
    if "catsone.com" in host or "betterteam.com" in host or "applicantpro.com" in host:
        return "html_candidate", "own-site / niche ATS via general reader"
    if system.startswith("own site") or not system:
        return "html_candidate", "own-site HTML"
    return "other_candidate", system or why


def classify_all() -> list[dict]:
    rows = list(csv.DictReader(SHORTLIST_CSV.open(encoding="utf-8")))
    out = []
    for r in rows:
        bucket, note = classify_row(r)
        out.append({
            **{k: r.get(k, "") for k in (
                "rank", "ein", "irs_name", "irs_amount", "system", "reader_class",
                "board_url", "catalogue_url", "jobs_seen", "source",
            )},
            "quality_bucket": bucket,
            "quality_note": note,
        })
    return out


def main() -> int:
    if not SHORTLIST_CSV.exists():
        print(f"Missing {SHORTLIST_CSV}", flush=True)
        return 1
    classified = classify_all()
    SURVEY.mkdir(parents=True, exist_ok=True)
    fields = [
        "rank", "ein", "irs_name", "irs_amount", "system", "reader_class",
        "board_url", "catalogue_url", "jobs_seen", "source",
        "quality_bucket", "quality_note",
    ]
    with CLASSIFY_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(classified)
    counts = Counter(r["quality_bucket"] for r in classified)
    print(f"Wrote {CLASSIFY_CSV} ({len(classified)} rows)", flush=True)
    for bucket, n in counts.most_common():
        print(f"  {bucket}: {n}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
