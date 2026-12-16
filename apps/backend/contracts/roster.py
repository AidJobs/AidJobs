"""Roster-like title detection for the 3,000 count (D-7 / T2-02).

A match is excluded from the launch count only. It does not close or hide the job.
"""
from __future__ import annotations

import re

# Approximate title patterns measured in the D-7 read-only survey (technical-debt plan).
ROSTER_TITLE_RE = re.compile(
    r"(talent\s+(pool|community|network)|general\s+application|future\s+opportunit|"
    r"expression\s+of\s+interest|\bEOI\b|\broster\b|standing\s+register|"
    r"candidate\s+pool)",
    re.IGNORECASE,
)


def is_roster_title(title: str | None) -> bool:
    """True when the title looks like a talent-pool / general-application posting."""
    if not title or not str(title).strip():
        return False
    return ROSTER_TITLE_RE.search(str(title)) is not None


def roster_title_sql(column: str = "title") -> str:
    """SQL boolean predicate mirroring is_roster_title (for count queries)."""
    # Keep in sync with ROSTER_TITLE_RE; tests pin both.
    return (
        f"({column} ~* '(talent (pool|community|network)|general application|"
        f"future opportunit|expression of interest|\\yEOI\\y|\\yroster\\y|"
        f"standing register|candidate pool)')"
    )
