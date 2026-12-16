"""The DCF rubric reads a workbook whose labels sit in column B and values in C (0.0.36 gate, Eastern Company: the
model held the share count, risk-free rate, relevered beta and history, and the rubric failed M8, M25, M28 and M33 and
sent the model back twice for rows that were there)."""
import openpyxl
from openpyxl import Workbook

from engines.valuation import dcf_md, dcf_substance as DS


def _book(tmp_path):
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    i["B2"], i["C2"], i["D2"] = "Input", "Value", "Source"
    for r, (k, v, src) in enumerate([("Shares outstanding (millions)", 3000, "Annual report 2025, note 21, basic"),
                                     ("Risk-free rate - Egypt 10-year local currency", 0.175, "CBE curve, Dec 2026"),
                                     ("Beta (relevered)", 0.8, "Damodaran 2026 tobacco, relevered")], 4):
        i.cell(r, 2, k)
        i.cell(r, 3, v)
        i.cell(r, 4, src)
    h = wb.create_sheet("Historicals")
    for r, k in enumerate(["Revenue (EGP m)", "Operating profit", "Depreciation and amortisation", "Capex",
                           "Trade receivables"], 3):
        h.cell(r, 2, k)
        for c, v in enumerate((100 + r, 120 + r, 140 + r), 3):
            h.cell(r, c, v)
    f = wb.create_sheet("Forecast")
    f["A5"] = "Revenue = prior year x (1 + volume growth) x (1 + price growth)"
    f["B5"] = "Revenue (EGP m)"
    p = tmp_path / "b.xlsx"
    wb.save(p)
    return dcf_md._Book(str(p), values=openpyxl.load_workbook(p, data_only=True))


def test_inputs_and_history_are_read_beside_their_labels(tmp_path):
    bk = _book(tmp_path)
    s = DS._inp(bk, r"^shares outstanding")
    assert s[0] == 3000 and "note 21" in s[1] and s[3] == "Inputs!C4"
    assert DS._shares_sourced(bk)["status"] == "pass"
    assert DS._inp(bk, r"^risk[- ]?free")[0] == 0.175
    assert DS._spread_filled(bk)["status"] != "fail"


def test_a_margin_equation_gives_way_to_the_label_beside_it(tmp_path):
    bk = _book(tmp_path)
    assert dcf_md._label(bk.f["Forecast"], 5) == "Revenue (EGP m)"
    assert dcf_md._any_sheet(bk, dcf_md.RELEVERED)[2] == "Beta (relevered)"
