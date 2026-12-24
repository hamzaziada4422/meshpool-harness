"""Content that got lost or changed on its way into a Word or PDF file (item WORD, second review): a picture beside a
removed hint, hand-numbered clauses run together, a Windows path without its backslashes, a sum without its signs; and
tracked table and section steps that were done untracked. No model calls."""
from __future__ import annotations

import base64

import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import parse_xml
from docx.oxml.ns import qn

from meshpool_harness import mdblocks as M
from meshpool_harness.agent import office_mcp_server as O

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


@pytest.fixture(autouse=True)
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    (tmp_path / "p.png").write_bytes(PNG)
    return tmp_path


def save(proj, build):
    d = Document()
    build(d)
    d.save(str(proj / "a.docx"))


def edit(*ops):
    msg, err = O.edit_office_file("a.docx", list(ops), in_place=True)
    assert not err and "Not done" not in msg, msg
    return msg


def shown(proj, deleted=False):
    """Each paragraph's text; with deleted=True what was struck out instead. A picture is "<pic>"."""
    want = (qn("w:delText"),) if deleted else (qn("w:t"), qn("w:drawing"), qn("w:footnoteReference"), qn("w:br"))
    marks = {qn("w:drawing"): "<pic>", qn("w:footnoteReference"): "<note>", qn("w:br"): "<break>"}
    return ["".join(marks.get(e.tag, e.text or "") for e in p.iter(*want)
                    if e.tag == qn("w:delText") or not any(a.tag == qn("w:del") for a in e.iterancestors()))
            for p in Document(str(proj / "a.docx")).element.body.iter(qn("w:p"))]


def written(proj, md, kind):
    msg, err = (O.make_document if kind == "docx" else O.make_pdf)(md, f"m.{kind}")
    assert not err, msg
    if kind == "docx":
        return [t for p in Document(str(proj / "m.docx")).paragraphs for t in p.text.split("\n") if t]
    from pypdf import PdfReader
    return [" ".join(x.split()) for pg in PdfReader(str(proj / "m.pdf")).pages for x in pg.extract_text().splitlines() if x.strip()]


def outline(md):
    """[(sign, text, inner)] of the blocks: how clauses are nested and counted."""
    def one(bs):
        out = []
        for b in bs:
            if b.kind == "list":
                out += [(M.sign(i.number, b.mark), i.blocks[0].lines[0], one(i.blocks[1:])) for i in b.items]
            else:
                out += b.lines or [b.text]
        return out
    return one(M.read(md)[0])


# ---------- what stands beside a removed text ---------------------------------------------------------------------

def beside_picture(d):
    d.add_paragraph("[Insert logo here]").add_run().add_picture("p.png")


def same_run(d):
    p = d.add_paragraph()
    r = p.add_run("[Insert logo here]")
    r.add_picture("p.png")


def beside_break(d):
    d.add_paragraph("[Insert logo here]").add_run().add_break(WD_BREAK.PAGE)


def break_in_the_run(d):
    d.add_paragraph().add_run("[Insert logo here]").add_break(WD_BREAK.PAGE)


def beside_note(d):
    d.add_paragraph("[Insert logo here]")._p.append(parse_xml(f'<w:r {NS}><w:footnoteReference w:id="2"/></w:r>'))


@pytest.mark.parametrize("tracked", [False, True])
@pytest.mark.parametrize("build, left, named", [(beside_picture, "<pic>", "picture"), (same_run, "<pic>", "picture"), (beside_break, "<break>", "page break"),
                                                (break_in_the_run, "<break>", "page break"), (beside_note, "<note>", "note mark")])
def test_only_the_words_go_when_only_the_words_are_asked_about(proj, monkeypatch, build, left, named, tracked):
    monkeypatch.chdir(proj)
    save(proj, lambda d: (build(d), d.add_paragraph("Dear Ann")))
    msg = edit({"op": "replace_text", "find": "[Insert logo here]", "replace": "", "tracked": tracked})
    assert shown(proj) == [left, "Dear Ann"]
    if tracked:                                            # its own mark stays, or accepting joins the picture to the next paragraph
        assert not Document(str(proj / "a.docx")).element.body.findall(f".//{qn('w:pPr')}/{qn('w:rPr')}/{qn('w:del')}")
    else:
        assert named in msg


def test_a_paragraph_with_nothing_else_in_it_still_goes(proj):
    save(proj, lambda d: (d.add_paragraph("Old note"), d.add_paragraph("Dear Ann")))
    edit({"op": "replace_text", "find": "Old note", "replace": ""})
    assert shown(proj) == ["Dear Ann"]


def test_a_removed_paragraph_says_what_went_with_it(proj, monkeypatch):
    monkeypatch.chdir(proj)
    save(proj, lambda d: (beside_picture(d), d.add_paragraph("Dear Ann")))
    assert "1 picture" in edit({"op": "delete_paragraph", "find": "[Insert logo here]"})
    assert shown(proj) == ["Dear Ann"]


# ---------- clauses numbered by hand ------------------------------------------------------------------------------

LONG = "The Landlord means Acme Holdings Limited of 12 Quay Street, Bristol, and its successors in title and assigns."


@pytest.mark.parametrize("kind", ["docx", "pdf"])
@pytest.mark.parametrize("md, want", [
    ("1. Definitions\n1.1 The Landlord means Acme.\n1.2 The Tenant means Bob.\n\n2. Rent\n2.1 Rent is 5.",
     ["Definitions", "1.1 The Landlord means Acme.", "1.2 The Tenant means Bob.", "Rent", "2.1 Rent is 5."]),
    ("1. Definitions\n   1.1 The Landlord means Acme.\n   1.2 The Tenant means Bob.\n2. Rent\n   2.1 Rent is 5.",
     ["Definitions", "1.1 The Landlord means Acme.", "1.2 The Tenant means Bob.", "Rent", "2.1 Rent is 5."]),
    (f"## 1. Definitions\n1.1 {LONG}\n1.2 {LONG}\n1.3 Term.", ["1. Definitions", "1.1 The Landlord", "1.2 The Landlord", "1.3 Term."]),
    ("1. Budget\nThe budget was approved.\nAction: Bob to send.\n2. Hall\nThe hall is booked.",
     ["Budget", "The budget was approved.", "Action: Bob to send.", "Hall", "The hall is booked."])])
def test_each_clause_is_on_its_own_line(proj, kind, md, want):
    got = written(proj, md, kind)
    at = [next((i for i, x in enumerate(got) if x.removeprefix("1. ").removeprefix("2. ").startswith(w.removeprefix("1. "))), None) for w in want]
    assert None not in at and at == sorted(set(at)), got


def test_arabic_clauses_are_on_their_own_lines(proj):
    got = written(proj, "١. التعريفات\n١.١ المؤجر هو أحمد.\n١.٢ المستأجر هو علي.\n٢. الإيجار\n٢.١ الإيجار خمسة.", "docx")
    assert got == ["التعريفات", "١.١ المؤجر هو أحمد.", "١.٢ المستأجر هو علي.", "الإيجار", "٢.١ الإيجار خمسة."]


@pytest.mark.parametrize("a, b", [("1- ", "2- "), ("(أ) ", "(ب) "), ("– ", "– ")])
def test_points_begun_another_way_are_not_run_together(a, b):
    assert outline(f"## Terms\n{a}{LONG}\n{b}{LONG}")[1:] == [f"{a}{LONG}", f"{b}{LONG}"]


def test_a_wrapped_figure_is_no_clause():
    text = ("The income of the company over the whole of the last year rose to about\n3.5 million dollars, which is more than what the board had asked for at\n"
            "its meeting in the spring, when the plan for the year was made and the\nfigures were not yet known.")
    assert outline(text) == [text.replace("\n", " ")]


@pytest.mark.parametrize("gap", ["\n", "\n\n"])
def test_roman_clauses_at_the_margin_belong_to_the_letter_above(gap):
    got = outline(gap.join(["(a) monthly", "(b) yearly:", "(i) one", "(ii) two", "(c) never"]))
    assert got == [("(a)", "monthly", []), ("(b)", "yearly:", [("(i)", "one", []), ("(ii)", "two", [])]), ("(c)", "never", [])]


@pytest.mark.parametrize("md, want", [
    ("(a) x\n(i) one\n(ii) two\n(b) y", [("(a)", "x", [("(i)", "one", []), ("(ii)", "two", [])]), ("(b)", "y", [])]),
    ("(a) x\n(b) y\n(i) one\n(c) z", [("(a)", "x", []), ("(b)", "y", ["(i) one"]), ("(c)", "z", [])]),
    ("(g) x\n(h) y\n(i) z\n(j) w", [("(g)", "x", []), ("(h)", "y", []), ("(i)", "z", []), ("(j)", "w", [])]),
    ("(A) x\n(B) y\n(I) one\n(II) two\n(C) z", [("(A)", "x", []), ("(B)", "y", [("(I)", "one", []), ("(II)", "two", [])]), ("(C)", "z", [])]),
    ("2019. Promoted\n2015. Joined", [("2019.", "Promoted", []), ("2015.", "Joined", [])])])
def test_clauses_keep_the_sign_they_were_typed_with(md, want):
    assert outline(md) == want


# ---------- paths and sums ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["docx", "pdf"])
def test_paths_and_sums_are_printed_as_typed(proj, kind):
    lines = [r"Open C:\Users\hamza\.meshpool\logs and C:\Reports\_archive\2024.", r"Delete D:\Temp\*.log and E:\Data\(old)\#1.",
             r"See C:\Program Files (x86)\_x, src\app\_old.py and %TEMP%\_x.", "Saved in C:\\Temp\\",
             "The fee is (100 + 20)*1.14*(12 - 1) dollars.", "PV = (CF)*(1+g)*(1-t).", "FV = PV*(1+r)**2 and 2**(n+1)*3**(n-1)."]
    assert written(proj, "\n\n".join(lines), kind) == lines


@pytest.mark.parametrize("md, want", [(r"**C:\Data\_old** now", [(r"C:\Data\_old", True), (" now", False)]), (r"C:\\Users\\a", [(r"C:\Users\a", False)]),
                                      (r"C:\a and snake\_case, 5\*3", [(r"C:\a and snake_case, 5*3", False)])])
def test_marks_around_a_path_and_real_escapes_still_work(md, want):
    assert [(s.text, s.bold) for s in M.spans(md)] == want


@pytest.mark.parametrize("md, slanted", [("*f*(x) = 2", "f"), ("(note)*important* text", "important"), ("(see *this*)*2*3", "this"), ("a *b (c)* d", "b (c)")])
def test_words_beside_brackets_are_still_slanted(md, slanted):
    assert [s.text for s in M.spans(md) if s.italic] == [slanted]


def test_a_path_put_in_by_a_step_keeps_its_backslash(proj):
    save(proj, lambda d: d.add_paragraph("Path here"))
    edit({"op": "insert_after", "find": "Path", "text": r"See C:\Users\a\.cfg"})
    assert shown(proj)[1] == r"See C:\Users\a\.cfg"


# ---------- tracked table and section steps -----------------------------------------------------------------------

def row_marks(proj):
    return [[x.tag.split("}")[1] for x in (tr.trPr if tr.trPr is not None else []) if x.tag in (qn("w:ins"), qn("w:del"))]
            for tr in Document(str(proj / "a.docx")).element.body.iter(qn("w:tr"))]


def goods(d):
    t = d.add_table(3, 2)
    for i, (a, b) in enumerate([("Item", "Amount"), ("Pen", "5"), ("Ink", "7")]):
        t.cell(i, 0).text, t.cell(i, 1).text = a, b


def test_a_tracked_section_strikes_its_table_too(proj, monkeypatch):
    monkeypatch.chdir(proj)
    save(proj, lambda d: (d.add_heading("One", 1), goods(d), beside_picture(d), d.add_heading("Two", 1)))
    msg = edit({"op": "delete_section", "find": "One", "tracked": True})
    assert row_marks(proj) == [["del"]] * 3 and "1 table" in msg and "1 picture" in msg and "tracked change" in msg
    assert "".join(shown(proj)) == "Two" and "Pen" in shown(proj, deleted=True)


def test_tracked_rows_are_revisions(proj):
    save(proj, goods)
    edit({"op": "delete_rows", "row": 2, "tracked": True}, {"op": "add_row", "values": ["Cup", "1"], "tracked": True},
         {"op": "add_row", "values": ["Mug", "2"], "tracked": True})
    assert row_marks(proj) == [[], ["del"], [], ["ins"], ["ins"]]
    assert shown(proj) == ["Item", "Amount", "", "", "Ink", "7", "Cup", "1", "Mug", "2"]
    assert shown(proj, deleted=True)[2:4] == ["Pen", "5"]
    x = Document(str(proj / "a.docx")).element
    assert not x.findall(f".//{qn('w:ins')}/{qn('w:ins')}")


def test_all_rows_tracked_leaves_the_table_to_review(proj):
    save(proj, goods)
    edit({"op": "delete_rows", "row": 1, "count": 3, "tracked": True})
    assert row_marks(proj) == [["del"]] * 3


def test_a_tracked_cell_strikes_every_paragraph(proj):
    def cell(d):
        c = d.add_table(1, 2).cell(0, 0)
        c.text = "A"
        c.paragraphs[0].runs[0].bold = True
        c.add_paragraph("B")
        c.add_paragraph("C")
    save(proj, cell)
    edit({"op": "set_table_cell", "row": 1, "column": 1, "text": "NEW", "tracked": True})
    assert "".join(shown(proj)) == "NEW" and shown(proj, deleted=True)[:3] == ["A", "B", "C"]
    ps = Document(str(proj / "a.docx")).tables[0].cell(0, 0).paragraphs
    gone = [p._p.find(f"{qn('w:pPr')}/{qn('w:rPr')}/{qn('w:del')}") is not None for p in ps]
    assert gone == [True, True, False]                     # accepting leaves the one paragraph a cell must have


def test_a_step_that_cannot_be_tracked_says_so(proj):
    save(proj, lambda d: d.add_paragraph("Pay the fee"))
    assert "directly" in edit({"op": "format_text", "find": "fee", "bold": True, "tracked": True})


# ---------- two blanks on one line --------------------------------------------------------------------------------

@pytest.mark.parametrize("line, want", [("Name: ________ Date: ________", "Name: Ann Date: 3 May"), ("Name ________ Date ________", "Name Ann Date 3 May"),
                                        ("Name: ........ Date: ........", "Name: Ann Date: 3 May"), ("Name:\tDate:", "Name:Ann Date: 3 May")])
@pytest.mark.parametrize("order", [("Name", "Date"), ("Date", "Name")])
def test_both_blanks_of_a_line_are_filled(proj, line, want, order):
    save(proj, lambda d: d.add_paragraph(line))
    edit({"op": "fill_form", "fields": {k: {"Name": "Ann", "Date": "3 May"}[k] for k in order}})
    assert " ".join(shown(proj)[0].split()).replace(": ", ":") == want.replace(": ", ":")


def test_the_second_blank_can_be_filled_later(proj):
    save(proj, lambda d: (d.add_paragraph("Name: ________ Date: ________"), d.add_paragraph("Start Date: ________")))
    edit({"op": "fill_form", "fields": {"Name": "Ann"}})
    edit({"op": "fill_form", "fields": {"Date": "3 May"}})
    assert shown(proj) == ["Name: Ann Date: 3 May", "Start Date: ________"]
