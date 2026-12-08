"""A tool boundary never turns an unexpected exception into a bare message.

Dec 8 2026: a DCF for Edita stopped because a tool wrapper (office_mcp_server, "Could not build the DCF: {e}") returned
"list index out of range" and nothing else: no line, no log. Every place that catches an unexpected exception at a tool
boundary now goes through core/toolerr.describe (full traceback to the incident log, the innermost meshpool line in the
text the model sees). This test finds any handler that does not.

A `raise ToolFailed(...)` inside the handler is fine: the server logs the exception it was raised from (__context__).

Rule: in a tool-boundary module, an `except` that catches Exception / BaseException / TypeError / KeyError /
IndexError / AttributeError / RuntimeError and returns or raises text built from the exception must call describe /
_err / incidents.record / swallowed / traceback, or re-raise it bare. Narrow input errors (ValueError, OSError, JSON,
the tool's own error classes) are exempt."""
import ast
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.golden

APP = Path(__file__).resolve().parents[1] / "meshpool_harness"
MODULES = sorted((APP / "agent").glob("*_mcp_server.py")) + [APP / "agent" / "mcp_stdio.py", APP / "agent" / "mcp.py",
                                                              APP / "core" / "tools.py"]
UNEXPECTED = {"Exception", "BaseException", "TypeError", "KeyError", "IndexError", "AttributeError", "RuntimeError",
              "ZeroDivisionError", "AssertionError", "LookupError"}
OK_CALLS = {"describe", "_describe", "_err", "record", "swallowed", "print_exc", "format_exc", "format_exception", "exception"}


def _names(t):
    if t is None:
        return {"Exception"}                      # a bare except
    if isinstance(t, ast.Tuple):
        return {n for e in t.elts for n in _names(e)}
    return {t.attr if isinstance(t, ast.Attribute) else getattr(t, "id", "?")}


def _bad(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for h in ast.walk(tree):
        if not isinstance(h, ast.ExceptHandler) or not h.name or not (_names(h.type) & UNEXPECTED):
            continue
        uses = any(isinstance(x, ast.Name) and x.id == h.name for b in h.body for x in ast.walk(b))
        if not uses:
            continue
        calls = {(x.func.attr if isinstance(x.func, ast.Attribute) else getattr(x.func, "id", ""))
                 for b in h.body for x in ast.walk(b) if isinstance(x, ast.Call)}
        reraise = any(isinstance(x, ast.Raise) and (x.exc is None or (isinstance(x.cause, ast.Name) and x.cause.id == h.name))
                      for b in h.body for x in ast.walk(b))
        builds = any(isinstance(x, (ast.Return, ast.Raise)) and any(
            isinstance(y, ast.Name) and y.id == h.name for y in ast.walk(x)) for b in h.body for x in ast.walk(b))
        chained = any(isinstance(x, ast.Raise) and isinstance(x.exc, ast.Call) and getattr(x.exc.func, "id", "") in
                      ("ToolFailed", "ToolError") for b in h.body for x in ast.walk(b))   # mcp_stdio logs its __context__
        if builds and not (calls & OK_CALLS) and not reraise and not chained:
            out.append(f"{path.name}:{h.lineno}")
    return out


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_tool_boundary_swallows_the_traceback(path):
    assert _bad(path) == [], ("these handlers turn an unexpected exception into text without its traceback; "
                              "use core.toolerr.describe: " + ", ".join(_bad(path)))


def test_checker_flags_a_swallowing_wrapper(tmp_path):
    f = tmp_path / "bad_mcp_server.py"
    f.write_text("def t():\n    try:\n        return [][0]\n    except Exception as e:\n        return f'Could not: {e}', True\n")
    assert _bad(f) == ["bad_mcp_server.py:4"]
    g = tmp_path / "good_mcp_server.py"
    g.write_text("def t():\n    try:\n        return [][0]\n    except Exception as e:\n        return _err(e, 'x'), True\n")
    assert _bad(g) == []


@pytest.fixture
def incident_log(tmp_path, monkeypatch):
    from meshpool_harness import incidents as IN
    p = tmp_path / "incidents.jsonl"
    monkeypatch.setenv("MH_INCIDENTS", str(p))
    IN.reset()
    yield p
    IN.reset()


def _boom_tool(**_):
    return [][3]                                  # IndexError inside the tool's own code


def test_a_crashing_tool_reports_its_place_and_logs_the_traceback(incident_log, monkeypatch):
    from meshpool_harness.agent import mcp_stdio
    import io
    import sys
    import time
    tools = {"boom": mcp_stdio.Tool(_boom_tool, "d", {}, [])}
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "boom", "arguments": {}}}
    out, old_in, old_out = io.StringIO(), sys.stdin, sys.stdout
    try:
        sys.stdin, sys.stdout = io.StringIO(json.dumps(msg) + "\n"), out
        mcp_stdio.serve("t", tools)
        end = time.time() + 10
        while "\n" not in out.getvalue() and time.time() < end:
            time.sleep(0.01)
    finally:
        sys.stdin, sys.stdout = old_in, old_out
    res = json.loads(out.getvalue().splitlines()[0])["result"]
    text = res["content"][0]["text"]
    assert res["isError"] and "IndexError" in text and "list index out of range" in text
    rows = [json.loads(ln) for ln in incident_log.read_text().splitlines()]
    assert rows and rows[-1]["component"] == "tool" and rows[-1]["exc"] == "IndexError"


def test_the_agent_loops_tool_runner_logs_the_traceback():
    """Agent._run_tool is the last catch-all for every built-in and MCP tool: "ERROR: IndexError: ..." alone was the
    Edita failure. It must go through describe."""
    src = (APP / "agent" / "core.py").read_text(encoding="utf-8")
    body = src[src.index("    def _run_tool_raw("):]
    body = body[:body.index("\n    def ", 10)]
    assert "except Exception as e:" in body and "describe(e, name)" in body
    assert 'f"ERROR: {type(e).__name__}: {e}"' not in body
