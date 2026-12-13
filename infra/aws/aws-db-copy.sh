#!/usr/bin/env bash
# AidJobs: copy the Supabase database to the Lightsail managed PostgreSQL database.
# HISTORICAL: used on 13 December 2026. It writes the old variable name SUPABASE_DB_URL to its
# output file; the application now reads AIDJOBS_DB_URL (rename the line when reusing).
# Plan: docs/architecture/supabase-to-aws-migration-plan.md (steps 3 and 5).
# Runs ON THE LIGHTSAIL SERVER (the database is private and reachable only from there).
#
#   bash infra/aws/aws-db-copy.sh <database endpoint> aidjobs_rehearsal [--personal-tables]
#   bash infra/aws/aws-db-copy.sh <database endpoint> aidjobs           [--personal-tables]
#
# aidjobs_rehearsal is dropped and rebuilt on every run. aidjobs (the real one) is refused
# if it already exists, unless RESET_FINAL=yes is set (the cutover rerun, backend stopped).
# --personal-tables creates users, payments and find_earn_submissions empty from
# infra/supabase.sql (only after the Supabase counts were checked and are zero).
#
# Secrets: asked for on a hidden prompt (the Lightsail master password and the Supabase
# read-only URL); never printed, never put on a command line. The two new logins' passwords are
# generated here and written, mode 600, to ~/.aidjobs-aws-<database>.env. Nothing but table
# names, counts and OK/FAIL lines is printed. The temporary dump is deleted on exit.
set -euo pipefail
umask 077

ENDPOINT="${1:?usage: aws-db-copy.sh <database endpoint> <aidjobs_rehearsal|aidjobs> [--personal-tables]}"
TARGET="${2:?target database name}"
PERSONAL="${3:-}"
case "$TARGET" in aidjobs | aidjobs_rehearsal) ;; *) echo "target must be aidjobs or aidjobs_rehearsal"; exit 2 ;; esac

REPO=/home/ubuntu/AidJobs
PGBIN=/usr/lib/postgresql/17/bin
LOG="$HOME/aws-db-copy-$TARGET.log"
WORK="$(mktemp -d "$HOME/aws-db-copy.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
exec > >(tee -a "$LOG") 2>&1
echo "=== aws-db-copy $(date -u +%FT%TZ) target=$TARGET ==="

step() { echo; echo "--- $*"; }

step "1. PostgreSQL 17 client tools"
if [ ! -x "$PGBIN/pg_dump" ]; then
  sudo apt-get install -y -qq curl ca-certificates >/dev/null
  sudo install -d /usr/share/postgresql-common/pgdg
  sudo curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc
  . /etc/os-release
  echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" | sudo tee /etc/apt/sources.list.d/pgdg.list >/dev/null
  sudo apt-get update -qq
  sudo apt-get install -y -qq postgresql-client-17 >/dev/null
fi
"$PGBIN/pg_dump" --version

step "2. Passwords"
# Entered once on hidden prompts and kept, mode 600, in this file so a rerun (after a fix to this
# script) needs no typing. Delete it when the move is finished: shred -u ~/.aws-db-copy-secrets
SECRETS="$HOME/.aws-db-copy-secrets"
if [ -f "$SECRETS" ] && [ "${FRESH_SECRETS:-}" != yes ]; then
  . "$SECRETS"
  echo "(using the passwords saved in $SECRETS; delete it when the move is finished)"
else
MASTER_PW=""
while [ -z "$MASTER_PW" ]; do
  read -rsp "Lightsail database master password (user dbmasteruser): " MASTER_PW; echo
  MASTER_PW="$(printf %s "$MASTER_PW" | tr -d '\r\n')"
done
echo "(password received, ${#MASTER_PW} characters). Now copy the read-only URL, then paste it at the next prompt."
SRC_URL=""
for attempt in 1 2 3; do
  read -rsp "Supabase read-only URL (paste, hidden): " SRC_URL; echo
  SRC_URL="$(printf %s "$SRC_URL" | tr -d '[:space:]')"
  case "$SRC_URL" in
    postgres://aidjobs_readonly[.:@]* | postgresql://aidjobs_readonly[.:@]*) break ;;
    *) echo "That is not the aidjobs_readonly URL (received ${#SRC_URL} characters). Try again ($attempt of 3)."; SRC_URL="" ;;
  esac
done
[ -n "$SRC_URL" ] || { echo "FAIL: no read-only URL"; exit 2; }
fi

mpsql() { # mpsql <dbname> <psql args...> : the master login on the new database
  local db="$1"; shift
  PGPASSWORD="$MASTER_PW" "$PGBIN/psql" -X -q -v ON_ERROR_STOP=1 \
    "host=$ENDPOINT port=5432 user=dbmasteruser dbname=$db sslmode=require" "$@"
}
# The Supabase URL is split into host, port, user, password and database (its query part is ignored,
# as scripts/with-readonly-db.ps1 does), so psql and pg_dump never have to parse it.
if [ -n "${SRC_URL:-}" ]; then
eval "$(SRC_URL="$SRC_URL" python3 - <<'PY'
import os, shlex
from urllib.parse import urlsplit, unquote
u = urlsplit(os.environ["SRC_URL"])
pairs = (("SRC_HOST", u.hostname or ""), ("SRC_PORT", str(u.port or 5432)),
         ("SRC_USER", unquote(u.username or "")), ("SRC_PW", unquote(u.password or "")),
         ("SRC_DB", (u.path or "").lstrip("/") or "postgres"))
for k, v in pairs:
    print("%s=%s" % (k, shlex.quote(v)))
PY
)"
{
  printf 'MASTER_PW=%q\n' "$MASTER_PW"
  printf 'SRC_HOST=%q\nSRC_PORT=%q\nSRC_USER=%q\nSRC_PW=%q\nSRC_DB=%q\n' "$SRC_HOST" "$SRC_PORT" "$SRC_USER" "$SRC_PW" "$SRC_DB"
} > "$SECRETS"
chmod 600 "$SECRETS"
unset SRC_URL
fi
echo "read-only URL understood: user length ${#SRC_USER}, host length ${#SRC_HOST}, port $SRC_PORT, database $SRC_DB"
src() { # src <psql|pg_dump> <args...> : run a PostgreSQL client against Supabase
  local tool="$1"; shift
  PGHOST="$SRC_HOST" PGPORT="$SRC_PORT" PGUSER="$SRC_USER" PGPASSWORD="$SRC_PW" PGDATABASE="$SRC_DB" PGSSLMODE=require \
    "$PGBIN/$tool" "$@"
}
spsql() { src psql -X -q -v ON_ERROR_STOP=1 "$@"; }

step "3. Connection checks"
mpsql postgres -tAc "select 'new database: ' || version()" | cut -c1-90
spsql -tAc "select 'supabase: ' || current_user || ' on PostgreSQL ' || current_setting('server_version')"

step "4. Roles (cluster-wide)"
mpsql postgres -c "DO \$\$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN; END IF;
END \$\$;"
NO_BYPASS=0
if mpsql postgres -f "$REPO/infra/roles/01_create_roles.sql" >/dev/null 2>"$WORK/roles.err"; then
  echo "roles created with BYPASSRLS (the master user may grant it)"
else
  # Only a refusal of BYPASSRLS itself may take the fallback; any other error stops the copy.
  if ! grep -qiE 'bypassrls|must be superuser|permission denied' "$WORK/roles.err"; then
    echo "FAIL: creating the roles failed for another reason: $(head -c 300 "$WORK/roles.err" | tr '\n' ' ')"; exit 2
  fi
  echo "NOTE: BYPASSRLS refused ($(head -c 200 "$WORK/roles.err" | tr '\n' ' ')); creating the roles without it and disabling Row-Level Security on the new private database instead."
  sed 's/ BYPASSRLS//g' "$REPO/infra/roles/01_create_roles.sql" > "$WORK/01_nobypass.sql"
  mpsql postgres -f "$WORK/01_nobypass.sql" >/dev/null
  NO_BYPASS=1
fi

step "5. Database $TARGET"
EXISTS="$(mpsql postgres -tAc "select 1 from pg_database where datname='$TARGET'")"
if [ -n "$EXISTS" ]; then
  if [ "$TARGET" = aidjobs_rehearsal ] || [ "${RESET_FINAL:-}" = yes ]; then
    mpsql postgres -c "DROP DATABASE $TARGET WITH (FORCE)"
  else
    echo "FAIL: $TARGET already exists (set RESET_FINAL=yes only for the cutover rerun)"; exit 2
  fi
fi
mpsql postgres -c "CREATE DATABASE $TARGET"
mpsql "$TARGET" <<'SQL'
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp" SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA extensions;
GRANT USAGE ON SCHEMA extensions TO PUBLIC;
SQL
mpsql postgres -c "ALTER DATABASE $TARGET SET search_path = \"\$user\", public, extensions"
mpsql "$TARGET" -tAc "select 'extensions: ' || string_agg(extname || ' ' || extversion, ', ') from pg_extension where extname in ('uuid-ossp','pgcrypto','pg_trgm')"

step "6. Dump from Supabase (read-only login, public schema, without the four personal-data tables)"
src pg_dump --format=custom --schema=public --no-owner --no-privileges \
  --exclude-table=public.users --exclude-table=public.payments \
  --exclude-table=public.find_earn_submissions --exclude-table=public.findearn_submissions \
  --file="$WORK/src.dump"
ls -l "$WORK/src.dump" | awk '{print "dump size: " $5 " bytes"}'
if [ -n "${KEEP_DUMP:-}" ]; then
  cp "$WORK/src.dump" "$KEEP_DUMP"
  chmod 600 "$KEEP_DUMP"
  echo "kept a copy of the dump (mode 600): $KEEP_DUMP"
fi

step "7. Restore into $TARGET (one transaction; any error stops it)"
# The dump creates the public schema itself, so the empty one a new database starts with goes first.
mpsql "$TARGET" -c "DROP SCHEMA public"
# Supabase's Row-Level Security policies call its auth.role() (and friends). Plain PostgreSQL has no
# auth schema, so stand-ins with the same behaviour are created; the policies stay inert here (no
# Data API on this database) and the application logins bypass Row-Level Security anyway.
mpsql "$TARGET" <<'SQL'
CREATE SCHEMA IF NOT EXISTS auth;
CREATE OR REPLACE FUNCTION auth.role() RETURNS text LANGUAGE sql STABLE AS $f$
  SELECT coalesce(nullif(current_setting('request.jwt.claim.role', true), ''),
                  (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'role'))::text
$f$;
CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $f$
  SELECT coalesce(nullif(current_setting('request.jwt.claim.sub', true), ''),
                  (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'))::uuid
$f$;
CREATE OR REPLACE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql STABLE AS $f$
  SELECT coalesce(nullif(current_setting('request.jwt.claim', true), ''),
                  nullif(current_setting('request.jwt.claims', true), ''))::jsonb
$f$;
GRANT USAGE ON SCHEMA auth TO PUBLIC;
SQL
PGPASSWORD="$MASTER_PW" "$PGBIN/pg_restore" --no-owner --no-privileges --single-transaction --exit-on-error \
  -d "host=$ENDPOINT port=5432 user=dbmasteruser dbname=$TARGET sslmode=require" "$WORK/src.dump"
echo "restore finished"

if [ "$PERSONAL" = "--personal-tables" ]; then
  step "8. The personal-data tables, created empty from infra/supabase.sql"
  python3 - "$REPO/infra/supabase.sql" > "$WORK/personal.sql" <<'PY'
import re, sys
sql = open(sys.argv[1], encoding="utf-8").read()
out = []
for t in ("users", "find_earn_submissions", "payments"):
    m = re.search(r"CREATE TABLE IF NOT EXISTS %s \(.*?\n\);" % t, sql, re.S)
    if not m:
        sys.exit("table %s not found in infra/supabase.sql" % t)
    out.append(m.group(0))
    out.append("ALTER TABLE %s ENABLE ROW LEVEL SECURITY;" % t)
print("\n".join(out))
PY
  mpsql "$TARGET" -f "$WORK/personal.sql"
  echo "created empty: users, find_earn_submissions, payments (findearn_submissions is not used by any code and is not created)"
fi

step "9. Logins and grants"
if [ "$NO_BYPASS" = 1 ]; then
  mpsql "$TARGET" <<'SQL'
DO $$ DECLARE r record; BEGIN
  FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I DISABLE ROW LEVEL SECURITY', r.tablename);
  END LOOP;
END $$;
SQL
  echo "Row-Level Security disabled on every public table of $TARGET"
fi
mpsql "$TARGET" -f "$REPO/infra/roles/02_grants.sql" >/dev/null
echo "grants applied"

scram() { # scram <password> : a SCRAM-SHA-256 verifier, so the password itself is never sent to the database
  PW="$1" python3 - <<'PY'
import base64, hashlib, hmac, os
pw = os.environ["PW"].encode()
salt = os.urandom(16)
salted = hashlib.pbkdf2_hmac("sha256", pw, salt, 4096)
ck = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
sk = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
b = lambda x: base64.b64encode(x).decode()
print("SCRAM-SHA-256$4096:%s$%s:%s" % (b(salt), b(hashlib.sha256(ck).digest()), b(sk)))
PY
}
APP_PW="$(openssl rand -hex 24)"
RO_PW="$(openssl rand -hex 24)"
# the verifiers go on stdin, not on a command line (the process list is visible to other users)
printf "ALTER ROLE aidjobs_app PASSWORD '%s';\n" "$(scram "$APP_PW")" | mpsql postgres
printf "ALTER ROLE aidjobs_readonly PASSWORD '%s';\n" "$(scram "$RO_PW")" | mpsql postgres
ENVFILE="$HOME/.aidjobs-aws-$TARGET.env"
{
  echo "SUPABASE_DB_URL=postgresql://aidjobs_app:$APP_PW@$ENDPOINT:5432/$TARGET"
  echo "AIDJOBS_READONLY_DB_URL=postgresql://aidjobs_readonly:$RO_PW@$ENDPOINT:5432/$TARGET"
} > "$ENVFILE"
chmod 600 "$ENVFILE"
echo "wrote $ENVFILE (mode 600; not printed)"

step "10. Checks"
TABLES="$(mpsql "$TARGET" -tAc "select string_agg(quote_ident(tablename), ' ' order by tablename) from pg_tables where schemaname='public' and tablename not in ('users','payments','find_earn_submissions','findearn_submissions')")"
COUNTSQL="$(for t in $TABLES; do printf "select '%s' as t, count(*) as n from public.%s union all " "$t" "$t"; done) select 'zz_end', 0 order by 1"
mpsql "$TARGET" -tAF'|' -c "$COUNTSQL" | sort > "$WORK/tgt.counts"
spsql -tAF'|' -c "$COUNTSQL" | sort > "$WORK/src.counts"
BAD=0
while IFS='|' read -r t n; do
  m="$(grep "^$t|" "$WORK/tgt.counts" | cut -d'|' -f2)"
  if [ "$n" = "$m" ]; then echo "OK    $t $n"; else echo "DIFF  $t source=$n new=$m"; BAD=$((BAD+1)); fi
done < "$WORK/src.counts"
echo "tables compared: $(wc -l < "$WORK/src.counts"); differing: $BAD (small differences are normal if a crawl wrote during the copy)"

echo
apsql() { # apsql <psql args...> : the application login on the new database (password via PGPASSWORD, not the command line)
  PGPASSWORD="$APP_PW" PGSSLMODE=require "$PGBIN/psql" -X -q -h "$ENDPOINT" -p 5432 -U aidjobs_app -d "$TARGET" "$@"
}
echo "as aidjobs_app (RLS test): $(apsql -tAc "select count(*) || ' rows in jobs' from public.jobs" 2>&1 | head -c 200)"
echo "as aidjobs_app (extension functions): $(apsql -tAc "select extensions.uuid_generate_v4() is not null, similarity('abc','abd') > 0" 2>&1 | head -c 200)"
# A write through the search trigger, rolled back: proves aidjobs_app may update jobs and that
# jobs_tsv_update fills search_tsv (a plain read-only copy never exercises either).
WT="$(apsql -tA <<'SQL' 2>&1 | tr '\n' ' ' | head -c 300
BEGIN;
UPDATE public.jobs SET title = 'zzqqwritecheck ' || title WHERE id = (SELECT id FROM public.jobs ORDER BY id LIMIT 1);
SELECT count(*) FROM public.jobs WHERE search_tsv @@ plainto_tsquery('english', 'zzqqwritecheck');
ROLLBACK;
SQL
)"
echo "write test as aidjobs_app (rolled back; trigger must find exactly 1 row): $WT"
[ "$(printf %s "$WT" | tr -d ' ')" = 1 ] || BAD=$((BAD+1))
mpsql "$TARGET" -tAc "select 'max_connections=' || current_setting('max_connections') || ', server ' || current_setting('server_version') || ', search_path ' || current_setting('search_path')"
echo
if [ "$BAD" = 0 ]; then echo "RESULT: OK (see $LOG)"; else echo "RESULT: COPIED with $BAD problems (differing tables or a failed check) (see $LOG)"; exit 1; fi
