"""Calibration against production and the P-1 verdict.

All memory figures are decimal megabytes (1 MB = 1,000,000 bytes). The systemd cap on the
website unit is 800 MiB (839 MB), so comparing with 800 decimal MB is slightly conservative.
"""
from __future__ import annotations

import math
import statistics

MEMORY_LIMIT_MB = 800.0
PASS_LIMIT_S = 5.0
VERDICT_SIZE = 25000

# Production readings, 30 December 2026 (website unit aidjobs-backend, role web, 2 vCPU
# Xeon Platinum 8259CL, 2 GB). Times are the "[catalogue_rebuild] pass done" log values.
PRODUCTION = {
    "read_on": "2026-12-30",
    "open_jobs": 2383,
    # systemd MemoryCurrent / MemoryPeak at 15:09 UTC, 14 hours after a warm restart.
    "memory_current_mb": 121.7,
    "memory_peak_mb": 122.9,
    "host_total_mb": 1998.0,       # 1905 MiB
    "host_available_mb": 1240.0,   # 1183 MiB
    "crawler_peak_mb": 90.9,
    # Changed change-only passes since the R-3 promote (01:01 to 15:14 UTC): 15 passes,
    # 1 to 6 jobs each (median 3).
    "change_passes_s": [0.7, 0.8, 0.6, 0.9, 0.8, 0.7, 0.7, 0.7, 0.7, 0.7, 0.8, 0.8, 0.7,
                        0.9, 0.5],
    "change_batch": 3,
    "unchanged_pass_s": 0.2,
    # Warm startup passes at 01:01, 01:17 and 15:21 UTC.
    "warm_passes_s": [1.1, 1.1, 1.2],
    # Cold startup passes (no saved facts) on 26 and 28 December, with their job counts.
    "cold_passes": [[85.9, 2452], [87.2, 2451], [85.1, 2367]],
    # Best of three reads of the digest query on production's database (98.9% NULL digests).
    "digest_query_s": 0.0598,
    "facts_digest_query_s": 0.0498,
}


def production_times(prod=PRODUCTION) -> dict:
    cold = statistics.median(s / n for s, n in prod["cold_passes"]) * prod["open_jobs"]
    return {
        "change": statistics.median(prod["change_passes_s"]),
        "change_max": max(prod["change_passes_s"]),
        "unchanged": prod["unchanged_pass_s"],
        "warm": statistics.median(prod["warm_passes_s"]),
        "cold": cold,
        "digest": prod["digest_query_s"],
    }


def percentile(values, p: float) -> float:
    """Nearest-rank percentile."""
    v = sorted(values)
    if not v:
        return float("nan")
    return v[max(0, min(len(v) - 1, math.ceil(p / 100 * len(v)) - 1))]


def summary(values) -> dict:
    v = list(values)
    return {"n": len(v), "best": min(v), "median": statistics.median(v),
            "p95": percentile(v, 95), "max": max(v)}


def time_factor(prod: float, local: float) -> float:
    """Production seconds per local second."""
    if local <= 0:
        raise ValueError("local time must be positive")
    return prod / local


def change_factor(prod, local_change, local_unchanged, local_warm) -> float:
    """The factor the verdict applies to a local change-only pass: the largest of three
    ratios, each comparing production's slowest observed pass with the fastest local one."""
    return max(time_factor(max(prod["change_passes_s"]), min(local_change)),
               time_factor(prod["unchanged_pass_s"], min(local_unchanged)),
               time_factor(max(prod["warm_passes_s"]), min(local_warm)))


def project_memory(prod_peak: float, local_base: float, local_at_prod: float,
                   local_at_n: float) -> dict:
    """Projected production memory at n jobs, the larger of two readings.

    additive: production's measured peak plus the growth measured locally. The whole of
      production's process (interpreter, libraries, 14 hours of traffic) is the baseline.
    scaled: the locally measured catalogue cost is multiplied by prod_peak / local_at_prod
      (at least 1), which charges every unexplained megabyte in production to the catalogue.
    """
    additive = prod_peak + (local_at_n - local_at_prod)
    factor = max(1.0, prod_peak / local_at_prod)
    scaled = prod_peak + factor * (local_at_n - local_at_prod)
    return {"additive": additive, "scaled": scaled, "factor": factor,
            "projected": max(additive, scaled),
            "local_catalogue_at_prod": local_at_prod - local_base}


def verdict(memory_mb: float, pass_s: float) -> dict:
    mem_ok = memory_mb < MEMORY_LIMIT_MB
    pass_ok = pass_s < PASS_LIMIT_S
    return {"passed": mem_ok and pass_ok, "memory_ok": mem_ok, "pass_ok": pass_ok,
            "memory_mb": memory_mb, "pass_s": pass_s,
            "memory_limit_mb": MEMORY_LIMIT_MB, "pass_limit_s": PASS_LIMIT_S}
