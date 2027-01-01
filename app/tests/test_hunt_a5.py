"""Found in use, 1 January 2027, fifth round: a project's own files in its chats, a project's folder that moved, and the card that
asks a question. Scripted replies, invented papers, no network."""
import base64
import sys
import time
from pathlib import Path

import pytest

from meshpool_harness import chats
from meshpool_harness import config as C
from meshpool_harness import project_store as PS
from meshpool_harness.agent import core
from meshpool_harness.agent import office_mcp_server as OS
from meshpool_harness.ui import agent_api as A

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401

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


def test_a_letter_on_the_projects_letterhead_keeps_its_logo_and_footer(office):
    import io

    import docx
    from PIL import Image
    logo, paper = io.BytesIO(), io.BytesIO()
    Image.new("RGB", (200, 60), "navy").save(logo, "PNG")
    logo.seek(0)
    d = docx.Document()
    d.sections[0].header.paragraphs[0].add_run().add_picture(logo)._inline.docPr.set("descr", "Company logo")
    d.sections[0].footer.paragraphs[0].text = "Prepared by Lazard"
    d.save(paper)
    pid = office.project()
    PS.knowledge_add(pid, "Letterhead.docx", paper.getvalue())
    s = office.chat(pid)

    def write(agent):
        x = docx.Document(str(s.attachments_dir() / "knowledge" / "Letterhead.docx"))
        x.add_paragraph("Dear Mrs Haddad")
        x.save(str(office.folder / "Letter to flat 27.docx"))
    office.act = write
    office.say(s, "write the letter to flat 27 on our paper, please")
    top = docx.Document(str(office.folder / "Letter to flat 27.docx")).sections[0]
    assert "blip" in top.header._element.xml and top.footer.paragraphs[0].text == "Prepared by Lazard"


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


@pytest.mark.parametrize("asked", ["which roof quote is cheapest: Ann, Bob or Carl?", "compare the three quotes for the roof"])
def test_short_files_that_answer_as_well_as_a_long_one_all_go_along(office, asked):
    pid = office.project()
    for who, price in (("Ann", "11,111"), ("Bob", "22,222"), ("Carl", "33,333")):
        PS.knowledge_add(pid, f"Quote {who}.txt", (f"{who} offers to repair the roof. " + "We bring our own ladder. " * 52 + f"Price {price}.").encode())
    lease = "\n\n".join(f"{i}. The tenant keeps the roof free of leaves and pays the quote of the office. " + "Plain words here. " * 50 for i in range(30))
    PS.knowledge_add(pid, "Zlease.txt", lease.encode())
    got = PS.knowledge_context(pid, asked)
    assert all(x in got for x in ("11,111", "22,222", "33,333", "[Zlease.txt, passage")) and "no room" not in got
    for who in ("Dina", "Emil"):                                                     # more than fit: the ones left out are named
        PS.knowledge_add(pid, f"Quote {who}.txt", (f"{who} offers to repair the roof. " + "We bring our own ladder. " * 52).encode())
    got = PS.knowledge_context(pid, asked)
    assert all((f"[Quote {w}.txt]" in got) != (f"{w}.txt" in got.split("no room here for the text of: ")[1].split("\n")[0]) for w in ("Ann", "Bob", "Carl", "Dina", "Emil"))


# ---------- a project's file that was replaced or added later ------------------------------------------------------------------------------
def _copy(s, linked, name) -> Path:
    return (s.attachments_dir() if linked else Path(s.workdir)) / "knowledge" / name


@pytest.mark.parametrize("linked", [True, False], ids=["a linked folder", "a private folder"])
@pytest.mark.parametrize("old_chat", [False, True], ids=["", "begun before this was kept"])
def test_a_replaced_and_an_added_file_reach_a_chat_already_begun(office, linked, old_chat):
    pid = office.project(linked)
    PS.knowledge_add(pid, "Minutes.txt", b"old paper")
    PS.knowledge_add(pid, "Lease.txt", b"the lease")
    s = office.chat(pid)
    assert "[meshpool] The files of this chat's project" not in office.say(s, "read the minutes please, all of them")
    if old_chat:
        A.write_meta(s.id, project_files={})
    assert "The files of this chat's project" not in office.say(s, "and now the second page of the minutes")          # nothing changed
    PS.knowledge_add(pid, "Minutes.txt", b"new paper")
    PS.knowledge_add(pid, "Later.txt", b"later")
    said = office.say(s, "i put newer minutes in the project just now. what does item 30 say there?").split("The files of this chat's project", 1)[1]
    assert "out of date: Minutes.txt. New: Later.txt." in said and "Lease" not in said.split("New: Later.txt.")[0]
    assert _copy(s, linked, "Minutes.txt").read_text() == "new paper" and _copy(s, linked, "Later.txt").read_text() == "later"
    shown = [e["text"] for e in s.events if e["type"] == "user"][-1]
    assert shown == "i put newer minutes in the project just now. what does item 30 say there?"                     # hidden from the person
    assert "The files of this chat's project" not in office.say(s, "thanks, and item 31 of the minutes?")             # said once
    s.rewind([i for i, e in enumerate(s.events) if e["type"] == "user"][2])
    assert "out of date: Minutes.txt" in office.say(s, "what does item 30 say?")                                     # Try again says it again
    assert {p.name for p in office.folder.rglob("*")} == {"rents.csv"}


@pytest.mark.parametrize("old_chat", [False, True], ids=["", "begun before this was kept"])
def test_a_copy_the_chat_changed_itself_stays(office, old_chat):
    pid = office.project(linked=False)
    for n in ("Budget.txt", "Notes.txt", "Gone.txt"):
        PS.knowledge_add(pid, n, b"first")
    s = office.chat(pid)

    def work(agent):
        (Path(s.workdir) / "knowledge" / "Budget.txt").write_text("the chat's own figures")
        (Path(s.workdir) / "knowledge" / "Gone.txt").unlink()
    office.act = work
    office.say(s, "put my figures into the budget and remove gone.txt")
    office.act = lambda agent: None
    if old_chat:
        A.write_meta(s.id, project_files={})
    PS.knowledge_add(pid, "Budget.txt", b"second")
    said = office.say(s, "what is the budget for the roof now?")
    assert _copy(s, False, "Budget.txt").read_text() == "the chat's own figures" and "out of date" not in said
    if not old_chat:
        assert "left here as this chat made them: Budget.txt." in said and not _copy(s, False, "Gone.txt").exists()
    assert "The files of this chat's project" not in office.say(s, "and the budget for the stairs?")


def test_undo_or_a_move_to_another_project_leaves_no_old_paper(office):
    pid, other = office.project(), office.project()
    PS.knowledge_add(pid, "Minutes.txt", b"old paper")
    PS.knowledge_add(other, "Rules.txt", b"rules")
    s = office.chat(pid)
    office.say(s, "read the minutes please, all of them")
    PS.knowledge_add(pid, "Minutes.txt", b"new paper")
    office.say(s, "read the minutes again, all of them")
    mine = _copy(s, True, "Minutes.txt")
    mine.write_text("old paper")                                                    # Undo put the version before back
    assert "out of date: Minutes.txt" in office.say(s, "what do the minutes say now?") and mine.read_text() == "new paper"
    A.thread_action(s.id, {"action": "move", "project_id": other})
    said = office.say(s, "what do the rules say about bins?")
    assert not mine.exists() and "- Rules.txt (" in said and "The files of this chat's project" not in said


def test_a_fork_gets_copies_of_its_own(office):
    pid = office.project()
    PS.knowledge_add(pid, "Minutes.txt", b"old paper")
    s = office.chat(pid)
    office.say(s, "read the minutes please, all of them")
    f = chats.get(s.fork([i for i, e in enumerate(s.events) if e["type"] == "user"][0]), no_mcp=True)
    said = office.say(f, "and what do the minutes say about bins?")
    assert f"- Minutes.txt ({_copy(f, True, 'Minutes.txt')}): " in said and _reads(f, _copy(f, True, "Minutes.txt"))


# ---------- another file under a name the project has ---------------------------------------------------------------------------------------
def test_a_file_put_over_another_one_is_said(office):
    pid = office.project()
    assert "replaced" not in PS.knowledge_add(pid, "Minutes 2023.txt", b"old paper")
    assert "replaced" not in PS.knowledge_add(pid, "Minutes 2023.txt", b"old paper")        # the same file again loses nothing
    act = {"action": "knowledge_add", "name": "Minutes 2023.txt", "data": base64.b64encode(b"new paper").decode()}
    assert PS.api_action(pid, act)["replaced"] == "Minutes 2023.txt" and "replaced" not in PS.api_action(pid, act)
    PS.knowledge_remove(pid, "Minutes 2023.txt")
    assert "replaced" not in PS.knowledge_add(pid, "Minutes 2023.txt", b"third")


def test_the_page_names_the_file_that_was_replaced(page):  # noqa: F811
    page.evaluate("async () => { const r = await post('/api/pj', {name: 'Harbour Row'}); await openProject(r.id); }")
    page.wait_for_selector("#pjFileIn", state="attached")

    def add(*files):
        page.evaluate("() => document.querySelector('#toasts')?.replaceChildren()")
        page.set_input_files("#pjFileIn", [{"name": n, "mimeType": "text/plain", "buffer": b} for n, b in files])
        page.wait_for_selector("#toasts .toast")
        return page.inner_text("#toasts .toast")
    assert add(("Minutes 2023.txt", b"old paper")) == "File added"
    assert add(("Minutes 2023.txt", b"new paper")) == "Replaced Minutes 2023.txt"
    assert add(("Minutes 2023.txt", b"third paper"), ("Lease.txt", b"lease")) == "Replaced Minutes 2023.txt. File added"


# ---------- what is remembered for a project, in a folder that two projects share -----------------------------------------------------------
def test_the_memory_tools_of_a_chat_know_its_own_project_only(office, monkeypatch):
    from meshpool_harness.agent import assistant_mcp_server as M
    a, b = office.project(), office.project()
    PS.memory_add(a, "Client A pays 1.2 million")
    PS.memory_add(b, "The fee of the Bergen office is 0.9 million")
    mine, theirs = office.chat(a), office.chat(b)
    PS.update(b, description="used last")

    def tool(s, name, **args):
        monkeypatch.setenv("MESHPOOL_PROJECT", s.workdir)
        monkeypatch.setenv("MH_CHAT_ID", s.id)
        return M.TOOLS[name].fn(**args)
    for s, own, other in ((mine, "Client A pays 1.2 million", "Bergen"), (theirs, "The fee of the Bergen office is 0.9 million", "Client A")):
        said = tool(s, "memory_view")
        assert own in said and other not in said
    assert tool(mine, "memory_forget", text="The fee of the Bergen office is 0.9 million") == "Nothing in memory matched that." and "Bergen" in PS.memory(b)
    # a note for another project's folder is saved there, and names none of its lines
    far = PS.new_scratch(b)
    assert tool(mine, "project_note", note="The fee of the Bergen office is 0.8 million", folder=far) == "Saved to this project's memory."
    assert "The fee of the Bergen office is 0.9 million" in tool(theirs, "project_note", note="The fee of the Bergen office is 0.7 million")
    # taken out of its project, or never in one: the folder alone doesn't say whose notes to show
    for s in (mine, office.chat("", workdir=str(office.folder))):
        A.write_meta(s.id, project_id="", project_unbound=s is mine)
        assert tool(s, "memory_view") == "Memory is empty."
    assert "Removed 1" in tool(theirs, "memory_forget", text="The fee of the Bergen office is 0.9 million") and "0.9" not in PS.memory(b)


# ---------- the folder of a project is gone --------------------------------------------------------------------------------------------------
def test_a_chat_whose_folder_is_gone_says_where_its_history_is(office):
    pid = office.project()
    s = office.chat(pid)
    office.say(s, "what stands in the rents file, please?")
    s.close()
    A.LIVE.pop(s.id)
    office.folder.rename(office.folder.with_name("linked 2027"))
    seen = A.view(s.id, 0)
    assert seen["readonly"] and "Its history is above" in seen["events"][-1]["text"]        # the sentence stands under the messages


# ---------- the card that asks several questions, from the keyboard -------------------------------------------------------------------------
CARD = """() => { window._sent = []; const was = fetch; window.fetch = (u, o) => String(u).endsWith('/reply')
    ? (_sent.push(JSON.parse(o.body).answers), Promise.resolve(new Response('{}'))) : was(u, o);
  applyEv({type: 'question', id: 'q1', i: 1, timeout_s: 600, questions: [
    {question: 'Who is it for?', options: [{label: 'The board'}, {label: 'A client'}]},
    {question: 'What tone?', options: [{label: 'Formal'}, {label: 'Friendly'}]},
    {question: 'How long?', options: [{label: 'A page'}, {label: 'Two pages'}]}]}); document.querySelector('#input').focus(); }"""
NOW = """() => ({q: document.querySelector('.qcard .qq:not([hidden]) .qtext').textContent, at: document.activeElement.dataset.l || document.activeElement.id || document.activeElement.className,
  sent: _sent.map(a => a.map(x => x.selected[0])), box: document.querySelector('#input').value})"""


def test_back_goes_back_and_the_number_keys_answer_every_question(page):  # noqa: F811
    _fake_chat(page, "t-a5-card")
    page.evaluate(CARD)

    def press(key, want):
        page.keyboard.press(key)
        page.wait_for_function("q => document.querySelector('.qcard .qq:not([hidden]) .qtext').textContent === q", arg=want)
        return page.evaluate(NOW)
    assert press("2", "What tone?")["at"] == "Formal"                               # the focus went along
    assert press("2", "How long?")["at"] == "A page"
    page.focus(".qcard .qback")
    got = press("Enter", "What tone?")
    assert got["at"] == "Friendly" and not got["sent"]                              # the answer given before, to be changed
    press("1", "How long?")
    page.keyboard.press("2")
    page.focus(".qcard .qback")
    assert not press("Enter", "What tone?")["sent"]                                 # also when the last one is answered
    page.focus(".qcard .qsend")
    assert press("Enter", "How long?")["at"] == "Two pages"
    page.keyboard.press("Enter")                                                    # on a chosen row: sent, once
    page.wait_for_function("() => _sent.length")
    got = page.evaluate(NOW)
    assert got["sent"] == [["A client", "Formal", "Two pages"]] and got["box"] == ""


def test_enter_held_down_on_back_sends_nothing(page):  # noqa: F811
    _fake_chat(page, "t-a5-held")
    page.evaluate(CARD)
    page.keyboard.press("1")
    page.wait_for_function("() => document.activeElement.dataset.l === 'Formal'")
    page.focus(".qcard .qback")
    for _ in range(5):                                                              # a key that is down again without coming up repeats
        page.keyboard.down("Enter")
    page.keyboard.up("Enter")
    got = page.evaluate(NOW)
    assert got["q"] == "Who is it for?" and got["at"] == "The board" and not got["sent"]
