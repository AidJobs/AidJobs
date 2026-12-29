#!/bin/bash
# Installs PgBouncer on the Lightsail server and starts it. Does NOT change the application:
# the application keeps using the database directly until cutover-pgbouncer.sh is run.
# Run on the server as ubuntu, from the folder holding pgbouncer.ini:   bash install-pgbouncer.sh
# Prints no secret. Safe to run again.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP=/home/ubuntu/AidJobs/apps/backend
ENVFILE="$APP/.env"
PY="$APP/.venv/bin/python"
CA_SRC=/home/ubuntu/aws-rds-global-bundle.pem

[ -s "$CA_SRC" ] || { echo "ABORT: $CA_SRC is missing (the RDS CA bundle)"; exit 1; }
[ -f "$HERE/pgbouncer.ini" ] || { echo "ABORT: pgbouncer.ini is not next to this script"; exit 1; }

echo "== install"
sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq pgbouncer
echo "pgbouncer: $(pgbouncer --version | head -1)"

SVC_USER="$(systemctl show pgbouncer -p User --value)"
[ -n "$SVC_USER" ] || SVC_USER=postgres
echo "service user: $SVC_USER"

echo "== configuration"
sudo install -m 644 -o root -g root "$CA_SRC" /etc/pgbouncer/rds-global-bundle.pem
sudo install -m 640 -o "$SVC_USER" -g "$SVC_USER" "$HERE/pgbouncer.ini" /etc/pgbouncer/pgbouncer.ini

# userlist.txt: the application's own login, read from the .env (never printed).
TMP="$(mktemp)"; chmod 600 "$TMP"
"$PY" - "$ENVFILE" "$TMP" <<'EOF'
import sys
from urllib.parse import urlparse, unquote
from dotenv import dotenv_values

env = dotenv_values(sys.argv[1])
url = env.get("AIDJOBS_DB_URL") or ""
u = urlparse(url)
if u.username != "aidjobs_app" or not u.password:
    sys.exit("ABORT: AIDJOBS_DB_URL is not the aidjobs_app login")
quote = lambda s: '"' + s.replace('"', '""') + '"'
with open(sys.argv[2], "w") as f:
    # urlparse() has already percent-decoded the password (decoding again would corrupt a "%xx").
    f.write(quote(u.username) + " " + quote(u.password) + "\n")
print("userlist: 1 login written")
EOF
sudo install -m 640 -o "$SVC_USER" -g "$SVC_USER" "$TMP" /etc/pgbouncer/userlist.txt
rm -f "$TMP"

# PgBouncer does not rotate its own log (it logs every client login).
printf '/var/log/postgresql/pgbouncer.log {\n    daily\n    rotate 14\n    compress\n    delaycompress\n    missingok\n    notifempty\n    copytruncate\n    maxsize 200M\n}\n' | sudo tee /etc/logrotate.d/pgbouncer >/dev/null

echo "== service"
sudo mkdir -p /etc/systemd/system/pgbouncer.service.d /etc/systemd/system/aidjobs-backend.service.d /etc/systemd/system/aidjobs-crawler.service.d
printf '[Unit]\nStartLimitIntervalSec=0\n[Service]\nRestart=always\nRestartSec=2\n' | sudo tee /etc/systemd/system/pgbouncer.service.d/restart.conf >/dev/null
printf '[Unit]\nWants=pgbouncer.service\nAfter=pgbouncer.service\n' | sudo tee /etc/systemd/system/aidjobs-backend.service.d/pgbouncer.conf /etc/systemd/system/aidjobs-crawler.service.d/pgbouncer.conf >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable pgbouncer >/dev/null 2>&1
sudo systemctl restart pgbouncer
sleep 3
echo "pgbouncer: $(systemctl is-active pgbouncer)"
ss -ltn | awk '$4 ~ /:6432$/ {print "listening on " $4}'

echo "== test through PgBouncer"
"$PY" - "$ENVFILE" <<'EOF'
import socket, sys, time
from urllib.parse import urlparse
import psycopg2
from dotenv import dotenv_values

# The application's own behaviour: roll back before closing (PgBouncer then reuses the connection).
sys.path.insert(0, '/home/ubuntu/AidJobs/apps/backend')
from app import db_connect
db_connect.install()

u = urlparse(dotenv_values(sys.argv[1])["AIDJOBS_DB_URL"])
direct_host = u.hostname
if direct_host in ("127.0.0.1", "localhost"):
    print("(the .env already points at PgBouncer; skipping the direct comparison)")
    direct_host = None
base = dict(user=u.username, password=u.password, dbname=u.path.lstrip("/") or "aidjobs", connect_timeout=10)

def through_pool():
    c = psycopg2.connect(host="127.0.0.1", port=6432, sslmode="disable", **base)
    cur = c.cursor(); cur.execute("select current_user, current_database()"); row = cur.fetchone(); c.close()
    return row

print("through PgBouncer:", through_pool())

def timed(fn, n=20):
    fn()
    t = time.perf_counter()
    for _ in range(n):
        fn()
    return (time.perf_counter() - t) / n * 1000

print("connect+query through PgBouncer: %.1f ms average of 20" % timed(through_pool))
if direct_host:
    ip = socket.getaddrinfo(direct_host, 5432, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    def direct():
        c = psycopg2.connect(host=direct_host, hostaddr=ip, port=5432, sslmode="verify-full",
                             sslrootcert="/home/ubuntu/aws-rds-global-bundle.pem", **base)
        cur = c.cursor(); cur.execute("select 1"); c.close()
    print("connect+query direct (verify-full):    %.1f ms average of 20" % timed(direct))
EOF
echo "log rotation file: $([ -f /etc/logrotate.d/pgbouncer ] && echo present || echo MISSING)"
echo "enabled at boot: $(systemctl is-enabled pgbouncer)"
echo "pid file directory is created at boot: $(grep -rls 'postgresql' /usr/lib/tmpfiles.d /etc/tmpfiles.d 2>/dev/null | head -1 || true) / unit: $(systemctl show pgbouncer -p RuntimeDirectory --value)"
echo "done: PgBouncer is running; the application is unchanged."
