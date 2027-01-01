"""The 60 visible changes of testkit/edit_exam.py: three on each workbook of edit_books.py, every operation of edit_office_file among them. What should have
changed is written by hand from what Excel does, never taken from what our tool gave. The format is told by `python testkit/edit_exam.py --help`."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edit_books as EB  # noqa: E402

BLUE = {"font": {"color": "0000FF"}}


def across(sheet: str, cols: str, lines: dict) -> dict:
    """{"Model!C2": formula} for {row: "={p}2*2"}: {c} is the column, {p} the one before it."""
    return {f"{sheet}!{c}{r}": v.format(c=c, p=chr(ord(c) - 1)) if isinstance(v, str) else v for r, v in lines.items() for c in cols}


def put(sheet, cell, value, **more) -> dict:
    return {"op": "set_cell", "sheet": sheet, "cell": cell, "value": value, **more}


def step(op, sheet, **more) -> dict:
    return {"op": op, "sheet": sheet, **more}


def period(sheet: str, c: str, lines: dict, others=None) -> list:
    """One more period with the steps there are: the column goes in, its heading and formulas are written, and the results that stand for the end are moved on."""
    col = [[v.format(c=c, p=chr(ord(c) - 1)) if isinstance(v, str) else v] for _, v in sorted(lines.items())]
    return [step("insert_columns", sheet, column=c), step("set_range", sheet, start=f"{c}1", values=col), *[put(*k.split("!"), v) for k, v in (others or {}).items()]]


DCF = [["USD m", 1, 2, 3], ["Free cash flow", 10, 11, 12], ["Discount period", 1, 2, 3], ["WACC", .1], ["Terminal growth", .02], ["Enterprise value", "=SUMPRODUCT(B2:D2/(1+B4)^B3:D3)+D2*(1+B5)/(B4-B5)/(1+B4)^D3"],
       ["Equity value", "=B6-20"], ["Diluted shares", 5], ["Value per share", "=B7/B8"]]


def _grid() -> dict:
    """add_sensitivity on DCF: 5 rates by 5 growths, each value per share worked out here on its own. How the formulas are written is the tool's affair."""
    sheet, own = "Sensitivity", {f"DCF!{'ABCD'[c]}{r}": v for r, row in enumerate(DCF, 1) for c, v in enumerate(row)}
    where = [f"{sheet}!{c}{r}" for r in range(6, 12) for c in "ABCDEF"] + [f"{sheet}!{c}" for c in ("A1", "A3", "B3", "C3", "A4", "B4", "C4", "A13", "B13", "A14")]

    def value(w, g):
        flows = DCF[1][1:]
        return (sum(f / (1 + w) ** n for n, f in enumerate(flows, 1)) + flows[-1] * (1 + g) / (w - g) / (1 + w) ** 3 - 20) / 5
    steps = [-.01, -.005, 0, .005, .01]
    return {"cells": {**own, **dict.fromkeys(where, "any")},
            "results": {f"{sheet}!{'BCDEF'[j]}{7 + i}": value(.1 + a, .02 + b) for i, a in enumerate(steps) for j, b in enumerate(steps)} | {f"{sheet}!B13": 0}}


# book: [(kind, operations, what should have changed)]
CASES = {
    "appendix": [
        ("change an input", [put("Inputs", "B2", 8)], {"cells": {"Inputs!B2": .08}, "says": ["8%"]}),
        ("insert a column", [step("insert_columns", "Model", column="D")], {"moves": [["Model", "col", 4, 1]]}),
        ("add a period by hand", period("Model", "E", {1: 2028, 2: "={p}2*(1+Inputs!$B$2)", 3: "={c}2*Inputs!$B$3", 4: -5, 5: "=SUM({c}3:{c}4)", 6: "=-{c}5*Inputs!$B$4", 7: "={c}5+{c}6"}, {"Summary!B2": "=SUM(Model!B7:E7)"}),
         {"moves": [["Model", "col", 5, 1]],
          "cells": {"Model!E1": 2028, "Model!E4": -5, "Summary!B2": "=SUM(Model!B7:E7)",
                    **across("Model", "E", {2: "={p}2*(1+Inputs!$B$2)", 3: "={c}2*Inputs!$B$3", 5: "=SUM({c}3:{c}4)", 6: "=-{c}5*Inputs!$B$4", 7: "={c}5+{c}6"})}})],
    "mixed": [
        ("fill a range", [step("set_range", "Inputs", start="B2", values=[[.03], [.65]])], {"cells": {"Inputs!B2": .03, "Inputs!B3": .65}}),
        ("insert a column", [step("insert_columns", "Months", column="D")], {"moves": [["Months", "col", 4, 1]]}),
        ("add a comment", [step("add_comment", "Months", cell="E2", text="Checked with the bank", author="Finance")], {"facts": {"note Months!E2": "Finance: Checked with the bank"}})],
    "monthly": [
        ("type over a formula", [put("Months", "H2", 240, replace_formula=True)], {"cells": {"Months!H2": 240}, "looks": {"Months!H2": BLUE}}),
        ("insert a row", [step("insert_rows", "Months", row=4)], {"moves": [["Months", "row", 4, 1]]}),
        ("add a period by hand", period("Months", "N", {1: "2027-01-01", 2: "={p}2*(1+Inputs!$B$2)", 3: "=-{c}2*Inputs!$B$3", 4: -12, 5: "=SUM({c}2:{c}4)"}, {"Summary!B1": "=SUM(Months!B5:N5)"}),
         {"moves": [["Months", "col", 14, 1]],
          "cells": {"Months!N1": "date 2027-01-01", "Months!N4": -12, "Summary!B1": "=SUM(Months!B5:N5)", **across("Months", "N", {2: "={p}2*(1+Inputs!$B$2)", 3: "=-{c}2*Inputs!$B$3", 5: "=SUM({c}2:{c}4)"})}})],
    "quarterly": [
        ("add a line", [step("add_row", "Inputs", values=["Tax", "25%"])], {"cells": {"Inputs!A5": "Tax", "Inputs!B5": .25}, "looks": {"Inputs!B5": {"number": "0%"}}}),
        ("rename a sheet", [step("rename_sheet", "Model", name="Plan 2026")], {"moves": [["Model", "rename", "Plan 2026"]]}),
        ("add a period by hand", period("Model", "F", {1: "Q1 27E", 2: "={p}2*(1+Inputs!$B$2)", 3: "={c}2*Inputs!$B$3", 4: "=Inputs!$B$4", 5: "={c}3+{c}4", 6: "={p}6+{c}5"},
                                        {"Summary!B1": "=Model!F6", "Summary!B2": "=SUM(Model!B5:F5)"}),
         {"moves": [["Model", "col", 6, 1]],
          "cells": {"Model!F1": "Q1 27E", "Summary!B1": "=Model!F6", "Summary!B2": "=SUM(Model!B5:F5)",
                    **across("Model", "F", {2: "={p}2*(1+Inputs!$B$2)", 3: "={c}2*Inputs!$B$3", 4: "=Inputs!$B$4", 5: "={c}3+{c}4", 6: "={p}6+{c}5"})}})],
    "down": [
        ("delete a row", [step("delete_rows", "Plan", row=5)], {"moves": [["Plan", "row", 5, -1]]}),
        ("insert a row", [step("insert_rows", "Plan", row=4, count=2)], {"moves": [["Plan", "row", 4, 2]]}),
        ("add a period by hand", [step("insert_rows", "Plan", row=6), step("set_range", "Plan", start="A6", values=[[2030, "=B5*(1+Inputs!$B$2)", "=B6*Inputs!$B$3", -4, "=C6+D6"]]), put("Summary", "B1", "=SUM(Plan!E2:E6)")],
         {"moves": [["Plan", "row", 6, 1]],
          "cells": {"Plan!A6": 2030, "Plan!B6": "=B5*(1+Inputs!$B$2)", "Plan!C6": "=B6*Inputs!$B$3", "Plan!D6": -4, "Plan!E6": "=C6+D6", "Summary!B1": "=SUM(Plan!E2:E6)"}})],
    "arabic": [
        ("change an input", [put("المدخلات", "B2", "١٢٪")], {"cells": {"المدخلات!B2": .12}, "looks": {"المدخلات!B2": {"number": "0%"}}}),
        ("insert a column", [step("insert_columns", "النموذج", column="C")], {"moves": [["النموذج", "col", 3, 1]]}),
        ("add a period by hand", period("النموذج", "E", {1: "٢٠٢٨", 2: "={p}2*(1+المدخلات!$B$2)", 3: "={c}2*المدخلات!$B$3"}, {"الملخص!B1": "=SUM(النموذج!B3:E3)"}),
         {"moves": [["النموذج", "col", 5, 1]],
          "cells": {"النموذج!E1": 2028, "النموذج!E2": "=D2*(1+المدخلات!$B$2)", "النموذج!E3": "=E2*المدخلات!$B$3", "الملخص!B1": "=SUM(النموذج!B3:E3)"}, "note": "digits that are typed are a number, as in Excel; the headings before it are text"})],
    "french": [
        ("change an input", [put("Hypothèses", "B2", "3,5%")], {"cells": {"Hypothèses!B2": .035}, "looks": {"Hypothèses!B2": {"number": "0.0%"}}}),
        ("delete a column", [step("delete_columns", "Résultat", column="C")], {"moves": [["Résultat", "col", 3, -1]]}),
        ("add a period by hand", [step("insert_columns", "Résultat", column="D", count=2), step("set_range", "Résultat", start="D1", values=[["T3 2026", "T4 2026"], *[[v.format(c=c, p=p) for p, c in ("CD", "DE")] for v in ("={p}2*(1+Hypothèses!$B$2)", "=-{c}2*Hypothèses!$B$3", "={c}2+{c}3")]]),
                                   put("Synthèse", "B1", "=SUM(Résultat!B4:E4)")],
         {"moves": [["Résultat", "col", 4, 2]],
          "cells": {"Résultat!D1": "T3 2026", "Résultat!E1": "T4 2026", "Synthèse!B1": "=SUM(Résultat!B4:E4)",
                    **across("Résultat", "DE", {2: "={p}2*(1+Hypothèses!$B$2)", 3: "=-{c}2*Hypothèses!$B$3", 4: "={c}2+{c}3"})}})],
    "table": [
        ("add a line", [step("add_row", "Orders", values=["R-7", 10, 12.5])],
         {"cells": {"Orders!A8": "R-7", "Orders!B8": 10, "Orders!C8": 12.5, "Orders!D8": "=Orders[[#This Row],[Units]]*Orders[[#This Row],[Price]]"},
          "facts": {"table Orders": {"on": "Orders!A1:D8", "columns": ["Order", "Units", "Price", "Amount"], "formulas": {}, "totals": {}, "filter": "A1:D8"}}}),
        ("change an input", [put("Orders", "B3", 11)], {"cells": {"Orders!B3": 11}}),
        ("clear a cell", [step("clear_cell", "Orders", cell="C4")], {"cells": {"Orders!C4": None}})],
    "arrays": [
        ("change an input", [put("S", "B2", 600)], {"cells": {"S!B2": 600}, "results": {"S!B9": 30, "S!B10": 60, "S!B11": 90}, "note": "B9:B11 is a what-if table: 5%, 10% and 15% of the loan"}),
        ("insert a column", [step("insert_columns", "S", column="E")], {"moves": [["S", "col", 5, 1]]}),
        ("must be refused", [step("delete_rows", "S", row=3)], {"refused": True})],
    "pivot": [
        ("change an input", [put("Sales", "C2", 11)], {"cells": {"Sales!C2": 11}}),
        ("add a line", [step("add_row", "Sales", values=["East", "Bread", 50])],
         {"cells": {"Sales!A6": "East", "Sales!B6": "Bread", "Sales!C6": 50, "Summary!B1": "=SUM(Sales!C2:C6)"}}),
        ("set a width", [step("set_column_width", "Sales", column="A", width=18)], {"facts": {"column Sales!A": {"width": 18}}})],
    "merged": [
        ("insert a column", [step("insert_columns", "Plan", column="C")], {"moves": [["Plan", "col", 3, 1]]}),
        ("format cells", [step("set_format", "Plan", range="B4:E6", format="#,##0.0")], {"looks": {"Plan!B4:E6": {"number": "#,##0.0"}}}),
        ("delete a row", [step("delete_rows", "Plan", row=5)], {"moves": [["Plan", "row", 5, -1]]})],
    "hidden": [
        ("insert a row", [step("insert_rows", "Model", row=4)], {"moves": [["Model", "row", 4, 1]]}),
        ("add one more like it", [{"op": "add_like", "like": "Revenue: Americas", "name": "Revenue: Africa", "inputs": [{"sheet": "Model", "cell": "B4", "value": 50}]}],
         {"moves": [["Model", "row", 5, 1]], "cells": {"Model!A5": "Revenue: Africa", "Model!B5": 50, **across("Model", "CDEFG", {5: "={p}5*(1+Inputs!$B$2)"}), **across("Model", "BCDEFG", {6: "=SUM({c}2:{c}5)"})}}),
        ("delete a sheet", [step("delete_sheet", "Checks")], {"moves": [["Checks", "delete"]]})],
    "names": [
        ("change an input", [put("Inputs", "B2", .08)], {"cells": {"Inputs!B2": .08}}),
        ("insert a column", [step("insert_columns", "Model", column="C")], {"moves": [["Model", "col", 3, 1]]}),
        ("rename a sheet", [step("rename_sheet", "Model", name="Plan")], {"moves": [["Model", "rename", "Plan"]]})],
    "linked": [
        ("change an input", [put("Model", "C3", -43)], {"cells": {"Model!C3": -43}}),
        ("insert a row", [step("insert_rows", "Model", row=3)], {"moves": [["Model", "row", 3, 1]]}),
        ("add a sheet", [{"op": "add_sheet", "name": "Notes"}, put("Notes", "A1", "Read me")], {"moves": [["Notes", "add"]], "cells": {"Notes!A1": "Read me"}})],
    "settings": [
        ("change an input", [put("Inputs", "B3", 55)], {"cells": {"Inputs!B3": 55}}),
        ("freeze panes", [step("freeze_panes", "Cash", cell="B2")], {"facts": {"panes of Cash": "B2"}}),
        ("insert a column", [step("insert_columns", "Cash", column="C")], {"moves": [["Cash", "col", 3, 1]]})],
    "macros": [
        ("change an input", [put("Inputs", "B2", "8%")], {"cells": {"Inputs!B2": 8}}),
        ("insert a column", [step("insert_columns", "Model", column="C")], {"moves": [["Model", "col", 3, 1]]}),
        ("add a period by hand", period("Model", "E", {1: 2029, 2: "={p}2*(1+Inputs!$B$2/100)", 3: "={c}2*Inputs!$B$3/100", 4: "=-{c}3*Inputs!$B$4/100", 5: "={c}3+{c}4"}),
         {"moves": [["Model", "col", 5, 1]],
          "cells": {"Model!E1": 2029, **across("Model", "E", {2: "={p}2*(1+Inputs!$B$2/100)", 3: "={c}2*Inputs!$B$3/100", 4: "=-{c}3*Inputs!$B$4/100", 5: "={c}3+{c}4"})}})],
    "rich": [
        ("change an input", [put("Inputs", "B2", .08)], {"cells": {"Inputs!B2": .08}}),
        ("insert a column", [step("insert_columns", "Model", column="C")], {"moves": [["Model", "col", 3, 1]]}),
        ("add a line", [step("add_row", "Orders", values=["East", 4])],
         {"cells": {"Orders!A5": "East", "Orders!B5": 4}, "facts": {"table Orders": {"on": "Orders!A1:B5", "columns": ["Region", "Amount"], "formulas": {}, "totals": {}, "filter": "A1:B5"}}})],
    "export": [
        ("change an input", [put("Export", "B4", 109)], {"cells": {"Export!B4": 109}}),
        ("delete a column", [step("delete_columns", "Export", column="F")], {"moves": [["Export", "col", 6, -1]]}),
        ("add a sensitivity table", [{"op": "add_sheet", "name": "DCF"}, step("set_range", "DCF", start="A1", values=DCF), {"op": "add_sensitivity", "fcf_sheet": "DCF"}],
         {"moves": [["DCF", "add"], ["Sensitivity", "add"]], **_grid()})],
    "tracker": [
        ("add a line", [step("add_row", "Invoices", values=["INV-031", "2026-05-10", "Rent", 340, "No"])],
         {"moves": [["Invoices", "row", 32, 1]],
          "cells": {"Invoices!A32": "INV-031", "Invoices!B32": "date 2026-05-10", "Invoices!C32": "Rent", "Invoices!D32": 340, "Invoices!E32": "No", "Invoices!D33": "=SUM(D2:D32)",
                    **{f"By type!B{r}": f"=SUMIF(Invoices!C2:C32,A{r},Invoices!D2:D32)" for r in (2, 3, 4)}},
          "facts": {"column Invoices!B": "any"}, "note": "the column of dates is too narrow for one, so it may get wider"}),
        ("fill a range", [step("set_range", "Invoices", start="D5", values=[[200], [210]])], {"cells": {"Invoices!D5": 200, "Invoices!D6": 210}}),
        ("delete a row", [step("delete_rows", "Invoices", row=6, count=2)], {"moves": [["Invoices", "row", 6, -2]]})],
    "large": [
        ("change an input", [put("Inputs", "B2", .022)], {"cells": {"Inputs!B2": .022}}),
        ("insert a row", [step("insert_rows", "Unit 1", row=10)], {"moves": [["Unit 1", "row", 10, 1]]}),
        ("set a height", [step("set_row_height", "Group", row=3, height=24)], {"facts": {"row Group!3": {"height": 24}}})],
}


def cases() -> list:
    out = []
    for book, some in CASES.items():
        out += [{"id": f"{book} {n}", "file": f"{book}.xls{'m' if book == 'macros' else 'x'}", "kind": kind, "operations": steps, **more} for n, (kind, steps, more) in enumerate(some, 1)]
    return out


def write(folder: Path) -> None:
    """The workbooks and cases.json in a folder, as anybody who sets an exam would write them."""
    for name in EB.BOOKS:
        EB.make(name, folder)
    (Path(folder) / "cases.json").write_text(json.dumps(cases(), ensure_ascii=False, indent=1), encoding="utf-8")
