"""One click after a document was made again: "Keep both" brings the earlier version back beside the new one, "Replace the
earlier one" puts a second file in the place of the first. Undo takes it all back, a restart changes nothing, and a file
the person changed is never touched."""
from __future__ import annotations

import pytest

from meshpool_harness.agent import mine, twins
from meshpool_harness.checkpoints import Checkpoints
from meshpool_harness.ui import workbench as W
from tests.edits_files import visible
from tests.test_edits_chat import LONG, SHORT, chat, proj, read  # noqa: F401 - the fixtures
from tests.test_edits_keep_both import OMAR, SARA


def make(chat, asked, text, name):  # noqa: F811
    return chat.turn(asked, [("make_document", {"markdown": text, "filename": name})], "It is ready.")


def chat_id():
    return mine._load()[-1]["chat"]


def offers(cp):
    """{file: what its card offers}, by turn, as the page gets it."""
    return [{c["path"]: c["twin"] for c in t["changed"] if c.get("twin")} for t in twins.mark(W.own_changes(cp.turns(), cp.root), cp, chat_id())]


def test_keep_both_after_a_replacement(proj, chat):  # noqa: F811
    make(chat, "Write a memo about tea", LONG, "Tea memo.docx")
    was = (proj / "Tea memo.docx").read_bytes()
    assert offers(chat.cp) == [{}]                                    # one file, made once: nothing to choose
    make(chat, "Make it shorter", SHORT, "Tea memo.docx")
    now = (proj / "Tea memo.docx").read_bytes()
    cp = Checkpoints(str(proj), chat.cp.store, mode="journal")         # after a restart
    assert offers(cp) == [{}, {"Tea memo.docx": "both"}]
    r = twins.choose(cp, chat_id(), "Tea memo.docx")
    assert visible(proj) == ["Tea memo (earlier).docx", "Tea memo.docx"] and r["name"] == "Tea memo (earlier).docx" and r["turn"] == 2
    assert (proj / r["name"]).read_bytes() == was and (proj / "Tea memo.docx").read_bytes() == now
    assert offers(cp) == [{}, {}]
    cp.revert_to_before(2)
    assert visible(proj) == ["Tea memo.docx"] and (proj / "Tea memo.docx").read_bytes() == was


def test_replace_the_earlier_one_after_a_second_file_and_back(proj, chat):  # noqa: F811
    make(chat, "Write a job offer letter for Sara", SARA, "Offer letter.docx")
    sara = (proj / "Offer letter.docx").read_bytes()
    make(chat, "Change the name to Omar", OMAR, "Offer letter.docx")
    omar = (proj / "Offer letter (Omar).docx").read_bytes()
    cp = Checkpoints(str(proj), chat.cp.store, mode="journal")
    assert offers(cp) == [{}, {"Offer letter (Omar).docx": "one"}]
    r = twins.choose(cp, chat_id(), "Offer letter (Omar).docx")
    assert visible(proj) == ["Offer letter.docx"] and (proj / "Offer letter.docx").read_bytes() == omar
    assert r["gone"] == ["Offer letter (Omar).docx"]
    assert offers(cp)[1] == {"Offer letter.docx": "both"}             # and the way back
    twins.choose(cp, chat_id(), "Offer letter.docx")
    assert (proj / "Offer letter (earlier).docx").read_bytes() == sara and (proj / "Offer letter.docx").read_bytes() == omar
    cp.revert_to_before(2)
    assert visible(proj) == ["Offer letter.docx"] and (proj / "Offer letter.docx").read_bytes() == sara


@pytest.mark.parametrize("changed", ["Offer letter.docx", "Offer letter (Omar).docx"])
def test_a_file_the_person_changed_since_is_not_touched(proj, chat, changed):  # noqa: F811
    from docx import Document
    make(chat, "Write a job offer letter for Sara", SARA, "Offer letter.docx")
    make(chat, "Omar too", OMAR, "Offer letter.docx")
    d = Document(proj / changed)
    d.add_paragraph("My own line")
    d.save(proj / changed)
    was = {f: (proj / f).read_bytes() for f in visible(proj)}
    assert offers(chat.cp) == [{}, {}]
    with pytest.raises(ValueError, match="changed since"):
        twins.choose(chat.cp, chat_id(), "Offer letter (Omar).docx")
    assert {f: (proj / f).read_bytes() for f in visible(proj)} == was


def test_a_name_that_is_taken_is_not_written_over(proj, chat):  # noqa: F811
    make(chat, "Write a memo about tea", LONG, "Tea memo.docx")
    (proj / "Tea memo (earlier).docx").write_bytes(b"mine")
    make(chat, "Make it shorter", SHORT, "Tea memo.docx")
    assert twins.choose(chat.cp, chat_id(), "Tea memo.docx")["name"] == "Tea memo (earlier 2).docx"
    assert (proj / "Tea memo (earlier).docx").read_bytes() == b"mine" and "many countries" in read(proj / "Tea memo (earlier 2).docx")


def test_only_a_file_with_a_choice_is_taken(proj, chat):  # noqa: F811
    make(chat, "Write a memo about tea", LONG, "Tea memo.docx")
    for rel in ("Tea memo.docx", "../x.docx", "none.docx", ""):
        with pytest.raises(ValueError):
            twins.choose(chat.cp, chat_id(), rel)
    assert visible(proj) == ["Tea memo.docx"]


def test_a_letter_turned_into_another_by_an_edit_can_be_kept_too(proj, chat):  # noqa: F811
    make(chat, "Write a job offer letter for Sara", SARA, "Offer letter.docx")
    _said, tools = chat.turn("Omar too", [("edit_office_file", {"path": "Offer letter.docx", "operations": [
        {"op": "replace_text", "find": "Sara", "replace": "Omar"}]})], "It is ready.")
    assert "keeps both" in tools and offers(chat.cp)[1] == {"Offer letter.docx": "both"}
    chat.turn("Make the role manager", [("edit_office_file", {"path": "Offer letter.docx", "operations": [
        {"op": "replace_text", "find": "analyst", "replace": "manager"}]})], "It is ready.")
    assert offers(chat.cp)[2] == {}                                   # a small change: Undo is enough
