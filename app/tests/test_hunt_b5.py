"""Faults the standing hunt found, round 5: each test does what the person did."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from meshpool_harness import pdfpages as PP
from meshpool_harness import scanread as SR
from meshpool_harness import visionread as VR

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def _own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")


# ---- a scan that was read once ---------------------------------------------------------------------------------------------
def _page(rows, second=None, kind="") -> SR.PageData:
    def d(rr):
        return {"title": "", "columns": ["Reading"], "rows": [{"label": n, "values": [v]} for n, v in rr]}
    p = SR.build_page(0, d(rows), d(second) if second else None)
    p.method, p.kind = "ocr+vision" if second else "vision", kind or p.kind
    SR.resolve([p])
    return p


METERS = [("Block A", "8,750"), ("Block B", "9,020"), ("Block C", "1,310")]


@pytest.mark.parametrize("rows", [
    METERS,
    [("المبنى أ", "٨٬٧٥٠"), ("المبنى ب", "٩٬٠٢٠"), ("المبنى ج", "١٬٣١٠")],
    [("Lundi", "1"), ("Mardi", "2"), ("Mercredi", "3")],                         # 3 = 1 + 2 is no total
    [*METERS, ("Total", "19,800")],                                             # a total that doesn't add up proves nothing
])
def test_one_reading_without_a_proof_is_not_said_to_check(rows):
    said = SR.summarize(_page(rows))
    assert "numbers check" not in said and said.endswith("read once, not confirmed by a sum that meshpool checked")


@pytest.mark.parametrize("page", [
    _page([*METERS, ("Total", "19,080")]),
    _page([("المبنى أ", "٨٬٧٥٠"), ("المبنى ب", "٩٬٠٢٠"), ("الاجمالي", "١٧٬٧٧٠")]),
    _page([*METERS, ("Zusammen", "19,080")]),                                   # a sum is a sum, whatever it is called
    _page([("Sales", "1,284,560"), ("Cost of sales", "(742,310)"), ("Gross profit", "542,251")], kind="pl"),     # rounded
    _page(METERS, second=METERS),
])
def test_numbers_a_total_or_a_second_reading_proves_keep_the_mark(page):
    assert SR.summarize(page).endswith("all numbers check")


def test_a_page_whose_rows_add_up_across_is_not_said_to_prove_nothing():
    rows = [["Rent", "1,200", "1,210", "1,220", "1,230", "4,860"], ["Other", "300", "310", "320", "330", "1,260"]]
    p = SR.build_page(0, {"title": "", "columns": ["Q1", "Q2", "Q3", "Q4", "Year"], "rows": [{"label": n, "values": v} for n, *v in rows]}, None)
    p.method = "vision"
    SR.resolve([p])
    assert SR.summarize(p).endswith("read once, not confirmed by a sum that meshpool checked")      # only what was done is said


def test_numbers_beside_a_total_that_it_does_not_prove_are_counted():
    p = _page([*METERS, ("Total", "19,080"), ("Keys handed out", "412"), ("Visits", "97")])
    assert SR.summarize(p).endswith("2 of 6 numbers read once, not confirmed by a sum that meshpool checked")


@pytest.mark.parametrize("rows,line", [
    (METERS, "meshpool read 1 scanned page; read once, not confirmed by a sum that meshpool checked."),
    ([*METERS, ("Total", "19,080")], "meshpool read 1 scanned page and checked the numbers."),
])
def test_the_line_above_a_scan_says_what_was_proved(tmp_path, monkeypatch, rows, line):
    from PIL import Image
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MH_SCAN_LOCAL", "0")
    asked = []

    def transport(body):                        # the page is read; a closer look gives nothing
        asked.append(body)
        reply = {"title": "Meter readings", "columns": ["Reading"], "rows": [{"label": n, "values": [v]} for n, v in rows]} if len(asked) == 1 else {"rows": []}
        return {"choices": [{"message": {"content": json.dumps(reply)}}]}
    VR.set_transport(transport)
    try:
        Image.new("RGB", (1240, 1754), "white").save(tmp_path / "Meters scan.pdf")
        infos = PP.classify(str(tmp_path / "Meters scan.pdf"), None)
        for i in infos:
            monkeypatch.setattr(type(i), "needs_reading", True, raising=False)
        doc = SR.read_pdf(tmp_path / "Meters scan.pdf", infos=infos)
    finally:
        VR.set_transport(None)
    assert line in doc.notes, (doc.notes, doc.markdown_for(0))


# ---- typed totals under years written as numbers ---------------------------------------------------------------------------
def _totals(tmp_path, *rows, fmt: str = ""):
    from openpyxl import Workbook

    from engines.review import asked_for as AF
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    for r in wb.active.iter_rows() if fmt else ():
        for c in r:
            c.number_format = fmt
    wb.active.title = "Plan"
    wb.save(tmp_path / "plan.xlsx")
    return [x["message"] for x in AF._book_totals(tmp_path / "plan.xlsx")]


NORTH, SOUTH, TOTAL = ["North", 100, 110, 120], ["South", 80, 85, 90], ["Total", 180, 195, 210]


@pytest.mark.parametrize("rows", [
    [["USD", 2026, 2027, 2028], NORTH, SOUTH, TOTAL],
    [["EUR", 2028, 2027, 2026], NORTH, SOUTH, TOTAL],
    [["Plan for the board"], [None, 2026, 2027, 2028], NORTH, SOUTH, ["الإجمالي", 180, 195, 210]],
    [["USD", 2026], NORTH[:2], SOUTH[:2], TOTAL[:2]],                                           # one year
    [[None, "Actual", "Actual", "Budget"], ["USD", 2026, 2027, 2028], NORTH, SOUTH, TOTAL],     # words over the years
    [[None, "Budget"], [None, 2026], NORTH[:2], SOUTH[:2], TOTAL[:2]],
    [["USD", 2026, 2026, 2027], NORTH, SOUTH, TOTAL],                                           # two halves of one year
    [["Month", 1, 2, 3], NORTH, SOUTH, TOTAL],
    [["Item", "Amount"], ["Rent", 2026], ["Food", 300], ["Total", 2326]],
    [["USD", 2026, 2027, 2028], ["Months", 12, 12, 12], NORTH, SOUTH, TOTAL],                   # a second row that is no line
    [["USD", 2026, 2027, 2028], ["Days", 365, 365, 366], NORTH, SOUTH, TOTAL],
    [["USD", 2026, 2027, 2028], [None, 1, 2, 3], NORTH, SOUTH, TOTAL],
    [["USD", "FY26", "FY27", "FY28"], ["Days", 365, 365, 366], ["Shops", 4, 4, 5], NORTH, SOUTH, TOTAL],
    [["USD", 2026, 2028, 2027], NORTH, SOUTH, TOTAL],
    [["Store", 101, 102, 105], NORTH, SOUTH, TOTAL],
    [["Account", 4000, 4100, 4200], NORTH, SOUTH, TOTAL],
    [["Week", 10, 20, 30], NORTH, SOUTH, TOTAL],
    [["USD", "Leeds", "York", "Bath"], ["Store", 101, 102, 105], NORTH, SOUTH, TOTAL],
    [["Days", "FY26"], ["Open", 365], ["North", 100], ["Total", 100]],                          # one line under it
])
def test_a_right_total_under_a_heading_in_numbers_is_not_called_wrong(tmp_path, rows):
    assert _totals(tmp_path, *rows) == []


def test_a_wrong_total_under_years_is_not_told_with_the_years_in_the_sum(tmp_path):
    assert _totals(tmp_path, ["USD", 2026, 2027, 2028], NORTH, SOUTH, ["Total", 180, 205, 210]) == []       # which rows are lines is not certain
    said = _totals(tmp_path, ["USD", "2026", "2027", "2028"], NORTH, SOUTH, ["Total", 180, 205, 210])       # here it is
    assert len(said) == 1 and "Plan!C4 is 205" in said[0] and "add up to 195." in said[0]


@pytest.mark.parametrize("rows,fmt,adds", [
    ([["Item", "Amount"], ["Rent", 2026], ["Food", 300], ["Gas", 100], ["Total", 400]], "#,##0", "2,426"),     # the first line left out
    ([["Item", "May", "June"], ["Rent", 2010, 1990], ["Food", 300, 310], ["Total", 2310, 2500]], "", "2,300"),
    ([["Rent", 2010, 2011], ["Food", 300, 310], ["Gas", 10, 10], ["Total", 2320, 2500]], "#,##0", "2,331"),      # no heading, but written as amounts
])
def test_amounts_near_two_thousand_are_not_taken_for_years(tmp_path, rows, fmt, adds):
    said = _totals(tmp_path, *rows, fmt=fmt)
    assert len(said) == 1 and f"add up to {adds}." in said[0]


@pytest.mark.parametrize("total,wrong", [("180", False), ("205", True)])
def test_a_second_heading_row_in_a_word_table_is_no_line(tmp_path, total, wrong):
    import docx

    from engines.review import asked_for as AF
    d = docx.Document()
    rows = [("USD", "FY26"), ("Months", "12"), ("North", "100"), ("South", "80"), ("Total", total)]
    t = d.add_table(rows=len(rows), cols=2)
    for r, x in zip(t.rows, rows):
        r.cells[0].text, r.cells[1].text = x
    d.save(tmp_path / "plan.docx")
    assert bool(AF.table_totals(tmp_path / "plan.docx")) is wrong


# ---- what was said and remembered before --------------------------------------------------------------------------------------
@pytest.fixture
def chats(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    from meshpool_harness.ui import agent_api
    for mod in (core, agent_api):
        monkeypatch.setattr(mod, "SESSIONS", tmp_path / "sessions")
    agent_api.list_dirty()

    def make(sid, title, *said):
        d = tmp_path / "sessions" / sid
        d.mkdir(parents=True)
        (d / "session.json").write_text(json.dumps({"id": sid, "updated": 1795785401, "workdir": "/home/u/Lettings", "title": title, "messages": [
            {"role": "system", "content": "x"}, *({"role": "user" if i % 2 == 0 else "assistant", "content": t} for i, t in enumerate(said))]}))
        return sid
    yield make
    agent_api.list_dirty()


def test_the_chat_that_asks_does_not_push_the_one_it_looks_for_out_of_the_list(chats):
    from meshpool_harness import assistant as AS
    chats("20261127-131641-cce1", "Arrears", "flat 27 rang, they owe 1,350 and can pay in two halves", "I noted that flat 27 pays in two halves.")
    me = chats("20261128-091500-cce2", "Letter that confirms the phone call",
               "write the letter to flat 27 that confirms what he told me on the phone")
    for q in ("flat 27 phone", "flat 27 letter confirms"):
        said = AS.search_chats(q, this_chat=me)
        assert "two halves" in said and "Letter that confirms" not in said, said


def _tool(monkeypatch, name: str, root="", **args) -> str:
    """A memory tool as the model calls it from a chat that works in `root`."""
    from meshpool_harness.agent import assistant_mcp_server as M
    monkeypatch.setenv("MESHPOOL_PROJECT", str(root))
    return M.TOOLS[name].fn(**args)


@pytest.mark.parametrize("old,new,other", [
    ("Flat 27 will pay in two halves, on 15 January and 15 February 2027", "Flat 27 pays everything on 15 January 2027, not in halves",
     "The user prefers short letters without bullet points"),
    ("الشقة ٢٧ ستدفع على دفعتين في 15 يناير و15 فبراير", "شقة 27 ستدفع المبلغ كله في 15 يناير", "المستخدم يفضل الرسائل القصيرة"),
    ("L'appartement 27 paiera en deux fois", "L’appartement 27 paie tout le 15 janvier", "Préfère des réponses courtes"),
])
def test_a_corrected_fact_names_the_line_it_stands_beside(monkeypatch, old, new, other):
    from meshpool_harness import assistant as AS
    for x in (other, old):
        AS.remember(x)
    said = _tool(monkeypatch, "memory_save", fact=new)
    assert said.startswith("Saved to memory.") and f"- {old}" in said and "memory_forget" in said and other not in said, said
    assert old in AS.memory()                    # nothing goes by itself


def test_a_fact_about_something_else_is_only_saved(monkeypatch):
    from meshpool_harness import assistant as AS
    AS.remember("The user's company is a letting agency in Leeds")
    assert _tool(monkeypatch, "memory_save", fact="Flat 27 pays everything on 15 January 2027") == "Saved to memory."
    assert _tool(monkeypatch, "memory_save", fact="Flat 27 pays everything on 15 January 2027") == "Already in memory."


def test_what_was_remembered_for_a_project_is_seen_and_forgotten_in_its_chats(monkeypatch):
    from meshpool_harness import assistant as AS
    from meshpool_harness import project_store as PS
    block, other = PS.create("Block C")["id"], PS.create("Block D")["id"]
    mine, theirs = PS.new_scratch(block), PS.new_scratch(other)
    line = "The surveyor is Ms Lisle, 0555 0199"
    AS.remember("The user manages flats in Leeds")
    _tool(monkeypatch, "project_note", mine, note=line)
    assert line in _tool(monkeypatch, "memory_view", mine) and "flats in Leeds" in _tool(monkeypatch, "memory_view", mine)
    assert "Lisle" not in _tool(monkeypatch, "memory_view", theirs) + _tool(monkeypatch, "memory_view")
    assert _tool(monkeypatch, "memory_forget", theirs, text=line) == "Nothing in memory matched that." and "Lisle" in PS.memory(block)
    near = _tool(monkeypatch, "project_note", mine, note="The surveyor is Mr Boyd, 0555 0142")
    assert f"- {line}" in near
    assert line in _tool(monkeypatch, "memory_forget", mine, text=line) and "Lisle" not in PS.memory(block) and "Boyd" in PS.memory(block)


def test_a_note_for_a_folder_without_a_project_is_seen_and_forgotten_there(tmp_path, monkeypatch):
    (tmp_path / "repo").mkdir()
    _tool(monkeypatch, "project_note", tmp_path / "repo", note="Run the tests with make test")
    assert "make test" in _tool(monkeypatch, "memory_view", tmp_path / "repo")
    assert "Removed 1" in _tool(monkeypatch, "memory_forget", tmp_path / "repo", text="Run the tests with make test")
    assert _tool(monkeypatch, "memory_view", tmp_path / "repo") == "Memory is empty."


@pytest.mark.parametrize("asked", ["The surveyor is Ms Lisle, 0555 0199", "surveyor is ms lisle"])
def test_the_card_before_forgetting_shows_the_sentence_that_goes(monkeypatch, asked):
    from meshpool_harness import project_store as PS
    from meshpool_harness.agent import core
    root, cards = PS.new_scratch(PS.create("Block C")["id"]), []
    _tool(monkeypatch, "project_note", root, note="The surveyor is Ms Lisle, 0555 0199")
    a = core.Agent(root, mode="ask", emit=lambda e: None,
                   approve=lambda kind, title, detail, *x, **k: cards.append((title, detail)) or ("no", ""))
    a._permit("mcp__meshpool-assistant__memory_forget", {"text": asked})
    assert cards == [("Forget a saved memory?", "The surveyor is Ms Lisle, 0555 0199")]


# ---- a PDF and the file it was made from ---------------------------------------------------------------------------------------
def _printed(path: Path, *lines: str) -> Path:
    import os
    import time

    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    for i, x in enumerate(lines):
        c.drawString(60, 780 - 18 * i, x)
    c.save()
    os.utime(path, (time.time() - 60,) * 2)               # the workbook or document is saved a minute after it
    return path


def _plan(path: Path, north=1100.5, **more) -> None:
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = "Plan"
    for r in (["USD", 2026, "Share"], ["North", north, 0.125], ["South", 80, -0.0712], ["Total", north + 80, 1 / 3]):
        wb.active.append(r)
    for r in (2, 3, 4):
        wb.active[f"B{r}"].number_format, wb.active[f"C{r}"].number_format = '#,##0.00;(#,##0.00)', "0.0%"
    for name, state in more.items():                      # a sheet that was not printed, and a hidden one
        wb.create_sheet(name).append(["Assumption", 7.25])
        wb[name].sheet_state = state
    wb.save(path)


PLAN = ("USD 2026 Share", "North 1,100.50 12.5%", "South 80.00 -7.1%", "Total 1,180.50 33.3%")


def _stale(tmp_path) -> list:
    from meshpool_harness import figures_match as FM
    return [x for r in FM.stale_pdfs([tmp_path / "x.pdf"]) for x in r["off"]]


@pytest.mark.parametrize("more", [{}, {"Workings": "visible", "Old": "hidden"}])
def test_a_pdf_with_every_figure_of_a_workbook_saved_again_is_not_out_of_date(tmp_path, more):
    _printed(tmp_path / "x.pdf", *PLAN)
    _plan(tmp_path / "x.xlsx", **more)
    assert _stale(tmp_path) == []


ASK = ["x.xlsx was saved after x.pdf was made. If its figures changed, make the PDF again."]


def test_a_figure_changed_after_the_pdf_was_made_is_asked_about(tmp_path):
    _printed(tmp_path / "x.pdf", *PLAN)
    _plan(tmp_path / "x.xlsx", north=1300)
    assert _stale(tmp_path) == ASK


H, RENT, WAGES = ["", "Jan", "Feb", "Mar"], ["Rent", 1200, 1210, 1220], ["Wages", 5300, 5310, 5320]


@pytest.mark.parametrize("sheets,fmt,lines,want", [
    # one sheet of two with the same words was printed: which one can't be known, and no figure is called missing
    ({"Base": [H, RENT, ["Power", 410, 420, 430]], "Downside": [H, RENT, ["Power", 455, 466, 477]]}, "#,##0",
     ["Jan Feb Mar", "Rent 1,200 1,210 1,220", "Power 455 466 477"], ASK),
    ({"Summary": [["", "Total"], ["Rent", 3630], ["Wages", 15930]], "Detail": [[*H, "Total"], [*RENT, 3630], [*WAGES, 15930]]}, "#,##0",
     ["Jan Feb Mar Total", "Rent 1,200 1,210 1,220 3,630", "Wages 5,300 5,310 5,320 15,930"], ASK),
    ({"Plan": [H, ["Rent", 1200000, 1210, 532]]}, '[>=1000000]0.0,,"M";[>=1000]0.0,"K";0', ["Jan Feb Mar", "Rent 1.2M 1.2K 532"], ASK),
    # the same figures, written as the format says
    ({"Plan": [H, ["Rent", 1234.5, 2.5, 1.5], ["Wages", -0.4, 2.5, 3.5]]}, "#,##0", ["Jan Feb Mar", "Rent 1,235 3 2", "Wages 0 3 4"], []),
    ({"Plan": [["Name", "Tel"], ["Ann", 5550199], ["Bob", 5550142]]}, "000\\-0000", ["Name Tel", "Ann 555-0199", "Bob 555-0142"], []),
    ({"Plan": [["", "Jan", "Feb"], ["Rent", 1200, 0], ["Wages", 0, 5310]]}, "#,##0", ["Jan Feb", "Rent 1,200", "Wages 5,310"], []),      # zeros not shown
], ids=["scenarios", "summary first", "conditions", "halves", "phone", "no zeros"])
def test_a_right_workbook_saved_again_never_has_a_figure_called_missing(tmp_path, sheets, fmt, lines, want):
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        ws.sheet_view.showZeros = not any(0 in r for r in rows)
        for r in rows:
            ws.append(r)
        for c in (c for r in ws.iter_rows() for c in r if isinstance(c.value, (int, float))):
            c.number_format = fmt
    _printed(tmp_path / "x.pdf", *lines)
    wb.save(tmp_path / "x.xlsx")
    assert _stale(tmp_path) == want


@pytest.mark.parametrize("lines", [(), ("USD 2026 Share", "North ### 12.5%", "South 80.00 -7.1%", "Total ### 33.3%"), ("Minutes of the board",)])
def test_a_pdf_that_cannot_be_compared_is_said_as_that(tmp_path, lines):
    _printed(tmp_path / "x.pdf", *lines)
    _plan(tmp_path / "x.xlsx")
    assert _stale(tmp_path) == ASK


@pytest.mark.parametrize("amount,want", [("2,462.75", ""), ("2,642.75", "x.docx was saved after x.pdf was made. If its figures changed, make the PDF again.")])
def test_a_document_saved_again_is_held_against_its_pdf(tmp_path, amount, want):
    import docx
    d = docx.Document()
    d.add_paragraph(f"Total billed: ${amount}, due on 14 March 2027. The counter-proposal stands.")
    d.sections[0].footer.paragraphs[0].text = "Page 1 of 1"
    _printed(tmp_path / "x.pdf", "Total billed: $2,462.75, due on 14", "March 2027. The counter-", "proposal stands.", "Page 1 of 1")
    d.save(tmp_path / "x.docx")
    assert "; ".join(_stale(tmp_path)) == want


@pytest.mark.parametrize("amount", ["1\u202f284\u202f560 €", "1 284 560 €", "37,037,034"])
def test_a_figure_in_groups_and_a_date_field_are_read_as_the_page_shows_them(tmp_path, amount):
    import docx
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    d = docx.Document()
    d.add_paragraph(f"Montant total {amount}")
    p = d.add_paragraph("Printed on ")
    for kind in ("begin", "separate", "", "end"):
        r = p.add_run("" if kind else "14 November 2026")
        if kind:
            mark = OxmlElement("w:fldChar")
            mark.set(qn("w:fldCharType"), kind)
            r._r.append(mark)
    _printed(tmp_path / "x.pdf", "Montant total", *(["1284560 €"] if "284" in amount else ["37,037,", "034"]), "Printed on 1 January 2027")
    d.save(tmp_path / "x.docx")
    assert _stale(tmp_path) == []


# ---- what was taken out of the document after its PDF was made ------------------------------------------------------------------
PLAN_MD = {"en": "# Annual plan\n\n[TOC]\n\n## Market\n\nRevenue grew 12.5% to 1,284.50 in 2026.[^1]\n\n1. First step\n2. Second step\n\n- One more\n\n"
                 "## Costs\n\n| Item | Cost |\n|---|---|\n| Rent | 1,200.00 |\n| Discount | -96.00 |\n| Total | 1,104.00 |\n\n"
                 "Free delivery if paid by 5 January.\n\n[^1]: The annual report of 2026.\n",
           "ar": "# عرض سعر\n\n[TOC]\n\n## الأسعار\n\nالإيجار زاد إلى 1,284.50 في ٢٠٢٦.[^1]\n\n1. التوصيل مجاني\n2. الدفع خلال شهر\n\n- الضمان سنة\n\n"
                 "## التكاليف\n\n| البند | المبلغ |\n|---|---|\n| إيجار | 1,200.00 |\n| خصم | 96.00 |\n| الإجمالي | 1,104.00 |\n\n"
                 "توصيل مجاني عند السداد قبل ٥ يناير.\n\n[^1]: التقرير السنوي.\n"}


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_what_was_taken_out_of_a_document_after_its_pdf_is_asked_about(tmp_path, monkeypatch, lang):
    import os
    import time

    import docx
    from meshpool_harness import figures_match as FM
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.chdir(tmp_path)
    for make, name in ((OM.make_pdf, "x.pdf"), (OM.make_document, "x.docx")):
        assert not make(PLAN_MD[lang], name)[1]
    word = tmp_path / "x.docx"
    os.utime(tmp_path / "x.pdf", (time.time() - 60,) * 2)
    assert _stale(tmp_path) == []                         # a contents list, a note, numbers of a list: only saved again
    for what in (lambda d: d.tables[0].rows[2]._tr, lambda d: d.paragraphs[-1]._p, lambda d: d.tables[0].cell(2, 1).paragraphs[0]._p.r_lst[0]):
        d = docx.Document(word)
        gone = what(d)
        gone.getparent().remove(gone)
        d.save(tmp_path / "y.docx")
        (tmp_path / "y.pdf").write_bytes((tmp_path / "x.pdf").read_bytes())
        os.utime(tmp_path / "y.pdf", (time.time() - 60,) * 2)
        assert "y.docx was saved after y.pdf was made" in str(FM.stale_pdfs([tmp_path / "y.pdf"]))


@pytest.mark.parametrize("promise", [True, False])
def test_headers_page_numbers_and_the_date_of_the_page_are_no_change(tmp_path, promise):
    import docx
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    d = docx.Document()
    d.sections[0].header.paragraphs[0].text = "Nile Ceramics trading"
    foot = d.sections[0].footer.paragraphs[0]
    for code, now in (("PAGE", "1"), ("NUMPAGES", "1"), ('DATE \\@ "d MMMM yyyy"', "14 November 2026")):
        foot.add_run(" of " if code == "NUMPAGES" else "Page " if code == "PAGE" else " ")
        foot._p.append(parse_xml(f"<w:fldSimple {nsdecls('w')} w:instr='{code}'><w:r><w:t>{now}</w:t></w:r></w:fldSimple>"))
    t = d.add_table(rows=3, cols=2)
    for row, vals in zip(t.rows, (("Internationalisation", "Amount"), ("Trays", "3,920.00"), ("Total", "3,920.00"))):
        for cell, v in zip(row.cells, vals):
            cell.text = v
    t.rows[0]._tr.get_or_add_trPr().append(parse_xml(f"<w:tblHeader {nsdecls('w')}/>"))
    if promise:
        d.add_paragraph("Free delivery until 5 January.")
    top, foot = ["Nile Ceramics trading", "Internationalisation Amount"], "Page {} of 2 1 January 2027"
    _printed(tmp_path / "x.pdf", *top, "Trays 3,920.00", foot.format(1), *top, "Total 3,920.00", "Free delivery until 5 January.", foot.format(2))
    d.save(tmp_path / "x.docx")
    assert bool(_stale(tmp_path)) is not promise


@pytest.mark.parametrize("gone", [None, 1, 2])
def test_a_deck_with_a_chart_saved_again_is_no_change_and_a_line_taken_out_is(tmp_path, gone):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = "Sales"
    s.placeholders[1].text = "Growth of 12.5%\nDiscount for shops\n596.00 a tray"
    data = CategoryChartData(number_format="#,##0")
    data.categories = ["January", "February"]
    data.add_series("Cairo", (1234, 1810.6))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(4), Inches(6), Inches(3), data)
    if gone:
        line = s.placeholders[1].text_frame.paragraphs[gone]._p
        line.getparent().remove(line)
    _printed(tmp_path / "x.pdf", "Sales", "Growth of 12.5%", "Discount for shops", "596.00 a tray", "January February", "0", "500", "1,000", "1,500", "2,000",
             "1,234", "1,811", "Cairo", "1")
    p.save(tmp_path / "x.pptx")
    assert bool(_stale(tmp_path)) is bool(gone)


@pytest.mark.parametrize("price", ["١٫٥", "١٬٠٠٠", "١٢٬٥٠٠٫٧٥", "۱٬۲۰۰٫۵", "1,250.50"])
@pytest.mark.parametrize("line,rtl", [("السعر {} جنيه", True), ("{}", True), ("Price {} today", False), ("iPhone {} جديد", True), ("({})", True)])
def test_an_arabic_price_keeps_its_order_on_a_page(price, line, rtl):
    from meshpool_harness import rtl as R
    shown = [(c, i) for c, i in R.visual_from(line.format(price), rtl) if c in price]
    assert "".join(c for c, _ in shown).strip() == price
