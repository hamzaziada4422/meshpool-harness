"""The figure book: every figure of a workbook with its name, value, unit, case, date, cell and origin (finance run, lane C).
A memo said 412 where the model said 399, a stress figure stood beside the base case, and an assumption was told as a fact: nothing in the
app knew what a number in a file was. The companies are invented."""
from __future__ import annotations

import hashlib
import sys
from datetime import date
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import book as B  # noqa: E402
from meshpool_harness import xl_values  # noqa: E402

NEEDS_LO = pytest.mark.skipif(not __import__("shutil").which("soffice"), reason="LibreOffice is not here")


def save(tmp_path, sheets, name="Model.xlsx", more=None) -> Path:
    """sheets: {title: rows}. more(wb) sets formats, merges and hidden rows."""
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(list(r))
    if more:
        more(wb)
    wb.save(tmp_path / name)
    return tmp_path / name


def at(figs, ref):
    return next(f for f in figs if f["id"] == ref)


def has(figs, ref, **want):
    f = at(figs, ref)
    assert {k: f[k] for k in want} == want, f
    return f


# ---- build ---------------------------------------------------------------------------------------------------------------
def test_periods_in_columns_with_a_unit_in_the_corner(tmp_path):
    p = save(tmp_path, {"Model": [["$m", "2026", "2027"], ["Revenue", 200, 220.5], ["EBITDA margin", 0.3, 0.31], ["DSCR", 1.2, 1.27]]},
             more=lambda wb: [wb["Model"].__getitem__(c).__setattr__("number_format", "0.0%") for c in ("B3", "C3")])
    figs = B.build(p)
    has(figs, "Model!C2", name="Revenue", date="2027", value=220.5, unit="$m", case="", sheet="Model", cell="C2", file="Model.xlsx")
    has(figs, "Model!B3", name="EBITDA margin", unit="%", value=0.3, date="2026")
    has(figs, "Model!C4", name="DSCR", loose=True, value=1.27)          # what "$m" means for it the sheet does not say
    assert not [f for f in figs if f["cell"] in ("B1", "C1")]                       # a year in a header is no figure


def test_periods_in_rows(tmp_path):
    p = save(tmp_path, {"History": [["Year", "Revenue ($m)", "Net debt / EBITDA (x)", "Growth (%)"], [2024, 90, 3.1, 4], [2025, 99, 2.8, 10], [2026, 104, 2.5, 5]]})
    figs = B.build(p)
    has(figs, "History!B3", name="Revenue", date="2025", value=99, unit="$m")
    has(figs, "History!C4", name="Net debt / EBITDA", date="2026", value=2.5, unit="x")
    has(figs, "History!D3", name="Growth", unit="%", value=0.10)                     # typed in points: the value is still ten percent


def test_cases_side_by_side_and_a_units_column(tmp_path):
    p = save(tmp_path, {"Scenarios": [["Item", "Unit", "Base", "Rents fall 30%"], ["Revenue 2029", "$m", 266.2, 186.3], ["Exit equity", "$m", 412.6, 301.0], ["DSCR", "x", 1.31, 0.88]]})
    figs = B.build(p)
    has(figs, "Scenarios!D3", name="Exit equity", case="Rents fall 30%", value=301.0, unit="$m")
    has(figs, "Scenarios!C4", name="DSCR", case="Base", unit="x")
    assert at(figs, "Scenarios!C2")["date"] == "2029"


def test_cases_down_the_side(tmp_path):
    def fmt(wb):
        ws = wb["Cases"]
        for r in (2, 3, 4):
            ws[f"B{r}"].number_format, ws[f"C{r}"].number_format, ws[f"D{r}"].number_format = '$#,##0.0', '0.0%', '0.00"x"'
    p = save(tmp_path, {"Cases": [["Case", "Exit equity", "IRR", "MOIC"], ["Base", 412.6, 0.21, 2.6], ["Mild", 350.2, 0.15, 2.1], ["Severe", 120.0, -0.04, 0.8]]}, more=fmt)
    figs = B.build(p)
    has(figs, "Cases!C4", name="IRR", case="Severe", unit="%", value=-0.04)
    has(figs, "Cases!D2", name="MOIC", case="Base", unit="x")


def test_cases_on_their_own_sheets(tmp_path):
    rows = lambda k: [["EUR m", "FY27", "FY28"], ["Revenue", 100 * k, 110 * k], ["EBITDA", 30 * k, 33 * k], ["Net debt", 80, 70], ["Capex", 9, 9]]  # noqa: E731
    p = save(tmp_path, {"Base case": rows(1), "Downside case": rows(.8), "Notes": [["Prepared by the team"]]})
    figs = B.build(p)
    has(figs, "Downside case!C2", name="Revenue", case="Downside case", date="FY28", value=88.0, unit="\u20acm")
    has(figs, "Base case!B3", case="Base case", date="FY27")


def test_merged_headers_and_hidden_rows(tmp_path):
    def more(wb):
        ws = wb["Plan"]
        ws.merge_cells("B1:C1"), ws.merge_cells("D1:E1")
        ws.row_dimensions[4].hidden = True
    p = save(tmp_path, {"Plan": [[None, "Base", None, "High rates", None], ["\u00a3k", "2027", "2028", "2027", "2028"], ["Interest", 40, 38, 55, 52], ["Swap cost", 1, 2, 3, 4]]}, more=more)
    figs = B.build(p)
    has(figs, "Plan!E3", name="Interest", case="High rates", date="2028", unit="\u00a3k", value=52)
    has(figs, "Plan!C3", case="Base", date="2028")
    assert at(figs, "Plan!C4").get("hidden") and not at(figs, "Plan!C3").get("hidden")


def test_other_year_ends(tmp_path):
    p = save(tmp_path, {"PL": [["USD mn", date(2026, 3, 31), date(2027, 3, 31), "LTM Sep-26", "2026/27", "Q1 2027"], ["Turnover", 10, 12, 11, 12.5, 3]]})
    figs = B.build(p)
    assert [at(figs, f"PL!{c}2")["date"] for c in "BCDEF"] == ["Mar 2026", "Mar 2027", "LTM Sep-26", "2026/27", "Q1 2027"]
    assert B.U.year_of("Mar 2027") == B.U.year_of("FY27") == B.U.year_of("2026/27") == 2027


def test_arabic(tmp_path):
    p = save(tmp_path, {"\u0627\u0644\u0646\u0645\u0648\u0630\u062c": [["\u0645\u0644\u064a\u0648\u0646 \u0631\u064a\u0627\u0644", "\u0662\u0660\u0662\u0666", "\u0662\u0660\u0662\u0667"], ["\u0627\u0644\u0625\u064a\u0631\u0627\u062f\u0627\u062a", 500, 540], ["\u0635\u0627\u0641\u064a \u0627\u0644\u0631\u0628\u062d", 50, 61.5]]})
    figs = B.build(p)
    f = next(x for x in figs if x["cell"] == "C3")
    assert (f["name"], f["date"], f["value"], f["unit"]) == ("\u0635\u0627\u0641\u064a \u0627\u0644\u0631\u0628\u062d", "2027", 61.5, "SAR m")


def test_french(tmp_path):
    p = save(tmp_path, {"Mod\u00e8le": [["en millions d'euros", "2026", "2027"], ["Chiffre d'affaires", 120, 131.4], ["R\u00e9sultat net", 8, 9]],
                        "Hypoth\u00e8ses": [["Hypoth\u00e8ses"], ["Taux d'int\u00e9r\u00eat", 0.055]]},
             more=lambda wb: setattr(wb["Hypoth\u00e8ses"]["B2"], "number_format", "0.0%"))
    figs = B.build(p)
    has(figs, "Mod\u00e8le!C2", name="Chiffre d'affaires", date="2027", value=131.4, unit="\u20acm")
    has(figs, "Hypoth\u00e8ses!B2", unit="%", **{"from": "assumed"})


def test_reported_worked_out_or_assumed(tmp_path):
    p = save(tmp_path, {"Inputs": [["Item", "Unit", "Value", "Type", "Source"], ["Revenue 2026", "$m", 200, "Reported", "Annual report 2026"], ["Growth", "%", 0.1, "Assumption", "Management plan"],
                                   ["Covenant", "x", 1.2, "Assumption", "Not disclosed"], ["Debt", "$m", 150, None, "Loan agreement"], ["Tax rate", "%", 0.21, None, None]],
                        "Model": [["$m", "2026", "2027"], ["Revenue", "=Inputs!C2", "=B2*(1+Inputs!$C$3)"], ["Tax", None, "=C2*Inputs!C6"]]})
    figs = B.build(p, recalc=False)
    has(figs, "Inputs!C2", source="Annual report 2026", **{"from": "reported"})
    has(figs, "Inputs!C3", name="Growth", **{"from": "assumed"})
    has(figs, "Inputs!C5", source="Loan agreement", **{"from": "reported"})
    has(figs, "Inputs!C6", **{"from": "assumed"})                                    # typed, no source, and the model runs on it
    assert B.told(at(figs, "Inputs!C3")) and not B.told(at(figs, "Inputs!C6"))       # only the first says so itself


@NEEDS_LO
def test_missing_formula_values_are_calculated_and_the_file_is_only_read(tmp_path):
    p = save(tmp_path, {"Inputs": [["Growth", 0.1], ["Revenue 2026 ($m)", 200]], "Model": [["$m", "2026", "2027"], ["Revenue", "=Inputs!B2", "=B2*(1+Inputs!B1)"]]})
    was = hashlib.sha1(p.read_bytes()).hexdigest()
    figs = B.build(p)
    has(figs, "Model!C2", value=pytest.approx(220.0), unit="$m", **{"from": "worked out"})
    has(figs, "Model!B2", value=200, **{"from": "assumed"})                          # a link is what its source is
    assert hashlib.sha1(p.read_bytes()).hexdigest() == was and xl_values._uncached(p)


def test_ratio_in_a_sheet_of_millions_has_no_currency(tmp_path):
    p = save(tmp_path, {"Model": [["$m", "2027"], ["Cash for debt service", 60], ["Interest", 12], ["Repayment", 30], ["Cover for the lender", "=B2/(B3+B4)"]]})
    wb = __import__("openpyxl").load_workbook(p)
    figs = B._figures(wb, {("Model", "B5"): 60 / 42}, "Model.xlsx")
    assert has(figs, "Model!B5", loose=True) and B.show(at(figs, "Model!B5")) == "1.4"


def test_a_sensitivity_grid_and_a_flat_list(tmp_path):
    def more(wb):
        ws = wb["Sens"]
        for c in "CDE":
            ws[f"{c}2"].number_format = "0.0%"
            for r in (3, 4):
                ws[f"{c}{r}"].number_format = "#,##0.00"
        for r in (3, 4):
            ws[f"B{r}"].number_format = "0.0%"
    p = save(tmp_path, {"Sens": [["Value per share (EGP), WACC by growth"], [None, None, 0.02, 0.025, 0.03], [None, 0.10, 20.1, 21.2, 22.5], [None, 0.11, 18.0, 18.9, 19.7]],
                        "Summary": [["USD mn. Five-year hold."], [], ["Exit equity value", 412.6], ["IRR", 0.214], ["Entry multiple (x)", 7.9]]}, more=more)
    figs = B.build(p)
    f = at(figs, "Sens!D4")
    assert f["name"].startswith("Value per share") and f["case"] == "11.0%, 2.5%" and f["unit"] == "EGP"
    has(figs, "Summary!B3", name="Exit equity value", unit="$m", case="", date="")
    assert has(figs, "Summary!B4", loose=True) and B.show(at(figs, "Summary!B4")) == "0.214"
    has(figs, "Summary!B5", name="Entry multiple", unit="x")


def test_a_broken_file_gives_no_figures(tmp_path):
    (tmp_path / "x.xlsx").write_bytes(b"not a workbook")
    assert B.build(tmp_path / "x.xlsx") == [] and B.build(tmp_path / "none.xlsx") == []
