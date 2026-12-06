"""Tests for P0b name/slug matching helpers."""
from __future__ import annotations

from us_state_p0b_ceiling import compact, core_key, match_org, reader_class, slug_variants


def test_compact_and_slug():
    assert compact("GiveDirectly, Inc.") == "GIVEDIRECTLYINC"
    assert core_key("GIVEDIRECTLYINC") == "GIVEDIRECTLY"
    assert "GIVEDIRECTLY" in slug_variants("givedirectly")
    assert "WATERORG" in slug_variants("waterorg")
    assert slug_variants("12345") == set()


def test_reader_class():
    assert reader_class("Greenhouse") == "ready_now"
    assert reader_class("BambooHR") == "bamboohr"
    assert reader_class("JazzHR") == "jazzhr"
    assert reader_class("Workday") == "workday"


def test_match_exact_and_slug():
    give = {
        "ein": "1", "name": "GIVEDIRECTLY INC", "state": "NY", "amount": 10,
        "compact": "GIVEDIRECTLYINC",
    }
    hrw = {
        "ein": "2", "name": "HUMAN RIGHTS WATCH INC", "state": "NY", "amount": 20,
        "compact": "HUMANRIGHTSWATCHINC",
    }
    by_compact = {
        "GIVEDIRECTLYINC": [give],
        "HUMANRIGHTSWATCHINC": [hrw],
    }
    by_core = {
        "GIVEDIRECTLY": [give],
        "HUMANRIGHTSWATCH": [hrw],
    }
    org, kind = match_org(by_compact, name="GiveDirectly Inc", by_core=by_core)
    assert org and org["ein"] == "1" and kind == "exact_name"
    org, kind = match_org(by_compact, name="GiveDirectly", by_core=by_core)
    assert org and org["ein"] == "1" and kind == "core_name"
    org, kind = match_org(by_compact, slug="humanrightswatch", by_core=by_core)
    assert org and org["ein"] == "2"
    org, kind = match_org(by_compact, slug="zzzznotreal", by_core=by_core)
    assert org is None and kind == "unmatched"


def test_ambiguous_core_rejected():
    a = {"ein": "1", "name": "HELP INC", "state": "CA", "amount": 1, "compact": "HELPINC"}
    b = {"ein": "2", "name": "HELP FOUNDATION", "state": "NY", "amount": 2, "compact": "HELPFOUNDATION"}
    by_compact = {"HELPINC": [a], "HELPFOUNDATION": [b]}
    by_core = {"HELP": [a, b]}
    org, kind = match_org(by_compact, name="Help", by_core=by_core)
    assert org is None and kind == "unmatched"
