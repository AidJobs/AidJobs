"""Security stage 3, phase 3, PR 2: guard entries on public paths.

The health check's answer is unchanged, and no log line in the public search module writes an
exception raw.
"""
import pytest
from fastapi.testclient import TestClient


def test_the_health_check_answers_exactly_as_before():
    import main

    response = TestClient(main.app).get("/api/healthz")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["message"] == "Service is running"
    assert body["search_index"] in ("ready", "warming")


def test_the_health_check_answers_a_head_probe():
    """Uptime monitors on a free plan probe with HEAD; it must not be a 405."""
    import main

    response = TestClient(main.app).head("/api/healthz")
    assert response.status_code == 200


def test_health_check_includes_git_sha_when_set(monkeypatch):
    import main

    monkeypatch.setenv("AIDJOBS_GIT_SHA", "abc1234")
    response = TestClient(main.app).get("/api/healthz")
    assert response.status_code == 200
    assert response.json()["git_sha"] == "abc1234"


LOGGER_METHODS = {"debug", "info", "warning", "error", "critical", "exception"}


def _raw_exception_logs(path):
    """Log calls inside `except ... as NAME:` that put NAME itself into the message."""
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for handler in ast.walk(tree):
        if not isinstance(handler, ast.ExceptHandler) or not handler.name:
            continue
        for node in ast.walk(handler):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in LOGGER_METHODS
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "logger"):
                continue
            for arg in node.args:
                parts = ([v.value for v in arg.values if isinstance(v, ast.FormattedValue)]
                         if isinstance(arg, ast.JoinedStr) else [arg])
                if any(isinstance(p, ast.Name) and p.id == handler.name for p in parts):
                    found.append(node.lineno)
    return found


@pytest.mark.parametrize("module", ["app/search.py"])
def test_no_log_line_in_these_modules_writes_an_exception_raw(module):
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / module
    assert _raw_exception_logs(path) == []


def test_the_raw_exception_check_finds_one():
    import tempfile
    from pathlib import Path

    source = ("def f():\n    try:\n        g()\n    except Exception as e:\n"
              "        logger.warning(f'failed: {e}')\n        logger.error('x %s', e)\n"
              "        logger.error('y %s', redact_exception(e))\n")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "probe.py"
        path.write_text(source, encoding="utf-8")
        assert _raw_exception_logs(path) == [5, 6]
