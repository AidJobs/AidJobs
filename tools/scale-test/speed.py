"""A fixed piece of work that shows how fast the machine is at a given moment.

Other programs and power saving can halve a laptop's speed during a long run. The harness
times this probe next to every pass. One reading is noisy, so run.py uses the median of each
measuring process and corrects only clear differences. The probe mixes
what a catalogue pass does: regular expressions over text, JSON encoding, hashing, copying.
"""
from __future__ import annotations

import copy
import gc
import hashlib
import json
import re
import time

_WORDS = ("programme", "health", "water", "grant", "partner", "budget", "field", "report",
          "training", "climate", "shelter", "audit", "survey", "supply", "policy", "school")
_TEXT = " ".join(_WORDS[(i * 7 + i // 5) % 16] + str(i % 97) for i in range(700))
_PATTERNS = [re.compile(rf"\b(?:{_WORDS[i]}|{_WORDS[i + 1]})\w*\s+(?:zz{i}|qq{i})\b", re.I)
             for i in range(15)]
_ROWS = [{"id": f"{i:08d}-aaaa-bbbb", "title": f"Officer {i}", "n": i * 1.5, "ok": i % 2 == 0,
          "facts": {"sectors": list(_WORDS[:3]), "roles": [{"k": w, "v": i} for w in _WORDS[:4]],
                    "level": None, "text": _TEXT[:120]}} for i in range(150)]


def _work():
    for _ in range(6):
        for p in _PATTERNS:
            p.search(_TEXT)
    for row in _ROWS:
        raw = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
        hashlib.sha256(raw).hexdigest()
    copy.deepcopy(_ROWS[:60])


def probe(rounds=5) -> float:
    """Seconds for one round of the fixed work, best of `rounds`."""
    best = float("inf")
    was = gc.isenabled()
    gc.disable()
    try:
        for _ in range(rounds):
            t = time.perf_counter()
            _work()
            best = min(best, time.perf_counter() - t)
    finally:
        if was:
            gc.enable()
    return best
