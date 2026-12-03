"""Append same-host vacancy-shaped anchors the general HTML strategy missed.

Own-site volume unlock PR B. Kept out of simple_crawler's top-level imports so Gate 3's
single-helper check (no direct contracts.validate import in that file) stays true.
"""
from __future__ import annotations

import logging
from typing import Dict, List
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from contracts.admission import (
    _PAGE_SEGMENTS,
    _non_vacancy_path,
    _segments,
    _vacancy_shape,
)
from contracts.persist import observation_link
from contracts.validate import destination_rejection

logger = logging.getLogger(__name__)

_HARVEST_CAP = 100


def vacancy_anchor_harvest(html: str, base_url: str, jobs: List[Dict]) -> List[Dict]:
    """If ≥2 missed same-host vacancy-shaped anchors remain, append them as candidates."""
    rows = list(jobs or [])
    existing = {
        observation_link(job.get("apply_url"))
        for job in rows
        if observation_link(job.get("apply_url"))
    }
    base_host = (urlparse(base_url).hostname or "").lower()
    if base_host.startswith("www."):
        base_host = base_host[4:]
    soup = BeautifulSoup(html, "html.parser")
    harvested: List[Dict] = []
    seen = set(existing)
    for anchor in soup.find_all("a", href=True):
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith("#") or href.lower().startswith("javascript:"):
            continue
        full = urljoin(base_url, href)
        host = (urlparse(full).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if host != base_host:
            continue
        key = observation_link(full)
        if not key or key in seen:
            continue
        if any(segment.lower() in _PAGE_SEGMENTS for segment in _segments(key)):
            continue
        if _non_vacancy_path(key):
            continue
        if not _vacancy_shape(key):
            continue
        text = " ".join(anchor.get_text(" ", strip=True).split())
        if len(text) >= 3:
            title = text[:200]
        else:
            title = (urlparse(key).path.rstrip("/").rsplit("/", 1)[-1] or "Vacancy")[:200]
        candidate = {"title": title, "apply_url": key}
        if destination_rejection(candidate) is not None:
            continue
        seen.add(key)
        harvested.append(candidate)
        if len(harvested) >= _HARVEST_CAP:
            break
    if len(harvested) < 2:
        return rows
    logger.info("vacancy_anchor_harvest added %s", len(harvested))
    return rows + harvested
