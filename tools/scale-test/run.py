"""P-1 synthetic scale test. See README.md.

    python tools/scale-test/run.py --db postgresql://postgres@127.0.0.1:5432/aidjobs_scale_test
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import calibrate  # noqa: E402
import guard  # noqa: E402
import shape  # noqa: E402
import store  # noqa: E402

SNAPSHOT = "title_facts_cache.json.gz"
RESEEN = 20  # other jobs a changing crawl re-sees (production median: 21.5 jobs seen)
# Jobs changed before the pass the verdict judges: production's 99th percentile for one
# 5-minute window. Today one crawl alone reaches 34 changes at its 99th percentile and the
# daily expiry pass removed 40 jobs on 30 December 2026, so 37 is an ordinary design load
# at 25,000 jobs. The 7-day sample includes the false updates fixed on 29 December.
VERDICT_BATCH = shape.CHANGE_BATCH["p99"]


def say(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


class Runner:
    def __init__(self, args, target):
        import generator
        self.args, self.target = args, target
        self.work = Path(guard.make_data_dir())
        self.cat = generator.Catalogue(seed=args.seed)
        self.clock = store.new_clock()
        self.have = 0
        self.seq = 0
        self.kept = {}
        self.facts = self._facts_path()
        self.conn = store.connect(target)
        store.ensure_schema(self.conn, target)
        store.clear(self.conn)

    def _facts_path(self):
        if not self.args.facts_cache:
            return self.work / "facts.json.gz"
        # Reuse across runs only for the same generator, seed and facts rules.
        h = hashlib.sha256(str(self.args.seed).encode())
        files = [HERE / f for f in ("generator.py", "vocab.py", "shape.py")]
        for d in ("app", "core", "contracts"):
            files += sorted((guard.BACKEND / d).glob("*.py"))
        files.append(guard.BACKEND / "requirements.txt")  # facts depend on library versions
        for f in files:
            h.update(f.read_bytes())
        d = Path(self.args.facts_cache).resolve()  # workers run in another folder
        d.mkdir(parents=True, exist_ok=True)
        return d / f"facts-{h.hexdigest()[:16]}.json.gz"

    # --- processes ---------------------------------------------------------------------------

    def start(self, kind, data_dir, **spec):
        self.seq += 1
        stem = self.work / f"w{self.seq}-{kind}"
        spec.update(kind=kind, out=f"{stem}.out.json", seed=self.args.seed, clock=self.clock)
        Path(f"{stem}.json").write_text(json.dumps(spec), encoding="utf-8")
        log = open(f"{stem}.log", "w", encoding="utf-8")
        proc = subprocess.Popen([sys.executable, str(HERE / "worker.py"), f"{stem}.json"],
                                env=guard.clean_environment(os.environ, self.target, data_dir),
                                stdout=log, stderr=log, cwd=data_dir)
        return proc, log, stem

    def wait(self, handle):
        proc, log, stem = handle
        code = proc.wait()
        log.close()
        text = Path(f"{stem}.log").read_text(encoding="utf-8", errors="replace")
        with open(self.args.out / "workers.log", "a", encoding="utf-8") as fh:
            fh.write(f"--- {stem.name}\n{text}")
        if code:
            raise RuntimeError(f"{stem.name} failed:\n{text[-3000:]}")
        res = json.loads(Path(f"{stem}.out.json").read_text(encoding="utf-8"))
        if res.get("blocked"):
            raise RuntimeError(f"outbound calls were attempted: {res['blocked'][:5]}")
        return res

    def run(self, kind, data_dir, **spec):
        return self.wait(self.start(kind, data_dir, **spec))

    # --- facts -------------------------------------------------------------------------------

    def merge_facts(self, parts):
        have = {}
        if self.facts.exists():
            with gzip.open(self.facts, "rt", encoding="utf-8") as fh:
                have = json.load(fh)
        for p in parts:
            if Path(p).exists():
                for line in Path(p).read_text(encoding="utf-8").splitlines():
                    try:
                        i, d, f = json.loads(line)
                    except ValueError:
                        continue
                    have[i] = [d, f]
                Path(p).unlink()
        tmp = self.facts.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=3) as fh:
            json.dump(have, fh)
        os.replace(tmp, self.facts)

    def prepare(self, data_dir, focus):
        k = self.args.prepare_workers
        parts = [str(self.work / f"part{i}.jsonl") for i in range(k)]
        handles = [self.start("prepare", data_dir, focus=focus, facts=str(self.facts),
                              shard=i, shards=k, part=parts[i]) for i in range(k)]
        try:
            for h in handles:
                self.wait(h)
        finally:
            for proc, _, _ in handles:
                proc.wait()
            self.merge_facts(parts)
        self.run("snapshot", data_dir, facts=str(self.facts))

    # --- one size ----------------------------------------------------------------------------

    def groups(self, n, reps):
        a = self.args
        plan = {"typical": (calibrate.PRODUCTION["change_batch"], RESEEN, reps),
                "verdict": (a.batch or VERDICT_BATCH, RESEEN * 5, reps)}
        if n == max(a.sizes) and n >= 2000:
            plan["heavy"] = (shape.CHANGE_BATCH["max"], 120 * 2, min(reps, 2))
        out, k, avoid = {}, 0, set()
        for name, (size, reseen, count) in plan.items():
            out[name] = []
            for _ in range(count):
                b = self.cat.change_batch(n, k, size, reseen, avoid)
                avoid.update(b.pop("slots"))
                out[name].append(b)
                k += 1
        return out, {name: v[0] for name, v in plan.items()}

    def one(self, n, cold_rate):
        a = self.args
        say(f"{n} jobs: loading")
        t = time.perf_counter()
        store.load(self.conn, self.cat, n, self.clock, self.have)
        self.have = n
        sources = self.cat.sources(n)
        focus = str(self.work / f"focus{n}.json")
        Path(focus).write_text(json.dumps([[s["id"], s["sectors"], s["sdgs"]]
                                           for s in sources]), encoding="utf-8")
        res = {"n": n, "sources": len(sources), "load_s": time.perf_counter() - t,
               "table": store.counts(self.conn)}
        if res["table"]["open"] != n:
            raise RuntimeError(f"{res['table']['open']} open rows, expected {n}")
        data_dir = guard.make_data_dir(str(self.work))
        common = {"n": n, "focus": focus}

        if a.cold != "skip":
            budget = 0
            if a.cold == "sample" or a.cold == "auto" and (
                    cold_rate is None and n > 3000
                    or cold_rate and cold_rate * n > a.cold_budget):
                budget = a.cold_sample
            say(f"{n} jobs: cold restart" + (f" (sample of {budget:.0f} s)" if budget else ""))
            part = str(self.work / "cold.jsonl")
            res["cold"] = self.run("cold", data_dir, part=part, budget_s=budget, **common)
            self.merge_facts([part])
            for f in Path(data_dir).iterdir():
                f.unlink()

        say(f"{n} jobs: preparing saved facts")
        self.prepare(data_dir, focus)
        keep = self.work / "keep.gz"
        shutil.copy(Path(data_dir) / SNAPSHOT, keep)

        groups, res["batch_sizes"] = self.groups(n, a.repeats)
        self.kept[n] = (focus, groups)
        opts = dict(common, groups=groups, repeats=a.repeats, full_repeats=a.full_repeats,
                    queries=a.queries, query_repeats=a.query_repeats, cache=a.cache_entries)
        res["warm"] = []
        for _ in range(a.repeats - 1):
            res["warm"].append(self.run("warm", data_dir, **common))
        say(f"{n} jobs: passes with NULL digests, search and sitemap")
        res["null"] = self.run("measure", data_dir, serve=True, **opts)
        res["warm"].append({"pass": res["null"]["startup"], "ready_s": res["null"]["ready_s"]})

        say(f"{n} jobs: passes with backfilled digests")
        store.set_digests(self.conn, filled=True)
        shutil.copy(keep, Path(data_dir) / SNAPSHOT)
        res["filled"] = self.run("measure", data_dir, serve=False,
                                 **dict(opts, full_repeats=0, groups={
                                     k: v for k, v in groups.items() if k != "heavy"}))

        c = res.get("cold")
        if c and c["partial"]:
            warm = min(w["pass"]["s"] for w in res["warm"])
            c["per_job_s"] = c["facts_s"] / c["jobs_done"]
            c["estimate_s"] = c["setup_s"] + c["per_job_s"] * n + warm
        guard.remove_data_dir(data_dir)
        return res

    def recheck(self, n):
        """Measure the reference size again at the end, to show how far the machine drifted."""
        say(f"{n} jobs: measuring the reference again")
        store.load(self.conn, self.cat, n, self.clock, self.have)
        self.have = n
        focus, groups = self.kept[n]
        data_dir = guard.make_data_dir(str(self.work))
        self.run("snapshot", data_dir, facts=str(self.facts))
        res = self.run("measure", data_dir, serve=False, n=n, focus=focus,
                       groups={"typical": groups["typical"]}, repeats=3, full_repeats=0)
        guard.remove_data_dir(data_dir)
        return res

    def close(self):
        self.conn.close()
        guard.remove_data_dir(str(self.work))


# --- report ------------------------------------------------------------------------------------


def med(rows, key="s"):
    return calibrate.summary(r[key] for r in rows)["median"]


def best(rows, key="s"):
    return min(r[key] for r in rows)


def cold_seconds(r):
    c = r.get("cold")
    if not c:
        return None
    return c["estimate_s"] if c["partial"] else c["pass"]["s"]


def peak_of(r):
    """Highest peak. A partly filled search cache is scaled up to its 256 entries, and
    memory Windows trimmed from the working set is added back."""
    m = r["null"]
    c = m.get("cache")
    extra = m.get("trimmed_mb", 0.0)
    if c and 0 < c["entries"] < 256:
        extra += max(0.0, c["after_mb"] - c["before_mb"]) * (256 / c["entries"] - 1)
    return max(m["peak_mb"] + extra, r["filled"]["peak_mb"],
               (r.get("cold") or {}).get("peak_mb", 0))


def passes(r):
    """Every timed pass of one size."""
    out = [w["pass"] for w in r.get("warm", [])]
    for m in (r["null"], r["filled"]) if "null" in r else (r,):
        out += [m["startup"], *m["unchanged"], *m["full"]]
        out += [x for g in m["batches"].values() for x in g]
        if "full_after_cache" in m:
            out.append(m["full_after_cache"])
    c = r.get("cold")
    if c and not c["partial"]:
        out.append(c["pass"])
    return out


def speed_of(r):
    """Median probe of one size or process; None for results recorded without probes."""
    probes = [x["probe_s"] for x in passes(r) if x.get("probe_s")]
    return calibrate.summary(probes)["median"] if probes else None


def speed_factor(ref_probe, probe):
    """One probe is noisy: differences within 15% are left uncorrected."""
    if not ref_probe or not probe:
        return 1.0
    k = ref_probe / probe
    return 1.0 if 0.85 <= k <= 1.15 else k


def _scale(x, k):
    for key in ("s", "total_s", "facts_s"):
        x[key] *= k
    for key in ("stages", "stages_after"):
        if key in x:
            x[key] = {s: v * k for s, v in x[key].items()}


def at_one_speed(r, ref_probe):
    """A copy of one size's results with every time restated at the reference speed, using
    one factor for each measuring process."""
    raw = r
    r = json.loads(json.dumps(r))  # no shared dicts, so nothing is scaled twice
    for m in (r["null"], r["filled"]) if "null" in r else (r,):
        k = speed_factor(ref_probe, speed_of(m))
        for x in passes(m):
            _scale(x, k)
        m["digest_query_s"] *= k
        for name in ("search", "sitemap"):
            block = m.get(name)
            if not block:
                continue
            for key, v in block.items():
                if isinstance(v, dict):
                    block[key] = {s: x if s == "n" else x * k for s, x in v.items()}
                elif key.endswith("_ms"):
                    block[key] = v * k
    for w, was in zip(r.get("warm", []), raw.get("warm", [])):
        # The last entry is the startup pass of the "null" process.
        same = "null" in raw and was["pass"] == raw["null"]["startup"]
        k = speed_factor(ref_probe, speed_of(r["null"]) if same else w["pass"].get("probe_s"))
        _scale(w["pass"], k)
        w["ready_s"] *= k
    c = r.get("cold")
    if c:
        k = speed_factor(ref_probe, c.get("probe_s") or c.get("pass", {}).get("probe_s"))
        if c["partial"]:
            c["estimate_s"] *= k
        else:
            _scale(c["pass"], k)
    return r


def ordinary_peak(r, typical_only=False):
    """Peak over a warm restart and change-only passes. Production's own passes were of the
    typical size, so the reference leaves the larger batches out."""
    groups = r["null"]["batches"]
    rows = groups["typical"] if typical_only else [x for g in groups.values() for x in g]
    return max([r["null"]["startup"]["peak_mb"]] + [x["peak_mb"] for x in rows])


def evaluate(results, prod=calibrate.PRODUCTION, recheck=None, uncorrected=None):
    """`results` and `recheck` are already restated at one speed. `uncorrected` is the
    evaluation of the raw results, shown beside it."""
    by = {r["n"]: r for r in results}
    ref = by.get(prod["open_jobs"])
    if ref is None:
        return None
    pt = calibrate.production_times(prod)
    series = {"change": [x["s"] for x in ref["null"]["batches"]["typical"]],
              "unchanged": [x["s"] for x in ref["null"]["unchanged"]],
              "warm": [w["pass"]["s"] for w in ref["warm"]],
              "digest": [ref["null"]["digest_query_s"]]}
    if cold_seconds(ref):
        series["cold"] = [cold_seconds(ref)]
    local = {k: min(v) for k, v in series.items()}
    ratio = {k: calibrate.time_factor(pt[k], v) for k, v in local.items()}
    f_change = calibrate.change_factor(prod, series["change"], series["unchanged"],
                                       series["warm"])

    # Central estimate, for information: the facts part of a pass scales like the cold
    # restart, the rest like the unchanged and warm passes (median against median).
    mid = {k: pt[k] / calibrate.summary(v)["median"] for k, v in series.items()}
    c_facts = mid.get("cold", mid["change"])
    c_rest = (mid["unchanged"] + mid["warm"]) / 2

    def central(rows, key="s"):
        return calibrate.summary(x["facts_s"] * c_facts + (x[key] - x["facts_s"]) * c_rest
                                 for x in rows)["median"]

    base, ref_peak = ref["null"]["base_mb"], ordinary_peak(ref, typical_only=True)
    ref_worst = max(ref["null"]["peak_mb"], ref["filled"]["peak_mb"])
    out = {"production": pt, "local": local, "ratio": ratio, "change_factor": f_change,
           "central_factors": {"facts": c_facts, "rest": c_rest},
           "central_check_s": central(ref["null"]["batches"]["typical"]),
           "ref_peak_mb": ref_peak, "ref_worst_mb": ref_worst, "sizes": {}}
    if recheck:
        out["recheck"] = {"change_s": med(recheck["batches"]["typical"]),
                          "first_s": med(ref["null"]["batches"]["typical"]),
                          "warm_s": recheck["startup"]["s"],
                          "first_warm_s": med([w["pass"] for w in ref["warm"]])}
    for n, r in sorted(by.items()):
        peak = peak_of(r)
        mem = calibrate.project_memory(prod["memory_peak_mb"], base, ref_peak, peak)
        mem["like_for_like"] = calibrate.project_memory(
            prod["memory_peak_mb"], base, ref_worst, peak)["projected"]
        mem["ordinary"] = prod["memory_peak_mb"] + ordinary_peak(r) - ref_peak
        row = {"local_peak_mb": peak, "memory": mem,
               "warm_s": med([w["pass"] for w in r["warm"]]) * ratio["warm"]}
        if cold_seconds(r) and "cold" in ratio:
            row["cold_s"] = cold_seconds(r) * ratio["cold"]
        for case in ("null", "filled"):
            rows = r[case]["batches"]["verdict"]
            typical = r[case]["batches"]["typical"]
            row[case] = {"pass_s": med(rows) * f_change,
                         "total_s": med(rows, "total_s") * f_change,
                         "typical_s": med(typical) * f_change,
                         "central_s": central(rows),
                         "central_total_s": central(rows, "total_s"),
                         "central_typical_s": central(typical)}
            if "heavy" in r[case]["batches"]:
                row[case]["heavy_s"] = med(r[case]["batches"]["heavy"]) * f_change
                row[case]["heavy_central_s"] = central(r[case]["batches"]["heavy"])
            row[case]["verdict"] = calibrate.verdict(mem["projected"], row[case]["pass_s"])
        if uncorrected:
            row["null"]["uncorrected_s"] = uncorrected["sizes"][str(n)]["null"]["pass_s"]
        out["sizes"][str(n)] = row
    v = out["sizes"].get(str(calibrate.VERDICT_SIZE))
    if v:
        out["verdict"] = dict(v["null"]["verdict"], case="null")
    return out


def restated(doc):
    """The results at the speed the reference size (or the first size) ran at."""
    rs = doc["results"]
    ref = next((r for r in rs if r["n"] == calibrate.PRODUCTION["open_jobs"]), rs[0])
    probe = speed_of(ref)
    again = at_one_speed(doc["recheck"], probe) if doc.get("recheck") else None
    return probe, [at_one_speed(r, probe) for r in rs], again


def report(doc):
    probe, rs, _ = restated(doc)
    raw = {r["n"]: r for r in doc["results"]}
    ev = doc.get("evaluation")
    L = [f"# P-1 scale test results ({doc['started']})", "",
         f"Seed {doc['seed']}; {doc['machine']}; Python {doc['python']}; commit {doc['commit']}.",
         f"Memory measure: {rs[0]['null']['measure']}, decimal MB.",
         "Local times of a measuring process are restated at the machine speed of the"
         " calibration size when its speed differed by more than 15%.", "",
         "| Measure (local) | " + " | ".join(f"{r['n']:,}" for r in rs) + " |",
         "|---|" + "---:|" * len(rs)]

    def row(label, fn):
        cells = []
        for r in rs:
            try:
                cells.append(fn(r))
            except (KeyError, TypeError):
                cells.append("n/a")
        L.append(f"| {label} | " + " | ".join(cells) + " |")

    def bm(rows, key="s"):
        return f"{best(rows, key):.2f} / {med(rows, key):.2f}"

    def lat(s):
        return f"{s['median']:.0f} / {s['p95']:.0f}"

    row("Employers", lambda r: f"{r['sources']:,}")
    row("Machine slowness against the calibration size",
        lambda r: f"{speed_of(raw[r['n']]) / probe:.2f}")
    row("Landings", lambda r: f"{r['null']['landings']:,}")
    row("Warm restart pass, s (best / median)", lambda r: bm([w["pass"] for w in r["warm"]]))
    row("Warm restart, process start to ready, s (best)",
        lambda r: f"{best(r['warm'], 'ready_s'):.1f}")
    row("Cold restart pass, s", lambda r: f"{cold_seconds(r):.0f}" + (
        f" (extrapolated from {r['cold']['jobs_done']:,} jobs)" if r["cold"]["partial"] else ""))
    row("Full rebuild while serving, s (best / median)", lambda r: bm(r["null"]["full"]))
    row("Change batch for the verdict (jobs)", lambda r: str(r["batch_sizes"]["verdict"]))
    for case, name in (("null", "NULL digest"), ("filled", "backfilled")):
        row(f"Change-only pass, 3 jobs, {name}, s", lambda r: bm(r[case]["batches"]["typical"]))
        row(f"Change-only pass, verdict batch, {name}, s",
            lambda r: bm(r[case]["batches"]["verdict"]))
        row(f"Same incl. hook targets, {name}, s",
            lambda r: bm(r[case]["batches"]["verdict"], "total_s"))
        row(f"Of which computing facts, {name}, s (median)",
            lambda r: f"{med(r[case]['batches']['verdict'], 'facts_s'):.2f}")
        row(f"Change-only pass, 84 jobs, {name}, s", lambda r: bm(r[case]["batches"]["heavy"]))
        row(f"Unchanged pass, {name}, s", lambda r: bm(r[case]["unchanged"]))
        row(f"Digest query, {name}, s (best)", lambda r: f"{r[case]['digest_query_s']:.3f}")
    for stage, name in (("load", "load, incl. facts and saving"), ("save_facts", "saving facts"),
                        ("fingerprint", "fingerprint"), ("build", "build"),
                        ("targets", "refresh targets"), ("t_landings", "of which landings"),
                        ("t_home", "of which home page")):
        row(f"3-job pass stage: {name}, s (median)", lambda r: "{:.2f}".format(
            calibrate.summary(x["stages"][stage]
                              for x in r["null"]["batches"]["typical"])["median"]))
    row("3-job pass: refresh targets after the logged pass, s (median)",
        lambda r: "{:.2f}".format(calibrate.summary(
            x["stages_after"]["targets"]
            for x in r["null"]["batches"]["typical"])["median"]))
    row("Change-only pass, verdict batch, NULL digest, s (raw median)",
        lambda r: f"{med(raw[r['n']]['null']['batches']['verdict']):.2f}")
    row("Process before loading, MB", lambda r: f"{r['null']['base_mb']:.0f}")
    row("Process after warm restart, MB", lambda r: f"{r['null']['loaded_mb']:.0f}")
    row("Memory per job, KB", lambda r: "{:.1f}".format(
        (r["null"]["loaded_mb"] - r["null"]["base_mb"]) * 1000 / r["n"]))
    row("Peak during a warm restart, MB",
        lambda r: f"{max(w['pass']['peak_mb'] for w in r['warm']):.0f}")
    row("Peak during a change-only pass, MB", lambda r: "{:.0f}".format(
        max(x["peak_mb"] for g in r["null"]["batches"].values() for x in g)))
    row("Peak during a full rebuild, MB",
        lambda r: f"{max(x['peak_mb'] for x in r['null']['full']):.0f}")
    row("Peak during cold restart, MB", lambda r: f"{r['cold']['peak_mb']:.0f}" + (
        " (partial)" if r["cold"]["partial"] else ""))
    row("Search cache adds, MB (entries filled)", lambda r: "{:.0f} ({})".format(
        r["null"]["cache"]["after_mb"] - r["null"]["cache"]["before_mb"],
        r["null"]["cache"]["entries"]))
    row("Highest peak overall, MB", lambda r: f"{peak_of(r):.0f}")
    row("Working set trimmed by Windows, MB", lambda r: f"{r['null']['trimmed_mb']:.0f}")
    row("Search without facets, ms (median / p95)", lambda r: lat(r["null"]["search"]["search"]))
    row("Search with facets, ms", lambda r: lat(r["null"]["search"]["search_facets"]))
    row("Facet counting alone, ms", lambda r: lat(r["null"]["search"]["facets"]))
    row("Repeated search (cached), ms", lambda r: lat(r["null"]["search"]["cached"]))
    row("Home page search with facets, ms", lambda r: f"{r['null']['search']['home_ms']:.0f}")
    row("Sitemap build, s (best / median)", lambda r: "{best:.2f} / {median:.2f}".format(
        **r["null"]["sitemap"]["total_s"]))
    row("Sitemap files", lambda r: str(r["null"]["sitemap"]["files"]))
    if ev:
        L += ["", "## Calibration", "",
              "| Measure | Production median s | Local best s | Ratio |", "|---|---:|---:|---:|"]
        for k, v in ev["local"].items():
            L.append(f"| {k} | {ev['production'][k]:.3f} | {v:.3f} | {ev['ratio'][k]:.2f} |")
        cf = ev["central_factors"]
        L += ["", f"Factor for the verdict: {ev['change_factor']:.2f} (slowest production pass "
              f"over the fastest local one). Central estimate: facts x{cf['facts']:.2f}, rest "
              f"x{cf['rest']:.2f}; it gives {ev['central_check_s']:.2f} s for production's "
              f"typical pass ({ev['production']['change']:.2f} s measured)."]
        if "recheck" in ev:
            c = ev["recheck"]
            L += ["", f"Reference measured again at the end: 3-job pass {c['change_s']:.2f} s "
                  f"(first {c['first_s']:.2f}), warm restart {c['warm_s']:.2f} s "
                  f"(first {c['first_warm_s']:.2f})."]
        L += ["",
              "## Projection", "",
              "| Measure (projected) | " + " | ".join(f"{r['n']:,}" for r in rs) + " |",
              "|---|" + "---:|" * len(rs)]
        e = lambda r: ev["sizes"][str(r["n"])]  # noqa: E731
        row("Memory, additive, MB", lambda r: f"{e(r)['memory']['additive']:.0f}")
        row("Memory, scaled, MB", lambda r: f"{e(r)['memory']['scaled']:.0f}")
        row("Memory used for the verdict, MB", lambda r: f"{e(r)['memory']['projected']:.0f}")
        row("Memory if production had the same worst case, MB",
            lambda r: f"{e(r)['memory']['like_for_like']:.0f}")
        row("Memory in ordinary running, MB", lambda r: f"{e(r)['memory']['ordinary']:.0f}")
        row("Warm restart, s", lambda r: f"{e(r)['warm_s']:.1f}")
        row("Cold restart, s", lambda r: f"{e(r)['cold_s']:.0f}")
        for case, name in (("null", "NULL digest"), ("filled", "backfilled")):
            row(f"Change-only pass, {name}, s", lambda r: f"{e(r)[case]['pass_s']:.2f}")
            if case == "null":
                row(f"Change-only pass, {name}, uncorrected, s",
                    lambda r: f"{e(r)[case]['uncorrected_s']:.2f}")
            row(f"Same incl. hook targets, {name}, s", lambda r: f"{e(r)[case]['total_s']:.2f}")
            row(f"3-job pass, {name}, s", lambda r: f"{e(r)[case]['typical_s']:.2f}")
            row(f"84-job pass, {name}, s", lambda r: f"{e(r)[case]['heavy_s']:.2f}")
            row(f"Central estimate, {name}, s", lambda r: f"{e(r)[case]['central_s']:.2f}")
            row(f"Central estimate, 3 jobs, {name}, s",
                lambda r: f"{e(r)[case]['central_typical_s']:.2f}")
        row("Verdict at this size, NULL digest",
            lambda r: "PASS" if e(r)["null"]["verdict"]["passed"] else "FAIL")
        if "verdict" in ev:
            v = ev["verdict"]
            word = "PASS" if v["passed"] else "FAIL"
            L += ["", f"**Verdict at 25,000 jobs (NULL digests): {word}.** "
                  f"Memory {v['memory_mb']:.0f} MB (limit {v['memory_limit_mb']:.0f}); "
                  f"change-only pass {v['pass_s']:.2f} s (limit {v['pass_limit_s']:.0f})."]
        else:
            L += ["", f"No verdict: {calibrate.VERDICT_SIZE:,} jobs was not measured."]
    return "\n".join(L) + "\n"


def save(doc, out=None):
    if out:  # keep the raw measurements even if the report fails
        (out / "results.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    _, rs, again = restated(doc)
    doc["evaluation"] = evaluate(rs, recheck=again, uncorrected=evaluate(doc["results"]))
    if out:
        (out / "results.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
        (out / "results.md").write_text(report(doc), encoding="utf-8")


def commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short=8", "HEAD"], cwd=HERE,
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return "unknown"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--db", default=os.environ.get("SCALE_TEST_DB_URL"),
                   help="postgresql://user@127.0.0.1:5432/name_test (or SCALE_TEST_DB_URL)")
    p.add_argument("--sizes", default="3000,10000,25000")
    p.add_argument("--no-calibration", action="store_true", help="skip the run at 2,383 jobs")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--full-repeats", type=int, default=2)
    p.add_argument("--queries", type=int, default=40)
    p.add_argument("--query-repeats", type=int, default=2)
    p.add_argument("--cache-entries", type=int, default=256,
                   help="search cache entries to fill before the last full rebuild")
    p.add_argument("--batch", type=int, default=0, help="fixed verdict batch size")
    p.add_argument("--cold", choices=("auto", "full", "sample", "skip"), default="auto")
    p.add_argument("--cold-budget", type=float, default=1200,
                   help="auto: measure a full cold restart only if expected within this")
    p.add_argument("--cold-sample", type=float, default=120, help="seconds of a partial run")
    p.add_argument("--prepare-workers", type=int, default=max(1, min(6, (os.cpu_count() or 2) - 2)))
    p.add_argument("--facts-cache", help="folder that keeps computed facts between runs")
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--no-recheck", action="store_true",
                   help="do not measure the reference size again at the end")
    p.add_argument("--report", type=Path, help="only rebuild the report from a results.json")
    a = p.parse_args(argv)

    if a.report:
        doc = json.loads(a.report.read_text(encoding="utf-8"))
        save(doc)
        print(report(doc))
        return 0
    try:
        guard.check_host()
        target = guard.check_db_url(a.db)
    except guard.Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    guard.apply_environment(guard.base_environment(os.environ))
    guard.disable_dotenv()
    guard.block_network()
    guard.guard_psycopg(target)

    import generator
    a.seed = generator.DEFAULT_SEED if a.seed is None else a.seed
    a.sizes = sorted({int(s) for s in a.sizes.split(",")})
    if a.sizes[0] < 1000:
        p.error("sizes start at 1000")
    if a.repeats < 1 or a.full_repeats < 1 or a.queries < 4 or a.query_repeats < 1:
        p.error("repeats must be at least 1 and --queries at least 4")
    if a.cache_entries < 0 or a.batch < 0 or a.prepare_workers < 1:
        p.error("--cache-entries and --batch cannot be negative and --prepare-workers"
                " must be at least 1")
    sizes = sorted(set(a.sizes) | (set() if a.no_calibration else {shape.PROD_OPEN}))
    a.out = (a.out or Path(tempfile.gettempdir())
             / time.strftime("p1-results-%Y%m%d-%H%M%S")).resolve()
    a.out.mkdir(parents=True, exist_ok=True)

    doc = {"started": time.strftime("%Y-%m-%d %H:%M"), "seed": a.seed, "commit": commit(),
           "machine": f"{platform.system()} {platform.processor() or platform.machine()}, "
                      f"{os.cpu_count()} logical CPUs",
           "python": platform.python_version(), "production": calibrate.PRODUCTION,
           "options": {k: v for k, v in vars(a).items()
                       if k not in ("db", "out", "report", "facts_cache")},
           "results": []}
    try:
        runner = Runner(a, target)
    except guard.Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    rate = None
    try:
        for n in sizes:
            r = runner.one(n, rate)
            doc["results"].append(r)
            if cold_seconds(r):
                rate = cold_seconds(r) / n
            save(doc, a.out)
            say(f"{n} jobs: done")
        if shape.PROD_OPEN in sizes and sizes[-1] != shape.PROD_OPEN and not a.no_recheck:
            doc["recheck"] = runner.recheck(shape.PROD_OPEN)
            save(doc, a.out)
    finally:
        runner.close()
    print(report(doc))
    say(f"results in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
