"""Merge targeted probe OK+bound+ready boards into DC shortlist."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from us_state_dc100 import load_shortlist, load_skips, save_tables, SURVEY  # noqa: E402

PROBE = SURVEY / "us-state-dc-targeted-probe.csv"


def main() -> int:
    shortlist = load_shortlist()
    skips = load_skips()
    done = {r["ein"] for r in shortlist}
    added = 0
    for row in csv.DictReader(PROBE.open(encoding="utf-8")):
        if row.get("ok") != "yes" or row.get("bound") != "yes":
            continue
        if row.get("quality_bucket") not in {"ready_candidate", "gated_candidate", "html_candidate", "other_ats_candidate", "workday_candidate"}:
            # still allow ready only for wave1 merge
            if row.get("quality_bucket") != "ready_candidate":
                continue
        ein = row["ein"]
        if ein in done:
            continue
        if row.get("quality_bucket") != "ready_candidate":
            continue
        shortlist.append({
            "ein": ein,
            "irs_name": row.get("irs_name", ""),
            "irs_amount": "",
            "system": row.get("system", ""),
            "reader_class": "ready_now",
            "board_url": row.get("board_url", ""),
            "catalogue_url": row.get("board_url", ""),
            "jobs_seen": row.get("jobs_seen", 0),
            "listing": "",
            "source": "targeted-probe",
            "verify_status": row.get("reason", ""),
            "note": f"seed={row.get('seed_name','')}",
        })
        done.add(ein)
        added += 1
        print(f"ADD {row.get('seed_name')} jobs={row.get('jobs_seen')}", flush=True)
    save_tables(shortlist, skips, {"phase": "merge-targeted", "added": added})
    print(f"Shortlist now {len(shortlist)}; added {added}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
