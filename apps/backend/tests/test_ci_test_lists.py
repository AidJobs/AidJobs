"""Guard: every test file in the repository is run by CI, or has a written reason why not.

Technical-debt plan item T1-06 (ledger W-61). Before this guard, the list of test files in
`.github/workflows/ci.yml` was kept by hand in two places (the lint step and the pytest step), and
18 backend test files were in neither run list for weeks, among them two public-page files whose
real failures nobody saw. This test reads the workflow and fails when:

* a `test_*.py` file anywhere in the repository is not run by any CI pytest command and is not in
  EXCUSED below with a reason (add the file to the CI lists, or excuse it here and say why);
* an EXCUSED file is in fact run by CI, or no longer exists (remove the stale excuse);
* a CI pytest command names a path that does not exist;
* a backend test file that CI runs is missing from the lint step (the two lists must agree);
* an excuse has no reason.

To add a test file: put it in BOTH the "Lint executed suite" step and the "Executed backend tests"
step of ci.yml. This guard itself is listed there too.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
CI_YML = REPO / ".github" / "workflows" / "ci.yml"
BACKEND_DEFAULT_DIR = "apps/backend"
LINT_STEP = "Lint executed suite"

# Directories never searched for tests: virtual environments (any folder with pyvenv.cfg),
# hidden folders, installed packages, build output, caches.
_SKIP_DIR_NAMES = {"node_modules", "site-packages", "__pycache__", "dist", "build", "raw-html"}

# Test files CI does not run, each with the reason. A file here is kept, not deleted: removing or
# repairing it belongs to the plan item named in the reason (technical-debt-plan.md), which
# re-checks production use first. Paths are relative to the repository root.
EXCUSED: dict[str, str] = {
    # --- apps/backend/tests: found never to have been run in CI (T1-06, 15 December 2026) ---
    "apps/backend/tests/test_admin_normalize.py": (
        "5 of 6 tests fail: they call /api/admin/normalize routes that are no longer mounted "
        "(404). Stale; delete with the dead admin code or restore with the route (TD-03)."
    ),
    "apps/backend/tests/test_capabilities.py": (
        "1 of 3 fails: it expects the 'findearn' capability to be true, the code returns false. "
        "Decide with the unused-routes review (T3-09)."
    ),
    "apps/backend/tests/test_classifier_training.py": (
        "Skips itself (scikit-learn is not installed or locked) and tests the unused trained "
        "classifier. Remove with the dead code (TD-03, T3-03)."
    ),
    "apps/backend/tests/test_extraction.py": (
        "Collects no tests (a class with __init__ that pytest skips; golden fixtures missing). "
        "Dead extractor test; remove with TD-03, T3-02."
    ),
    "apps/backend/tests/test_normalization.py": (
        "3 of 13 fail on the old validator's handling of an empty country. app.normalizer is "
        "used only by the old SQL search path; repair or remove with T4-05."
    ),
    "apps/backend/tests/test_normalize.py": (
        "4 of 31 fail (country name to code, tag lists). core.normalize is used only by the old "
        "SQL search path; repair or remove with T4-05."
    ),
    "apps/backend/tests/test_search.py": (
        "5 of 25 fail on the old /api/search/query answer shape (no 'data' key) and 7 need a "
        "database. It exercises the old SQL search path; repair or remove with T4-05."
    ),
    "apps/backend/tests/test_search_params.py": (
        "8 of 26 fail (country name to code, tag filters return nothing). It exercises the old "
        "SQL search parameter handling; repair or remove with T4-05."
    ),
    "apps/backend/tests/unit/test_rule_based_classifier.py": (
        "2 of 8 fail: URL-pattern and selector expectations no longer match the code. Tests a "
        "dormant classifier; decide in TD-03 (T3-02, T3-03)."
    ),
    # --- other places a test_*.py exists ---
    "apps/backend/test_api_source.py": (
        "Cannot be imported (needs crawler.api_fetch, which no longer exists). Broken script "
        "named like a test; remove in TD-03 (T3-05)."
    ),
    "apps/backend/test_e2e_api_source.py": (
        "Cannot be imported (needs crawler.api_fetch, which no longer exists). Broken script "
        "named like a test; remove in TD-03 (T3-05)."
    ),
    "apps/backend/scripts/test_ai_service.py": "Manual script named like a test; TD-03, T3-05.",
    "apps/backend/scripts/test_crawl_direct.py": "Manual script named like a test; TD-03, T3-05.",
    "apps/backend/scripts/test_dashboard_endpoints.py": (
        "Manual script named like a test; TD-03, T3-05."
    ),
    "apps/backend/scripts/test_enrichment_fixes.py": (
        "Manual script named like a test (old enrichment code); TD-03, T3-01, T3-05."
    ),
    "apps/backend/scripts/test_enrichment_pipeline.py": (
        "Manual script named like a test (old enrichment code); TD-03, T3-01, T3-05."
    ),
    "apps/backend/scripts/test_extraction.py": "Manual script named like a test; TD-03, T3-05.",
    "apps/backend/scripts/test_extraction_via_api.py": (
        "Manual script named like a test; TD-03, T3-05."
    ),
    "apps/backend/scripts/test_search_api.py": "Manual script named like a test; TD-03, T3-05.",
    "apps/backend/scripts/test_unesco_extraction.py": (
        "Cannot be imported (needs crawler.html_fetch, which no longer exists); TD-03, T3-05."
    ),
    "apps/backend/scripts/test_unesco_extraction_simple.py": (
        "Manual script named like a test; TD-03, T3-05."
    ),
    "tests/test_insert_builder.py": (
        "Root tests/ folder, never part of CI (1 of 5 fails). Tests a copy of an insert builder "
        "written inside the test, not the real code; remove in TD-03."
    ),
    "tests/test_metrics.py": (
        "Root tests/ folder, never part of CI (6 of 8 fail). Tests the unused metrics.py "
        "fallback; remove in TD-03 (T4-09 names metrics.py)."
    ),
    "tests/test_link_heuristics.py": (
        "Protected file: AGENTS.md says never to stage it, and decision D-13 leaves it as it is, "
        "not decided. Not run by CI on purpose."
    ),
}


def _workflow() -> dict:
    return yaml.safe_load(CI_YML.read_text(encoding="utf-8"))


def _steps(job_name: str = "backend") -> list[dict]:
    return _workflow()["jobs"][job_name]["steps"]


def _step_dir(job: dict, step: dict) -> str:
    default = (job.get("defaults") or {}).get("run", {}).get("working-directory", ".")
    return str(step.get("working-directory") or default)


def _command_lines(script: str) -> list[str]:
    """Join backslash-continued lines, so one command is one string."""
    joined = re.sub(r"\\\r?\n\s*", " ", script)
    return [ln.strip() for ln in joined.splitlines() if ln.strip()]


def _pytest_targets(workflow: dict | None = None) -> tuple[set[str], list[str]]:
    """Every test file CI's pytest commands run, as repo-relative paths, plus unresolved names."""
    runs: set[str] = set()
    missing: list[str] = []
    for job in (workflow or _workflow())["jobs"].values():
        for step in job.get("steps", []):
            script = step.get("run")
            if not script:
                continue
            workdir = _step_dir(job, step)
            for line in _command_lines(script):
                if "pytest" not in line:
                    continue
                words = shlex.split(line.split("|", 1)[0], posix=True)
                if "pytest" not in words:
                    continue
                args = words[words.index("pytest") + 1 :]
                skip_next = False
                for arg in args:
                    if skip_next:
                        skip_next = False
                        continue
                    if arg in {"-p", "-k", "-m", "--deselect", "--ignore", "-c", "--rootdir"}:
                        skip_next = True
                        continue
                    if arg.startswith("-"):
                        continue
                    target = (REPO / workdir / arg).resolve()
                    if not target.exists():
                        missing.append(f"{workdir}/{arg}")
                    elif target.is_dir():
                        runs.update(
                            p.relative_to(REPO).as_posix() for p in _tests_under(target)
                        )
                    else:
                        runs.add(target.relative_to(REPO).as_posix())
    return runs, missing


def _tests_under(root: Path):
    for path in sorted(root.rglob("test_*.py")):
        if _inside_skipped_dir(path):
            continue
        yield path


def _inside_skipped_dir(path: Path) -> bool:
    for parent in path.relative_to(REPO).parents:
        if parent == Path("."):
            continue
        name = parent.name
        if (name.startswith(".") and name != ".github") or name in _SKIP_DIR_NAMES:
            return True
        if (REPO / parent / "pyvenv.cfg").exists():
            return True
    return False


def _all_test_files() -> set[str]:
    return {p.relative_to(REPO).as_posix() for p in _tests_under(REPO)}


def _lint_listed() -> set[str]:
    for step in _steps():
        if step.get("name") == LINT_STEP:
            words = shlex.split(" ".join(_command_lines(step["run"])))
            assert words[:2] == ["ruff", "check"], "the lint step no longer starts with ruff check"
            return {f"{BACKEND_DEFAULT_DIR}/{w}" for w in words[2:] if not w.startswith("-")}
    raise AssertionError(f"ci.yml has no step named {LINT_STEP!r}")


def test_workflow_is_readable_and_runs_something():
    runs, _ = _pytest_targets()
    assert len(runs) > 50, "the guard found almost no test files in ci.yml; has its format changed?"
    assert "apps/backend/tests/test_ci_test_lists.py" in runs, "this guard must be run by CI"


def test_every_test_file_is_run_or_excused():
    runs, _ = _pytest_targets()
    unaccounted = sorted(_all_test_files() - runs - set(EXCUSED))
    assert not unaccounted, (
        "These test files are not run by CI and have no excuse. Add each to BOTH the 'Lint "
        "executed suite' and 'Executed backend tests' steps of .github/workflows/ci.yml (or, for a "
        "file outside apps/backend/tests, to the step that runs its folder), or add it to EXCUSED "
        "in this file with the reason:\n  " + "\n  ".join(unaccounted)
    )


def test_excuses_are_current_and_have_reasons():
    runs, _ = _pytest_targets()
    existing = _all_test_files()
    gone = sorted(p for p in EXCUSED if p not in existing)
    now_run = sorted(p for p in EXCUSED if p in runs)
    blank = sorted(p for p, why in EXCUSED.items() if len(why.strip()) < 20)
    assert not gone, (
        "Excused files that no longer exist (delete the excuse):\n  " + "\n  ".join(gone)
    )
    assert not now_run, (
        "Excused files that CI now runs (delete the excuse):\n  " + "\n  ".join(now_run)
    )
    assert not blank, "Excuses without a real reason:\n  " + "\n  ".join(blank)


def test_ci_commands_name_files_that_exist():
    _, missing = _pytest_targets()
    assert not missing, "ci.yml runs paths that do not exist:\n  " + "\n  ".join(sorted(missing))


def test_run_backend_tests_are_also_lint_checked():
    runs, _ = _pytest_targets()
    linted = _lint_listed()
    unlinted = sorted(
        p for p in runs if p.startswith("apps/backend/tests/test_") and p not in linted
    )
    assert not unlinted, (
        "Backend test files that CI runs but the 'Lint executed suite' step does not check (the "
        "two lists must agree):\n  " + "\n  ".join(unlinted)
    )
    gone = sorted(p for p in linted if not (REPO / p).exists())
    assert not gone, "The lint step names files that do not exist:\n  " + "\n  ".join(gone)


def test_parser_reads_commands_the_way_ci_runs_them():
    """The guard's own parsing: folded lines, a pipe, flags with a value, a folder, a bad path."""
    workflow = {
        "jobs": {
            "j": {
                "defaults": {"run": {"working-directory": "apps/backend"}},
                "steps": [
                    {
                        "run": (
                            "python -m pytest tests/test_ci_test_lists.py \\\n"
                            "  -q -rs -p no:cacheprovider | tee x.log\n"
                            "echo not a test run\n"
                        )
                    },
                    {"working-directory": ".", "run": "python -m pytest .github/scripts -q"},
                    {"run": "python -m pytest tests/test_no_such_file.py"},
                ],
            }
        }
    }
    runs, missing = _pytest_targets(workflow)
    assert "apps/backend/tests/test_ci_test_lists.py" in runs
    assert ".github/scripts/test_audit_gate.py" in runs
    assert "no:cacheprovider" not in " ".join(runs)
    assert missing == ["apps/backend/tests/test_no_such_file.py"]

