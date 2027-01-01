"""Found in use, 1 January 2027, fifth round: a project's own files in its chats, a project's folder that moved, and the card that
asks a question. Scripted replies, invented papers, no network."""
import time
from pathlib import Path

import pytest

from meshpool_harness import chats
from meshpool_harness import config as C
from meshpool_harness import project_store as PS
from meshpool_harness.agent import core
from meshpool_harness.agent import office_mcp_server as OS
from meshpool_harness.ui import agent_api as A

SURVEY = "\n\n".join(["Filler about the stairs. " * 60] * 9 + ["The roof over block C costs 186,400, says the surveyor."])


@pytest.fixture
def office(tmp_path, monkeypatch):
    """Chats that run for real up to the model's call; `got` has what the model was sent last."""
    for k, v in {"MESHPOOL_HOME": "mh", "HOME": "home", "USERPROFILE": "home", "MH_RUNS_DIR": "runs"}.items():
        monkeypatch.setenv(k, str(tmp_path / v))
    for holder in (core, A, chats):
        monkeypatch.setattr(holder, "SESSIONS", tmp_path / "runs" / "sessions")
    C.ensure_home()
    (tmp_path / "linked").mkdir()
    (tmp_path / "linked" / "rents.csv").write_text("flat,rent\n27,900\n")

    class Office:
        folder, got, act = tmp_path / "linked", "", staticmethod(lambda agent: None)

        def project(self, linked=True):
            return PS.create("Harbour Row", link={"type": "folder", "path": str(self.folder)} if linked else None)["id"]

        def chat(self, pid, **kw):
            return chats.get(chats.create({"project_id": pid, "no_mcp": True, "mode": "auto", **kw})["id"], no_mcp=True)

        def say(self, s, text):
            s.send(text)
            end = time.time() + 60
            while s.state in ("working", "waiting") and time.time() < end:
                with s.changed:
                    s.changed.wait(0.2)
            return self.got

    o = Office()

    def reply(agent, turn):
        o.got = str([m for m in agent.messages if m["role"] == "user"][-1]["content"])
        o.act(agent)
        return {"role": "assistant", "content": "Right."}, False
    monkeypatch.setattr(core.Agent, "_chat", reply)
    yield o
    for s in list(A.LIVE.values()):
        s.close()
    A.LIVE.clear()


def _reads(s, path) -> bool:
    """May this chat's read_document open the path."""
    OS._CALL.chat = s.id
    try:
        return OS._readable(Path(path))
    finally:
        OS._CALL.chat = None


# ---------- a project's own files in a chat that works in a linked folder ------------------------------------------------------------------
def test_a_chat_in_a_linked_folder_can_open_the_projects_own_files(office):
    pid = office.project()
    PS.knowledge_add(pid, "Condition survey 2026.txt", SURVEY.encode())
    a, b = office.chat(pid), office.chat(pid)
    said = office.say(a, "what does the surveyor say about the roof over block C?")
    path = said.split("- Condition survey 2026.txt (", 1)[1].split("): ", 1)[0]
    assert Path(path).read_text() == SURVEY
    assert _reads(a, path) and a.agent._outside_path(path) == ""                    # opened without a question
    assert not _reads(b, path)                                                      # another chat of the same project has its own
    assert [p.name for p in office.folder.rglob("*")] == ["rents.csv"]              # nothing of it in the person's folder


def test_a_chat_in_a_private_folder_is_told_the_path_too(office):
    pid = office.project(linked=False)
    PS.knowledge_add(pid, "Lease (signed).txt", SURVEY.encode())
    s = office.chat(pid)
    assert "- Lease (signed).txt (knowledge/Lease (signed).txt): " in office.say(s, "what does the lease say?")
    assert (Path(s.workdir) / "knowledge" / "Lease (signed).txt").read_text() == SURVEY


@pytest.mark.parametrize("how", ["moved into it later", "started in its folder, no project picked", "incognito"])
def test_the_other_ways_into_a_project(office, how):
    pid = office.project()
    PS.knowledge_add(pid, "Survey.txt", SURVEY.encode())
    s = office.chat(pid if how == "incognito" else "", workdir=str(office.folder), incognito=how == "incognito")
    if how == "moved into it later":
        A.write_meta(s.id, project_unbound=True)
        assert "Survey.txt" not in office.say(s, "hello there, what can you do for me?")
        A.thread_action(s.id, {"action": "move", "project_id": pid})
    said = office.say(s, "what does the survey say about the roof?")
    mine = s.attachments_dir() / "knowledge" / "Survey.txt"
    assert (f"- Survey.txt ({mine})" in said and mine.read_text() == SURVEY) if how != "incognito" else \
        ("Survey.txt" not in said and not mine.exists())
