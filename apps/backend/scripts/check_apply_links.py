r"""Read-only Apply-link health check (shape default; optional live probe).

Default mode classifies construction shapes over open jobs. Never writes the
database. Soft-404 / closed-banner expiry is out of scope (parked under §6).

Run shape-only from the repository root::

    & .\scripts\with-readonly-db.ps1 -- `
        apps\backend\.venv311\Scripts\python.exe `
        apps\backend\scripts\check_apply_links.py

Optional ``--probe`` GETs a paced sample (cap per host). Classifications:

- ``ok`` — 2xx/3xx without known soft-404 markers
- ``hard_404`` — HTTP 404 or Workday invalid-URL redirect
- ``soft_404`` — 200 body / final URL looks closed or not found
- ``inconclusive`` — WAF/202, 403, 405, 429, timeout, TLS, other

Exit code 1 when any shape **error** remains; probe findings never alone fail
the process (report only) so WAF noise does not break the check.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import psycopg2
from psycopg2.extras import RealDictCursor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.apply_url_heal import heal_apply_url  # noqa: E402
from contracts.apply_url_shape import (  # noqa: E402
    classify_family,
    shape_issues,
)

READONLY_URL_VAR = "AIDJOBS_READONLY_DB_URL"
READONLY_ROLE = "aidjobs_readonly"

OPEN_JOBS_SQL = """
    SELECT
        j.id::text AS id,
        j.title,
        j.apply_url,
        COALESCE(s.org_name, j.org_name, '(unknown)') AS org_name,
        s.careers_url AS careers_url
    FROM jobs j
    LEFT JOIN sources s ON s.id = j.source_id
    WHERE j.status = 'active'
      AND j.deleted_at IS NULL
      AND (j.deadline IS NULL OR j.deadline >= CURRENT_DATE)
      AND j.apply_url IS NOT NULL
      AND j.apply_url <> ''
    ORDER BY org_name, j.title, j.id
"""

SOFT_404_MARKERS = (
    "job not found",
    "position not found",
    "has been filled",
    "no longer available",
    "this job is closed",
    "this posting has expired",
    "error=true",
    "sorry, we can't find",
    "page not found",
    "invalid url",
)

USER_AGENT = "AidJobsApplyLinkHealth/1.0 (+https://www.aidjobs.co; read-only check)"


def _one(cursor, sql: str, params: dict | None = None) -> Any:
    cursor.execute(sql, params)
    row = cursor.fetchone()
    if isinstance(row, dict):
        return next(iter(row.values()))
    return row[0]


def connect_readonly(environ) -> Any:
    url = (environ.get(READONLY_URL_VAR) or "").strip()
    if not url:
        raise SystemExit(f"Missing {READONLY_URL_VAR}")
    conn = psycopg2.connect(url)
    conn.set_session(readonly=True)
    with conn.cursor() as cur:
        if _one(cur, "SHOW transaction_read_only") != "on":
            conn.close()
            raise SystemExit("transaction_read_only is not on; refusing to continue")
        role = _one(cur, "SELECT current_user")
        if role != READONLY_ROLE:
            conn.close()
            raise SystemExit(f"expected role {READONLY_ROLE}, got {role!r}")
    return conn


def classify_probe(status: int | None, final_url: str, body: str) -> str:
    lower_url = (final_url or "").lower()
    lower_body = (body or "")[:8000].lower()
    if status == 404:
        return "hard_404"
    if "error=true" in lower_url or "invalidurl" in lower_url.replace("-", ""):
        return "hard_404"
    if status in (202, 403, 405, 429) or status is None:
        return "inconclusive"
    if status >= 500:
        return "inconclusive"
    if any(marker in lower_body for marker in SOFT_404_MARKERS):
        return "soft_404"
    if status is not None and 200 <= status < 400:
        return "ok"
    return "inconclusive"


def probe_url(url: str, timeout: float = 12.0) -> tuple[str, int | None, str]:
    req = Request(url, method="GET", headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"})
    try:
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 — operator-run health check
            status = getattr(resp, "status", None) or resp.getcode()
            final = resp.geturl() or url
            body = resp.read(8000).decode("utf-8", errors="replace")
            return classify_probe(int(status), final, body), int(status), final
    except HTTPError as exc:
        body = ""
        try:
            body = exc.read(4000).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        final = exc.geturl() if hasattr(exc, "geturl") else url
        return classify_probe(int(exc.code), final or url, body), int(exc.code), final or url
    except (URLError, TimeoutError, OSError, ValueError):
        return "inconclusive", None, url


def run_shape(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter, Counter]:
    failures: list[dict[str, Any]] = []
    by_family: Counter = Counter()
    by_code: Counter = Counter()
    for row in rows:
        url = (row.get("apply_url") or "").strip()
        family = classify_family(url)
        by_family[family] += 1
        issues = shape_issues(url, careers_url=row.get("careers_url"))
        errors = [i for i in issues if i.severity == "error"]
        if not errors:
            continue
        for issue in errors:
            by_code[issue.code] += 1
        healed = heal_apply_url(
            url,
            careers_url=row.get("careers_url"),
            reference=None,
        )
        failures.append(
            {
                "id": row.get("id"),
                "org_name": row.get("org_name"),
                "title": row.get("title"),
                "apply_url": url,
                "family": family,
                "codes": [i.code for i in errors],
                "heal": healed.action,
            }
        )
    return failures, by_family, by_code


def run_probe(
    rows: list[dict[str, Any]],
    *,
    limit: int,
    per_host: int,
    delay_s: float,
) -> Counter:
    counts: Counter = Counter()
    host_seen: Counter = Counter()
    probed = 0
    for row in rows:
        if probed >= limit:
            break
        url = (row.get("apply_url") or "").strip()
        try:
            host = (urlparse(url).hostname or "").lower()
        except ValueError:
            counts["inconclusive"] += 1
            probed += 1
            continue
        if not host:
            counts["inconclusive"] += 1
            probed += 1
            continue
        if host_seen[host] >= per_host:
            continue
        host_seen[host] += 1
        label, status, final = probe_url(url)
        counts[label] += 1
        probed += 1
        print(
            f"  probe {label:13} status={status!s:>4}  "
            f"{(row.get('org_name') or '')[:28]:28}  {url[:90]}"
        )
        if final and final != url and label != "ok":
            print(f"           final={final[:100]}")
        if delay_s > 0:
            time.sleep(delay_s)
    counts["probed"] = probed
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--probe",
        action="store_true",
        help="Also GET a paced sample of Apply URLs (report only; never expires).",
    )
    parser.add_argument("--probe-limit", type=int, default=40, help="Max URLs to probe.")
    parser.add_argument(
        "--probe-per-host",
        type=int,
        default=3,
        help="Max probes per hostname.",
    )
    parser.add_argument(
        "--probe-delay",
        type=float,
        default=0.75,
        help="Seconds between probes.",
    )
    args = parser.parse_args(argv)

    conn = connect_readonly(os.environ)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(OPEN_JOBS_SQL)
            rows = list(cur.fetchall())
    finally:
        conn.close()

    failures, by_family, by_code = run_shape(rows)
    print(f"Open jobs with Apply URL: {len(rows)}")
    print("By family:")
    for family, count in sorted(by_family.items(), key=lambda item: (-item[1], item[0])):
        print(f"  {family:16} {count}")
    print(f"Shape errors: {len(failures)}")
    if by_code:
        print("By code:")
        for code, count in sorted(by_code.items(), key=lambda item: (-item[1], item[0])):
            print(f"  {code:28} {count}")
    for item in failures[:40]:
        print(
            f"  FAIL {item['family']:12} heal={item.get('heal', '?'):7} "
            f"{','.join(item['codes']):28} "
            f"{item['org_name'][:24]:24}  {item['apply_url'][:90]}"
        )
    if len(failures) > 40:
        print(f"  … {len(failures) - 40} more")

    if args.probe:
        print(
            f"\nProbe sample (limit={args.probe_limit}, "
            f"per_host={args.probe_per_host}, delay={args.probe_delay}s):"
        )
        probe_counts = run_probe(
            rows,
            limit=max(0, args.probe_limit),
            per_host=max(1, args.probe_per_host),
            delay_s=max(0.0, args.probe_delay),
        )
        print("Probe summary:")
        for key in ("ok", "hard_404", "soft_404", "inconclusive", "probed"):
            if key in probe_counts:
                print(f"  {key:13} {probe_counts[key]}")

    if failures:
        print("\nResult: shape failures present (exit 1).")
        return 1
    print("\nResult: no shape errors.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
