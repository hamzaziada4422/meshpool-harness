""""Updated to match" is said only of a file that was read again and holds every recorded figure with its new value. These tests change a memo and a deck in
the ways people do, change the workbook, and look for an old figure with a reader of their own. Invented company; no model; no network."""
import copy
import shutil
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_figure_book_wired_0055 import CHAT, desk, model  # noqa: E402,F401

from engines.sheets import book as B  # noqa: E402
from meshpool_harness import xl_values  # noqa: E402
from meshpool_harness.agent import figures as FG  # noqa: E402

MEMO = """# Lend, with a rent reserve

Interest is {{Interest rate}} on a loan of {{Inputs!B3}}. Cash flow covers debt service {{DSCR | Base}} in the base case and {{DSCR | Rents fall 30%}} if rents fall 30%.

Interest costs {{Scenarios!B4}} a year. The sponsor put in $40m of its own in 2019, see page 12.

| Measure | Base | Rents fall 30% |
|---|---|---|
| Debt service, $m | {{Scenarios!B5}} | {{Scenarios!C5}} |
| DSCR | {{Scenarios!B6}} | {{Scenarios!C6}} |
"""
OLD = ("8.0%", "$12.0m", "1.31x", "0.92x", "18.0", "1.31", "0.92")
NEW = ("9.0%", "$13.5m", "1.21x", "0.85x", "19.5")


def set_cell(p, sheet, cell, v):
    wb = openpyxl.load_workbook(p)
    wb[sheet][cell] = v
    wb.save(p)
    xl_values.fill(p)


def memo_words(p):
    d = Document(str(p))
    return [x.text for x in d.paragraphs if x.text.strip()] + [c.text for t in d.tables for r in t.rows for c in r.cells]


def deck_words(p):
    out = []
    for s in Presentation(str(p)).slides:
        out += [x.text_frame.text for x in s.shapes if x.has_text_frame] + [f"{v:g}" for x in s.shapes if x.has_chart for z in x.chart.plots[0].series for v in z.values]
    return out


def old_in(ws, own=()):
    from engines.sheets.units import western
    pieces = [w.strip(".,;") for t in ws if t not in own for w in western(t).split()]
    return [w for w in pieces if w in OLD]


@pytest.fixture()
def made(desk):  # noqa: F811
    root = desk.proj
    model(root / "Model.xlsx")
    xl_values.fill(root / "Model.xlsx")
    desk("make_document", markdown=MEMO, filename="Memo.docx")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Cover is 1.31x in the base case and 0.92x if rents fall 30%"
    s.shapes.add_textbox(Inches(.5), Inches(6.4), Inches(9), Inches(.6)).text_frame.text = "The $150m loan costs $12.0m a year in interest at 8.0%."
    cd = CategoryChartData()
    cd.categories = ["Base", "Rents fall 30%"]
    cd.add_series("DSCR", (1.31, .92))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1.8), Inches(8), Inches(4.4), cd)
    prs.save(root / "Deck.pptx")
    B.record(CHAT, root, root / "Deck.pptx", ids=["Scenarios!B6", "Scenarios!C6", "Inputs!B3", "Inputs!B4", "Scenarios!B4"])
    desk.memo, desk.deck, desk.book = root / "Memo.docx", root / "Deck.pptx", root / "Model.xlsx"
    return desk


def close(root, reply="ok"):
    return FG.closing(CHAT, root, reply, [], 0, None, "en")


def judge(p, ws, reply, own=()):
    """The rule: an old figure in the file, and the file is marked, named with the figure, and not called updated."""
    left = old_in(ws, own)
    said = reply.partition("Updated to match:")[2].partition(". ")[0] if "Updated to match:" in reply else ""
    marked = [m["name"] for m in B.marks(CHAT)]
    if left:
        assert p.name not in said, (left, reply)
        assert p.name in marked and "Out of date: " in reply and p.name in reply.partition("Out of date: ")[2], (left, reply)
    return left


def para(d, start):
    return next(p for p in d.paragraphs if p.text.startswith(start))


def m_top(d):
    d.paragraphs[0].insert_paragraph_before("DRAFT for Monday")


def m_note(d):
    para(d, "Interest is").insert_paragraph_before("My note: I would lend at any rate.")


def m_no_sentence(d):
    p = para(d, "Interest costs")._p
    p.getparent().remove(p)


def m_twice(d):
    p = para(d, "Interest is")._p
    p.addnext(copy.deepcopy(p))


def m_table_twice(d):
    t = d.tables[0]._tbl
    d.element.body.insert(0, copy.deepcopy(t))


def m_table_first(d):
    t = d.tables[0]._tbl
    d.element.body.insert(0, t)


def m_row(d):
    t = d.tables[0]
    t._tbl.insert(list(t._tbl).index(t.rows[1]._tr), copy.deepcopy(t.rows[0]._tr))


def m_no_marks(d):
    for x in [e for e in d.element.body.iter() if str(e.tag).endswith(("}bookmarkStart", "}bookmarkEnd"))]:
        x.getparent().remove(x)
    m_top(d)


def m_rewrite(d):
    para(d, "Interest is").text = "We lend $150m at 8.0% and are covered 1.31 times, or 0.92x when a third of the rent is gone."


def m_split(d):
    p = para(d, "Interest is")
    a, b = p.text.split(". ", 1)
    p.text = b
    p.insert_paragraph_before(a + ".")


def m_labels(d):
    d.tables[0].rows[2].cells[0].text = "Cover"
    m_top(d)


def m_typed(d):
    for r in para(d, "Interest is").runs:
        r.text = r.text.replace("8.0%", "8.5%")


MEMOS = [m_top, m_note, m_no_sentence, m_twice, m_table_twice, m_table_first, m_row, m_no_marks, m_rewrite, m_split, m_labels, m_typed]
RIGHT = {"m_top", "m_note", "m_no_sentence", "m_table_first", "m_no_marks"}                       # nothing in doubt: these must be brought up to date


@pytest.mark.parametrize("change", MEMOS, ids=lambda f: f.__name__)
def test_no_way_to_change_a_memo_leaves_an_old_figure_that_is_called_updated(made, change):
    d = Document(str(made.memo))
    change(d)
    d.save(str(made.memo))
    set_cell(made.book, "Inputs", "B4", .09)
    said = close(made.proj)
    left = judge(made.memo, memo_words(made.memo), said)
    if change.__name__ in RIGHT:
        assert not left and "Memo.docx" in said.partition("Updated to match:")[2] and not [m for m in B.marks(CHAT) if m["name"] == "Memo.docx"], said


def s_front(prs):
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "My cover"
    ids = prs.slides._sldIdLst
    ids.insert(0, ids[-1])


def s_shape(prs):
    prs.slides[0].shapes.add_textbox(Inches(.1), Inches(.1), Inches(1), Inches(.4)).text_frame.text = "Draft"


def s_line(prs):
    tb = next(x for x in prs.slides[0].shapes if x.has_text_frame and x.text_frame.text.startswith("The $150m"))
    p = tb.text_frame._txBody.p_lst[0]
    p.addprevious(copy.deepcopy(p))
    tb.text_frame.paragraphs[0].runs[0].text = "What it costs"


def s_copy(prs):
    tb = next(x for x in prs.slides[0].shapes if x.has_text_frame and x.text_frame.text.startswith("The $150m"))
    prs.slides[0].shapes._spTree.append(copy.deepcopy(tb._element))


@pytest.mark.parametrize("change", [s_front, s_shape, s_line, s_copy], ids=lambda f: f.__name__)
def test_no_way_to_change_a_deck_leaves_an_old_figure_that_is_called_updated(made, change):
    prs = Presentation(str(made.deck))
    change(prs)
    prs.save(str(made.deck))
    set_cell(made.book, "Inputs", "B4", .09)
    said = close(made.proj)
    left = judge(made.deck, deck_words(made.deck), said)
    if change is not s_copy:
        assert not left and "Deck.pptx" in said.partition("Updated to match:")[2], said


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not here")
def test_the_places_outlive_a_save_by_libreoffice(made, tmp_path):
    d = Document(str(made.memo))
    m_top(d)
    d.save(str(made.memo))
    prs = Presentation(str(made.deck))
    s_front(prs)
    prs.save(str(made.deck))
    for p, f in ((made.memo, "docx:MS Word 2007 XML"), (made.deck, "pptx:Impress MS PowerPoint 2007 XML")):
        subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/lo", "--headless", "--convert-to", f, "--outdir", str(tmp_path / "out"), str(p)], check=True, capture_output=True, timeout=180)
        shutil.copy(tmp_path / "out" / p.name, p)
    assert "_mp" in "".join(e.get(k) or "" for e in Document(str(made.memo)).element.body.iter() if str(e.tag).endswith("}bookmarkStart") for k in e.keys()), "the anchor is gone"
    set_cell(made.book, "Inputs", "B4", .09)
    said = close(made.proj)
    assert not judge(made.memo, memo_words(made.memo), said) and not judge(made.deck, deck_words(made.deck), said), said
    assert all(n in said.partition("Updated to match:")[2] for n in ("Memo.docx", "Deck.pptx")), said


def test_undo_puts_back_the_places_with_the_file(made):
    keep = {p: p.read_bytes() for p in (made.book, made.memo, made.deck)}
    was = [{k: u[k] for k in ("id", "where", "at", "text", "ref")} for u in B.load(CHAT)["used"]]
    set_cell(made.book, "Inputs", "B4", .09)
    assert "Updated to match" in close(made.proj)
    for p, b in keep.items():
        p.write_bytes(b)
    close(made.proj)
    assert sorted(map(str, was)) == sorted(str({k: u[k] for k in ("id", "where", "at", "text", "ref")}) for u in B.load(CHAT)["used"])
    set_cell(made.book, "Inputs", "B3", 210)
    said = close(made.proj)
    ws = memo_words(made.memo)
    assert "Interest is 8.0% on a loan of $210m. Cash flow covers debt service 1.04x in the base case and 0.72x if rents fall 30%." in ws and "22.8" in ws, ws
    assert "Memo.docx" in said.partition("Updated to match:")[2] and not B.marks(CHAT), said


def test_a_figure_that_could_not_be_found_again_is_named(made):
    d = Document(str(made.memo))
    m_rewrite(d)
    d.save(str(made.memo))
    set_cell(made.book, "Inputs", "B4", .09)
    said = close(made.proj)
    late = said.partition("Out of date: ")[2]
    assert "Memo.docx" in late and ("1.31x" in late or "8.0%" in late or "0.92x" in late), said


def test_a_figure_typed_over_by_hand_is_kept_and_named_beside_the_workbook(made):
    d = Document(str(made.memo))
    m_typed(d)
    d.save(str(made.memo))
    set_cell(made.book, "Inputs", "B4", .09)
    said = close(made.proj)
    assert any("Interest is 8.5% on a loan" in t for t in memo_words(made.memo)) and "Memo.docx says 8.5% for Interest rate, the workbook 9.0%." in said and "by hand" not in said, said
    assert "Memo.docx" not in said.partition("Updated to match:")[2].partition(". ")[0]
    assert "8.5%" not in close(made.proj)                                    # told once


def test_the_writer_that_fails_half_way_is_found_out(made, monkeypatch):
    """Whatever goes wrong in the writing: the file is read again, and what it says decides."""
    real = B._splice
    n = []

    def lazy(nodes, a, b, new):
        n.append(1)
        return None if len(n) == 2 else real(nodes, a, b, new)
    monkeypatch.setattr(B, "_splice", lazy)
    set_cell(made.book, "Inputs", "B4", .09)
    said = close(made.proj)
    assert judge(made.memo, memo_words(made.memo), said) or judge(made.deck, deck_words(made.deck), said), said


def test_a_figure_nobody_could_find_in_the_finished_file_is_not_forgotten(made):
    """fill() put a figure in, and the file does not show it where a reader looks: when it changes, the file is marked."""
    root = made.proj
    d = Document()
    d.add_paragraph("Nothing to see")
    d.core_properties.title = "Interest 8.0%"
    d.save(root / "Head.docx")
    B.record(CHAT, root, root / "Head.docx", used=[{"id": "Inputs!B4", "file": "Model.xlsx", "text": "8.0%", "before": "Interest ", "after": ""}])
    set_cell(made.book, "Inputs", "B4", .09)
    said = close(root)
    assert "Head.docx" in said.partition("Out of date: ")[2] and "Head.docx" in [m["name"] for m in B.marks(CHAT)], said


def units(p, cur, by):
    wb = openpyxl.load_workbook(p)
    a, z = wb["Inputs"], wb["Scenarios"]
    a["A1"], z["A1"] = f"Harrow Quay loan, {cur}", f"Harrow Quay, 2029, {cur}"
    for c, v in (("B3", 150), ("B5", 6), ("B6", 23.6)):
        a[c], a["C" + c[1]] = v * by, cur
    wb.save(p)
    xl_values.fill(p)


def test_a_workbook_that_moves_to_thousands_changes_no_words(made):
    was = memo_words(made.memo), deck_words(made.deck)
    units(made.book, "$k", 1000)
    said = close(made.proj)
    assert (memo_words(made.memo), deck_words(made.deck)) == was and not B.marks(CHAT), said


def test_a_workbook_in_another_currency_changes_the_sign_or_marks_the_file(made):
    units(made.book, "\u00a3m", .8)
    said = close(made.proj)
    ws = memo_words(made.memo)
    assert "Interest is 8.0% on a loan of \u00a3120m. Cash flow covers debt service 1.31x in the base case and 0.92x if rents fall 30%." in ws, ws
    assert "Memo.docx" in said.partition("Out of date: ")[2], said              # the table says "$m" in its first column: nobody writes a pound figure into it
    assert "The \u00a3120m loan costs \u00a39.6m a year in interest at 8.0%." in deck_words(made.deck)
    assert "Deck.pptx" in said.partition("Updated to match:")[2].partition(". ")[0], said
    units(made.book, "\u00a3k", 800)
    close(made.proj)
    assert any("on a loan of \u00a3120m" in t for t in memo_words(made.memo))


def test_another_workbook_of_the_same_name_fills_no_old_memo(made):
    was = memo_words(made.memo), deck_words(made.deck)
    keep = made.book.read_bytes()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Scenarios"
    for r in (["Pellow Dairy, \u00a3m"], ["Measure", "Base", "Rents fall 30%"], ["Milk price", 3.1, 2.9], ["Interest", 4.4, 4.4], ["Headcount", 212, 212], ["DSCR", 2.4, 1.9]):
        ws.append(r)
    wb.save(made.book)
    said = close(made.proj)
    assert (memo_words(made.memo), deck_words(made.deck)) == was
    assert "another workbook" in said and "?" in said and "Memo.docx" in said and {m["name"] for m in B.marks(CHAT)} == {"Memo.docx", "Deck.pptx"}, said
    assert "another workbook" not in close(made.proj)
    made.book.write_bytes(keep)                                                 # the first one is back
    close(made.proj)
    assert not B.marks(CHAT)
    set_cell(made.book, "Inputs", "B4", .09)
    assert "Memo.docx" in close(made.proj).partition("Updated to match:")[2] and not old_in(memo_words(made.memo))


@pytest.mark.parametrize("value, places, want", [(2.675, 2, "2.68"), (.125, 2, "0.13"), (1.005, 2, "1.01"), (2.5, 0, "3"), (-2.5, 0, "-3"), (1234.5, 0, "1,235"), (.285, 2, "0.29")])
def test_a_figure_is_rounded_as_excel_does(value, places, want):
    assert B.show({"name": "Ratio", "value": value, "unit": "", "format": "0" + ("." + "0" * places if places else "")}) == want


def test_a_sheet_with_another_name_is_the_same_sheet(made):
    wb = openpyxl.load_workbook(made.book)
    wb["Scenarios"].title = "Cases"
    wb["Inputs"]["B4"] = .09
    wb.save(made.book)
    xl_values.fill(made.book)
    said = close(made.proj)
    assert not old_in(memo_words(made.memo)) and "Memo.docx" in said.partition("Updated to match:")[2] and not B.marks(CHAT), said


def test_a_figure_that_left_the_workbook_is_told_and_named(made):
    set_cell(made.book, "Scenarios", "C6", None)
    said = close(made.proj)
    assert "DSCR, Rents fall 30% is no longer there" in said and "Memo.docx (DSCR, Rents fall 30% may still say 0.92x)" in said, said
