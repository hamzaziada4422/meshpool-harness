"""Focused tests for the thousands-mark vote, the year-heading alignment, statements found by their lines, costs printed
positive, unlabeled subtotals, nested subtotals, and the formulas written for them. No model is called."""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import pdfpages as PP, scanread as SR  # noqa: E402
from engines.sheets import scanned as SN, statement_checks as SC  # noqa: E402


def _cell(**reads):
    c = SR.Cell(reads=dict(reads))
    SR._set_status(c)
    return c


def _page(rows, columns=("2025", "2024"), kind="pl"):
    p = SR.PageData(index=0, kind=kind, columns=list(columns))
    for label, vals in rows:
        cells = []
        for v in vals:
            c = SR.Cell(reads={"vision": v} if v else {})
            SR._set_status(c)
            cells.append(c)
        p.rows.append(SR.RowData(label, cells))
    return p


# ---- the thousands-mark vote -------------------------------------------------------------------------------------------
def test_grouping_kinds():
    assert SR._grouping("185,400") == "marked"
    assert SR._grouping("185400") == "bare"
    assert SR._grouping("1854,00") == "bare"
    assert SR._grouping("185") == ""
    assert SR._grouping("12.5") == ""


def test_a_reading_that_lost_the_marks_does_not_outvote_the_ones_that_kept_them():
    c = SR.Cell(reads={"vision": "6185000", "vision2": "6185000", "vision3": "6185000", "vision4": "618,500", "vision5": "618,500"},
                marked_col=True)
    assert list(SR._live_reads(c).values()) == ["618,500", "618,500"]
    SR._set_status(c)
    assert SR._norm(c.pick) == SR._norm("618,500")


def test_a_bare_reading_counts_when_a_marked_one_gives_the_same_number():
    c = SR.Cell(reads={"vision": "618500", "vision4": "618,500"}, marked_col=True)
    assert len(SR._live_reads(c)) == 2


def test_a_column_whose_grouping_is_disputed_is_not_confident_on_one_kind_of_look():
    rows = [("a", ["1,000", "2,000"]), ("b", ["3,000", "4,000"]), ("c", ["5,000", "6,000"])]
    p = _page(rows)
    for r in p.rows:
        r.cells[0].reads["local"] = r.cells[0].reads["vision"]            # two kinds of look keep the marks
        r.cells[1].reads["vision2"] = r.cells[1].reads["vision"].replace(",", "")   # a band read lost them
    p.rows[0].cells[0].reads["vision2"] = "1000"
    SR._grouping_pass([p])
    assert p.rows[0].cells[0].marked_col
    assert p.rows[0].cells[0].disputed
    for r in p.rows:
        SR._set_status(r.cells[0])
    SR._hold_disputed([p])
    assert all(r.cells[0].status in ("agree", "unsure") for r in p.rows)


def test_three_to_two_split_between_digit_slips_is_unsure():
    c = _cell(vision="8 255 164", vision2="8 255 164", vision3="8 255 164", vision4="8 257 164", vision5="8 257 164")
    assert c.status == "unsure"
    c = _cell(vision="8 255 164", vision2="8 255 164", vision3="8 255 164", vision4="8 255 164", vision5="8 257 164")
    assert c.status == "agree"


# ---- the year headings -------------------------------------------------------------------------------------------------
def test_year_headings_move_onto_the_columns_that_hold_numbers():
    rows = [(f"line {i}", ["", "1,000,000", "900,000"]) for i in range(5)]
    p = _page(rows, columns=("note", "2025", "2024"), kind="cf")
    p.columns[:] = ["2025", "2024", ""]
    p.rows = [SR.RowData(r.label, [SR.Cell(), r.cells[1], r.cells[2]]) for r in p.rows]
    SR._align_headings(p)
    assert p.columns == ["", "2025", "2024"]


# ---- statements found by their lines ------------------------------------------------------------------------------------
def test_income_statement_without_a_title_is_found_by_its_lines():
    text = "\n".join(["الشركة الشرقية", "صافي المبيعات 4 608 942 531", "تكلفة المبيعات 4 252 986 620", "مجمل الربح 355 955 911",
                      "مصروفات إدارية وعمومية 86 108 866", "ضريبة الدخل 37 714 887", "صافي ربح العام 260 718 378"])
    assert SR.kind_of_text(text) == "pl"


# ---- costs printed positive and unlabeled subtotals ----------------------------------------------------------------------
def _stmt():
    raw = [("Net sales", ["1,000,000", "900,000"]), ("Cost of sales", ["600,000", "500,000"]), ("Gross profit", ["400,000", "400,000"]),
           ("Distribution", ["30,000", "20,000"]), ("Administrative", ["50,000", "40,000"]), ("", ["80,000", "60,000"]),
           ("Operating profit", ["320,000", "340,000"])]
    return SC.Stmt("p1", "pl", ["2025", "2024"], [SC.Row(a, b) for a, b in raw])


def test_costs_printed_positive_are_held_as_deductions_when_the_totals_prove_it():
    st = _stmt()
    assert st.rows[1].flipped and st.rows[1].vals == [-600000, -500000]
    assert st.rows[5].kind == "total" and st.rows[5].members == [3, 4]
    assert st.rows[3].flipped and st.rows[4].flipped
    assert SC.check_footing(st) == []


def test_costs_stay_as_printed_when_nothing_proves_a_flip():
    raw = [("Net sales", ["1,000,000"]), ("Cost of sales", ["600,000"]), ("Gross profit", ["999,000"])]
    st = SC.Stmt("p1", "pl", ["2025"], [SC.Row(a, b) for a, b in raw])
    assert not any(r.flipped for r in st.rows)
    assert SC.check_footing(st)                      # the page still says it does not add up


def test_a_total_over_a_line_and_its_parts_adds_up_without_counting_the_parts_twice():
    raw = [("Profit before tax", ["1,000", "800"]), ("Current tax", ["(100)", "(90)"]), ("Deferred tax", ["10", "5"]),
           ("Income tax for the year", ["(90)", "(85)"]), ("Net profit", ["910", "715"])]
    st = SC.Stmt("p1", "pl", ["2025", "2024"], [SC.Row(a, b) for a, b in raw])
    assert SC.check_footing(st) == []
    assert SC.foot_members(st.rows, 4, 0, also=(1,)) == [0, 3]


def test_members_must_add_up_in_every_column_asked_for():
    raw = [("a", ["10", "7"]), ("b", ["0", "3"]), ("c", ["5", "5"]), ("Total", ["15", "15"])]
    st = SC.Stmt("p1", "pl", ["2025", "2024"], [SC.Row(a, b) for a, b in raw])
    assert SC.foot_members(st.rows, 3, 0, also=(1,)) == [0, 1, 2]


# ---- the formulas written to the workbook ---------------------------------------------------------------------------------
def test_sum_expression_subtracts_costs_printed_positive():
    st = _stmt()
    assert SN._sum_expr("C", 10, [0], st.rows) == "C10"
    expr = SN._sum_expr("C", 10, [0, 1], st.rows)
    assert expr == "C10-C11"
    assert SN._sum_expr("C", 10, [3, 4], st.rows, True) == "SUM(C13:C14)"   # the subtotal of costs is printed positive too: plain sum


# ---- the pdf library is used by one thread at a time ----------------------------------------------------------------------
def test_pdfium_calls_are_serialised():
    assert hasattr(PP, "_PDFIUM")
    got = []

    def hold():
        with PP._PDFIUM:
            got.append("a")
    with PP._PDFIUM:                                  # an RLock: the same thread may nest
        t = threading.Thread(target=hold)
        t.start()
        t.join(0.2)
        assert got == []                              # another thread waits
    t.join(2)
    assert got == ["a"]


# ---- a long report does not time the tool out ------------------------------------------------------------------------------
def test_a_long_scan_read_answers_still_reading_and_the_same_call_waits_on_the_same_work(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as OM
    import time as _t
    (tmp_path / "r.pdf").write_bytes(b"%PDF-1.4\n")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(OM, "WAIT", 0.2)
    calls = []

    def slow(path, pages=None):
        calls.append(1)
        _t.sleep(0.6)
        return "the statements", False
    monkeypatch.setattr(OM, "_read_financials_now", slow)
    text, failed = OM.read_financials(str(tmp_path / "r.pdf"))
    assert text.startswith(OM.STILL_READING) and not failed
    text, failed = OM.read_financials(str(tmp_path / "r.pdf"))          # asked again: waits on the same read
    for _ in range(10):
        if not text.startswith(OM.STILL_READING):
            break
        text, failed = OM.read_financials(str(tmp_path / "r.pdf"))
    assert text == "the statements" and not failed
    assert len(calls) == 1                                               # never a second read


# ---- the lines the DCF reads ----------------------------------------------------------------------------------------------------
def test_profit_before_and_after_tax_are_not_the_tax_line():
    assert SC.role_of("Net profit for the period before income tax") == "pretax_income"
    assert SC.role_of("Net profit for the period after income tax") == "net_income"
    assert SC.role_of("Income tax for the period") == "income_tax"
    assert SC.role_of("صافي ارباح العام قبل الضرائب") == "pretax_income"
    assert SC.role_of("صافي ربح العام بعد الضرائب") == "net_income"
    assert SC.role_of("Total other comprehensive income after tax") != "net_income"     # the comprehensive income page is not the profit


def test_the_tax_total_beats_its_parts_and_the_cash_roll_allows_an_exchange_line():
    assert SN._TAX_TOTAL.search(SC.fold("Income tax for the period"))
    assert not SN._TAX_TOTAL.search(SC.fold("Current income tax"))
    raw = [("Cash at the beginning of the year", ["1,000,000", "800,000"]), ("Net change in cash", ["200,000", "150,000"]),
           ("Effect of exchange rates", ["5,000", "50,000"]), ("Cash at the end of the year", ["1,205,000", "1,000,000"])]
    stmts = {"p1": SC.Stmt("p1", "cf", ["2025", "2024"], [SC.Row(a, b) for a, b in raw])}
    assert [f for f in SC.check_ties(stmts) if f.check == "cash_roll"] == []
    assert SC.role_of("رصيد النقدية وما في حكمها في أول العام") == "cash_begin"
    assert SC.role_of("رصيد النقدية وما في حكمها في آخر العام") == "cash_end"
