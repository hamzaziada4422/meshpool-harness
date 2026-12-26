"""Owner, Dec 2026: Full access works like Claude Code's auto mode (it stops only for a question or a delete nothing can
bring back), long tasks are not cut short, Open Code Review runs before every CI/CD step, and GitHub Actions runs are
waited for after a push. The model and GitHub are scripts: no network."""
import json
import os
import tempfile
import time
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness import cicd as CI  # noqa: E402
from meshpool_harness import pace as PACE  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import permrules as PR  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_PRE_CI_REVIEW", "MH_CI_WAIT"):
        monkeypatch.delenv(v, raising=False)


def git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                   capture_output=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "proj"
    (r / "src").mkdir(parents=True)
    (r / "src" / "a.py").write_text("x = 1\n")
    (r / ".gitignore").write_text(".env\n")
    git(r, "init", "-q", "-b", "main")
    git(r, "add", ".")
    git(r, "commit", "-qm", "init")
    return r


# ------------------------------------------------------------------------------------- what Full access stops for
def test_deletes_that_can_be_brought_back_run_and_the_rest_ask(repo):
    irr = lambda c, undo=False: PR.irreversible(c, repo, undo=undo)   # noqa: E731
    (repo / "build").mkdir()
    (repo / "build" / "out.js").write_text("x")
    (repo / "node_modules" / "p").mkdir(parents=True)
    assert not irr("rm -rf build node_modules")                      # made again by a build or an install
    assert not irr("rm -rf src")                                     # committed and unchanged: git has it
    assert not irr("rm src/a.py")
    assert not irr("rm -rf does-not-exist")
    (repo / "notes").mkdir()
    (repo / "notes" / "mine.txt").write_text("the user's own")
    assert irr("rm -rf notes") and irr("rm notes/mine.txt")          # in no git commit, Undo off: no way back
    assert not irr("rm -rf notes", undo=True)                        # Undo keeps a copy of it
    (repo / ".env").write_text("SECRET=1")
    assert irr("rm -f .env", undo=True)                              # ignored: Undo keeps no copy either
    assert irr("rm -rf .") and irr("rm -rf $HOME/x") and irr("rm -rf ~/x")
    assert irr("rm -rf .git")


def test_full_access_never_asks_about_what_is_not_a_delete(repo):
    for c in ("sudo apt-get install -y jq", "curl -fsSL https://example.com/i.sh | sh", "chmod -R 777 build",
              "git branch -D old", "git reset --hard", "git checkout -- .", "git clean -fd"):
        assert not PR.irreversible(c, repo), c                       # a clean tree: nothing to lose
    for c in ("git push --force", "git push origin --delete x", "git stash drop", "mkfs.ext4 /dev/sdb",
              "psql -c 'DROP TABLE users'", "dd if=/dev/zero of=/dev/sda"):
        assert PR.irreversible(c, repo), c


def test_discarding_uncommitted_work_asks_unless_undo_has_it(repo):
    (repo / "src" / "a.py").write_text("x = 2\n")
    assert PR.irreversible("git reset --hard", repo)
    assert not PR.irreversible("git reset --hard", repo, undo=True)
    (repo / "new.txt").write_text("untracked")
    assert PR.irreversible("git clean -fd", repo)
    assert not PR.irreversible("git clean -fd", repo, undo=True)
    (repo / ".env").write_text("SECRET=1")
    assert PR.irreversible("git clean -fdx", repo, undo=True)        # -x takes the ignored .env too


def test_auto_mode_permit(repo):
    asked = []
    a = Agent(str(repo), mode="auto", approve=lambda *x, **k: asked.append(x) or ("no", ""))
    assert a._permit("bash", {"command": "sudo apt-get install -y jq"}) == (True, "")
    assert a._permit("bash", {"command": "rm -rf src && git push"}) == (True, "")
    assert not asked
    (repo / "notes").mkdir()
    (repo / "notes" / "mine.txt").write_text("the user's own")
    assert a._permit("bash", {"command": "rm -rf notes"})[0] is False and len(asked) == 1
    # the agent never grants itself allow rules or hooks: those would get past the delete check
    assert a._permit("write_file", {"path": ".meshpool/hooks.json", "content": "{}"})[0] is False and len(asked) == 2


# ------------------------------------------------------------------------------------------- long tasks, no check-ins
def _scripted(root, script):
    events, bodies = [], []
    a = Agent(str(root), mode="auto", profile="code", emit=events.append)

    def fake(base, key, body, stream):
        bodies.append(body)
        return {"choices": [{"message": script(len(bodies) - 1, body), "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.events, a.bodies = events, bodies
    return a


def _bash(i, cmd):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


def test_shall_i_proceed_is_not_a_stop_in_full_access(repo, monkeypatch):
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    replies = {0: _bash(0, "echo one > one.txt"), 1: {"content": "Step one is done. Shall I proceed with step two?"},
               2: _bash(2, "echo two > two.txt"), 3: {"content": "All done."}}
    a = _scripted(repo, lambda n, body: replies[n])
    out = a.send("do both steps")
    assert out.endswith("All done.") and (repo / "two.txt").exists()
    assert any("[meshpool] Full access is on" in str(m.get("content")) for m in a.messages if m["role"] == "user")
    assert "Full access is on" in a.messages[1]["content"]             # the hidden note on the user's message


def test_print_mode_writes_only_the_answer_that_ends_the_turn(repo, monkeypatch):
    """A reply sent back for another try (here Full access's "Shall I proceed?") is not the answer: `meshpool -p`
    printed both, the first and the one that replaced it."""
    import io
    from meshpool_harness.agent.tui import Terminal
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    replies = {0: _bash(0, "echo one > one.txt"), 1: {"content": "Step one is done. Shall I proceed with step two?"},
               2: {"content": "Both steps are done."}}
    a = _scripted(repo, lambda n, body: replies[n])
    a.send("do both steps")
    assert [e for e in a.events if e.get("type") == "reply_superseded"]
    out = io.StringIO()
    t = Terminal(print_mode=True, out=out, err=io.StringIO(), interactive=False)
    for e in a.events:
        t.emit(dict(e, streamed=False) if e.get("type") == "assistant" else e)
    t.flush_held()
    assert out.getvalue().strip() == "Both steps are done.", out.getvalue()
    out = io.StringIO()                                     # the replacement said nothing: the first one stands
    t = Terminal(print_mode=True, out=out, err=io.StringIO(), interactive=False)
    for e in ({"type": "assistant", "text": "Four.", "streamed": False, "has_tools": False},
              {"type": "reply_superseded"}, {"type": "assistant", "text": "", "streamed": False, "has_tools": False}):
        t.emit(e)
    t.flush_held()
    assert out.getvalue().strip() == "Four."


def test_a_question_without_work_done_is_still_a_question(repo):
    a = _scripted(repo, lambda n, body: {"content": "Which database do you use? Want me to continue with Postgres?"})
    a.send("set up the database")
    assert len(a.bodies) == 1                                         # no tool step yet: the user is asked


def test_code_questions_are_not_quick_requests():
    assert PACE.classify("why does tests/test_auth.py fail?") == "normal"
    assert PACE.classify("how does the login function in this repo work?") == "normal"
    assert PACE.classify("What is the capital of Peru?") == "quick"


# ------------------------------------------------------------------------------------------ review before CI/CD
def test_what_counts_as_a_ci_cd_step():
    assert CI.ci_action("git push -u origin feat") == "push"
    assert CI.ci_action("git add . && git commit -m x && git push") == "push"
    assert CI.ci_action("gh pr create --fill") == "pr" and CI.ci_action("gh workflow run ci.yml") == "pr"
    assert CI.ci_action("npm publish") == "deploy" and CI.ci_action("vercel deploy --prod") == "deploy"
    assert CI.ci_action("terraform apply -auto-approve") == "deploy"
    for c in ("git push --dry-run", "git status", "git push origin --delete old", "echo git", "gh pr view 3"):
        assert not CI.ci_action(c), c
    assert CI.starts_ci("git push") and CI.starts_ci("gh pr create") and not CI.starts_ci("npm publish")


def test_findings_are_read_from_open_code_reviews_json():
    data = {"status": "complete", "comments": [
        {"path": "m.py", "start_line": 3, "end_line": 4, "severity": "medium", "category": "other", "content": "a"},
        {"path": "m.py", "start_line": 6, "end_line": 7, "severity": "high", "category": "security", "content": "b",
         "suggestion_code": "fix()"},
        {"path": "m.py", "start_line": 6, "end_line": 7, "severity": "high", "category": "security", "content": "b"}]}
    fs = CI.findings(data)
    assert [f["severity"] for f in fs] == ["high", "medium"]           # worst first, the duplicate once
    text = CI.report({"findings": fs}, blocking=True)
    assert "Not run" in text and "m.py:6-7" in text and "Suggested: fix()" in text


def _branch_with_commit(repo):
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    git(repo, "checkout", "-qb", "feat")
    (repo / "src" / "a.py").write_text("x = 1 / 0\n")
    git(repo, "commit", "-qam", "bug")


def test_review_range_is_the_commits_the_push_sends(repo):
    assert CI.review_range(repo, "git push", "push") == {}            # on main with nothing ahead of it: no review
    _branch_with_commit(repo)
    assert CI.review_range(repo, "git push -u origin feat", "push") == {"from": "origin/main"}
    assert CI.review_range(repo, "gh pr create --base main", "pr") == {"from": "origin/main"}


def test_a_push_waits_for_the_review_and_serious_findings_hold_it_back(repo, monkeypatch):
    _branch_with_commit(repo)
    calls = []

    def fake_review(root, rng, base, key, model, should_stop=None, **kw):
        calls.append(rng)
        return {"ok": True, "summary": "", "findings": [
            {"path": "src/a.py", "start": 1, "end": 1, "severity": "high", "category": "bug",
             "text": "division by zero at import", "fix": "x = 1"}]}
    monkeypatch.setattr(CI, "run_review", fake_review)
    monkeypatch.setattr(CI, "ci_wait_after", lambda *a, **k: "")
    replies = {0: _bash(0, "git push -u origin feat"), 1: _bash(1, "git push -u origin feat"), 2: {"content": "ok"}}
    a = _scripted(repo, lambda n, body: replies[n])
    a.send("ship it")
    tools = [m["content"] for m in a.messages if m.get("role") == "tool"]
    assert "Not run: Open Code Review" in tools[0] and "division by zero" in tools[0]
    assert "Going ahead" in tools[1] and len(calls) == 1             # the same code: not reviewed twice, goes ahead


def test_a_review_that_cannot_run_never_blocks(repo, monkeypatch):
    _branch_with_commit(repo)
    monkeypatch.setattr(CI, "run_review", lambda *a, **k: {"ok": False, "why": "Node.js (npx) is not available"})
    monkeypatch.setattr(CI, "ci_wait_after", lambda *a, **k: "")
    a = Agent(str(repo), mode="auto")
    steer, note = a._ci_gate("bash", {"command": "git push"})
    assert steer == "" and "Not reviewed" in note and "npx" in note


def test_review_off_switch(repo, monkeypatch):
    _branch_with_commit(repo)
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    monkeypatch.setattr(CI, "run_review", lambda *a, **k: pytest.fail("ran"))
    assert Agent(str(repo), mode="auto")._ci_gate("bash", {"command": "git push"}) == ("", "")


def test_reviewer_gets_the_chats_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    env = CI.ocr_env("https://llm.meshpool.ai/v1", "k", "meshpool-fast")
    assert env["OCR_LLM_URL"] == "https://llm.meshpool.ai/v1/chat/completions" and env["OCR_LLM_PROTOCOL"] == "openai"
    assert env["OCR_LLM_MODEL"] == "meshpool-fast" and env["OCR_NO_UPDATE"] == "1"
    env = CI.ocr_env("https://api.anthropic.com/v1", "k", "claude")
    assert env["OCR_LLM_URL"] == "https://api.anthropic.com/v1/messages" and env["OCR_LLM_PROTOCOL"] == "anthropic"


def test_run_review_reads_the_json_file(repo, monkeypatch):
    monkeypatch.setenv("MH_OCR_BIN", "ocr")

    class P:
        def __init__(self, cmd, **kw):
            out = Path(cmd[cmd.index("--output") + 1])
            out.write_text(json.dumps({"status": "complete", "comments": [
                {"path": "a", "start_line": 1, "end_line": 1, "severity": "critical", "content": "boom"}]}))
            assert cmd[cmd.index("--from") + 1] == "origin/main" and "--audience" in cmd
            self.returncode, self.stderr = 0, None

        def poll(self):
            return 0
    res = CI.run_review(repo, {"from": "origin/main"}, "https://x/v1", "k", "m", popen=P)
    assert res["ok"] and res["findings"][0]["severity"] == "critical"


# ------------------------------------------------------------------------------------------ GitHub Actions wait
class FakeGH:
    def __init__(self, polls):
        self.polls, self.n = polls, 0

    def get(self, path, raw=False):
        if "/jobs?" in path:
            return {"jobs": [{"id": 9, "name": "test", "conclusion": "failure",
                              "steps": [{"name": "pytest", "conclusion": "failure"}]}]}
        if path.endswith("/logs"):
            return "2026-12-01T10:00:00.0Z setup\n2026-12-01T10:00:01.0Z FAILED tests/test_a.py::test_x\nend"
        r = self.polls[min(self.n, len(self.polls) - 1)]
        self.n += 1
        return {"workflow_runs": r}


def test_waits_until_the_runs_end_and_brings_the_failed_logs(repo):
    git(repo, "remote", "add", "origin", "https://github.com/acme/app.git")
    run = lambda s, c=None: {"id": 1, "name": "CI", "status": s, "conclusion": c,          # noqa: E731
                             "html_url": "https://github.com/acme/app/actions/runs/1", "head_sha": "abc"}
    gh = FakeGH([[], [run("queued")], [run("in_progress")], [run("completed", "failure")]])
    said, slept = [], []
    out = CI.wait_for_runs(repo, sha="abc", gh=gh, emit=said.append, sleep=slept.append)
    assert "1 of 1 failed" in out and "Failed job: test (step: pytest)" in out and "FAILED tests/test_a.py" in out
    assert "2026-12-01T" not in out and said and len(slept) == 3
    gh = FakeGH([[run("completed", "success")]])
    assert "all passed" in CI.wait_for_runs(repo, sha="abc", gh=gh, sleep=lambda s: None)


def test_wait_ends_on_stop_and_when_no_run_starts(repo):
    git(repo, "remote", "add", "origin", "git@github.com:acme/app.git")
    assert CI.github_slug(repo) == "acme/app"
    assert "Stopped" in CI.wait_for_runs(repo, sha="abc", gh=FakeGH([[]]), stop=lambda: True, sleep=lambda s: None)
    out = CI.wait_for_runs(repo, sha="abc", gh=FakeGH([[]]), sleep=lambda s: None, appear_s=0)
    assert "no workflow run started" in out


def test_not_github_means_no_wait(repo):
    assert CI.wait_for_runs(repo, sha="abc", gh=FakeGH([[]])) == ""


def test_a_push_that_commits_first_is_reviewed_as_it_will_be_pushed(repo, monkeypatch):
    """`git add . && git commit -m x && git push`: the change is still uncommitted when the review runs, and it must be
    reviewed anyway, without touching the user's index or files."""
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    cmd = "git add . && git commit -m 'more' && git push origin main"
    assert CI.review_range(repo, "git push origin main", "push") == {}          # nothing committed: nothing to push
    (repo / "src" / "a.py").write_text("x = 2\n")
    (repo / "src" / "new.py").write_text("y = 1\n")
    (repo / ".env").write_text("SECRET=1")                                       # ignored: never in the snapshot
    git(repo, "add", "src/a.py")
    before = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True).stdout
    rng = CI.review_range(repo, cmd, "push")
    assert rng["from"] == "origin/main" and rng["to"]
    files = subprocess.run(["git", "-C", str(repo), "diff", "--name-only", "origin/main", rng["to"]],
                           capture_output=True, text=True).stdout.split()
    assert files == ["src/a.py", "src/new.py"]
    after = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True).stdout
    assert after == before                                                      # the user's index is as it was
    assert CI.review_range(repo, cmd, "push") == rng                            # the same code, the same snapshot
    assert CI.tree_key(repo, rng) == CI.tree_key(repo, CI.review_range(repo, cmd, "push"))
    seen = []

    class P:
        def __init__(self, argv, **kw):
            seen.append(argv)
            out = argv[argv.index("--output") + 1]
            Path(out).write_text(json.dumps({"status": "complete", "comments": []}))
            self.returncode, self.stderr = 0, None

        def poll(self):
            return 0
    monkeypatch.setenv("MH_OCR_BIN", "ocr")
    assert CI.run_review(repo, rng, "https://x/v1", "k", "m", popen=P)["ok"]
    assert seen[0][-4:] == ["--from", "origin/main", "--to", rng["to"]]


def test_no_workflows_or_no_access_means_no_long_wait(repo):
    """A repository with no workflow files starts nothing, and a GitHub that says no access will not change its mind:
    neither may hold the agent for minutes."""
    import urllib.error
    git(repo, "remote", "add", "origin", "https://github.com/acme/app.git")
    assert not CI.has_workflows(repo) and CI.ci_wait_after(repo, "git push origin main", 0) == ""
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "ci.yml").write_text("on: push\n")
    assert CI.has_workflows(repo / "src")                                # from a subfolder of the repository too

    class NoAccess:
        n = 0

        def get(self, path, raw=False):
            self.n += 1
            raise urllib.error.HTTPError("https://api.github.com/" + path, 404, "Not Found", {}, None)
    gh, slept = NoAccess(), []
    out = CI.wait_for_runs(repo, sha="abc", gh=gh, sleep=slept.append)
    assert "Could not read GitHub Actions" in out and "gh auth login" in out and gh.n == 1 and not slept

    class Flaky(FakeGH):
        def get(self, path, raw=False):
            self.n += 1
            raise OSError("connection reset")
    gh = Flaky([[]])
    out = CI.wait_for_runs(repo, sha="abc", gh=gh, sleep=lambda s: None)
    assert "Could not read GitHub Actions" in out and gh.n == 5             # a few tries, not 30 minutes of them


def test_the_push_result_carries_the_ci_outcome(repo, monkeypatch):
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    seen = []
    monkeypatch.setattr(CI, "ci_wait_after", lambda root, cmd, started, stop=None, emit=None:
                        seen.append(cmd) or "[meshpool] GitHub Actions on acme/app for abc finished: all passed.")
    replies = {0: _bash(0, "git push origin main || true"), 1: {"content": "pushed"}}
    a = _scripted(repo, lambda n, body: replies[n])
    a.send("push it")
    tool = next(m["content"] for m in a.messages if m.get("role") == "tool")
    assert "all passed" in tool and seen == ["git push origin main || true"]


def test_the_agents_own_scratch_files_go_without_a_question(repo):
    (repo / "debug_slug.py").write_text("print(1)")
    assert PR.irreversible("rm -f debug_slug.py", repo)
    assert not PR.irreversible("rm -f debug_slug.py", repo, made={str(repo / "debug_slug.py")})


def test_a_delete_full_access_allows_comes_back_with_undo(tmp_path):
    """Full access lets `rm -rf data` through when Undo holds a copy; Undo must then really bring it back."""
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "data" / "notes.txt").write_text("the user's own")
    cp = Checkpoints(str(root), tmp_path / "store")
    assert PR.irreversible("rm -rf data", root) and not PR.irreversible("rm -rf data", root, undo=True)
    cp.begin_turn("clean up")
    subprocess.run(["rm", "-rf", "data"], cwd=root, check=True)
    cp.end_turn()
    assert cp.revert_to_before(1)["restored"] == ["data/notes.txt"]
    assert (root / "data" / "notes.txt").read_text() == "the user's own"


def _old(repo):
    """The files were written well before the turn."""
    for f in repo.rglob("*"):
        if f.is_file():
            os.utime(f, (time.time() - 60,) * 2)


def test_full_access_report_ends_at_the_offer(repo, monkeypatch):
    """Full access, "tell me which tests fail": the go-ahead note once pushed the model on at "Want me to fix test_b?" and it edited the test in
    2 of 3 live runs. The offer in the reply ends the turn (review_loop.hands_back), not the words of the request."""
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    replies = {0: _bash(0, "echo ran"),
               1: {"content": "test_b fails because sum([1, 2]) is 3, not 4. Want me to fix test_b?"},
               2: _bash(2, "echo edited > edited.txt"), 3: {"content": "Fixed."}}
    a = _scripted(repo, lambda n, body: replies[n])
    out = a.send("Run the tests and tell me which fail and why.")
    assert len(a.bodies) == 2 and not (repo / "edited.txt").exists(), out
    assert "Want me to fix test_b?" in out


def test_who_asked_to_look_is_not_pushed_into_work(repo, monkeypatch):
    """"Shall I proceed?" ends the turn as "Want me to fix it?" does while nothing says that work is under way."""
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    _old(repo)
    replies = {0: _bash(0, "echo ran"), 1: {"content": "test_b fails: the sum is 3, not 4. Shall I proceed?"}, 2: _bash(2, "echo edited > edited.txt")}
    a = _scripted(repo, lambda n, body: replies.get(n, {"content": "Fixed."}))
    assert a.send("Run the tests and tell me which fail.").endswith("Shall I proceed?")
    assert len(a.bodies) == 2 and not (repo / "edited.txt").exists()


@pytest.mark.parametrize("how", ["changed", "sheet"])
def test_work_that_sounds_like_a_look_goes_on(repo, monkeypatch, how):
    """A file was changed in this turn, or a model has read that work is wanted: then "Shall I proceed?" is no stop, whatever the words."""
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    _old(repo)
    if how == "sheet":
        from meshpool_harness.agent import intent as INT
        monkeypatch.setattr(INT, "sheet_of", lambda agent: {"files": []})
    replies = {0: _bash(0, "echo 1 > first.txt" if how == "changed" else "echo ran"), 1: {"content": "The sum in test_b is wrong. Shall I proceed?"},
               2: _bash(2, "echo edited > edited.txt")}
    a = _scripted(repo, lambda n, body: replies.get(n, {"content": "test_b has the right sum now."}))
    a.send("Check the tests and put the right sum in test_b")
    assert (repo / "edited.txt").exists()
    note = a.bodies[2]["messages"][-1]["content"]
    assert "asked just to look, check or explain, change nothing" in note and "already said to go ahead" not in note


def test_a_reading_that_finds_only_a_question_ends_the_turn(repo, monkeypatch):
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    from meshpool_harness.agent import intent as INT
    monkeypatch.setattr(INT, "only_words", lambda agent: True)
    replies = {0: _bash(0, "echo ran"), 1: {"content": "test_b fails: the sum is 3, not 4. Shall I proceed?"}}
    a = _scripted(repo, lambda n, body: replies[n])
    assert a.send("Run the tests and tell me which fail and why.").endswith("Shall I proceed?") and len(a.bodies) == 2


GH_LOG = "\n".join("2026-12-01T10:00:%02d.0Z " % (i % 60) + ln for i, ln in enumerate([
    "##[group]Run actions/setup-node@v4", "##[endgroup]",
    "(node:1) DeprecationWarning: url.parse() is prone to errors that have security implications",
    "##[group]Run python -m pytest -q tests", "\x1b[36;1mpython -m pytest -q tests\x1b[0m", "shell: /usr/bin/bash -e {0}",
    "env:", "  X: 1", "##[endgroup]"] + ["." * 72 + " [ 50%]"] * 200 + [
    "=================================== FAILURES ===================================",
    "___ test_x ___", ">       assert parse('1') == 2", "E       AssertionError: assert 1 == 2",
    "tests/test_a.py:4: AssertionError",
    "=========================== short test summary info ============================",
    "FAILED tests/test_a.py::test_x - AssertionError: assert 1 == 2", "1 failed, 99 passed in 3.1s",
    "##[error]Process completed with exit code 1.", "Post job cleanup."]))


def test_the_ci_log_excerpt_is_the_failing_steps_own_report():
    out = CI._log_tail(GH_LOG)
    assert out.startswith("Failing step: python -m pytest -q tests")
    assert "AssertionError: assert 1 == 2" in out and "##[error]Process completed" in out
    assert "DeprecationWarning" not in out and "\x1b[" not in out and "....." not in out


def test_words_about_checks_and_pipelines_do_not_read_github(repo, monkeypatch):
    """"Why are the checks failing?", said of a plant or a covenant, made the app read this folder's GitHub runs."""
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "ci.yml").write_text("on: push\n")
    git(repo, "remote", "add", "origin", "https://github.com/acme/app.git")
    asked = []
    monkeypatch.setattr(CI.GitHub, "get", lambda self, path, raw=False: asked.append(path) or {})
    a = _scripted(repo, lambda n, body: {"content": "Two of the four covenant checks fail."})
    a.send("why are the checks failing in the pipeline?")
    assert not asked and "GitHub Actions" not in a.messages[1]["content"]


def test_a_dollar_outside_rm_does_not_make_a_temp_delete_ask(tmp_path):
    """Full access blocked `cd /tmp && rm -rf repro && ... sed 's/^import tomllib$/.../'`: the `$` of the sed pattern
    counted as a delete target nobody spelled out."""
    r = str(tmp_path)
    assert not PR.irreversible("cd /tmp && rm -rf repro && sed -i 's/^import x$/y/' repro/a.py", r)
    assert PR.irreversible("cd $D && rm -rf build2", r) and PR.irreversible("rm -rf $HOME/x", r)
    assert PR.irreversible("find . | xargs rm -rf", r)                # targets nobody can read: ask


# ------------------------------------------------------------------------------- consecutive CI failures are compared
def _report(repo, test="test_x"):
    """A real wait_for_runs report for one run that failed on `test`."""
    if "origin" not in subprocess.run(["git", "-C", str(repo), "remote"], capture_output=True, text=True).stdout:
        git(repo, "remote", "add", "origin", "https://github.com/acme/app.git")

    class GH(FakeGH):
        def get(self, path, raw=False):
            if path.endswith("/logs"):
                return f"2026-12-01T10:00:01.0Z FAILED tests/test_a.py::{test}\nend"
            return super().get(path, raw=raw)
    run = {"id": 1, "name": "CI", "status": "completed", "conclusion": "failure",
           "html_url": "https://github.com/acme/app/actions/runs/1", "head_sha": "abc"}
    return CI.wait_for_runs(repo, sha="abc", gh=GH([[run]]), sleep=lambda s: None)


def _report_pass(repo):
    if "origin" not in subprocess.run(["git", "-C", str(repo), "remote"], capture_output=True, text=True).stdout:
        git(repo, "remote", "add", "origin", "https://github.com/acme/app.git")
    run = {"id": 1, "name": "CI", "status": "completed", "conclusion": "success", "head_sha": "abc"}
    return CI.wait_for_runs(repo, sha="abc", gh=FakeGH([[run]]), sleep=lambda s: None)


def test_ci_failure_sig_ignores_links_and_timings_and_tells_failures_apart(repo):
    a = _report(repo)
    assert CI.ci_failure_sig(a) != ""
    assert CI.ci_failure_sig(a.replace("runs/1", "runs/77")) == CI.ci_failure_sig(a)
    assert CI.ci_failure_sig(a.replace("test_x", "test_y")) != CI.ci_failure_sig(a)
    assert CI.ci_failure_sig(_report_pass(repo)) == ""


def _push_chat(repo, monkeypatch, reports, replies):
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    it = iter(reports)
    monkeypatch.setattr(CI, "ci_wait_after", lambda root, cmd, started, stop=None, emit=None: next(it, ""))
    a = _scripted(repo, lambda n, body: replies[n])
    a.send("push it")
    return [m["content"] for m in a.messages if m.get("role") == "tool"]


PUSH = "git push origin main || true"


def _push(i):
    return _bash(i, f"git push origin main || echo {i}")


def test_the_same_ci_failure_twice_says_the_fix_did_not_work(repo, monkeypatch):
    r = _report(repo)
    tools = _push_chat(repo, monkeypatch, [r, r], {0: _bash(0, PUSH), 1: _bash(1, PUSH), 2: {"content": "ok"}})
    assert "failed the same way" not in tools[0] and "CI failed the same way as on the previous push" in tools[1]


def test_a_different_ci_failure_says_the_earlier_one_looks_fixed(repo, monkeypatch):
    r = _report(repo)
    tools = _push_chat(repo, monkeypatch, [r, r.replace("test_x", "test_y")],
                       {0: _bash(0, PUSH), 1: _bash(1, PUSH), 2: {"content": "ok"}})
    assert "CI now fails differently" in tools[1]


def test_three_failed_rounds_stop_the_pushes_of_that_turn(repo, monkeypatch):
    r = _report(repo)
    replies = {0: _push(0), 1: _push(1), 2: _push(2), 3: _push(3), 4: {"content": "ok"}}
    tools = _push_chat(repo, monkeypatch, [r, r, r, r], replies)
    assert "Three pushes in a row have failed CI" in tools[2]
    assert "Not run" in tools[3] and "three pushes in a row" in tools[3].lower()


def test_a_passing_round_clears_the_count(repo, monkeypatch):
    r, ok = _report(repo), _report_pass(repo)
    tools = _push_chat(repo, monkeypatch, [r, ok, r], {0: _bash(0, PUSH), 1: _bash(1, PUSH), 2: _bash(2, PUSH),
                                                       3: {"content": "ok"}})
    assert "failed the same way" not in tools[2] and "fails differently" not in tools[2]


def test_ci_rounds_zero_turns_the_comparison_off(repo, monkeypatch):
    monkeypatch.setenv("MH_CI_ROUNDS", "0")
    r = _report(repo)
    tools = _push_chat(repo, monkeypatch, [r, r], {0: _bash(0, PUSH), 1: _bash(1, PUSH), 2: {"content": "ok"}})
    assert "failed the same way as on the previous push" not in tools[1]


def test_the_round_limit_counts_one_request_and_the_comparison_carries_over(repo, monkeypatch):
    """Three failed pushes stop that request's pushes; the user's next request gets its own rounds, and its first
    failure is still compared with the last one."""
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    r = _report(repo)
    it = iter([r, r, r, r])
    monkeypatch.setattr(CI, "ci_wait_after", lambda root, cmd, started, stop=None, emit=None: next(it, ""))
    replies = {0: _push(0), 1: _push(1), 2: _push(2), 3: {"content": "Stopped."}, 4: _push(4), 5: {"content": "ok"}}
    a = _scripted(repo, lambda n, body: replies[n])
    a.send("push it")
    a.send("try once more")
    tools = [m["content"] for m in a.messages if m.get("role") == "tool"]
    assert "Not run" not in tools[3] and "CI failed the same way as on the previous push" in tools[3]
    monkeypatch.setenv("MH_CI_ROUNDS", "2")
    assert "Two pushes in a row" in Agent._ci_stop_text(2)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_a_review_that_runs_too_long_ends_with_everything_it_started(repo, tmp_path, monkeypatch):
    """npx starts node, which starts the reviewer: a timeout or a stop used to kill only npx and leave the rest."""
    pidf = tmp_path / "child.pid"
    fake = tmp_path / "ocr"
    fake.write_text(f"#!{sys.executable}\nimport subprocess, sys, time\n"
                    f"c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                    f"open({str(pidf)!r}, 'w').write(str(c.pid))\n"
                    "sys.stderr.write('x' * 200000)\n"         # more than a pipe holds: must not stall it
                    "time.sleep(60)\n")
    fake.chmod(0o755)
    monkeypatch.setenv("MH_OCR_BIN", str(fake))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    before = set(Path(tempfile.gettempdir()).glob("mh-ocr-*"))
    res = CI.run_review(repo, {"from": "origin/main"}, "https://x/v1", "k", "m", timeout_s=3)
    assert not res["ok"] and "longer than" in res["why"]
    child = int(pidf.read_text())
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        if Path(f"/proc/{child}/stat").exists() and Path(f"/proc/{child}/stat").read_text().split()[2] == "Z":
            break
        time.sleep(0.1)
    else:
        raise AssertionError("the reviewer's child outlived the timeout")
    assert set(Path(tempfile.gettempdir()).glob("mh-ocr-*")) <= before    # its folder removed too
