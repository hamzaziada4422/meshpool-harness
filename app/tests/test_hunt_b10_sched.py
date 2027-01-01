"""Found in use 10.2-h1, 1 January 2027: a task asked for in a chat of the Chat tab ran as a Code chat when the chat had a folder. No model, no network."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ws23_cli_session import home  # noqa: E402,F401 - fixture: its own folder for the chats

from meshpool_harness import assistant as AS  # noqa: E402
from meshpool_harness.agent import assistant_mcp_server as M  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402
from meshpool_harness.ui.hub import is_code_session  # noqa: E402


@pytest.fixture
def made(monkeypatch, tmp_path, home):  # noqa: F811
    """made(body, env kind, mode): the kind of task that a chat started so gets."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    tasks = []
    monkeypatch.setattr(AS, "add_task", lambda name, prompt, when, time, day, at, minutes, folder, model, mode, *a, **k:
                        tasks.append({"id": "t", "name": name, "mode": mode, "folder": folder}) or tasks[-1])
    monkeypatch.setattr(AS, "describe", lambda t: "every Mon")
    ids = []

    def go(body, env="", mode="", spoil=None):
        sid = A.create({"no_mcp": True, **body})["id"]
        ids.append(sid)
        monkeypatch.setenv("MH_CHAT_KIND", env or A.read_meta(sid).get("kind") or "")
        monkeypatch.setattr(M, "_chat", lambda: sid)
        if spoil is not None:
            A._meta_path(sid).write_text(spoil, encoding="utf-8")
        M.schedule_task("Read returns.csv", "weekly", "Returned trays", folder=str(tmp_path), mode=mode)
        return tasks[-1]["mode"], A.read_meta(sid)
    yield go
    for sid in ids:
        s = A.LIVE.pop(sid, None)
        if s:
            s.close()


def test_a_task_runs_in_the_tab_it_was_asked_in(made, tmp_path):
    from meshpool_harness import project_store as PS
    f = tmp_path / "Bakery orders"
    f.mkdir()
    subprocess.run(["git", "init", "-q", str(f)], check=True)
    pid = PS.create("Wholesale")["id"]
    PS.update(pid, link={"type": "folder", "path": str(f)})
    mode, meta = made({"project_id": pid})
    assert meta["kind"] == "code" and meta["code_mode"] is False and not is_code_session(meta)      # a chat of the Chat tab, in a folder
    assert mode == "cowork"
    assert made({"project_id": pid}, mode="code")[0] == "code"                 # said by the one who asked
    assert made({"workdir": str(f), "kind": "code"})[0] == "code"              # a chat of the Code tab
    assert made({"workdir": str(f), "kind": "code"}, mode="cowork")[0] == "cowork"
    assert made({"workdir": str(f), "kind": "cowork"})[0] == "cowork"
    assert made({})[0] == "cowork"                                             # no folder
    for spoil in ("", "[]", "{not json"):                                      # the chat can't be read: what the agent was started with
        assert made({"workdir": str(f), "kind": "code"}, env="code", spoil=spoil)[0] == "code"
        assert made({"project_id": pid}, env="cowork", spoil=spoil)[0] == "cowork"
