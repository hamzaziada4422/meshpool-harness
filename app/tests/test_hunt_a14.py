"""Faults the standing hunt found, round 14: a line written right under an Excel table, times with a dot, dates by formula, a point that
grows by a line, an Office file named without its ending, what the terminal says."""
from __future__ import annotations

import datetime as dt
import shutil

import openpyxl
import pytest

from meshpool_harness.agent import office_mcp_server as O

# ---- a line written right under an Excel table is not in it -----------------------------------------------------------------------------
ROWS = [["Item", "Qty", "Price", "Sum"], ["Desk", 2, 100, "=B2*C2"], ["Lamp", 3, 20, "=B3*C3"], ["Chair", 4, 50, "=B4*C4"]]


def _edit(tmp_path, ops, rows=ROWS, more=(), total=False, table="tbl", name="b.xlsx"):
    """What edit_office_file says about a workbook whose sheet S holds the rows, and the sheet after it."""
    from openpyxl.worksheet.table import Table
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "S"
    for row in rows:
        ws.append(row)
    if table:
        tab = Table(displayName=table, ref=f"A1:{chr(64 + len(rows[0]))}{len(rows)}")
        tab.totalsRowCount = 1 if total else None
        ws.add_table(tab)
    for ref, (v, fmt) in dict(more).items():
        ws[ref], ws[ref].number_format = v, fmt
    f = tmp_path / name
    wb.save(f)
    said, bad = O.edit_office_file(str(f), [{"sheet": "S", **o} for o in ops], in_place=True)
    assert not bad, said
    return said, openpyxl.load_workbook(f)["S"]


def _range(at, *rows):
    return {"op": "set_range", "start": at, "values": [*rows]}


@pytest.mark.parametrize("ops, which", [
    ([_range("A5", ["Tent", 1, 80])], "row 5 is"),
    ([_range("A5", ["Tent", "1", "80.00"], ["Rope", 1, 8])], "rows 5 to 6 are"),
    ([{"op": "set_cell", "cell": c, "value": v} for c, v in (("A5", "Tent"), ("B5", 1), ("C5", 80))], "row 5 is"),
    ([_range("A5", ["Tent", 1, 80], ["Total", None, None, "=SUM(D2:D5)"])], "row 5 is"),
    ([{"op": "add_row", "values": ["Tent", 1, 80]}, _range("A6", ["Rope", 1, 8])], "row 6 is")])
def test_a_line_written_under_an_excel_table_is_said_not_to_be_in_it(tmp_path, ops, which):
    said, _ = _edit(tmp_path, ops)
    assert f"{which} not in the table tbl" in said and "clear_cell" not in said and "formulas of its columns are missing" in said


def test_add_row_puts_the_row_into_the_table(tmp_path):
    said, ws = _edit(tmp_path, [_range("A5", ["Tent", 1, 80, "=B5*C5"]), {"op": "clear_cell", "range": "A5:D5", "replace_formula": True},
                                {"op": "add_row", "values": ["Tent", 1, 80]}])
    assert ws.tables["tbl"].ref == "A1:D5" and ws["D5"].value == "=B5*C5" and ws.max_row == 5 and "not in the table" not in said
    said, _ = _edit(tmp_path, [_range("A5", ["Tent", 1, 80, "=B5*C5"])], name="again.xlsx")
    assert "row 5 is not in the table" in said and "goes in with add_row" in said and "are missing" not in said


@pytest.mark.parametrize("ops, more, total", [
    ([_range("A5", ["Prices without VAT"])], {}, False), ([_range("A5", ["Prices as of", "1 March"])], {}, False),
    ([_range("A5", ["Supplier", "Phone", "City"], ["Ana", "0100", "Cairo"])], {}, False),
    ([_range("A5", ["Month", "Cost"], ["May", 5])], {}, False), ([_range("A5", ["Year", 2026, 2027], ["Sales", 5, 6])], {}, False),
    ([_range("A5", ["Total", None, None, "=SUM(D2:D4)"])], {}, False), ([_range("A5", ["Total", 9, None, 460])], {}, False),
    ([_range("A5", ["All of it", 9, None, "=SUM(tbl[Sum])"])], {}, False), ([_range("A5", ["VAT 20%", None, None, 170])], {}, False),
    ([_range("A5", ["Tent", 1, 80])], {}, True),                                              # under the table's own total row
    ([_range("A5", ["Markup", 0.15], ["Exchange rate", 48.5])], {}, False),                  # every row has a price, these have none
    ([_range("A6", ["Tent", 1, 80])], {}, False), ([_range("F5", ["Tent", 1, 80])], {}, False), ([_range("A3", ["Lamps", 3, 21])], {}, False),
    ([_range("A10", ["June", 5])], {"A8": ("Month", "General"), "B8": ("Cost", "General"), "A9": ("May", "General"), "B9": (4, "General")}, False),
    ([{"op": "add_row", "values": ["Tent", 1, 80]}, _range("A5", ["Tents", 2, 80])], {}, False),
    ([{"op": "set_cell", "cell": "C5", "value": 90}], {"A5": ("Tent", "General"), "B5": (1, "General"), "C5": (80, "General")}, False)])
def test_other_things_near_a_table_are_left_alone(tmp_path, ops, more, total):
    rows = [*ROWS[:3], ["Total", None, None, "=SUM(D2:D3)"]] if total else ROWS
    said, _ = _edit(tmp_path, ops, rows, more, total)
    assert "not in the table" not in said


def test_a_target_or_a_highest_value_under_a_table_gets_the_fact_and_no_steps(tmp_path):
    for i, (rows, line) in enumerate(((ROWS, ["Max", 4, 100, 200]), ([["Month", "Sales"], ["May", 10], ["June", 12]], ["Target", 20]))):
        said, _ = _edit(tmp_path, [_range(f"A{len(rows) + 1}", line)], rows, name=f"m{i}.xlsx")
        assert "That is right for a figure beside the table, such as a target" in said and "clear_cell" not in said and "same values" not in said


# ---- 7.30 and 16.15 in a column of times ------------------------------------------------------------------------------------------------
def _hours(*more):
    """The rows of a list of hours with From and To as times, and their number formats."""
    rows = [["Name", "From", "To", "Hours"], ["Gaz", dt.time(7, 30), dt.time(16), "=(C2-B2)*24"], ["Ade", dt.time(7, 30), dt.time(16), "=(C3-B3)*24"], *more]
    return {f"{c}{r}": (rows[r - 1]["ABCD".index(c)], "hh:mm") for c in "BC" for r in range(2, len(rows) + 1)}, rows


def _times(tmp_path, ops, more=(), **kw):
    cells, rows = _hours(*more)
    return _edit(tmp_path, ops, rows, cells, table=None, **kw)


@pytest.mark.parametrize("ops, told", [
    ([{"op": "add_row", "values": ["Kemal", "7.30", "16.15"]}], ["B4 is the number 7.3", 'C4 is the text "16.15"', "times like 07:30"]),
    ([{"op": "add_row", "values": ["Kemal", "7:30", "1615"]}], ['C4 is the text "1615"', "times like 16:00"]),
    ([{"op": "add_row", "values": ["Kemal", 7.5, 16.25]}], ["B4 is the number 7.5", "C4 is the number 16.25", "If times are meant, write them with a colon"]),
    ([{"op": "set_cell", "cell": "B3", "value": "7.30"}], ["B3 is the number 7.3"]),
    ([{"op": "set_range", "start": "A4", "values": [["Kemal", "7h30", "16:15"]]}], ['B4 is the text "7h30"'])])
def test_a_figure_or_a_word_in_a_column_of_times_is_said(tmp_path, ops, told):
    said, _ = _times(tmp_path, ops)
    assert all(t in said for t in told) and ("B4 is" in said) == any("B4 is" in t for t in told) and ("C4 is" in said) == any("C4 is" in t for t in told)


def test_a_time_under_one_that_is_none_is_a_time(tmp_path):
    said, ws = _times(tmp_path, [_range("A4", ["Kemal", "7.30", "16:15"], ["Col", "7:30", "16:15"])])
    assert ws["B5"].value == dt.time(7, 30) and ws["B5"].number_format == "hh:mm" and "B4 is the number 7.3, but" in said


@pytest.mark.parametrize("ops, more", [
    ([{"op": "add_row", "values": ["Kemal", "7:30", "16:15"]}], ()), ([_range("A4", ["Total", 2, 2, 17])], ()), ([{"op": "add_row", "values": ["Kemal", "off", "off", 0]}], ()),
    ([{"op": "set_cell", "cell": "B1", "value": "Start"}], ()), ([{"op": "set_cell", "cell": "B3", "value": 0.3125}], ()),
    ([{"op": "add_row", "values": ["Kemal", 7.5, 16]}], (["Bo", 7.5, 16, 8.5],))])                                       # figures stand there already
def test_what_belongs_in_a_column_of_times_is_not_remarked_on(tmp_path, ops, more):
    assert "times like" not in _times(tmp_path, ops, more)[0]


def test_a_form_opening_hours_and_figures_that_are_no_time_are_not_remarked_on(tmp_path):
    from openpyxl.styles import Font
    form = [["Event", "Spring fair"], ["Hall", "Main"], ["Doors open", dt.time(9)], ["Closes", dt.time(18)]]
    at = {"B3": (form[2][1], "hh:mm"), "B4": (form[3][1], "hh:mm")}
    for i, v in enumerate((120, 12, 7.5, "24/7")):
        for rows in (form, form[1:]):                                                         # with two words over the times, and with one
            more = at if rows is form else {"B2": at["B3"], "B3": at["B4"]}
            assert "times like" not in _edit(tmp_path, [_range(f"A{len(rows) + 1}", ["Guests", v])], rows, more, table=None, name=f"f{i}{len(rows)}.xlsx")[0]
    for i, v in enumerate((["Airport", "24/7", "24/7"], ["Airport", 45, 170])):
        said, _ = _times(tmp_path, [{"op": "add_row", "values": v}], name=f"o{i}.xlsx")
        assert "times like" not in said and "colon" not in said
    wb = openpyxl.Workbook()                                                                  # two columns with a bold heading are a list
    wb.active.title = "S"
    for row in (["Day", "Start"], ["Mon", dt.time(9)], ["Tue", dt.time(9)]):
        wb.active.append(row)
    wb.active["B1"].font = Font(bold=True)
    wb.save(tmp_path / "days.xlsx")
    said, _ = O.edit_office_file(str(tmp_path / "days.xlsx"), [{"op": "add_row", "sheet": "S", "values": ["Wed", "9.30"]}], in_place=True)
    assert "B4 is the number 9.3, but the other cells of that column are times like 09:00. If a time is meant, write it with a colon" in said


def test_durations_plain_hours_and_times_as_headings_are_not_remarked_on(tmp_path):
    long = [["Name", "Worked"], ["Gaz", dt.timedelta(hours=8.5)], ["Ade", dt.timedelta(hours=30)]]
    add = {"op": "add_row", "values": ["Kemal", "8.5"]}
    assert "times like" not in _edit(tmp_path, [add], long, {"B2": (long[1][1], "[h]:mm"), "B3": (long[2][1], "[h]:mm")}, table=None)[0]
    assert "times like" not in _edit(tmp_path, [add], [["Name", "Hours"], ["Gaz", 8.5], ["Ade", 9]], table=None, name="plain.xlsx")[0]
    days = [["From", dt.time(9), dt.time(10)], ["To", dt.time(10), dt.time(11)]]
    assert "times like" not in _edit(tmp_path, [{"op": "add_row", "values": ["Mon", 5, 7]}, {"op": "add_row", "values": ["Tue", 4, 6]}], days, table=None, name="days.xlsx")[0]


# ---- a formula that gives a date is shown as one ----------------------------------------------------------------------------------------
WEEKS = [["Week", "Cost", "Days"], [dt.date(2026, 11, 2), 5, 14], [dt.date(2026, 11, 9), 6, 3]]
DATED = {"A2": (WEEKS[1][0], "dd/mm/yyyy"), "A3": (WEEKS[2][0], "dd/mm/yyyy"), "E2": (dt.date(2027, 9, 1), "mmmm yyyy"), "F2": (dt.time(7, 30), "hh:mm")}


@pytest.mark.parametrize("formulas, shown", [
    (["=A2+7", "=H2+7", "=EDATE(A2,1)", "=MAX(A2:A3)", "=S!A2", "=EOMONTH(A3,0)+1", "=MIN(A2,A3)+C2*7-1", '=IF(B2="","",A2+1)'], "dd/mm/yyyy"),
    (["=H3+1", "=A2"], "dd/mm/yyyy"),                                                        # the one it reads stands under it
    (["=E2"], "mmmm yyyy"),
    (["=A3-A2", "=YEAR(A2)", "=DAY(A2)", "=COUNT(A2:A3)", "=(A3-A2)/7", "=B2+1", '=A2&""', "=C2", "=F2", "=MAX(A2:B3)", "=A3-A2+1", "=A1", "=NETWORKDAYS(A2,A3)"], "General")])
def test_a_formula_has_the_date_format_of_the_cell_it_reads(tmp_path, formulas, shown):
    _, ws = _edit(tmp_path, [{"op": "set_cell", "cell": f"H{i}", "value": f} for i, f in enumerate(formulas, 2)], WEEKS, DATED, table=None)
    assert [(ws[f"H{i}"].value, ws[f"H{i}"].number_format) for i, _ in enumerate(formulas, 2)] == [(f, shown) for f in formulas]
    assert shown != "mmmm yyyy" or ws.column_dimensions["H"].width > 14                     # room for September 2026


def test_days_between_a_date_and_one_still_to_be_known_stay_a_number_and_a_format_is_kept(tmp_path):
    _, ws = _edit(tmp_path, [_range("H2", ["=A3-H3", "=A2+7"], ["=A2+1", "=A3"])], WEEKS, {**DATED, "I2": (None, "0"), "I3": (None, "d mmm")}, table=None)
    assert [ws[c].number_format for c in ("H2", "H3", "I2", "I3")] == ["General", "dd/mm/yyyy", "0", "d mmm"]


@pytest.mark.parametrize("one_call", [True, False])
@pytest.mark.parametrize("there, formula, shown", [
    ("=TODAY()", "=A3-$E$1", "General"), ("=DATE(2027,1,2)", "=A3-$E$1", "General"), ("=TODAY()", "=A3+$E$1", "General"), ("=VLOOKUP(1,B2:C3,2,0)", "=A3+$E$1", "General"),
    ("=E1+1", "=A3+$E$1", "General"), ("=C2*2", "=A3+$E$1", "dd/mm/yyyy"), ("=A3-A2", "=A3+$E$1", "dd/mm/yyyy"), ("=A2+7", "=A3-$E$1", "General"), ("=A2+7", "=$E$1+1", "dd/mm/yyyy")])
def test_a_formula_from_an_earlier_edit_is_no_number_of_days_unless_it_can_be_read(tmp_path, there, formula, shown, one_call):
    ops, rows = [{"op": "set_cell", "cell": "E1", "value": there}, {"op": "set_cell", "cell": "H2", "value": formula}], WEEKS
    if not one_call:                                                                          # E1 stands there without a format, as main leaves =TODAY()
        rows, ops = [[*WEEKS[0], None, there], *WEEKS[1:]], ops[1:]
    _, ws = _edit(tmp_path, ops, rows, {k: v for k, v in DATED.items() if k[0] == "A"}, table=None)
    assert ws["H2"].number_format == shown


# ---- a point on a slide that has grown by a line ----------------------------------------------------------------------------------------
GROWN = "Each subject had one child absent this term, one of them in maths and another one in science"
AR_GROWN = "في كل مادة غاب طفل واحد هذا الفصل، واحد منهم في الرياضيات وآخر في العلوم والقراءة والكتابة والرسم"


def _slide(folder, text=GROWN, top=2.0, under=None, rule=None, fill=False, edge=False, card=None, wide=4):
    """What the check of the drawn slide says of a box .55 in high with more lines than it holds. LibreOffice draws it."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    from engines.forge import validate_pptx as V
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[6])

    def box(y, w, h, words, size):
        b = s.shapes.add_textbox(Inches(1), Inches(y), Inches(w), Inches(h))
        b.text_frame.word_wrap, b.text_frame.text = True, words
        b.text_frame.paragraphs[0].runs[0].font.size, b.text_frame.paragraphs[0].runs[0].font.name = Pt(size), "Arial"
        return b
    if card:                                                                                  # a panel behind the text
        c = s.shapes.add_shape(1, Inches(.9), Inches(1.9), Inches(4.3), Inches(card))
        c.fill.solid()
        c.fill.fore_color.rgb = RGBColor(0xEE, 0xEE, 0xEE)
    b = box(top, wide, .55, text, 16)
    if fill:
        b.fill.solid()
        b.fill.fore_color.rgb = RGBColor(0xDD, 0xE6, 0xF0)
    if edge:
        b.line.color.rgb = RGBColor(0, 0, 0)
    if under:
        box(under, 4, .4, "Source: the school's own count", 11)
    if rule:
        s.shapes.add_connector(1, Inches(1), Inches(rule), Inches(5), Inches(rule))
    p.save(folder / "d.pptx")
    found = V.validate(str(folder / "d.pptx"), render=True)["failures"]
    assert not [f for f in found if f["check"] == "render"], found
    return [f["check"] for f in found if f["check"] in ("render_outside_box", "render_off_slide", "render_collision")]


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice is not installed")
def test_text_below_a_box_nobody_sees_is_told_only_where_it_meets_something(tmp_path):
    free = [{}, {"text": f"{GROWN}. {GROWN}"}, {"under": 4}, {"card": 2}, {"text": AR_GROWN}]
    assert [_slide(tmp_path, **k) for k in free] == [[]] * len(free)
    told = [{"fill": True}, {"edge": True}, {"under": 2.6}, {"rule": 2.75}, {"card": .75}, {"top": 6.6}, {"top": 7.0}]
    got = [_slide(tmp_path, **k) for k in told]
    assert all("render_outside_box" in g for g in got) and "render_off_slide" in got[-1], got


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice is not installed")
def test_a_panel_drawn_in_the_layout_shows_too(tmp_path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    from engines.forge import validate_pptx as V

    def said(panel="", fill="", hide=False):
        p = Presentation()
        p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
        lay = p.slide_layouts[1]
        ph = lay.placeholders[1]
        ph.left, ph.top, ph.width, ph.height = Inches(1), Inches(2), Inches(4), Inches(.55)
        if fill:
            ph.fill.solid()
            ph.fill.fore_color.rgb = RGBColor(0xDD, 0xE6, 0xF0)
        s = p.slides.add_slide(lay)
        if panel:                                                                                 # moved from the slide into its layout or master
            c = s.shapes.add_shape(1, Inches(.9), Inches(1.9), Inches(4.3), Inches(.72 if panel != "large" else 3))
            c.fill.solid()
            c.fill.fore_color.rgb = RGBColor(0xEE, 0xEE, 0xEE)
            (lay.slide_master if panel == "master" else lay).shapes._spTree.append(c._element)
        s.shapes.title.text, body = "Absences", s.placeholders[1]
        body.text_frame.text, body.text_frame.paragraphs[0].runs[0].font.size = GROWN, Pt(16)
        if fill == "none here":
            body.fill.background()
        if hide:
            s._element.set("showMasterSp", "0")
        p.save(tmp_path / "d.pptx")
        return "render_outside_box" in [f["check"] for f in V.validate(str(tmp_path / "d.pptx"), render=True)["failures"]]
    assert [said(fill="yes"), said("layout"), said("master")] == [True] * 3
    assert [said(), said("large"), said("layout", hide=True), said(fill="none here")] == [False] * 4


# ---- a chat in the person's folder gets the office tools for a file it names, or one it has opened ------------------------------------
def _folder_chat(tmp_path, monkeypatch, files, text, code=False, before=()):
    from meshpool_harness.agent import core
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b"x")
    a = core.Agent(str(tmp_path), profile="code")
    monkeypatch.setattr(core.Agent, "_turn", lambda *x, **k: "")
    a.chat_mode = not code
    a.messages += list(before)
    a.send(text)
    return a


@pytest.mark.parametrize("files, text, code, on", [
    (["Hartley plan and hours.xlsx"], "in Hartley plan and hours, push the start back a week", False, True),
    (["Hartley plan and hours.xlsx"], "in Hartley plan and hours, push the start back a week", True, True),
    (["jobs/Hartley_plan-and hours.xlsx"], "push the start back a week in hartley plan and hours.", False, True),
    (["ساعات العمل.xlsx"], "غير البداية في ساعات العمل", False, True),
    (["Hartley plan and hours.xlsx"], "in the plan, push the start back a week", False, False),          # not before it was read
    (["Hartley plan and hours.xlsx"], "push the Hartley start back a week", False, False),
    (["2026.xlsx"], "what happened in 2026?", False, False),
    (["README.docx", "test.xlsx", "data.xlsx", "test data.xlsx"], "fix the README, the test and how test data is read", True, False)])
def test_the_whole_name_of_an_office_file_brings_the_office_tools(tmp_path, monkeypatch, files, text, code, on):
    assert bool(_folder_chat(tmp_path, monkeypatch, files, text, code).office_on) is on


@pytest.mark.parametrize("code, tool, on", [(False, "read_document", True), (True, "read_document", False), (False, "exec_command", False)])
def test_a_chat_that_opened_a_workbook_can_change_it(tmp_path, monkeypatch, code, tool, on):
    step = {"role": "assistant", "content": "", "tool_calls": [{"id": "r", "type": "function", "function": {
        "name": "mcp__meshpool-office__read_document" if tool == "read_document" else tool, "arguments": '{"path": "Costs.xlsx"}'}}]}
    a = _folder_chat(tmp_path, monkeypatch, ["Costs.xlsx"], "push the start back a week", code,
                     [{"role": "user", "content": "what is in it?"}, step, {"role": "tool", "tool_call_id": "r", "content": "5"}])

    class Servers:
        def schemas(self):
            return [{"type": "function", "function": {"name": "mcp__meshpool-office__" + n, "description": "", "parameters": {}}}
                    for n in ("read_document", "edit_office_file", "make_document")]

        map = {}

        def __getattr__(self, name):
            return lambda *a, **k: set()
    a.mcp = Servers()
    have = {t["function"]["name"].rsplit("__", 1)[-1] for t in a._tool_schemas()}
    assert ("edit_office_file" in have) is on and "make_document" not in have
