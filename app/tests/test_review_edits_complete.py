"""Seeing and putting back changes (review_edits.py): nothing comes back, and nothing goes, without the person being told.

Three faults a reviewer found, each as a class:
- replies build on each other: putting back a change of a later reply brought back one put back in an earlier reply;
- a formula that was edited in a sheet where rows also moved was not listed;
- a chart, a comment, frozen rows, the page... was not listed beside a cell or a paragraph, and vanished with them."""
from __future__ import annotations

import io
import json

import docx
import openpyxl
import pytest
import review_support as R
from docx.enum.section import WD_ORIENT
from openpyxl.chart import LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from pptx import Presentation
from test_review_edits import READ, Chat

from meshpool_harness import review_edits as RE
from meshpool_harness import review_shift as SH


@pytest.fixture()
def chat(tmp_path):
    c = Chat(tmp_path)
    R.make_files(c.d)
    return c


def _book(p, fn):
    wb = openpyxl.load_workbook(p)
    fn(wb)
    wb.save(p)


def _doc(p, fn):
    d = docx.Document(p)
    fn(d)
    d.save(p)


def _deck(p, fn):
    d = Presentation(p)
    fn(d)
    d.save(p)


def _states(chat, n, name) -> list:
    return [c["state"] for c in chat.file(n, name)["changes"]]


# ---- replies build on each other -------------------------------------------------------------------------------------------
TWO = {   # the file, reply 1's edit, reply 2's edit elsewhere in it
    "docx": ("Proposal.docx", lambda p: _doc(p, lambda d: setattr(d.paragraphs[1].runs[0], "text", "The price is 120 pounds a month.")),
             lambda p: _doc(p, lambda d: setattr(d.paragraphs[3].runs[0], "text", "Payment is due in 14 days."))),
    "xlsx": ("Budget.xlsx", lambda p: _book(p, lambda w: w["Prices"].__setitem__("B2", 11)), lambda p: _book(p, lambda w: w["Prices"].__setitem__("B3", 22))),
    "pptx": ("Pitch.pptx", lambda p: _deck(p, lambda d: setattr(d.slides[0].shapes.title, "text", "Our new plan")),
             lambda p: _deck(p, lambda d: setattr(d.slides[2].shapes.title, "text", "What happens next"))),
    "py": ("shop.py", lambda p: p.write_text("# new top line\n" + p.read_text().replace("n * 10", "n * 12")), lambda p: p.write_text(p.read_text().replace("n * 0.2", "n * 0.3"))),
}


@pytest.mark.parametrize("how", ["change", "file", "all"])
@pytest.mark.parametrize("ext", list(TWO))
def test_putting_back_a_later_reply_leaves_an_earlier_put_back_alone(chat, ext, how):
    name, one, two = TWO[ext]
    p, read = chat.d / name, READ[ext]
    old = read(p)
    a = chat.turn(lambda: one(p))
    only_one = read(p)
    b = chat.turn(lambda: two(p))
    both = read(p)
    assert not RE.put_back(chat.cp, a, name)["why"]
    only_two = read(p)
    assert only_two not in (old, only_one, both)
    ids = [c["id"] for c in chat.file(b, name)["changes"]]          # the later reply still lists its own change, the same
    assert len(ids) == 1 and _states(chat, b, name) == ["kept"]
    r = RE.put_back(chat.cp, b, *{"change": (name, ids[0]), "file": (name,), "all": ()}[how])
    assert not r["why"] and read(p) == old, "a change the person had put back came back"
    assert set(_states(chat, a, name)) == {"put_back"} and _states(chat, b, name) == ["put_back"]
    # Undo of each put back brings its own change again, and nothing else, in any order
    assert not RE.put_back(chat.cp, b, name, again=True)["why"] and read(p) == only_two
    assert not RE.put_back(chat.cp, b, name)["why"] and read(p) == old
    assert not RE.put_back(chat.cp, a, name, again=True)["why"] and read(p) == only_one
    assert not RE.put_back(chat.cp, b, name, again=True)["why"] and read(p) == both
    assert chat.cp.revert_to_before(a, dry=True)["kept"] == []      # and Undo of the replies still knows the file


def test_one_of_two_changes_of_a_later_reply_stays_back_after_an_earlier_one(chat):
    """Reply 2 made two edits, one was put back already: what was put back in it stays so when reply 1 is put back."""
    p = chat.d / "Budget.xlsx"
    a = chat.turn(lambda: _book(p, lambda w: w["Prices"].__setitem__("B2", 11)))
    b = chat.turn(lambda: _book(p, lambda w: (w["Prices"].__setitem__("B3", 22), w["Prices"].__setitem__("B4", 33))))
    ch = chat.file(b, p.name)["changes"]
    RE.put_back(chat.cp, b, p.name, ch[0]["id"])
    assert not RE.put_back(chat.cp, a, p.name)["why"]
    got = R.cells(p)
    assert (got["B2"], got["B3"], got["B4"]) == (10, 20, 33)
    now = chat.file(b, p.name)["changes"]
    assert [(c["where"]["ref"], c["state"]) for c in now] == [("B3", "put_back"), ("B4", "kept")]
    assert not RE.put_back(chat.cp, b, p.name, now[1]["id"])["why"]
    got = R.cells(p)
    assert (got["B2"], got["B3"], got["B4"]) == (10, 20, 30)


def _later(ws):
    """What a later reply, or the person, does to the sheet: a value, a formula, a look, a merge, comments, a rule, a height."""
    ws["B4"], ws["C5"], ws["C4"] = 22, "=B4*2", "note"
    ws["A5"].font = Font(bold=True)
    ws.merge_cells("F5:G5")
    ws["A4"].comment = Comment("ask Sara", "me")
    ws.conditional_formatting.add("B2:B5", CellIsRule(operator="lessThan", formula=["15"], fill=PatternFill("solid", bgColor="FF0000")))
    ws.row_dimensions[5].height = 40


def test_all_that_was_done_to_a_sheet_since_stays_when_a_row_goes(chat):
    """The sheet is written again when its rows move back: a comment, a bold cell, a merge made since must go along."""
    p = chat.d / "Budget.xlsx"

    def row(w):
        ws = w["Prices"]
        ws.insert_rows(2)
        ws["A2"], ws["B2"], ws["B6"] = "Orchids", 5, "=SUM(B2:B5)"
        ws._charts = []
        ch = LineChart()
        ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=5), titles_from_data=True)
        ws.add_chart(ch, "D2")
        w["Notes"]["A5"] = "=Prices!B5"
    a = chat.turn(lambda: _book(p, row))
    b = chat.turn(lambda: _book(p, lambda w: (_later(w["Prices"]), w["Notes"].__setitem__("A6", "=Prices!B4+Prices!B5"))))
    first = chat.file(b, p.name)["changes"]
    ch = chat.file(a, p.name)["changes"]
    assert ch[0]["where"]["type"] == "rows" and not RE.put_back(chat.cp, a, p.name, ch[0]["id"])["why"]
    w = openpyxl.load_workbook(p)
    ws, got = w["Prices"], R.cells(p)
    assert got == {"A1": "Item", "B1": "Price", "A2": "Roses", "B2": 10, "A3": "Tulips", "B3": 22, "C3": "note", "A4": "Lilies", "B4": 30, "C4": "=B3*2", "B5": "=SUM(B2:B4)"}
    assert ws["A4"].font.b and not ws["A3"].font.b and [str(x) for x in ws.merged_cells.ranges] == ["F4:G4"] and ws.row_dimensions[4].height == 40
    assert ws["A3"].comment.text == "ask Sara" and [str(x.sqref) for x in ws.conditional_formatting] == ["B2:B4"]
    assert (w["Notes"]["A5"].value, w["Notes"]["A6"].value) == ("=Prices!B4", "=Prices!B3+Prices!B4")
    assert ws._charts[0].series[0].val.numRef.f.replace("$", "").replace("'", "") == "Prices!B2:B4"     # not the total under it
    now = chat.file(b, p.name)["changes"]                           # the later reply still lists all of its own changes
    assert len(now) == len(first) and {c["state"] for c in now} == {"kept"}
    assert not RE.put_back(chat.cp, b, p.name)["why"] and not RE.put_back(chat.cp, a, p.name)["why"]
    ws = openpyxl.load_workbook(p)["Prices"]
    assert R.cells(p)["B3"] == 20 and not ws["A4"].font.b and ws["A3"].comment is None and not ws.merged_cells.ranges


def test_a_row_somebody_wrote_in_since_is_not_taken_out(chat):
    p = chat.d / "Budget.xlsx"
    a = chat.turn(lambda: _book(p, lambda w: (w["Prices"].insert_rows(2), w["Prices"].__setitem__("A2", "Orchids"), w["Prices"].__setitem__("B2", 5))))
    _book(p, lambda w: setattr(w["Prices"]["A2"], "comment", Comment("keep these", "me")))
    was = p.read_bytes()
    assert RE.put_back(chat.cp, a, p.name)["why"] == {p.name: "edited"} and p.read_bytes() == was


def test_a_sheet_somebody_commented_on_since_is_not_taken_out(chat):
    p = chat.d / "Budget.xlsx"
    a = chat.turn(lambda: _book(p, lambda w: w.create_sheet("Plan").__setitem__("A1", "Buy bulbs")))
    _book(p, lambda w: setattr(w["Plan"]["A1"], "comment", Comment("which ones?", "me")))
    was = p.read_bytes()
    assert RE.put_back(chat.cp, a, p.name)["why"] == {p.name: "edited"} and p.read_bytes() == was
    _book(p, lambda w: setattr(w["Plan"]["A1"], "comment", None))
    assert not RE.put_back(chat.cp, a, p.name)["why"] and openpyxl.load_workbook(p).sheetnames == ["Prices", "Notes"]


def test_a_cell_is_found_where_a_later_reply_moved_it(chat):
    """Every total reads =B*C of its own row. A later reply put a row in above: the old formula went to the new row's cell."""
    p = chat.d / "S.xlsx"
    _sales(p)
    a = chat.turn(lambda: _book(p, lambda w: (w["Sales"].__setitem__("D5", "=B5*C5*2"), w["Sales"].__setitem__("B6", 400))))

    def row(w):
        ws = w["Sales"]
        ws.insert_rows(5)
        for i, v in enumerate(["Orchids", 3, 50, "=B5*C5*2"]):
            ws.cell(5, i + 1).value = v
        ws["D6"], ws["D7"], ws["D8"], w["Summary"]["A1"] = "=B6*C6*2", "=B7*C7", "=SUM(D2:D7)", "=Sales!D8*2"
    b = chat.turn(lambda: _book(p, row))
    assert not RE.put_back(chat.cp, a, "S.xlsx")["why"]
    got = _all(p)["Sales"]
    assert (got["A5"], got["D5"], got["D6"], got["B7"]) == ("Orchids", "=B5*C5*2", "=B6*C6", 4)
    assert [(c["where"]["type"], c["state"]) for c in chat.file(b, "S.xlsx")["changes"]] == [("rows", "kept")]


def test_a_new_file_that_was_removed_does_not_come_back_with_a_later_reply(chat):
    p = chat.d / "notes.md"
    a = chat.turn(lambda: p.write_text("one\n"))
    b = chat.turn(lambda: p.write_text("one\ntwo\n"))
    RE.put_back(chat.cp, b)
    RE.put_back(chat.cp, a)
    assert not p.exists()
    r = RE.put_back(chat.cp, b, again=True)
    assert r["why"] == {"notes.md": "earlier"} and r["notes"] and not p.exists()
    assert not RE.put_back(chat.cp, a, again=True)["why"] and p.read_text() == "one\n"
    assert not RE.put_back(chat.cp, b, again=True)["why"] and p.read_text() == "one\ntwo\n"


def test_the_same_spot_edited_twice_goes_back_step_by_step(chat):
    p = chat.d / "Budget.xlsx"
    a = chat.turn(lambda: _book(p, lambda w: w["Prices"].__setitem__("B2", 11)))
    b = chat.turn(lambda: _book(p, lambda w: w["Prices"].__setitem__("B2", 12)))
    assert RE.put_back(chat.cp, a)["why"] == {p.name: "edited"} and R.cells(p)["B2"] == 12
    RE.put_back(chat.cp, b)
    RE.put_back(chat.cp, a)
    assert R.cells(p)["B2"] == 10
    r = RE.put_back(chat.cp, b, again=True)                         # 12 stood on 11, which is not there
    assert r["why"] == {p.name: "earlier"} and R.cells(p)["B2"] == 10


def test_an_earlier_put_back_can_be_taken_back_after_a_later_reply_or_an_own_edit(chat):
    """The Undo beside a put back answered "it was edited after this reply" as soon as a later reply had touched the file."""
    p = chat.d / "Proposal.docx"
    a = chat.turn(lambda: TWO["docx"][1](p))
    chat.turn(lambda: TWO["docx"][2](p))
    R.own_line(p)
    full = R.doc_text(p)
    RE.put_back(chat.cp, a)
    assert R.doc_text(p)[1] == R.PARAS[1]
    assert not RE.put_back(chat.cp, a, again=True)["why"] and R.doc_text(p) == full


# ---- formulas in a sheet whose rows moved ----------------------------------------------------------------------------------
def _sales(p):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    for r in (["Item", "Qty", "Price", "Total"], ["Roses", 5, 10], ["Tulips", 7, 20], ["Lilies", 2, 30], ["Daisies", 9, 5], ["Ferns", 4, 8]):
        ws.append(r)
    for i in range(2, 7):
        ws[f"D{i}"] = f"=B{i}*C{i}"
    ws["A7"], ws["D7"] = "Sum", "=SUM(D2:D6)"
    wb.create_sheet("Summary")["A1"] = "=Sales!D7*2"
    wb.save(p)


def _new_row(wb, total="=SUM(D2:D7)", tax=""):
    ws = wb["Sales"]
    ws.insert_rows(4)
    for i, v in enumerate(["Orchids", 3, 50, "=B4*C4"]):
        ws.cell(4, i + 1).value = v
    for i in range(5, 8):
        ws[f"D{i}"] = f"=B{i}*C{i}"
    ws["D8"], wb["Summary"]["A1"] = total, "=Sales!D8*2"
    if tax:
        ws["D3"] = "=B3*C3" + tax


def _all(p) -> dict:
    return {ws.title: {c.coordinate: c.value for r in ws.iter_rows() for c in r if c.value is not None} for ws in openpyxl.load_workbook(p)}


def test_a_formula_that_only_follows_its_rows_is_not_an_edit(chat):
    p = chat.d / "S.xlsx"
    _sales(p)
    old = _all(p)
    n = chat.turn(lambda: _book(p, _new_row))
    ch = chat.file(n, "S.xlsx")["changes"]
    assert [(c["where"]["type"], c["after"]) for c in ch] == [("rows", "Orchids | 3 | 50 | =B4*C4")]
    assert not RE.put_back(chat.cp, n, "S.xlsx", ch[0]["id"])["why"] and _all(p) == old


def test_a_formula_edited_beside_a_new_row_is_listed_and_goes_back_alone(chat):
    p = chat.d / "S.xlsx"
    _sales(p)
    old = _all(p)
    n = chat.turn(lambda: _book(p, lambda w: _new_row(w, "=AVERAGE(D2:D7)", "*1.14")))
    new = _all(p)
    ch = chat.file(n, "S.xlsx")["changes"]
    assert [(c["where"].get("ref"), c["before"], c["after"]) for c in ch[1:]] == \
        [("D3", "=B3*C3", "=B3*C3*1.14"), ("D8", "=SUM(D2:D7)", "=AVERAGE(D2:D7)")], ch
    # the total alone: it sums again, and still counts the new row
    RE.put_back(chat.cp, n, "S.xlsx", ch[2]["id"])
    assert _all(p) == {**new, "Sales": {**new["Sales"], "D8": "=SUM(D2:D7)"}}
    # then the row: the total reads the old rows, and the tax the person kept is still there, one row up from nothing
    RE.put_back(chat.cp, n, "S.xlsx", ch[0]["id"])
    assert _all(p) == {**old, "Sales": {**old["Sales"], "D3": "=B3*C3*1.14"}}
    RE.put_back(chat.cp, n, "S.xlsx", ch[2]["id"], again=True)       # Undo of the first: the average, over the old rows
    assert _all(p)["Sales"]["D7"] == "=AVERAGE(D2:D6)"
    RE.put_back(chat.cp, n)
    assert _all(p) == old


def test_a_column_put_in_and_a_tax_on_every_total(chat):
    p = chat.d / "S.xlsx"
    _sales(p)

    def edit(wb):
        ws = wb["Sales"]
        ws.insert_cols(3)
        ws["C1"] = "Unit"
        for i in range(2, 7):
            ws[f"C{i}"], ws[f"E{i}"] = "kg", f"=B{i}*D{i}*1.14"
        ws["E7"] = "=SUM(E2:E6)"
    n = chat.turn(lambda: _book(p, edit))
    ch = chat.file(n, "S.xlsx")["changes"]
    assert ch[0]["where"]["type"] == "columns" and [(c["before"], c["after"]) for c in ch if c["where"].get("ref", "")[:1] == "E"] == \
        [(f"=B{i}*D{i}", f"=B{i}*D{i}*1.14") for i in range(2, 7)]


def test_a_total_typed_over_a_formula_beside_a_removed_row_is_listed(chat):
    p = chat.d / "S.xlsx"
    _sales(p)

    def edit(wb):
        ws = wb["Sales"]
        ws.delete_rows(3)
        for i in range(2, 6):
            ws[f"D{i}"] = f"=B{i}*C{i}"
        ws["D6"] = 187
    n = chat.turn(lambda: _book(p, edit))
    assert ("D6", "187") in [(c["where"].get("ref"), c["after"]) for c in chat.file(n, "S.xlsx")["changes"]]


def test_a_row_another_change_reads_says_so(chat):
    """A kept formula reads the new row: the row alone cannot go, and the reason is that, not somebody's edit."""
    p = chat.d / "S.xlsx"
    _sales(p)
    n = chat.turn(lambda: _book(p, lambda w: _new_row(w, "=D4+D5")))
    ch = chat.file(n, "S.xlsx")["changes"]
    was = p.read_bytes()
    assert RE.put_back(chat.cp, n, "S.xlsx", ch[0]["id"])["why"] == {"S.xlsx": "linked"} and p.read_bytes() == was
    assert not RE.put_back(chat.cp, n, "S.xlsx", ch[1]["id"])["why"] and not RE.put_back(chat.cp, n, "S.xlsx", ch[0]["id"])["why"]


@pytest.mark.parametrize("new,old", [("=SUM(D2:D7)", "=SUM(D2:D6)"), ("=$B$5*Sales!C5", "=$B$4*Sales!C4"), ("=B4", None), ("=Other!B5", "=Other!B5"),
                                     ('=IF(A5="B5",1,LOG10(B5))', '=IF(A4="B5",1,LOG10(B4))'), ("=SUM(D:D)+SUM(5:6)", "=SUM(D:D)+SUM(4:5)"), ("=Q1+B$3", "=Q1+B$3")])
def test_formulas_read_through_moved_rows(new, old):
    shift = SH.find({i: f"row {i}" for i in range(1, 8)}, {**{i: f"row {i}" for i in range(1, 4)}, 4: "new", **{i + 1: f"row {i}" for i in range(4, 8)}},
                    0, lambda a, b: float(a == b))
    assert SH.formula(new, "Sales", {"Sales": shift}) == old


# ---- what is neither words nor cells ------------------------------------------------------------------------------------------
def _line(ws):
    ws._charts = []
    ch = LineChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=4), titles_from_data=True)
    ws.add_chart(ch, "D2")


def _pick(ws):
    d = DataValidation(type="list", formula1='"a,b"')
    d.add("A2")
    ws.add_data_validation(d)


def _facts(p) -> dict:
    ws = openpyxl.load_workbook(p)["Prices"]
    ch = ws._charts[0]
    return {"chart": type(ch).__name__, "title": "".join(r.t for q in ch.title.tx.rich.p for r in q.r or []) if ch.title and ch.title.tx else "", "freeze": ws.freeze_panes,
            "rules": sorted(str(x.sqref) for x in ws.conditional_formatting), "lists": [str(x.sqref) for x in ws.data_validations.dataValidation],
            "note": ws["B3"].comment.text if ws["B3"].comment else None, "print": ws.page_setup.orientation, "tab": ws.sheet_properties.tabColor.rgb if ws.sheet_properties.tabColor else None,
            "filter": ws.auto_filter.ref, "link": ws["A2"].hyperlink.target if ws["A2"].hyperlink else None, "grid": ws.sheet_view.showGridLines,
            "hidden": ws.row_dimensions[4].hidden, "merged": [str(x) for x in ws.merged_cells.ranges]}


SHEET = {   # what is done to the sheet; the change that tells it; the fact of the file it is about
    "bar chart to line chart": (_line, {"type": "chart", "was": "column", "now": "line"}, "chart"),
    "chart title": (lambda ws: setattr(ws._charts[0], "title", "Our prices"), {"type": "chart", "how": "changed"}, "title"),
    "frozen rows": (lambda ws: setattr(ws, "freeze_panes", "A2"), {"type": "setting", "what": "freeze", "how": "added"}, "freeze"),
    "colour rules": (lambda ws: ws.conditional_formatting.add("B2:B4", CellIsRule(operator="lessThan", formula=["15"], fill=PatternFill("solid", bgColor="FF0000"))),
                     {"type": "setting", "what": "rules"}, "rules"),
    "a list to pick from": (_pick, {"type": "setting", "what": "lists"}, "lists"),
    "a comment": (lambda ws: setattr(ws["B3"], "comment", Comment("check this", "ai")), {"type": "comment", "ref": "B3"}, "note"),
    "landscape": (lambda ws: setattr(ws.page_setup, "orientation", "landscape"), {"type": "setting", "what": "print", "now": "landscape"}, "print"),
    "tab colour": (lambda ws: setattr(ws.sheet_properties, "tabColor", "FF0000"), {"type": "setting", "what": "tab"}, "tab"),
    "a filter": (lambda ws: setattr(ws.auto_filter, "ref", "A1:B4"), {"type": "setting", "what": "filter"}, "filter"),
    "a link": (lambda ws: setattr(ws["A2"], "hyperlink", "https://example.com/roses"), {"type": "setting", "what": "links"}, "link"),
    "gridlines": (lambda ws: setattr(ws.sheet_view, "showGridLines", False), {"type": "setting", "what": "view"}, "grid"),
    "a hidden row": (lambda ws: setattr(ws.row_dimensions[4], "hidden", True), {"type": "look"}, "hidden"),
    "merged cells": (lambda ws: ws.merge_cells("F1:G1"), {"type": "look"}, "merged"),
}


@pytest.mark.parametrize("name", list(SHEET))
def test_a_sheets_other_changes_are_listed_beside_a_cell_and_stay_or_go_on_their_own(chat, name):
    fn, where, key = SHEET[name]
    p = chat.d / "Budget.xlsx"
    old = _facts(p)
    n = chat.turn(lambda: _book(p, lambda w: (fn(w["Prices"]), w["Prices"].__setitem__("B2", 11), w["Prices"].__setitem__("B4", 33))))
    new = _facts(p)
    ch = chat.file(n, p.name)["changes"]
    cells, mine = [c for c in ch if c["where"]["type"] == "cell"], [c for c in ch if where.items() <= c["where"].items()]
    assert new[key] != old[key] and len(cells) == 2 and len(mine) == 1 and len(ch) == 3, ch
    for c in cells:                                                 # every cell back: the rest is still the agent's
        assert not RE.put_back(chat.cp, n, p.name, c["id"])["why"]
    assert _facts(p) == new and R.cells(p)["B2"] == 10
    assert not RE.put_back(chat.cp, n, p.name, mine[0]["id"])["why"] and _facts(p) == old
    for c in cells:                                                 # and that alone: the cells are the agent's
        RE.put_back(chat.cp, n, p.name, c["id"], again=True)
    assert _facts(p) == old and R.cells(p)["B2"] == 11 and R.cells(p)["B4"] == 33
    assert RE.review(chat.cp, n)["files"][0]["state"] == "kept"


@pytest.mark.parametrize("name", list(SHEET))
def test_a_sheets_other_changes_go_back_in_a_file_the_person_edited_since(chat, name):
    fn, where, key = SHEET[name]
    p = chat.d / "Budget.xlsx"
    old = _facts(p)
    n = chat.turn(lambda: _book(p, lambda w: (fn(w["Prices"]), w["Prices"].__setitem__("B2", 11))))
    _book(p, lambda w: w["Prices"].__setitem__("H9", "mine"))
    c = next(c for c in chat.file(n, p.name)["changes"] if where.items() <= c["where"].items())
    assert not RE.put_back(chat.cp, n, p.name, c["id"])["why"]
    got = R.cells(p)
    assert _facts(p)[key] == old[key] and got["B2"] == 11 and got["H9"] == "mine"


def test_rules_and_comments_move_with_a_row_that_goes_back(chat):
    p = chat.d / "Budget.xlsx"
    _book(p, lambda w: (setattr(w["Prices"]["A4"], "comment", Comment("best seller", "me")),
                        w["Prices"].conditional_formatting.add("B2:B4", CellIsRule(operator="lessThan", formula=["15"], fill=PatternFill("solid", bgColor="FF0000")))))

    def edit(w):
        ws = w["Prices"]
        ws.insert_rows(3)
        ws["A3"], ws["B3"], ws["B6"] = "Orchids", 15, "=SUM(B2:B5)"
        ws["B5"].comment = Comment("too low?", "ai")
        ws.freeze_panes = "A2"
    n = chat.turn(lambda: _book(p, edit))
    ch = chat.file(n, p.name)["changes"]
    assert [c["where"]["type"] for c in ch] == ["rows", "comment", "setting"], ch
    assert not RE.put_back(chat.cp, n, p.name, ch[0]["id"])["why"]
    ws = openpyxl.load_workbook(p)["Prices"]
    assert (ws["A4"].comment.text, ws["B4"].comment.text, ws.freeze_panes, ws["B5"].value) == ("best seller", "too low?", "A2", "=SUM(B2:B4)")
    assert not RE.put_back(chat.cp, n, p.name, ch[1]["id"])["why"]
    ws = openpyxl.load_workbook(p)["Prices"]
    assert ws["B4"].comment is None and ws["A4"].comment.text == "best seller" and [str(x.sqref) for x in ws.conditional_formatting] == ["B2:B4"]


def test_the_order_of_sheets_and_named_cells_are_listed(chat):
    from openpyxl.workbook.defined_name import DefinedName
    p = chat.d / "Budget.xlsx"

    def edit(w):
        w["Prices"]["B2"] = 11
        w.move_sheet("Notes", -1)
        w.defined_names["Rate"] = DefinedName("Rate", attr_text="Prices!$B$2")
    n = chat.turn(lambda: _book(p, edit))
    ch = chat.file(n, p.name)["changes"]
    assert {c["where"].get("what") for c in ch} == {None, "order", "names"}, ch
    for c in ch[1:]:
        assert not RE.put_back(chat.cp, n, p.name, c["id"])["why"]
    wb = openpyxl.load_workbook(p)
    assert wb.sheetnames == ["Prices", "Notes"] and not wb.defined_names and wb["Prices"]["B2"].value == 11


def test_saving_a_workbook_with_another_program_is_not_a_change(tmp_path):
    """A file made by one program and saved by another reads the same: only the edit is listed, not forty settings."""
    xw = pytest.importorskip("xlsxwriter")
    b = io.BytesIO()
    w = xw.Workbook(b)
    s, red = w.add_worksheet("Sales"), w.add_format({"font_color": "#9C0006", "bg_color": "#FFC7CE"})
    for i in range(8):
        s.write_row(i, 0, [f"Item {i}", i * 3])
    s.freeze_panes(1, 1)
    s.conditional_format("B2:B8", {"type": "cell", "criteria": ">", "value": 9, "format": red})
    s.conditional_format("A2:A8", {"type": "3_color_scale"})
    s.data_validation("D2:D8", {"validate": "list", "source": ["yes", "no"]})
    s.write_comment("B2", "check")
    s.write_url("F1", "https://example.com", string="site")
    s.autofilter("A1:B8")
    s.set_landscape()
    s.set_header("&CHello")
    s.repeat_rows(0)
    s.set_row(3, 30)
    s.set_column("A:A", 20)
    s.protect("x")
    for kind in ("column", "line", "pie", "scatter"):
        c = w.add_chart({"type": kind})
        c.add_series({"categories": "=Sales!$A$2:$A$8", "values": "=Sales!$B$2:$B$8", "fill": {"color": "#FF9900"}})
        c.set_title({"name": "My " + kind})
        s.insert_chart(10 + 15 * len(kind), 1, c)
    w.close()
    wb, out = openpyxl.load_workbook(io.BytesIO(b.getvalue())), io.BytesIO()
    wb["Sales"]["B2"] = 99
    wb.save(out)
    assert [c.where.get("ref") for c in RE.compare("x.xlsx", b.getvalue(), out.getvalue()).changes] == ["B2"]


# ---- documents ---------------------------------------------------------------------------------------------------------------
def _landscape(d):
    s = d.sections[0]
    s.orientation = WD_ORIENT.LANDSCAPE
    s.page_width, s.page_height = s.page_height, s.page_width


def _shade(d):
    from docx.oxml import parse_xml
    d.tables[0].cell(0, 0)._tc.get_or_add_tcPr().append(parse_xml(
        '<w:shd xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" w:val="clear" w:fill="FF0000"/>'))
    d.tables[0].cell(1, 1).text = "150"


def _doc_facts(p) -> dict:
    d = docx.Document(p)
    return {"notes": [c.text for c in d.comments], "marks": d.element.xpath("count(//w:commentReference)"), "page": d.sections[0].orientation,
            "style": d.tables[0].style.name, "shade": d.element.xpath("count(//w:shd)")}


DOCS = {
    "a comment": (lambda d: d.add_comment(d.paragraphs[2].runs, "Is six weeks right?", "AI", "A"), {"type": "comment", "under": "Delivery takes six weeks."}),
    "landscape": (_landscape, {"type": "setting", "what": "page", "was": "portrait", "now": "landscape"}),
    "table style": (lambda d: setattr(d.tables[0], "style", "Table Grid"), {"type": "look"}),
    "cell shading and a cell": (_shade, {"type": "look"}),
}


@pytest.mark.parametrize("name", list(DOCS))
def test_a_documents_other_changes_are_listed_beside_a_paragraph_and_stay_or_go_on_their_own(chat, name):
    fn, where = DOCS[name]
    p = chat.d / "Proposal.docx"

    def table(d):
        t = d.add_table(2, 2)
        for i in range(4):
            t.cell(i // 2, i % 2).text = f"c{i}"
    _doc(p, table)
    old = _doc_facts(p)
    n = chat.turn(lambda: _doc(p, lambda d: (fn(d), setattr(d.paragraphs[1].runs[0], "text", "The price is 90 pounds a month."))))
    new = _doc_facts(p)
    ch = chat.file(n, p.name)["changes"]
    mine = [c for c in ch if where.items() <= c["where"].items()]
    assert new != old and len(mine) == 1 and len(ch) == (3 if " and " in name else 2), ch
    for c in ch:
        if c is not mine[0]:
            assert not RE.put_back(chat.cp, n, p.name, c["id"])["why"]
    assert _doc_facts(p) == new and R.doc_text(p)[1] == R.PARAS[1]
    assert not RE.put_back(chat.cp, n, p.name, mine[0]["id"])["why"] and _doc_facts(p) == old
    RE.put_back(chat.cp, n, p.name, again=True)
    assert not RE.put_back(chat.cp, n, p.name, mine[0]["id"])["why"]
    assert _doc_facts(p) == old and R.doc_text(p)[1] == "The price is 90 pounds a month."


def test_a_comment_on_an_edited_paragraph_stays_when_the_words_go_back(chat):
    p = chat.d / "Proposal.docx"
    _doc(p, lambda d: d.add_comment(d.paragraphs[3].runs, "Ask Sara", "Me", "M"))

    def edit(d):
        d.paragraphs[1].runs[0].text = "The price is 90 pounds a month."
        d.add_comment(d.paragraphs[1].runs, "Lowered as asked", "AI", "A")
        q = d.paragraphs[3]                                         # answers the person's comment: new words, comment gone
        for x in q._p.xpath(".//w:commentRangeStart|.//w:commentRangeEnd|.//w:r[w:commentReference]"):
            x.getparent().remove(x)
        q.runs[0].text = "Payment is due in 14 days."
        el = next(c for c in d.comments if c.text == "Ask Sara")._comment_elm
        el.getparent().remove(el)
    n = chat.turn(lambda: _doc(p, edit))
    ch = {(c["where"]["type"], c["before"] or c["after"]): c["id"] for c in chat.file(n, p.name)["changes"]}
    assert len(ch) == 4, ch
    RE.put_back(chat.cp, n, p.name, ch[("paragraph", R.PARAS[1])])
    d = docx.Document(p)
    assert d.paragraphs[1].text == R.PARAS[1] and d.paragraphs[1]._p.xpath("count(.//w:commentReference)") == 1
    RE.put_back(chat.cp, n, p.name, ch[("paragraph", R.PARAS[3])])   # its comment is still gone, and no mark points at nothing
    d = docx.Document(p)
    assert [c.text for c in d.comments] == ["Lowered as asked"] and d.element.xpath("count(//w:commentReference)") == 1
    RE.put_back(chat.cp, n, p.name, ch[("comment", "Ask Sara")])
    d = docx.Document(p)
    assert sorted(c.text for c in d.comments) == ["Ask Sara", "Lowered as asked"] and d.paragraphs[3]._p.xpath("count(.//w:commentReference)") == 1


# ---- decks -------------------------------------------------------------------------------------------------------------------
def test_a_decks_size_and_the_order_of_shapes_are_listed(chat):
    p = chat.d / "Pitch.pptx"

    def edit(d):
        d.slides[0].shapes.title.text = "Our new plan"
        d.slide_width = d.slide_width * 4 // 3
        tree = d.slides[1].shapes._spTree
        first = d.slides[1].shapes.title._element
        tree.remove(first)
        tree.append(first)                                          # to the front
    n = chat.turn(lambda: _deck(p, edit))
    wide = Presentation(p).slide_width
    ch = chat.file(n, p.name)["changes"]
    assert [c["where"].get("what") for c in ch] == [None, "size", "other"] and ch[2]["where"]["slides"] == [2], ch
    assert not RE.put_back(chat.cp, n, p.name, ch[2]["id"])["why"]   # only the old deck has it: the kept edits are made in that
    d = Presentation(p)
    assert d.slide_width == wide and d.slides[0].shapes.title.text == "Our new plan" and d.slides[1].shapes[0].has_text_frame and d.slides[1].shapes[0].text_frame.text == "Costs"
    assert [c["state"] for c in chat.file(n, p.name)["changes"]] == ["kept", "kept", "put_back"]
    assert not RE.put_back(chat.cp, n, p.name, ch[1]["id"])["why"] and Presentation(p).slide_width < wide


# ---- the page and the agent have words for all of it --------------------------------------------------------------------------
def test_every_reason_and_every_setting_has_words():
    from meshpool_harness import review_sheet as ST
    ui = R.REPO / "app" / "meshpool_harness" / "ui" / "strings"
    for lang in ("en", "ar"):
        t = json.loads((ui / f"{lang}.json").read_text(encoding="utf-8"))
        need = ["rv.why_" + k for k in RE.WHY] + ["rv.set_" + k for k in ST.VALUE] + ["rv.all_" + k for k in ("names", "order", "page", "size", "other")]
        assert not [k for k in need if not t.get(k)]
    assert ST.VALUE.keys() <= RE.SETTING.keys()
