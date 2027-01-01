"""Roster-like title detection for the 3,000 count and the Recommended search order.

A match is excluded from the launch count. Without a deadline it is also listed
below other undated jobs in Recommended. It does not close or hide the job.
On-call and substitute roles are left alone.
"""
from __future__ import annotations

import re

# Python uses \\b; SQL uses PostgreSQL \\y. Keep the rest of each fragment identical.
_ROSTER_FRAGMENTS = (
    r"talent\s+(pool|community|network)",
    r"general\s+application",
    r"future\s+opportunit",
    r"general\s+expression\s+of\s+interest",
    r"speculative\s+expression\s+of\s+interest",
    r"general\s+eoi\b",
    r"speculative\s+eoi\b",
    r"\broster\b",
    r"standing\s+register",
    r"candidate\s+pool",
    r"consultant\s+pool",
    r"general\s+interest",
    r"spontaneous\s+applications?",
    r"application\s+g[eé]n[eé]rale",
    r"bolsa\s+de\s+talento",
    r"initiativbewerbung(en)?",
    r"pitch\s+a\s+role",
    r"general\s+opportunit",
    r"interested\s+in\s+working\s+at",
    r"global\s+language\s+register",
)

ROSTER_TITLE_RE = re.compile("(" + "|".join(_ROSTER_FRAGMENTS) + ")", re.IGNORECASE)


def is_roster_title(title: str | None) -> bool:
    """True when the title looks like a talent-pool / general-application posting."""
    if not title or not str(title).strip():
        return False
    return ROSTER_TITLE_RE.search(str(title)) is not None


def roster_title_sql(column: str = "title") -> str:
    """SQL boolean predicate mirroring is_roster_title (for count queries)."""
    body = "|".join(frag.replace(r"\b", r"\y") for frag in _ROSTER_FRAGMENTS)
    return f"({column} ~* '({body})')"
