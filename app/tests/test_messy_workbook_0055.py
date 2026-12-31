"""A finance person's own workbook as it comes: hidden rows, merged heads, one tab in thousands and one in millions, notes, a limited cell and
names. One figure is asked for. Nothing else may change, and the app has nothing to say about how the person keeps their file, but for one thing: a
total takes in a hidden row called "dont use", 900 of the EBITDA of 2024. That is asked, once, and nothing is mended (30 Dec 2026)."""
from __future__ import annotations

import openpyxl
import pytest
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from meshpool_harness import office_runtime
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.office_finish import Gate, check_file

pytestmark = pytest.mark.skipif(not office_runtime.find_soffice(), reason="needs LibreOffice")


def _messy(p):
    wb = openpyxl.Workbook()
    a = wb.active
    a.title = "P&L k"
    a["A1"] = "Marsa Foods, EUR thousands"
    a.merge_cells("A1:F1")
    a["A1"].alignment = Alignment(horizontal="center")
    a["B2"], a["D2"] = "Actual", "Plan"
    a.merge_cells("B2:C2")
    a.merge_cells("D2:F2")
    for c, h in zip("BCDEF", (2024, 2025, "2026 v1", "2026 v2", "2027")):
        a[f"{c}3"] = h
    rows = (("sales", (41200, 43950, 46100, 45800, 48200)), ("old channel (dont use)", (900, 0, 0, 0, 0)), ("cost of goods", (-24100, -25300, -26900, -26500, -27800)),
            ("staff", (-8200, -8650, -9100, -9150, -9500)), ("one off - see Karim", (0, -410, 0, 0, 0)))
    for r, (name, vals) in enumerate(rows, 4):
        a[f"A{r}"] = name
        for c, v in zip("BCDEF", vals):
            a[f"{c}{r}"] = v
            a[f"{c}{r}"].number_format = "#,##0;(#,##0)" if r % 2 else "#,##0"
    a["A9"] = "EBITDA"
    for c in "BCDEF":
        a[f"{c}9"] = f"=SUM({c}4:{c}8)"
        a[f"{c}9"].font = Font(name="Arial", size=9, bold=True)
    a.row_dimensions[5].hidden = True
    a.column_dimensions["D"].hidden = True
    a.column_dimensions["A"].width = 31.5
    a["F4"].fill = PatternFill("solid", fgColor="FFFF99")
    a["F4"].comment = Comment("agreed with the plant", "finance")
    a.freeze_panes = "B4"
    limit = DataValidation(type="whole", operator="greaterThan", formula1="0")
    a.add_data_validation(limit)
    limit.add("F4")
    a.conditional_formatting.add("B9:F9", CellIsRule(operator="lessThan", formula=["9000"], font=Font(color="FF0000")))
    b = wb.create_sheet("Debt m")
    b["A1"] = "EUR millions"
    for r, (k, v) in enumerate((("Term loan", 21.5), ("Overdraft", 3.25), ("Cash", -1.9)), 3):
        b[f"A{r}"], b[f"B{r}"] = k, v
    b["A7"], b["B7"] = "Net debt / EBITDA 2025", "=SUM(B3:B5)*1000/'P&L k'!C9"
    b["B7"].number_format = '0.0"x"'
    old = wb.create_sheet("old")
    old["A1"] = "leave"
    old.sheet_state = "hidden"
    wb.defined_names["EBITDA_25"] = DefinedName("EBITDA_25", attr_text="'P&L k'!$C$9")
    wb.save(p)
    O.edit_office_file(p.name, [{"op": "set_cell", "sheet": "old", "cell": "A2", "value": "x"}])      # the values of its formulas, as Excel saves them
    return p


def _all(p):
    """Everything a person sees or relies on, cell by cell and tab by tab."""
    wb, val, out = openpyxl.load_workbook(p), openpyxl.load_workbook(p, data_only=True), {}
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None or c.has_style:
                    out[ws.title, c.coordinate] = (c.value, val[ws.title][c.coordinate].value, c.number_format, c.font.b, c.font.name, c.font.sz, c.fill.fgColor.rgb,
                                                   c.alignment.horizontal, c.comment.text if c.comment else "")
        out[ws.title, "tab"] = (ws.sheet_state, str(ws.freeze_panes), sorted(map(str, ws.merged_cells.ranges)), {k: (d.hidden, d.width) for k, d in ws.column_dimensions.items()},
                                {k: d.hidden for k, d in ws.row_dimensions.items() if d.hidden}, [(str(d.sqref), d.type, d.formula1) for d in ws.data_validations.dataValidation],
                                [str(k.sqref) for k in ws.conditional_formatting])
    out["names"] = {k: v.attr_text for k, v in wb.defined_names.items()}
    out["order"] = wb.sheetnames
    return out


@pytest.fixture
def proj(tmp_path, monkeypatch):
    d = tmp_path / "proj"
    d.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(d), raising=False)
    return d


@pytest.mark.parametrize("how", ["edit tool", "script"])
def test_one_figure_is_changed_and_nothing_else(proj, tmp_path, how):
    p = _messy(proj / "plan marsa FINAL (2).xlsx")
    sent = tmp_path / "sent" / p.name
    sent.parent.mkdir()
    sent.write_bytes(p.read_bytes())
    was = _all(p)
    if how == "edit tool":
        text, failed = O.edit_office_file(p.name, [{"op": "set_cell", "sheet": "P&L k", "cell": "E4", "value": 45200}])
        assert not failed, text
    else:                                                      # the model's own script, and the app works the results out
        from meshpool_harness import xl_values
        before = p.read_bytes()
        wb = openpyxl.load_workbook(p)
        wb["P&L k"]["E4"] = 45200
        wb.save(p)
        xl_values.fill(p, before=before)
    now = _all(p)
    assert {k for k in was.keys() | now.keys() if was.get(k) != now.get(k)} == {("P&L k", "E4"), ("P&L k", "E9")}
    assert now["P&L k", "E9"][:2] == ("=SUM(E4:E8)", 9550)
    got = check_file(proj, p.name, request="change 2026 v2 sales to 45,200", new=False, sent=[sent])
    assert got["fails"] == [] and [(x["where"], x["level"], x["kind"]) for x in got.get("tell") or []] == [("P&L k!B9", "question", "hidden row or column in a sum")], got
    done, mine = "Sales in 2026 v2 are now 45,200.", p.read_bytes()
    gate = Gate(proj, 0, request="change 2026 v2 sales to 45,200", before={p.name}, sent=[sent])
    ask = gate.step(done)
    assert "P&L k!B9" in ask and "Leave it as it is in the file" in ask and "could not be worked out" not in ask, ask
    assert gate.step(done) == "" and gate.note == "" and p.read_bytes() == mine, gate.note
    (under,) = gate.asks[0]["lines"]                                        # in the line of checks under the answer
    assert "and it may be meant" in under and "900 of the total comes from there." in under, under
    said = f"{done} EBITDA for 2024 (P&L k!B9) takes in the hidden row 5, old channel (dont use), 900. Is that meant?"
    assert Gate(proj, 0, request="change 2026 v2 sales to 45,200", before={p.name}, sent=[sent]).step(said) == ""


def test_a_row_put_in_moves_the_sums_and_keeps_what_is_hidden(proj):
    p = _messy(proj / "plan.xlsx")
    text, failed = O.edit_office_file(p.name, [{"op": "insert_rows", "sheet": "P&L k", "row": 7, "count": 1},
                                              {"op": "set_cell", "sheet": "P&L k", "cell": "A7", "value": "energy"}, {"op": "set_cell", "sheet": "P&L k", "cell": "C7", "value": -500}])
    assert not failed, text
    wb, v = openpyxl.load_workbook(p), openpyxl.load_workbook(p, data_only=True)
    ws = wb["P&L k"]
    assert ws["C10"].value == "=SUM(C4:C9)" and v["P&L k"]["C10"].value == 9090
    assert ws.row_dimensions[5].hidden and not ws.row_dimensions[6].hidden and ws.column_dimensions["D"].hidden
    assert wb["Debt m"]["B7"].value == "=SUM(B3:B5)*1000/'P&L k'!C10" and wb.defined_names["EBITDA_25"].attr_text == "'P&L k'!$C$10"
    assert sorted(map(str, ws.merged_cells.ranges)) == ["A1:F1", "B2:C2", "D2:F2"] and wb["old"].sheet_state == "hidden"


@pytest.mark.parametrize("asked, got", [("Teaser (Arabic).docx", "Teaser (Arabic).docx"), ("Smith & Co, P&L [v2].docx", "Smith & Co, P&L [v2].docx"),
                                        ("Zaytouna's plan.docx", "Zaytouna's plan.docx"), ('a:b|c?"d".docx', "a_b_c__d_.docx"), ("../x/y.docx", "y.docx")])
def test_a_name_with_brackets_is_kept_as_it_was_asked_for(asked, got):
    """"Teaser (Arabic).docx" was saved as "Teaser _Arabic_.docx", without a word. Only what a file system can't take is replaced."""
    assert O._safe_name(asked, "Document.docx", ".docx") == got


def test_no_short_text_in_a_cell_stops_the_reader_of_periods():
    """A note cell with an H and no digit ("h/a") stopped the whole workbook check, and the person read "IndexError"."""
    import itertools

    from engines.sheets import words as W
    marks = ["", "h", "H", "hy", "q", "fy", "m", "y", "w", "1", "2", "26", "2026", "/", "-", ".", " ", "'", "a", "e", "٣"]
    for n in (1, 2, 3):
        for x in itertools.product(marks, repeat=n):
            W.period("".join(x))
    assert W.period("H1 2026") and W.period("h") is None


def test_an_effect_in_money_is_no_ratio_and_a_named_rate_is_no_currency(tmp_path):
    """A price, volume and yield split of a milk cost was right, and the check called its yield effect a ratio, and an amount "at the
    budget dollar rate, EGP m" an amount in dollars (27 Dec 2026)."""
    from engines.sheets import words as W
    assert W.money_unit("Actual at budget dollar rate EGP m") == ("EGP", 1e6)
    assert W.money_unit("USD per EUR") is None and W.money_unit("USD m") == ("USD", 1e6)
    import openpyxl
    from engines.sheets import logic as L
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Calc"
    for row in [["Milk cost, October, EGP million"], ["Product", "Tonnes", "Budget kg per kg", "Actual kg per kg", "Price per kg", "Volume effect", "Yield effect", "Cost"],
                ["Fresh milk", 2190, 1.03, 1.04, 19.5, -4.2, "=B3*(D3-C3)*E3/1000", 50.3], ["Cheese", 560, 3.4, 3.55, 19.5, -5.3, "=B4*(D4-C4)*E4/1000", 43.9],
                ["Total", None, None, None, None, "=SUM(F3:F4)", "=SUM(G3:G4)", "=SUM(H3:H4)"], ["Price effect", 14.7], ["All effects", "=B6+F5+G5"],
                ["Flexed budget packaging EGP m", 13.83], ["Actual at budget dollar rate EGP m", 13.95], ["Usage effect", "=B9-B8"], ["Actual packaging EGP m", 14.9],
                ["Dollar rate effect (51.30 vs 48)", "=B11-B9"], ["Both effects", "=B10+B12"]]:
        ws.append(row)
    p = tmp_path / "milk.xlsx"
    wb.save(p)
    from engines.sheets.qa import recalc
    done = recalc(str(p), str(tmp_path / "out"))
    found = L.findings(openpyxl.load_workbook(p), openpyxl.load_workbook(done, data_only=True))
    assert not [f for f in found if "ratio" in str(f) or "currency" in str(f)], found


def test_a_sum_that_closes_at_zero_and_a_converted_amount_are_in_one_unit(tmp_path):
    """Under a right one-slide bridge the person read that "Yield effect (cost)" is a ratio and "Dollar rate effect (cost)" an amount in
    dollars. Both are EGP m: one is divided by a cell that holds 1,000,000, the other is dollars times the dollar rate, and both sums
    come to zero (27 Dec 2026)."""
    import openpyxl
    from engines.sheets import logic as L
    from engines.sheets.qa import recalc
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Costs"
    for row in [["Cost drivers, EGP m"], ["EGP per EGP million", 1000000], ["Milk at budget rates, kg", 5523700], ["Milk used, kg", 5654400], ["Budget price, EGP/kg", 19.5],
                ["Milk price, EGP/kg", 22.1], ["Budget cost, EGP m", "=B3*B5/B2"], ["Actual cost, EGP m", "=B4*B6/B2"], ["Yield effect (cost)", "=(B4-B3)*B5/B2"],
                ["Price effect (cost)", "=B4*(B6-B5)/B2"], ["Budget plus effects less actual", "=B7+B9+B10-B8"], ["Budget plus effects", "=B7+B9+B10"],
                ["Budget dollar rate", 48], ["Dollar rate paid", 51.3], ["Packaging, USD", 290605], ["Budget packaging, EGP m", "=B15*B13/B2"],
                ["Dollar rate effect (cost)", "=B15*(B14-B13)/B2"], ["Actual packaging, EGP m", "=B15*B14/B2"], ["Both less actual", "=B16+B17-B18"], ["Both", "=B16+B17"]]:
        ws.append(row)

    def found(name):
        p = tmp_path / name
        wb.save(p)
        return L.findings(openpyxl.load_workbook(p), openpyxl.load_workbook(recalc(str(p), str(tmp_path / name[:-5])), data_only=True))
    assert not [f for f in found("right.xlsx") if f["rule"] in ("ratio_in_sum", "currency")]
    ws["B20"] = "=B16+B15"                                       # dollars added to pounds as they stand
    ws["B21"], ws["A21"], ws["A22"], ws["B22"] = 0.12, "Yield, %", "Cost and yield, EGP m", "=B8+B21"
    ws["B21"].number_format = "0.0%"
    assert {f["rule"] for f in found("wrong.xlsx")} & {"scale", "currency"} and "ratio_in_sum" in {f["rule"] for f in found("wrong2.xlsx")}
