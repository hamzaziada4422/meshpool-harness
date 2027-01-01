"""A date the person gave is in the finished file as a real date, and the app said "A date in the file is not the one you
gave": only cells of text were read. Every form a file holds a date in is read, and a date is called wrong only when its own
label says that it is the one asked for. All names are invented."""
import datetime as dt
import re
import zipfile

import pytest
from openpyxl import Workbook
from openpyxl.utils.datetime import CALENDAR_MAC_1904

from engines.review import asked_for as A

ASK = "Build a cash plan in Excel. The project starts on 4 January 2027."
AR = "أعد خطة نقدية في إكسل. تاريخ البداية 4 يناير 2027"
START = dt.datetime(2027, 1, 4)
OTHER = "Nile Timber delivers the first load of wood on 11 January 2027"      # a right line, and the one that was held against the file


def _dates(path, ask=ASK):
    """What is asked about a workbook, which is never called wrong for a date, and what a Word or PowerPoint file is told."""
    fails = [x["message"] for x in A.check(path, ask) if x["rule"] == "asked:date"]
    if str(path).endswith(".xlsx"):
        assert not fails
        return [f"{x['at']}: {x['said']}" for x in A.other_dates(path, ask)]
    return fails


def _book(tmp_path, *rows, fmt="dd/mm/yyyy", epoch=None):
    wb = Workbook()
    if epoch:
        wb.epoch = epoch
    for r in rows:
        wb.active.append(r)
    for row in wb.active.iter_rows():
        for c in row:
            if isinstance(c.value, dt.datetime) or str(c.value).startswith("="):
                c.number_format = fmt
    wb.active.title = "Plan"
    wb.save(tmp_path / "plan.xlsx")
    return tmp_path / "plan.xlsx"


def _stored(path, **results):
    """The file as Excel leaves it: each formula with its result beside it."""
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    sheet = parts["xl/worksheets/sheet1.xml"].decode()
    for cell, v in results.items():
        sheet, n = re.subn(rf'(<c r="{cell}"[^>]*>)(<f>.*?</f>)<v\s*/>|(<c r="{cell}"[^>]*>)(<f>.*?</f>)<v></v>',
                           lambda m: f"{m[1] or m[3]}{m[2] or m[4]}<v>{v}</v>", sheet)
        assert n == 1, sheet
    parts["xl/worksheets/sheet1.xml"] = sheet.encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return path


# ---------- right files ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fmt", ["dd/mm/yyyy", "dd mmm", "mmm yyyy", "dddd", "[$-409]d\\-mmm\\-yy;@", "[$-2010000]yyyy/mm/dd;@", "d mmmm yyyy h:mm"])
@pytest.mark.parametrize("epoch", [None, CALENDAR_MAC_1904])
def test_a_real_date_is_read_however_it_is_shown(tmp_path, fmt, epoch):
    assert _dates(_book(tmp_path, ["Start date", START], ["Supplier", OTHER], fmt=fmt, epoch=epoch)) == []


def test_a_date_worked_out_by_a_formula_is_read(tmp_path):
    p = _book(tmp_path, ["Signed", dt.datetime(2026, 12, 28)], ["Start date", "=B1+7"], ["Supplier", OTHER])
    assert _dates(_stored(p, B2=46391)) == []


def test_a_date_no_program_has_worked_out_yet_is_not_said_to_be_missing(tmp_path):
    assert _dates(_book(tmp_path, ["Signed", dt.datetime(2026, 12, 28)], ["Start date", "=B1+7"], ["Supplier", OTHER])) == []


def test_one_week_of_a_column_is_the_date_asked(tmp_path):
    weeks = [[f"Week {i}", dt.datetime(2026, 12, 21) + dt.timedelta(7 * i)] for i in range(9)]
    assert _dates(_book(tmp_path, ["Week", "Week start"], *weeks, [OTHER], fmt="dd mmm")) == []


def test_a_date_far_down_a_long_sheet_is_read(tmp_path):
    days = [[dt.datetime(2019, 1, 1) + dt.timedelta(i)] for i in range(3000)]
    assert _dates(_book(tmp_path, [OTHER], ["Day"], *days)) == []


@pytest.mark.parametrize("ask", [ASK, AR])
@pytest.mark.parametrize("said", ["04-Jan-27", "Jan 4", "2027/01/04", "٤ يناير ٢٠٢٧", "٢٠٢٧/٠١/٠٤", "٤ كانون الثاني ٢٠٢٧"])
def test_a_date_written_as_text_is_read(tmp_path, ask, said):
    assert _dates(_book(tmp_path, ["Start date", said], ["Supplier", OTHER]), ask) == []


@pytest.mark.parametrize("ask", [ASK, AR])
def test_an_arabic_sheet_with_the_right_date_passes(tmp_path, ask):
    p = _book(tmp_path, ["تاريخ البداية", START], ["المورد", "يسلم مورد الخشب أول شحنة من البضاعة يوم ١١ يناير ٢٠٢٧"], fmt="[$-2010000]d mmmm yyyy;@")
    assert _dates(p, ask) == []


@pytest.mark.parametrize("rows", [
    [["Start date", START], ["Supplier delivery", dt.datetime(2027, 1, 11)]],
    [["Supplier delivery", dt.datetime(2027, 1, 11)]],                                   # the start is not in the file: no date is wrong
    [["Supplier", "Start date"], ["Nile Timber", dt.datetime(2027, 1, 11)]],
    [["Supplier", OTHER]],
    [["Task", "Start"], [None, dt.datetime(2027, 1, 11)], [None, dt.datetime(2027, 1, 18)]],
    [["Date", dt.datetime(2027, 1, 11)]], [["Prepared on", dt.datetime(2027, 1, 11)]],
], ids=["beside the start", "alone", "a supplier's own start", "in a sentence", "many starts", "only a date", "prepared"])
def test_a_date_that_is_another_one_is_not_called_wrong(tmp_path, rows):
    assert _dates(_book(tmp_path, *rows)) == []


def test_a_month_over_a_column_is_not_a_wrong_day(tmp_path):
    assert _dates(_book(tmp_path, ["Start"], [dt.datetime(2027, 1, 1)], fmt="mmm yyyy")) == []


def test_two_dates_asked_and_both_there(tmp_path):
    ask = "Make a plan: work starts on 4 January 2027 and the hall opens on 11 January 2027"
    assert _dates(_book(tmp_path, ["Start", START], ["Opening", dt.datetime(2027, 1, 11)]), ask) == []
    [m] = _dates(_book(tmp_path, ["Start", START], ["Opening", dt.datetime(2027, 1, 12)]), ask)
    assert m == "Plan!B2: it says 12 January 2027, and the request 11 January 2027, which the file never does"


# ---------- a file with really another date ------------------------------------------------------------------------------
@pytest.mark.parametrize("wrong, words", [
    (dt.datetime(2027, 1, 14), "14 January 2027"), (dt.datetime(2027, 2, 4), "4 February 2027"),
    (dt.datetime(2026, 1, 4), "4 January 2026"), (dt.datetime(2027, 4, 1), "1 April 2027")],
    ids=["day", "month", "year", "day and month changed over"])
@pytest.mark.parametrize("epoch", [None, CALENDAR_MAC_1904])
def test_a_start_date_that_is_wrong_is_told(tmp_path, wrong, words, epoch):
    p = _book(tmp_path, ["Item", "Value"], ["Project start", wrong], ["Supplier", OTHER], fmt="dd mmm", epoch=epoch)
    [m] = _dates(p)
    assert m.startswith(f"Plan!B2: it says {words}, and the request 4 January 2027")


def test_a_wrong_date_by_formula_in_arabic_or_as_text_is_told(tmp_path):
    p = _stored(_book(tmp_path, ["Signed", dt.datetime(2026, 12, 28)], ["Start date", "=B1+8"]), B2=46392)
    assert "Plan!B2: it says 5 January 2027" in _dates(p)[0]
    assert "Plan!B1: it says 14 January 2027" in _dates(_book(tmp_path, ["تاريخ البداية", dt.datetime(2027, 1, 14)]), AR)[0]
    assert "14 January 2027" in _dates(_book(tmp_path, ["Start date", "14 January 2027"]))[0]
    assert "14 January 2027" in _dates(_book(tmp_path, ["The project in Cairo starts on Thursday 14 January 2027"]))[0]


@pytest.mark.parametrize("ask, due", [
    ("Make a weekly cash forecast in Excel. Rent is due 6 March 2027. Banks are closed at weekends, so move a payment due on a weekend to the next working day.", dt.datetime(2027, 3, 8)),
    ("Make a tracker in Excel. The report was due 3 May 2027 and we agreed a week later.", dt.datetime(2027, 5, 10))], ids=["a Saturday", "agreed later"])
def test_a_right_date_that_was_moved_is_asked_about_and_is_no_fault(tmp_path, ask, due):
    """The model was told to put the first date back (review, 1 Jan 2027). Nobody can tell this from a slip by the labels, so the person is asked."""
    from meshpool_harness import office_finish as OF
    _book(tmp_path, ["Item", "Due"], ["Rent" if "Rent" in ask else "Report", due])
    got = OF.check_file(tmp_path, "plan.xlsx", render=False, request=ask, new=True)
    assert not [x for x in got["fails"] if x["rule"].startswith("asked:")], got["fails"]
    q = [x for x in got["tell"] if x["rule"] == "asked:other_date"]
    assert len(q) <= 1 and all(x["level"] == "question" and x["where"] == "Plan!B2" for x in q)


# ---------- Word and PowerPoint: a date outside the running text ----------------------------------------------------------
def _word(tmp_path, where):
    from docx import Document
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    d = Document()
    d.add_paragraph("The first load of wood from Nile Timber arrives on 11 January 2027.")
    if where == "header":
        d.sections[0].header.paragraphs[0].text = "Project start: 4 January 2027"
    elif where == "date field":
        d.element.body.insert(0, parse_xml(f"<w:sdt {nsdecls('w')}><w:sdtContent><w:p><w:r><w:t>Start: 4 Jan</w:t></w:r><w:r><w:t>uary 2027</w:t></w:r>"
                                           "</w:p></w:sdtContent></w:sdt>"))
    d.save(tmp_path / "plan.docx")
    return tmp_path / "plan.docx"


def test_a_date_in_the_header_or_a_date_field_of_a_word_file_is_read(tmp_path):
    ask = ASK.replace("in Excel", "in Word")
    assert _dates(_word(tmp_path, "header"), ask) == [] == _dates(_word(tmp_path, "date field"), ask)
    assert len(_dates(_word(tmp_path, "nowhere"), ask)) == 1


@pytest.mark.parametrize("where", ["group", "chart", "nowhere"])
def test_a_date_in_a_group_or_on_a_chart_of_a_deck_is_read(tmp_path, where):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    at = (0, 0, Inches(4), Inches(2))
    s.shapes.add_textbox(*at).text_frame.text = "The first load of wood from Nile Timber arrives on 11 January 2027"
    if where == "group":
        s.shapes.add_group_shape().shapes.add_textbox(*at).text_frame.text = "Start 4 January 2027"
    elif where == "chart":
        data = CategoryChartData()
        data.categories = [dt.date(2027, 1, 4), dt.date(2027, 2, 1)]
        data.add_series("Cash", (5, 6))
        s.shapes.add_chart(XL_CHART_TYPE.LINE, *at, data)
    prs.save(tmp_path / "plan.pptx")
    assert len(_dates(tmp_path / "plan.pptx", ASK.replace("in Excel", "as slides"))) == (where == "nowhere")


def test_a_formula_that_shows_nothing_does_not_hide_a_wrong_date(tmp_path):
    p = _stored(_book(tmp_path, ["Start date", dt.datetime(2027, 1, 14)], ["Paid on", '=IF(C2>0,C2,"")']), B2="")
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].replace(b'<c r="B2"', b'<c t="str" r="B2"')
    with zipfile.ZipFile(p, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    assert "Plan!B1: it says 14 January 2027" in _dates(p)[0]
