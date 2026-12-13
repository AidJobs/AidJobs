"""The application's connection string is AIDJOBS_DB_URL (13 December 2026: the database moved from
Supabase to AWS, so the old name SUPABASE_DB_URL no longer describes it).

The old name is still honoured, with a warning, until the host's .env is renamed. Remove these
tests together with apply_legacy_db_url_name() after that.
"""
import logging

from app import db_config as db_config_module
from app.db_config import DBConfig

NEW = "postgresql://aidjobs_app:pw-new@10.255.255.1:5432/aidjobs"
OLD = "postgresql://aidjobs_app:pw-old@10.255.255.1:5432/aidjobs"


def _clear(monkeypatch):
    monkeypatch.delenv("AIDJOBS_DB_URL", raising=False)
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)


def test_new_name_is_read(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("AIDJOBS_DB_URL", NEW)
    cfg = DBConfig()
    assert cfg.db_url == NEW
    assert cfg.is_db_enabled
    assert cfg.get_connection_params()["user"] == "aidjobs_app"


def test_legacy_name_still_works_and_warns_without_the_value(monkeypatch, caplog):
    _clear(monkeypatch)
    monkeypatch.setenv("SUPABASE_DB_URL", OLD)
    with caplog.at_level(logging.WARNING, logger="app.db_config"):
        cfg = DBConfig()
    assert cfg.db_url == OLD
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "SUPABASE_DB_URL is the old name" in messages
    assert "pw-old" not in messages and "10.255.255.1" not in messages


def test_new_name_wins_over_the_legacy_one(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("AIDJOBS_DB_URL", NEW)
    monkeypatch.setenv("SUPABASE_DB_URL", OLD)
    assert db_config_module.apply_legacy_db_url_name() is False
    assert DBConfig().db_url == NEW


def test_empty_new_name_counts_as_unset(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("AIDJOBS_DB_URL", "")
    monkeypatch.setenv("SUPABASE_DB_URL", OLD)
    assert db_config_module.apply_legacy_db_url_name() is True
    assert DBConfig().db_url == OLD


def test_neither_name_set_means_no_database(monkeypatch):
    _clear(monkeypatch)
    cfg = DBConfig()
    assert cfg.db_url is None
    assert not cfg.is_db_enabled
    assert cfg.get_connection_params() is None
