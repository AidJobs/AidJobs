"""Unit tests for DC-100 helpers (no network)."""
from __future__ import annotations

from us_state_dc100 import FLOOR_DEFAULT, STATE, TARGET_DEFAULT, bamboo_feed, jazz_feed, request_plan


def test_dc_constants():
    assert STATE == "DC"
    assert FLOOR_DEFAULT == 100
    assert TARGET_DEFAULT > FLOOR_DEFAULT


def test_bamboo_and_jazz_feeds():
    assert bamboo_feed("https://acme.bamboohr.com/careers") == (
        "https://acme.bamboohr.com/careers/list"
    )
    assert bamboo_feed("https://www.example.com/careers") == ""
    assert jazz_feed("https://acme.applytojob.com/apply").endswith(".xml")


def test_request_plan_prefers_greenhouse_feed():
    kind, url, system = request_plan(
        "https://job-boards.greenhouse.io/acme", "Greenhouse",
    )
    assert system == "Greenhouse"
    assert kind.startswith("feed")
    assert "boards-api.greenhouse.io" in url
