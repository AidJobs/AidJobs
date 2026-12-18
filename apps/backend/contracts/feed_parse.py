"""Parse RSS/Atom bodies without letting feedparser open a network URL (T8-09)."""
from __future__ import annotations

from typing import Any

import feedparser


def parse_feed_body(body: str | bytes | bytearray) -> Any:
    """Parse a feed body that was already fetched through outbound.

    feedparser may treat a URL-shaped *string* as a remote fetch and open its own
    HTTP(S) request, bypassing ``contracts/outbound``. Always pass bytes so a
    URL-shaped body cannot trigger that path.
    """
    if isinstance(body, (bytes, bytearray)):
        data = bytes(body)
    else:
        data = body.encode("utf-8", errors="replace")
    return feedparser.parse(data)
