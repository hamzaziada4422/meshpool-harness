"""The figure book in use: a reference becomes the figure, a written figure finds its cell, a wrong one is a finding, and a file that used a figure
follows it. Companies are invented."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.sheets import book as B  # noqa: E402
from test_figure_book_0055 import save  # noqa: E402


def model(tmp_path, dscr=(1.31, 0.88), rate=0.08, equity=(412.6, 301.0)):
    def fmt(wb):
        for r in ("2", "3"):
            wb["Inputs"][f"C{r}"].number_format = "0.0%"
        wb["Inputs"]["C4"].number_format = '0.0"x"'
        for c in "CD":
            wb["Scenarios"][f"{c}4"].number_format = '0.00"x"'
        for c in "BCD":
            wb["Model"][f"{c}2"].number_format = "#,##0.0"
    return save(tmp_path, {
        "Inputs": [["Item", "Unit", "Value", "Type", "Source"], ["Interest rate", "%", rate, "Reported", "Term sheet"], ["Revenue growth", "%", 0.1, "Assumption", "Our view"],
                   ["DSCR covenant", "x", 1.2, "Assumption", "Not disclosed"]],
        "Model": [["$m", "2027", "2028", "2029"], ["Revenue", 1200, 1320, 1452], ["EBITDA", 360, 396, 435.6], ["Interest", 40, 36, 30]],
        "Scenarios": [["Item", "Unit", "Base", "Rents fall 30%"], ["Exit equity", "$m", *equity], ["Net debt", "$m", 500, 520], ["DSCR", "x", *dscr]]}, more=fmt)


@pytest.fixture
def book(tmp_path):
    return {"v": 1, "files": {}, "figures": B.build(model(tmp_path)), "used": []}


# ---- fill ----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said, want", [
    ("Exit equity is {{Scenarios!D2}}.", "Exit equity is 301.0."),
    ("Exit equity is ${{Exit equity | Rents fall 30%}}m.", "Exit equity is $301.0m."),
    ("{{ rents fall 30% | exit equity }} is left.", "301.0 is left."),                       # in either order
    ("DSCR falls to {{DSCR | Rents fall 30%}}, under {{DSCR covenant}}", "DSCR falls to 0.88x, under 1.2x"),
    ("at ${{Exit equity | Base}}m", "at $412.6m"), ("at {{Exit equity | Base}} million", "at 412.6 million"),       # the unit is the writer's, and a cell's own is not doubled
    ("{{Interest rate}}% a year", "8.0% a year"), ("of {{DSCR | Base}}x", "of 1.31x"),
    ("sales of {{Revenue | 2028}}", "sales of 1,320.0"), ("{{Revenue | FY28}}", "1,320.0"),
    ("nothing here", "nothing here"),
])
def test_a_reference_becomes_the_figure(book, said, want):
    out, used, unknown = B.fill(said, book)
    assert out == want and not unknown


def test_in_a_table_the_unit_the_header_gives_is_not_repeated(book):
    md = "| $m | Base | Rents fall 30% |\n|---|---|---|\n| Exit equity | {{Exit equity | Base}} | {{Scenarios!D2}} |\n| DSCR | {{Scenarios!C4}} | {{Scenarios!D4}} |"
    out, used, unknown = B.fill(md, book)
    assert "| Exit equity | 412.6 | 301.0 |" in out and "| DSCR | 1.31x | 0.88x |" in out and not unknown
    assert [u["id"] for u in used] == ["Scenarios!C2", "Scenarios!D2", "Scenarios!C4", "Scenarios!D4"]
    out, used, _ = B.fill("| | Base ($m) |\n|---|---|\n| Revenue | {{Revenue | 2027}} |\n\nRevenue is {{Revenue | 2027}}.", book)
    assert "| Revenue | 1,200.0 |" in out and ["bare" in u for u in used] == [False, True]          # the writer hears of the one without a unit


def test_an_unknown_or_unclear_name_comes_back_with_the_near_ones(book):
    out, used, unknown = B.fill("{{Exit equty | Rents fall 30%}} and {{DSCR}} and {{Scenarios!Z9}}", book)
    assert "{{Exit equty | Rents fall 30%}}" in out and not used
    a, b, c = unknown
    assert "Exit equity | Rents fall 30%" in a["near"][0]
    assert any("DSCR | Base" in n for n in b["near"]) and any("DSCR | Rents fall 30%" in n for n in b["near"])
    assert c["said"] == "Scenarios!Z9"


def test_a_field_of_the_persons_own_template_is_left_alone(book):
    out, used, unknown = B.fill("Dear {{client_name}},", book)
    assert out == "Dear {{client_name}}," and not unknown


# ---- find ----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said, near, want", [
    ("$412.6m", "Exit equity in the base case", "Scenarios!C2"), ("$0.41bn", "exit equity of the base case", "Scenarios!C2"), ("$413 million", "Exit equity, base", "Scenarios!C2"),
    ("0.88x", "The DSCR falls to 0.88x when rents fall 30%", "Scenarios!D4"), ("$1.2bn", "Revenue in 2027", "Model!B2"), ("1 320,0 M$", "Revenue 2028", "Model!C2"),
    ("$77m", "Exit equity", None), ("8%", "interest rate of 8%", "Inputs!C2"),
])
def test_a_written_figure_finds_its_cell(book, said, near, want):
    f = B.find(said, near, book)
    assert (f or {}).get("id") == want


# ---- check ---------------------------------------------------------------------------------------------------------------
def memo(tmp_path, *paras, table=None, name="Memo.docx") -> Path:
    d = Document()
    for t in paras:
        d.add_heading(t[2:], 1) if t.startswith("# ") else d.add_paragraph(t)
    if table:
        t = d.add_table(len(table), len(table[0]))
        for i, r in enumerate(table):
            for j, c in enumerate(r):
                t.cell(i, j).text = c
    d.save(tmp_path / name)
    return tmp_path / name


def faults(tmp_path, book, *paras, table=None, words=""):
    return B.check([memo(tmp_path, *paras, table=table)], book, words=words, root=tmp_path)


@pytest.mark.parametrize("text, rule, said, should", [
    ("Exit equity is $425m in the base case.", "figure", "$425m", "412.6"),
    ("Exit equity is $412.6m if rents fall 30%.", "case", "$412.6m", "301.0"),
    ("Revenue reaches $1,320m in 2029.", "case", "$1,320m", "1,452.0"),
    ("The platform has already saved clients $37.4m.", "figure", "$37.4m", ""),
    ("Exit equity is $425M in the base case.", "figure", "$425M", "412.6"),
    ("Exit equity is USD 0.45B in the base case.", "figure", "USD 0.45B", "412.6"),
])
def test_a_wrong_figure_is_a_finding(tmp_path, book, text, rule, said, should):
    got = faults(tmp_path, book, text)
    assert [(f["rule"], f["said"], f["should"]) for f in got] == [(rule, said, should)], got
    assert got[0]["file"] == "Memo.docx" and got[0]["scope"] == "content" and said in got[0]["message"] and should in got[0]["message"]


def test_a_wrong_cell_in_a_table_is_a_finding(tmp_path, book):
    got = faults(tmp_path, book, "Results", table=[["$m", "Base", "Rents fall 30%"], ["Exit equity", "412.6", "412.6"], ["Net debt", "500", "520"], ["DSCR", "1.31x", "0.88x"]])
    assert [(f["rule"], f["said"]) for f in got] == [("case", "412.6")] and "301.0" in got[0]["message"]


def test_an_assumption_told_as_a_fact(tmp_path, book):
    got = faults(tmp_path, book, "# DSCR stays above the 1.2x covenant")
    assert [f["rule"] for f in got] == ["assumed"] and "DSCR covenant" in got[0]["message"]
    assert not faults(tmp_path, book, "# DSCR stays above the 1.2x covenant we assume")
    assert not faults(tmp_path, book, "# DSCR stays above the 1.2x covenant", words="The DSCR covenant is 1.2x.")          # the person gave it


@pytest.mark.parametrize("text", [
    "Exit equity is $412.6M in the base case and USD 0.41B when rounded.", "Building 12B is let for 12M, tranche 2B is not drawn, and the 3M contract runs on.",
    "Exit equity is about $413m in the base case.", "Revenue is $1.2bn in 2027.", "Revenue is 1,200 in $m in 2027.", "Exit equity of $0.4bn in the base case.",       # rounding, scale
    "Interest over the three years adds up to $106m.", "Net debt rises by $20m when rents fall 30%.", "Revenue grows 21% from 2027 to 2029.",      # worked out from booked figures
    "Revenue grows 10% a year on our assumption.", "EBITDA margin is 30% in 2027.", "Interest and net debt come to $540m together in 2027.",
    "On 31 March 2027 the board meets for the 3rd time, see page 12.", "We spoke to 14 lenders in 3 rounds over 18 months.", "Phase 2 begins in Q3 2028, 5 years after the start.",
    "The fund invests $75m in the deal.", "Peers trade at 9.5x EBITDA (Source: Northlake Research, 2026).", "DSCR stays above 1.0x and 100% of the loan is repaid.",
    "Exit equity falls from $412.6m to $301.0m when rents fall 30%.", "Exit equity is $301.0m, against $412.6m in the base case.", "If rents fall 30%, DSCR is 0.88x.",
    "Rents fall 30% in the stress case.", "Net debt is 1.4x EBITDA in 2027.",
])
def test_no_false_alarm(tmp_path, book, text):
    assert not faults(tmp_path, book, text, words="We may put $75m into this.")


def test_no_book_no_findings(tmp_path):
    assert B.check([memo(tmp_path, "Sales were $37m.")], {"figures": []}, words="", root=tmp_path) == []


# ---- the files follow ------------------------------------------------------------------------------------------------------
@pytest.fixture
def chat(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    return tmp_path / "sessions" / "chat1", root


def made(chat, root, name, md, ref=True):
    book = B.load(chat)
    text, used, unknown = B.fill(md, book)
    assert not unknown
    p = memo(root, *text.split("\n"), name=name)
    B.record(chat, root, p, used)
    return p


def test_refresh_says_what_changed_and_the_memo_follows(chat, tmp_path):
    chat, root = chat
    model(root)
    assert B.refresh(chat, root) == [] and len(B.load(chat)["figures"]) > 10
    p = made(chat, root, "Memo.docx", "# Returns\nThe DSCR is {{DSCR | Base}} and {{DSCR | Rents fall 30%}} if rents fall 30%.\nThe interest rate is {{Interest rate}}, page 12 of 88.\nNet debt is {{Net debt | Base}}.")
    assert B.stale(chat) == []
    before = [x.text for x in Document(p).paragraphs]
    model(root, dscr=(1.27, 0.85), rate=0.09)
    got = B.sync(chat, root)
    assert {(c["id"], c["old"], c["new"]) for c in got["changes"]} == {("Inputs!C2", "8.0%", "9.0%"), ("Scenarios!C4", "1.31x", "1.27x"), ("Scenarios!D4", "0.88x", "0.85x")}
    after = [x.text for x in Document(p).paragraphs]
    assert after == [before[0], "The DSCR is 1.27x and 0.85x if rents fall 30%.", "The interest rate is 9.0%, page 12 of 88.", before[3]]
    assert got["filled"] == [p] and got["stale"] == [] and B.stale(chat) == []
    assert "\n" not in got["line"] and "1.31x to 1.27x" in got["line"] and "Memo.docx" in got["line"] and "8.0% to 9.0%" in got["line"]
    assert B.sync(chat, root)["line"] == ""                                        # said once


def test_a_file_without_references_is_marked_out_of_date_and_not_touched(chat):
    chat, root = chat
    model(root)
    B.refresh(chat, root)
    p = memo(root, "The DSCR is 1.31x in the base case.")
    B.record(chat, root, p)                                                          # nobody used a reference: matched by value
    was = p.read_bytes()
    model(root, dscr=(1.27, 0.85))
    got = B.sync(chat, root)
    assert got["filled"] == [] and got["stale"] == [p] == B.stale(chat) and p.read_bytes() == was
    assert "Memo.docx" in got["line"] and "Out of date: Memo.docx" in got["line"]
    model(root)                                                                       # the change is taken back
    B.sync(chat, root)
    assert B.stale(chat) == []


def test_a_row_put_in_between_moves_no_figure(chat):
    chat, root = chat
    m = model(root)
    B.refresh(chat, root)
    p = made(chat, root, "Memo.docx", "Net debt is ${{Net debt | Base}}m and the DSCR is {{DSCR | Base}}.")
    wb = load_workbook(m)
    wb["Scenarios"].insert_rows(3)
    wb["Scenarios"]["A3"], wb["Scenarios"]["B3"], wb["Scenarios"]["C3"], wb["Scenarios"]["D3"] = "Gross debt", "$m", 600, 620
    wb.save(m)
    got = B.sync(chat, root)
    assert got["changes"] == [] and got["filled"] == [] and B.stale(chat) == []
    assert "Net debt is $500m" in Document(p).paragraphs[0].text
    wb["Scenarios"]["C4"] = 480
    wb.save(m)
    B.sync(chat, root)
    assert "Net debt is $480m" in Document(p).paragraphs[0].text


def test_words_the_person_changed_stay(chat):
    chat, root = chat
    model(root)
    B.refresh(chat, root)
    p = made(chat, root, "Memo.docx", "First.\nThe DSCR is {{DSCR | Base}} in the base case.")
    d = Document(p)
    d.paragraphs[0].insert_paragraph_before("My own line, 1.31x as I like it.")
    d.save(p)
    model(root, dscr=(1.27, 0.85))
    B.sync(chat, root)
    assert [x.text for x in Document(p).paragraphs] == ["My own line, 1.31x as I like it.", "First.", "The DSCR is 1.27x in the base case."]


def test_a_deck_with_a_table_and_a_chart_follows(chat):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    chat, root = chat
    model(root)
    B.refresh(chat, root)
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "DSCR is 1.31x in the base case and 0.88x if rents fall 30%"
    t = s.shapes.add_table(2, 3, Inches(1), Inches(2), Inches(6), Inches(1)).table
    for i, r in enumerate([["", "Base", "Rents fall 30%"], ["DSCR", "1.31x", "0.88x"]]):
        for j, c in enumerate(r):
            t.cell(i, j).text = c
    cd = CategoryChartData()
    cd.categories = ["Base", "Rents fall 30%"]
    cd.add_series("DSCR", (1.31, 0.88))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(4), Inches(5), Inches(3), cd)
    p = root / "Deck.pptx"
    prs.save(p)
    book = B.load(chat)
    _, used, _ = B.fill("{{DSCR | Base}} {{DSCR | Rents fall 30%}}", book)
    B.record(chat, root, p, ids=[u["id"] for u in used])                               # an engine made it from these figures
    model(root, dscr=(1.27, 0.85))
    got = B.sync(chat, root)
    assert got["filled"] == [p], got
    s = Presentation(p).slides[0]
    assert s.shapes.title.text == "DSCR is 1.27x in the base case and 0.85x if rents fall 30%"
    tb = next(x for x in s.shapes if x.has_table).table
    assert [c.text for c in tb.rows[1].cells] == ["DSCR", "1.27x", "0.85x"]
    ch = next(x for x in s.shapes if x.has_chart).chart
    assert list(ch.plots[0].series[0].values) == [1.27, 0.85]


def test_two_workbooks_with_the_same_cell(chat):
    chat, root = chat
    model(root)
    save(root, {"Scenarios": [["$m", "Base"], ["Capex", 77], ["Tax", 5]]}, name="Other.xlsx")
    B.refresh(chat, root)
    book = B.load(chat)
    assert B.fill("{{[Other.xlsx]Scenarios!B2}}", book)[0] == "77"
    assert B.fill("{{Capex}}", book)[0] == "77" and B.fill("{{Scenarios!B2}}", book)[0] == "77"


def test_a_real_note_on_a_full_model_raises_nothing_and_a_wrong_figure_in_it_does(tmp_path):
    """The kit's own DCF, read as an equity analyst writes about it: other years, methods, a grid, a peer multiple with its source."""
    kit = Path(__file__).resolve().parents[1] / "engines/office_kits/excel/examples/Example_DCF.xlsx"
    book = {"figures": B.build(kit)}
    text = ["# Hold: the shares are worth EGP 10.86, 48% below the price",
            "Our DCF gives EGP 10.86 a share against a price of EGP 20.80, a downside of 47.8%. The exit multiple method gives EGP 14.69.",
            "Enterprise value is EGP 23.7bn and equity value EGP 22.6bn after net debt and other claims of EGP 1,066m. WACC is 23.9%, with a cost of equity of 24.7%.",
            "Revenue reaches EGP 30.5bn in FY2027, up from EGP 25bn in FY2026. At a WACC of 21.9% and growth of 9.0% the shares are worth EGP 12.63.",
            "Peers trade at 6.4x forward EBITDA according to Northlake Research. The stock closed on 24 December 2026."]
    assert faults(tmp_path, book, *text) == []
    got = faults(tmp_path, book, *[t.replace("23.9%", "22.4%").replace("EGP 30.5bn", "EGP 35.0bn") for t in text])
    assert [f["said"] for f in got] == ["22.4%", "EGP 35.0bn"] and "23.9%" in got[0]["message"]
