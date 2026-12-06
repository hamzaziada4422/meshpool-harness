"""One finder per tool: every git call goes through bundled.git_exe (the app's own Git, never the macOS developer
tools prompt), bash through config.find_bash, node through bundled.node_exe, npx through harnesses.runner; the host
git calls of the code engine's gates have a time limit."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from meshpool_harness import bundled

APP = Path(__file__).resolve().parents[1]

GIT_SITES = ["meshpool_harness/checkpoints.py", "meshpool_harness/agent/preload.py", "meshpool_harness/plugins.py",
             "meshpool_harness/mcp_apps.py", "meshpool_harness/ui/files_api.py", "meshpool_harness/cicd.py",
             "meshpool_harness/core/sandbox.py", "engines/code/gates.py"]


@pytest.mark.parametrize("rel", GIT_SITES)
def test_no_bare_git_lookup_left(rel):
    s = (APP / rel).read_text(encoding="utf-8")
    assert 'shutil.which("git")' not in s
    assert not re.search(r'subprocess\.run\(\s*\["git",', s), rel
    assert "git_exe()" in s


def test_bash_and_node_lookups_use_the_shared_finders():
    core = (APP / "meshpool_harness/agent/core.py").read_text(encoding="utf-8")
    extras = (APP / "meshpool_harness/agent/extras.py").read_text(encoding="utf-8")
    packs = (APP / "meshpool_harness/hrouter/packs.py").read_text(encoding="utf-8")
    tools = (APP / "meshpool_harness/core/tools.py").read_text(encoding="utf-8")
    onboard = (APP / "meshpool_harness/agent/onboard.py").read_text(encoding="utf-8")
    for s in (core, extras, packs):
        assert 'shutil.which("bash")' not in s
    for s in (packs, tools):
        assert 'shutil.which("node")' not in s
    assert 'shutil.which("npx")' not in onboard and 'HR.runner("npx")' in onboard


def test_workbench_git_exe_is_the_shared_one(monkeypatch):
    from meshpool_harness.ui import workbench as W
    monkeypatch.setattr(bundled, "git_exe", lambda: "/the/app/git")
    assert W.git_exe() == "/the/app/git"


def test_packaged_app_uses_only_its_own_git(monkeypatch):
    monkeypatch.setattr(bundled, "packaged", lambda: True)
    monkeypatch.setattr(bundled, "bundled_git", lambda: None)
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: "/usr/bin/" + n)
    assert bundled.git_exe() is None                   # never the customer's (or Apple's shim)


def test_sites_run_the_git_the_finder_gives(monkeypatch, tmp_path):
    from meshpool_harness import checkpoints, cicd
    from meshpool_harness.core import sandbox
    from engines.code import gates
    seen = []

    def fake_run(cmd, *a, **k):
        seen.append((cmd[0], k.get("timeout")))
        return subprocess.CompletedProcess(cmd, 0, "" if k.get("text") else b"", "")
    monkeypatch.setattr(bundled, "git_exe", lambda: "/the/app/git")
    monkeypatch.setattr(subprocess, "run", fake_run)
    checkpoints._git(tmp_path, "status")
    cicd._git(tmp_path, "status")
    sandbox._git_dirs_run(tmp_path)
    gates._changed_sources(str(tmp_path))
    gates._related_tests(str(tmp_path), ["pkg/mod.py"])
    assert [c for c, _ in seen] == ["/the/app/git"] * 5
    assert all(t for _, t in seen), "a git call without a time limit"


def test_no_git_is_said_plainly(monkeypatch, tmp_path):
    from meshpool_harness import checkpoints, plugins
    monkeypatch.setattr(bundled, "git_exe", lambda: None)
    assert checkpoints._git(tmp_path, "status") == (127, "")
    with pytest.raises(ValueError, match="needs git"):
        plugins._clone("https://github.com/a/b", tmp_path / "b")


def test_gates_git_that_hangs_gives_nothing(monkeypatch, tmp_path):
    from engines.code import gates

    def hang(cmd, *a, **k):
        raise subprocess.TimeoutExpired(cmd, k.get("timeout"))
    monkeypatch.setattr(subprocess, "run", hang)
    assert gates._changed_sources(str(tmp_path)) == []
    assert gates._related_tests(str(tmp_path), ["a.py"]) == []
