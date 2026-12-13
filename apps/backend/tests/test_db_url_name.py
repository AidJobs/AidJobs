"""The application's connection string is AIDJOBS_DB_URL; the old SUPABASE_DB_URL is not read."""

from app.db_config import DBConfig

# conftest.py forbids real name lookups, so the test URL uses an unroutable address.
URL = "postgresql://user:secret@10.255.255.1:5432/db"


def test_new_name_is_read(monkeypatch):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.setenv("AIDJOBS_DB_URL", URL)
    assert DBConfig().db_url == URL


def test_old_name_is_not_read(monkeypatch):
    monkeypatch.delenv("AIDJOBS_DB_URL", raising=False)
    monkeypatch.setenv("SUPABASE_DB_URL", URL)
    assert DBConfig().db_url is None
