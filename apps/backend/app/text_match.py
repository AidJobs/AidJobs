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


def matches_text_query(haystack: str, query: str) -> bool:
    q = (query or "").strip().lower()
    if not q:
        return True
    hay = (haystack or "").lower().replace("\u2019", "'")
    hay_folded: set[str] = set()
    for m in _WORD_RE.finditer(hay):
        w = m.group(0)
        f = fold_token(w)
        hay_folded.add(f)
        hay_folded.add(light_stem(f))
    for raw in q.split():
        if not raw or _ignorable_query_token(raw):
            continue
        variants = _token_variants(raw)
        ok = any(v in hay_folded or light_stem(v) in hay_folded for v in variants)
        if not ok and "-" in raw:
            escaped = re.escape(raw)
            if re.search(rf"(?<![0-9a-z\u00c0-\u024f]){escaped}(?![0-9a-z\u00c0-\u024f])", hay, re.I):
                ok = True
        if not ok:
            return False
    return True
