"""S-5: the crawler cutover. Two systemd units (website as role web, crawl program as role
crawler), the deploy order, the undo, the crawler alarm and the leftovers cleared in role all.

No database here. Real PostgreSQL is in test_crawler_cutover_db.py. The shell helper
apps/backend/scripts/lightsail_units.sh runs against fake systemctl, sudo and curl.
"""
from __future__ import annotations

import ast
import asyncio
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import crawl_worker
import orchestrator
from app import catalogue_rebuild, db_connect

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO = BACKEND_DIR.parents[1]
LIGHTSAIL = REPO / "infra" / "lightsail"
SCRIPTS = BACKEND_DIR / "scripts"
UNITS_HELPER = SCRIPTS / "lightsail_units.sh"
UNDO_NAME = "zz-crawler-undo.conf"
UNUSED_URL = "postgresql://unused@127.0.0.1:5432/unused_test"


def _watch():
    from app import crawler_watch

    return crawler_watch


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for name in ("AIDJOBS_PROCESS_ROLE", "AIDJOBS_DISABLE_SCHEDULER", "RESEND_API_KEY",
                 "AIDJOBS_HEALTH_TO", "AIDJOBS_HEALTH_FROM"):
        monkeypatch.delenv(name, raising=False)


# --- the units ------------------------------------------------------------------------------


def _unit(name):
    """{key: [values]} of a unit file."""
    values: dict = {}
    for line in (LIGHTSAIL / name).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";", "[")):
            continue
        key, _, value = line.partition("=")
        values.setdefault(key, []).append(value)
    return values


def _one(unit, key):
    assert len(unit.get(key, [])) == 1, (key, unit.get(key))
    return unit[key][0]


def _start(unit):
    """(settings given by /usr/bin/env, program and arguments) of the unit's ExecStart."""
    words = [s for s in unit["ExecStart"] if s][-1].split()
    assert words[0] == "/usr/bin/env", "settings must be set by /usr/bin/env to win over .env"
    settings, rest = {}, words[1:]
    while rest and "=" in rest[0]:
        key, _, value = rest.pop(0).partition("=")
        settings[key] = value
    return settings, rest


def test_each_unit_sets_its_role_where_the_shared_env_file_cannot_override_it():
    web, crawler = _unit("aidjobs-backend.service"), _unit("aidjobs-crawler.service")
    web_env, web_cmd = _start(web)
    crawler_env, crawler_cmd = _start(crawler)
    assert web_env["AIDJOBS_PROCESS_ROLE"] == db_connect.ROLE_WEB
    assert crawler_env["AIDJOBS_PROCESS_ROLE"] == db_connect.ROLE_CRAWLER
    assert web_cmd[0].endswith("/.venv/bin/uvicorn") and web_cmd[1] == "main:app"
    assert crawler_cmd[0].endswith("/.venv/bin/python")
    assert crawler_cmd[-1].endswith("/apps/backend/crawl_worker.py")
    for unit in (web, crawler):
        for line in unit.get("Environment", []):
            assert "AIDJOBS_PROCESS_ROLE" not in line and "AIDJOBS_CRAWL_CONCURRENCY" not in line
        assert "UnsetEnvironment" not in unit
    for key in ("User", "Group", "WorkingDirectory", "EnvironmentFile", "NoNewPrivileges"):
        assert crawler[key] == web[key], key


def test_both_units_and_the_undo_pin_the_same_single_crawl_slot():
    slots = {_start(_unit(name))[0]["AIDJOBS_CRAWL_CONCURRENCY"]
             for name in ("aidjobs-backend.service", "aidjobs-crawler.service",
                          "crawler-undo.conf")}
    assert slots == {"1"}


def test_the_website_keeps_one_uvicorn_worker():
    for name in ("aidjobs-backend.service", "crawler-undo.conf"):
        _env, cmd = _start(_unit(name))
        assert cmd[cmd.index("--workers") + 1] == "1"
        assert "--reload" not in cmd and "--env-file" not in cmd


def test_memory_caps():
    assert _one(_unit("aidjobs-backend.service"), "MemoryMax") == "800M"
    assert _one(_unit("aidjobs-crawler.service"), "MemoryMax") == "500M"
    assert _one(_unit("aidjobs-crawler.service"), "MemorySwapMax") == "200M"
    # Undo: the combined process is uncapped again, as before S-5.
    assert _one(_unit("crawler-undo.conf"), "MemoryMax") == "infinity"


def test_the_crawler_unit_stop_restart_and_watchdog():
    crawler = _unit("aidjobs-crawler.service")
    assert _one(crawler, "Type") == "notify"
    assert _one(crawler, "NotifyAccess") == "main"
    watchdog = int(_one(crawler, "WatchdogSec"))
    assert watchdog >= 3 * crawl_worker.HEARTBEAT_SECONDS
    stop = int(_one(crawler, "TimeoutStopSec"))
    worst = (crawl_worker.REQUEST_DRAIN_SECONDS + orchestrator.SHUTDOWN_DEADLINE_SECONDS
             + 2 * orchestrator.LEASE_RELEASE_TIMEOUT_SECONDS
             + crawl_worker.SETTLE_TIMEOUT_SECONDS)
    assert stop == 90 and stop > worst
    assert _one(crawler, "Restart") == "on-failure"
    prevented = {int(code) for code in _one(crawler, "RestartPreventExitStatus").split()}
    assert prevented == {crawl_worker.EXIT_CONFIG, crawl_worker.EXIT_NOT_STARTED}
    assert crawl_worker.EXIT_FAILED not in prevented


def test_the_crawler_starts_after_pgbouncer_and_the_website_and_never_during_an_undo():
    crawler = _unit("aidjobs-crawler.service")
    after = " ".join(crawler["After"]).split()
    assert {"network-online.target", "pgbouncer.service", "aidjobs-backend.service"} <= set(after)
    for key in ("Requires", "BindsTo", "PartOf", "Requisite"):
        assert key not in crawler, "a website restart must not take the crawler down"
    assert _one(crawler, "ConditionPathExists") == (
        f"!/etc/systemd/system/aidjobs-backend.service.d/{UNDO_NAME}")
    assert "aidjobs-crawler.service" in _one(crawler, "ExecCondition")
    assert _one(crawler, "WantedBy") == "multi-user.target"


def test_the_undo_drop_in_runs_the_same_website_as_role_all():
    web_env, web_cmd = _start(_unit("aidjobs-backend.service"))
    undo = _unit("crawler-undo.conf")
    assert undo["ExecStart"][0] == "", "the drop-in must clear the unit's ExecStart first"
    undo_env, undo_cmd = _start(undo)
    assert undo_cmd == web_cmd
    assert undo_env == {**web_env, "AIDJOBS_PROCESS_ROLE": db_connect.ROLE_ALL}


# --- the CI unit check ------------------------------------------------------------------------

_VERIFY_STEP = "Verify systemd units"

_FAKE_SYSTEMD_ANALYZE = r"""#!/usr/bin/env bash
[ "$1" = --version ] && { echo "systemd 255"; exit 0; }
[ "$1" = verify ] || exit 9
echo "units=${SYSTEMD_UNIT_PATH-}" >> "$FAKE/log"
for arg in "$@"; do
  case "$arg" in
    *.service)
      echo "verify $arg" >> "$FAKE/log"
      cat "$arg" >> "$FAKE/seen"
      for drop in "$arg.d"/*.conf; do
        [ -f "$drop" ] && [ ! -f "$FAKE/ignore_dropins" ] &&
          { echo "dropin $drop" >> "$FAKE/log"; cat "$drop" >> "$FAKE/seen";
            missing="$(sed -n 's#^ExecStart=\(.*/aidjobs-canary-missing\)$#\1#p' "$drop")"
            if [ -n "$missing" ]; then
              echo "$arg: Command $missing is not executable: No such file or directory" >&2
              exit 1
            fi; }
      done
      workdir="$(sed -n 's/^WorkingDirectory=//p' "$arg")"
      [ -d "$workdir" ] || { echo "$arg: no $workdir" >&2; exit 1; }
      envfile="$(sed -n 's/^EnvironmentFile=\([^-].*\)$/\1/p' "$arg")"
      [ -f "$envfile" ] || { echo "$arg: no $envfile" >&2; exit 1; }
      ;;
  esac
done
if [ -f "$FAKE/says" ]; then cat "$FAKE/says" >&2; fi
[ -f "$FAKE/exit" ] && exit "$(cat "$FAKE/exit")"
exit 0
"""


def _ci_steps():
    import yaml

    workflow = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"))
    return workflow["jobs"]["backend"]["steps"]


def _verify_step():
    steps = [s for s in _ci_steps() if s.get("name") == _VERIFY_STEP]
    assert len(steps) == 1, f"ci.yml needs one step named {_VERIFY_STEP!r}"
    return steps[0]


def test_the_ci_unit_check_runs_from_the_root_before_the_test_lists():
    step = _verify_step()
    names = [s.get("name") for s in _ci_steps()]
    assert step["working-directory"] == "."
    assert names.index("Dependency files changed") < names.index(_VERIFY_STEP)
    assert names.index(_VERIFY_STEP) < names.index("Lint executed suite")
    text = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "crawler-undo.conf is a drop-in" in text
    comment = text[:text.index(f"- name: {_VERIFY_STEP}")].rsplit("fi\n", 1)[1]
    comment = " ".join(line.strip().lstrip("#").strip() for line in comment.splitlines())
    assert "checks unit syntax and settings" in comment
    assert "pinned by the unit tests in apps/backend/tests/test_crawler_cutover.py" in comment


@pytest.fixture
def ci_verify(tmp_path):
    fake = tmp_path / "fake"
    _write_exec(fake / "bin" / "systemd-analyze", _FAKE_SYSTEMD_ANALYZE)
    (fake / "log").write_text("", encoding="utf-8")
    (fake / "seen").write_text("", encoding="utf-8")
    script = tmp_path / "step.sh"
    script.write_bytes(_verify_step()["run"].encode("utf-8"))

    def run(absent=False, temp=tmp_path):
        env = {**os.environ, "FAKE": _posix(fake), "RUNNER_TEMP": _posix(temp)}
        wrapper = 'export PATH="$FAKE/bin:$PATH"; '
        if absent:
            wrapper += ('command() { if [ "$1" = -v ] && [ "$2" = systemd-analyze ]; then '
                        'return 1; fi; builtin command "$@"; }; ')
        wrapper += 'set -e; . "$1"'
        return subprocess.run([BASH, "-c", wrapper, "ci", _posix(script)], cwd=REPO, env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=120)

    return SimpleNamespace(
        run=run, fake=fake,
        log=lambda: (fake / "log").read_text(encoding="utf-8").splitlines(),
        seen=lambda: (fake / "seen").read_text(encoding="utf-8"),
    )


def test_load_dotenv_never_overrides_the_process_environment():
    calls = 0
    for path in (BACKEND_DIR / "main.py", BACKEND_DIR / "crawl_worker.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "load_dotenv":
                calls += 1
                assert not node.args and not node.keywords
    assert calls == 2


def test_a_dotenv_file_cannot_change_the_pinned_role_or_slots(tmp_path):
    env_file = tmp_path / "shared.env"
    env_file.write_text("AIDJOBS_PROCESS_ROLE=all\nAIDJOBS_CRAWL_CONCURRENCY=3\n",
                        encoding="utf-8")
    code = (
        "import os, sys\nfrom dotenv import load_dotenv\nload_dotenv(sys.argv[1])\n"
        "print(os.environ['AIDJOBS_PROCESS_ROLE'], os.environ['AIDJOBS_CRAWL_CONCURRENCY'])\n"
    )
    env = {**os.environ, "AIDJOBS_PROCESS_ROLE": "web", "AIDJOBS_CRAWL_CONCURRENCY": "1"}
    done = subprocess.run([sys.executable, "-c", code, str(env_file)], env=env,
                          capture_output=True, text=True, timeout=60)
    assert done.stdout.split() == ["web", "1"], done.stderr


# --- the scripts, read ----------------------------------------------------------------------


def _text(path):
    return path.read_text(encoding="utf-8")


def test_the_deploy_restarts_the_website_checks_it_and_only_then_starts_the_crawler():
    text = _text(SCRIPTS / "lightsail_deploy.sh")
    stop = text.index('lightsail_units.sh" stop-crawler')
    sync = text.index('lightsail_https_sync.sh"')
    restart = text.index('sudo systemctl restart "$SERVICE"')
    healthy = text.index('echo "Health ok: $body"')
    start = text.index('lightsail_units.sh" start-crawler')
    assert text.index("python scripts/migrate.py check") < stop < sync < restart < healthy < start
    assert "crawling is off" in text


def test_deploy_and_bootstrap_keep_the_restart_and_the_crawler_start_for_themselves():
    assert 'lightsail_units.sh" install' in _text(SCRIPTS / "lightsail_https_sync.sh")
    for caller in (SCRIPTS / "lightsail_deploy.sh", LIGHTSAIL / "bootstrap-from-repo.sh"):
        assert 'lightsail_https_sync.sh" --install-only' in _text(caller)


def test_bootstrap_data_dir_and_pgbouncer_scripts_handle_the_crawler():
    bootstrap = _text(LIGHTSAIL / "bootstrap-from-repo.sh")
    assert 'lightsail_units.sh" install' in bootstrap
    assert 'lightsail_units.sh" start-crawler' in bootstrap
    assert bootstrap.index("phase_deploy\n") < bootstrap.index("phase_crawler\n")
    data_dir = _text(LIGHTSAIL / "install-data-dir.sh")
    assert 'lightsail_units.sh" start-crawler' in data_dir
    assert "AIDJOBS_UNIT_SRC" not in data_dir
    pgbouncer = REPO / "infra" / "pgbouncer"
    assert "aidjobs-crawler.service.d/pgbouncer.conf" in _text(pgbouncer / "install-pgbouncer.sh")
    for name in ("cutover-pgbouncer.sh", "rollback-pgbouncer.sh"):
        text = _text(pgbouncer / name)
        assert 'lightsail_units.sh" stop-crawler' in text
        assert 'lightsail_units.sh" start-crawler' in text


def test_the_runbook_covers_checks_cutover_undo_and_live_checks():
    text = _text(REPO / "docs" / "runbooks" / "crawler-cutover.md")
    for heading in ("## Pre-merge read-only checks", "## Cutover", "## Undo",
                    "## Live checks after merge"):
        assert heading in text
    assert "lightsail_units.sh undo" in text and "lightsail_units.sh resume" in text
    assert "git revert" in text
    assert "aidjobs-crawler" in _text(REPO / "docs" / "runbooks" / "rebuild-server.md")
    for phrase in ("0 left for the next round", "revalidate hook skipped", "[db_pool] wait timeout",
                   "query_wait_timeout", "ActiveEnterTimestamp", "--install-only"):
        assert phrase in text, phrase
    assert text.count("AIDJOBS_PROCESS_ROLE in .env:") == 2, "before the merge and before step 4"


# --- the helper, run against fakes ----------------------------------------------------------


def _bash():
    if os.name == "nt":
        git = shutil.which("git")
        for parent in (Path(git).resolve().parents if git else ()):
            candidate = parent / "bin" / "bash.exe"
            if candidate.exists():
                return str(candidate)
        return None
    return shutil.which("bash")


BASH = _bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="bash is needed to run the helper")


def _posix(path):
    text = Path(path).as_posix()
    if os.name == "nt" and len(text) > 1 and text[1] == ":":
        return "/" + text[0].lower() + text[2:]
    return text


_FAKE_SUDO = r"""#!/usr/bin/env bash
if [ "${@: -1}" = /etc/caddy/Caddyfile ]; then
  exec cp "$2" "$FAKE/Caddyfile"
fi
exec "$@"
"""

_FAKE_SYSTEMCTL = r"""#!/usr/bin/env bash
echo "systemctl $*" >> "$FAKE/log"
cmd="$1"; shift
unit="${@: -1}"; unit="${unit%.service}"
state="$FAKE/state/$unit"
case "$cmd" in
  is-active)
    if [ -f "$state" ]; then [ "$1" = --quiet ] || echo active; exit 0; fi
    [ "$1" = --quiet ] || echo inactive; exit 3 ;;
  is-enabled) if [ -f "$FAKE/state/$unit.enabled" ]; then echo enabled; exit 0; fi
    echo disabled; exit 1 ;;
  enable) touch "$FAKE/state/$unit.enabled" ;;
  disable) rm -f "$FAKE/state/$unit.enabled"; [ "$1" = --now ] && rm -f "$state"; exit 0 ;;
  stop) rm -f "$state" ;;
  start|restart)
    if [ "$unit" = aidjobs-crawler ] && [ -f "$FAKE/crawler_fails" ]; then
      rm -f "$state"; exit 1
    fi
    touch "$state"
    if [ "$unit" = aidjobs-backend ]; then
      role=web
      [ -f "$AIDJOBS_SYSTEMD_DIR/aidjobs-backend.service.d/zz-crawler-undo.conf" ] && role=all
      [ -f "$FAKE/web_role" ] && role="$(cat "$FAKE/web_role")"
      mkdir -p "$AIDJOBS_PROC_DIR/100"
      printf 'SECRET=hidden\0AIDJOBS_PROCESS_ROLE=%s\0AIDJOBS_CRAWL_CONCURRENCY=1\0' "$role" \
        > "$AIDJOBS_PROC_DIR/100/environ"
    else
      [ -f "$FAKE/web_dies" ] && rm -f "$FAKE/state/aidjobs-backend" "$AIDJOBS_PROC_DIR/100/environ"
      mkdir -p "$AIDJOBS_PROC_DIR/200"
      role=crawler; slots=1
      [ -f "$FAKE/crawler_role" ] && role="$(cat "$FAKE/crawler_role")"
      [ -f "$FAKE/crawler_slots" ] && slots="$(cat "$FAKE/crawler_slots")"
      printf 'AIDJOBS_PROCESS_ROLE=%s\0AIDJOBS_CRAWL_CONCURRENCY=%s\0' "$role" "$slots" \
        > "$AIDJOBS_PROC_DIR/200/environ"
    fi ;;
  show)
    if [ "$unit" = aidjobs-crawler ] && [ -f "$FAKE/dies_at_show" ]; then
      left="$(cat "$FAKE/dies_at_show")"
      if [ "$left" -le 1 ]; then rm -f "$state"; echo 0; exit 0; fi
      echo $((left - 1)) > "$FAKE/dies_at_show"
    fi
    if [ "$unit" = aidjobs-backend ]; then echo 100; else echo 200; fi ;;
  *) exit 0 ;;
esac
"""

_FAKE_CURL = r"""#!/usr/bin/env bash
[ -f "$FAKE/unhealthy" ] && exit 22
echo '{"status":"ok","git_sha":"abc1234"}'
"""

_FAKE_PYTHON = r"""#!/usr/bin/env bash
case "$*" in
  *"-m app.crawler_watch lease"*)
    echo "lease" >> "$FAKE/log"
    if [ -f "$FAKE/lease" ]; then cat "$FAKE/lease"
    elif [ -f "$AIDJOBS_SYSTEMD_DIR/aidjobs-backend.service.d/zz-crawler-undo.conf" ]; then
      echo all
    else echo crawler; fi ;;
  *"-m app.crawler_watch scheduler"*)
    if [ -f "$FAKE/disabled" ]; then echo disabled; else echo enabled; fi ;;
  *) echo "unexpected python $*" >&2; exit 9 ;;
esac
"""


def _write_exec(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    path.chmod(0o755)


@pytest.fixture
def host(tmp_path):
    root = tmp_path / "AidJobs"
    (root / "infra" / "lightsail").mkdir(parents=True)
    for name in ("aidjobs-backend.service", "aidjobs-crawler.service", "crawler-undo.conf"):
        shutil.copy(LIGHTSAIL / name, root / "infra" / "lightsail" / name)
    backend = root / "apps" / "backend"
    (backend / "scripts").mkdir(parents=True)
    shutil.copy(UNITS_HELPER, backend / "scripts" / "lightsail_units.sh")
    (backend / ".env").write_text("PLACEHOLDER=1\n", encoding="utf-8")
    _write_exec(backend / ".venv" / "bin" / "python", _FAKE_PYTHON)
    fake = tmp_path / "fake"
    (fake / "state").mkdir(parents=True)
    (fake / "log").write_text("", encoding="utf-8")
    for name, body in (("sudo", _FAKE_SUDO), ("systemctl", _FAKE_SYSTEMCTL),
                       ("curl", _FAKE_CURL)):
        _write_exec(fake / "bin" / name, body)
    systemd, proc = tmp_path / "systemd", tmp_path / "proc"
    systemd.mkdir()
    proc.mkdir()

    def run(*args):
        env = {**os.environ, "AIDJOBS_ROOT": _posix(root), "FAKE": _posix(fake),
               "AIDJOBS_SYSTEMD_DIR": _posix(systemd), "AIDJOBS_PROC_DIR": _posix(proc),
               "AIDJOBS_HEALTH_TIMEOUT_SEC": "1", "AIDJOBS_LEASE_TIMEOUT_SEC": "1",
               "AIDJOBS_POLL_SEC": "0.2"}
        script = ('export PATH="$FAKE/bin:$PATH"; '
                  'bash "$AIDJOBS_ROOT/apps/backend/scripts/lightsail_units.sh" "$@"')
        return subprocess.run([BASH, "-c", script, "helper", *args], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=120)

    def website():
        (fake / "state" / "aidjobs-backend").touch()
        (proc / "100").mkdir(exist_ok=True)
        (proc / "100" / "environ").write_bytes(
            b"SECRET=hidden\0AIDJOBS_PROCESS_ROLE=web\0AIDJOBS_CRAWL_CONCURRENCY=1\0")

    def script(path, *args, **extra):
        env = {**os.environ, "AIDJOBS_ROOT": _posix(root), "FAKE": _posix(fake),
               "AIDJOBS_SYSTEMD_DIR": _posix(systemd), "AIDJOBS_PROC_DIR": _posix(proc),
               "AIDJOBS_HEALTH_TIMEOUT_SEC": "1", "AIDJOBS_LEASE_TIMEOUT_SEC": "1",
               "AIDJOBS_POLL_SEC": "0.2", **extra}
        wrapper = 'export PATH="$FAKE/bin:$PATH"; bash "$@"'
        return subprocess.run([BASH, "-c", wrapper, "script", _posix(path), *args], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=120)

    return SimpleNamespace(
        run=run, script=script, root=root, website=website, fake=fake, systemd=systemd,
        proc=proc,
        log=lambda: (fake / "log").read_text(encoding="utf-8").splitlines(),
        active=lambda unit: (fake / "state" / unit).exists(),
        undo=systemd / "aidjobs-backend.service.d" / UNDO_NAME,
    )


@needs_bash
def test_the_ci_unit_check_verifies_both_units_and_the_drop_in_on_copies(ci_verify):
    done = ci_verify.run()
    assert done.returncode == 0, done.stdout + done.stderr
    verified = [Path(line.split(" ", 1)[1]).name for line in ci_verify.log()
                if line.startswith("verify ")]
    assert verified == ["aidjobs-backend.service", "aidjobs-crawler.service",
                        "aidjobs-backend.service", "aidjobs-backend.service"]
    dropins = [Path(line.split(" ", 1)[1]).name for line in ci_verify.log()
               if line.startswith("dropin ")]
    assert dropins == [UNDO_NAME, UNDO_NAME]
    assert "Canary drop-in rejected as expected" in done.stdout
    seen = ci_verify.seen()
    assert "/home/ubuntu/AidJobs" not in seen, "server paths are replaced in the copies"
    assert "AIDJOBS_PROCESS_ROLE=crawler" in seen and "AIDJOBS_PROCESS_ROLE=all" in seen
    for name in ("aidjobs-backend.service", "aidjobs-crawler.service", "crawler-undo.conf"):
        assert f"Verified infra/lightsail/{name}" in done.stdout
    assert "drop-in" in done.stdout


@needs_bash
def test_the_ci_unit_check_fails_on_unit_errors_and_warnings(ci_verify):
    says, code = ci_verify.fake / "says", ci_verify.fake / "exit"
    says.write_text("aidjobs-crawler.service:12: Unknown key 'Memry' in section [Service]\n",
                    encoding="utf-8")
    assert ci_verify.run().returncode != 0
    says.write_text("/tmp/x/aidjobs-backend.service.d/zz-crawler-undo.conf:6: Failed to parse\n",
                    encoding="utf-8")
    assert ci_verify.run().returncode != 0
    says.write_text("/lib/systemd/system/other.service:3: Unknown key\n", encoding="utf-8")
    assert ci_verify.run().returncode == 0, "notes about the runner's own units are ignored"
    code.write_text("1", encoding="utf-8")
    assert ci_verify.run().returncode != 0


@needs_bash
def test_the_ci_unit_check_fails_when_systemd_ignores_drop_ins(ci_verify):
    (ci_verify.fake / "ignore_dropins").touch()
    done = ci_verify.run()
    assert done.returncode != 0
    assert "did not reject the canary drop-in" in done.stdout


@needs_bash
def test_the_ci_unit_check_handles_sed_characters_in_the_temp_path(ci_verify, tmp_path):
    temp = tmp_path / "a#b&c"
    temp.mkdir()
    done = ci_verify.run(temp=temp)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "a#b&c/aidjobs-units." in ci_verify.seen()


@needs_bash
def test_the_ci_unit_check_skips_with_a_message_without_systemd_analyze(ci_verify):
    done = ci_verify.run(absent=True)
    assert done.returncode == 0, done.stderr
    assert "systemd-analyze is not installed" in done.stdout
    assert ci_verify.log() == []


@needs_bash
def test_install_copies_both_units_mirrors_pgbouncer_and_starts_nothing(host):
    drop = host.systemd / "aidjobs-backend.service.d"
    drop.mkdir()
    (drop / "pgbouncer.conf").write_text("[Unit]\nAfter=pgbouncer.service\n", encoding="utf-8")
    done = host.run("install")
    assert done.returncode == 0, done.stderr
    assert (host.systemd / "aidjobs-backend.service").exists()
    assert (host.systemd / "aidjobs-crawler.service").exists()
    assert (host.systemd / "aidjobs-crawler.service.d" / "pgbouncer.conf").exists()
    assert host.log() == ["systemctl daemon-reload"]


@needs_bash
def test_start_crawler_enables_starts_and_confirms_the_lease(host):
    host.run("install")
    host.website()
    done = host.run("start-crawler")
    assert done.returncode == 0, done.stderr
    assert host.active("aidjobs-crawler")
    assert (host.fake / "state" / "aidjobs-crawler.enabled").exists()
    assert "lease" in host.log()
    assert "hidden" not in done.stdout + done.stderr


@needs_bash
def test_start_crawler_refuses_while_the_website_is_not_running_as_web(host):
    host.run("install")
    host.website()
    (host.proc / "100" / "environ").write_bytes(b"AIDJOBS_PROCESS_ROLE=all\0")
    done = host.run("start-crawler")
    assert done.returncode != 0
    assert not host.active("aidjobs-crawler")
    assert "crawling is off" in done.stderr


@needs_bash
def test_start_crawler_fails_when_the_lease_is_not_the_crawlers(host):
    host.run("install")
    host.website()
    (host.fake / "lease").write_text("none\n", encoding="utf-8")
    done = host.run("start-crawler")
    assert done.returncode != 0
    assert "lease" in done.stderr
    assert "still enabled" in done.stderr and "may take the lease later" in done.stderr
    assert host.active("aidjobs-crawler")


@needs_bash
@pytest.mark.parametrize("name, value", [("crawler_role", "all"), ("crawler_slots", "3")])
def test_a_crawler_with_the_wrong_role_or_slots_is_stopped(host, name, value):
    host.run("install")
    host.website()
    (host.fake / name).write_text(value, encoding="utf-8")
    done = host.run("start-crawler")
    assert done.returncode != 0
    assert "crawling is off" in done.stderr
    assert not host.active("aidjobs-crawler")
    assert not (host.fake / "state" / "aidjobs-crawler.enabled").exists()
    assert "lease" not in host.log()


@needs_bash
@pytest.mark.parametrize("read", ["1", "2"])
def test_a_crawler_that_died_while_its_settings_were_read_stays_enabled(host, read):
    host.run("install")
    host.website()
    (host.fake / "dies_at_show").write_text(read, encoding="utf-8")
    done = host.run("start-crawler")
    assert done.returncode != 0
    assert "aidjobs-crawler is still enabled and may restart by itself" in done.stderr
    assert "crawling is off" not in done.stderr and "journalctl -u aidjobs-crawler" in done.stderr
    assert (host.fake / "state" / "aidjobs-crawler.enabled").exists()


@needs_bash
def test_a_website_that_died_during_startup_reports_the_crawler_still_enabled(host):
    host.run("install")
    host.website()
    (host.fake / "web_dies").touch()
    done = host.run("start-crawler")
    assert done.returncode == 1
    assert "aidjobs-backend stopped while starting aidjobs-crawler" in done.stderr
    assert "aidjobs-crawler is still enabled and may be running" in done.stderr
    assert "crawling is off" not in done.stderr
    assert "journalctl -u aidjobs-crawler" in done.stderr
    assert host.active("aidjobs-crawler")
    assert (host.fake / "state" / "aidjobs-crawler.enabled").exists()
    assert "lease" not in host.log()


@needs_bash
def test_a_crawler_that_cannot_start_fails_the_step(host):
    host.run("install")
    host.website()
    (host.fake / "crawler_fails").touch()
    done = host.run("start-crawler")
    assert done.returncode != 0
    assert "aidjobs-crawler is still enabled and may restart by itself" in done.stderr
    assert "crawling is off" not in done.stderr


@needs_bash
def test_a_disabled_scheduler_leaves_the_crawler_installed_and_off(host):
    host.run("install")
    host.website()
    (host.fake / "disabled").touch()
    (host.fake / "state" / "aidjobs-crawler.enabled").touch()
    done = host.run("start-crawler")
    assert done.returncode == 0, done.stderr
    assert not host.active("aidjobs-crawler")
    assert not (host.fake / "state" / "aidjobs-crawler.enabled").exists()
    assert "AIDJOBS_DISABLE_SCHEDULER" in done.stdout + done.stderr


@needs_bash
def test_undo_then_resume(host):
    host.run("install")
    host.website()
    assert host.run("start-crawler").returncode == 0
    (host.fake / "log").write_text("", encoding="utf-8")

    done = host.run("undo")
    assert done.returncode == 0, done.stderr
    assert host.undo.exists() and not host.active("aidjobs-crawler")
    log = host.log()
    off = next(i for i, line in enumerate(log) if "disable --now aidjobs-crawler" in line)
    web = next(i for i, line in enumerate(log) if "restart aidjobs-backend" in line)
    assert off < web < log.index("lease")
    assert host.run("mode").stdout.strip() == "undo"

    # A later deploy respects the undo and says so.
    again = host.run("start-crawler")
    assert again.returncode == 0, again.stderr
    assert not host.active("aidjobs-crawler")
    assert "undo" in (again.stdout + again.stderr).lower()

    (host.fake / "log").write_text("", encoding="utf-8")
    done = host.run("resume")
    assert done.returncode == 0, done.stderr
    assert not host.undo.exists() and host.active("aidjobs-crawler")
    log = host.log()
    web = next(i for i, line in enumerate(log) if "restart aidjobs-backend" in line)
    crawler = next(i for i, line in enumerate(log) if "restart aidjobs-crawler" in line)
    assert web < crawler


@needs_bash
def test_undo_fails_when_role_all_does_not_take_the_lease(host):
    host.run("install")
    host.website()
    (host.fake / "lease").write_text("crawler\n", encoding="utf-8")
    done = host.run("undo")
    assert done.returncode != 0
    assert "lease" in done.stderr and host.undo.exists()


@needs_bash
def test_undo_does_not_wait_for_a_lease_when_the_scheduler_is_disabled(host):
    host.run("install")
    host.website()
    (host.fake / "disabled").touch()
    done = host.run("undo")
    assert done.returncode == 0, done.stderr
    assert "lease" not in host.log()


@needs_bash
def test_resume_refuses_when_the_crawler_is_not_installed(host):
    host.undo.parent.mkdir()
    shutil.copy(LIGHTSAIL / "crawler-undo.conf", host.undo)
    host.website()
    done = host.run("resume")
    assert done.returncode != 0
    assert "not installed" in done.stderr
    assert host.undo.exists() and host.log() == []


def _sync(host, *args):
    (host.root / "infra" / "lightsail" / "Caddyfile").write_text("# caddy\n", encoding="utf-8")
    _write_exec(host.fake / "bin" / "caddy", "#!/usr/bin/env bash\nexit 0\n")
    return host.script(SCRIPTS / "lightsail_https_sync.sh", *args)


@needs_bash
def test_a_standalone_sync_restarts_the_website_and_then_starts_the_crawler(host):
    host.website()
    done = _sync(host)
    assert done.returncode == 0, done.stderr
    log = host.log()
    web = log.index("systemctl restart aidjobs-backend")
    crawler = log.index("systemctl restart aidjobs-crawler")
    assert log.index("systemctl daemon-reload") < web < crawler < log.index("lease")
    assert host.active("aidjobs-crawler")

    (host.fake / "log").write_text("", encoding="utf-8")
    assert _sync(host).returncode == 0
    log = host.log()
    assert log.index("systemctl stop aidjobs-crawler") < log.index(
        "systemctl restart aidjobs-backend")


@needs_bash
def test_a_standalone_sync_leaves_the_crawler_off_when_the_website_is_unhealthy(host):
    host.website()
    (host.fake / "unhealthy").touch()
    done = _sync(host)
    assert done.returncode != 0
    assert "crawling is off" in done.stderr
    assert not host.active("aidjobs-crawler")


@needs_bash
def test_an_install_only_sync_neither_restarts_nor_starts_the_crawler(host):
    host.website()
    done = _sync(host, "--install-only")
    assert done.returncode == 0, done.stderr
    assert (host.systemd / "aidjobs-crawler.service").exists()
    log = host.log()
    assert "systemctl enable --now aidjobs-backend" in log
    assert not any("aidjobs-crawler" in line or "restart aidjobs-backend" in line
                   for line in log)
    assert _sync(host, "--unknown").returncode != 0


_SKIPS = [f"--skip-{name}" for name in ("swap", "firewall", "ssh-harden", "os-packages",
                                        "python", "repo", "settings", "data-dir")]


def _bootstrap(host, role):
    return host.script(LIGHTSAIL / "bootstrap-from-repo.sh", "--role", role, "--loopback-only",
                       "--i-know-this-is-not-production", *_SKIPS)


@needs_bash
def test_a_throwaway_bootstrap_leaves_the_crawler_off(host):
    (host.fake / "disabled").touch()
    done = _bootstrap(host, "throwaway")
    assert done.returncode == 0, done.stderr
    assert "aidjobs-crawler installed and left off" in done.stdout
    assert (host.systemd / "aidjobs-crawler.service").exists()
    assert host.active("aidjobs-backend") and not host.active("aidjobs-crawler")


@needs_bash
def test_a_throwaway_bootstrap_refuses_an_enabled_scheduler(host):
    done = _bootstrap(host, "throwaway")
    assert done.returncode != 0
    assert "AIDJOBS_DISABLE_SCHEDULER=true" in done.stderr
    assert not host.active("aidjobs-backend") and not host.active("aidjobs-crawler")


@needs_bash
def test_a_throwaway_deploy_phase_also_refuses_an_enabled_scheduler(host):
    done = host.script(LIGHTSAIL / "bootstrap-from-repo.sh", "--role", "throwaway",
                       "--with-deploy", "--skip-unit", "--i-know-this-is-not-production",
                       *_SKIPS)
    assert done.returncode != 0
    assert "AIDJOBS_DISABLE_SCHEDULER=true" in done.stderr
    assert not (host.root / "apps" / "backend" / ".deploy-env").exists()


@needs_bash
def test_install_data_dir_runs_through_to_ok(host):
    _write_exec(host.fake / "bin" / "chown", "#!/usr/bin/env bash\nexit 0\n")
    _write_exec(host.fake / "bin" / "grep", r"""#!/usr/bin/env bash
export PATH="${PATH#*:}"
[ "${@: -1}" = /etc/systemd/system/aidjobs-backend.service ] || exit 9
exec grep -F "$2" "$AIDJOBS_SYSTEMD_DIR/aidjobs-backend.service"
""")
    done = host.script(LIGHTSAIL / "install-data-dir.sh",
                       AIDJOBS_DATA_DIR_PATH=_posix(host.fake / "data"))
    assert done.returncode == 0, done.stderr
    assert "install-data-dir: ok" in done.stdout
    assert "AIDJOBS_DATA_DIR=" in done.stdout
    assert host.active("aidjobs-crawler")


@needs_bash
def test_a_production_bootstrap_starts_the_crawler(host):
    done = _bootstrap(host, "production")
    assert done.returncode == 0, done.stderr
    assert host.active("aidjobs-crawler")


@needs_bash
def test_stop_crawler_is_quiet_before_the_first_cutover(host):
    done = host.run("stop-crawler")
    assert done.returncode == 0, done.stderr
    assert host.log() == []


# --- the alarm ------------------------------------------------------------------------------


def test_lease_states():
    watch = _watch()
    assert watch.lease_state(None) == "none"
    assert watch.lease_state(("crawler", False)) == "crawler"
    assert watch.lease_state(("all", False)) == "all"
    assert watch.lease_state(("crawler", True)) == "expired"


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _alarm(monkeypatch, sent_ok=True):
    watch = _watch()
    clock, mails = _Clock(), []

    def mail(subject, text):
        mails.append((subject, text))
        return "sent" if sent_ok else "failed"

    monkeypatch.setattr(watch, "send_alarm_mail", mail)
    return watch, clock, mails, watch.CrawlerAlarm(clock=clock)


@pytest.mark.parametrize("state", ["none", "expired", "all", "no_table"])
def test_a_lasting_problem_raises_one_alarm_and_mails(monkeypatch, caplog, state):
    watch, clock, mails, alarm = _alarm(monkeypatch)
    caplog.set_level(logging.INFO)
    alarm.observe(state)
    clock.now += watch.ALARM_AFTER_SECONDS - 1
    alarm.observe(state)
    assert mails == [] and not alarm.snapshot()["active"]
    clock.now += 1
    alarm.observe(state)
    assert len(mails) == 1 and alarm.snapshot()["active"]
    assert alarm.snapshot()["lease"] == state
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1 and "[crawler_watch]" in errors[0].getMessage()
    clock.now += 60
    alarm.observe(state)
    assert len(mails) == 1, "no mail every minute"
    clock.now += watch.ALARM_REPEAT_SECONDS
    alarm.observe(state)
    assert len(mails) == 2


def test_a_short_gap_during_a_deploy_raises_nothing(monkeypatch):
    watch, clock, mails, alarm = _alarm(monkeypatch)
    alarm.observe("none")
    clock.now += watch.ALARM_AFTER_SECONDS - 60
    alarm.observe("crawler")
    clock.now += 120
    alarm.observe("none")
    assert mails == [] and not alarm.snapshot()["active"]
    assert watch.ALARM_AFTER_SECONDS > orchestrator.LEASE_TTL_SECONDS


def test_recovery_is_reported_once(monkeypatch, caplog):
    watch, clock, mails, alarm = _alarm(monkeypatch)
    caplog.set_level(logging.INFO)
    alarm.observe("none")
    clock.now += watch.ALARM_AFTER_SECONDS
    alarm.observe("none")
    alarm.observe("crawler")
    alarm.observe("crawler")
    assert len(mails) == 2 and "again" in mails[1][0]
    assert not alarm.snapshot()["active"]


def test_a_failed_alarm_mail_is_retried_later(monkeypatch):
    watch, clock, mails, alarm = _alarm(monkeypatch, sent_ok=False)
    alarm.observe("none")
    clock.now += watch.ALARM_AFTER_SECONDS
    alarm.observe("none")
    clock.now += 60
    alarm.observe("none")
    assert len(mails) == 1
    clock.now += watch.MAIL_RETRY_SECONDS
    alarm.observe("none")
    assert len(mails) == 2


def test_an_unreadable_lease_is_not_called_a_down_crawler(monkeypatch):
    watch, clock, mails, alarm = _alarm(monkeypatch)
    alarm.observe("unknown")
    clock.now += watch.ALARM_AFTER_SECONDS * 2
    alarm.observe("unknown")
    assert mails == [] and not alarm.snapshot()["active"]


def test_a_crash_looping_crawler_raises_the_alarm(monkeypatch, caplog):
    watch, clock, mails, alarm = _alarm(monkeypatch)
    caplog.set_level(logging.INFO)
    alarm.observe("crawler", "host:1:boot")
    for pid in range(2, 2 + watch.FLAP_CHANGES - 1):
        clock.now += 60
        alarm.observe("none")
        clock.now += 60
        alarm.observe("crawler", f"host:{pid}:boot")
        alarm.observe("crawler", f"host:{pid}:boot")
    assert mails == [] and not alarm.snapshot()["active"]
    clock.now += 60
    alarm.observe("crawler", "host:99:boot")
    assert len(mails) == 1 and alarm.snapshot()["active"]
    assert "changed" in mails[0][1]
    assert any(r.levelno >= logging.ERROR and "ALARM" in r.getMessage() for r in caplog.records)
    clock.now += 60
    alarm.observe("crawler", "host:99:boot")
    assert len(mails) == 1 and alarm.snapshot()["active"]
    clock.now += watch.FLAP_WINDOW_SECONDS
    alarm.observe("crawler", "host:99:boot")
    assert len(mails) == 2 and "again" in mails[1][0]
    assert not alarm.snapshot()["active"]


def test_a_crash_loop_followed_by_a_lost_lease_mails_again(monkeypatch):
    watch, clock, mails, alarm = _alarm(monkeypatch)
    for pid in range(watch.FLAP_CHANGES + 1):
        alarm.observe("crawler", f"host:{pid}:boot")
        clock.now += 60
    assert len(mails) == 1 and "changed" in mails[0][1]
    alarm.observe("none")
    clock.now += 60
    alarm.observe("none")
    assert len(mails) == 1
    clock.now += watch.ALARM_AFTER_SECONDS
    alarm.observe("none")
    assert len(mails) == 2 and watch.PROBLEMS["none"] in mails[1][1]
    clock.now += watch.FLAP_WINDOW_SECONDS
    alarm.observe("none")
    assert len(mails) == 2


def test_occasional_crawler_restarts_raise_nothing(monkeypatch):
    watch, clock, mails, alarm = _alarm(monkeypatch)
    for pid in range(10):
        alarm.observe("crawler", f"host:{pid}:boot")
        clock.now += watch.FLAP_WINDOW_SECONDS / 2 + 1
    assert mails == [] and not alarm.snapshot()["active"]


def test_alarm_mail_uses_the_crawl_health_settings(monkeypatch):
    from app import crawl_health

    watch = _watch()
    sent = []
    monkeypatch.setattr(crawl_health, "send_resend", lambda **kw: sent.append(kw) or 200)
    assert watch.send_alarm_mail("subject", "text") == "log_only"
    assert sent == []
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("AIDJOBS_HEALTH_TO", "owner@example.org")
    assert watch.send_alarm_mail("subject", "text") == "sent"
    assert sent[0]["to_addr"] == "owner@example.org"
    assert sent[0]["from_addr"] == crawl_health.DEFAULT_FROM
    monkeypatch.setattr(crawl_health, "send_resend", lambda **kw: 403)
    assert watch.send_alarm_mail("subject", "text") == "failed"


def test_the_watch_loop_reads_the_lease_and_survives_errors(monkeypatch):
    watch = _watch()
    monkeypatch.setattr(watch, "WATCH_EVERY_SECONDS", 0.01)
    answers = [RuntimeError("down"), "crawler", "crawler"]
    seen = []

    def read():
        answer = answers.pop(0) if answers else "crawler"
        if isinstance(answer, Exception):
            raise answer
        return answer, "host:1:boot"

    monkeypatch.setattr(watch, "read_lease_holder", read)
    alarm = watch.CrawlerAlarm()
    real = alarm.observe
    alarm.observe = lambda state, holder=None: (seen.append((state, holder)), real(state, holder))

    async def scenario():
        task = asyncio.create_task(watch.watch_loop(alarm))
        deadline = time.monotonic() + 5
        while len(seen) < 2 and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert seen[:2] == [("unknown", None), ("crawler", "host:1:boot")]


def test_repeated_read_failures_are_logged_as_an_error(monkeypatch, caplog):
    watch = _watch()
    monkeypatch.setattr(watch, "WATCH_EVERY_SECONDS", 0.001)
    reads = []

    def read():
        reads.append(1)
        raise RuntimeError("postgresql://u:pw@db.example/x")

    monkeypatch.setattr(watch, "read_lease_holder", read)
    caplog.set_level(logging.INFO)

    async def scenario():
        task = asyncio.create_task(watch.watch_loop(watch.CrawlerAlarm()))
        deadline = time.monotonic() + 5
        while len(reads) < watch.READ_FAILURES_ERROR + 5 and time.monotonic() < deadline:
            await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert watch.READ_FAILURES_ERROR == 10
    assert len(errors) == 1 and "10 times in a row" in errors[0] and "pw@" not in errors[0]


def test_the_watch_is_off_when_the_scheduler_is_disabled(monkeypatch):
    watch = _watch()
    monkeypatch.setenv("AIDJOBS_DISABLE_SCHEDULER", "true")

    async def scenario():
        return watch.start_watch()

    assert asyncio.run(scenario()) is None


# --- the website's startup ------------------------------------------------------------------


def _lifespan(monkeypatch, role):
    from fastapi.testclient import TestClient

    import main
    from app import public_search_index

    watch = _watch()
    calls = []
    orch = SimpleNamespace(running=True)

    async def nothing(*args, **kwargs):
        return None

    async def start_scheduler(db_url):
        calls.append("scheduler")

    async def forever():
        await asyncio.sleep(3600)

    def start_watch():
        calls.append("watch")
        return asyncio.create_task(forever())

    async def clear(target):
        calls.append(("clear", target))

    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", role)
    monkeypatch.setenv("AIDJOBS_DB_URL", UNUSED_URL)
    monkeypatch.setattr(catalogue_rebuild, "ensure_startup_pass", nothing)
    monkeypatch.setattr(catalogue_rebuild, "catalogue_signal_loop", forever)
    monkeypatch.setattr(orchestrator, "start_scheduler", start_scheduler)
    monkeypatch.setattr(orchestrator, "stop_scheduler", nothing)
    monkeypatch.setattr(orchestrator, "current_orchestrator", lambda: orch)
    monkeypatch.setattr(public_search_index, "index_ready", lambda: True)
    monkeypatch.setattr(watch, "start_watch", start_watch)
    monkeypatch.setattr(watch, "clear_leftovers", clear)
    with TestClient(main.app):
        deadline = time.monotonic() + 5
        while not calls and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.1)
    return calls, orch


def test_the_web_role_watches_the_crawler(monkeypatch):
    calls, _orch = _lifespan(monkeypatch, "web")
    assert calls == ["watch"]


def test_role_all_clears_leftovers_after_its_scheduler_starts(monkeypatch):
    calls, orch = _lifespan(monkeypatch, "all")
    assert calls == ["scheduler", ("clear", orch)]


def test_leftovers_are_left_alone_unless_this_process_holds_the_lease_as_all(monkeypatch):
    watch = _watch()
    cleared = []
    monkeypatch.setattr(watch, "clear_leftovers_once", lambda orch: cleared.append(orch) or {})

    async def ready():
        return None

    def orch(state="held", running=True):
        return SimpleNamespace(running=running, _lease_state=state, _wait_for_lease=ready)

    asyncio.run(watch.clear_leftovers(None))
    asyncio.run(watch.clear_leftovers(orch(running=False)))
    asyncio.run(watch.clear_leftovers(orch(state="no_table")))
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "crawler")
    asyncio.run(watch.clear_leftovers(orch()))
    assert cleared == []
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "all")
    asyncio.run(watch.clear_leftovers(orch()))
    assert len(cleared) == 1


def test_leftover_signals_are_applied_like_a_crawl_finish(monkeypatch):
    from app import public_search_index, search_indexing

    watch = _watch()
    signal = catalogue_rebuild.CatalogueSignal("s1", None, "crawl", True, ["gone"], ["new"])
    monkeypatch.setattr(watch, "clear_leftovers_once",
                        lambda orch: {"signals": 1, "changed": 1, "claimed": [signal]})
    calls = []
    monkeypatch.setattr(public_search_index, "drop_ids_or_schedule_rebuild",
                        lambda ids: calls.append(("drop", ids)))
    monkeypatch.setattr(catalogue_rebuild, "schedule_catalogue_rebuild",
                        lambda *a, **kw: calls.append(("pass", kw.get("changed"))))
    monkeypatch.setattr(search_indexing, "schedule_notify_after_finish",
                        lambda **kw: calls.append(("notice", kw["updated_ids"],
                                                   kw["deleted_ids"])))

    async def ready():
        return None

    orch = SimpleNamespace(running=True, _lease_state="held", _wait_for_lease=ready)
    asyncio.run(watch.clear_leftovers(orch))
    assert calls == [("drop", ["gone"]), ("pass", True), ("notice", ["new"], ["gone"])]

    def broken(signals, loop=None):
        raise RuntimeError("no loop")

    monkeypatch.setattr(catalogue_rebuild, "apply_catalogue_signals", broken)
    asyncio.run(watch.clear_leftovers(orch))  # never raises


def test_a_failed_cleanup_never_stops_the_scheduler(monkeypatch, caplog):
    watch = _watch()

    async def ready():
        return None

    def broken(orch):
        raise RuntimeError("postgresql://u:pw@db.example/x")

    monkeypatch.setattr(watch, "clear_leftovers_once", broken)
    orch = SimpleNamespace(running=True, _lease_state="held", _wait_for_lease=ready)
    caplog.set_level(logging.INFO)
    asyncio.run(watch.clear_leftovers(orch))
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1 and "pw@" not in warnings[0]


# --- admin ----------------------------------------------------------------------------------


def test_the_crawl_status_shows_the_alarm_only_in_the_web_role(monkeypatch):
    from app import crawler_admin

    watch = _watch()
    alarm = watch.CrawlerAlarm()
    monkeypatch.setattr(watch, "ALARM", alarm)
    monkeypatch.setattr(crawler_admin, "get_db_conn",
                        lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(crawler_admin, "crawl_status_from_db", lambda conn: {"running": True})
    assert crawler_admin._crawl_status() == {"running": True}
    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    status = asyncio.run(crawler_admin.get_status(admin="a"))
    assert status["data"]["crawler_alarm"] == alarm.snapshot()


def test_the_web_role_refuses_enrich_in_the_quiet_hour_before_queueing(monkeypatch):
    from fastapi import HTTPException

    from app import crawler_admin

    monkeypatch.setenv("AIDJOBS_PROCESS_ROLE", "web")
    source = {"id": "00000000-0000-0000-0000-000000000001", "org_name": "UNICEF",
              "careers_url": "https://jobs.unicef.org/en-us/listing/", "status": "active"}

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, *args):
            pass

        def fetchone(self):
            return source

    class Conn:
        def cursor(self, **kwargs):
            return Cursor()

        def close(self):
            pass

    queued = []
    monkeypatch.setattr(crawler_admin, "get_db_url", lambda: UNUSED_URL)
    monkeypatch.setattr(crawler_admin, "get_db_conn", Conn)
    monkeypatch.setattr(crawler_admin, "queue_crawl_request",
                        lambda *a: queued.append(a) or ("r1", "queued", True))
    request = crawler_admin.RunSourceRequest(source_id=source["id"])

    monkeypatch.setattr(crawler_admin, "enrich_quiet_now", lambda source_id: True)
    with pytest.raises(HTTPException) as refused:
        asyncio.run(crawler_admin.enrich_blank_descriptions(request, admin="a"))
    assert (refused.value.status_code, refused.value.detail) == (409, crawler_admin.ENRICH_QUIET)
    assert queued == []

    monkeypatch.setattr(crawler_admin, "enrich_quiet_now", lambda source_id: False)
    answer = asyncio.run(crawler_admin.enrich_blank_descriptions(request, admin="a"))
    assert answer["data"]["queued"] is True and len(queued) == 1


def test_the_command_line_reports_the_scheduler_switch(tmp_path):
    env_file = tmp_path / "host.env"
    env_file.write_text("AIDJOBS_DISABLE_SCHEDULER=true\nSECRET=hidden\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "AIDJOBS_DISABLE_SCHEDULER"}
    done = subprocess.run([sys.executable, "-m", "app.crawler_watch", "scheduler",
                           str(env_file)], cwd=BACKEND_DIR, env=env, capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "disabled"
    env_file.write_text("AIDJOBS_DISABLE_SCHEDULER=\n", encoding="utf-8")
    done = subprocess.run([sys.executable, "-m", "app.crawler_watch", "scheduler",
                           str(env_file)], cwd=BACKEND_DIR, env=env, capture_output=True,
                          text=True, timeout=60)
    assert done.stdout.strip() == "enabled"
