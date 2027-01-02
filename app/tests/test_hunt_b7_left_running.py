"""Faults the standing hunt found, round 7: a program the agent left running is listed with a Stop that ends it."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import psutil
import pytest
from test_session_panel import clean, env, session  # noqa: F401

from meshpool_harness.core.tools import Workspace
from meshpool_harness.ui import workbench as W

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX shell commands")
# a program with a child of its own; it writes both pids to the file it is given
PROG = ("import subprocess, sys, os, time; c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']);"
        "open(sys.argv[1], 'w').write(f'{os.getpid()} {c.pid}'); time.sleep(120)")


@pytest.fixture()
def shop(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MH_EXEC_MIN_S", "1")
    (env / "shop").mkdir()
    (env / "serve.py").write_text(PROG)
    made = []

    def chat(name="s1", **kw):
        ws = Workspace(str(env / "shop"), str(env / "out"))
        made.append(ws)
        s = session(env / "shop", **kw)
        s.id, s.agent.ws = name, ws
        live(name, s)
        return s, ws
    yield SimpleNamespace(chat=chat, dir=env / "shop", prog=env / "serve.py")
    for ws in made:
        for x in [*ws._xs().values(), *ws.__dict__.get("_bg", {}).values(), *ws.__dict__.get("_left", [])]:
            end_group(x["p"].pid)


def live(name, s):
    from meshpool_harness.ui import agent_api as A
    A.LIVE[name] = s


def end_group(pid):
    try:
        os.killpg(pid, 9)
    except OSError:
        pass


def command(shop, name, tail=""):
    return f"{sys.executable} {shop.prog} {shop.dir / name}{tail}"


def serve(shop, ws, name, tail="", how="exec"):
    pids, cmd = shop.dir / name, command(shop, name, tail)
    if how == "exec":
        assert "running with session ID" in ws.exec_command(cmd, yield_time_ms=1000)
    else:
        ws.bash_start(cmd)
    for _ in range(100):
        if pids.is_file() and len(pids.read_text().split()) == 2:
            return [int(x) for x in pids.read_text().split()]
        time.sleep(0.05)
    raise AssertionError("it did not start")


def alive(pids):
    return [p for p in pids if psutil.pid_exists(p) and psutil.Process(p).status() != psutil.STATUS_ZOMBIE]


def rows(sid="s1"):
    return W.session_panel(sid, only="background")["background"]["running"]


@pytest.mark.parametrize("how", ["exec", "bash_start"])
def test_a_program_the_agent_left_running_is_listed_and_stop_ends_it_with_its_children(shop, how):
    s, ws = shop.chat()
    pids = serve(shop, ws, "a.pids", how=how)
    row, = rows()
    assert row["kind"] == "terminal" and row["title"] == command(shop, "a.pids")[:120] and row["elapsed"] >= 0      # the label is cut there
    left = W.session_bg_stop("s1", "terminal", row["id"])
    assert left["running"] == [] and not alive(pids)
    assert W.session_bg_stop("s1", "terminal", row["id"])["running"] == []                 # pressed twice
    if how == "exec":
        assert "exited with code" in ws.write_stdin(1, yield_time_ms=1000)                 # the agent is told too
        with pytest.raises(ValueError, match="already finished"):
            W.session_bg_stop("s1", "terminal", row["id"])


def until(what, secs=20):
    """What `what` gives once it gives something, waited for with a limit."""
    end = time.time() + secs
    while not what() and time.time() < end:
        time.sleep(0.05)
    return what()


def test_one_that_ended_by_itself_is_gone_and_one_whose_shell_ended_is_not(shop):
    s, ws = shop.chat()
    assert "running with session ID" in ws.exec_command("sleep 4", yield_time_ms=1000)
    assert len(rows()) == 1
    assert until(lambda: rows() == [])
    pids = serve(shop, ws, "b.pids", tail=" & sleep 4")                                      # the shell ends, the server stays
    x = ws._xs()[2]
    assert until(lambda: not x["th"].is_alive()) and x["p"].poll() == 0                      # nobody reads its output any more
    row, = rows()
    assert "exited with code 0" in ws.write_stdin(2, yield_time_ms=1000) and rows()[0]["id"] == row["id"]      # the agent was told
    assert W.session_bg_stop("s1", "terminal", row["id"])["running"] == [] and not alive(pids)


@pytest.mark.parametrize("tail", [" &", " > /dev/null 2>&1 &"])
def test_a_server_started_with_an_ampersand_is_listed_when_the_command_itself_ends_at_once(shop, monkeypatch, tail):
    monkeypatch.setenv("MH_EXEC_MIN_S", "60")
    _, ws = shop.chat()
    assert "exited with code 0" in ws.exec_command("echo done") and rows() == []
    assert "exited with code 0" in ws.exec_command(command(shop, "e.pids", tail))
    pids = [int(x) for x in until(lambda: (shop.dir / "e.pids").is_file() and (shop.dir / "e.pids").read_text()).split()]
    row, = rows()
    assert row["title"].startswith(sys.executable[:60])
    assert W.session_bg_stop("s1", "terminal", row["id"])["running"] == [] and not alive(pids)


def test_a_program_that_got_the_number_of_an_ended_command_is_not_taken_for_it():
    from meshpool_harness import proctree
    other = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        assert not proctree.outlived(SimpleNamespace(pid=other.pid, poll=lambda: 0))
    finally:
        other.kill()
        other.wait()


def test_another_chat_in_the_folder_neither_lists_nor_stops_it(shop):
    _, mine = shop.chat()
    pids = serve(shop, mine, "c.pids")
    row, = rows()
    shop.chat("s2")
    assert rows("s2") == []
    with pytest.raises(ValueError, match="already finished"):
        W.session_bg_stop("s2", "terminal", row["id"])
    assert len(alive(pids)) == 2


def test_a_sub_agents_program_and_a_chat_without_a_workspace(shop):
    s, _ = shop.chat()
    child = SimpleNamespace(ws=Workspace(str(shop.dir), str(shop.dir.parent / "out")))
    s.agent._delegations = {"d": SimpleNamespace(lock=threading.Lock(), children={"x": {"agent": child}, "y": {}})}
    pids = serve(shop, child.ws, "d.pids")
    row, = rows()
    assert W.session_bg_stop("s1", "terminal", row["id"])["running"] == [] and not alive(pids)
    del s.agent.ws                                                                           # an outside agent
    s.agent._delegations = {}
    assert rows() == []


def test_a_key_in_the_command_is_not_shown(shop):
    _, ws = shop.chat()
    ws.exec_command("API_KEY=abcd1234efgh5678ijkl sleep 30", yield_time_ms=1000)
    row, = rows()
    assert "abcd1234" not in row["title"] and re.search(r"sleep 30", row["title"])
