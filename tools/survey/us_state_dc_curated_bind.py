"""Bind curated DC HQ names to IRS DC queue EINs (read-only, local).

Writes docs/architecture/source-survey/us-state-dc-curated-bound.csv
No network; no production write.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from us_state_dc100 import QUEUE_CSV, SURVEY  # noqa: E402
from us_state_p0b_ceiling import compact, core_key  # noqa: E402

SEED = SURVEY / "us-state-dc-curated-seed.csv"
OUT = SURVEY / "us-state-dc-curated-bound.csv"

STOP = {
    "the", "and", "for", "of", "inc", "incorporated", "foundation", "fund",
    "association", "institute", "international", "national", "american",
    "organization", "organisation", "corp", "corporation", "usa", "us",
}


def tokens(name: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9]{3,}", (name or "").lower())
        if t not in STOP
    }


def score(seed_name: str, alias: str, irs_name: str) -> int:
    seed_c = core_key(compact(seed_name))
    alias_c = core_key(compact(alias)) if alias else ""
    irs_c = core_key(compact(irs_name))
    if not irs_c:
        return 0
    if seed_c and seed_c == irs_c:
        return 100
    if alias_c and alias_c == irs_c:
        return 95
    if seed_c and seed_c in irs_c:
        return 80
    if alias_c and alias_c in irs_c:
        return 75
    if seed_c and irs_c in seed_c and len(irs_c) >= 8:
        return 70
    st = tokens(seed_name) | tokens(alias)
    it = tokens(irs_name)
    overlap = st & it
    if not overlap:
        return 0
    return 40 + min(30, 5 * len(overlap))


def main() -> int:
    if not QUEUE_CSV.exists():
        print(f"Missing queue {QUEUE_CSV}; run us_state_dc100.py queue first", flush=True)
        return 1
    if not SEED.exists():
        print(f"Missing seed {SEED}", flush=True)
        return 1

    queue = list(csv.DictReader(QUEUE_CSV.open(encoding="utf-8")))
    seeds = list(csv.DictReader(SEED.open(encoding="utf-8")))
    rows = []
    for seed in seeds:
        name = (seed.get("name") or "").strip()
        alias = (seed.get("alias") or "").strip()
        best = None
        best_score = 0
        for org in queue:
            s = score(name, alias, org.get("irs_name") or "")
            if s > best_score:
                best_score = s
                best = org
        bound = best_score >= 70
        rows.append({
            "seed_name": name,
            "alias": alias,
            "hint_url": seed.get("hint_careers_or_ats") or "",
            "notes": seed.get("notes") or "",
            "bound": "yes" if bound else "no",
            "bind_score": best_score,
            "ein": (best or {}).get("ein", "") if bound else "",
            "irs_name": (best or {}).get("irs_name", "") if bound else "",
            "irs_amount": (best or {}).get("irs_amount", "") if bound else "",
            "queue_rank": (best or {}).get("rank", "") if bound else "",
            "candidate_irs_name": (best or {}).get("irs_name", ""),
            "candidate_ein": (best or {}).get("ein", ""),
            "candidate_score": best_score,
        })

    fields = list(rows[0].keys()) if rows else []
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    n_bound = sum(1 for r in rows if r["bound"] == "yes")
    print(f"Wrote {OUT} ({n_bound}/{len(rows)} bound to DC queue)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
