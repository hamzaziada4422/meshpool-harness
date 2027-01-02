"""A file sent in the chat: found by its name alone, and its note true when the text goes along with the message."""
from __future__ import annotations

import pytest

from meshpool_harness import attach_notes as AN
from meshpool_harness import config as C
from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture
def chat(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.setattr(O._CALL, "project", str(root), raising=False)
    monkeypatch.setattr(O._CALL, "chat", "7", raising=False)
    monkeypatch.setattr(O._CALL, "sent", None, raising=False)
    for n in ("7", "8"):
        (C.runs_dir() / "_uploads" / f"chat-{n}").mkdir(parents=True)
    return root, C.runs_dir() / "_uploads"


@pytest.mark.parametrize("asked", ["Ledger.csv", "ledger.csv", "/home/x/runs/_uploads/chat-7/Ledger.csv", "C:\\Users\\x\\Ledger.csv"])
def test_a_file_sent_in_this_chat_is_read_by_its_name(chat, asked):
    root, up = chat
    (up / "chat-7" / "Ledger.csv").write_text("Item,2025\nRent,4711\n")
    text, failed = O.read_document(asked)
    assert not failed and "4711" in text


def test_the_file_in_the_folder_comes_first_and_another_chats_file_is_never_read(chat):
    root, up = chat
    (up / "chat-7" / "a.csv").write_text("x,sent\n1,2\n")
    (root / "a.csv").write_text("x,folder\n1,2\n")
    (up / "chat-8" / "b.csv").write_text("x,secret\n1,2\n")
    assert "folder" in O.read_document("a.csv")[0]
    text, failed = O.read_document("b.csv")
    assert failed and "not found" in text and "secret" not in text


def test_the_note_of_a_document_is_true_with_and_without_its_text():
    said = AN.note("Report.docx", "/x/Report.docx", b"PK\x03\x04" + b"0" * 50)
    assert "not inlined" not in said and "Its text may be in this message already. When it is not, read it with read_document" in said
    plain = AN.without_reader(said)
    assert "read_document" not in plain and "read it with a short Python script" in plain
