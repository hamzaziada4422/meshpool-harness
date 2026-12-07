"""Running a stubborn failing check on the base commit (agent/basecheck.py): base_ref, compare, the temporary worktree,
and the notes a scripted agent gets at the first repeat. Every repo is a real git repo in tmp_path; the model is a
script. No network."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness.agent import basecheck as BC  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import critic as CR  # noqa: E402
from meshpool_harness.agent import stuck as ST  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

RUN = "python3 -m pytest -q -p no:cacheprovider tests"
PYTEST_A = """tests/test_a.py F                                                         [100%]
>       assert f() == 99
E       assert 1 == 99
FAILED tests/test_a.py::test_f - assert 1 == 99
1 failed in 0.12s
"""


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    monkeypatch.setenv("MH_FRESH_DIAG", "0")
    monkeypatch.setenv("MH_FLAKE_CHECK", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_ESCALATE_MODEL", "MH_STUCK_NOTE",
              "MH_BASE_CHECK", "MH_BASE_CHECK_MAX_S"):
        monkeypatch.delenv(v, raising=False)


def _git(r, *args):
    # identity set per command, never in a global or the repo's own config
    subprocess.run(["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def _commit(r, msg="c"):
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", msg)


def _repo(tmp_path, name="proj", value=99):
    """A repo whose one test passes at the first commit (f() returns 99)."""
    r = tmp_path / name
    (r / "tests").mkdir(parents=True)
    (r / "a.py").write_text(f"def f():\n    return {value}\n")
    (r / "tests" / "test_a.py").write_text("from a import f\n\ndef test_f():\n    assert f() == 99\n")
    _git(r, "init", "-q", "-b", "main")
    _commit(r, "first")
    return r


def _worktrees(r):
    out = subprocess.run(["git", "-C", str(r), "worktree", "list", "--porcelain"], capture_output=True, text=True).stdout
    return [ln.split(" ", 1)[1] for ln in out.splitlines() if ln.startswith("worktree ")]


# ---- base_ref

def test_base_ref_not_git(tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    assert BC.base_ref(d) is None


def test_base_ref_git_without_a_commit(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    _git(d, "init", "-q")
    assert BC.base_ref(d) is None


def test_base_ref_clean_tree_is_none(tmp_path):
    assert BC.base_ref(_repo(tmp_path)) is None


def test_base_ref_uncommitted_only_is_head(tmp_path):
    r = _repo(tmp_path)
    head = subprocess.run(["git", "-C", str(r), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    (r / "a.py").write_text("def f():\n    return 1\n")
    assert BC.base_ref(r) == head


def test_base_ref_branch_with_commits_is_the_merge_base(tmp_path):
    r = _repo(tmp_path)
    base = subprocess.run(["git", "-C", str(r), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    _git(r, "checkout", "-q", "-b", "work")
    (r / "a.py").write_text("def f():\n    return 1\n")
    _commit(r, "mine")
    assert BC.base_ref(r) == base
    (r / "b.py").write_text("x = 1\n")                       # uncommitted edits on top do not move the base
    assert BC.base_ref(r) == base


def test_base_ref_prefers_origin_head_over_local_main(tmp_path):
    r = _repo(tmp_path)
    base = subprocess.run(["git", "-C", str(r), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    _git(r, "update-ref", "refs/remotes/origin/main", base)
    _git(r, "checkout", "-q", "-b", "work")
    (r / "a.py").write_text("def f():\n    return 1\n")
    _commit(r, "mine")
    _git(r, "branch", "-f", "main", "work")                 # the local main moved with us; origin/main did not
    assert BC.base_ref(r) == base


# ---- compare

def test_compare_cases():
    cmd = "python -m pytest -q"
    other = PYTEST_A.replace("test_f", "test_g")
    assert BC.compare(cmd, PYTEST_A, {"code": 1, "out": PYTEST_A.replace("0.12s", "9.9s")}) == "preexisting"
    assert BC.compare(cmd, PYTEST_A, {"code": 0, "out": "1 passed in 0.01s"}) == "introduced"
    assert BC.compare(cmd, PYTEST_A, {"code": 1, "out": other}) == "different"
    assert BC.compare(cmd, PYTEST_A, {"code": 124, "out": "[timed out after 60s]"}) == "inconclusive"
    assert BC.compare(cmd, PYTEST_A, {"code": None, "out": ""}) == "inconclusive"
    assert BC.compare(cmd, PYTEST_A, {"code": 5, "out": "no tests ran in 0.01s"}) == "inconclusive"
    assert BC.compare(cmd, PYTEST_A, {"code": 2, "out": "ERROR collecting tests/t.py\nModuleNotFoundError: x"}) \
        == "inconclusive"
    assert BC.compare(cmd, PYTEST_A, {"code": 1, "out": "something odd happened"}) == "inconclusive"


def test_compare_same_failing_ids_with_other_messages_is_preexisting():
    cmd = "pytest -q"
    now = "FAILED tests/test_a.py::test_f - assert 1 == 99\nE   assert 1 == 99\n"
    base = "FAILED tests/test_a.py::test_f - assert 2 == 99\nE   assert 2 == 99\n"
    assert BC.compare(cmd, now, {"code": 1, "out": base}) == "preexisting"


def test_note_texts():
    ref = "abcdef0123456789"
    res = {"code": 1, "out": "E   assert 2 == 3\n"}
    assert "abcdef01 (before your changes)" in BC.note("preexisting", ref, res)
    assert "git diff abcdef01 --" in BC.note("introduced", ref, res)
    assert "E assert 2 == 3" in BC.note("different", ref, res)
    assert BC.note("inconclusive", ref, {"code": 124, "out": ""}) == ""
    missing = {"code": 1, "out": "FileNotFoundError: No such file or directory: 'local.cfg'"}
    assert "missing from a clean checkout" in BC.note("different", ref, missing)
    for t in (BC.PREEXISTING_NOTE, BC.INTRODUCED_NOTE, BC.DIFFERENT_NOTE, BC.MISSING_NOTE):
        assert t.startswith("[meshpool] ") and "—" not in t


# ---- the worktree

def test_run_on_base_runs_on_the_base_and_removes_the_worktree(tmp_path):
    r = _repo(tmp_path)
    ref = BC.base_ref(r) or subprocess.run(["git", "-C", str(r), "rev-parse", "HEAD"], capture_output=True,
                                           text=True).stdout.strip()
    (r / "a.py").write_text("def f():\n    return 1\n")
    seen = {}

    def runner(cmd, cwd, t):
        seen["cwd"] = cwd
        seen["a"] = Path(cwd, "a.py").read_text()               # the base's file, not the edited one
        seen["listed"] = _worktrees(r)
        return "ok", 0
    res = BC.run_on_base(r, ref, "x", ".", 5, runner)
    assert res["code"] == 0 and "return 99" in seen["a"]
    assert not str(seen["cwd"]).startswith(str(r))             # outside the project
    assert any(Path(w).resolve() == Path(seen["cwd"]).resolve() for w in seen["listed"])
    assert not Path(seen["cwd"]).exists()
    assert len(_worktrees(r)) == 1
    assert (r / "a.py").read_text().endswith("return 1\n")      # the project itself is untouched


def test_run_on_base_removes_the_worktree_when_the_runner_raises(tmp_path):
    r = _repo(tmp_path)
    seen = {}

    def runner(cmd, cwd, t):
        seen["cwd"] = cwd
        raise RuntimeError("boom")
    with pytest.raises(RuntimeError):
        BC.run_on_base(r, "HEAD", "x", ".", 5, runner)
    assert not Path(seen["cwd"]).exists() and len(_worktrees(r)) == 1


def test_run_on_base_with_a_bad_ref_gives_no_result(tmp_path):
    r = _repo(tmp_path)
    called = []
    res = BC.run_on_base(r, "no-such-ref", "x", ".", 5, lambda *a: called.append(a) or ("", 0))
    assert res["code"] is None and not called and len(_worktrees(r)) == 1


def test_run_on_base_uses_the_same_relative_folder(tmp_path):
    r = _repo(tmp_path)
    (r / "sub").mkdir()
    (r / "sub" / "m.txt").write_text("x")
    _commit(r, "sub")
    seen = {}
    BC.run_on_base(r, "HEAD", "x", "sub", 5, lambda c, cwd, t: seen.update(has=os.path.exists(cwd + "/m.txt")) or ("", 0))
    assert seen["has"]
    assert BC.cwd_rel(r, r / "sub") == "sub" and BC.cwd_rel(r, None) == "."
    assert BC.cwd_rel(r, tmp_path) is None


# ---- a scripted agent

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


def _write(i, n, value=1):
    return {"content": "", "tool_calls": [{"id": f"w{i}", "type": "function", "function": {
        "name": "write_file", "arguments": json.dumps({"path": "a.py",
                                                       "content": f"def f():\n    return {value}  # try {n}\n"})}}]}


def _tool_texts(a):
    return [str(m.get("content")) for m in a.messages if m["role"] == "tool"]


def _repeat(a):
    return [t for t in _tool_texts(a) if ST.REPEAT_NOTE in t]


def _two_failures(tmp_path):
    # the first edit makes the check fail (or changes nothing where it already failed); the second misses the cause
    return {0: _write(0, 1), 1: _bash(1, RUN), 2: _write(2, 2), 3: _bash(3, RUN), 4: {"content": "It still fails."}}


def test_a_failure_the_edit_caused_is_called_introduced(tmp_path):
    r = _repo(tmp_path)                        # passes at the first commit; the edit breaks it
    replies = _two_failures(tmp_path)
    events = []
    a = _scripted(r, lambda n, body: replies[n], events)
    a.send("fix f so that the test passes")
    hit = _repeat(a)
    assert len(hit) == 1 and "this check passes, so something you changed broke it" in hit[0]
    assert any(e.get("text") == BC.STATUS for e in events)
    assert len(_worktrees(r)) == 1


def test_a_failure_that_was_already_there_is_called_preexisting(tmp_path):
    r = _repo(tmp_path, value=1)               # the test fails on the first commit already
    replies = _two_failures(tmp_path)
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    hit = _repeat(a)
    assert len(hit) == 1 and "so your edits did not cause it" in hit[0]
    assert len(_worktrees(r)) == 1


def test_the_base_run_is_logged_and_does_not_cover_the_edit(tmp_path):
    r = _repo(tmp_path)
    replies = _two_failures(tmp_path)
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    base = [c for c in a.ws.commands if c.get("kind") == BC.KIND]
    assert len(base) == 1 and base[0]["after_edit"] == -1 and base[0]["cmd"] == RUN
    assert base[0]["cwd"] and not str(base[0]["cwd"]).startswith(str(r))
    edits = a.ws.edits
    assert edits > 0
    # only the base run is at hand: a check that "ran after the edit" must not be found in it
    only = [dict(base[0])]
    assert CR.unchecked_verdict(["a.py"], only, edits, core._is_test_cmd, r) != ""
    assert CR.verdict("fix the code", ["a.py"], only, edits, core._is_test_cmd) == ""


def test_the_switch_turns_the_base_run_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_BASE_CHECK", "0")
    r = _repo(tmp_path)
    replies = _two_failures(tmp_path)
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    assert len(_repeat(a)) == 1 and not any(c.get("kind") == BC.KIND for c in a.ws.commands)
    assert not any("before your changes" in t for t in _tool_texts(a))


def test_a_slow_check_is_not_run_on_the_base(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_BASE_CHECK_MAX_S", "0.05")
    r = _repo(tmp_path)
    real = Agent._base_check

    def slow(self, last, out, sig):                          # the check "took" longer than the limit
        return real(self, dict(last, secs=1.0), out, sig)
    monkeypatch.setattr(Agent, "_base_check", slow)
    replies = _two_failures(tmp_path)
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    assert len(_repeat(a)) == 1 and not any(c.get("kind") == BC.KIND for c in a.ws.commands)


def test_at_most_two_base_runs_per_chat(tmp_path, monkeypatch):
    r = _repo(tmp_path)
    (r / "tests" / "test_b.py").write_text("from a import f\n\ndef test_g():\n    assert f() == 98\n")
    _commit(r, "second test")                                # test_g fails on the base too
    cmds = [RUN + " -k test_f", RUN + " -k test_g", RUN + " -k 'test_f or test_g'"]
    replies, i = {}, 0
    for c in cmds:                                            # three different failing checks, each run twice
        for n in range(2):
            replies[i], replies[i + 1] = _write(i, i), _bash(i + 1, c)
            i += 2
    replies[i] = {"content": "done"}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the tests pass")
    assert len([c for c in a.ws.commands if c.get("kind") == BC.KIND]) == 2


def test_the_same_failure_is_checked_once(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _write(0, 1), 1: _bash(1, RUN), 2: _write(2, 2), 3: _bash(3, RUN), 4: _write(4, 3), 5: _bash(5, RUN),
               6: {"content": "It still fails."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    assert len([c for c in a.ws.commands if c.get("kind") == BC.KIND]) == 1


def test_no_base_run_without_a_base(tmp_path):
    r = tmp_path / "plain"
    (r / "tests").mkdir(parents=True)
    (r / "a.py").write_text("def f():\n    return 1\n")
    (r / "tests" / "test_a.py").write_text("from a import f\n\ndef test_f():\n    assert f() == 99\n")
    replies = _two_failures(tmp_path)
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    assert len(_repeat(a)) == 1 and not any(c.get("kind") == BC.KIND for c in a.ws.commands)


def test_the_fresh_diagnosis_context_carries_the_base_line():
    ctx = ST.fresh_context("pytest", "E boom", "", "", BC.context_line("preexisting", "abcdef0123"))
    assert "fails the same way on abcdef01" in ctx
    assert ST.fresh_context("pytest", "E boom", "", "") == ST.fresh_context("pytest", "E boom", "", "", "")
