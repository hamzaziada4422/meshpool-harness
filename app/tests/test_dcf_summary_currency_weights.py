"""The DCF Summary in the statements' currency, and method weights that add to 100% whatever methods were built
(Edita DCF, Dec 2026: "Value per share ($)" on an EGP model, and a lone DCF weighted 60% with its own check FALSE)."""
import openpyxl

from engines.sheets import builder as B
from engines.sheets import multiples as MU
from engines.sheets import scanned as S


def _wb(names):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DCF"
    for i, n in enumerate(names, start=1):
        ws.cell(row=i, column=2, value=10.0 * i)
        B.define_name(wb, n, f"'DCF'!$B${i}")
    return wb




def test_a_lone_dcf_weighs_100_percent():
    wb = _wb(["dcf_per_share"])
    ws = wb.create_sheet("Summary")
    MU.write_triangulation(ws, wb, 1, {})
    w = [ws.cell(r, 3).value for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "DCF (Gordon growth)"]
    assert w == [1.0]


def test_two_methods_keep_their_ratio_and_add_to_100_percent():
    wb = _wb(["dcf_per_share", "mv_per_share"])
    ws = wb.create_sheet("Summary")
    MU.write_triangulation(ws, wb, 1, {})
    w = {ws.cell(r, 1).value: ws.cell(r, 3).value for r in range(1, ws.max_row + 1)
         if ws.cell(r, 1).value in ("DCF (Gordon growth)", "Trading multiples of named peers")}
    assert round(sum(w.values()), 2) == 1
    assert abs(w["DCF (Gordon growth)"] / w["Trading multiples of named peers"] - 2) < 0.01


def test_summary_labels_and_formats_follow_the_currency():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "Value per share ($)"
    ws["A2"] = "Enterprise value ($m)"
    ws["B1"] = 40.43
    ws["B1"].number_format = B.FMT["usd2"]
    ws["A3"] = "=dcf_per_share"                    # a formula is never touched
    S._in_currency(ws, "EGP")
    assert ws["A1"].value == "Value per share (EGP)" and ws["A2"].value == "Enterprise value (EGP m)"
    assert "$" not in ws["B1"].number_format
    assert ws["A3"].value == "=dcf_per_share"


def test_dollar_models_keep_the_dollar_sign():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "Value per share ($)"
    ws["B1"].number_format = B.FMT["usd2"]
    for cur in ("USD", ""):
        S._in_currency(ws, cur)
        assert ws["A1"].value == "Value per share ($)" and "$" in ws["B1"].number_format
