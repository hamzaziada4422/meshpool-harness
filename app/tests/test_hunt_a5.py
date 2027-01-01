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


# ---------- which passages of a project's files go with the question -----------------------------------------------------------------------
def _book(filler: str, hit: str) -> bytes:
    return "\n\n".join([f"{i}. " + filler * 6 for i in range(1, 30)] + [hit] + [f"{i}. " + filler * 6 for i in range(31, 60)]).encode()


@pytest.mark.parametrize("filler, hit, asked", [
    ("The manager looks after the stairs and reports each quarter. ", "Penalty for late delivery: 2 per cent a week.", "what is the penalty for late delivery?"),
    ("يلتزم المدير بنظافة السلالم ويقدم تقريراً كل ربع سنة. ", "غرامة التأخير في التسليم: ٢٪ عن كل أسبوع.", "كم غرامة التأخير في التسليم؟"),
    ("Управляющий следит за чистотой лестниц и отчитывается раз в квартал. ", "Штраф за просрочку поставки: 2 процента в неделю.", "какой штраф за просрочку поставки?"),
    ("Ο διαχειριστής φροντίζει τις σκάλες και αναφέρει κάθε τρίμηνο. ", "Ποινική ρήτρα καθυστέρησης: 2 τοις εκατό την εβδομάδα.", "ποια είναι η ποινική ρήτρα καθυστέρησης;"),
    ("管理人负责楼梯并每季度报告。", "逾期交货违约金：每周百分之二。", "逾期交货的违约金是多少？")], ids=["English", "Arabic", "Russian", "Greek", "Chinese"])
def test_the_clause_asked_for_goes_along_in_every_script(office, filler, hit, asked):
    pid = office.project()
    PS.knowledge_add(pid, "contract.txt", _book(filler, hit))
    got = PS.knowledge_context(pid, asked)
    assert hit in got and got == PS.knowledge_context(pid, asked)                   # and the same each time


def test_a_file_with_the_common_words_in_every_paragraph_doesnt_push_out_the_answer(office):
    pid, asked = office.project(), "what does the surveyor say about the roof over block C? quote the sentence"
    rules = "\n\n".join(f"{i}. Nobody may say that the roof of a block is theirs; block C has a sentence on the roof. " + "Ask the office. " * 60 for i in range(40))
    PS.knowledge_add(pid, "Minutes 2023.txt", rules.encode())
    PS.knowledge_add(pid, "Survey 2026.txt", ("\n\n".join(["The stairs are sound. " * 50] * 40) + "\n\nSlates are missing over block C, and the surveyor puts the roof at 186,400.").encode())
    got = PS.knowledge_context(pid, asked)
    assert "186,400" in got and "[Minutes 2023.txt, passage" in got                 # the room is shared
    for i in range(5):                                                              # short notes don't take all of it either
        PS.knowledge_add(pid, f"A note {i}.txt", (f"Note {i}. " + "Bins go out on Monday. " * 60).encode())
    assert "186,400" in PS.knowledge_context(pid, asked)
    assert all(f"[A note {i}.txt]" in PS.knowledge_context(pid, "hello") for i in range(4))         # nothing else to show: as many as fit


def test_a_file_that_has_the_whole_answer_keeps_its_passages(office):
    pid = office.project()
    PS.knowledge_add(pid, "Lease.txt", "\n\n".join(f"Dilapidations under the lease, part {i}. " + "Plain words here. " * 55 for i in range(4)).encode())
    PS.knowledge_add(pid, "Diary.txt", "\n\n".join(f"Day {i}: read the lease. " + "Plain words here. " * 60 for i in range(20)).encode())
    got = PS.knowledge_context(pid, "what are the dilapidations under the lease?")
    assert got.count("[Lease.txt, passage") >= 3
