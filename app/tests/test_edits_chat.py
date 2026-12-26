"""A follow-up edit as a chat runs it, with a scripted model and the real office server: an earlier version can be read
back, what was asked for as two files is two files, and next year's file leaves this year's alone."""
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


def test_two_chapters_asked_for_together_are_two_files(proj, chat):
    text = "# Chapter {}\n\nThe sales team in Cairo grew revenue. {}"
    chat.turn("Write chapter 1 and chapter 2 of my novel", [
        ("make_document", {"markdown": text.format(1, "one"), "filename": "Chapter 1.docx"}),
        ("make_document", {"markdown": text.format(2, "two"), "filename": "Chapter 2.docx"})],
        "I wrote both chapters: Chapter 1.docx and Chapter 2.docx.")
    assert visible(proj) == ["Chapter 1.docx", "Chapter 2.docx"]
    assert "one" in texts(proj / "Chapter 1.docx")[-1] and "two" in texts(proj / "Chapter 2.docx")[-1]


def test_next_years_budget_leaves_this_years_alone(proj, chat):
    import openpyxl
    workbook(proj, "Budget 2025.xlsx")
    was = (proj / "Budget 2025.xlsx").read_bytes()
    chat.turn("Roll my 2025 budget forward to 2026", [("edit_office_file", {
        "path": "Budget 2025.xlsx", "output": "Budget 2026.xlsx",
        "operations": [{"op": "set_cell", "sheet": "Sales", "cell": "B2", "value": 999}]})], "I made Budget 2026.xlsx.")
    assert (proj / "Budget 2025.xlsx").read_bytes() == was
    assert openpyxl.load_workbook(proj / "Budget 2026.xlsx")["Sales"]["B2"].value == 999
