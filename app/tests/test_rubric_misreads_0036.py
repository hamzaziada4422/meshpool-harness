"""Rubric misreads found on the Hermes DCFs of the 0.0.36 gate (Apple, Eastern Company, Juhayna). Each sent a sound
workbook back to be "fixed": revenue built from segments read as typed, a source column read as the value, a beta
source with no header, peer multiples with two decimals, a market view on its own rows, a volume x price build, and
an FCF walk reached through linking rows."""
from openpyxl import Workbook, load_workbook

from engines.valuation import dcf_md as D, dcf_substance as S

YEARS = [2024, 2025, 2026, 2027, 2028]


def _book(tmp_path, build):
    wb = Workbook()
    wb.remove(wb.active)
    build(wb)
    p = tmp_path / "m.xlsx"
    wb.save(p)
    return D._Book(str(p), values=load_workbook(p, data_only=True))


def _years(ws, r=5):
    ws.cell(r, 1, "Year")
    for i, y in enumerate(YEARS):
        ws.cell(r, 3 + i, y)


def test_revenue_built_from_segments_after_linked_history_is_built(tmp_path):
    def b(wb):
        h = wb.create_sheet("Historicals")
        h["A7"] = "Revenue"
        h["C7"], h["D7"] = 100, 110
        ws = wb.create_sheet("Revenue build")
        _years(ws)
        ws["A11"], ws["A12"], ws["A13"] = "Services revenue", "Products revenue", "Total revenue"
        for col in "CD":
            ws[f"{col}13"] = f"=Historicals!{col}7"
        for col, prev in (("E", "D"), ("F", "E"), ("G", "F")):
            ws[f"{col}11"], ws[f"{col}12"] = f"={prev}13*0.3*1.1", f"={prev}13*0.7*1.05"
            ws[f"{col}13"] = f"={col}11+{col}12"
    bk = _book(tmp_path, b)
    assert D._revenue_build(bk)["status"] == "pass"


def test_volume_times_price_growth_is_a_driver_build(tmp_path):
    def b(wb):
        ws = wb.create_sheet("Revenue build")
        _years(ws)
        ws["A6"], ws["A7"], ws["A8"] = "Revenue (volume x price)", "Volume growth (driver)", "Price growth (driver)"
        ws["C6"] = 100
        for col, prev in (("D", "C"), ("E", "D"), ("F", "E")):
            ws[f"{col}6"] = f"={prev}6*(1+{col}7)*(1+{col}8)"
            ws[f"{col}7"], ws[f"{col}8"] = 0.05, 0.1
    assert D._revenue_build(_book(tmp_path, b))["status"] == "pass"


def test_fcf_walk_is_read_through_the_rows_that_only_link_it(tmp_path):
    def b(wb):
        f = wb.create_sheet("Free cash flow")
        _years(f)
        for r, lab in ((11, "EBIT after tax"), (12, "Plus depreciation"), (13, "Less capital expenditure"),
                       (14, "Less increase in working capital"), (15, "Free cash flow to the firm"),
                       (17, "Free cash flow to the firm, full year"), (18, "Free cash flow in the period")):
            f.cell(r, 1, lab)
        for col in "CDEFG":
            f[f"{col}15"] = f"={col}11+{col}12-{col}13-{col}14"
            f[f"{col}17"] = f"={col}15"
            f[f"{col}18"] = f"={col}17*$C$23"
        v = wb.create_sheet("Valuation", 0)
        _years(v)
        v["A7"] = "Free cash flow in the period"
        for col in "CDEFG":
            v[f"{col}7"] = f"='Free cash flow'!{col}18"
    assert D._ufcf(_book(tmp_path, b))["status"] == "pass"


def _inputs(wb, rows, header=None):
    ws = wb.create_sheet("Inputs")
    if header:
        for c, t in enumerate(header, 1):
            ws.cell(4, c, t)
    for r, row in enumerate(rows, 6):
        for c, v in enumerate(row, 1):
            ws.cell(r, c, v)
    return ws


def test_with_no_header_the_source_is_the_text_after_the_value(tmp_path):
    bk = _book(tmp_path, lambda wb: _inputs(wb, [["Shares outstanding", "m", 14720.3,
                                                 "FY2026 diluted weighted average shares, SEC 10-K 2026"]]))
    v, src, _why, where = S._inp(bk, r"^shares outstanding")
    assert v == 14720.3 and src.startswith("FY2026 diluted") and where == "Inputs!C6"
    assert D._per_share(_book(tmp_path, lambda wb: (_inputs(wb, [["Shares outstanding", "m", 1.0, "diluted, 10-K"]]),
                                                     wb.create_sheet("DCF").__setitem__("A3", "Value per share"))))[
        "status"] == "pass"


def test_a_note_column_is_the_source(tmp_path):
    bk = _book(tmp_path, lambda wb: _inputs(wb, [["Shares outstanding", "m", 3000, "S&P Global via TradingView, 15 Dec "
                                                  "2026: 3,000 m basic shares, no dilution disclosed"]],
                                            header=["Item", "Unit", "Value", "Note"]))
    assert S._inp(bk, r"^shares outstanding")[1].startswith("S&P Global")
    assert S._shares_sourced(bk)["status"] == "pass"


def test_a_published_beta_with_no_header_is_sourced(tmp_path):
    bk = _book(tmp_path, lambda wb: _inputs(wb, [["Equity beta", "x", 1.07,
                                                 "five-year beta, 15 December 2026 (stockanalysis.com)"]]))
    assert D._beta_source(bk)["status"] == "pass"


def test_peer_multiples_with_two_decimals_name_a_peer_set(tmp_path):
    bk = _book(tmp_path, lambda wb: _inputs(wb, [
        ["Exit multiple grid step", "x", 1, "Sensitivity grid spacing"],
        ["Exit EV/EBITDA multiple", "x", 15.6, "peer median"],
        ["Exit multiple source", "text", "MSFT 15.79x and GOOGL 17.89x and AMZN 15.34x, dated 15 Dec 2026"]]))
    r = S._exit_peers(bk)
    assert r["status"] == "pass" and r["where"] == "Inputs!C7"


def test_a_peer_range_without_each_peer_s_multiple_still_fails(tmp_path):
    bk = _book(tmp_path, lambda wb: _inputs(wb, [
        ["Exit EV/EBITDA multiple", "x", 5, "Peers and market, 15 Dec 2026: own EV/EBITDA 6.55x"],
        ["Exit multiple source", "text", "Egyptian consumer staples (Eastern, Juhayna, Domty) 6x to 9x"]]))
    assert S._exit_peers(bk)["status"] == "fail"


def test_a_blended_market_view_on_its_own_rows_drives_growth(tmp_path):
    bk = _book(tmp_path, lambda wb: _inputs(wb, [
        ["FY2027 revenue growth", "%", 0.075, "midpoint of the 7% to 10% December quarter guidance"],
        ["Market growth, blended", "%", 0.095, "top-down market growth 10.1% (weight 62%) and guidance 8.5% (weight 38%)"],
        ["Market growth source", "text", "research pack, 15 Dec 2026", "Counterpoint, guidance blend"],
        ["Market triangulation", "text", "top-down 10.1% vs guidance 8.5%, views agree"]]))
    assert S._market_driven(bk)["status"] == "pass"


def test_history_alone_still_fails_the_market_view(tmp_path):
    bk = _book(tmp_path, lambda wb: _inputs(wb, [["Revenue growth", "%", 0.2, "Company history, 2020 to 2025"]]))
    assert S._market_driven(bk)["status"] == "fail"


# ---- Apple, final gate: an Inputs tab with no header row, each source in column D, forecast series noted once ----
def _noted(tmp_path, rows):
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws["A1"] = "Inputs"
    ws["A3"] = "Every number is typed here, in blue. Column D gives the source or the reason."
    for i, (label, value, note) in enumerate(rows, start=5):
        ws.cell(i, 1, label)
        ws.cell(i, 2, value).font = Font(color="FF0000FF")
        if note:
            ws.cell(i, 4, note)
    p = tmp_path / "inputs.xlsx"
    wb.save(p)
    return str(p)


def test_a_source_beside_the_figure_needs_no_source_header(tmp_path):
    from engines.sheets.qa import missing_sources
    p = _noted(tmp_path, [("Share price", 338.65, "Nasdaq previous close, 11 Dec 2026 (stockanalysis.com)"),
                           ("Equity beta", 1.07, "5-year beta, stockanalysis.com statistics, 14 Dec 2026")])
    assert missing_sources(p) == []


def test_a_series_noted_on_its_first_row_is_sourced(tmp_path):
    from engines.sheets.qa import missing_sources
    p = _noted(tmp_path, [("Services growth, FY2027", 0.12, "Services grew 14% in FY2026, less the search headwind"),
                           ("Services growth, FY2028", 0.11, None), ("Services growth, FY2029", 0.10, None),
                           ("Second period offset", 0, "The exponent of the second forecast year"),
                           ("Third period offset", 1, None),
                           ("Bull case, WACC movement", -0.009, "The bull case lowers the WACC by 0.9 point"),
                           ("Bull case, terminal growth movement", 0.005, None)])
    assert missing_sources(p) == []


def test_an_input_with_no_source_anywhere_still_fails(tmp_path):
    from engines.sheets.qa import missing_sources
    p = _noted(tmp_path, [("Share price", 338.65, "Nasdaq previous close, 11 Dec 2026"),
                           ("Equity beta", 1.07, None), ("Exit multiple", 20, None),
                           ("Products growth, FY2027", 0.05, None), ("Products growth, FY2028", 0.04, None)])
    got = " ".join(missing_sources(p))
    assert "Equity beta" in got and "Exit multiple" in got and "Products growth, FY2028" in got


def test_diluted_weighted_average_shares_is_the_diluted_count(tmp_path):
    def b(wb):
        ws = wb.create_sheet("Valuation")
        ws["A47"], ws["C47"] = "Diluted weighted average shares, m", 14700
        ws["A49"], ws["C49"] = "Value per share, Gordon growth alone", "=C40/C47"
    assert D._per_share(_book(tmp_path, b))["status"] == "pass"


def test_fetch_financials_keeps_its_sec_cache_out_of_the_users_folder():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "meshpool_harness" / "agent" / "office_mcp_server.py").read_text()
    assert 'cache_dir=str(_project() / ".meshpool" / "sec")' in src and 'cache_dir=str(_project() / "sec")' not in src


def test_a_monthly_input_row_and_a_basis_header_carry_their_source(tmp_path):
    """0.0.36 stress (budget): check_workbook passed, then the end-of-turn check sent the workbook back twice: it read
    neither a "Basis, source or note" header nor a note after a row of twelve monthly inputs. check_workbook names no
    missing source since 0.0.55: it is an opinion, for the log."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from engines.sheets.qa import missing_sources
    from engines.forge.tools import check_workbook
    blue = Font(color="FF0000FF")
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws["A4"], ws["C4"], ws["D4"] = "Input", "Value", "Basis, source or note"
    ws["A5"], ws["C5"], ws["D5"] = "Rent per month", 4500, "Signed lease, Jan 2027"
    ws["C5"].font = blue
    ws["A7"] = "Seasonality index"
    for i in range(12):
        ws.cell(row=8, column=3 + i, value=1 + i / 100).font = blue
    ws.cell(row=8, column=16, value="From the owner's 2026 till data, by month")
    p = tmp_path / "budget.xlsx"
    wb.save(p)
    assert missing_sources(str(p)) == []
    ws.cell(row=8, column=16, value=None)
    ws["D5"] = None
    wb.save(p)
    assert missing_sources(str(p)) and "Nothing to put right." in check_workbook(str(p))[0]


def test_a_d_and_a_fade_explained_on_its_last_year_row_is_explained(tmp_path):
    """Juhayna (0.0.36 client gate): D&A 1.7% of revenue now, 5.0% in the last forecast year, with the reason on the
    last-year row ("as the new assets are commissioned"). It was failed as unexplained; with no reason on either row
    it still fails, and the finding names the two forecast years."""
    first = ["Depreciation and amortisation / revenue", "%", 0.017, "FY2025 D&A / revenue = 1.63% (FS p.9)",
             "the current D&A base"]
    last = ["Depreciation and amortisation / revenue, last forecast year", "%", 0.05,
            "Judgement: D&A rises as the new assets are commissioned", "ties D&A to the growing asset base"]
    bk = _book(tmp_path, lambda wb: _inputs(wb, [first, last]))
    assert S._history_tie(bk)["status"] == "pass"
    bare = ["Depreciation and amortisation / revenue, last forecast year", "%", 0.05, "Judgement", "terminal"]
    got = S._history_tie(_book(tmp_path, lambda wb: _inputs(wb, [first, bare])))
    assert got["status"] == "fail" and "in the last" in str(got), got
