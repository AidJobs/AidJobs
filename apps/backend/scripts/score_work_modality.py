r"""Score ``classify_work_modality`` against a gold-label CSV (T2-09 / D-18).

Offline harness — no database required. Designed for the ~200 US hand-label
protocol: owner fills a ``gold`` column; this script reports accuracy,
precision/recall for ``remote`` (primary gate), hybrid precision, confusion,
and false ``remote`` rows.

Synthetic fixture (always in-repo)::

    apps/backend/.venv311/Scripts/python.exe `
        apps/backend/scripts/score_work_modality.py `
        --csv apps/backend/tests/fixtures/work_modality_synthetic.csv

Hand-label CSV columns (minimum): ``id``, ``gold``, ``title``, ``location``,
``description``. Optional ``places`` (pipe-separated). Empty gold rows are
skipped (export-before-label workflow).

Pass bar (plan recommendation; not enforced as exit code unless ``--strict``):
precision(remote) ≥ 0.95, recall(remote) ≥ 0.70, zero false remote on gold onsite.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.remote_modality import classify_work_modality  # noqa: E402

LABELS = ("remote", "hybrid", "onsite", "unknown")


def _places(row: dict[str, str]) -> list[str] | None:
    raw = (row.get("places") or "").strip()
    if not raw:
        return None
    return [p.strip() for p in raw.split("|") if p.strip()]


def predict_row(row: dict[str, str]) -> str:
    return classify_work_modality(
        row.get("title"),
        row.get("description"),
        location=row.get("location"),
        places=_places(row),
    )


def load_labelled(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    out: list[dict[str, str]] = []
    for row in rows:
        gold = (row.get("gold") or "").strip().lower()
        if not gold:
            continue
        if gold not in LABELS:
            raise SystemExit(f"invalid gold {gold!r} for id={row.get('id')!r}")
        out.append(row)
    return out


def score(rows: list[dict[str, str]]) -> dict[str, Any]:
    confusion: Counter[tuple[str, str]] = Counter()
    false_remote_onsite: list[dict[str, str]] = []
    false_remote: list[dict[str, str]] = []
    for row in rows:
        gold = (row.get("gold") or "").strip().lower()
        pred = predict_row(row)
        confusion[(gold, pred)] += 1
        if pred == "remote" and gold != "remote":
            false_remote.append({"id": row.get("id", ""), "gold": gold, "pred": pred})
        if pred == "remote" and gold == "onsite":
            false_remote_onsite.append({"id": row.get("id", ""), "title": row.get("title", "")})

    def _count(gold: str | None = None, pred: str | None = None) -> int:
        total = 0
        for (g, p), n in confusion.items():
            if gold is not None and g != gold:
                continue
            if pred is not None and p != pred:
                continue
            total += n
        return total

    n = len(rows)
    correct = sum(n for (g, p), n in confusion.items() if g == p)
    tp_remote = _count(gold="remote", pred="remote")
    fp_remote = _count(pred="remote") - tp_remote
    fn_remote = _count(gold="remote") - tp_remote
    prec_remote = tp_remote / (tp_remote + fp_remote) if (tp_remote + fp_remote) else 0.0
    rec_remote = tp_remote / (tp_remote + fn_remote) if (tp_remote + fn_remote) else 0.0
    tp_hybrid = _count(gold="hybrid", pred="hybrid")
    fp_hybrid = _count(pred="hybrid") - tp_hybrid
    prec_hybrid = tp_hybrid / (tp_hybrid + fp_hybrid) if (tp_hybrid + fp_hybrid) else 0.0

    return {
        "n": n,
        "accuracy": correct / n if n else 0.0,
        "precision_remote": prec_remote,
        "recall_remote": rec_remote,
        "precision_hybrid": prec_hybrid,
        "confusion": confusion,
        "false_remote": false_remote,
        "false_remote_onsite": false_remote_onsite,
        "pass_bar": (
            prec_remote >= 0.95
            and rec_remote >= 0.70
            and len(false_remote_onsite) == 0
        ),
    }


def print_report(result: dict[str, Any], out=print) -> None:
    out(f"labelled rows: {result['n']}")
    out(f"accuracy: {result['accuracy']:.3f}")
    out(f"precision(remote): {result['precision_remote']:.3f}")
    out(f"recall(remote): {result['recall_remote']:.3f}")
    out(f"precision(hybrid): {result['precision_hybrid']:.3f}")
    out(f"pass_bar: {result['pass_bar']}")
    out("")
    out("confusion (gold → pred):")
    for gold in LABELS:
        for pred in LABELS:
            n = result["confusion"].get((gold, pred), 0)
            if n:
                out(f"  {gold:8} → {pred:8}: {n}")
    if result["false_remote"]:
        out("")
        out(f"false remote predictions ({len(result['false_remote'])}):")
        for row in result["false_remote"][:25]:
            out(f"  id={row['id']} gold={row['gold']}")
    if result["false_remote_onsite"]:
        out("")
        out("CRITICAL: false remote on gold onsite:")
        for row in result["false_remote_onsite"]:
            out(f"  id={row['id']} title={row['title']!r}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Score work_modality classifier vs gold CSV.")
    parser.add_argument(
        "--csv",
        type=Path,
        required=True,
        help="Gold CSV with columns id,gold,title,location,description",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 when the recommended pass bar fails.",
    )
    args = parser.parse_args(argv)
    if not args.csv.is_file():
        print(f"CSV not found: {args.csv}", file=sys.stderr)
        return 2
    rows = load_labelled(args.csv)
    if not rows:
        print("no labelled rows (gold column empty?)", file=sys.stderr)
        return 2
    result = score(rows)
    print_report(result)
    if args.strict and not result["pass_bar"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
