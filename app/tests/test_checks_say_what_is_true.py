"""What meshpool itself says to the model and the person has to be true (blind pairs on five finance people's work, Dec
2026: right figures called wrong, a saved file called unchanged, a list of fields handed back as an error)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

docx = pytest.importorskip("docx")
openpyxl = pytest.importorskip("openpyxl")

from meshpool_harness import attach_notes as AN  # noqa: E402
from meshpool_harness.agent import core, honesty as H  # noqa: E402


def _book(p, rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(p)
    return p


def _message(p: Path) -> dict:
    """The person's message as the model gets it, with the app's own note on the file."""
    return {"role": "user", "content": "Do November like October.\n" + AN.note(p.name, str(p), p.read_bytes())}


def test_the_files_sent_with_any_message_of_the_chat_are_found(tmp_path):
    a, b = _book(tmp_path / "October (final).xlsx", [["Bank", 1306300.5]]), tmp_path / "ledger.csv"
    b.write_text("Date,Amount\n2026-11-01,1284300.50\n")
    msgs = [_message(a), {"role": "assistant", "content": "Done."}, _message(b), {"role": "user", "content": "Add a note."}]
    assert H.attached(msgs) == [a, b]


def test_a_figure_from_a_file_sent_earlier_or_from_the_persons_words_needs_no_question(tmp_path):
    """Turn two: the note's figure stood in October's file, and the check, which saw only its own workbook, told the
    person that it was "not in your files"."""
    up, chat = tmp_path / "uploads", tmp_path / "chat"
    up.mkdir()
    chat.mkdir()
    october = _book(up / "October.xlsx", [["Bank balance", 1306300.5], ["CHQ 20411", 22000]])
    made = _book(chat / "November.xlsx", [["Cheque 20411 was open in October: 22,000.00 of 1,306,300.50. New limit 47,350.00"]])
    asked = []

    def chat_model(system, user):
        asked.append(user)
        return '{"items": [{"id": 1, "status": "unsupported"}]}'
    H.new_turn()
    r = H.verify_turn(chat, [made], [], "Done.", chat_model, sent=H.attached([_message(october)]), said="The new limit is 47,350.00")
    assert r["figures"] and not r["line"] and not asked
    (chat / "other.csv").write_text("Date,Amount\n2026-11-02,15.25\n")        # with neither, it is still asked about
    H.new_turn()
    assert "not in your files" in H.verify_turn(chat, [made], [], "Done.", chat_model)["line"]


def test_a_note_may_quote_the_release_that_was_sent(tmp_path):
    chat = tmp_path / "chat"
    chat.mkdir()
    _book(chat / "model.xlsx", [["Value per share", 19.78]])
    d = docx.Document()
    d.add_paragraph("Third quarter revenue was USD 158.2 million. We value the share at USD 19.78. Typed wrong: USD 91.44.")
    d.save(chat / "note.docx")
    release = tmp_path / "release.txt"
    release.write_text("Revenue 158.2 million")
    off = [x for r in core._check_figures(chat, 0, None, [_message(release)]) for x in r["off"]]
    assert off == ["USD 91.44"]


def test_the_list_of_edit_steps_is_an_answer_not_an_error(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MH_ROOT", str(tmp_path))
    p = _book(tmp_path / "a.xlsx", [["x"]])
    text, failed = O.edit_office_file(str(p), [])
    assert "set_cell{" in text and not failed
    assert O.edit_office_file(str(p), None)[1]


def test_a_guess_about_the_file_is_told_as_a_guess():
    from meshpool_harness import chat_text as CT
    n = CT.file_note(["document", "spreadsheet"])
    assert "asks for" not in n and "the message itself decides" in n


def test_a_note_about_an_agreement_is_not_an_agreement():
    from engines.review import doc_kinds as K
    head = "Veldhaven Cold Chain, monitoring note Q3 2026\nLeverage is 4.18x on the definitions of the facility agreement."
    assert K.classify("Need the Q3 monitoring note for Thursday. One page, Word.", "word", head) != "contract"
    assert K.classify("Put this in Word.", "word", "Consulting agreement\nbetween A and B") == "contract"


def test_a_corrected_copy_is_not_called_a_change_to_the_person_s_file(tmp_path):
    import json
    from types import SimpleNamespace
    from meshpool_harness.agent.core import Agent
    me = SimpleNamespace(profile="work", _user_said=["Write me a one-page Word note on the rating."], _asked_text="",
                         _OFFICE_KIND=Agent._OFFICE_KIND)

    def note(**a):
        return Agent._scope_note(me, "edit_office_file", {"function": {"arguments": json.dumps(a)}})
    assert "this changed model.xlsx" in note(path="/f/model.xlsx")
    assert note(path="/f/model.xlsx", output="/c/model - corrected.xlsx") == ""
