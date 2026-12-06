"""/git, /pr and /ci in the terminal app: the desktop Git, pull request and CI panels as slash commands, on a real
local repository, with GitHub's API replaced by a script (no network). The commands must call the same workbench
functions the panels' routes call, so the two cannot drift apart."""
import inspect
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from testkit import cli_v2_shots as S  # noqa: E402

from meshpool_harness.agent import tui as T  # noqa: E402
from meshpool_harness.agent import tui_git as TG  # noqa: E402
from meshpool_harness.agent import tui_render as R  # noqa: E402
from meshpool_harness.ui import workbench as W  # noqa: E402


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, capture_output=True,
                          text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    r = tmp_path / "proj"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    (r / "a.txt").write_text("base\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base commit")
    git(r, "remote", "add", "origin", "https://github.com/acme/widgets.git")
    monkeypatch.setattr(W, "_ALLOWED", set())
    return r


@pytest.fixture
def sess(repo):
    t, out, _ = S.make_terminal(width=160)

    class FakeAgent:
        mode, root, usage = "ask", str(repo), {"in": 0, "cached": 0, "out": 0, "calls": 0}
        model, messages, title = None, [], ""

        def current_model(self):
            return "m1"
    s = T.Session(t, FakeAgent())
    s.out = out
    s.shown = lambda: R.strip(out.getvalue())
    return s


class GitHub:
    """A scripted api.github.com: answers by path, records writes."""

    def __init__(self, checks_ok=True, mergeable=True, draft=False):
        self.calls = []
        self.checks_ok, self.mergeable, self.draft = checks_ok, mergeable, draft

    def __call__(self, path, token, method="GET", body=None):
        self.calls.append((method, path, body))
        pr = {"number": 7, "title": "Add widgets", "html_url": "https://github.com/acme/widgets/pull/7",
              "state": "open", "merged_at": None, "draft": self.draft, "node_id": "PR_7",
              "head": {"ref": "feature", "sha": "abc1234def", "repo": {"full_name": "acme/widgets"}},
              "base": {"ref": "main", "sha": "000"}, "user": {"login": "dev"}, "updated_at": "", "created_at": "",
              "body": "", "additions": 3, "deletions": 1, "changed_files": 1, "commits": 1,
              "mergeable": self.mergeable, "mergeable_state": "clean"}
        conclusion = "success" if self.checks_ok else "failure"
        if method == "PUT" and path.endswith("/merge"):
            return {"merged": True}
        if method == "POST":
            return {}
        if "/check-runs" in path:
            return {"check_runs": [{"name": "tests", "status": "completed", "conclusion": conclusion,
                                    "html_url": "https://x/1", "app": {"name": "GitHub Actions"}}]}
        if path.endswith("/status"):
            return {"statuses": []}
        if "/pulls?" in path and "state=closed" in path:
            return []
        if "/pulls?" in path:
            return [pr]
        if path.endswith("/pulls/7"):
            return pr
        if "/pulls/7/files" in path:
            return [{"filename": "a.txt", "status": "modified", "additions": 3, "deletions": 1,
                     "patch": "@@ -1 +1 @@\n-base\n+new"}] if "page=1" in path else []
        if "/actions/runs" in path:
            return {"workflow_runs": [{"id": 555, "name": "tests", "status": "completed", "conclusion": conclusion,
                                       "html_url": "https://x/r", "event": "push", "created_at": ""}]}
        if "/reviews" in path:
            return [{"user": {"login": "rev"}, "state": "APPROVED"}]
        if "/deployments" in path or "/comments" in path:
            return []
        raise AssertionError(f"unexpected GitHub call {method} {path}")


# ------------------------------------------------------------------------------------------- wiring
def test_commands_are_listed_and_call_the_panel_functions():
    names = {c[0] for c in T.COMMANDS}
    assert {"git", "pr", "ci"} <= names
    src = inspect.getsource(TG)
    for fn in ("W.git_status(", "W.git_action(", "W.pr_list(", "W.pr_detail(", "W.pr_action(", "W.git_ci(",
               "W.git_ci_action("):
        assert fn in src, fn
    assert "subprocess" not in src and "urllib" not in src       # no second implementation


def test_the_terminal_folder_is_allowed_only_once_used(repo):
    with pytest.raises(ValueError):
        W.check_root(str(repo))
    W.allow_root(str(repo))
    assert W.check_root(str(repo)) == repo.resolve()


# ------------------------------------------------------------------------------------------- /git
def test_git_status_stage_commit_and_branch(sess, repo):
    (repo / "a.txt").write_text("changed\n")
    (repo / "b.txt").write_text("new\n")
    sess.command("/git")
    out = sess.shown()
    assert "main" in out and "2 changed, 0 staged" in out and "b.txt" in out and "base commit" in out

    sess.command("/git stage b.txt")
    assert "2 changed, 1 staged" in sess.shown()
    sess.command("/git commit --staged add b")
    assert git(repo, "log", "-1", "--pretty=%s").strip() == "add b"
    assert git(repo, "status", "--porcelain").strip() == "M a.txt"       # only what was staged

    sess.command('/git commit "the rest"')
    assert git(repo, "log", "-1", "--pretty=%s").strip() == "the rest"
    assert git(repo, "status", "--porcelain").strip() == ""

    sess.command("/git branch feature")
    assert git(repo, "branch", "--show-current").strip() == "feature"
    sess.command("/git switch main")
    assert git(repo, "branch", "--show-current").strip() == "main"
    sess.command("/git switch")
    assert "feature" in sess.shown()


def test_git_errors_are_messages_not_crashes(sess, repo):
    sess.command("/git commit --staged nothing here")
    assert "Nothing is staged" in sess.shown()
    sess.command("/git commit")
    assert "Write a message" in sess.shown()
    sess.command("/git stage ../outside.txt")
    assert "is not a file in this project" in sess.shown()
    sess.command("/git switch -bad")
    assert "not a valid branch name" in sess.shown()
    sess.command("/git frobnicate")
    assert "/git stage PATH" in sess.shown()


def test_git_stage_all_and_unstage_all(sess, repo):
    (repo / "a.txt").write_text("x\n")
    (repo / "c.txt").write_text("y\n")
    sess.command("/git stage all")
    assert git(repo, "diff", "--cached", "--name-only").split() == ["a.txt", "c.txt"]
    sess.command("/git unstage all")
    assert git(repo, "diff", "--cached", "--name-only").strip() == ""


def test_git_outside_a_repository(sess, repo, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    sess.agent.root = str(plain)
    sess.command("/git")
    assert "not a Git repository" in sess.shown()


# ------------------------------------------------------------------------------------------- /pr
def test_pr_list_and_detail(sess, monkeypatch):
    gh = GitHub()
    monkeypatch.setattr(W, "_gh_api", gh)
    sess.command("/pr")
    out = sess.shown()
    assert "#7" in out and "Add widgets" in out and "[ok]" in out and "feature -> main" in out
    assert "not connected" in out
    sess.command("/pr 7")
    out = sess.shown()
    assert "rev approved" in out.lower() and "a.txt" in out and "tests" in out
    sess.command("/pr diff 7")
    assert "+new" in sess.shown() and "-base" in sess.shown()


def test_pr_merge_needs_a_token_and_green_checks(sess, monkeypatch):
    gh = GitHub(checks_ok=False)
    monkeypatch.setattr(W, "_gh_api", gh)
    sess.command("/pr merge 7")
    assert "Connect GitHub" in sess.shown()
    monkeypatch.setenv("GITHUB_TOKEN", "t0k")
    sess.command("/pr merge 7")
    assert "Not merged: its checks are failing" in sess.shown()
    assert not any(m == "PUT" for m, _, _ in gh.calls)
    gh.checks_ok = True
    sess.command("/pr merge 7 rebase")
    puts = [(p, b) for m, p, b in gh.calls if m == "PUT"]
    assert puts == [("/repos/acme/widgets/pulls/7/merge", {"merge_method": "rebase", "sha": "abc1234def"})]
    assert "Merged #7" in sess.shown()


def test_pr_comment_and_bad_input(sess, monkeypatch):
    gh = GitHub()
    monkeypatch.setattr(W, "_gh_api", gh)
    monkeypatch.setenv("GITHUB_TOKEN", "t0k")
    sess.command("/pr comment 7 looks good")
    assert ("POST", "/repos/acme/widgets/issues/7/comments", {"body": "looks good"}) in gh.calls
    sess.command("/pr merge")
    assert "Give the pull request number" in sess.shown()
    sess.command("/pr merge 7 sideways")
    assert "squash, merge or rebase" in sess.shown()
    sess.command("/pr comment 7")
    assert "Write the comment" in sess.shown()


def test_pr_without_a_github_remote(sess, repo):
    git(repo, "remote", "set-url", "origin", "https://gitlab.com/acme/widgets.git")
    sess.command("/pr")
    assert "repositories on GitHub" in sess.shown()


# ------------------------------------------------------------------------------------------- /ci
def test_ci_status_and_rerun(sess, monkeypatch):
    gh = GitHub(checks_ok=False)
    monkeypatch.setattr(W, "_gh_api", gh)
    sess.command("/ci")
    out = sess.shown()
    assert "acme/widgets" in out and "failing" in out and "#7" in out and "555" in out
    monkeypatch.setenv("GITHUB_TOKEN", "t0k")
    sess.command("/ci rerun")
    assert ("POST", "/repos/acme/widgets/actions/runs/555/rerun-failed-jobs", {}) in gh.calls
    assert "Rerunning the failed jobs of run 555" in sess.shown()


def test_ci_rerun_with_nothing_failed(sess, monkeypatch):
    monkeypatch.setattr(W, "_gh_api", GitHub(checks_ok=True))
    monkeypatch.setenv("GITHUB_TOKEN", "t0k")
    sess.command("/ci rerun")
    assert "No failed workflow run" in sess.shown()
