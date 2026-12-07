"""Every timed subprocess on this list runs through proctree.run: on a timeout the whole tree is ended (killpg, the
job / taskkill /T), not just the first process subprocess.run would kill. A clone that times out leaves no half copy."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from meshpool_harness import proctree

APP = Path(__file__).resolve().parents[1]

SITES = {
    "meshpool_harness/agent/goal.py": "for g in find_code_gates(root):",
    "meshpool_harness/agent/tui.py": 'bash = C.find_bash() if os.name == "nt" else None',
    "meshpool_harness/tools_store.py": "def run_tests",
    "meshpool_harness/agent/browser_mcp_server.py": "def _install_chromium",
    "meshpool_harness/ui/desktop.py": "def _mac_environment",
    "meshpool_harness/agent/mcp.py": "def _read_login_env",
    "meshpool_harness/ui/workbench.py": "def github_workspace",
}


@pytest.mark.parametrize("rel,anchor", sorted(SITES.items()))
def test_the_timed_runs_use_the_tree_killing_runner(rel, anchor):
    s = (APP / rel).read_text(encoding="utf-8")
    i = s.index(anchor)
    body = s[i:i + 3500]
    nxt = re.search(r"\n(?:def |class |    def )", body[1:])
    body = body[:nxt.start() + 1] if nxt else body
    assert "proctree.run(" in body, rel
    assert not re.search(r"subprocess\.run\([^)]*timeout=", body, re.S), rel


def test_tui_shell_and_gh_pr_use_the_runner():
    tui = (APP / "meshpool_harness/agent/tui.py").read_text(encoding="utf-8")
    assert tui.count("proctree.run(") >= 2
    wb = (APP / "meshpool_harness/ui/workbench.py").read_text(encoding="utf-8")
    assert re.search(r'proctree\.run\(\[gh, "pr", "create"', wb)


def test_a_clone_that_times_out_leaves_no_half_copy(tmp_path, monkeypatch):
    from meshpool_harness.ui import workbench as W
    from meshpool_harness import mcp_apps as CN
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(CN, "github_token", lambda: "ghp_x" * 5)
    seen = []

    def slow_clone(argv, *a, **kw):
        dest = Path(argv[-1])
        (dest / ".git").mkdir(parents=True)          # git had started writing
        seen.append(dest)
        raise subprocess.TimeoutExpired(argv, kw.get("timeout"))
    monkeypatch.setattr(proctree, "run", slow_clone)
    with pytest.raises(ValueError, match="longer than 15 minutes"):
        W.github_workspace({"repo": "o/r"})
    assert seen and not seen[0].exists()             # the next try clones afresh instead of "reusing" a broken copy


def test_docker_exec_runs_through_the_tree_killing_runner(monkeypatch):
    """The code engine's in-container commands: on a timeout the docker client and what it started are ended."""
    import subprocess
    from engines.code import gates, testcmd
    from meshpool_harness import proctree
    seen = []

    def fake(cmd, timeout=None, **kw):
        seen.append((cmd[:2], timeout))
        raise subprocess.TimeoutExpired(cmd, timeout)
    monkeypatch.setattr(proctree, "run", fake)
    assert gates._cexec("c", "/w", "true", timeout=7) == (124, "[timed out after 7s]")
    assert testcmd._cexec("c", "/w", "true", timeout=5) == 124
    assert seen == [(["docker", "exec"], 7), (["docker", "exec"], 5)]


def test_docker_exec_also_ends_the_command_inside_the_container_on_a_timeout(monkeypatch):
    """Killing the local docker client leaves the command running in the container: the code engine's gates now
    write its pid down there and kill its group with a second docker exec, as the agent's own docker commands do."""
    import subprocess
    from engines.code import gates
    from meshpool_harness import proctree
    ran, kills = [], []

    def fake_run(cmd, timeout=None, **kw):
        ran.append(cmd)
        raise subprocess.TimeoutExpired(cmd, timeout)
    monkeypatch.setattr(proctree, "run", fake_run)
    monkeypatch.setattr(proctree.subprocess, "run", lambda cmd, **kw: kills.append(cmd))
    assert gates._cexec("box", "/w", "make test", timeout=7)[0] == 124
    pidf = ran[0][ran[0].index("-c") + 1].split("> ")[1].split()[0]
    assert ran[0][-1] == "make test" and kills and kills[0][:3] == ["docker", "exec", "box"] and pidf in kills[0][-1]


@pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="the container side is POSIX shell")
def test_the_container_side_scripts_record_the_pid_and_end_its_group(tmp_path, monkeypatch):
    """Run the two scripts docker would run in the container, here: the command and what it started are ended."""
    import subprocess
    import time
    from meshpool_harness import proctree
    argv, pidf = proctree.docker_argv("box", str(tmp_path), "sleep 60 & echo $! > child; wait", 30)
    p = subprocess.Popen(argv[argv.index("bash"):], cwd=tmp_path, start_new_session=True)
    for _ in range(100):
        if os.path.exists(pidf) and (tmp_path / "child").exists() and (tmp_path / "child").read_text().strip():
            break
        time.sleep(0.05)
    child = int((tmp_path / "child").read_text())
    seen = []
    monkeypatch.setattr(proctree.subprocess, "run", lambda cmd, **kw: seen.append(cmd))
    proctree.docker_kill("box", pidf)
    monkeypatch.undo()
    subprocess.run(seen[0][seen[0].index("sh"):], timeout=20)     # what `docker exec box sh -c ...` runs there
    p.wait(timeout=10)
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        if os.path.exists(f"/proc/{child}/stat") and open(f"/proc/{child}/stat").read().split()[2] == "Z":
            break
        time.sleep(0.1)
    else:
        raise AssertionError("the command's child outlived the kill")
    assert not os.path.exists(pidf)
