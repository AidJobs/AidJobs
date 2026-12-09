"""Build DC discovery wave 1 candidates CSV from quality classify + holds."""
from __future__ import annotations

import csv
from pathlib import Path

SURVEY = Path(__file__).resolve().parents[2] / "docs" / "architecture" / "source-survey"
CLASSIFY = SURVEY / "us-state-dc100-quality-classify.csv"
OUT = SURVEY / "us-state-dc100-discovery-wave1-candidates.csv"

FIELDS = [
    "tier", "ein", "irs_name", "dba_or_alias", "system", "board_url", "jobs_seen",
    "org_type", "source_type", "decision", "note",
]


def org_type(name: str) -> str:
    n = (name or "").upper()
    if "FOUNDATION" in n or "FUND" in n:
        return "foundation"
    return "ingo"


def main() -> int:
    rows = list(csv.DictReader(CLASSIFY.open(encoding="utf-8")))
    out = []
    for r in rows:
        bucket = r.get("quality_bucket") or ""
        jobs = int(float(r.get("jobs_seen") or 0))
        system = r.get("system") or ""
        url = r.get("board_url") or ""
        name = r.get("irs_name") or ""
        ein = r.get("ein") or ""
        base = {
            "ein": ein,
            "irs_name": name,
            "dba_or_alias": "",
            "system": system,
            "board_url": url,
            "jobs_seen": jobs,
            "org_type": org_type(name),
        }
        if bucket == "ready_candidate":
            source_type = "html" if "icims.com" in url else "api"
            out.append({
                **base,
                "tier": "A",
                "source_type": source_type,
                "decision": "propose_probe",
                "note": f"quality ready; {r.get('quality_note','')}; AidJobsBot cool-down in investigate",
            })
        elif bucket == "gated_candidate":
            out.append({
                **base,
                "tier": "B",
                "source_type": "api",
                "decision": "hold_allowlist",
                "note": "BambooHR/JazzHR gated — allowlist or JazzHR reader pack later",
            })
        elif bucket == "workday_candidate":
            out.append({
                **base,
                "tier": "C",
                "source_type": "html",
                "decision": "hold_workday_robots",
                "note": r.get("quality_note", ""),
            })
        elif bucket == "company_tenant":
            out.append({
                **base,
                "tier": "X",
                "source_type": "api",
                "decision": "reject_company",
                "note": r.get("quality_note", ""),
            })
        elif bucket in {"bad_host", "product_unfit", "name_mismatch"}:
            out.append({
                **base,
                "tier": "X",
                "source_type": "html",
                "decision": f"reject_{bucket}",
                "note": r.get("quality_note", ""),
            })
        elif bucket == "needs_reader":
            out.append({
                **base,
                "tier": "C",
                "source_type": "html",
                "decision": "hold_no_reader",
                "note": r.get("quality_note", ""),
            })
        elif bucket == "html_candidate":
            # Helvetas Switzerland careers — entity risk
            if "helvetas.org" in url and "switzerland" in url:
                out.append({
                    **base,
                    "tier": "X",
                    "source_type": "html",
                    "decision": "reject_entity",
                    "note": "Swiss Helvetas careers URL for HELVETAS USA EIN",
                })
            else:
                out.append({
                    **base,
                    "tier": "C",
                    "source_type": "html",
                    "decision": "hold_html",
                    "note": r.get("quality_note", ""),
                })
        else:
            out.append({
                **base,
                "tier": "C",
                "source_type": "html",
                "decision": "hold_other",
                "note": f"{bucket}: {r.get('quality_note','')}",
            })

    # Extra holds from curated/targeted not on shortlist
    extras = [
        {
            "tier": "C", "ein": "522096845", "irs_name": "NEW AMERICA FOUNDATION",
            "dba_or_alias": "New America", "system": "JazzHR",
            "board_url": "https://www.newamerica.org/careers/", "jobs_seen": 1,
            "org_type": "ingo", "source_type": "html", "decision": "hold_jazzhr",
            "note": "Curated cool-down saw JazzHR listing; wait for JazzHR reader (CA leftovers also deferred)",
        },
        {
            "tier": "C", "ein": "521257057", "irs_name": "WORLD RESOURCES INSTITUTE",
            "dba_or_alias": "WRI", "system": "Workday",
            "board_url": "https://wri.wd501.myworkdayjobs.com/WRI", "jobs_seen": 0,
            "org_type": "ingo", "source_type": "html", "decision": "hold_workday_robots",
            "note": "P0b Workday; verify saw zero_jobs / robots risk",
        },
        {
            "tier": "C", "ein": "", "irs_name": "PRESIDENTS ALLIANCE ON HIGHER EDUCATION AND IMMIGRATION",
            "dba_or_alias": "Presidents Alliance", "system": "BambooHR",
            "board_url": "https://presidentsalliance.bamboohr.com/careers", "jobs_seen": 1,
            "org_type": "ingo", "source_type": "api", "decision": "hold_allowlist",
            "note": "BambooHR 1 job; not bound to DC queue EIN yet — bind before onboard",
        },
    ]
    out.extend(extras)

    # Rank Tier A by jobs desc
    a = [r for r in out if r["tier"] == "A"]
    rest = [r for r in out if r["tier"] != "A"]
    a.sort(key=lambda r: -int(r["jobs_seen"] or 0))
    ordered = a + rest

    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(ordered)
    print(f"Wrote {OUT}: Tier A {len(a)}; total {len(ordered)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
