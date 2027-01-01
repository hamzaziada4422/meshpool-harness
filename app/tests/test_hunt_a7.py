"""Found in use, 1 January 2027, seventh round: what a chat has read and somebody changed since, figures of long tables, a colleague's
files at the end of a turn, Plan first, a drive that goes away. Scripted replies, invented papers, no network."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_look_review import _env, agent, proj  # noqa: E402,F401


# ---------- a file the chat only read ----------------------------------------------------------------------------------------------------------
def _offer(path, price, more=""):
    from docx import Document
    d = Document()
    d.add_paragraph(f"Dinner for 120 guests, EUR {price} a head.{more}")
    d.save(path)


class Chat:
    def __init__(self, root, monkeypatch):
        from meshpool_harness import config as C
        from meshpool_harness.agent import core, office_mcp_server as OS
        from meshpool_harness.checkpoints import Checkpoints
        monkeypatch.setattr(core, "SESSIONS", C.runs_dir() / "sessions")
        self.root, self.os = root, OS
        self.a, self.said = agent(root)
        self.a.dir.mkdir(parents=True, exist_ok=True)
        self.a.checkpoint = Checkpoints(str(root), self.a.dir / "checkpoints", mode="journal")
        monkeypatch.setenv("MESHPOOL_PROJECT", str(root))
        monkeypatch.setenv("MH_CHAT_ID", self.a.id)
        monkeypatch.chdir(root)

    def read(self, name):
        text, failed = self.os.read_document(str(name))
        assert not failed, text

    def note(self):
        return self.a._changed_outside()


@pytest.fixture()
def chat(proj, monkeypatch):  # noqa: F811
    return Chat(proj, monkeypatch)


def test_a_price_somebody_changed_since_the_chat_read_it_is_read_again(chat):
    _offer(chat.root / "Offer Lund.docx", 38)
    chat.read("Offer Lund.docx")
    assert chat.note() == ""
    _offer(chat.root / "Offer Lund.docx", 41)
    said = chat.note()
    assert '"Offer Lund.docx" was changed since you last read it' in said and "Read it again" in said
    chat.read("Offer Lund.docx")
    assert chat.note() == ""


def test_nothing_is_said_of_a_plain_save_a_deleted_or_an_unread_file(chat):
    for n in ("a.docx", "b.docx", "c.docx"):
        _offer(chat.root / n, 38)
    chat.read("a.docx")
    chat.read("b.docx")
    time.sleep(0.01)
    _offer(chat.root / "a.docx", 38)
    (chat.root / "b.docx").unlink()
    _offer(chat.root / "c.docx", 50)
    assert chat.note() == ""


@pytest.mark.parametrize("tool", ["write_file", "bash"])
def test_what_the_chat_wrote_itself_is_not_said_to_be_old(chat, tool):
    f = chat.root / "prices.csv"
    f.write_text("dinner,38\n")
    chat.read("prices.csv")
    cp = chat.a.checkpoint
    cp.begin_turn("put it up")
    with cp.tool(tool, {"path": str(f), "command": "sed -i s/38/41/ prices.csv"}):
        f.write_text("dinner,41\n")
    cp.end_turn()
    assert chat.note() == ""
    f.write_text("dinner,455\n")                       # and now somebody else did: one line, not two
    assert "after you last wrote it" in chat.note() and "last read" not in chat.note()


def test_a_write_that_changed_nothing_leaves_the_file_a_read_one(chat):
    f = chat.root / "prices.csv"
    f.write_text("dinner,38\n")
    chat.read("prices.csv")
    cp = chat.a.checkpoint
    cp.begin_turn("put it up")
    with cp.tool("edit", {"path": str(f)}):
        pass                                           # the words to replace were not there
    cp.end_turn()
    f.write_text("dinner,41\n")
    assert "last read" in chat.note()


def test_a_file_outside_the_folder_is_named_with_its_place_and_several_together(chat, tmp_path, monkeypatch):
    far = tmp_path / "عروض 2027"
    far.mkdir()
    monkeypatch.setattr(chat.os, "_readable", lambda p: True)
    for f in (far / "Offer.docx", chat.root / "b.docx"):
        _offer(f, 38)
        chat.read(f)
        _offer(f, 41)
    said = chat.note()
    assert str(far / "Offer.docx") in said and '"b.docx"' in said and "were changed since you last read them" in said


def test_two_hundred_files_and_no_record_cost_nothing(chat):
    from meshpool_harness import seen_files as SF
    assert chat.note() == ""                           # no seen.json
    for i in range(200):
        f = chat.root / f"f{i}.csv"
        f.write_text("1")
        SF.note(chat.a.id, f)
        f.write_text("2,3")
    t = time.monotonic()
    assert "and 195 more" in chat.note() and time.monotonic() - t < 1.5
    (chat.a.dir / "seen.json").write_text("{broken")
    assert chat.note() == ""
