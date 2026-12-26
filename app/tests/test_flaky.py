"""Re-run a failing test once before fixing it (agent/flaky.py): parsing, the re-run command, and the agent loop.
The model is a script: no network."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness import cicd as CI  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import critic as CR  # noqa: E402
from meshpool_harness.agent import flaky as FL  # noqa: E402
from meshpool_harness.agent import stuck as ST  # noqa: E402
from meshpool_harness.agent.core import Agent, _is_test_cmd  # noqa: E402

# ---- failed_ids


def test_pytest_failed_and_error_lines_without_the_message():
    out = ("FAILED tests/test_a.py::test_x - AssertionError: no\n"
           "ERROR tests/test_b.py::test_y - fixture 'z' not found\n"
           "FAILED tests/test_a.py::test_x - AssertionError: no\n")
    assert FL.failed_ids("pytest", out) == ["tests/test_a.py::test_x", "tests/test_b.py::test_y"]


def test_pytest_params_with_spaces_brackets_and_dashes_stay_whole():
    out = "FAILED tests/t.py::test_p[a b - c] - assert 1 == 2\nFAILED tests/t.py::test_q[[x]-1] - boom\n"
    assert FL.failed_ids("python -m pytest", out) == ["tests/t.py::test_p[a b - c]", "tests/t.py::test_q[[x]-1]"]


def test_more_than_five_failures_is_not_a_flake():
    out = "".join(f"FAILED tests/t.py::test_{i} - x\n" for i in range(6))
    assert FL.failed_ids("pytest", out) == []
    assert len(FL.failed_ids("pytest", out.replace("test_5", "test_0"))) == 5


def test_no_named_failure_means_no_ids():
    assert FL.failed_ids("pytest", "1 failed in 0.1s\n") == []
    assert FL.failed_ids("pytest", "") == []
    assert FL.failed_ids("pytest", "FAILED (failures=1)\n") == []        # unittest's summary names nothing


def test_jest_and_vitest_name_files():
    out = "FAIL src/a.test.ts\n  ✕ adds (3 ms)\nPASS src/b.test.ts\n FAIL  src/c.spec.js\n"
    assert FL.failed_ids("npx jest", out) == ["src/a.test.ts", "src/c.spec.js"]


def test_go_tests_are_named_with_their_package():
    out = ("--- FAIL: TestA (0.00s)\n    --- FAIL: TestA/sub (0.00s)\n--- FAIL: TestB (0.01s)\nFAIL\nFAIL\texample.com/x/p\t0.02s\n")
    assert FL.failed_ids("go test ./...", out) == ["example.com/x/p::TestA", "example.com/x/p::TestB"]
    assert FL.failed_ids("go test ./...", "--- FAIL: TestA (0.00s)\nFAIL\n") == []      # package unknown: unsure


# ---- rerun_cmd

P = ["tests/test_a.py::test_x"]


@pytest.mark.parametrize("cmd,want", [
    ("pytest", "pytest -q -p no:randomly tests/test_a.py::test_x"),
    ("python -m pytest tests -x -k foo -v", "python -m pytest -q -p no:randomly tests/test_a.py::test_x"),
    ("python3 -m pytest -c cfg.ini -o addopts= -p no:cacheprovider --rootdir=. tests/",
     "python3 -m pytest -c cfg.ini -o addopts= -p no:cacheprovider --rootdir=. -q -p no:randomly "
     "tests/test_a.py::test_x"),
    ("uv run pytest tests", "uv run pytest -q -p no:randomly tests/test_a.py::test_x"),
    ("poetry run pytest", "poetry run pytest -q -p no:randomly tests/test_a.py::test_x"),
    ("cd app && pytest tests", "cd app && pytest -q -p no:randomly tests/test_a.py::test_x"),
    ("MH_X=1 pytest tests", "MH_X=1 pytest -q -p no:randomly tests/test_a.py::test_x"),
])
def test_pytest_rerun_commands(cmd, want):
    assert FL.rerun_cmd(cmd, P) == want


def test_ids_with_spaces_and_brackets_are_quoted():
    got = FL.rerun_cmd("pytest", ["tests/t.py::test_p[a b]"])
    assert got == "pytest -q -p no:randomly 'tests/t.py::test_p[a b]'"


@pytest.mark.parametrize("cmd", [
    "pytest | tee out.txt", "pytest; echo done", "pytest || true", "pytest > out.txt", "pytest 2>&1 | tail -5",
    "pytest &", "pytest `which x`", "pytest $(echo x)", "make test", "tox", "FOO=$X pytest", "cd a && cd b && pytest",
    "echo hi && pytest", "", "cargo test",
])
def test_anything_unsure_is_not_rerun(cmd):
    assert FL.rerun_cmd(cmd, P) is None


def test_no_ids_or_too_many_ids_is_not_rerun():
    assert FL.rerun_cmd("pytest", []) is None
    assert FL.rerun_cmd("pytest", [f"t.py::t{i}" for i in range(6)]) is None


def test_jest_and_vitest_rerun_the_files():
    assert FL.rerun_cmd("npx jest --coverage", ["src/a.test.ts"]) == "npx jest src/a.test.ts"
    assert FL.rerun_cmd("npx vitest", ["a.spec.ts"]) == "npx vitest run a.spec.ts"
    assert FL.rerun_cmd("npm test", ["a.test.js"]) == "npm test -- a.test.js"
    assert FL.rerun_cmd("yarn test", ["a.test.js"]) == "yarn test a.test.js"


def test_go_reruns_the_named_tests_in_their_package():
    ids = ["example.com/x/p::TestA", "example.com/x/p::TestB"]
    assert FL.rerun_cmd("go test ./... -race", ids) == "go test -race example.com/x/p -run '^(TestA|TestB)$' -count=1"
    assert FL.rerun_cmd("go test ./...", ["a::TestA", "b::TestB"]) is None        # two packages


# ---- agent loop

FLAKY_TEST = ("import os\n\n"
              "def test_f():\n"
              "    m = os.path.join(os.path.dirname(__file__), '.seen')\n"
              "    if not os.path.exists(m):\n"
              "        open(m, 'w').close()\n"
              "        assert False, 'first run only'\n")
ALWAYS_FAILS = "def test_f():\n    assert 1 == 2\n"
RUN = "python3 -m pytest -q -p no:cacheprovider tests"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_ESCALATE_MODEL", "MH_STUCK_NOTE",
              "MH_FLAKE_CHECK"):
        monkeypatch.delenv(v, raising=False)


def _repo(tmp_path, test_src):
    r = tmp_path / "proj"
    (r / "tests").mkdir(parents=True)
    (r / "a.py").write_text("def f():\n    return 1\n")
    (r / "tests" / "test_a.py").write_text(test_src)
    subprocess.run(["git", "-C", str(r), "init", "-q"], check=True, capture_output=True)
    return r


def _scripted(root, script, events=None):
    a = Agent(str(root), mode="auto", profile="code", emit=(events.append if events is not None else (lambda e: None)))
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
        "name": "write_file", "arguments": json.dumps({"path": "a.py", "content": f"def f():\n    return {n}\n"})}}]}


def _tool_texts(a):
    return [str(m.get("content")) for m in a.messages if m["role"] == "tool"]


def test_a_test_that_passes_when_run_again_gets_the_flaky_note_and_no_stuck_note(tmp_path):
    r = _repo(tmp_path, FLAKY_TEST)
    replies = {0: _bash(0, RUN), 1: {"content": "The test is flaky; no code change needed."}}
    events = []
    a = _scripted(r, lambda n, body: replies[n], events)
    a.send("run the tests")
    first = _tool_texts(a)[0]
    assert "1 failed" in first and "this looks like a flaky test" in first and "tests/test_a.py::test_f" in first
    assert ST.REPEAT_NOTE not in first and FL.SAME_NOTE not in first
    assert any(e.get("type") == "status" and "Re-running the failed tests once" in e.get("text", "") for e in events)
    kinds = [c["kind"] for c in a.ws.commands]
    assert kinds == ["bash", "flake-rerun"]
    rerun = a.ws.commands[1]
    assert rerun["code"] == 0 and "tests/test_a.py::test_f" in rerun["cmd"] and "no:randomly" in rerun["cmd"]
    assert a.ws.edits == 0


def test_a_test_that_always_fails_says_same_failure(tmp_path):
    r = _repo(tmp_path, ALWAYS_FAILS)
    replies = {0: _bash(0, RUN), 1: {"content": "It fails for real."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("run the tests")
    first = _tool_texts(a)[0]
    assert FL.SAME_NOTE in first and "flaky test" not in first
    assert [c["kind"] for c in a.ws.commands] == ["bash", "flake-rerun"]


def test_the_same_failure_again_in_the_turn_is_not_rerun_and_still_counts_for_the_stuck_note(tmp_path):
    r = _repo(tmp_path, ALWAYS_FAILS)
    replies = {0: _bash(0, RUN), 1: _write(1, 2), 2: _bash(2, RUN), 3: {"content": "Still failing."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    assert [c["kind"] for c in a.ws.commands] == ["bash", "flake-rerun", "bash"]
    runs = [t for t in _tool_texts(a) if "1 failed" in t]
    assert ST.REPEAT_NOTE in runs[1] and FL.SAME_NOTE not in runs[1]


def test_the_switch_turns_the_rerun_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FLAKE_CHECK", "0")
    r = _repo(tmp_path, FLAKY_TEST)
    replies = {0: _bash(0, RUN), 1: {"content": "It fails."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("run the tests")
    assert [c["kind"] for c in a.ws.commands] == ["bash"]
    assert "flaky" not in _tool_texts(a)[0]


def test_a_request_for_a_report_hears_that_a_test_is_flaky_too(tmp_path):
    """"tell me what the test run shows": that a failure goes away on a second run is part of the answer."""
    r = _repo(tmp_path, FLAKY_TEST)
    replies = {0: _bash(0, RUN), 1: {"content": "It fails."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("tell me what the test run shows")
    assert "flake-rerun" in [c["kind"] for c in a.ws.commands]


def test_a_passing_run_is_not_rerun(tmp_path):
    r = _repo(tmp_path, "def test_f():\n    assert True\n")
    replies = {0: _bash(0, RUN), 1: {"content": "Passes."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("run the tests")
    assert [c["kind"] for c in a.ws.commands] == ["bash"]


def test_a_command_that_is_not_a_check_is_not_rerun(tmp_path):
    r = _repo(tmp_path, FLAKY_TEST)
    replies = {0: _bash(0, "echo 'FAILED tests/test_a.py::test_f - x'; exit 1"), 1: {"content": "ok"}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("run it")
    assert [c["kind"] for c in a.ws.commands] == ["bash"]


def test_at_most_two_reruns_per_turn(tmp_path):
    r = _repo(tmp_path, ALWAYS_FAILS)
    (r / "tests" / "test_b.py").write_text(ALWAYS_FAILS)
    (r / "tests" / "test_c.py").write_text(ALWAYS_FAILS)
    cmds = [f"python3 -m pytest -q -p no:cacheprovider tests/test_{x}.py" for x in "abc"]
    replies = {0: _bash(0, cmds[0]), 1: _bash(1, cmds[1]), 2: _bash(2, cmds[2]), 3: {"content": "All fail."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("run the tests")
    assert [c["kind"] for c in a.ws.commands].count("flake-rerun") == 2


def test_a_check_that_passed_before_with_no_edit_says_so(tmp_path):
    r = _repo(tmp_path, FLAKY_TEST)
    replies = {0: _bash(0, RUN), 1: {"content": "ok"}}
    a = _scripted(r, lambda n, body: replies[n])
    a.ws.commands.append({"cmd": RUN, "code": 0, "kind": "bash", "after_edit": a.ws.edits})
    a.send("run the tests")
    assert "passed at the previous run with no change in between" in _tool_texts(a)[0]


def test_a_rerun_is_not_the_check_that_covers_an_edit(tmp_path):
    """edit, a failing run that passes again (flaky), then "Done.": the subset re-run does not count as a check after
    the edit, and the turn is not closed on it by the finish checks."""
    r = _repo(tmp_path, FLAKY_TEST)
    replies = {0: _write(0, 2), 1: _bash(1, RUN), 2: {"content": "Done."},
               3: {"content": "The test failed once and passed again unchanged: it is flaky."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("change f to return 2")
    rerun = [c for c in a.ws.commands if c["kind"] == "flake-rerun"]
    assert len(rerun) == 1 and rerun[0]["after_edit"] < a.ws.edits
    # the last real check failed after the edit, so "Done." is sent back once, as without a re-run
    assert len(a.bodies) >= 4
    assert any("[meshpool]" in str(m.get("content")) and m["role"] == "user" for m in a.messages[1:])


def test_critic_ignores_a_flake_rerun():
    edits = 2
    cmds = [{"cmd": "pytest -q tests", "code": 1, "kind": "bash", "after_edit": 1},
            {"cmd": "pytest -q -p no:randomly tests/t.py::t", "code": 0, "kind": "flake-rerun", "after_edit": 2}]
    assert CR.has_check is not None
    why = CR.verdict(["a.py"], cmds, edits, _is_test_cmd)
    assert "after the last test run" in why                      # the real last run was before the edit
    only = [cmds[1]]
    assert CR.unchecked_verdict(["a.py"], only, edits, _is_test_cmd, Path(__file__).resolve().parents[1])


# ---- CI

REPORT = ("[meshpool] GitHub Actions on o/r for abc finished after 1m: 1 of 1 failed.\n- ci: failure (https://x)\n\n"
          "Failed job: test (step: Run tests)\nFAILED tests/test_a.py::test_f - assert 1 == 2\n")


def test_ci_failure_of_tests_that_pass_locally_says_so():
    local = [{"cmd": "python -m pytest -q tests", "code": 0, "kind": "bash", "after_edit": 3}]
    assert CI.local_pass_note(REPORT, local, 3, _is_test_cmd) == CI.LOCAL_PASS


@pytest.mark.parametrize("local", [
    [{"cmd": "python -m pytest -q tests", "code": 1, "kind": "bash", "after_edit": 3}],          # failed here too
    [{"cmd": "python -m pytest -q tests", "code": 0, "kind": "bash", "after_edit": 2}],          # before the last edit
    [{"cmd": "python -m pytest -q tests/test_a.py::test_f", "code": 0, "kind": "bash", "after_edit": 3}],   # a part
    [{"cmd": "pytest -q tests/t.py::t", "code": 0, "kind": "flake-rerun", "after_edit": 3}],
    [],
])
def test_ci_note_is_not_added_without_a_full_local_pass(local):
    assert CI.local_pass_note(REPORT, local, 3, _is_test_cmd) == ""


def test_ci_note_needs_a_failure_and_named_tests(monkeypatch):
    local = [{"cmd": "python -m pytest -q tests", "code": 0, "kind": "bash", "after_edit": 3}]
    assert CI.local_pass_note("all passed.", local, 3, _is_test_cmd) == ""
    assert CI.local_pass_note(REPORT.replace("FAILED tests", "x tests"), local, 3, _is_test_cmd) == ""
    monkeypatch.setenv("MH_FLAKE_CHECK", "0")
    assert CI.local_pass_note(REPORT, local, 3, _is_test_cmd) == ""
