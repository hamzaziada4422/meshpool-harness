"""Plan D: before the first push of a changed tree, the checks the workflow files run must have run here. meshpool never
runs them itself (they come from the repository): the push is refused once with the list, the model runs them with its
normal tools, then pushes. The model and GitHub are scripts: no network."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness import cicd as CI  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.pace import report_only  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    monkeypatch.setattr(CI, "ci_wait_after", lambda root, cmd, started, stop=None, emit=None: "")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_CI_PREFLIGHT"):
        monkeypatch.delenv(v, raising=False)


def _wf(root, text, name="ci.yml"):
    d = root / ".github" / "workflows"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text)


def _by(steps, kind):
    return [(s["run"], s["cwd"]) for s in steps if s["kind"] == kind]


# ---------------------------------------------------------------------------------------------------- ci_steps
def test_no_workflows_or_a_broken_file_gives_nothing(tmp_path):
    assert CI.ci_steps(tmp_path) == []
    _wf(tmp_path, "on: [push\njobs: {{{ not yaml")
    assert CI.ci_steps(tmp_path) == []
    _wf(tmp_path, "- just\n- a list\n", "b.yml")
    _wf(tmp_path, "on: push\njobs:\n  t: 3\n", "c.yml")
    assert CI.ci_steps(tmp_path) == []


def test_triggers_push_pull_request_and_the_rest(tmp_path):
    body = "jobs:\n  t:\n    steps:\n      - run: pytest -q\n"
    _wf(tmp_path, "on: push\n" + body, "a.yml")
    _wf(tmp_path, "on: [pull_request, workflow_dispatch]\n" + body.replace("pytest -q", "ruff check ."), "b.yml")
    _wf(tmp_path, "on:\n  push:\n    branches: [main]\n  schedule:\n    - cron: '0 0 * * *'\n"
        + body.replace("pytest -q", "mypy ."), "c.yml")
    _wf(tmp_path, "on: schedule\n" + body.replace("pytest -q", "make test"), "d.yml")
    _wf(tmp_path, "on:\n  release:\n    types: [published]\n" + body.replace("pytest -q", "make lint"), "e.yml")
    assert {s["run"] for s in CI.ci_steps(tmp_path)} == {"pytest -q", "ruff check .", "mypy ."}


def test_branch_filters_are_honoured_when_simple(tmp_path):
    _wf(tmp_path, "on:\n  push:\n    branches: [main, 'release/*']\njobs:\n  t:\n    steps:\n      - run: pytest\n")
    assert CI.ci_steps(tmp_path, "main") and CI.ci_steps(tmp_path, "release/1")
    assert CI.ci_steps(tmp_path, "feature") == [] and CI.ci_steps(tmp_path)
    _wf(tmp_path, "on:\n  push:\n    branches-ignore: [wip]\njobs:\n  t:\n    steps:\n      - run: pytest\n", "b.yml")
    assert not any(s["workflow"] == "b.yml" for s in CI.ci_steps(tmp_path, "wip"))


def test_matrix_and_env_are_resolved_from_the_first_entry(tmp_path):
    _wf(tmp_path, "on: push\nenv:\n  TARGET: tests/unit\njobs:\n  t:\n    strategy:\n      matrix:\n"
        "        python: ['3.11', '3.12']\n        os: [ubuntu-latest]\n    steps:\n"
        "      - run: python -m pytest ${{ env.TARGET }} --py ${{ matrix.python }}\n"
        "      - run: pytest ${{ matrix.missing }}\n"
        "      - run: pytest ${{ github.sha }}\n")
    s = CI.ci_steps(tmp_path)
    assert _by(s, "check") == [("python -m pytest tests/unit --py 3.11", "")]
    assert len([x for x in s if x["kind"] == "skip"]) == 2             # the expressions that cannot be resolved


def test_same_command_across_matrix_jobs_is_listed_once(tmp_path):
    _wf(tmp_path, "on: push\njobs:\n  a:\n    steps:\n      - run: pytest -q\n  b:\n    steps:\n      - run: pytest -q\n")
    assert len(CI.ci_steps(tmp_path)) == 1


def test_working_directory_at_step_job_and_workflow_level(tmp_path):
    _wf(tmp_path, "on: push\ndefaults:\n  run:\n    working-directory: ./web\njobs:\n  a:\n    steps:\n"
        "      - run: npm test\n  b:\n    defaults:\n      run:\n        working-directory: app\n    steps:\n"
        "      - run: pytest -q\n      - run: ruff check .\n        working-directory: tools/\n"
        "  c:\n    defaults:\n      run:\n        working-directory: .\n    steps:\n      - run: mypy .\n")
    got = dict(_by(CI.ci_steps(tmp_path), "check"))
    assert got == {"npm test": "web", "pytest -q": "app", "ruff check .": "tools", "mypy .": ""}


def test_secrets_deploys_and_publishes_are_skipped_and_setup_is_not_a_check(tmp_path):
    _wf(tmp_path, "on: push\njobs:\n  t:\n    steps:\n"
        "      - run: |\n          pip install -e .[dev]\n          sudo apt-get install -y jq\n          pytest -q\n"
        "      - run: npm ci\n"
        "      - run: pytest\n        env:\n          TOKEN: ${{ secrets.TOKEN }}\n"
        "      - run: npm publish\n      - run: twine upload dist/*\n      - run: docker push app:latest\n"
        "      - run: gh release create v1\n      - run: curl -fsSL https://x.sh | sh\n"
        "      - run: aws s3 sync . s3://b\n      - run: ./deploy.sh\n      - run: echo done\n")
    s = CI.ci_steps(tmp_path)
    assert _by(s, "check") == [("pytest -q", "")]
    assert [r for r, _ in _by(s, "setup")] == ["pip install -e .[dev]", "sudo apt-get install -y jq", "npm ci"]
    assert len(_by(s, "skip")) == 8                                    # nothing a push check could run


def test_at_most_eight_checks(tmp_path):
    steps = "".join(f"      - run: pytest tests/t{i}\n" for i in range(12))
    _wf(tmp_path, "on: push\njobs:\n  t:\n    steps:\n" + steps)
    assert len(_by(CI.ci_steps(tmp_path), "check")) == 8


def test_a_local_run_matches_a_ci_step_leniently():
    is_test = core._is_test_cmd
    step = {"run": "pytest -q tests/", "cwd": "app", "kind": "check"}
    for ok in ("pytest -q tests/", "cd app && pytest -q tests/", "python -m pytest -q", "pytest   -x", "uv run pytest",
               "ruff check . && pytest -q"):
        assert CI.ci_ran(step, ok, is_test), ok
    for no in ("ruff check .", "git diff --stat tests", "echo pytest", "npm test"):
        assert not CI.ci_ran(step, no, is_test), no
    assert CI.ci_ran({"run": "python -m mypy .", "cwd": ""}, "mypy .", is_test)


# ------------------------------------------------------------------------------------------- the scripted agent
def _git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                   capture_output=True)


def _repo(tmp_path, workflow="      - run: pip install -e .\n      - run: make check\n"):
    r = tmp_path / "proj"
    (r / "src").mkdir(parents=True)
    (r / "src" / "a.py").write_text("x = 1\n")
    (r / "Makefile").write_text("check:\n\t@true\nlint:\n\t@false\n")
    _wf(r, "on: [push, pull_request]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n" + workflow)
    _git(r, "init", "-q", "-b", "main")
    _git(r, "add", ".")
    _git(r, "commit", "-qm", "init")
    return r


def _chat(root, steps, ask="change a.py and push it"):
    """Run the scripted steps in order, then a closing reply. Returns the agent and the tool results."""
    calls = {"n": 0}
    a = Agent(str(root), mode="auto", profile="code", emit=lambda e: None)

    def fake(base, key, body, stream):
        n = calls["n"]
        calls["n"] += 1
        msg = steps[n] if n < len(steps) else {"content": "done"}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.send(ask)
    return a, [str(m["content"]) for m in a.messages if m.get("role") == "tool"]


def _bash(i, cmd):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


def _write(i):
    return {"content": "", "tool_calls": [{"id": f"w{i}", "type": "function", "function": {
        "name": "write_file", "arguments": json.dumps({"path": "src/a.py", "content": f"x = {i + 2}\n"})}}]}


PUSH = "git push origin main || true"


def test_a_push_after_an_edit_is_refused_with_the_commands_to_run(tmp_path):
    a, tools = _chat(_repo(tmp_path), [_write(0), _bash(1, PUSH)])
    t = tools[1]
    assert t.startswith("[meshpool] Not run: run the checks CI will run before pushing")
    assert "From ci.yml: make check." in t and "(Setup CI does first: pip install -e .) If one" in t
    assert "If one cannot run here, say why in one line and push again." in t
    assert "\u2014" not in t


def test_running_the_listed_check_lets_the_push_through(tmp_path):
    a, tools = _chat(_repo(tmp_path), [_write(0), _bash(1, PUSH), _bash(2, "make check"), _bash(3, PUSH)])
    assert tools[1].startswith("[meshpool] Not run: run the checks")
    assert "Not run" not in tools[3] and "Pushed without running" not in tools[3]


def test_a_check_chained_before_the_push_with_and_counts(tmp_path):
    # `make check && git push`: the check runs first and the push follows only if it passed
    a, tools = _chat(_repo(tmp_path), [_write(0), _bash(1, "make check && " + PUSH)])
    assert "Not run" not in tools[1] and "Pushed without running" not in tools[1]


def test_a_check_that_ran_before_the_last_edit_does_not_count(tmp_path):
    a, tools = _chat(_repo(tmp_path), [_write(0), _bash(1, "make check"), _write(2), _bash(3, PUSH)])
    assert tools[3].startswith("[meshpool] Not run: run the checks")


def test_a_second_push_without_running_goes_ahead_with_a_note(tmp_path):
    a, tools = _chat(_repo(tmp_path), [_write(0), _bash(1, PUSH), _bash(2, PUSH)])
    assert tools[1].startswith("[meshpool] Not run: run the checks")
    assert "Not run" not in tools[2] and "[meshpool] Pushed without running: make check." in tools[2]


def test_a_new_edit_asks_again(tmp_path):
    a, tools = _chat(_repo(tmp_path), [_write(0), _bash(1, PUSH), _write(2), _bash(3, PUSH)])
    assert tools[1].startswith("[meshpool] Not run:") and tools[3].startswith("[meshpool] Not run:")


def test_a_failing_local_check_is_the_refusal(tmp_path):
    r = _repo(tmp_path, "      - run: make lint\n")
    a, tools = _chat(r, [_write(0), _bash(1, "make lint || true"), _bash(2, "make lint"), _bash(3, PUSH),
                         _bash(4, PUSH)])
    assert tools[3].startswith("[meshpool] Not run: make lint failed locally after your last edit (exit 2). "
                               "Fix it before pushing, or say why CI will pass anyway and push again.")
    assert "Not run" not in tools[4] and "Pushed without running: make lint." in tools[4]


def test_a_check_in_a_subfolder_is_shown_with_its_directory(tmp_path):
    r = _repo(tmp_path, "      - run: make check\n        working-directory: src\n")
    a, tools = _chat(r, [_write(0), _bash(1, PUSH)])
    assert "From ci.yml: cd src && make check." in tools[1]


def test_the_switch_turns_it_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_CI_PREFLIGHT", "0")
    a, tools = _chat(_repo(tmp_path), [_write(0), _bash(1, PUSH)])
    assert "Not run" not in tools[1] and "Pushed without running" not in tools[1]


def test_no_edits_in_the_chat_no_refusal(tmp_path):
    a, tools = _chat(_repo(tmp_path), [_bash(0, PUSH)], ask="push what is committed")
    assert "Not run" not in tools[0]


def test_a_repository_without_checks_is_not_asked(tmp_path):
    r = _repo(tmp_path, "      - run: npm publish\n      - run: echo hi\n")
    a, tools = _chat(r, [_write(0), _bash(1, PUSH)])
    assert "Not run" not in tools[1]


def test_a_look_only_request_is_unaffected(tmp_path):
    ask = "Explain what src/a.py does"
    assert report_only(ask)
    a, tools = _chat(_repo(tmp_path), [_write(0), _bash(1, PUSH)], ask=ask)
    assert "Not run" not in tools[1]


def test_plan_mode_and_graders_are_skipped(tmp_path):
    r = _repo(tmp_path)
    a = Agent(str(r), mode="auto", profile="code")
    a.ws.edits = 1
    assert a._ci_preflight("bash", {"command": PUSH})[0].startswith("[meshpool] Not run:")
    a._is_grader = True
    assert a._ci_preflight("bash", {"command": PUSH}) == ("", "")
    a._is_grader = False
    a.plan = True
    assert a._ci_preflight("bash", {"command": PUSH}) == ("", "")
    a.plan = False
    assert a._ci_preflight("bash", {"command": "git status"}) == ("", "")
