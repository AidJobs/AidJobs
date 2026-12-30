"""Self-check of the P-1 scale-test harness: generator determinism and shape, safety guards.

Run by hand:  python tools/scale-test/selfcheck.py
Needs no database and makes no network call. The file is deliberately not named test_*.py:
apps/backend/tests/test_ci_test_lists.py requires every such file to be run by CI.
"""
from __future__ import annotations

import importlib
import os
import socket
import statistics
import sys
import tempfile
import traceback
import zlib
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


def mod(name):
    return importlib.import_module(name)


def refused(fn, *args, **kwargs):
    guard = mod("guard")
    try:
        fn(*args, **kwargs)
    except guard.Refused:
        return
    raise AssertionError(f"{fn.__name__}{args!r} was not refused")


_SAMPLE = {}


def sample(n=2383):
    if n not in _SAMPLE:
        gen = mod("generator")
        _SAMPLE[n] = gen.Catalogue(seed=gen.DEFAULT_SEED)
        _SAMPLE[("jobs", n)] = list(_SAMPLE[n].jobs(n))
    return _SAMPLE[n], _SAMPLE[("jobs", n)]


def share(jobs, pred):
    return sum(1 for j in jobs if pred(j)) / len(jobs)


def near(value, target, tol, what):
    assert abs(value - target) <= tol, f"{what}: {value:.3f} not within {tol} of {target}"


# --- generator ---------------------------------------------------------------------------------


@check
def same_seed_gives_same_jobs():
    gen = mod("generator")
    a = list(gen.Catalogue(seed=7).jobs(200))
    b = list(gen.Catalogue(seed=7).jobs(200))
    c = list(gen.Catalogue(seed=8).jobs(200))
    assert a == b
    assert [j["title"] for j in a] != [j["title"] for j in c]


@check
def smaller_catalogue_is_a_prefix_of_a_larger_one():
    gen = mod("generator")
    small = list(gen.Catalogue(seed=gen.DEFAULT_SEED).jobs(150))
    _, big = sample()
    assert small == big[:150]


@check
def ids_and_urls_are_unique_and_fake():
    _, jobs = sample()
    assert len({j["id"] for j in jobs}) == len(jobs)
    assert len({j["apply_url"] for j in jobs}) == len(jobs)
    assert all(".example" in j["apply_url"] for j in jobs)


@check
def description_lengths_follow_production():
    shape = mod("shape")
    _, jobs = sample()
    lengths = [len(j["description"] or "") for j in jobs]
    near(share(jobs, lambda j: not j["description"]), shape.DESC_EMPTY, 0.03, "empty share")
    near(statistics.mean(lengths), shape.DESC_MEAN, 0.1 * shape.DESC_MEAN, "mean length")
    near(statistics.median(lengths), shape.DESC_MEDIAN, 0.12 * shape.DESC_MEDIAN, "median")
    assert max(lengths) <= shape.DESC_QUANTILES[-1][1]


@check
def text_is_varied_and_not_over_compressible():
    shape = mod("shape")
    _, jobs = sample()
    long = [j["description"] for j in jobs if len(j["description"] or "") > 1000][:150]
    ratio = statistics.mean(len(zlib.compress(d.encode(), 6)) / len(d.encode()) for d in long)
    near(ratio, shape.TEXT_ZLIB_RATIO, 0.08, "zlib ratio")
    texts = [j["description"] for j in jobs if j["description"]]
    assert len(set(texts)) == len(texts)
    titles = [j["title"] for j in jobs]
    assert len(set(titles)) / len(titles) >= shape.TITLE_DISTINCT - 0.08
    near(statistics.mean(map(len, titles)), shape.TITLE_MEAN, 0.15 * shape.TITLE_MEAN, "title")
    vocab = {w.lower() for t in titles for w in t.split()}
    assert len(vocab) > 1000, f"title vocabulary too small: {len(vocab)}"


@check
def equal_strings_are_separate_objects():
    _, jobs = sample()
    seen = {}
    for j in jobs:
        for key in ("org_name", "location_raw", "title"):
            value = j[key]
            if not value or len(value) < 2:
                continue
            assert id(value) not in seen, f"{key} object shared between jobs"
            seen[id(value)] = value


@check
def sources_follow_production():
    shape = mod("shape")
    _, jobs = sample()
    sizes = Counter(j["source_id"] for j in jobs)
    near(len(sizes), shape.PROD_SOURCES, 0.1 * shape.PROD_SOURCES, "sources")
    assert sorted(sizes.values(), reverse=True) == sorted(shape.SOURCE_SIZES, reverse=True)
    gen = mod("generator")
    big = Counter(s for s in gen.Catalogue(seed=gen.DEFAULT_SEED).source_of_each(25000))
    assert len(big) >= 1000, "25,000 jobs should come from 1,000+ sources"


@check
def countries_and_deadlines_follow_production():
    shape = mod("shape")
    _, jobs = sample()
    total = sum(c for _, c in shape.COUNTRIES)
    want = dict(shape.COUNTRIES)
    near(share(jobs, lambda j: j["country_iso"] == "US"), want["US"] / total, 0.05, "US")
    near(share(jobs, lambda j: not j["country_iso"]), want[""] / total, 0.04, "no country")
    assert len({j["country_iso"] for j in jobs}) >= 80
    near(share(jobs, lambda j: j["deadline_days"] is not None), shape.DEADLINE_SHARE, 0.05,
         "deadline share")
    near(share(jobs, lambda j: j["is_remote"]), shape.REMOTE_SHARE, 0.05, "remote share")
    assert all(j["country_iso"] == "US" for j in jobs if j["us_state"])


@check
def change_batches_are_deterministic_and_keep_the_size():
    gen = mod("generator")
    cat, _ = sample()
    a = cat.change_batch(2383, 0, 10)
    b = gen.Catalogue(seed=gen.DEFAULT_SEED).change_batch(2383, 0, 10)
    assert a == b
    assert len(a["update"]) + len(a["insert"]) + len(a["expire"]) == 10
    assert len(a["insert"]) == len(a["expire"])
    assert cat.change_batch(2383, 1, 10) != a


# --- safety ------------------------------------------------------------------------------------


@check
def only_loopback_test_databases_are_accepted():
    g = mod("guard")
    t = g.check_db_url("postgresql://postgres@127.0.0.1:5432/aidjobs_scale_test")
    assert (t.host, t.port, t.dbname) == ("127.0.0.1", 5432, "aidjobs_scale_test")
    assert g.check_db_url("postgresql://postgres@localhost/aidjobs_scale_test").host == "127.0.0.1"
    for bad in (
        "",
        "postgresql://u@db.example.com:5432/x_test",
        "postgresql://u@10.0.0.5:5432/x_test",
        "postgresql://u@127.0.0.1.example.com/x_test",
        "postgresql://u@127.0.0.1,db.example.com/x_test",
        "postgresql://u@127.0.0.1/x_test?host=db.example.com",
        "postgresql://u@127.0.0.1/x_test?hostaddr=10.0.0.5",
        "postgresql://u@127.0.0.1/aidjobs",
        "postgresql://u@127.0.0.1/postgres",
        "postgresql://u@127.0.0.1:6432/x_test",
        "postgresql://u@127.0.0.1:15432/x_test",
        "postgresql://u@127.0.0.1/x_test;drop",
        "mysql://u@127.0.0.1/x_test",
        "host=127.0.0.1 dbname=x_test",
    ):
        refused(g.check_db_url, bad)


@check
def connect_arguments_must_match_the_target():
    g = mod("guard")
    t = g.check_db_url("postgresql://postgres@127.0.0.1:5432/aidjobs_scale_test")
    g.check_connect_params({"host": "127.0.0.1", "port": 5432, "database": t.dbname}, t)
    refused(g.check_connect_params, {"host": "10.1.1.1", "port": 5432, "dbname": t.dbname}, t)
    refused(g.check_connect_params, {"host": "127.0.0.1", "port": 5432, "dbname": "other"}, t)
    refused(g.check_connect_params,
            {"host": "127.0.0.1", "hostaddr": "10.1.1.1", "dbname": t.dbname}, t)
    refused(g.check_connect_params, {"service": "prod"}, t)
    refused(g.check_connect_params, {}, t)


class FakeDb:
    """Answers the ownership queries of store.py and records every statement."""

    def __init__(self, marked, foreign=0):
        self.marked, self.foreign, self.sql, self.row = marked, foreign, [], None

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.sql.append(sql)
        if "to_regclass('public.jobs')" in sql:
            self.row = ("jobs",)
        elif "to_regclass" in sql:
            self.row = ("scale_test_owner" if self.marked else None,)
        elif "pg_trigger" in sql:
            self.row = (True,)
        else:
            self.row = (self.foreign,)

    def fetchone(self):
        return self.row


@check
def only_databases_the_harness_built_are_used():
    g, store = mod("guard"), mod("store")
    t = g.check_db_url("postgresql://postgres@127.0.0.1:5432/aidjobs_scale_test")
    other = FakeDb(marked=False)  # right schema, no jobs or sources, maybe other rows
    refused(store.ensure_schema, other, t)
    refused(store.clear, other)
    assert all(s.startswith("SELECT") for s in other.sql)
    refused(store.clear, FakeDb(marked=True, foreign=1))
    own = FakeDb(marked=True)
    store.ensure_schema(own, t)
    store.clear(own)
    assert any(s.startswith("DELETE") for s in own.sql)


@check
def production_host_is_refused():
    g = mod("guard")
    g.check_host(hostname="laptop", exists=lambda p: False, environ={}, here="/home/me/repo")
    for marker in g.PRODUCTION_MARKERS:
        refused(g.check_host, hostname="laptop", exists=lambda p, m=marker: p == m,
                environ={}, here="/home/me/repo")
    refused(g.check_host, hostname="ip-172-26-5-141", exists=lambda p: False, environ={},
            here="/home/me/repo")
    refused(g.check_host, hostname="laptop", exists=lambda p: False, environ={},
            here="/home/ubuntu/AidJobs/tools/scale-test")
    refused(g.check_host, hostname="laptop", exists=lambda p: False,
            environ={"AIDJOBS_DATA_DIR": "/var/lib/aidjobs"}, here="/home/me/repo")


@check
def environment_is_scrubbed():
    g = mod("guard")
    t = g.check_db_url("postgresql://postgres@127.0.0.1:5432/aidjobs_scale_test")
    dirty = {"PATH": "p", "SYSTEMROOT": "r", "DATABASE_URL": "x", "AIDJOBS_DB_URL": "x",
             "AIDJOBS_REVALIDATE_SECRET": "x", "GOOGLE_INDEXING_KEY_JSON": "x",
             "INDEXNOW_KEY": "x", "RESEND_API_KEY": "x", "PGHOSTADDR": "x",
             "HTTPS_PROXY": "x", "AIDJOBS_DATA_DIR": "/elsewhere"}
    with tempfile.TemporaryDirectory() as d:
        env = g.clean_environment(dirty, t, d)
        assert env["PATH"] == "p"
        for k in ("DATABASE_URL", "AIDJOBS_REVALIDATE_SECRET", "GOOGLE_INDEXING_KEY_JSON",
                  "INDEXNOW_KEY", "RESEND_API_KEY", "PGHOSTADDR", "HTTPS_PROXY"):
            assert k not in env, k
        assert env["AIDJOBS_DB_URL"] == t.url
        assert env["AIDJOBS_DATA_DIR"] == d
        assert env["AIDJOBS_PROCESS_ROLE"] == "web"
        assert env["AIDJOBS_DISABLE_SCHEDULER"] == "true"
        assert env["AIDJOBS_FRONTEND_ORIGIN"] == ""


@check
def data_dir_must_be_a_harness_temp_dir():
    g = mod("guard")
    d = g.make_data_dir()
    try:
        g.check_data_dir(d)
    finally:
        g.remove_data_dir(d)
    assert not Path(d).exists()
    refused(g.check_data_dir, "/var/lib/aidjobs")
    refused(g.check_data_dir, str(HERE))


@check
def outbound_sockets_are_blocked():
    g = mod("guard")
    with g.network_blocked():
        s = socket.socket()
        try:
            refused(s.connect, ("192.0.2.1", 80))
            refused(s.connect_ex, ("192.0.2.1", 80))
        finally:
            s.close()
        refused(socket.getaddrinfo, "www.example.com", 443)
        refused(socket.create_connection, ("www.example.com", 443))
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            refused(u.sendto, b"x", ("192.0.2.1", 53))
        finally:
            u.close()
        a, b = socket.socketpair()  # asyncio needs a loopback pair on Windows
        a.close()
        b.close()
        assert len(g.BLOCKED) >= 5


@check
def dotenv_is_never_loaded():
    g = mod("guard")
    g.disable_dotenv()
    from dotenv import dotenv_values, load_dotenv
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "sample.env"
        f.write_text("SCALE_SELFCHECK_VALUE=1\n", encoding="utf-8")
        assert load_dotenv(str(f), override=True) is False
        assert dotenv_values(str(f)) == {}
        assert "SCALE_SELFCHECK_VALUE" not in os.environ


@check
def revalidate_hook_and_indexing_are_neutralised():
    g = mod("guard")
    sys.path.insert(1, str(HERE.parents[1] / "apps" / "backend"))
    os.environ["AIDJOBS_REVALIDATE_SECRET"] = "placeholder"
    os.environ["INDEXNOW_KEY"] = "placeholder"
    try:
        calls = g.neutralise_outbound()
        from app import catalogue_revalidate, search_indexing
        assert catalogue_revalidate.notify_frontend_catalogue_revalidate(
            targets={"scope": "full"}) is True
        assert calls["revalidate"] == 1
        assert search_indexing.indexing_configured() is False
        search_indexing.schedule_notify_after_finish(updated_ids=["a"])
        search_indexing.notify_job_url_changes(updated_ids=["a"])
        assert calls["indexing"] == 2
    finally:
        os.environ.pop("AIDJOBS_REVALIDATE_SECRET", None)
        os.environ.pop("INDEXNOW_KEY", None)


@check
def harness_stays_out_of_ci_and_deploy():
    assert not list(HERE.rglob("test_*.py"))
    repo = HERE.parents[1]
    rel = HERE.relative_to(repo).as_posix() + "/"
    for wf in (repo / ".github" / "workflows").glob("*.yml"):
        for line in wf.read_text(encoding="utf-8").splitlines():
            item = line.strip()
            if item.startswith("- '") and item.endswith("'"):
                prefix = item[3:-1].split("*")[0]
                assert not rel.startswith(prefix), f"{wf.name} path filter covers {rel}"


# --- verdict -----------------------------------------------------------------------------------


@check
def verdict_is_conservative():
    c = mod("calibrate")
    assert c.time_factor(1.0, 0.5) == 2.0
    prod = {"change_passes_s": [0.6, 1.0], "unchanged_pass_s": 0.2, "warm_passes_s": [1.0]}
    # Slowest production pass over the fastest local one, and the largest ratio wins.
    assert c.change_factor(prod, [2.0, 4.0], [1.0, 2.0], [4.0, 5.0]) == 0.5
    assert c.change_factor(prod, [2.0, 4.0], [0.1, 2.0], [4.0, 5.0]) == 2.0
    m = c.project_memory(prod_peak=120.0, local_base=80.0, local_at_prod=100.0,
                         local_at_n=400.0)
    assert m["projected"] == max(m["additive"], m["scaled"])
    assert m["additive"] == 420.0
    assert c.verdict(799.0, 4.9)["passed"] is True
    assert c.verdict(800.0, 1.0)["passed"] is False
    assert c.verdict(100.0, 5.0)["passed"] is False


def fake_size(n, probes, s=2.0):
    """A results entry as run.py records it. `probes` None imitates an older file."""
    def one(i, peak=120.0):
        x = {"s": s, "total_s": s, "facts_s": 0.5, "peak_mb": peak,
             "stages": {"targets": 1.0}}
        if probes:
            x.update(probe_s=probes[i % len(probes)], stages_after={"targets": 0.4})
        return x

    def case():
        return {"base_mb": 80.0, "loaded_mb": 110.0, "measure": "test", "landings": 5,
                "startup": one(0), "unchanged": [one(1)], "full": [one(2)],
                "batches": {"typical": [one(3)], "verdict": [one(4, 150.0)]},
                "digest_query_s": 0.2, "peak_mb": 160.0}

    r = {"n": n, "sources": 10, "batch_sizes": {"verdict": 37}, "null": case(),
         "filled": case(), "cold": {"partial": True, "jobs_done": 300, "estimate_s": 100.0}}
    r["warm"] = [{"pass": r["null"]["startup"], "ready_s": 4.0}]
    r["null"]["cache"] = {"entries": 256, "before_mb": 120.0, "after_mb": 130.0}
    if probes:
        r["cold"]["probe_s"] = probes[0]
    return r


@check
def speed_is_corrected_once_per_process():
    run = mod("run")
    assert run.speed_factor(1.0, 1.1) == 1.0 and run.speed_factor(1.1, 1.0) == 1.0
    assert run.speed_factor(1.0, 2.0) == 0.5
    # One wild probe among steady ones changes nothing.
    same = run.at_one_speed(fake_size(3000, [1.0, 1.0, 5.0, 1.0, 1.0]), 1.0)
    assert all(x["s"] == 2.0 for x in run.passes(same))
    raw = fake_size(3000, [2.0, 1.8, 2.2, 2.0, 2.1])
    slow = run.at_one_speed(raw, 1.0)
    assert all(x["s"] == 1.0 for x in run.passes(slow))
    assert slow["null"]["startup"]["stages_after"]["targets"] == 0.2
    assert slow["warm"][0]["ready_s"] == 2.0 and slow["cold"]["estimate_s"] == 50.0
    assert slow["null"]["digest_query_s"] == 0.1
    assert raw["null"]["startup"]["s"] == 2.0


@check
def report_reads_older_results():
    run = mod("run")
    for probes in (None, [1.0]):
        doc = {"started": "", "seed": 1, "machine": "", "python": "", "commit": "",
               "results": [fake_size(2383, probes), fake_size(3000, probes)]}
        run.save(doc)
        text = run.report(doc)
        assert "No verdict: 25,000 jobs was not measured." in text
        assert "| Verdict at this size, NULL digest | PASS | PASS |" in text
        assert "uncorrected, s | 1.20 | 1.20 |" in text
        assert "10 (256)" in text
        assert doc["evaluation"]["ref_peak_mb"] == 120.0  # the 37-job peak is left out
        doc["results"].append(fake_size(25000, probes, s=40.0))
        run.save(doc)
        assert "**Verdict at 25,000 jobs (NULL digests): FAIL.**" in run.report(doc)


def main() -> int:
    failed = 0
    for fn in CHECKS:
        try:
            fn()
            print(f"ok    {fn.__name__}")
        except Exception:
            failed += 1
            print(f"FAIL  {fn.__name__}")
            print("      " + traceback.format_exc().strip().splitlines()[-1])
    print(f"{len(CHECKS) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
