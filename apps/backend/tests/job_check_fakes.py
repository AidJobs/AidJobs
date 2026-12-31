"""A stand-in classifier for the per-job run's tests, independent of the real one.

Addresses look like https://<host>/<system>/<key>. The system comes from the path.
"""
import threading
from datetime import timedelta
from urllib.parse import urlsplit

from contracts import job_check

FIXED = {"sites": 3, "workday": 10}
UNVALIDATED = {"other", "icims", "un"}
GROUPS = {}  # system -> shared budget group; empty unless a test sets it


def url(host, system, key):
    return f"https://{host}/{system}/{key}"


def _parts(address):
    parts = urlsplit(address or "")
    bits = [b for b in parts.path.split("/") if b]
    system = bits[0] if bits else "other"
    return (parts.hostname or "").lower(), system, (bits[1] if len(bits) > 1 else None)


def system_for(careers_url, apply_url=""):
    return _parts(apply_url or careers_url)[1]


def plan_check(target):
    host, system, _key = _parts(target.apply_url)
    return job_check.CheckPlan(
        system=system, validated=system not in UNVALIDATED, fetch=system != "un",
        url=target.apply_url, host=host, group=GROUPS.get(system), fixed_limit=FIXED.get(system),
        needs_lock=system == "sites",
    )


def _r(verdict, outcome, reason, link_status, fetched, status=None):
    return job_check.CheckResult(verdict=verdict, outcome=outcome, reason=reason,
                                 link_status=link_status, fetched=fetched, status=status)


def no_fetch_result(plan):
    return _r("unknown", "no_fetch", "no_fetch_system", "inconclusive", False)


def superseded_result():
    return _r("closed", "no_fetch", "superseded", "soft_404", False)


def employer_job_id(system, apply_url):
    return _parts(apply_url)[2] if system in ("lever", "un") else None


def find_superseded(system, target, others, *, now):
    key = employer_job_id(system, target.apply_url)
    if key is None:
        return None
    for other in others:
        if (other.job_id != target.job_id and other.last_seen_at > target.last_seen_at
                and other.last_seen_at >= now - timedelta(days=7)
                and employer_job_id(system, other.apply_url) == key):
            return other.job_id
    return None


def install(monkeypatch):
    for fn in (system_for, plan_check, no_fetch_result, superseded_result, employer_job_id,
               find_superseded):
        monkeypatch.setattr(job_check, fn.__name__, fn)


def result(kind):
    R = _r
    return {
        "open": R("open", "fetched", "title", "ok", True, 200),
        "closed": R("closed", "fetched", "http_gone", "hard_404", True, 404),
        "unknown": R("unknown", "fetched", "no_evidence", "inconclusive", True, 200),
        "refused": R("unknown", "refused", "http_429", "inconclusive", True, 429),
        "network": R("unknown", "network", "robots_unreachable", "inconclusive", True),
        "network_unfetched": R("unknown", "network", "robots_unreachable", "inconclusive",
                               False),
        "own_limit": R("unknown", "own_limit", "host_busy", "inconclusive", False),
        "group_budget": R("unknown", "own_limit", "group_budget", "inconclusive", False),
        "internal_error": R("unknown", "error", "internal_error", "inconclusive", False),
        "error": R("unknown", "error", "robots_forbids", "inconclusive", False),
    }[kind]


class Checker:
    """Answers by job id, then through `fallback`, then with `default`."""

    def __init__(self, default="unknown"):
        self.default = default
        self.answers = {}
        self.calls = []
        self.targets = []
        self.hook = None
        self.fallback = None
        self.active = 0
        self.most = 0
        self._lock = threading.Lock()

    def __call__(self, target, session, *, plan=None):
        with self._lock:
            self.active += 1
            self.most = max(self.most, self.active)
        try:
            self.calls.append(target.job_id)
            self.targets.append(target)
            if self.hook:
                self.hook(target)
            kind = self.answers.get(target.job_id)
            if kind is None and self.fallback:
                kind = self.fallback(target)
            kind = kind or self.default
            if isinstance(kind, BaseException):
                raise kind
            return result(kind)
        finally:
            with self._lock:
                self.active -= 1


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now = self.now + timedelta(**kw)
