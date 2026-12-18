"""T8-09: feedparser must parse bodies as bytes so a URL-shaped string cannot network."""
from __future__ import annotations

import feedparser

from contracts.feed_parse import parse_feed_body

URL_SHAPED = "https://127.0.0.1:9/bypass-outbound"


def test_parse_feed_body_encodes_str_before_feedparser(monkeypatch):
    seen: list[object] = []

    def capture(data):
        seen.append(data)
        return feedparser.FeedParserDict(entries=[], status=None, href=None)

    monkeypatch.setattr(feedparser, "parse", capture)
    parse_feed_body(URL_SHAPED)
    assert len(seen) == 1
    assert isinstance(seen[0], bytes)
    assert seen[0] == URL_SHAPED.encode("utf-8")


def test_parse_feed_body_passes_bytes_unchanged(monkeypatch):
    payload = b"<rss><channel></channel></rss>"
    seen: list[object] = []

    def capture(data):
        seen.append(data)
        return feedparser.FeedParserDict(entries=[])

    monkeypatch.setattr(feedparser, "parse", capture)
    parse_feed_body(payload)
    assert seen == [payload]


def test_url_shaped_body_does_not_network():
    """A body that is only a URL must not set feedparser network fields (no second hop)."""
    feed = parse_feed_body(URL_SHAPED)
    assert getattr(feed, "status", None) is None
    assert getattr(feed, "href", None) in (None, "")
    assert list(getattr(feed, "entries", None) or []) == []


def test_rss_feed_jobs_uses_bytes_path(monkeypatch):
    from crawler_v2.readers import _rss_feed_jobs

    seen: list[object] = []

    def capture(data):
        seen.append(data)
        return feedparser.FeedParserDict(entries=[])

    monkeypatch.setattr(feedparser, "parse", capture)
    assert _rss_feed_jobs(URL_SHAPED, "https://example.org/careers") == []
    assert len(seen) == 1
    assert isinstance(seen[0], bytes)
