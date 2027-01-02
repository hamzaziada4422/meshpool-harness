"""Round 14, the terminal: a project by its name, and what to do about a chat the app has open. No model call, no network."""
import json
import os
import time
from types import SimpleNamespace

import pytest

from meshpool_harness import chats, cli, cli_app
from meshpool_harness import project_store as PS
from meshpool_harness.agent import core
from meshpool_harness.agent.tui_session import SharedCommands
from meshpool_harness.ui import agent_api as A


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-key-123456")
    monkeypatch.delenv("MESHPOOL_FRONTEND", raising=False)
    for m in (core, A, chats):
        monkeypatch.setattr(m, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setattr(core.Agent, "_turn", lambda *x, **k: "Done.")
    A.LIVE.clear()
    (tmp_path / "w").mkdir()
    yield
    for s in list(A.LIVE.values()):
        s.close()
    A.LIVE.clear()


def _chat(tmp_path):
    return chats.create({"workdir": str(tmp_path / "w"), "no_mcp": True})["id"]


def _of(sid):
    return chats.read_meta(sid).get("project_id")


@pytest.mark.parametrize("said", ["Wholesale / مخبز", "wholesale /  مخبز", "ID"])
def test_a_project_is_found_by_its_name(tmp_path, capsys, said):
    pid, sid = PS.create("Wholesale / مخبز")["id"], _chat(tmp_path)
    PS.create("Wholesale")
    said = pid if said == "ID" else said
    assert cli.main(["chats", "move", sid, *said.split(" ")]) == 0 and _of(sid) == pid
    capsys.readouterr()
    assert cli.main(["chats", "list", "--project", said]) == 0 and sid in capsys.readouterr().out
    assert cli.main(["chats", "move", sid]) == 0 and _of(sid) == ""                       # no name: out of its project
    for arg in (said, f'"{said}"'):
        me = SimpleNamespace(s=SimpleNamespace(id=sid), _need_shared=lambda: True, _cli=lambda a: cli_app.main(a))
        SharedCommands.cmd_project(me, "use " + arg)
        assert _of(sid) == pid
        chats.thread_action(sid, {"action": "move"})
    before = {r["id"] for r in chats.listing()}
    assert cli.main(["--dir", str(tmp_path / "w"), "--no-mcp", "--project", said, "-p", "hello"]) == 0
    new, = {r["id"] for r in chats.listing()} - before
    assert _of(new) == pid


def test_a_name_no_project_has_or_two_have_is_an_error(tmp_path, capsys):
    ids, sid = [PS.create("Jobs")["id"], PS.create("jobs")["id"]], _chat(tmp_path)
    before = {r["id"] for r in chats.listing()}
    for name, says in (("Wholsale", ["No project called Wholsale.", "`meshpool projects list`"]), ("Jobs", ["2 projects are called Jobs", *ids]),
                       ("p_0123456789", ["No project called p_0123456789."])):
        for argv in (["chats", "move", sid, name], ["chats", "list", "--project", name],
                     ["--dir", str(tmp_path / "w"), "--no-mcp", "--project", name, "-p", "hello"]):
            assert cli.main(argv) == 1, argv
            got = capsys.readouterr()
            assert all(x in " ".join((got.out + got.err).split()) for x in says), (argv, got)
    assert not _of(sid) and {r["id"] for r in chats.listing()} == before


@pytest.mark.parametrize("who, idle, has, not_in", [
    ("app", None, ["open in the meshpool app", "Quit meshpool, or open another chat there and wait about 15 minutes."], ["/exit"]),
    ("app", "120", ["wait about 2 minutes."], []), ("app", "0", ["Quit meshpool."], ["wait"]),
    ("terminal", None, ["open in the terminal", "Type /exit there."], ["Quit", "wait"])])
def test_a_chat_that_is_open_elsewhere_says_what_helps(tmp_path, monkeypatch, capsys, who, idle, has, not_in):
    from meshpool_harness import lowmem
    monkeypatch.setattr(lowmem, "level", lambda: 0)
    monkeypatch.delenv("MH_IDLE_CLOSE_S", raising=False)
    if idle:
        monkeypatch.setenv("MH_IDLE_CLOSE_S", idle)
    sid = _chat(tmp_path)
    A.LIVE.pop(sid).close()
    (A.SESSIONS / sid / "live.json").write_text(json.dumps({"pid": os.getppid(), "frontend": who, "t": time.time()}))
    for argv in (["chats", "undo", sid, "--turn", "1"], ["--dir", str(tmp_path / "w"), "--no-mcp", "--resume", sid, "-p", "hello"]):
        assert cli.main(argv) == 1
        got = capsys.readouterr()
        said = " ".join((got.out + got.err).split())
        assert all(x in said for x in [*has, f"Or work in a copy: meshpool chats fork {sid}"]), said
        assert not [x for x in ["Close it there", *not_in] if x in said], said
