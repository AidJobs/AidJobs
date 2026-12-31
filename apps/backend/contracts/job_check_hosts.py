"""Per-host state of the per-job confirmation run: refusal streaks and held-back jobs.

Stored in job_check_days.hosts. Each finished day carries forward whatever is still live,
so the next run reads only the latest finished day of its own mode.

{host: {"system", "fixed", "fetched", "ok", "refused", "network", "streak",
        "listing": {source_id: {"streak", "since"}},
        "held_back": {job_id: {"days", "confirmed"}},
        "locks": {source_id: {"outcome", "checked_at", "refused_at"}}}}
"""
from __future__ import annotations

from collections import Counter

from contracts import job_check
from contracts import job_check_rules as rules


class Hosts:
    def __init__(self, prior: dict, today: dict | None = None):
        self.prior = prior or {}
        self.today: dict[str, dict] = {}
        for host, entry in (today or {}).items():
            # Fetches and locks survive a restart; the rest is recomputed.
            kept = {k: entry[k] for k in ("system", "fixed", "locks", "extra_refused")
                    if k in entry}
            self.today[host] = kept
        self.probed: set[str] = set()
        self.probe_errors: Counter = Counter()
        self.listing_today: dict[str, tuple[str, int]] = {}
        self.held_today: dict[str, tuple[str, dict]] = {}
        self.reset: set[str] = set()

    def entry(self, host, plan=None) -> dict:
        e = self.today.setdefault(host, {})
        if plan is not None:
            e["system"] = plan.system
            e["fixed"] = bool(plan.fixed_limit)
        elif "system" not in e and host in self.prior:
            e["system"] = self.prior[host].get("system")
            e["fixed"] = bool(self.prior[host].get("fixed"))
        return e

    def note(self, host, outcome, fetched, plan=None) -> None:
        e = self.entry(host, plan)
        if rules.attempted(outcome, fetched):
            e["fetched"] = e.get("fetched", 0) + 1
        key = {job_check.FETCHED: "ok", job_check.REFUSED: "refused",
               job_check.NETWORK: "network"}.get(outcome)
        if key:
            e[key] = e.get(key, 0) + 1
        if outcome == job_check.ERROR:
            self.probe_errors[host] += 1  # concerns one job: the next one probes
        else:
            self.probed.add(host)

    def prior_streak(self, host) -> int:
        return int((self.prior.get(host) or {}).get("streak") or 0)

    def listing_prior(self, host, source) -> int:
        found = ((self.prior.get(host) or {}).get("listing") or {}).get(source.id)
        if not found:
            return 0
        since = rules.parse(found.get("since"))
        if source.read_at is not None and since is not None and source.read_at > since:
            return 0
        return int(found.get("streak") or 0)

    def streak(self, host, source) -> int:
        return max(self.prior_streak(host), self.listing_prior(host, source))

    def note_listing(self, host, source, plan) -> int:
        self.entry(host, plan)
        n = self.streak(host, source) + 1
        self.listing_today[source.id] = (host, n)
        return n

    def refused_today(self, host) -> bool:
        return bool((self.today.get(host) or {}).get("refused"))

    def used(self, host) -> int:
        return int((self.today.get(host) or {}).get("fetched") or 0)

    def probe_failed(self, host) -> bool:
        if (self.today.get(host) or {}).get("ok"):
            return False
        return host in self.probed or self.probe_errors[host] >= rules.PROBE_ERRORS

    def hold_back(self, item) -> int:
        host, job = item.plan.host, item.job
        self.entry(host, item.plan)
        mark = rules.iso(job.effective)
        found = ((self.prior.get(host) or {}).get("held_back") or {}).get(job.id) or {}
        days = (int(found.get("days") or 0) if found.get("confirmed") == mark else 0) + 1
        self.held_today[job.id] = (host, {"days": days, "confirmed": mark})
        return days

    def lock(self, item) -> dict:
        return self.entry(item.plan.host, item.plan).setdefault("locks", {}).setdefault(
            item.job.source_id, {})

    def finish(self, jobs, sources) -> dict:
        """Today's record with the state carried to the next run."""
        by_id = {j.id: j for j in jobs}
        for host in self.prior:
            self.entry(host)
        out = {}
        for host, e in self.today.items():
            prior = self.prior.get(host) or {}
            clean = bool(e.get("ok")) and not e.get("refused")
            streak = self.prior_streak(host)
            if e.get("refused"):
                streak += 1
            elif clean:
                streak = 0
            listing = {}
            for sid, found in (prior.get("listing") or {}).items():
                src = sources.get(sid)
                if src is not None and not clean and self.listing_prior(host, src):
                    listing[sid] = found
            for sid, (h, n) in self.listing_today.items():
                if h == host:
                    since = (prior.get("listing") or {}).get(sid, {}).get("since")
                    if not self.listing_prior(host, sources[sid]):
                        since = rules.iso(sources[sid].attempt_at)
                    listing[sid] = {"streak": n, "since": since}
            held = {}
            for jid, found in (prior.get("held_back") or {}).items():
                job = by_id.get(jid)
                if (job is not None and jid not in self.reset
                        and found.get("confirmed") == rules.iso(job.effective)):
                    held[jid] = found
            for jid, (h, found) in self.held_today.items():
                if h == host:
                    held[jid] = found
            record = {k: v for k, v in e.items() if k not in ("streak", "listing", "held_back")}
            record["streak"] = streak
            if listing:
                record["listing"] = listing
            if held:
                record["held_back"] = held
            active = any(record.get(k) for k in ("fetched", "refused", "locks",
                                                 "extra_refused"))
            if active or streak or listing or held or host not in self.prior:
                out[host] = record
        return out
