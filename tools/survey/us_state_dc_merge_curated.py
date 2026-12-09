"""Merge curated cool-down OK boards into the DC shortlist (local artefacts only).

Skips company/gov/name-mismatch quality rejects and wrong-entity binds.
No production write.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from us_state_dc100 import SHORTLIST_FIELDS, SURVEY, load_shortlist, load_skips, save_tables  # noqa: E402
from us_state_dc100_quality import classify_row  # noqa: E402
from us_state_p0b_ceiling import compact, core_key  # noqa: E402

COOLDOWN = SURVEY / "us-state-dc-curated-cooldown.csv"

# Seed name must roughly match IRS name (reject bad binds like EDF→Americans United).
BAD_SEED_BINDS = {
    ("environmental defense fund", "americans united"),
}


def name_ok(seed: str, irs: str) -> bool:
    s = (seed or "").lower()
    i = (irs or "").lower()
    for a, b in BAD_SEED_BINDS:
        if a in s and b in i:
            return False
    sc = core_key(compact(seed))
    ic = core_key(compact(irs))
    if sc and ic and (sc in ic or ic in sc):
        return True
    # token overlap
    st = {t for t in sc.split() if len(t) >= 4} if False else set()
    # use compact strings as bags of 4+ letter runs
    import re
    st = {t for t in re.findall(r"[a-z0-9]{4,}", s) if t not in {"foundation", "inc", "fund"}}
    it = {t for t in re.findall(r"[a-z0-9]{4,}", i) if t not in {"foundation", "inc", "fund"}}
    return bool(st & it)


def main() -> int:
    if not COOLDOWN.exists():
        print(f"Missing {COOLDOWN}", flush=True)
        return 1
    shortlist = load_shortlist()
    skips = load_skips()
    done = {r["ein"] for r in shortlist}
    added = 0
    for row in csv.DictReader(COOLDOWN.open(encoding="utf-8")):
        if row.get("ok") != "yes":
            continue
        ein = (row.get("ein") or "").strip()
        if not ein or ein in done:
            continue
        seed = row.get("seed_name") or ""
        irs = row.get("irs_name") or ""
        if not name_ok(seed, irs):
            print(f"REJECT bind {seed} → {irs[:40]}", flush=True)
            continue
        cand = {
            "ein": ein,
            "irs_name": irs,
            "irs_amount": "",
            "system": row.get("system") or "",
            "reader_class": "",
            "board_url": row.get("board_url") or "",
            "catalogue_url": row.get("board_url") or "",
            "jobs_seen": row.get("jobs_seen") or 0,
            "listing": "",
            "source": "curated-cooldown",
            "verify_status": row.get("reason") or "jobs_live",
            "note": f"seed={seed}",
        }
        bucket, note = classify_row(cand)
        if bucket in {"company_tenant", "bad_host", "product_unfit", "name_mismatch"}:
            print(f"REJECT quality {seed}: {bucket} ({note})", flush=True)
            continue
        shortlist.append(cand)
        done.add(ein)
        added += 1
        print(f"ADD {seed} {cand['system']} jobs={cand['jobs_seen']} bucket={bucket}", flush=True)

    save_tables(shortlist, skips, {"phase": "merge-curated", "added": added})
    print(f"Shortlist now {len(shortlist)}; added {added}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
