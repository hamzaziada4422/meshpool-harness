"""Audit 0.0.21 B10: the test kit's mock model picks every tool from the list the request offers. It called write and
bash, which meshpool Code (exec_command) and Auto (shell, apply_patch) do not have, so every step failed and the
smoke runs looked like harness bugs. The smoke scripts also get the page token with the launch key."""
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "testkit"


def _mock():
    spec = importlib.util.spec_from_file_location("mock_llm_under_test", KIT / "mock_llm.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)                    # importable: the server starts only as a script
    return mod


TOOLSETS = {
    "meshpool code": {"exec_command"},
    "meshpool code with patches": {"exec_command", "apply_patch"},
    "auto": {"shell", "apply_patch"},
    "classic": {"write_file", "bash", "read_file"},
    "pi": {"write", "bash", "read"},
    "hermes": {"write_file", "terminal"},
    "write only": {"write_file"},
    "nothing": set(),
}
PROMPTS = ["Write hello and run it", "count slowly please", "long task please", "read the pdf",
           "landing page demo", "goal demo: write the plan", "make the file a.txt", "finish the harness task"]


def _walk(mock, prompt, names, steps=4):
    tools = [{"type": "function", "function": {"name": n}} for n in sorted(names)]
    msgs = [{"role": "system", "content": "You are meshpool."}, {"role": "user", "content": prompt}]
    called = []
    for k in range(steps):
        kind, *rest = mock.plan(msgs, tools)
        if kind != "tool":
            return called, rest[0]
        called.append(rest[0])
        msgs += [{"role": "assistant", "content": None, "tool_calls": [{"id": f"c{k}", "type": "function",
                                                                         "function": {"name": rest[0], "arguments": "{}"}}]},
                 {"role": "tool", "tool_call_id": f"c{k}", "content": "Page 1 of 1. ok"}]
    return called, ""


@pytest.mark.parametrize("label", sorted(TOOLSETS))
def test_every_tool_the_mock_calls_was_offered(label):
    mock, names = _mock(), TOOLSETS[label]
    for prompt in PROMPTS:
        called, _ = _walk(mock, prompt, names)
        assert set(called) <= names, (label, prompt, called)


def test_hello_writes_and_runs_with_each_harness_tool_set():
    mock = _mock()
    assert _walk(mock, "Write hello and run it", {"shell", "apply_patch"})[0] == ["apply_patch", "shell"]
    assert _walk(mock, "Write hello and run it", {"exec_command", "apply_patch"})[0] == ["apply_patch", "exec_command"]
    assert _walk(mock, "Write hello and run it", {"exec_command"})[0] == ["exec_command"]
    assert _walk(mock, "Write hello and run it", {"write_file", "terminal"})[0] == ["write_file", "terminal"]
    called, reply = _walk(mock, "Write hello and run it", {"write_file"})
    assert called == ["write_file"] and "did not run it" in reply      # honest: no command tool, no claim it ran


def test_smoke_scripts_get_the_token_with_the_launch_key():
    """A bare GET / is refused since 0.0.16 unless the app runs with MH_UI_OPEN_PAGE=1: every script that reads the
    page's token sends the key (or uses ui_token.py) or starts its app with MH_UI_OPEN_PAGE=1."""
    bare = re.compile(r"""fetch\(\s*B\s*\+\s*"/"\s*\)|urlopen\(\s*BASE\s*\+\s*"/"\s*\)""")
    stale = [str(p.relative_to(ROOT)) for p in list(KIT.rglob("*.js")) + list(KIT.rglob("*.py"))
             if "node_modules" not in p.parts and bare.search(p.read_text(encoding="utf-8", errors="replace"))]
    assert stale == [], stale
    sh = (ROOT / "packaging" / "mac" / "test.sh").read_text(encoding="utf-8")
    assert "MH_UI_OPEN_PAGE=1" in sh and "make_doc_fixtures.py" in sh and "exit $FAILS" in sh.replace('"', "")


def test_doc_fixtures_are_made_when_the_build_folder_has_none(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")            # read the files, keep nothing in a data folder
    import subprocess
    import sys
    subprocess.run([sys.executable, str(KIT / "make_doc_fixtures.py"), str(tmp_path)], check=True, timeout=120)
    for f in ("report.pdf", "model.pbix", "scan.pdf", "ru.png"):
        assert (tmp_path / f).stat().st_size > 100, f
    from meshpool_harness import docread as D
    assert "Revenue" in D.extract(str(tmp_path / "report.pdf"))
    assert "Sales overview" in D.extract(str(tmp_path / "model.pbix"))
