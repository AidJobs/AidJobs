"""Cool-down curated DC boards under AidJobsBot (read-only).

Probes hint URLs from us-state-dc-curated-bound.csv for bound EINs.
Writes us-state-dc-curated-cooldown.csv. No production crawl/DB write.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from careers import strip_query  # noqa: E402
from us_state_dc100 import (  # noqa: E402
    DISCOVER_RAW,
    SURVEY,
    is_aggregator,
    probe_url,
)
from confirm import Fetcher  # noqa: E402

BOUND = SURVEY / "us-state-dc-curated-bound.csv"
OUT = SURVEY / "us-state-dc-curated-cooldown.csv"
RAW = HERE / "raw" / "dc-curated-cooldown"


def main() -> int:
    if not BOUND.exists():
        print(f"Missing {BOUND}", flush=True)
        return 1
    RAW.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher(RAW / "requests.log")
    robots_cache: dict = {}
    rows = []
    for seed in csv.DictReader(BOUND.open(encoding="utf-8")):
        if seed.get("bound") != "yes":
            continue
        url = (seed.get("hint_url") or "").strip()
        if not url or is_aggregator(url):
            continue
        # Skip unverified guesses that look like fabricated Workday hosts.
        if "verify" in (seed.get("notes") or "").lower() and "myworkdayjobs.com" in url:
            rows.append({
                "seed_name": seed.get("seed_name", ""),
                "ein": seed.get("ein", ""),
                "irs_name": seed.get("irs_name", ""),
                "board_url": url,
                "system": "",
                "jobs_seen": 0,
                "ok": "no",
                "reason": "skipped_unverified_guess",
                "status": "",
                "robots": "",
            })
            continue
        result = probe_url(fetcher, robots_cache, RAW, url, "", 0)
        rows.append({
            "seed_name": seed.get("seed_name", ""),
            "ein": seed.get("ein", ""),
            "irs_name": seed.get("irs_name", ""),
            "board_url": strip_query(url),
            "system": result.get("system", ""),
            "jobs_seen": result.get("jobs_seen", 0),
            "ok": "yes" if result.get("ok") else "no",
            "reason": result.get("reason", ""),
            "status": result.get("status", ""),
            "robots": result.get("robots", ""),
        })
        host = (urlsplit(url).hostname or "")[:40]
        print(
            f"{'OK' if result.get('ok') else 'SKIP'} {seed.get('seed_name', '')[:36]} "
            f"{result.get('system')} jobs={result.get('jobs_seen')} "
            f"{result.get('reason')} host={host}",
            flush=True,
        )

    fields = [
        "seed_name", "ein", "irs_name", "board_url", "system", "jobs_seen",
        "ok", "reason", "status", "robots",
    ]
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    n_ok = sum(1 for r in rows if r["ok"] == "yes")
    print(f"Wrote {OUT} ({n_ok}/{len(rows)} ok)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
