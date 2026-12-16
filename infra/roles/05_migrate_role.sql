-- aidjobs_migrate: dedicated login for T1-05 migration runner (W-70).
-- NOT applied by this PR. Ask the owner before creating on production (SSH + master).
-- Password: set with apps/backend/scripts/db_role_password.py; store only as
-- AIDJOBS_MIGRATE_DB_URL on the Lightsail host (never in the app runtime path).
--
-- IMPORTANT: ALTER TABLE on existing objects requires table ownership (or superuser).
-- Until public tables are owned by aidjobs_migrate (a later, approved step), the first
-- production applies of held DDL (W-69, Gate 8) should use a master/postgres URL as
-- AIDJOBS_MIGRATE_DB_URL for migrate.py only — still a separate owner approval, never
-- the app's aidjobs_app URL. This role is ready for CREATE and for objects it owns.
--
-- Run as the database master (postgres), once, after a backup.

BEGIN;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aidjobs_migrate') THEN
    CREATE ROLE aidjobs_migrate WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
      NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 2;
  END IF;
END
$$;

ALTER ROLE aidjobs_migrate WITH LOGIN NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS CONNECTION LIMIT 2;
ALTER ROLE aidjobs_migrate SET statement_timeout = '120s';
ALTER ROLE aidjobs_migrate SET idle_in_transaction_session_timeout = '5min';

GRANT USAGE, CREATE ON SCHEMA public TO aidjobs_migrate;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO aidjobs_migrate;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO aidjobs_migrate;
-- Future tables created by this role stay owned by it; app grants remain in each migration
-- or in infra/roles/02_grants.sql for tables the app uses.

COMMIT;
