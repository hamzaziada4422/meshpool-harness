"""A chat can put questions to a set of files (fault 4 of the brief: the document grid was there and no chat tool offered it).

Door: the office tool document_grid(files, questions, answers=None, save_as=None), called the way a chat calls it. answers: a list of
{"file", "question", "answer", "quote", "page"} from an agent that reads for itself, when the call names no model. A stand-in plays the model."""
import os
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
from meshpool_harness.agent.toolset import FIND
from test_toolset import _env, chat, say  # noqa: F401  (the fixture sets the scene for the two others)

O = "mcp__meshpool_office__"
RENT = "The monthly rent of the shop in {place} is EGP {rent} and it is paid in advance on the first day of each month to the landlord. " * 2
QS = ["Monthly rent", "Notice period"]


@pytest.fixture()
def leases(tmp_path):
    d = tmp_path / "chat" / "leases"
    d.mkdir(parents=True)
    for place, rent, days in (("Maadi", "12,000", 60), ("Zamalek", "31,500", 90)):
        D.word(d / f"{place}.docx", RENT.format(place=place, rent=rent), f"Notice. Either party may end this lease with a notice period of {days} days given in writing. " * 2)
    return tmp_path / "chat"


class ByFile(D.Reader):
    """Reads the rent and the notice of whichever lease is in front of it."""

    def __init__(self, boom=None):
        super().__init__({}, boom)

    def chat(self, *, messages, **kw):
        said = str(messages)
        a, b = ("12,000", "60") if "Maadi" in said else ("31,500", "90")
        self.book = {"Notice period": (f"{b} days", f"{b} days", f"a notice period of {b} days"), "Monthly rent": (f"EGP {a}", f"EGP {a}", f"EGP {a}")}
        return super().chat(messages=messages, **kw)


def _filled(path) -> str:
    return "\n".join(D.words_of(ws) for ws in load_workbook(path).worksheets)


# ---------------------------------------------------------------------------------------------- the tool itself
def test_a_folder_of_files_and_two_questions_give_a_table(leases, monkeypatch):
    D.stand_in(monkeypatch, ByFile())
    text, bad = D.office("document_grid", leases, files=["leases"], questions=QS, save_as="Leases.xlsx")
    assert not bad, text
    for word in ("Maadi", "Zamalek", "12,000", "31,500", "60 days", "90 days"):
        assert word in text, text
    said = _filled(leases / "Leases.xlsx")
    assert "Maadi" in said and "Zamalek" in said and "a notice period of 90 days" in said


def test_a_failed_cell_leaves_the_others_and_is_the_only_one_asked_again(leases, monkeypatch):
    def boom(said):
        if "Zamalek" in said and "Notice period" in said:
            raise ConnectionError("the line was cut")
    D.stand_in(monkeypatch, ByFile(boom))
    text, bad = D.office("document_grid", leases, files=["leases"], questions=QS)
    assert not bad and "Not answered" in text and all(w in text for w in ("12,000", "31,500", "60 days")), text
    again = D.stand_in(monkeypatch, ByFile())
    text, bad = D.office("document_grid", leases, files=["leases"], questions=QS)
    assert not bad and "90 days" in text and "Not answered" not in text, text
    assert len(again.asked) == 1 and "Zamalek" in again.asked[0], len(again.asked)
    third = D.stand_in(monkeypatch, ByFile())
    D.office("document_grid", leases, files=["leases"], questions=QS)
    assert third.asked == []


def test_a_file_that_changed_is_read_again(leases, monkeypatch):
    D.stand_in(monkeypatch, ByFile())
    D.office("document_grid", leases, files=["leases"], questions=["Monthly rent"])
    D.word(leases / "leases" / "Maadi.docx", RENT.format(place="Maadi", rent="13,200"))
    new = D.stand_in(monkeypatch, D.Reader({"Monthly rent": ("EGP 13,200", "EGP 13,200", "EGP 13,200")}))
    text, _ = D.office("document_grid", leases, files=["leases"], questions=["Monthly rent"])
    assert "13,200" in text and "12,000" not in text and len(new.asked) == 1, text


def test_two_files_with_the_same_text_have_a_row_each(leases, monkeypatch):
    (leases / "leases" / "Copy of Maadi.docx").write_bytes((leases / "leases" / "Maadi.docx").read_bytes())
    D.stand_in(monkeypatch, ByFile())
    D.office("document_grid", leases, files=["leases"], questions=["Monthly rent"], save_as="Leases.xlsx")
    links = {D.leads_to(c) for ws in load_workbook(leases / "Leases.xlsx").worksheets for row in ws.iter_rows() for c in row}
    assert any("Copy of Maadi.docx" in x for x in links) and any("Copy" not in x and "Maadi.docx" in x for x in links), links


def test_a_file_that_can_not_be_read_is_named(leases, monkeypatch):
    (leases / "leases" / "Giza.pdf").write_bytes(b"%PDF-1.4 this is no document")
    D.stand_in(monkeypatch, ByFile())
    text, bad = D.office("document_grid", leases, files=["leases"], questions=["Monthly rent"])
    assert not bad and "Giza.pdf" in text and "12,000" in text, text


# ------------------------------------------------------------------------------------------------ the fence stays
def test_a_folder_outside_the_project_is_refused(leases, tmp_path, monkeypatch):
    out = tmp_path / "private"
    out.mkdir()
    D.word(out / "salary.docx", "The salary of the director is EGP 900,000 a month and it is not to be told to anyone at all in the company.")
    seen = D.stand_in(monkeypatch, ByFile())
    text, bad = D.office("document_grid", leases, files=[str(out)], questions=["Monthly rent"])
    assert bad and "outside" in text and "900,000" not in text and seen.asked == [], text


@pytest.mark.skipif(os.name == "nt", reason="links need rights on Windows")
def test_a_link_that_leads_out_of_the_project_is_not_followed(leases, tmp_path, monkeypatch):
    out = tmp_path / "private"
    out.mkdir()
    D.word(out / "salary.docx", "The salary of the director is EGP 900,000 a month and it is not to be told to anyone at all in the company.")
    (leases / "leases" / "more.docx").symlink_to(out / "salary.docx")
    (leases / "leases" / "others").symlink_to(out, target_is_directory=True)
    seen = D.stand_in(monkeypatch, ByFile())
    text, bad = D.office("document_grid", leases, files=["leases"], questions=["Monthly rent"])
    assert "12,000" in text and not bad, text
    assert "900,000" not in text and not any("900,000" in a for a in seen.asked)
    assert "more.docx" in text and "outside" in text, text


# --------------------------------------------------------------------------------- an agent that reads for itself
def test_without_a_model_the_agent_gets_the_passages_and_its_answers_are_checked(leases, monkeypatch):
    made = D.no_client(monkeypatch)
    text, bad = D.office("document_grid", leases, model=None, files=["leases"], questions=QS)
    assert not bad and made == [], text
    assert "EGP 12,000" in text and "notice period of 90 days" in text, "the passages are not in the answer"
    right = {"file": "leases/Maadi.docx", "question": "Monthly rent", "answer": "EGP 12,000", "quote": "EGP 12,000", "page": None}
    wrong = {"file": "leases/Zamalek.docx", "question": "Monthly rent", "answer": "EGP 35,000", "quote": "is EGP 35,000", "page": None}
    text, bad = D.office("document_grid", leases, model=None, files=["leases"], questions=QS, answers=[right, wrong], save_as="Leases.xlsx")
    assert not bad and made == [], text
    grid = D.words_of(load_workbook(leases / "Leases.xlsx").worksheets[0])
    assert "12000" in grid.replace(",", "") and "35000" not in grid.replace(",", ""), grid      # one unit in the column: a figure, 12000
    assert "Zamalek" in text and "35,000" in text, text                      # the refused answer is told, not dropped


# --------------------------------------------------------------------------------------------- where it is offered
def _pdfs(folder, n):
    for k in range(n):
        D.pdf(folder / f"Lease {k + 1}.pdf", [RENT.format(place=f"shop {k}", rent="1,000")])


@pytest.mark.parametrize("ask", ["Read the leases in this folder and make an Excel table of rent, end date and notice period", "اقرأ العقود في هذا المجلد واعمل جدول اكسل بالإيجار وتاريخ الانتهاء"])
def test_a_chat_with_three_documents_in_its_folder_lists_it(ask, tmp_path):
    _pdfs(tmp_path, 3)
    assert O + "document_grid" in [n.replace("-", "_") for n in say(chat(tmp_path), ask)[0]]


@pytest.mark.parametrize("ask", ["Find me a tool that reads many documents and answers questions about each", "a table of answers from a folder of contracts"])
def test_looking_it_up_finds_it(ask, tmp_path):
    a = chat(tmp_path)
    say(a, "Hello there, what can you do for me today with my papers?", (FIND, {"query": ask}))
    assert any(n.replace("-", "_") == O + "document_grid" for n in a._tools_found), a._tools_found


@pytest.mark.parametrize("ask,tool", [("where does this figure come from", "excel_trace"), ("من أين جاء هذا الرقم", "excel_trace"), ("a low and a high case for the result", "excel_cases"),
                                      ("الحالة المنخفضة والمرتفعة للنتيجة", "excel_cases"), ("fill in the bank's template", "excel_template"), ("تعبئة القالب", "excel_template")])
def test_looking_up_what_a_workbook_needs_finds_its_tool(ask, tool, tmp_path):
    a = chat(tmp_path)
    say(a, "Hello there, what can you do for me today with my papers?", (FIND, {"query": ask}))
    assert O + tool in [n.replace("-", "_") for n in a._tools_found], a._tools_found


def test_a_chat_about_one_letter_has_no_grid(tmp_path):
    _pdfs(tmp_path, 1)
    names = [n.replace("-", "_") for n in say(chat(tmp_path), "Write a letter to my landlord about the broken lift")[0]]
    assert O + "make_document" in names and O + "document_grid" not in names


def test_a_plain_question_beside_many_files_has_no_grid(tmp_path):
    _pdfs(tmp_path, 3)
    assert O + "document_grid" not in [n.replace("-", "_") for n in say(chat(tmp_path), "What is 12 times 9?")[0]]


def test_a_chat_that_builds_a_workbook_lists_the_two_that_finish_it(tmp_path):
    names = [n.replace("-", "_") for n in say(chat(tmp_path), "Build an Excel model of a hotel project with a loan")[0]]
    assert {O + "excel_audit", O + "excel_cases"} <= set(names) and O + "fetch_financials" not in names, names


@pytest.mark.parametrize("ask", ["Compare these companies in Excel from their annual reports", "Fill our template plan.xlsx with the figures of this report"])
def test_a_report_beside_a_workbook_brings_the_reader_of_statements(ask, tmp_path):
    _pdfs(tmp_path, 1 if "this report" in ask else 6)
    names = {n.replace("-", "_") for n in say(chat(tmp_path), ask)[0]}
    assert O + "fetch_financials" in names and (O + "document_grid" in names) == ("their" in ask), names


def test_the_excel_panel_offers_it_and_keeps_out_the_tools_that_write_files():
    from meshpool_harness.agent import office_live as L
    for name in ("document_grid", "document_tables", "read_document", "read_financials"):
        assert not L.file_tool(O + name) and not L.file_tool(O.replace("_", "-") + name), name
    for name in ("make_document", "make_deck", "edit_office_file", "convert_document", "recalc_and_read"):
        assert L.file_tool(O + name), name


def test_an_outside_agent_has_the_grid_when_it_makes_a_file_and_the_steps_of_the_guide_when_it_edits_one(monkeypatch):
    """An agent asked to change a file maps, traces and audits it (skill excel-model-edit). A table from many documents is a new file: the full set."""
    from meshpool_harness.agent import office_mcp_server as S
    assert {"document_grid", "document_tables", "excel_map", "excel_trace", "excel_audit"} <= set(S.tools())
    monkeypatch.setenv("MH_OFFICE_TOOLS", "edit")
    have = set(S.tools())
    assert {"excel_map", "excel_trace", "excel_audit"} <= have, have
    assert "make_deck" not in have and "edit_office_file" in have


def test_the_guide_says_how_to_use_it():
    guide = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "document-grid" / "SKILL.md"
    assert guide.is_file() and "document_grid" in guide.read_text(encoding="utf-8")


def test_reading_one_document_is_as_it_was(leases):
    text, bad = D.office("read_document", leases, path="leases/Maadi.docx")
    assert not bad and "EGP 12,000" in text


def test_a_question_in_another_language_still_gets_the_text_of_a_long_file(tmp_path):
    """No word is shared, so no passage was near: the agent was told to answer from a text that was not there."""
    D.word(tmp_path / "عقد.docx", *(f"البند {n}. يلتزم الطرفان بالمحافظة على المكان وإبلاغ الطرف الآخر بأي تلف يحدث فيه خلال مدة التعاقد رقم {n}، ولا يغير هذا البند شيئا آخر. " * 3 for n in range(400)))
    text, bad = D.office("document_grid", tmp_path, model=None, files=["عقد.docx"], questions=["How long is the notice?"])
    assert not bad and "البند 0." in text and "read_document" in text and len(text) > 5000, text[:600]


def test_a_table_made_here_before_is_named_when_a_folder_is_read(leases, monkeypatch):
    D.stand_in(monkeypatch, ByFile())
    D.office("document_grid", leases, files=["leases"], questions=["Monthly rent"], save_as="leases/Mine.xlsx")
    text, _ = D.office("document_grid", leases, files=["leases"], questions=["Monthly rent"])
    assert "2 documents" in text and "leases/Mine.xlsx: a table made here before, not read as a source" in text, text
    text, _ = D.office("document_grid", leases, files=["leases", "leases/Mine.xlsx"], questions=["Monthly rent"])
    assert "3 documents" in text and "made here before" not in text, text              # named by the person: it is read
