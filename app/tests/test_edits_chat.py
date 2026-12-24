"""A follow-up edit as a chat runs it: the change goes into the file the person means, under the name it has, whatever
name the model gives; nothing refuses a change that was asked for; the reply says what changed; an earlier version can
be read back; Undo returns the file as it was."""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest
from docx import Document

from meshpool_harness import config as C
from meshpool_harness import outname
from meshpool_harness.agent import core
from meshpool_harness.agent import mcp as M
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.checkpoints import Checkpoints
from tests.edits_files import FEE, proposal, texts, visible, workbook

LONG = "# Tea memo\n\nTea is grown in many countries and is drunk in all of them.\n\nIt keeps for a year."
SHORT = "# Tea memo\n\nTea is drunk everywhere."


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    p = tmp_path / "work"
    p.mkdir()
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    for k, v in {"MESHPOOL_PROJECT": p, "MESHPOOL_HOME": tmp_path / "home", "MESHPOOL_MCP": tmp_path / "none.json",
                 "MESHPOOL_API_KEY": "k", "MH_GRADER": "0", "MH_LOOK_REVIEW": "0", "MH_LEARN": "0",
                 "MH_CLARITY": "0"}.items():
        monkeypatch.setenv(k, str(v))
    C.ensure_home()
    monkeypatch.setattr(outname, "_recent", lambda: [])
    monkeypatch.setattr(O, "_WROTE", {})
    yield p
    O._CALL.asked = O._CALL.chat = None


def ask(text):
    """The next message of the chat (the server gets the person's words with each call)."""
    O._CALL.asked, O._CALL.chat = text, "chat1"


def read(path: Path) -> str:
    if path.suffix == ".docx":
        return "\n".join(texts(path))
    from pypdf import PdfReader
    return "\n".join(p.extract_text() for p in PdfReader(str(path)).pages)


# ---- the file keeps its name ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("make, ext", [(O.make_document, ".docx"), (O.make_pdf, ".pdf")], ids=["word", "pdf"])
@pytest.mark.parametrize("again", ["Tea memo", "Tea memo v2", "Tea memo final v3", "Tea memo (shorter)"])
def test_make_it_shorter_is_the_same_file(proj, make, ext, again):
    ask("Write a memo about tea")
    msg, err = make(LONG, "Tea memo" + ext)
    assert not err and visible(proj) == ["Tea memo" + ext], msg
    ask("Make it shorter")
    msg, err = make(SHORT, again + ext)
    assert not err and visible(proj) == ["Tea memo" + ext], (msg, visible(proj))
    assert "everywhere" in read(proj / ("Tea memo" + ext)) and "many countries" not in read(proj / ("Tea memo" + ext))


@pytest.mark.parametrize("how", [{"in_place": False}, {"output": "Proposal v2.docx"}, {"output": "Proposal final v3.docx"}],
                         ids=["copy", "v2", "final-v3"])
def test_a_change_goes_into_the_file_not_into_a_copy_nobody_asked_for(proj, how):
    """In a file this chat made. In one the person brought, a copy the model asks for is made (test_edits_keep_both.py)."""
    ask("Write a proposal for Acme")
    O.make_document("# Proposal\n\nThe fee is 100 EGP.\n\nRegards, Sara", "Proposal.docx")
    ask("Change the sign-off to Omar")
    msg, err = O.edit_office_file("Proposal.docx", [{"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"}], **how)
    assert not err and visible(proj) == ["Proposal.docx"], (msg, visible(proj))
    assert texts(proj / "Proposal.docx")[-1] == "Regards, Omar"


def test_a_second_version_that_was_asked_for_is_made(proj):
    proposal(proj)
    ask("Save a copy as Proposal v2.docx with the sign-off changed to Omar")
    O.edit_office_file("Proposal.docx", [{"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"}],
                       output="Proposal v2.docx")
    assert visible(proj) == ["Proposal v2.docx", "Proposal.docx"]
    assert texts(proj / "Proposal.docx")[-1] == "Regards, Sara"
    ask("Write a memo about tea")
    O.make_document(LONG, "Tea memo.docx")
    ask("Save the short one as Tea memo v2.docx")
    O.make_document(SHORT, "Tea memo v2.docx")
    assert "many countries" in read(proj / "Tea memo.docx") and "everywhere" in read(proj / "Tea memo v2.docx")


def test_a_memo_the_person_changed_in_word_is_never_rebuilt_over(proj):
    ask("Write a memo about tea")
    O.make_document(LONG, "Tea memo.docx")
    d = Document(proj / "Tea memo.docx")
    d.add_paragraph("My own line, typed in Word.")
    d.save(proj / "Tea memo.docx")
    ask("Make it shorter")
    O.make_document(SHORT, "Tea memo.docx")
    assert "My own line" in read(proj / "Tea memo.docx")


# ---- a PDF ----------------------------------------------------------------------------------------------------------
def test_a_date_in_a_pdf_the_person_has_is_changed(proj):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(proj / "Invoice.pdf"))
    for page in ("Due on 3 March 2026", "Terms: 30 days"):
        c.drawString(72, 700, page)
        c.drawString(72, 680, "Acme Consulting")
        c.showPage()
    c.save()
    ask("Change the due date in the invoice to 9 March 2026")
    msg, err = O.edit_office_file("Invoice.pdf", [{"op": "replace_text", "find": "3 March 2026", "replace": "9 March 2026"}])
    got = read(proj / "Invoice.pdf")
    assert not err, msg
    assert visible(proj) == ["Invoice.pdf"] and "Due on 9 March 2026" in got and "3 March" not in got
    assert "Terms: 30 days" in got and got.count("Acme Consulting") == 2


# ---- nothing refuses a change that was asked for --------------------------------------------------------------------
@pytest.mark.parametrize("said, path", [
    (["The total is wrong, it should match the memo"], "Budget.xlsx"),
    (["Update the March number so it agrees with the report"], "Budget.xlsx"),
    (["Fix the intro, use the figures from the spreadsheet"], "Memo.docx"),
    (["Change the second paragraph to match the numbers in the Excel file"], "Memo.docx"),
    (["Replace the logo with the one from the presentation"], "Offer.docx"),
    (["Make a deck about tea", "Change the date in my invoice"], "Invoice.docx"),
    (["Make a deck about tea", "Now change the price in the price list to 50"], "Price list.xlsx"),
    (["Write a letter to the bank", "Change the March figure in my budget to 500"], "Budget.xlsx"),
    (["اعمل عرض تقديمي عن الشاي", "غير السعر في قائمة الأسعار"], "قائمة الأسعار.xlsx"),
], ids=lambda v: v[-1][:28] if isinstance(v, list) else v)
def test_a_change_that_was_asked_for_is_not_refused(proj, said, path):
    a = types.SimpleNamespace(profile="work", root=proj, _user_said=said, _asked_text=said[-1],
                              _OFFICE_KIND=getattr(core.Agent, "_OFFICE_KIND", {}))
    guard = getattr(core.Agent, "_scope_guard", lambda *x: "")             # a guard that is gone refuses nothing
    call = {"function": {"name": "edit_office_file", "arguments": json.dumps({"path": path, "operations": []})}}
    assert guard(a, "edit_office_file", call) == ""


# ---- the whole turn, with a scripted model --------------------------------------------------------------------------
@pytest.fixture()
def chat(proj, tmp_path, monkeypatch):
    """turn(message, [(tool, args), ...], reply) runs one turn of a Work chat with the real office server; it gives the
    text the person sees and what the tools answered. chat.cp is its Undo."""
    cfg = tmp_path / "mcp.json"
    env = {"PYTHONPATH": str(Path(__file__).resolve().parents[1]), "MESHPOOL_HOME": str(tmp_path / "home"),
           "MESHPOOL_PROJECT": str(proj), "PYTHONDONTWRITEBYTECODE": "1", "MH_CLARITY": "0"}
    cfg.write_text(json.dumps({"mcpServers": {"meshpool-office": {
        "command": sys.executable, "args": ["-m", "meshpool_harness.agent.office_mcp_server"], "env": env}}}))
    m = M.Manager(roots=[str(proj)], path=cfg).start(timeout=60, use_health=False)
    names = {t["function"]["name"].rsplit("__", 1)[-1]: t["function"]["name"] for t in m.schemas()}
    assert "edit_office_file" in names, m.status()
    todo, sent = [], []

    def post(self_, base, key, body, stream):
        sent.append(body)
        nxt = todo.pop(0) if todo else {"role": "assistant", "content": "Done."}
        return {"choices": [{"message": nxt, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, False
    monkeypatch.setattr(core.Agent, "_post", post)
    seen = []
    a = core.Agent(str(proj), mcp=m, emit=seen.append, mode="bypass", profile="work")
    a.checkpoint = Checkpoints(str(proj), a.dir / "checkpoints" if getattr(a, "dir", None) else tmp_path / "store", mode="journal")

    class Chat:
        cp, n = a.checkpoint, 0

        def turn(self, text, calls, reply):
            self.n += 1
            todo[:] = [{"role": "assistant", "content": "", "tool_calls": [
                {"id": f"c{self.n}{i}", "type": "function", "function": {"name": names.get(t, t), "arguments": json.dumps(args)}}]}
                for i, (t, args) in enumerate(calls)] + [{"role": "assistant", "content": reply}]
            del seen[:]
            self.cp.begin_turn(text, self.n, 0)
            a.send(text)
            self.cp.end_turn()
            said = "\n".join(str(e.get("text") or "") for e in seen if e.get("type") == "assistant")
            tools = "\n".join(str(x.get("content") or "") for x in a.messages if x.get("role") == "tool")
            return said, tools
    yield Chat()
    m.close()


def test_undo_puts_the_long_memo_back(proj, chat):
    chat.turn("Write a memo about tea", [("make_document", {"markdown": LONG, "filename": "Tea memo.docx"})],
              "I wrote the memo: Tea memo.docx.")
    was = (proj / "Tea memo.docx").read_bytes()
    chat.turn("Make it shorter", [("make_document", {"markdown": SHORT, "filename": "Tea memo.docx"})],
              "I cut the memo to one sentence.")
    assert visible(proj) == ["Tea memo.docx"]
    chat.cp.revert_to_before(2)
    assert visible(proj) == ["Tea memo.docx"] and (proj / "Tea memo.docx").read_bytes() == was


def test_the_reply_says_what_changed_when_the_model_only_says_done(proj, chat):
    proposal(proj)
    said, tools = chat.turn("Change the sign-off to Omar", [("edit_office_file", {"path": "Proposal.docx", "operations": [
        {"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"}]})], "Done.")
    assert texts(proj / "Proposal.docx")[-1] == "Regards, Omar", tools
    assert "Proposal.docx" in said and "Omar" in said, said


def test_a_reply_that_already_says_it_is_left_alone(proj, chat):
    proposal(proj)
    said, _ = chat.turn("Change the sign-off to Omar", [("edit_office_file", {"path": "Proposal.docx", "operations": [
        {"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"}]})],
        "The sign-off in Proposal.docx now reads \u201cRegards, Omar\u201d.")
    assert said.strip() == "The sign-off in Proposal.docx now reads \u201cRegards, Omar\u201d."


def test_the_old_wording_can_be_read_back(proj, chat):
    """"Put back the old intro" two turns later: the model needs the words as they were, and Undo would take the later
    change along. `version` counts back: 1 is the file before this chat's last change to it, 2 the one before that."""
    proposal(proj)
    chat.turn("Shorten the fee sentence", [("edit_office_file", {"path": "Proposal.docx", "operations": [
        {"op": "replace_text", "find": FEE, "replace": "100 EGP a month."}]})], "The fee sentence is shorter.")
    chat.turn("Change the sign-off to Omar", [("edit_office_file", {"path": "Proposal.docx", "operations": [
        {"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"}]})], "Signed by Omar now.")
    _, before = chat.turn("Hello", [], "Hello.")
    _, tools = chat.turn("Put back the old fee sentence", [("read_document", {"path": "Proposal.docx", "version": 2})], "One moment.")
    assert FEE in tools[len(before):], tools[len(before):][:400]


def test_a_change_that_did_not_happen_is_not_called_done(proj, chat):
    proposal(proj)
    (proj / "notes.txt").write_text("Meet on Wednesday\n")
    said, _ = chat.turn("Take the discount sentence out", [("edit_office_file", {"path": "Proposal.docx", "operations": [
        {"op": "delete_paragraph", "find": "A 5% discount applies"}]})], "Done.")
    assert "Proposal.docx was not changed." in said, said


def test_a_text_file_changed_by_a_script_is_said_too(proj, chat):
    (proj / "notes.txt").write_text("Agenda\nMeet on Wednesday\n")
    patch = "*** Begin Patch\n*** Update File: notes.txt\n@@\n-Meet on Tuesday\n+Meet on Friday\n*** End Patch"
    said, tools = chat.turn("Meet on Friday", [("apply_patch", {"input": patch}), ("shell", {"command": [
        sys.executable, "-c", "p='notes.txt';s=open(p).read();open(p,'w').write(s.replace('Wednesday','Friday'))"]})], "Done.")
    assert 'notes.txt: "Wednesday" is now "Friday".' in said and "not changed" not in said, (said, tools)


def test_two_chapters_asked_for_together_are_two_files(proj, chat):
    text = "# Chapter {}\n\nThe sales team in Cairo grew revenue. {}"
    chat.turn("Write chapter 1 and chapter 2 of my novel", [
        ("make_document", {"markdown": text.format(1, "one"), "filename": "Chapter 1.docx"}),
        ("make_document", {"markdown": text.format(2, "two"), "filename": "Chapter 2.docx"})],
        "I wrote both chapters: Chapter 1.docx and Chapter 2.docx.")
    assert visible(proj) == ["Chapter 1.docx", "Chapter 2.docx"]
    assert "one" in read(proj / "Chapter 1.docx") and "two" in read(proj / "Chapter 2.docx")


def test_next_years_budget_leaves_this_years_alone(proj, chat):
    import openpyxl
    workbook(proj, "Budget 2025.xlsx")
    was = (proj / "Budget 2025.xlsx").read_bytes()
    chat.turn("Roll my 2025 budget forward to 2026", [("edit_office_file", {
        "path": "Budget 2025.xlsx", "output": "Budget 2026.xlsx",
        "operations": [{"op": "set_cell", "sheet": "Sales", "cell": "B2", "value": 999}]})], "I made Budget 2026.xlsx.")
    assert (proj / "Budget 2025.xlsx").read_bytes() == was
    assert openpyxl.load_workbook(proj / "Budget 2026.xlsx")["Sales"]["B2"].value == 999
