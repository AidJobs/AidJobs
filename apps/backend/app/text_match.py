"""Free-text match — word-boundary + light spelling fold (lockstep with FE textMatch.ts)."""

from __future__ import annotations

import re

_SPELLING_CANON = {
    "programme": "program",
    "programmes": "program",
    "organization": "organisation",
    "organizations": "organisation",
    "organize": "organise",
}

_WORD_RE = re.compile(r"[0-9A-Za-z\u00C0-\u024F]+(?:['\u2019][0-9A-Za-z\u00C0-\u024F]+)*")


def fold_token(raw: str) -> str:
    t = (raw or "").strip().lower().replace("\u2019", "'")
    if not t:
        return t
    if t in _SPELLING_CANON:
        return _SPELLING_CANON[t]
    if t in ("organization", "organizations"):
        return "organisation"
    return t


def light_stem(token: str) -> str:
    t = fold_token(token)
    if len(t) >= 6 and t.endswith("ing"):
        return t[:-3]
    if len(t) >= 5 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def _token_variants(token: str) -> set[str]:
    folded = fold_token(token)
    stemmed = light_stem(folded)
    out = {folded, stemmed}
    if not folded.endswith("s") and len(folded) >= 4:
        out.add(f"{folded}s")
    return out


def _ignorable_query_token(raw: str) -> bool:
    return re.search(r"[0-9A-Za-z\u00C0-\u024F]", raw) is None


def haystack_tokens(haystack: str) -> frozenset[str]:
    """Folded and stemmed words of a haystack. Compute once per job at index build."""
    hay = (haystack or "").lower().replace("\u2019", "'")
    out: set[str] = set()
    for m in _WORD_RE.finditer(hay):
        f = fold_token(m.group(0))
        out.add(f)
        out.add(light_stem(f))
    return frozenset(out)


class CompiledTextQuery:
    """A query parsed once: per word, its spelling variants and (for hyphenated words) a regex."""

    __slots__ = ("terms",)

    def __init__(self, terms: list[tuple[frozenset[str], "re.Pattern[str] | None"]]) -> None:
        self.terms = terms


def compile_text_query(query: str) -> CompiledTextQuery:
    """Parse ``query`` once. An empty or all-punctuation query compiles to zero terms (matches all)."""
    q = (query or "").strip().lower()
    terms: list[tuple[frozenset[str], "re.Pattern[str] | None"]] = []
    for raw in q.split():
        if not raw or _ignorable_query_token(raw):
            continue
        # A variant matches when it, or its stem, is among the haystack's words.
        variants = frozenset(_token_variants(raw))
        wanted = frozenset(variants | {light_stem(v) for v in variants})
        hyphen = None
        if "-" in raw:
            hyphen = re.compile(
                rf"(?<![0-9a-z\u00c0-\u024f]){re.escape(raw)}(?![0-9a-z\u00c0-\u024f])", re.I
            )
        terms.append((wanted, hyphen))
    return CompiledTextQuery(terms)


def match_compiled(
    compiled: CompiledTextQuery,
    haystack: str,
    tokens: "frozenset[str] | None" = None,
) -> bool:
    """Same answer as ``matches_text_query``; pass ``tokens`` to skip re-reading the haystack."""
    if not compiled.terms:
        return True
    if tokens is None:
        tokens = haystack_tokens(haystack)
    hay = None
    for wanted, hyphen in compiled.terms:
        if not tokens.isdisjoint(wanted):
            continue
        if hyphen is not None:
            if hay is None:
                hay = (haystack or "").lower().replace("\u2019", "'")
            if hyphen.search(hay):
                continue
        return False
    return True


def matches_text_query(haystack: str, query: str) -> bool:
    q = (query or "").strip().lower()
    if not q:
        return True
    return match_compiled(compile_text_query(q), haystack)
