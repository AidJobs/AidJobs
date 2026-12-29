"""Dispatch to the two existing identity algorithms. Do not version the key."""
import hashlib

from core.extraction_heuristics import get_canonical_hash, normalize_url

# Always on (X-8). New keys default to algorithm B; both algorithms stay for matching.
# Changing this constant now affects identity only; link extraction always uses heuristics.
EXTRACTION_GLOBAL_HEURISTICS = True


def algorithm_a(title: str, apply_url: str) -> str:
    """MD5 of lowercase title|apply_url, using the apply URL as given."""
    canonical_text = f"{title}|{apply_url}".lower()
    return hashlib.md5(canonical_text.encode()).hexdigest()


def algorithm_b(title: str, apply_url: str, reference: str | None = None) -> str:
    """Today's heuristics branch: normalise the URL, then get_canonical_hash."""
    normalized_url = normalize_url(apply_url)
    return get_canonical_hash(title, normalized_url, reference)


def write_key(
    title: str,
    apply_url: str,
    reference: str | None = None,
    *,
    heuristics: bool | None = None,
) -> str:
    """Store the key today's write branch already stores."""
    if heuristics is None:
        heuristics = EXTRACTION_GLOBAL_HEURISTICS
    if heuristics:
        return algorithm_b(title, apply_url, reference)
    return algorithm_a(title, apply_url)


def both_keys(
    title: str,
    apply_url: str,
    reference: str | None = None,
) -> tuple[str, str]:
    return (
        algorithm_a(title, apply_url),
        algorithm_b(title, apply_url, reference),
    )
