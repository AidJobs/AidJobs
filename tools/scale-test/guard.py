"""Safety guards of the P-1 scale-test harness. Every harness process installs them first.

* The database must be on loopback, named *_test, with no URL options and not on a known
  tunnel or pooler port. Every psycopg2 connection is checked again (libpq opens its own
  sockets, which the Python socket guard cannot see).
* The harness refuses to run on the production host.
* Python sockets may reach loopback only; name lookups for anything else are refused.
* The environment is rebuilt from a short allow-list and no .env file is read.
* The revalidate hook and the search-engine notices are replaced by counters.
"""
from __future__ import annotations

import contextlib
import ipaddress
import os
import re
import shutil
import socket
import tempfile
from pathlib import Path
from typing import Callable, Mapping, NamedTuple, Optional
from urllib.parse import quote, unquote, urlparse

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "apps" / "backend"


class Refused(RuntimeError):
    """A guard said no. Messages never carry a password."""


# --- database ----------------------------------------------------------------------------------

# 6432: production's PgBouncer on loopback. 15432: the former local tunnel to production.
REFUSED_PORTS = frozenset({6432, 15432})
_DBNAME = re.compile(r"^[a-z][a-z0-9_]{0,57}_test$")
_REFUSED_PARAMS = ("hostaddr", "service", "servicefile", "passfile")


class Target(NamedTuple):
    host: str
    port: int
    dbname: str
    user: str
    password: str

    @property
    def url(self) -> str:
        auth = quote(self.user, safe="")
        if self.password:
            auth += ":" + quote(self.password, safe="")
        return f"postgresql://{auth}@{self.host}:{self.port}/{self.dbname}"

    def params(self) -> dict:
        out = {"host": self.host, "port": self.port, "dbname": self.dbname, "user": self.user}
        if self.password:
            out["password"] = self.password
        return out

    def __repr__(self) -> str:
        return f"Target({self.host}:{self.port}/{self.dbname})"

    __str__ = __repr__


def check_db_url(url: Optional[str]) -> Target:
    """The target of a loopback *_test database URL; anything else is refused."""
    text = (url or "").strip()
    try:
        parsed = urlparse(text)
        port = parsed.port or 5432
        host = parsed.hostname or ""
    except ValueError:
        raise Refused("database URL could not be parsed") from None
    if parsed.scheme not in ("postgresql", "postgres"):
        raise Refused("database URL must start with postgresql://")
    if parsed.query or parsed.fragment or parsed.params or "?" in text or "#" in text:
        raise Refused("database URL must carry no options")
    if "," in parsed.netloc or parsed.netloc.count("@") > 1:
        raise Refused("database URL must name one host")
    if host == "localhost":
        host = "127.0.0.1"
    if host != "127.0.0.1":
        raise Refused("database host must be 127.0.0.1 or localhost")
    if port in REFUSED_PORTS:
        raise Refused(f"port {port} is a known tunnel or pooler port")
    dbname = parsed.path[1:] if parsed.path.startswith("/") else ""
    if not _DBNAME.match(dbname):
        raise Refused("database name must be lower-case and end in _test")
    return Target(host, port, dbname, unquote(parsed.username or "postgres"),
                  unquote(parsed.password or ""))


def check_connect_params(params: Mapping, target: Target) -> None:
    if any(params.get(k) for k in _REFUSED_PARAMS):
        raise Refused("hostaddr, service and passfile are not allowed")
    host = str(params.get("host") or "")
    try:
        port = int(params.get("port") or 5432)
    except ValueError:
        raise Refused("bad port") from None
    dbname = params.get("dbname") or params.get("database")
    if host != target.host or port != target.port or dbname != target.dbname:
        raise Refused("only the harness's local test database may be used")


def guard_psycopg(target: Target) -> None:
    """Wrap psycopg2.connect. Call before app.db_connect.install(), which wraps this."""
    import psycopg2
    import psycopg2.extensions

    real = psycopg2.connect

    def connect(dsn=None, connection_factory=None, cursor_factory=None, **kwargs):
        params = psycopg2.extensions.parse_dsn(dsn) if dsn else {}
        params.update(kwargs)
        check_connect_params(params, target)
        kwargs.setdefault("sslmode", "disable")
        return real(dsn, connection_factory=connection_factory,
                    cursor_factory=cursor_factory, **kwargs)

    psycopg2.connect = connect


def check_server_is_local(conn) -> None:
    """After connecting: the server itself must answer on loopback and not be managed."""
    with conn.cursor() as cur:
        cur.execute("SELECT host(inet_server_addr()), "
                    "EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('rdsadmin','rds_superuser'))")
        addr, managed = cur.fetchone()
    conn.rollback() if not conn.autocommit else None
    if managed:
        raise Refused("this is a managed (RDS/Lightsail) server, not a local one")
    if addr is None or not ipaddress.ip_address(addr).is_loopback:
        raise Refused("the database server is not on loopback")


# --- host --------------------------------------------------------------------------------------

PRODUCTION_MARKERS = (
    "/etc/systemd/system/aidjobs-backend.service",
    "/etc/systemd/system/aidjobs-crawler.service",
    "/var/lib/aidjobs",
    "/etc/pgbouncer/rds-global-bundle.pem",
    str(BACKEND / ".deploy-env"),
)
_PRODUCTION_HOSTNAME = re.compile(r"^ip-172-(2[6-9]|3[01])-", re.I)
_PRODUCTION_ROOT = "/home/ubuntu/AidJobs"


def check_host(hostname: Optional[str] = None, exists: Callable[[str], bool] = os.path.exists,
               environ: Optional[Mapping[str, str]] = None, here: Optional[str] = None) -> None:
    hostname = socket.gethostname() if hostname is None else hostname
    environ = os.environ if environ is None else environ
    here = str(Path(__file__).resolve()) if here is None else here
    for marker in PRODUCTION_MARKERS:
        if exists(marker):
            raise Refused(f"this looks like the production host ({marker} exists)")
    if _PRODUCTION_HOSTNAME.match(hostname or ""):
        raise Refused("this looks like the production host (Lightsail host name)")
    if here.replace("\\", "/").startswith(_PRODUCTION_ROOT + "/"):
        raise Refused("this is the production checkout")
    if (environ.get("AIDJOBS_DATA_DIR") or "").rstrip("/") == "/var/lib/aidjobs":
        raise Refused("AIDJOBS_DATA_DIR points at production's data directory")
    if (environ.get("INVOCATION_ID") and environ.get("AIDJOBS_PROCESS_ROLE")):
        raise Refused("running inside a systemd service with a process role")


# --- environment -------------------------------------------------------------------------------

_KEEP = frozenset({
    "PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
    "TMPDIR", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "LANG",
    "LC_ALL", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS", "USER", "USERNAME",
    "VIRTUAL_ENV", "LD_LIBRARY_PATH",
})


def base_environment(environ: Mapping[str, str]) -> dict:
    """Only what an operating system process needs; no application setting survives."""
    env = {k: v for k, v in environ.items() if k.upper() in _KEEP}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = "0"
    env["PYTHONUTF8"] = "1"
    env["PYTHON_DOTENV_DISABLED"] = "1"
    return env


def clean_environment(environ: Mapping[str, str], target: Target, data_dir: str) -> dict:
    env = base_environment(environ)
    env.update({
        "AIDJOBS_DB_URL": target.url,
        "AIDJOBS_DATA_DIR": str(data_dir),
        "AIDJOBS_PROCESS_ROLE": "web",
        "AIDJOBS_DISABLE_SCHEDULER": "true",
        "AIDJOBS_FRONTEND_ORIGIN": "",
        "AIDJOBS_GIT_SHA": "5ca1e7e5",  # lets the notified fingerprint survive a restart
        "AIDJOBS_PUBLIC_SITE_URL": "https://www.example.invalid",
        # Many requests in a row from one caller; the limiter itself still runs.
        "RATE_LIMIT_SEARCH": "1000000/minute",
        "RATE_LIMIT_WEBSITE": "1000000/minute",
    })
    return env


def apply_environment(env: Mapping[str, str]) -> None:
    os.environ.clear()
    os.environ.update(env)


def disable_dotenv() -> None:
    """Make python-dotenv a no-op. Call before any backend module is imported."""
    try:
        import dotenv
        import dotenv.main
    except ImportError:  # pragma: no cover
        return
    for module in (dotenv, dotenv.main):
        module.load_dotenv = lambda *a, **k: False
        module.dotenv_values = lambda *a, **k: {}
        module.find_dotenv = lambda *a, **k: ""


# --- data directory ----------------------------------------------------------------------------

DATA_PREFIX = "aidjobs-scale-"


def make_data_dir(parent: Optional[str] = None) -> str:
    return tempfile.mkdtemp(prefix=DATA_PREFIX, dir=parent)


def check_data_dir(path: str) -> None:
    p = Path(path)
    if not p.name.startswith(DATA_PREFIX) or str(path).startswith("/var/lib/aidjobs"):
        raise Refused("the data directory must be one the harness made")
    resolved = p.resolve()
    if resolved == REPO or REPO in resolved.parents:
        raise Refused("the data directory must be outside the repository")


def remove_data_dir(path: str) -> None:
    check_data_dir(path)
    shutil.rmtree(path, ignore_errors=True)


# --- network -----------------------------------------------------------------------------------

BLOCKED: list = []
_saved: dict = {}


def _is_loopback(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if host in ("localhost", None):
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


def _allow(host, what: str) -> None:
    if not _is_loopback(host):
        BLOCKED.append(f"{what} {host}")
        raise Refused(f"outbound network blocked ({what})")


def _addr_host(address):
    return address[0] if isinstance(address, tuple) else address


def block_network() -> None:
    if _saved:
        return
    s = socket.socket
    _saved.update(connect=s.connect, connect_ex=s.connect_ex, sendto=s.sendto,
                  getaddrinfo=socket.getaddrinfo, gethostbyname=socket.gethostbyname,
                  gethostbyname_ex=socket.gethostbyname_ex,
                  create_connection=socket.create_connection)

    def connect(self, address):
        _allow(_addr_host(address), "connect")
        return _saved["connect"](self, address)

    def connect_ex(self, address):
        _allow(_addr_host(address), "connect")
        return _saved["connect_ex"](self, address)

    def sendto(self, data, *rest):
        _allow(_addr_host(rest[-1]), "sendto")
        return _saved["sendto"](self, data, *rest)

    def getaddrinfo(host, *a, **k):
        _allow(host, "lookup")
        return _saved["getaddrinfo"](host, *a, **k)

    def gethostbyname(host):
        _allow(host, "lookup")
        return _saved["gethostbyname"](host)

    def gethostbyname_ex(host):
        _allow(host, "lookup")
        return _saved["gethostbyname_ex"](host)

    def create_connection(address, *a, **k):
        _allow(_addr_host(address), "connect")
        return _saved["create_connection"](address, *a, **k)

    s.connect, s.connect_ex, s.sendto = connect, connect_ex, sendto
    socket.getaddrinfo = getaddrinfo
    socket.gethostbyname = gethostbyname
    socket.gethostbyname_ex = gethostbyname_ex
    socket.create_connection = create_connection

    # Windows' proactor loop connects without socket.connect.
    try:
        from asyncio import windows_events
    except ImportError:
        return
    proactor = windows_events.IocpProactor
    _saved["iocp"] = proactor.connect

    def iocp_connect(self, conn, address):
        _allow(_addr_host(address), "connect")
        return _saved["iocp"](self, conn, address)

    proactor.connect = iocp_connect


def _unblock() -> None:
    s = socket.socket
    s.connect, s.connect_ex, s.sendto = _saved["connect"], _saved["connect_ex"], _saved["sendto"]
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "create_connection"):
        setattr(socket, name, _saved[name])
    if "iocp" in _saved:
        from asyncio import windows_events
        windows_events.IocpProactor.connect = _saved["iocp"]
    _saved.clear()


@contextlib.contextmanager
def network_blocked():
    """For the self-check only."""
    BLOCKED.clear()
    block_network()
    try:
        yield
    finally:
        _unblock()
        BLOCKED.clear()


# --- outbound application calls ----------------------------------------------------------------


def neutralise_outbound() -> dict:
    """Replace the revalidate hook and the search-engine notices with counters.

    The hook answers True, as production's website does, so the pass acknowledges its
    targets and the next pass starts from the same state as in production."""
    from app import catalogue_revalidate, search_indexing

    calls = {"revalidate": 0, "indexing": 0, "last_targets": None}

    def hook(*, targets=None, **_ignored):
        calls["revalidate"] += 1
        calls["last_targets"] = targets
        return True

    def notice(**_ignored):
        calls["indexing"] += 1
        return None

    catalogue_revalidate.notify_frontend_catalogue_revalidate = hook
    search_indexing.indexing_configured = lambda: False
    search_indexing._google_credentials_info = lambda: None
    search_indexing._indexnow_key = lambda: ""
    search_indexing._fetch_google_access_token = lambda *a, **k: None
    search_indexing._submit_indexnow = lambda *a, **k: None
    search_indexing.schedule_notify_after_finish = notice
    search_indexing.notify_job_url_changes = notice
    return calls
