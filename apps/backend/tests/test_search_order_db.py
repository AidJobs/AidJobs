"""PostgreSQL check that contracts.roster SQL matches the Python roster titles."""
from __future__ import annotations

import os

import psycopg2
import pytest

from contracts.roster import is_roster_title, roster_title_sql

ADMIN_URL = os.environ.get("TEST_ADMIN_DATABASE_URL") or os.environ.get("TEST_DATABASE_URL")

TITLES = (
    "Global Roster: Child Protection",
    "Talent Pool – Communications",
    "General Application",
    "Programme Officer",
    "Call for Expression of Interest (EOI)",
    "General Expression of Interest",
    "General Interest",
    "Spontaneous application",
    "Application Générale",
    "Bolsa de Talento CIMMYT - Postulación General",
    "Initiativbewerbungen",
    "International Consultant Pool",
    "Pitch a Role / General Opportunities",
    "Interested in working at Example?",
    "Global Language Register",
    "On-call Nurse",
    "Substitute Teacher",
)


@pytest.mark.skipif(not ADMIN_URL, reason="TEST_ADMIN_DATABASE_URL is not set")
def test_roster_sql_matches_python_on_postgres():
    conn = psycopg2.connect(ADMIN_URL, connect_timeout=5)
    try:
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute("SHOW transaction_read_only")
            assert cur.fetchone()[0] == "on"
            predicate = roster_title_sql("t.title")
            for title in TITLES:
                cur.execute(
                    f"SELECT {predicate} FROM (SELECT %s::text AS title) AS t",
                    (title,),
                )
                sql_hit = bool(cur.fetchone()[0])
                assert sql_hit is is_roster_title(title), title
    finally:
        conn.close()
