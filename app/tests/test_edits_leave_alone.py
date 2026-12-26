"""What a follow-up edit must leave alone: the file of the person when the change goes into a copy, a word that only looks
like the one that was meant, a picture outside the folder, the earlier PDF when the new one cannot be made.
And the total that a new row belongs to, when the sheet has more than one."""
from __future__ import annotations

import openpyxl
import pytest
from docx import Document
from PIL import Image

from meshpool_harness import outname, xl_values
from meshpool_harness.agent import office_mcp_server as O
from tests.edits_files import proposal, texts, visible


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    p = tmp_path / "work"
    p.mkdir()
    for k, v in {"MESHPOOL_PROJECT": p, "MESHPOOL_HOME": tmp_path / "home", "MESHPOOL_API_KEY": "k", "MH_CLARITY": "0"}.items():
        monkeypatch.setenv(k, str(v))
    monkeypatch.setattr(outname, "_recent", lambda: [])
    monkeypatch.setattr(xl_values, "_compute", lambda *a, **k: None)
    monkeypatch.setattr(O, "_WROTE", {})
    yield p
    O._CALL.asked = O._CALL.chat = None


def ask(text):
    O._CALL.asked, O._CALL.chat = text, "chat1"


def letter(proj, *lines, name="Letter.docx"):
    d = Document()
    for x in lines:
        d.add_paragraph(x)
    d.save(proj / name)
    return name


@pytest.mark.parametrize("asked, src, out", [
    ("Roll my 2025 budget forward to 2026", "Budget 2025.docx", "Budget 2026.docx"),
    ("Use invoice 14 to make the next invoice, number 15, for 500", "Invoice 14.docx", "Invoice 15.docx"),
    ("Make next week's rota from this one", "Rota week 3.docx", "Rota week 4.docx"),
    ("Set up next month's timesheet from January's", "Timesheet 01.docx", "Timesheet 02.docx"),
    ("Change the year to 2026", "Plan 2025.docx", "Plan 2026.docx"),
    ("Set up February's timesheet from January's", "Timesheet.docx", None),
    ("Update this for February", "Timesheet.docx", None),
    ("do not change my file, show the edit elsewhere", "Report.docx", None),
    ("What would it look like if we said Z instead? leave mine alone", "Report.docx", None),
    ("Change the word, but don\u2019t touch my original", "Report.docx", None),
    ("غير الكلمة ولا تلمس الملف الأصلي", "Report.docx", None),
    ("Give it to me as a draft beside the real one", "Report.docx", "Report draft.docx"),
    ("Change Alpha to Z and call it v2", "Report.docx", "Report v2.docx"),
    ("Remplace Alpha par Z dans une copie", "Report.docx", None),
])
def test_the_file_stays_when_the_edit_goes_into_another(proj, asked, src, out):
    """in_place=false or an output from the model was overruled unless the message had one of a few phrases."""
    letter(proj, "Alpha", name=src)
    was = (proj / src).read_bytes()
    ask(asked)
    msg, err = O.edit_office_file(src, [{"op": "replace_text", "find": "Alpha", "replace": "Z"}],
                                  **({"output": out} if out else {"in_place": False}))
    assert not err and (proj / src).read_bytes() == was, msg
    other = [f for f in visible(proj) if f != src]
    assert len(other) == 1 and texts(proj / other[0]) == ["Z"] and out in (None, other[0]), visible(proj)


TO_OMAR = [{"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"}]

KEEP = ["غيّر السعر مع الاحتفاظ بالملف القديم", "Change the price to 500, mine is signed", "Change le prix, garde le mien"]


@pytest.mark.parametrize("how", [{"in_place": False}, {"output": "Proposal v2.docx"}], ids=["copy", "v2"])
@pytest.mark.parametrize("asked", KEEP)
def test_the_file_a_person_brought_stays_when_the_model_makes_a_copy(proj, asked, how):
    """"Change ..., mine is signed": the message begins as a change, so the signed file was the one that changed."""
    proposal(proj)
    was = (proj / "Proposal.docx").read_bytes()
    ask(asked)
    msg, err = O.edit_office_file("Proposal.docx", TO_OMAR, **how)
    other = [f for f in visible(proj) if f != "Proposal.docx"]
    assert not err and (proj / "Proposal.docx").read_bytes() == was and len(other) == 1, (msg, visible(proj))
    assert texts(proj / other[0])[-1] == "Regards, Omar" and "Proposal.docx itself was not changed" in msg


def test_a_pdf_that_cannot_be_made_leaves_the_earlier_one(proj, monkeypatch):
    from meshpool_harness.agent import doc_pdf
    ask("Write a memo about tea")
    O.make_pdf("# Tea\n\nThe sales team in Cairo grew revenue. one\n", "Tea.pdf")
    was = (proj / "Tea.pdf").read_bytes()

    def fails(self, target, flow):
        raise ValueError("too large")
    monkeypatch.setattr(doc_pdf.Pages, "_write", fails)
    _msg, err = O.make_pdf("# Tea\n\nThe sales team.", "Tea.pdf")                  # the same ask: it would take its place
    assert err and [p.name for p in proj.iterdir()] == ["Tea.pdf"] and (proj / "Tea.pdf").read_bytes() == was


# ---- a word that only looks like it --------------------------------------------------------------------------------
@pytest.mark.parametrize("line, op", [
    ("Please mark the date.", {"op": "replace_text", "find": "Mark", "replace": "Omar"}),
    ("Later, march on.", {"op": "replace_text", "find": "March", "replace": "April"}),
    ("Prices rose in May.", {"op": "delete_paragraph", "find": "Rose"}),
    ("As in may be so.", {"op": "replace_text", "find": "In May", "replace": "In June"}),
])
def test_a_name_is_not_a_common_word(proj, line, op):
    letter(proj, "Dear team,", line)
    msg, err = O.edit_office_file("Letter.docx", [op])
    assert err and ("text not found" in msg or "not there in these letters" in msg) and texts(proj / "Letter.docx") == ["Dear team,", line]


def test_a_name_is_not_a_common_word_in_excel_pdf_and_text(proj):
    from reportlab.pdfgen import canvas
    wb = openpyxl.Workbook()
    wb.active["A1"] = "please mark it"
    wb.save(proj / "a.xlsx")
    c = canvas.Canvas(str(proj / "a.pdf"))
    c.drawString(72, 700, "please mark it")
    c.save()
    for f in ("a.xlsx", "a.pdf"):
        was = (proj / f).read_bytes()
        msg, err = O.edit_office_file(f, [{"op": "replace_text", "find": "Mark", "replace": "Omar"}])
        assert err and (proj / f).read_bytes() == was, msg


def test_a_word_with_another_first_letter_is_named_and_nothing_is_guessed(proj):
    letter(proj, "Introduction", "The Fee is due.")
    msg, err = O.edit_office_file("Letter.docx", [{"op": "replace_text", "find": "the fee is due", "replace": "the fee is paid"}])
    assert err and "'The Fee is due.'" in msg and texts(proj / "Letter.docx") == ["Introduction", "The Fee is due."], msg
    msg, err = O.edit_office_file("Letter.docx", [{"op": "delete_paragraph", "find": "introduction"}])     # the whole of it
    assert not err and texts(proj / "Letter.docx") == ["The Fee is due."], msg


# ---- a picture outside the folder ----------------------------------------------------------------------------------
@pytest.mark.parametrize("field", ["image", "path", "file"])
def test_a_picture_outside_the_folder_is_not_read(proj, tmp_path, field):
    (tmp_path / "priv").mkdir()
    pic = tmp_path / "priv" / "id.png"
    Image.new("RGB", (40, 40), "red").save(pic)
    letter(proj, "Hi")
    was = (proj / "Letter.docx").read_bytes()
    msg, err = O.edit_office_file("Letter.docx", [{"op": "insert_picture", field: str(pic)}])
    assert err and "outside the project folder" in msg and (proj / "Letter.docx").read_bytes() == was, msg
    Image.new("RGB", (40, 40), "red").save(proj / "logo.png")
    msg, err = O.edit_office_file("Letter.docx", [{"op": "insert_picture", field: "logo.png"}])
    assert not err and len(Document(proj / "Letter.docx").inline_shapes) == 1, msg


# ---- the total a new row belongs to --------------------------------------------------------------------------------
def rows(proj, *lines):
    wb = openpyxl.Workbook()
    for x in lines:
        wb.active.append(x)
    wb.save(proj / "a.xlsx")


def column_b(proj):
    return [c.value for c in openpyxl.load_workbook(proj / "a.xlsx").active["B"]]


TWO = (["Income"], ["Item", "Cost"], ["Pen", 5], ["Ink", 6], ["Total", "=SUM(B3:B4)"], [], ["Expenses"], ["Item", "Cost"],
       ["Rent", 5], ["Gas", 5], ["Total", "=SUM(B9:B10)"], ["Net", "=B5-B11"])


@pytest.mark.parametrize("op", [{"op": "insert_rows", "row": 5, "values": [["Salary", 1000]]}, {"op": "add_row", "row": 5, "values": ["Salary", 1000]}],
                         ids=["insert_rows", "add_row"])
def test_a_new_row_is_counted_by_its_own_total(proj, op):
    rows(proj, *TWO)
    msg, err = O.edit_office_file("a.xlsx", [op])
    b = column_b(proj)
    assert not err and b[4] == 1000 and b[5] == "=SUM(B3:B5)" and b[11:13] == ["=SUM(B10:B11)", "=B6-B12"], (msg, b)


def test_two_rows_above_the_first_total_and_one_with_no_row_given(proj):
    rows(proj, *TWO)
    O.edit_office_file("a.xlsx", [{"op": "insert_rows", "row": 5, "values": [["Salary", 1000], ["Tip", 7]]},
                                  {"op": "add_row", "values": ["Water", 3]}])
    b = column_b(proj)
    assert b[2:7] == [5, 6, 1000, 7, "=SUM(B3:B6)"] and b[10:15] == [5, 5, 3, "=SUM(B11:B13)", "=B7-B14"], b


def test_empty_rows_put_in_above_a_total_are_counted_once_filled(proj):
    rows(proj, *TWO)
    O.edit_office_file("a.xlsx", [{"op": "insert_rows", "row": 5}, {"op": "set_range", "start": "A5", "values": [["Salary", 1000]]}])
    assert column_b(proj)[4:6] == [1000, "=SUM(B3:B5)"]


SUBTOTALS = (["Item", "Cost"], ["Pen", 5], ["Subtotal", "=SUM(B2:B2)"], ["Rent", 7], ["Subtotal", "=SUM(B4:B4)"], ["Total", "=B3+B5"])


@pytest.mark.parametrize("row, want", [
    (3, [5, 1, "=SUM(B2:B3)", 7, "=SUM(B5:B5)", "=B4+B6"]), (4, [5, "=SUM(B2:B2)", 1, 7, "=SUM(B4:B5)", "=B3+B6"]),
    (5, [5, "=SUM(B2:B2)", 7, 1, "=SUM(B4:B5)", "=B3+B6"]), (2, [1, 5, "=SUM(B2:B3)", 7, "=SUM(B5:B5)", "=B4+B6"])])
def test_a_row_is_counted_by_the_subtotal_of_its_group(proj, row, want):
    rows(proj, *SUBTOTALS)
    msg, _ = O.edit_office_file("a.xlsx", [{"op": "insert_rows", "row": row, "values": [["New", 1]]}])
    assert column_b(proj)[1:] == want, msg


def test_a_row_between_two_lines_leaves_a_part_total_as_it_is(proj):
    rows(proj, ["Item", "Cost", "Of which"], ["Pen", 5, "=SUM(B2:B3)"], ["Ink", 6], ["Rent", 7], ["Total", "=SUM(B2:B4)"])
    O.edit_office_file("a.xlsx", [{"op": "insert_rows", "row": 4, "values": [["New", 1]]}])
    ws = openpyxl.load_workbook(proj / "a.xlsx").active
    assert ws["C2"].value == "=SUM(B2:B3)" and ws["B6"].value == "=SUM(B2:B5)"
