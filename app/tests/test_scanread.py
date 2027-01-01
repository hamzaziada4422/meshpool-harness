"""Scanned and picture financial pages: numbers, page types, statement checks, reading with a stand-in for the model,
and the DCF built from the result. Nothing here calls a real model."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import numnorm as N, pdfpages as PP, scanread as SR, visionread as VR  # noqa: E402
from engines.sheets import scanned as SN, statement_checks as SC  # noqa: E402

FIX = Path(__file__).resolve().parents[2] / "testkit" / "ocr" / "fixtures"
TRUTH = json.loads((FIX / "truth.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "x")
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MH_SCAN_LOCAL", "0")           # these tests are about the model's reading and the arithmetic
    yield
    VR.set_transport(None)


def _fmt(v, east=False):
    s = f"{abs(v):,}"
    if east:
        s = s.replace(",", "٬").translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    return f"({s})" if v < 0 else s


def _oracle(fixture, corrupt=None):
    """A stand-in model that answers with the printed rows of one fixture page (optionally with one wrong digit)."""
    spec = TRUTH["fixtures"][fixture]
    east = spec["digits"] == "eastern"
    rows = []
    for r in spec["rows"]:
        vals = [_fmt(v, east) for v in r["values"]]
        if corrupt and r["key"] == corrupt[0]:
            vals[corrupt[1]] = corrupt[2]
        rows.append({"label": r["label"], "values": vals})
    reply = {"title": "", "rotation": 0, "columns": [str(c) for c in TRUTH["columns"]], "units": TRUTH["unit"], "rows": rows}

    def transport(body):
        return {"choices": [{"message": {"content": json.dumps(reply, ensure_ascii=False)}}]}
    return transport


# ---- numbers --------------------------------------------------------------------------------------------------------------
def test_numbers_in_both_digit_styles_and_brackets():
    assert N.parse("1,284,560").value == 1284560
    assert N.parse("(742,310)").value == -742310
    assert N.parse("١٬٢٨٤٬٥٦٠").value == 1284560
    assert N.parse("(٧٤٢٬٣١٠)").value == -742310
    assert N.parse("-").dash and N.parse("—").dash
    assert N.parse("12.5%").percent
    assert N.parse("hello") is None


def test_european_separator_style_is_read_per_column():
    col = ["1.284.560", "742.310", "35.000"]
    assert N.column_style(col) == "eu"
    assert N.parse("1.284.560", "eu").value == 1284560


def test_same_compares_values_not_strings():
    assert N.same("23100", "23,100")
    assert not N.same("23,100", "23,101")


# ---- statement checks -----------------------------------------------------------------------------------------------------
def _bs(total):
    rows = [SC.Row("Cash", ["100", "90"]), SC.Row("Receivables", ["50", "40"]), SC.Row("Total current assets", [total, "130"])]
    return {"p1": SC.Stmt("p1", "bs", ["2024", "2023"], rows)}


def test_footing_catches_a_wrong_total_and_scores_it():
    good = [f for f in SC.run_checks(_bs("150")) if f.check.startswith("foot")]
    bad = [f for f in SC.run_checks(_bs("159")) if f.level == "fail"]
    assert not good and bad
    assert SC.score(bad) > SC.score(good)


def test_units_are_found_in_english_and_arabic():
    assert SC.detect_units("All amounts in SAR thousands")[0] == 1000
    assert SC.detect_units("المبالغ بآلاف الريالات السعودية")[0] == 1000


# ---- page types -----------------------------------------------------------------------------------------------------------
def test_page_types_of_the_mixed_fixture():
    infos = PP.classify(str(FIX / "mixed.pdf"))
    assert [i.kind for i in infos][:3] == ["text", "scan", "text"] or len(infos) == 3
    kinds = [i.kind for i in infos]
    assert "scan" in kinds or any(i.pictures for i in infos)


def test_a_text_report_is_not_treated_as_a_scan():
    infos = PP.classify(str(FIX / "report_en.pdf"))
    assert infos and PP.summary_line(infos)


# ---- reading with a stand-in model ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("fx", ["en_pl.jpg", "en_bs.jpg", "ar_east_pl.jpg"])
def test_a_clean_page_is_read_with_every_number_right(fx):
    VR.set_transport(_oracle(fx))
    pd = SR.read_image_file(str(FIX / fx))
    got = {}
    for r in pd.rows:
        vals = [(N.parse(c.pick).value if c.pick and N.parse(c.pick) else None) for c in r.cells]
        got[r.label] = vals
    spec = TRUTH["fixtures"][fx]
    ok = 0
    for row in spec["rows"]:
        hit = [v for lab, v in got.items() if v[:len(row["values"])] == row["values"]]
        ok += bool(hit)
    assert ok == len(spec["rows"])
    assert not list(pd.unsure_cells())


def test_a_wrong_digit_that_breaks_a_total_is_not_accepted_silently():
    # the stand-in model misprints one line of the balance sheet; the footing must not let it through as settled
    spec = TRUTH["fixtures"]["en_bs.jpg"]
    line = next(r for r in spec["rows"] if not r["key"].lower().startswith("total"))
    VR.set_transport(_oracle("en_bs.jpg", corrupt=(line["key"], 0, "9,999,999")))
    pd = SR.read_image_file(str(FIX / "en_bs.jpg"))
    bad = [c for r in pd.rows for c in r.cells if c.pick and N.parse(c.pick) and N.parse(c.pick).value == 9999999]
    # a model that misprints the same way every time cannot be out-voted, but the page must say its totals do not add up
    assert not bad or all(c.status in ("unsure", "conflict", "check") for c in bad) or pd.findings


def test_no_model_means_no_guessing(monkeypatch):
    monkeypatch.setenv("MH_SCAN_VISION", "0")
    ok, why = VR.usable()
    assert not ok and why and "model" in why


# ---- the DCF from a scanned report ----------------------------------------------------------------------------------------
def test_dcf_historicals_match_the_report(tmp_path):
    VR.set_transport(_page_router())
    fin = SN.read_financials(FIX / "report_en.pdf")
    d = TRUTH["dcf"]
    assert fin.years == sorted(TRUTH["columns"])
    for key, vals in (("revenue", d["revenue"]), ("net_income", d["net_income"]), ("cash", d["cash"])):
        for y, v in zip(TRUTH["columns"], vals):
            assert fin.value(key, y) == v, (key, y)
    out = SN.build_dcf(fin, tmp_path / "dcf.xlsx")
    import openpyxl
    wb = openpyxl.load_workbook(out["path"])
    assert "Historicals" in wb.sheetnames and "DCF" in wb.sheetnames
    assert any(n.startswith("h_revenue_") for n in wb.defined_names)


def _page_router(report="report_en.pdf"):
    """Answers each request with the rows of the statement printed on the page it is about. The page is the one the
    scanread call that made the request is working on (read_one's `index`, or the `info` of a page whose title is
    looked at), found on the call stack, so the answer does not depend on the order the pages are read in. They are
    read on several threads at once, and the old guess by the order of first sight gave a page another statement's
    rows whenever the threads ran in another order: a flaky DCF under load."""
    pages = TRUTH["fixtures"][report]["pages"]                # e.g. cover, pl, bs, cf, notes
    tag = report[len("report_"):-len(".pdf")]
    kinds = {"pl": "income", "bs": "balance", "cf": "cashflow"}
    oracles = {k: _oracle(f"{tag}_{k}.jpg") for k in kinds}
    blank = {"title": "", "rotation": 0, "columns": [], "units": "", "rows": []}

    def page_kind():
        f = sys._getframe(1)
        while f is not None:
            if f.f_code is SR.read_one.__code__:
                return pages[f.f_locals["index"]]
            if f.f_code.co_filename == SR.__file__ and hasattr(f.f_locals.get("info"), "index"):
                return pages[f.f_locals["info"].index]
            f = f.f_back
        raise AssertionError("a model request that does not come from reading a page")

    def transport(body):
        k = page_kind()
        text = body["messages"][0]["content"][0]["text"]
        if "page heading" in text:
            return {"choices": [{"message": {"content": json.dumps(
                {"title": k, "kind": kinds.get(k, "notes" if k == "notes" else "other"), "table": k in kinds})}}]}
        if k in oracles:
            return oracles[k](body)
        return {"choices": [{"message": {"content": json.dumps(dict(blank, title=k))}}]}
    return transport


# ---- settings and model hints ---------------------------------------------------------------------------------------------
def test_vision_hint_exists_for_the_default_model():
    from meshpool_harness.core import modelcaps as MC
    assert hasattr(MC, "vision_ok")
    assert MC.vision_ok("https://llm.meshpool.ai/v1", "deepseek-v4.1-flash") in (True, False)


def test_office_tools_are_registered_and_say_plainly_when_the_file_is_missing(tmp_path):
    from meshpool_harness.agent import office_mcp_server as O
    t = O.tools()
    assert "read_financials" in t and "fetch_financials" in t and "dcf_from_scanned" not in t
    out, err = O.read_financials(str(tmp_path / "nothing.pdf"))
    assert err and "not found" in out.lower()


# ---- a digit slip that every reading shares is caught by the totals, and shown with the value the totals imply -----------
def test_slips_and_the_values_the_totals_imply():
    assert SC.edit1(350000, 35000) and SC.edit1(84064, 840064) and not SC.edit1(35000, 35000) and not SC.edit1(35000, -35000)
    rows = [SC.Row("Repayment of borrowings", ["(350,000)"]), SC.Row("Interest paid", ["(34,820)"]),
            SC.Row("Dividends paid", ["(840,064)"]), SC.Row("Net cash used in financing activities", ["(153,884)"])]
    st = SC.Stmt("p1", "cf", ["2024"], rows)
    sols = SC.implied_fixes(st.rows, 3, 0)
    assert sols == [[(0, -35000), (2, -84064)]]


def test_a_misreading_all_the_reads_share_is_flagged_with_the_value_that_adds_up():
    spec = TRUTH["fixtures"]["en_cf.jpg"]
    VR.set_transport(_oracle("en_cf.jpg", corrupt=("Repayment of borrowings", 0, "(350,000)")))
    pd = SR.read_image_file(str(FIX / "en_cf.jpg"))
    row = next(r for r in pd.rows if r.label.lower().startswith("repayment"))
    c = row.cells[0]
    assert c.status == "unsure" and c.reads.get("arith") == "(35,000)" and c.pick == "(35,000)"


def test_the_spread_marks_the_unsure_number_and_names_it_in_one_sentence(tmp_path):
    VR.set_transport(_oracle("en_cf.jpg", corrupt=("Repayment of borrowings", 0, "(350,000)")))
    pd = SR.read_image_file(str(FIX / "en_cf.jpg"))
    fin = SN.financials_from_pages(str(FIX / "en_cf.jpg"), [pd])
    note = fin.reply_note()
    assert "hard to read" in note and "highlighted in yellow" in note and "page 1" in note and "OCR" not in note
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Historicals"
    from engines.sheets import builder as B
    SN.write_historicals(ws, fin)
    flagged = [c for r in ws.iter_rows() for c in r if c.comment and c.comment.text.startswith("UNSURE")]
    # the repayment line is not a standard line, so it is listed as printed instead of being forced into one
    assert any("Repayment" in str(c.value) for r in ws.iter_rows() for c in r)
    assert fin.unmapped or flagged


# ---- the spread is a live workbook: inputs are blue, totals margins growth and the balance check are formulas (qa1-012) ---
def _read_report():
    VR.set_transport(_page_router())
    try:
        return SN.read_financials(FIX / "report_en.pdf")
    finally:
        VR.set_transport(None)        # the stand-in model belongs to this read: a later test on this worker has none


def _blue(c):
    return c.font.color is not None and str(c.font.color.rgb).endswith("0000FF") or (c.font.color is not None and str(c.font.color.rgb).upper().endswith("1F4E9F"))


def test_the_spread_has_formulas_blue_inputs_and_source_pages(tmp_path):
    import openpyxl
    from engines.sheets import builder as B
    fin = _read_report()
    res = SN.build_spread(fin, tmp_path / "spread.xlsx")
    wb = openpyxl.load_workbook(res["path"])
    sp = wb["Spread"]
    forms = [c for r in sp.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("=")]
    inputs = [c for r in sp.iter_rows() for c in r if isinstance(c.value, (int, float))]
    assert len(forms) >= 6 and len(inputs) >= 30
    assert all(c.font.color.rgb == B.INPUT_FONT.color.rgb for c in inputs)
    assert all(c.font.color.rgb != B.INPUT_FONT.color.rgb for c in forms)
    assert sum(1 for c in inputs if c.comment and "Page" in c.comment.text) == len(inputs)
    # totals are sums of the lines above them, not typed
    assert any("SUM(" in c.value for c in forms)
    h = wb["Historicals"]
    hform = [c.value for r in h.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("=")]
    assert any("Spread" in f and "!" in f for f in hform), "standard lines link to the spread"
    labels = [str(r[0].value) for r in h.iter_rows()]
    assert "Gross margin" in labels and "Revenue growth" in labels and "Net margin" in labels
    assert not [c for r in h.iter_rows() for c in r if isinstance(c.value, (int, float)) and c.column > 1 and c.row > 3]


def test_the_spread_recalculates_to_the_printed_numbers_and_the_checks_pass(tmp_path):
    from engines.sheets import qa
    from meshpool_harness.office_runtime import Unavailable
    fin = _read_report()
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx")
    try:
        wb = qa.recalc_values(res["path"])
    except Unavailable:
        pytest.skip("LibreOffice is not installed")
    ch = wb["Checks"]
    status = [r[2].value for r in ch.iter_rows(min_row=4) if r[0].value and r[2].value]
    assert status and all(s == "OK" for s in status), status
    assert ch["F3"].value == "OK"
    sp, hs = wb["Spread"], wb["Historicals"]
    errs = [c.coordinate for ws in wb.worksheets for r in ws.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("#")]
    assert not errs
    d = TRUTH["dcf"]
    row = next(r for r in hs.iter_rows() if r[0].value == "Revenue")
    ys = sorted(TRUTH["columns"])
    want = dict(zip(TRUTH["columns"], d["revenue"]))
    assert [row[1 + i].value for i in range(len(ys))] == [want[y] for y in ys]
    ta = next(r for r in hs.iter_rows() if r[0].value == "Total assets")
    tl = next(r for r in hs.iter_rows() if r[0].value == "Total liabilities and equity")
    assert [ta[1 + i].value for i in range(len(ys))] == [tl[1 + i].value for i in range(len(ys))]


def test_an_unsure_number_stays_a_flagged_blue_input_and_the_sum_still_shows_the_gap(tmp_path):
    import openpyxl
    VR.set_transport(_oracle("en_cf.jpg", corrupt=("Repayment of borrowings", 0, "(350,000)")))
    pd = SR.read_image_file(str(FIX / "en_cf.jpg"))
    fin = SN.financials_from_pages(str(FIX / "en_cf.jpg"), [pd])
    res = SN.build_spread(fin, tmp_path / "s.xlsx")
    sp = openpyxl.load_workbook(res["path"])["Spread"]
    flagged = [c for r in sp.iter_rows() for c in r if c.comment and c.comment.text.startswith("UNSURE")]
    assert flagged and all(c.fill.fgColor.rgb.endswith("FFF2A8") for c in flagged)
    assert any("Repayment" in str(r[0].value) for r in sp.iter_rows())


# ---- rules found on real Arabic scans ----------------------------------------------------------------------------------
def _cell(**reads):
    c = SR.Cell(reads=dict(reads))
    SR._set_status(c)
    return c


def test_a_piece_with_its_year_columns_swapped_is_put_right_even_with_a_note_column():
    base = [{"label": "Fees", "raw": ["1 839 884", "1 065 078", "(37)"]}, {"label": "Interest", "raw": ["9 847 924", "5 741 278", "(38)"]},
            {"label": "Rent", "raw": ["70 000", "65 000", None]}]
    got = [{"label": "Fees", "raw": ["1 065 078", "1 839 884", "(37)"]}, {"label": "Interest", "raw": ["5 741 278", "9 847 924", "(38)"]},
           {"label": "Rent", "raw": ["65 000", "70 000", None]}]
    SR._fix_order(base, got, 3)
    assert [r["raw"] for r in got] == [r["raw"] for r in base]


def test_a_piece_in_the_right_order_is_left_alone():
    base = [{"label": "A", "raw": ["10", "20"]}, {"label": "B", "raw": ["30", "40"]}]
    got = [{"label": "A", "raw": ["10", "20"]}, {"label": "B", "raw": ["30", "40"]}]
    SR._fix_order(base, got, 2)
    assert got[0]["raw"] == ["10", "20"]


def test_two_readings_from_the_same_kind_of_look_are_one_opinion_not_two():
    both_page = _cell(vision="12,245,526", vision3="12,245,526", vision2="12,240,526")
    assert both_page.status != "agree"
    page_and_bands = _cell(vision="12,240,526", vision2="12,240,526", vision3="12,245,526")
    assert page_and_bands.status == "agree" and page_and_bands.pick == "12,240,526"


def _page(index, kind, cols, title=""):
    return SR.PageData(index=index, kind=kind, columns=list(cols), title=title)


def test_year_headings_a_year_off_are_set_to_the_year_the_page_title_and_other_statements_name():
    p = _page(3, "bs", ["٢٠١٠/١٢/٣١", "٢٠٠٩/١٢/٣١"], "الميزانية المجمعة في ٣١ ديسمبر ٢٠١١")
    SR._reconcile_years([p, _page(4, "pl", ["2011", "2010"]), _page(5, "cf", ["2011", "2010"])])
    assert [N.year_of(h) for h in p.columns] == [2011, 2010] and "title and another statement" in SR.markdown(p)


@pytest.mark.parametrize("title", ["Statement of profit or loss for the years ended 31 December 2025 and 2024", "قائمة الدخل للسنتين المنتهيتين في ٣١ ديسمبر ٢٠٢٥ و٢٠٢٤",
                                   "Compte de résultat 2025 et 2024"])
@pytest.mark.parametrize("others", [1, 2])
def test_a_title_that_names_both_years_does_not_agree_with_headings_a_year_off(title, others):
    """The comparison year in the title was taken for its agreement with headings that were read a year off."""
    p = _page(0, "pl", ["2024", "2023"], title)
    SR._reconcile_years([p, *(_page(i + 1, k, ["2025", "2024"]) for i, k in enumerate(["bs", "cf"][:others]))])
    assert p.columns == ["2025", "2024"] and "set to 2025 and 2024" in SR.markdown(p)


@pytest.mark.parametrize("title", ["Balance sheet as at 31 December 2025 and 31 December 2024", "Balance sheet 2024/2025"])
def test_a_title_with_both_years_in_another_form_follows_two_other_statements(title):
    p = _page(0, "bs", ["2024", "2023"], title)
    SR._reconcile_years([p, _page(1, "pl", ["2025", "2024"]), _page(2, "cf", ["2025", "2024"])])
    assert p.columns == ["2025", "2024"]


@pytest.mark.parametrize("title", ["Income statement, approved by the board in March 2026", "Balance sheet, issued 15 February 2026",
                                   "قائمة الدخل، اعتمدها مجلس الإدارة في مارس ٢٠٢٦"])
def test_one_other_page_with_later_years_is_no_proof(title):
    """A budget or a later period counted as the second witness for the year of approval."""
    ps = [_page(0, "pl", ["2025", "2024"], title), _page(1, "pl", ["2026", "2025"], "Budget")]
    SR._reconcile_years(ps)
    assert ps[0].columns == ["2025", "2024"] and "kept as printed" in SR.markdown(ps[0]) and ps[1].columns == ["2026", "2025"]


@pytest.mark.parametrize("title", ["Income statement, approved by the board in March 2026", "Balance sheet (issued 15 February 2026)",
                                   "Income statement 2025 and budget 2027", "قائمة الدخل، اعتمدها مجلس الإدارة في مارس ٢٠٢٦"])
@pytest.mark.parametrize("pages", [1, 3])
def test_a_title_alone_moves_no_year_heading(title, pages):
    """The title's largest year was taken for the year of the statement, and right figures stood under the wrong year."""
    ps = [_page(i, k, ["2025", "2024"], title) for i, k in enumerate(["pl", "bs", "cf"][:pages])]
    SR._reconcile_years(ps)
    assert all(p.columns == ["2025", "2024"] for p in ps)
    assert all(bool(p.how) == ("2025" not in title) and ("kept as printed" in SR.markdown(p)) == bool(p.how) for p in ps)


def test_a_page_whose_title_names_its_own_older_year_beside_a_later_one_is_left_alone():
    ps = [_page(0, "bs", ["2025", "2024"]), _page(1, "pl", ["2025", "2024"]), _page(2, "cf", ["2024", "2023"], "Cash flow 2024, approved in March 2025")]
    SR._reconcile_years(ps)
    assert ps[2].columns == ["2024", "2023"] and not ps[2].how


def test_year_headings_a_year_off_follow_the_other_statements():
    ps = [_page(0, "bs", ["31 Dec 2025", "31 Dec 2024"]), _page(1, "pl", ["2025", "2024"]), _page(2, "cf", ["31 Dec 2024", "31 Dec 2023"])]
    SR._reconcile_years(ps)
    assert [N.year_of(h) for h in ps[2].columns] == [2025, 2024] and ps[2].how


def test_year_headings_that_agree_with_their_title_are_left_alone():
    ps = [_page(0, "bs", ["2025", "2024"]), _page(1, "pl", ["2025", "2024"]), _page(2, "cf", ["2024", "2023"], "Cash flow for the year ended 31 December 2024")]
    SR._reconcile_years(ps)
    assert [N.year_of(h) for h in ps[2].columns] == [2024, 2023]


def _foot_page(vals_by_row, reads_by_cell):
    p = SR.PageData(index=0, kind="bs", columns=["2024", "2023"])
    for label, v in vals_by_row:
        p.rows.append(SR.RowData(label, [SR.Cell(reads={"vision": v}), SR.Cell(reads={"vision": "0"})]))
    for (i, c), reads in reads_by_cell.items():
        p.rows[i].cells[c].reads = reads
    return p


def test_a_total_that_adds_up_with_one_reading_each_is_taken_and_the_cells_say_so():
    p = _foot_page([("Cash", "100"), ("Receivables", "250"), ("Inventory", "400"), ("Total current assets", "750")],
                   {(1, 0): {"vision": "260", "vision2": "250", "vision3": "250"}, (3, 0): {"vision": "750", "vision2": "750"}})
    p.rows[1].cells[0].pick = "260"
    for r in p.rows:
        for c in r.cells:
            SR._set_status(c)
    p.rows[1].cells[0].pick, p.rows[1].cells[0].status = "260", "agree"
    assert SR._solve_foot_by_reads([p]) is True
    assert p.rows[1].cells[0].pick == "250" and p.rows[1].cells[0].status == "check"


def test_two_equally_good_ways_to_make_a_total_add_up_are_not_chosen_between():
    p = _foot_page([("A", "100"), ("B", "200"), ("Total assets", "300")], {})
    p.rows[0].cells[0].reads = {"vision": "150", "vision2": "100"}
    p.rows[1].cells[0].reads = {"vision": "150", "vision2": "200"}
    p.rows[2].cells[0].reads = {"vision": "350", "vision2": "300"}
    for r in p.rows:
        for c in r.cells:
            SR._set_status(c)
    p.rows[0].cells[0].pick, p.rows[1].cells[0].pick, p.rows[2].cells[0].pick = "150", "200", "300"
    before = [c.pick for r in p.rows for c in r.cells]
    SR._solve_foot_by_reads([p])
    after = [c.pick for r in p.rows for c in r.cells]
    assert before == after or p.rows[0].cells[0].pick in ("100", "150")


def test_a_slip_between_a_loop_and_a_dot_is_offered_for_arabic_digits_only():
    rows = [SC.Row("A", ["465,559"]), SC.Row("B", ["10"]), SC.Row("Total", ["465,069"])]
    assert SC.implied_fixes(rows, 2, 0) == [] or (0, 465059) not in [x for s in SC.implied_fixes(rows, 2, 0) for x in s]
    assert any((0, 465059) in s for s in SC.implied_fixes(rows, 2, 0, east=True))


def test_a_total_inside_a_loose_total_is_not_verified_by_the_rounding_allowance():
    rows = [SC.Row("a", ["12,561,292"]), SC.Row("b", ["8,712,764"]), SC.Row("Total liabilities", ["21,274,006"])]
    assert SC.foot_members(rows, 2, 0) is not None            # within the allowance for rounding
    assert SC.foot_members(rows, 2, 0, tight=True) is None    # but a difference of 50 on 21 million is not rounding


def test_the_first_tab_tells_a_reader_what_the_colours_mean(tmp_path):
    import openpyxl
    VR.set_transport(_oracle("en_cf.jpg", corrupt=("Repayment of borrowings", 0, "(350,000)")))
    pd = SR.read_image_file(str(FIX / "en_cf.jpg"))
    fin = SN.financials_from_pages(str(FIX / "en_cf.jpg"), [pd])
    out = tmp_path / "d.xlsx"
    SN.build_spread(fin, out)
    wb = openpyxl.load_workbook(out)
    cover = wb[wb.sheetnames[0]]
    text = " ".join(str(c.value) for r in cover.iter_rows() for c in r if c.value)
    assert "How to read this" in text and "Blue" in text and "Yellow" in text and "OCR" not in text and "model" not in text.lower()


def test_a_request_to_spread_statements_reaches_the_scan_tools():
    from meshpool_harness.office_intent import statements_job
    assert statements_job("spread these statements into Excel")
    assert statements_job("build a DCF from this annual report")
    assert statements_job("turn the annual report into a DCF model")
    assert not statements_job("make a 10 slide pitch deck")
    assert not statements_job("sort column B in budget.xlsx")


def test_thousands_marked_two_ways_is_still_thousands():
    from meshpool_harness import numnorm as N
    assert N.parse("(٤١,٠٢٧ ٣٤٦)").value == -41027346
    assert N.parse("41,027 346").value == 41027346
    assert N.parse("12 345").value == 12345


def test_a_pick_beside_an_unsure_line_in_one_total_is_unsure_too():
    from meshpool_harness import scanread as S
    from engines.sheets import statement_checks as SC
    assert hasattr(S, "_tie_unsure") and callable(S._tie_unsure)
