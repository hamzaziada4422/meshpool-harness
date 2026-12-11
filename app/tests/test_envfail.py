"""An environment failure (a declared package not installed, a missing program, the wrong Python) gets a note that says
install, not edit. The model is a script: no network."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import envfail as EF  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402


def _no(name):
    return f"E   ModuleNotFoundError: No module named '{name}'\n"


def test_declared_package_in_requirements_with_specifier_and_extras(tmp_path):
    (tmp_path / "requirements.txt").write_text("# deps\nrequests[socks]>=2.0 ; python_version>'3'\nPsUtil==5.9\n")
    r = EF.classify("pytest", _no("psutil"), tmp_path)
    assert r["kind"] == "missing_package" and r["name"] == "psutil" and r["declared_in"] == "requirements.txt"
    assert r["install"] == "pip install -r requirements.txt"


def test_import_name_maps_to_the_distribution(tmp_path):
    (tmp_path / "requirements.txt").write_text("PyYAML>=6\n")
    r = EF.classify("pytest", _no("yaml"), tmp_path)
    assert r["name"] == "PyYAML" and r["declared_in"] == "requirements.txt"
    assert EF.classify("pytest", _no("PIL"), tmp_path)["name"] == "Pillow"


def test_undeclared_package_is_flagged_as_undeclared(tmp_path):
    r = EF.classify("pytest", _no("zzzlib"), tmp_path)
    assert r["declared_in"] is None and r["install"] == "pip install zzzlib"
    assert "does not declare" in EF.note(r)


def test_project_module_is_a_code_failure(tmp_path):
    (tmp_path / "mypkg").mkdir()
    (tmp_path / "mypkg" / "__init__.py").write_text("")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "other.py").write_text("")
    assert EF.classify("pytest", _no("mypkg"), tmp_path) is None
    assert EF.classify("pytest", _no("mypkg.sub"), tmp_path) is None
    assert EF.classify("pytest", _no("other"), tmp_path) is None


def test_pyproject_dependencies_and_optional(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\nrequires-python = ">=3.8"\ndependencies = ["httpx>=0.2"]\n'
        '[project.optional-dependencies]\nweb = ["flask"]\n')
    assert EF.classify("pytest", _no("httpx"), tmp_path)["install"] == "pip install -e ."
    assert EF.classify("pytest", _no("flask"), tmp_path)["declared_in"] == "pyproject.toml"


def test_poetry_and_uv_installs(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[tool.poetry.dependencies]\npython = "^3.10"\nrich = "^13"\n')
    assert EF.classify("pytest", _no("rich"), tmp_path)["declared_in"] == "pyproject.toml"
    (tmp_path / "uv.lock").write_text("")
    assert EF.classify("pytest", _no("rich"), tmp_path)["install"] == "uv sync"


def test_node_package_declared_and_missing(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"devDependencies": {"vitest": "^1"}}))
    (tmp_path / "package-lock.json").write_text("{}")
    out = "Error: Cannot find module 'vitest'\nRequire stack:\n"
    r = EF.classify("npm test", out, tmp_path)
    assert r["kind"] == "missing_node_package" and r["install"] == "npm ci"
    (tmp_path / "node_modules" / "vitest").mkdir(parents=True)
    assert EF.classify("npm test", out, tmp_path) is None
    assert EF.classify("npm test", "Error: Cannot find module './local'", tmp_path) is None


def test_missing_program_by_exit_127_and_message(tmp_path):
    r = EF.classify("ruff check .", "bash: ruff: command not found\n", tmp_path, 127)
    assert r["kind"] == "missing_program" and r["name"] == "ruff"
    assert EF.classify("make test", "bash: make: command not found", tmp_path, 127)["name"] == "make"
    assert EF.classify("cat x.txt", "cat: x.txt: No such file or directory", tmp_path, 1) is None


def test_requires_python_excludes_the_running_version(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nrequires-python = ">=3.8,<3.9"\n')
    r = EF.classify("python -m pytest", "  File \"a.py\", line 1\nSyntaxError: invalid syntax", tmp_path)
    assert r["kind"] == "python_version" and "3.8" in r["name"]
    assert EF.classify("python -m pytest", "AssertionError", tmp_path) is None


def test_new_syntax_on_an_old_interpreter(tmp_path, monkeypatch):
    monkeypatch.setattr(EF.sys, "version_info", (3, 9, 1, "final", 0))
    out = "    match x:\n          ^\nSyntaxError: invalid syntax\n"
    r = EF.classify("python a.py", out, tmp_path)
    assert r["kind"] == "python_version" and r["name"] == "3.10+"
    assert "3.9.1" in EF.note(r)


def test_off_switch(monkeypatch):
    monkeypatch.setenv("MH_ENV_FAIL", "0")
    assert not EF.enabled()


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_ESCALATE_MODEL", "MH_STUCK_NOTE", "MH_ENV_FAIL"):
        monkeypatch.delenv(v, raising=False)


def _repo(tmp_path):
    r = tmp_path / "proj"
    (r / "tests").mkdir(parents=True)
    (r / "requirements.txt").write_text("psutil>=5\npytest\n")
    (r / "a.py").write_text("x = 1\n")
    (r / "tests" / "test_a.py").write_text("def test_f():\n    assert True\n")
    subprocess.run(["git", "-C", str(r), "init", "-q"], check=True, capture_output=True)
    return r


def _scripted(root, script):
    a = Agent(str(root), mode="auto", profile="code", emit=lambda e: None)
    bodies = []

    def fake(base, key, body, stream):
        bodies.append(body)
        return {"choices": [{"message": script(len(bodies) - 1, body), "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.bodies = bodies
    return a


def _bash(i, cmd):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


def _write(i, n):
    return {"content": "", "tool_calls": [{"id": f"w{i}", "type": "function", "function": {
        "name": "write_file", "arguments": json.dumps({"path": "a.py", "content": f"x = {n}\n"})}}]}


# A check that fails the way a missing package does: the same output every time, whatever the edit.
FAIL = ("echo \"E   ModuleNotFoundError: No module named 'psutil'\"; echo '1 failed in 0.1s'; "
        "echo 'FAILED tests/test_a.py::test_f'; exit 1  # pytest tests")
PLAIN = ("echo '1 failed in 0.1s'; echo 'FAILED tests/test_a.py::test_f'; echo 'E   assert 1 == 99'; "
         "exit 1  # pytest tests")


def _tool_texts(a):
    return [str(m.get("content")) for m in a.messages if m["role"] == "tool"]


def test_a_missing_declared_package_gets_the_note_and_no_stuck_note(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _bash(0, FAIL), 1: _write(1, 2), 2: _bash(2, FAIL), 3: _write(3, 3), 4: _bash(4, FAIL),
               5: {"content": "psutil is not installed."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix the failing test")
    texts = [t for t in _tool_texts(a) if "1 failed" in t]
    assert len(texts) == 3
    assert "is not installed here, and the project declares it in requirements.txt" in texts[0]
    assert "pip install -r requirements.txt" in texts[0]
    joined = "".join(texts)
    assert "This check failed the same way" not in joined and "Same failure three times" not in joined
    assert "declares it" not in texts[1] and "declares it" not in texts[2]      # once per chat
    assert not any("flake-rerun" in str(c.get("kind", "")) for c in a.ws.commands)


def test_a_failure_that_is_not_the_environment_keeps_the_stuck_note(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _bash(0, PLAIN), 1: _write(1, 2), 2: _bash(2, PLAIN), 3: {"content": "still fails"}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix the failing test")
    assert any("This check failed the same way" in t for t in _tool_texts(a))
    assert not any("is not installed" in t for t in _tool_texts(a))


def test_the_switch_turns_it_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ENV_FAIL", "0")
    r = _repo(tmp_path)
    replies = {0: _bash(0, FAIL), 1: _write(1, 2), 2: _bash(2, FAIL), 3: {"content": "no"}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix the failing test")
    texts = _tool_texts(a)
    assert not any("is not installed here" in t for t in texts)
    assert any("This check failed the same way" in t for t in texts)


def test_a_script_names_the_program_the_shell_could_not_find_not_its_first_word():
    """A heredoc that wrote files with cat, then ran python on a Mac with only python3, was reported as "cat is not
    installed here ... do not edit code for this" (Dec 2026, M4 Mac)."""
    from meshpool_harness.agent import envfail as EF
    got = EF.classify("cat > a.py <<'EOF'\nx = 1\nEOF\npython a.py", "/bin/bash: line 4: python: command not found",
                      ".", 127)
    assert got and got["name"] == "python"
    assert EF.classify("nodez --version", "bash: nodez: command not found", ".", 127)["name"] == "nodez"
