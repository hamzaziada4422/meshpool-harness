"""What a follow-up edit must leave alone: another document of the same series, a file the person said not to touch, a
word that only looks like the one that was meant, a picture outside the folder, a complete text that has "..." in it.
And the total that a new row belongs to, when the sheet has more than one."""
from __future__ import annotations

import types

import openpyxl
import pytest
from docx import Document
from PIL import Image

from meshpool_harness import outname, xl_values
from meshpool_harness.agent import core, delegate, mine
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.core.leftout import said_in
from meshpool_harness.core.tools import Workspace
from tests.edits_files import texts, visible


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


def write(asked, name, title, body, make=O.make_document):
    ask(asked)
    msg, err = make(f"# {title}\n\nThe sales team in Cairo grew revenue. {body}\n", name)
    assert not err, msg
    return msg


def letter(proj, *lines, name="Letter.docx"):
    d = Document()
    for x in lines:
        d.add_paragraph(x)
    d.save(proj / name)
    return name


# ---- another document of the series -------------------------------------------------------------------------------
@pytest.mark.parametrize("make, ext", [(O.make_document, ".docx"), (O.make_pdf, ".pdf")], ids=["word", "pdf"])
@pytest.mark.parametrize("first, then", [
    (("Write chapter 1 and chapter 2", "Chapter 1", "Chapter 1"), ("Write chapter 1 and chapter 2", "Chapter 2", "Chapter 2")),
    (("Write the Q1 sales report", "Sales report Q1", "Sales report Q1"), ("Now do the same for Q2", "Sales report Q2", "Sales report Q2")),
    (("Write the 2024 annual report", "Annual report 2024", "Annual report 2024"), ("And the 2025 one", "Annual report 2025", "Annual report 2025")),
    (("Write the 2024 annual report", "Annual report", "Annual report 2024"), ("And the 2025 one", "Annual report v2", "Annual report 2025")),
    (("Write the January report", "Monthly report", "January report"), ("February too", "Monthly report", "February report")),
    (("Write an offer letter for Sara", "Offer letter", "Offer letter"), ("And for Omar", "Offer letter", "Offer letter")),
    (("Write a short and a long bio", "Bio short", "Bio"), ("Write a short and a long bio", "Bio long", "Bio")),
    (("Write the bio in two versions", "Bio shorter", "Bio"), ("Write the bio in two versions", "Bio longer", "Bio")),
    (("اكتب تقرير يناير", "تقرير 1", "تقرير"), ("والآن تقرير فبراير", "تقرير 2", "تقرير")),
], ids=["chapters", "quarters", "years", "year-in-title", "months", "person", "short-long", "same-ask", "arabic"])
def test_the_next_one_of_a_series_is_its_own_file(proj, make, ext, first, then):
    """The name without its number was the same, so the second text went over the first."""
    write(first[0], first[1] + ext, first[2], "one", make)
    was = {f: (proj / f).read_bytes() for f in visible(proj)}
    write(then[0], then[1] + ext, then[2], "two", make)
    assert len(visible(proj)) == 2 and all((proj / f).read_bytes() == b for f, b in was.items()), visible(proj)


def test_what_is_another_name_for_the_same_document():
    for a, b in (("Memo", "Memo v2"), ("Memo", "Memo final v3"), ("Memo", "Memo (edited)"), ("Memo v2", "Memo v3"), ("Memo", "Memo_fixed")):
        assert mine.same_document(a + ".docx", b + ".docx"), (a, b)
    for a, b in (("Budget 2025", "Budget 2026"), ("Invoice 14", "Invoice 15"), ("Rota week 3", "Rota week 4"), ("Renew", "Re"),
                 ("Offer (Sara)", "Offer (Omar)"), ("Report", "Report 2"), ("Bio short", "Bio long"), ("تقرير 1", "تقرير 2")):
        assert not mine.same_document(a + ".docx", b + ".docx"), (a, b)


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


@pytest.mark.parametrize("asked", [
    "Change the sign-off to Omar", "please make it shorter", "The total is wrong", "Use our logo", "Make the second paragraph shorter",
    "Can you put back the old intro", "Now fix the typo in the title", "غير التوقيع إلى عمر", "من فضلك اختصر المقدمة"])
def test_a_plain_change_goes_into_the_file(proj, asked):
    """Into one that this chat made: one the person brought is not changed when the model asks for a copy."""
    letter(proj, "Alpha", name="Report.docx")
    p = proj / "Report.docx"
    assert not mine.goes_in_place(p, None, asked, "chat1")
    mine.note(p, "chat1")
    assert mine.goes_in_place(p, None, asked, "chat1") and mine.goes_in_place(p, "Report v2.docx", asked, "chat1")
    assert not mine.goes_in_place(p, None, asked, "chat2")


def test_a_letter_made_from_the_one_just_written_does_not_replace_it(proj):
    write("Write the offer letters for Sara and Omar", "Offer Sara.docx", "Offer", "Dear Sara")
    was = (proj / "Offer Sara.docx").read_bytes()
    O.edit_office_file("Offer Sara.docx", [{"op": "replace_text", "find": "Sara", "replace": "Omar"}], output="Offer Omar.docx")
    assert visible(proj) == ["Offer Omar.docx", "Offer Sara.docx"] and (proj / "Offer Sara.docx").read_bytes() == was


def test_a_pdf_that_cannot_be_made_leaves_the_earlier_one(proj, monkeypatch):
    from reportlab.platypus import SimpleDocTemplate
    write("Write a memo about tea", "Tea.pdf", "Tea", "one", O.make_pdf)
    was = (proj / "Tea.pdf").read_bytes()

    def fails(self, parts, **k):
        open(self.filename, "wb").write(b"half")
        raise ValueError("too large")
    monkeypatch.setattr(SimpleDocTemplate, "build", fails)
    ask("Make it shorter")
    _msg, err = O.make_pdf("# Tea\n\nThe sales team.", "Tea.pdf")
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
    assert err and "text not found" in msg and texts(proj / "Letter.docx") == ["Dear team,", line]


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


def test_the_small_letter_of_a_sentence_start_and_of_a_phrase_is_still_found(proj):
    letter(proj, "Dear all,", "Introduction", "We like it. Proposal two is ready.", "The Fee is due.")
    msg, err = O.edit_office_file("Letter.docx", [
        {"op": "replace_text", "find": "introduction", "replace": "Opening"},
        {"op": "replace_text", "find": "the fee is due", "replace": "the fee is paid"}])
    assert not err and "Not done" not in msg, msg
    assert texts(proj / "Letter.docx") == ["Dear all,", "Opening", "We like it. Proposal two is ready.", "The Fee is paid."]


# ---- a picture outside the folder ----------------------------------------------------------------------------------
@pytest.mark.parametrize("field", ["image", "path", "file", "picture_path", "image_path"])
def test_a_picture_outside_the_folder_is_asked_for_and_not_read(proj, tmp_path, monkeypatch, field):
    (tmp_path / "priv").mkdir()
    pic = tmp_path / "priv" / "id.png"
    Image.new("RGB", (40, 40), "red").save(pic)
    letter(proj, "Hi")
    call = {"path": "Letter.docx", "operations": [{"op": "insert_picture", field: str(pic)}]}
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    asked = []
    a = core.Agent(str(proj), emit=lambda e: None, mode="edits", profile="work")
    a.approve = lambda *x, **k: (asked.append(x[1]), ("no", ""))[1]
    assert a._permit("mcp__meshpool_office__edit_office_file", call)[0] is False and "outside the project" in asked[0]
    assert delegate._mcp_paths_outside(proj, call)
    msg, err = O.edit_office_file(**call)
    assert err and "outside the project folder" in msg and not Document(proj / "Letter.docx").inline_shapes
    Image.new("RGB", (40, 40), "red").save(proj / "logo.png")
    call["operations"][0][field] = "logo.png"
    assert a._permit("mcp__meshpool_office__edit_office_file", call)[0] is True and not delegate._mcp_paths_outside(proj, call)
    msg, err = O.edit_office_file(**call)
    assert not err and len(Document(proj / "Letter.docx").inline_shapes) == 1, msg


def test_the_question_names_the_file_that_is_changed(proj, tmp_path, monkeypatch):
    """A copy nobody asked for goes into the file itself, so the card must not say the file stays as it is."""
    letter(proj, "Regards, Sara")
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    a = core.Agent(str(proj), emit=lambda e: None, mode="ask", profile="work")
    a.mcp = types.SimpleNamespace(chat="chat1")
    a._user_said = ["Change the sign-off to Omar"]
    args = {"path": "Letter.docx", "in_place": False, "operations": []}
    assert a._as_it_runs("edit_office_file", args) == args            # the person's own file: a copy is a copy
    mine.note(proj / "Letter.docx", "chat1")
    assert core.office_in_place(a._as_it_runs("edit_office_file", args), proj)
    a._user_said = ["Show me how it reads with Omar, leave mine alone"]
    assert a._as_it_runs("edit_office_file", args) == args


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


# ---- a complete text that has "..." in it --------------------------------------------------------------------------
README = "# Tool\n\nOld intro.\n\n## Use\n\nRun it.\n\n## License\n\nMIT\n"


@pytest.mark.parametrize("name, was, new", [
    ("README.md", README, "# Tool\n\nNew intro.\n\n## Use\n\n```python\nx = load()\n# ...\nsave(x)\n```\n\n## License\n\nMIT\n"),
    ("GUIDE.md", README, "# Tool\n\nAdd this:\n\n```js\n// existing code\nfoo();\n```\n\n## License\n\nMIT\n"),
    ("GUIDE.md", README, "# Tool\n\n```js\n// ... rest of the file unchanged ...\n```\n\n## License\n\nMIT\n"),
    ("a.md", "He said:\n\na\n\nb\n", "He said:\n\n> first part\n\n[...]\n\n> last part\n\nEnd of quote.\n"),
    ("README.md", "# Tool\n\nx = load()\nsecret old text\nsave(x)\n", "# Tool new\n\nx = load()\n# ...\nsave(x)\nmore\n"),
    ("rules.md", README, "# Rules\n\nPlay with two dice.\n\n(The rest is the same as before.)\n\nWin at ten.\n"),
    ("a.py", "a = 1\nb = 2\nc = 3\n", "a = 1\n# everything else stays the same\nc = 3\n"),
], ids=["dots", "existing-code", "marker-in-sample", "quotation", "dots-between-old-lines", "remark", "code-remark"])
def test_a_complete_text_is_written_as_given(tmp_path, name, was, new):
    (tmp_path / name).write_text(was)
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    ws.read_file(name)
    ws.write_file(name, new)
    assert (tmp_path / name).read_text() == new


PY = "import os\n\ndef a():\n    x = 1\n    return x\n\ndef b():\n    y = 2\n    return y\n\ndef c():\n    return 3\n"


@pytest.mark.parametrize("new, want", [
    ("def b():\n    y = 20\n    return y\n\n# ... rest of the code stays the same ...\n", PY.replace("y = 2\n", "y = 20\n")),
    ("# ... existing code ...\n\ndef b():\n    y = 20\n    return y\n\n# ... existing code ...\n", PY.replace("y = 2\n", "y = 20\n")),
    ("import os\n\ndef a():\n    x = 1\n    return 10\n\n# ... rest of the code unchanged\n", PY.replace("return x", "return 10")),
    ("import os\n\ndef a():\n    x = 1\n    return x\n\ndef new():\n    return 9\n\n# ... existing code ...\n",
     PY.replace("def b", "def new():\n    return 9\n\ndef b")),
    ("# ... existing code ...\n\ndef d():\n    return 4\n", PY + "\ndef d():\n    return 4\n"),
    ("import os\n\ndef a():\n    x = 1\n    return x\n# ...\ndef c():\n    return 33\n", PY.replace("return 3\n", "return 33\n")),
], ids=["top-left-out-too", "both-sides", "changed-line", "new-function", "at-the-end", "dots"])
def test_a_part_left_out_of_code_is_put_back_where_it_was(tmp_path, new, want):
    (tmp_path / "a.py").write_text(PY)
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    ws.read_file("a.py")
    said = ws.write_file("a.py", new)
    assert (tmp_path / "a.py").read_text() == want and "kept as it was" in said, said


def test_a_part_with_no_clear_place_is_written_and_told(tmp_path):
    """Never refused: the model hears which lines are gone and can put them back."""
    (tmp_path / "a.py").write_text(PY)
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    ws.read_file("a.py")
    new = "import os\nimport sys\n\n# ...\n"
    said = ws.write_file("a.py", new)
    assert (tmp_path / "a.py").read_text() == new and "no longer in the file" in said and "def b():" in said


def test_a_memo_with_a_code_sample_is_no_memo_with_a_hole():
    assert said_in("# Memo\n\n```\n// ... existing code ...\n```\n\n[...]\n") == ""
    assert said_in("# Memo\n\n[rest of the memo unchanged]\n") == "[rest of the memo unchanged]"
