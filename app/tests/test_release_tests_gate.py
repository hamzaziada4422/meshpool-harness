"""A release needs a green `tests` run of its own commit (v0.0.51 went out while that run was red). The gate's rule, its
answer when GitHub gives none, and where the Release workflow and packaging/release.sh ask it. No network: `gh` is a
stand-in."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packaging"))
import tests_gate as G  # noqa: E402

SHA, OTHER = "a" * 40, "b" * 40
JOBS = {n: "success" for n in ("pytest (3.10)", "pytest (3.11)", "pytest (3.12)", "windows")}


def _run(n, conclusion="success", status="completed", event="push", sha=SHA):
    return {"id": n, "run_number": n, "head_sha": sha, "event": event, "status": status, "conclusion": conclusion,
            "html_url": f"https://example.invalid/{n}"}


def _ask(runs, jobs=None):
    by_id = jobs or {}
    return G.verdict(SHA, runs, lambda i: [{"name": k, "conclusion": v} for k, v in by_id.get(i, JOBS).items()])


def test_a_green_run_of_this_commit_passes():
    assert _ask([_run(1)])[0]
    assert _ask([_run(1, event="workflow_dispatch")])[0]
    assert _ask([_run(1, "cancelled"), _run(2)])[0]                       # started again after a cancelled one


@pytest.mark.parametrize("runs, words", [
    ([], "no tests run"),
    ([_run(1, sha=OTHER)], "no tests run"),                               # green, but another commit
    ([_run(1, event="pull_request")], "no tests run"),                    # runs the fast tests only
    ([_run(1, None, "in_progress")], "not finished: in_progress"),
    ([_run(1, None, "queued")], "not finished: queued"),
    ([_run(1, "failure")], "ended as failure"),
    ([_run(1, "cancelled")], "ended as cancelled"),
    ([_run(1, "timed_out")], "ended as timed_out"),
    ([_run(1), _run(2, "failure")], "ended as failure"),                  # the newest run decides
    ([_run(2, None, "in_progress"), _run(1)], "not finished"),
])
def test_anything_else_stops_the_release(runs, words):
    ok, why = _ask(runs)
    assert not ok and words in why


def test_a_run_of_some_jobs_is_not_a_pass():
    some = [dict(JOBS, windows="skipped"), {k: "skipped" for k in JOBS} | {"windows-perf": "success"},
            {k: v for k, v in JOBS.items() if k != "windows"}, dict(JOBS, **{"pytest (3.11)": "cancelled"}), {}]
    for jobs in some:
        assert _ask([_run(1)], {1: jobs}) == (False, "it has no tests run of all jobs, only of some")
    assert _ask([_run(1), _run(2)], {2: some[1]})[0]                      # timings started after the full green run


def _fake_gh(tmp_path, body):
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text("#!/bin/sh\necho \"$@\" >> \"$GH_LOG\"\n" + body)
    gh.chmod(0o755)
    return dict(os.environ, PATH=f"{gh.parent}{os.pathsep}{os.environ['PATH']}", GH_LOG=str(tmp_path / "gh.log"))


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for gh")
def test_no_answer_from_github_stops_the_release_and_says_what_to_do(tmp_path):
    env = _fake_gh(tmp_path, "echo 'HTTP 403' >&2; exit 1\n")
    for args in ([SHA, "o/r"], ["main", "o/r"]):
        r = subprocess.run([sys.executable, str(ROOT / "packaging/tests_gate.py"), *args], env=env, capture_output=True,
                           text=True, timeout=60)
        assert r.returncode == 1 and r.stdout.startswith("::error::Not released") and "jobs=all" in r.stdout, r


@pytest.mark.skipif(os.name == "nt" or not shutil.which("shasum"), reason="packaging/release.sh runs on a Mac or Linux")
def test_release_sh_uploads_nothing_without_a_green_run(tmp_path):
    env = _fake_gh(tmp_path, "case \"$2\" in *actions/workflows/tests.yml*) echo '{\"workflow_runs\": []}';; *) exit 0;; esac\n")
    (tmp_path / "notes.md").write_text("x")
    (tmp_path / "f.dmg").write_text("x")
    r = subprocess.run(["bash", str(ROOT / "packaging/release.sh"), "9.9.9", str(tmp_path / "notes.md"),
                        str(tmp_path / "f.dmg")], env=env, capture_output=True, text=True, timeout=120)
    asked = (tmp_path / "gh.log").read_text()
    assert r.returncode == 1 and "Not released" in r.stdout and "release" not in asked.split(), (r.stdout, asked)


def test_the_release_workflow_asks_before_it_publishes():
    wf = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))
    ask = 'python3 packaging/tests_gate.py "$GITHUB_SHA" "$GITHUB_REPOSITORY"'
    for job in ("publish", "linux-attach"):
        steps = wf["jobs"][job]["steps"]
        at = [i for i, s in enumerate(steps) if s.get("run") == ask]
        assert at and "if" not in steps[at[0]] and not steps[at[0]].get("continue-on-error"), job
        assert at[0] < min(i for i, s in enumerate(steps) if "gh release" in s.get("run", "")), job
        assert wf["jobs"][job].get("permissions", wf["permissions"])["actions"] == "read", job
    early = next(s for s in wf["jobs"]["mac-plan"]["steps"] if s.get("run") == ask)       # before the Mac minutes
    assert early["if"] == "github.event_name == 'release' || inputs.platforms == 'both'"
    tests = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
    assert tests["name"] == "tests" and set(G.NEEDED) <= set(tests["jobs"])
