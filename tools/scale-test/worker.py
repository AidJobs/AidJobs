"""One measurement process. Started by run.py with a JSON spec; never run by hand.

The process imports the real web application (apps/backend/main.py, role web) and drives the
real catalogue pass and the real HTTP routes in-process.
"""
from __future__ import annotations

import time

T0 = time.perf_counter()

import asyncio  # noqa: E402
import gc  # noqa: E402
import gzip  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
from collections import Counter  # noqa: E402
from pathlib import Path  # noqa: E402
from urllib.parse import urlencode  # noqa: E402

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import calibrate  # noqa: E402
import guard  # noqa: E402
import memory  # noqa: E402
import speed  # noqa: E402
import store  # noqa: E402

PAGE = 100  # apps/frontend/lib/site/loadJobs.ts PAGE_SIZE
SITEMAP_PAGE, SITEMAP_FILE = 5000, 10000  # apps/frontend/lib/site/loadSitemapJobs.ts


class Logs(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines, self.errors = [], []

    def emit(self, record):
        msg = record.getMessage()
        if record.levelno >= logging.ERROR:
            self.errors.append(msg)
        if msg.startswith(("[catalogue_", "[title_facts]")):
            self.lines.append(msg)
        if record.levelno >= logging.WARNING or msg.startswith("[catalogue_"):
            sys.stderr.write(self.format(record) + "\n")

    def take(self):
        out, self.lines = self.lines, []
        return out


def boot(spec):
    guard.check_host()
    target = guard.check_db_url(os.environ.get("AIDJOBS_DB_URL"))
    data_dir = os.environ.get("AIDJOBS_DATA_DIR", "")
    guard.check_data_dir(data_dir)
    guard.apply_environment(guard.clean_environment(os.environ, target, data_dir))
    guard.disable_dotenv()
    guard.block_network()
    guard.guard_psycopg(target)
    sys.path.insert(0, str(guard.BACKEND))
    os.chdir(guard.BACKEND)
    logs = Logs()
    logging.basicConfig(level=logging.INFO, handlers=[logs], force=True)
    return target, logs


def register_focus(path):
    """Every production employer has a focus profile; give the synthetic ones theirs."""
    from core import org_focus
    for sid, sectors, sdgs in json.loads(Path(path).read_text(encoding="utf-8")):
        org_focus._BY_SOURCE_ID[sid] = org_focus._p(
            *sectors, sdgs=tuple(sdgs), evidence="synthetic employer", source_id=sid)


def save(spec, result):
    result["blocked"] = list(guard.BLOCKED)
    Path(spec["out"]).write_text(json.dumps(result), encoding="utf-8")


# --- facts preparation (untimed) ---------------------------------------------------------------


def prepare_facts(spec, target):
    """Compute missing facts with the real function, one shard per process."""
    from app import catalogue_incremental as ci
    from app import title_facts_cache as tfc
    register_focus(spec["focus"])
    conn = store.connect(target)
    have = read_facts(spec["facts"])
    with conn.cursor() as cur:
        now = tfc._read_open_digests(cur)
    todo = [i for i in sorted(now) if have.get(i, [None])[0] != now[i]]
    todo = todo[spec["shard"]::spec["shards"]]
    del have
    snap = ci._Snapshot(conn)
    conn.autocommit = False
    with open(spec["part"], "a", encoding="utf-8") as fh:
        for k in range(0, len(todo), 100):
            for row in snap.facts_rows(todo[k:k + 100]):
                fh.write(json.dumps([row["id"], row["digest"], tfc._facts_from_open_row(row)],
                                    ensure_ascii=False) + "\n")
            fh.flush()
            conn.rollback()
    conn.close()
    save(spec, {"computed": len(todo)})


def read_facts(path):
    out = {}
    if Path(path).exists():
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            out = json.load(fh)
    return out


def write_snapshot(spec, target):
    """Write the saved-facts file a warm restart reads, holding exactly the open jobs."""
    from app import title_facts_cache as tfc
    conn = store.connect(target)
    have = read_facts(spec["facts"])
    with conn.cursor() as cur:
        now = tfc._read_open_digests(cur)
    conn.close()
    missing = [i for i in now if have.get(i, [None])[0] != now[i]]
    if missing:
        raise RuntimeError(f"{len(missing)} jobs have no prepared facts")
    tfc._write_snapshot(tfc._snapshot_path(), {i: have[i][1] for i in now}, now,
                        tfc._rules_version())
    save(spec, {"written": len(now)})


# --- the web process ---------------------------------------------------------------------------


class Web:
    def __init__(self, spec, target, logs):
        self.spec, self.target, self.logs = spec, target, logs
        t = time.perf_counter()
        import main
        self.app = main.app
        self.calls = guard.neutralise_outbound()
        from app import (
            catalogue_incremental,
            catalogue_rebuild,
            landings,
            public_search_index,
            title_facts_cache,
        )
        self.ci, self.cr, self.lm = catalogue_incremental, catalogue_rebuild, landings
        self.psi, self.tfc = public_search_index, title_facts_cache
        register_focus(spec["focus"])
        self.import_s = time.perf_counter() - t
        self.loop = asyncio.new_event_loop()
        self.last = {}
        real = self.cr._rebuild_pass_keep_previous_on_error

        def timed():
            self.stages = {}
            a, c = time.perf_counter(), time.process_time()
            ok = real()
            self.last = {"s": time.perf_counter() - a, "cpu_s": time.process_time() - c,
                         "ok": ok, "mode": self.ci.last_mode(), "stages": self.stages}
            self.stages = {}  # what follows is after the logged pass
            return ok

        self.cr._rebuild_pass_keep_previous_on_error = timed
        self.facts_s = 0.0
        facts = self.tfc._facts_from_open_row

        def timed_facts(row):
            a = time.perf_counter()
            try:
                return facts(row)
            finally:
                self.facts_s += time.perf_counter() - a

        self.tfc._facts_from_open_row = timed_facts
        from app import catalogue_targets
        self.targets = catalogue_targets
        self.stages = {}
        self._stage("load", self.ci.ChangePass, "load")
        self._stage("save_facts", self.tfc, "_persist_after_rebuild")
        self._stage("fingerprint", self.cr, "_fingerprint_or_none")
        self._stage("build", self.ci.ChangePass, "build")
        self._stage("publish", self.psi, "publish_index")
        self._stage("targets", catalogue_targets, "observe_memory")
        self._stage("t_landings", catalogue_targets, "landing_digests")
        self._stage("t_home", catalogue_targets, "home_digest")
        self.get("/api/healthz")
        gc.collect()
        self.base_mb = memory.now()

    def _stage(self, name, owner, attr):
        """Time one step of the pass, to show where its time goes."""
        real = getattr(owner, attr)

        def timed(*a, **k):
            t = time.perf_counter()
            try:
                return real(*a, **k)
            finally:
                self.stages[name] = self.stages.get(name, 0.0) + time.perf_counter() - t

        setattr(owner, attr, timed)

    # In-process ASGI call: routing, middleware, rate limiter and JSON encoding all run.
    def get(self, url):
        return self.loop.run_until_complete(self._get(url))

    async def _get(self, url):
        path, _, query = url.partition("?")
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                 "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
                 "root_path": "", "query_string": query.encode(),
                 "headers": [(b"host", b"127.0.0.1"), (b"accept", b"application/json")],
                 "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 80)}
        status, body, sent = [0], [], [False]
        done = asyncio.Event()

        async def receive():
            if not sent[0]:
                sent[0] = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await done.wait()
            return {"type": "http.disconnect"}

        async def send(msg):
            if msg["type"] == "http.response.start":
                status[0] = msg["status"]
            elif msg["type"] == "http.response.body":
                body.append(msg.get("body", b""))
                if not msg.get("more_body"):
                    done.set()

        await self.app(scope, receive, send)
        if status[0] != 200:
            raise RuntimeError(f"{path} answered {status[0]}")
        return b"".join(body)

    def _finish(self, total, peak, want_mode):
        lines = self.logs.take()
        r = dict(self.last, total_s=total, facts_s=self.facts_s, before_mb=peak.start,
                 peak_mb=peak.peak, after_mb=peak.end, stages_after=self.stages)
        self.facts_s, self.stages = 0.0, {}
        r["trimmed_mb"] = memory.trimmed()
        r["probe_s"] = (self.probe_before + speed.probe()) / 2
        for line in lines:
            m = re.search(r"(\d+) changed and (\d+) removed", line)
            if m:
                r["changed"], r["removed"] = int(m[1]), int(m[2])
            m = re.search(r"(\d+) facts rows read", line)
            if m:
                r["facts_read"] = int(m[1])
            if "catalogue unchanged" in line and "kept" in line:
                r["kept"] = True
        if r["ok"] is not True or self.logs.errors:
            raise RuntimeError(f"catalogue pass failed: {self.logs.errors[:3]}")
        if r["mode"] != want_mode:
            raise RuntimeError(f"pass ran in mode {r['mode']}, expected {want_mode}")
        if self.psi.index_size() != self.spec["n"]:
            raise RuntimeError(f"index holds {self.psi.index_size()} of {self.spec['n']} jobs")
        return r

    def startup(self):
        self.probe_before = speed.probe()
        with memory.Peak() as peak:
            t = time.perf_counter()
            self.cr.run_startup_pass()
            total = time.perf_counter() - t
        return self._finish(total, peak, "full")

    def scheduled(self, mode="incremental"):
        self.probe_before = speed.probe()
        self.cr._gen += 1
        self.cr._requests["changed"] = 1
        with memory.Peak() as peak:
            t = time.perf_counter()
            follow = self.cr._after_sleep(self.cr._gen)
            total = time.perf_counter() - t
        if follow is not None:
            raise RuntimeError("pass asked for a retry")
        return self._finish(total, peak, mode)

    def full_rebuild(self):
        """A full pass while the previous catalogue is still served. The old state is held
        until the pass ends, as when a changed rule forces a full rebuild."""
        held = self.ci._state
        self.ci._forget_state()
        self.cr._swapped = None
        r = self.scheduled("full")
        del held
        if r.get("facts_read"):
            raise RuntimeError("full rebuild recomputed facts")
        return r


# --- cold restart ------------------------------------------------------------------------------


def cold(spec, target, logs):
    web = Web(spec, target, logs)
    budget = spec.get("budget_s") or 0
    real = web.tfc._facts_from_open_row
    part = open(spec["part"], "a", encoding="utf-8")
    state = {"n": 0, "t": None, "c": None, "overhead": 0.0, "probes": [speed.probe()]}

    def counted(row):
        if state["t"] is None:
            state["t"], state["c"] = time.perf_counter(), time.process_time()
        facts = real(row)
        state["n"] += 1
        a = time.perf_counter()
        part.write(json.dumps([row["id"], row["digest"], facts], ensure_ascii=False) + "\n")
        if state["n"] % 100 == 0:
            state["probes"].append(speed.probe())
        state["overhead"] += time.perf_counter() - a
        spent = time.perf_counter() - state["t"] - state["overhead"]
        if budget and spent > budget and state["n"] >= 300 and state["n"] < spec["n"] * 0.8:
            part.close()
            save(spec, {"partial": True, "jobs_done": state["n"], "facts_s": spent,
                        "facts_cpu_s": time.process_time() - state["c"],
                        "setup_s": state["t"] - started, "import_s": web.import_s,
                        "probe_s": calibrate.summary(state["probes"])["median"],
                        "base_mb": web.base_mb, "peak_mb": memory.now()})
            os._exit(0)
        return facts

    web.tfc._facts_from_open_row = counted
    started = time.perf_counter()
    r = web.startup()
    part.close()
    r["s"] -= state["overhead"]
    r["total_s"] -= state["overhead"]
    r["probe_s"] = calibrate.summary(state["probes"])["median"]
    save(spec, {"partial": False, "jobs_done": state["n"], "pass": r,
                "import_s": web.import_s, "ready_s": time.perf_counter() - T0,
                "base_mb": web.base_mb, "peak_mb": r["peak_mb"]})


def warm(spec, target, logs):
    web = Web(spec, target, logs)
    r = web.startup()
    if r.get("facts_read"):
        raise RuntimeError("warm restart recomputed facts")
    save(spec, {"pass": r, "import_s": web.import_s, "ready_s": time.perf_counter() - T0,
                "base_mb": web.base_mb, "peak_mb": r["peak_mb"]})


# --- passes, search, sitemap -------------------------------------------------------------------


def run_batches(web, conn, groups, undos):
    """Apply the batches one after another, each followed by one pass. The caller undoes
    them after the later measurements, so that those do not recompute undone facts."""
    out = {}
    for name, batches in groups.items():
        rows = out[name] = []
        for b in batches:
            undos.append(store.apply_batch(conn, b, web.spec["clock"]))
            if b["expire"]:
                web.psi.drop_ids_or_schedule_rebuild(b["expire"])  # as a crawl signal does
            hooks = web.calls["revalidate"]
            r = web.scheduled()
            want = len(b["update"]) + len(b["insert"])
            if r.get("changed") != want or r.get("removed") != len(b["expire"]):
                raise RuntimeError(f"pass saw {r.get('changed')} changes, expected {want}")
            if web.calls["revalidate"] == hooks:
                raise RuntimeError("the revalidate hook was not called")
            t = web.calls["last_targets"] or {}
            r["hook"] = t.get("scope")
            r["hook_landings"] = len(t.get("landings") or [])
            r["reseen"] = len(b["reseen"])
            rows.append(r)
    return out


def queries(web, count, seed):
    """A fixed mix of what visitors ask: browse, free text, filters and both."""
    r = random.Random(seed)
    idx = web.psi.get_cached_index()
    top = lambda key, k: [v for v, _ in Counter(  # noqa: E731
        x for j in idx for x in key(j) if x).most_common(k)]
    words = top(lambda j: {w.lower() for w in web.psi._title_words(j["title"])}, 150)
    countries = top(lambda j: [j["country_filter_key"]], 30)
    orgs = top(lambda j: [j["org_name"]], 40)
    sectors = top(lambda j: j["facts"].get("sectors") or [], 10)
    contracts = top(lambda j: [j["facts"].get("contract")], 5)
    levels = top(lambda j: [j["facts"].get("level")], 5)
    filters = [("countries", countries), ("sectors", sectors), ("contract", contracts),
               ("level", levels), ("work", ["Remote"]),
               ("deadlines", ["soon", "month", "later", "none"]), ("orgs", orgs)]
    out = [{}, {"sort": "closing", "deadlines": ["soon"]}, {"sort": "closing"}]
    while len(out) < count:
        kind = len(out) % 4
        q = {}
        if kind == 0:
            q["q"] = r.choice(words)
        elif kind == 2:
            q["q"] = r.choice(words[:30])
        if kind in (1, 2, 3):
            for key, vals in r.sample(filters, 2 if kind == 3 else 1):
                q[key] = [r.choice(vals)]
        if q not in out:
            out.append(q)
    return out


_PARAM = {"countries": "country", "sectors": "sector", "deadlines": "deadline", "orgs": "org"}


def url_for(q, today, facets=True, page=1):
    p = [("size", PAGE), ("page", page), ("view", "card"), ("discovery", "true"),
         ("sort", q.get("sort", "recommended")), ("today", today)]
    for k, v in q.items():
        if k == "sort":
            continue
        for item in (v if isinstance(v, list) else [v]):
            p.append((_PARAM.get(k, k), item))
    if facets:
        p += [("facets", "true"), ("include_open_count", "true")]
    return "/api/search/query?" + urlencode(p)


def measure_search(web, count, repeats):
    """Best of `repeats` for each query, taken in rounds so one busy moment on the machine
    does not hit every repeat of the same query."""
    psi, today = web.psi, web.spec["clock"]["today"]
    qs = queries(web, count, web.spec["seed"])
    urls = [(url_for(q, today, False), url_for(q, today, True)) for q in qs]
    for u in urls[:4]:
        web.get(u[1])
    day = psi._server_today()
    prepared = []
    for q in qs:
        f = psi.DiscoveryFilters(today=today, include_facets=True, **q)
        prepared.append((f, [j for j in psi.get_cached_index()
                             if psi.is_open_for_visitor(j, visitor_today=f.today, server_today=day)
                             and psi.job_text_and_mentions_ok(j, f)]))
    series = {k: [float("inf")] * len(qs) for k in ("search", "search_facets", "facets", "cached")}

    def take(name, i, fn):
        t = time.perf_counter()
        fn()
        series[name][i] = min(series[name][i], (time.perf_counter() - t) * 1000)

    gc.collect()
    probes = []
    for _ in range(repeats):
        probes.append(speed.probe())
        for i, (plain, full) in enumerate(urls):
            f, rows = prepared[i]
            psi.clear_result_cache()
            take("search", i, lambda: web.get(plain))
            take("search_facets", i, lambda: web.get(full))
            take("cached", i, lambda: web.get(full))
            take("facets", i, lambda: psi.build_facets(rows, f, text_checked=True))
    psi.clear_result_cache()
    out = {k: calibrate.summary(v) for k, v in series.items()}
    out["probe_s"] = min(probes)
    out["home_ms"] = series["search_facets"][0]
    out["home_facets_ms"] = series["facets"][0]
    out["empty_text_queries"] = sum(1 for _, rows in prepared if not rows)
    return out


def fill_result_cache(web):
    """Fill the 256-entry answer cache, the most a long-running process can hold. Broad
    queries come first, so that most entries hold a full page."""
    today = web.spec["clock"]["today"]
    pages = max(1, web.spec["n"] // PAGE)
    asks = [({"sort": s}, p) for p in range(1, min(pages, 64) + 1)
            for s in ("recommended", "closing")]
    asks += [(q, 1) for q in queries(web, 260, web.spec["seed"] + 1)[3:]]
    gc.collect()
    before = memory.now()
    with memory.Peak() as peak:
        for q, p in asks[:min(web.psi.RESULT_CACHE_MAX, web.spec.get("cache", 256))]:
            f = web.psi.DiscoveryFilters(today=today, include_facets=True,
                                         include_open_count=True, **q)
            web.psi.query_discovery(f, page=p, size=PAGE, view="card")
    return {"entries": len(web.psi._result_cache), "before_mb": before,
            "after_mb": memory.now(), "peak_mb": peak.peak}


def build_sitemap(web):
    from xml.sax.saxutils import escape

    from app.job_url import job_path
    site = "https://www.example.invalid"

    def feed(offset, limit):
        return json.loads(web.get(f"/api/sitemap/jobs?offset={offset}&limit={limit}"))["data"]

    def doc(urls):
        return ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns='
                '"http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(
                    f"<url><loc>{escape(site + u)}</loc></url>" for u in urls) + "</urlset>")

    t = time.perf_counter()
    total = feed(0, 1)["total"]
    landings = json.loads(web.get("/api/public/landings"))["data"]["items"]
    files = [doc([e["path"] for e in landings if e["indexable"]])]
    fetch = time.perf_counter() - t
    seen = 0
    for start in range(0, total, SITEMAP_FILE):
        t = time.perf_counter()
        items, off, stop = [], start, min(start + SITEMAP_FILE, total)
        while off < stop:
            page = feed(off, min(SITEMAP_PAGE, start + SITEMAP_FILE - off))
            items += page["items"]
            off += len(page["items"])
        fetch += time.perf_counter() - t
        seen += len(items)
        files.append(doc([job_path(i["title"], i["id"]) for i in items]))
    if seen != total:
        raise RuntimeError("sitemap incomplete")
    return fetch, len(files), sum(map(len, files))


def measure_sitemap(web, repeats):
    totals, fetches = [], []
    probe = speed.probe()
    for _ in range(repeats):
        web.psi._sitemap_cache = None  # as after every swap
        t = time.perf_counter()
        fetch, files, size = build_sitemap(web)
        totals.append(time.perf_counter() - t)
        fetches.append(fetch)
    return {"total_s": calibrate.summary(totals), "feed_s": calibrate.summary(fetches),
            "probe_s": probe,

            "files": files, "xml_mb": size / 1e6}


def facts_mix(web):
    F = list(web.tfc._cache.values())
    n = len(F)
    with gzip.open(web.tfc._snapshot_path()) as fh:
        raw = len(fh.read())
    out = {"json_bytes_per_job": round(raw / n)}
    for k in ("contract", "level", "openTo", "modality", "sector_provenance", "rolling"):
        out[k] = dict(Counter(str(f.get(k) or "none") if k != "rolling" else str(f.get(k))
                              for f in F).most_common())
    for k in ("sectors", "functions", "roles"):
        out[k] = dict(Counter(x for f in F for x in f.get(k) or []).most_common())
    out["avg"] = {k: round(sum(len(f.get(k) or []) for f in F) / n, 2)
                  for k in ("sectors", "sdgs", "functions", "roles", "sector_job", "sector_org")}
    return out


def measure(spec, target, logs):
    web = Web(spec, target, logs)
    res = {"base_mb": web.base_mb, "import_s": web.import_s, "measure": memory.MEASURE}
    peaks = []
    res["startup"] = web.startup()
    res["ready_s"] = time.perf_counter() - T0
    if res["startup"].get("facts_read"):
        raise RuntimeError("warm restart recomputed facts")
    gc.collect()
    res["loaded_mb"] = memory.now()
    res["trimmed_mb"] = memory.trimmed()
    res["landings"] = len(web.lm.get_cached_catalog())
    conn = store.connect(target)
    res["digest_query_s"] = store.digest_query_seconds(conn, web.ci.digest_rows_sql())
    res["unchanged"] = [web.scheduled() for _ in range(min(spec["repeats"], 3))]
    undos = []
    try:
        res["batches"] = run_batches(web, conn, spec["groups"], undos)
        save(spec, res)  # kept in case a later phase is cut short
        measure_after(web, spec, res, peaks)
    finally:
        for undo in reversed(undos):
            store.undo_batch(conn, undo)
        conn.close()
    save(spec, res)


def measure_after(web, spec, res, peaks):
    peaks += [res["startup"]["peak_mb"]] + [x["peak_mb"] for g in res["batches"].values()
                                            for x in g]
    res["after_changes_mb"] = memory.now()
    res["full"] = [web.full_rebuild() for _ in range(spec["full_repeats"])]
    peaks += [x["peak_mb"] for x in res["full"]]
    if spec.get("serve"):
        with memory.Peak() as serving:
            res["search"] = measure_search(web, spec["queries"], spec["query_repeats"])
            res["sitemap"] = measure_sitemap(web, min(spec["repeats"], 3))
        peaks.append(serving.peak)
        res["peak_before_cache_mb"] = max(peaks)
        res["cache"] = fill_result_cache(web)
        res["full_after_cache"] = web.full_rebuild()
        peaks += [res["cache"]["peak_mb"], res["full_after_cache"]["peak_mb"]]
    # Importing the application has a brief spike of its own, left out here.
    res["peak_mb"] = max(peaks)
    res["trimmed_mb"] = max([res["trimmed_mb"], memory.trimmed()] + [
        x["trimmed_mb"] for x in res["full"]] + [
        x["trimmed_mb"] for g in res["batches"].values() for x in g])
    res["hooks"] = web.calls["revalidate"]
    if spec.get("serve"):
        res["facts"] = facts_mix(web)
        web.psi.clear_result_cache()
        st = web.ci._state
        res["breakdown_mb"] = {k: round(v / 1e6, 2) for k, v in memory.deep_size({
            "title facts": [web.tfc._cache, web.tfc._digests],
            "search index": web.psi._index,
            "landings": web.lm._catalog,
            "loaded rows": st.jobs,
            "change-only state": [st.keys, st.derived],
            "refresh targets": web.targets._last,
        }).items()}


def main():
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    target, logs = boot(spec)
    kind = spec["kind"]
    if kind == "prepare":
        prepare_facts(spec, target)
    elif kind == "snapshot":
        write_snapshot(spec, target)
    else:
        {"cold": cold, "warm": warm, "measure": measure}[kind](spec, target, logs)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
