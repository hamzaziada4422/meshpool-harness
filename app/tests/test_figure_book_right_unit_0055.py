"""The unit written beside a figure is the unit of that figure: a currency column with a scale or a currency in the heading, an exchange rate, a year, a
unit line in German or Spanish. When it is not sure the figure has none. Invented companies; no model; no network."""
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import book as B  # noqa: E402
from engines.sheets import said as S  # noqa: E402
from engines.sheets import units as U  # noqa: E402


def figs(tmp_path, rows, title="Cash", fmt=None):
    wb = Workbook()
    ws = wb.active
    ws.title = title
    for r in rows:
        ws.append(r)
    for a, f in (fmt or {}).items():
        ws[a].number_format = f
    wb.save(tmp_path / "Book.xlsx")
    return {f["cell"]: f for f in B.build(tmp_path / "Book.xlsx")}


CASH = [["Account", "Currency", "Balance (m)", "Rate to USD", "Balance ($m)"], ["London", "GBP", 14.2, 1.27, "=C2*D2"], ["Frankfurt", "EUR", 31.5, 1.08, "=C3*D3"],
        ["Cairo", "EGP", 640, .0205, "=C4*D4"], ["New York", "USD", 22.4, 1, "=C5*D5"]]


@pytest.mark.parametrize("cell, says", [("C2", "\u00a314.2m"), ("C3", "\u20ac31.5m"), ("C4", "EGP 640m"), ("E2", "$18m"), ("E3", "$34m"), ("E4", "$13.1m"), ("D2", "1.27"), ("D4", "0.0205"), ("D5", "1")])
def test_a_currency_column_and_a_heading_each_say_their_part(tmp_path, cell, says):
    """The sheet's words are known and offered to the reader of the book; the number is written as its cell shows it, without them."""
    f = figs(tmp_path, CASH, fmt={"D4": "0.0000"})[cell]
    assert cell[0] == "D" or B.show({**f, "own": f["unit"]}).replace(".0m", "m") == says, f
    assert f["loose"] and not f["own"] and B.show(f).replace("1.00", "1").removesuffix(".0") == says.strip("$\u00a3\u20acEGPm ")


@pytest.mark.parametrize("head, title, unit", [
    ("Balance", "Cash, \u00a3000", "\u00a3k"), ("Balance", "Cash, $m", ""), ("Balance", "Cash", "\u00a3"), ("Balance ('000)", "Cash", "\u00a3k"), ("Balance (EUR k)", "Cash", "\u20ack")])
def test_a_currency_column_beside_what_the_sheet_says(tmp_path, head, title, unit):
    rows = [[title], [], ["Account", "Currency", head], ["London", "GBP", 1420], ["Leeds", "GBP", 310]]
    assert figs(tmp_path, rows)["C4"]["unit"] == unit                                    # pounds in a sheet of $m: which scale, nobody knows


def test_a_unit_column_still_says_the_unit(tmp_path):
    got = figs(tmp_path, [["Inputs, $m"], [], ["Item", "Value", "Unit"], ["Price", 14, "\u00a3"], ["Loan", 85, "$m"], ["Margin", 325, "bps"]])
    assert [got[c]["unit"] for c in ("B4", "B5", "B6")] == ["\u00a3", "$m", "bps"]


def test_years_under_several_cases_are_years(tmp_path):
    rows = [["$m", "Base", "Base", "Base", "Downside", "Downside", "Downside"], ["", 2026, 2027, 2028, 2026, 2027, 2028], ["EBITDA", 18.4, 19.6, 21.2, 13.8, 14.7, 15.9],
            ["DSCR", 1.64, 1.69, 1.75, 1.23, 1.27, 1.31]]
    got = figs(tmp_path, rows, "Cases")
    assert "B2" not in got and [got["F3"][k] for k in ("case", "date", "unit")] == ["Downside", "2027", "$m"]
    book = list(got.values())
    assert B.fill("{{DSCR | Downside | 2027}} and {{DSCR | 2027 | Base}}", book)[0] == "1.27 and 1.69"


def test_a_year_that_was_not_seen_as_one_takes_no_unit(tmp_path):
    got = figs(tmp_path, [["\u00a3m"], ["Name", "Start", "Value"], ["Founded", 2019, 12.5], ["Opened", 1987, 3.5]], "Sites")
    assert got["B3"]["loose"] and B.show(got["B3"]) == "2019" and got["C3"]["unit"] == "\u00a3m"


@pytest.mark.parametrize("line, unit", [
    ("Angaben in Tsd. \u20ac", "\u20ack"), ("Werte in Tsd. \u20ac", "\u20ack"), ("Alle Werte in TEUR", "\u20ack"), ("in T\u20ac", "\u20ack"), ("Angaben in Mio. \u20ac", "\u20acm"), ("Werte in Mrd. EUR", "\u20acbn"),
    ("Cifras en miles de euros", "\u20ack"), ("Miles de euros", "\u20ack"), ("Cifras en millones de euros", "\u20acm"), ("Valores em milhares de euros", "\u20ack"), ("Importi in migliaia di euro", "\u20ack"),
    ("Bedragen in duizenden euro", "\u20ack"), ("Montants en k\u20ac", "\u20ack"), ("\u0627\u0644\u0645\u0628\u0627\u0644\u063a \u0628\u0622\u0644\u0627\u0641 \u0627\u0644\u062f\u0631\u0627\u0647\u0645", "AEDk".replace("AEDk", "AED k")),
    ("Distance in miles", ""), ("Miles from the depot", ""), ("Mrs Tausend", "")])
def test_a_unit_line_in_the_language_of_the_sheet(line, unit):
    assert U.parse_unit(line, loose=True) == unit


@pytest.mark.parametrize("line, row, unit", [("Angaben in Tsd. \u20ac", "Umsatz", "\u20ack"), ("Cifras en miles de euros", "Ventas", "\u20ack"), ("Miles de euros", "Ventas", "\u20ack")])
def test_a_sheet_with_such_a_line(tmp_path, line, row, unit):
    got = figs(tmp_path, [["Feinwerk Lahr"], [line], [], ["", 2026, 2027], [row, 48200, 51300]], "Plan")
    assert got["B5"]["unit"] == unit


@pytest.mark.parametrize("text, value, cur, kind", [
    ("Das Unternehmen hat 640.000 Mitarbeiter.", 640000, "", "num"), ("La empresa tiene 1.240.000 clientes activos.", 1240000, "", "num"), ("Der Umsatz liegt bei 48,2 Mio. \u20ac.", 48.2e6, "\u20ac", "money"),
    ("Das Lager bindet 90 Mio. \u20ac", 90e6, "\u20ac", "money"), ("Das Lager bindet 95,5 Mio. \u20ac", 95.5e6, "\u20ac", "money"), ("El plan cuesta 45 millones de euros", 45e6, "\u20ac", "money"),
    ("Las ventas fueron de 18,45 millones de euros", 18.45e6, "\u20ac", "money"), ("Las ventas fueron de 120 mil euros", 120e3, "\u20ac", "money"), ("Kosten von 1.234,56 \u20ac", 1234.56, "\u20ac", "money"),
    ("Chaque fermeture co\u00fbte 72 000 \u20ac", 72000, "\u20ac", "money"), ("\u0628\u0644\u063a \u0635\u0627\u0641\u064a \u0627\u0644\u0631\u0628\u062d 58 \u0623\u0644\u0641 \u062f\u0631\u0647\u0645", 58000, "AED", "money"),
    ("The company gained \u20ac1,874 million", 1874e6, "\u20ac", "money"), ("Un pr\u00eat de 12.500 \u20ac", 12500, "\u20ac", "money"), ("Schulden von 3,4 Mrd. \u20ac", 3.4e9, "\u20ac", "money"),
    ("The rate is 1.270 today", 1.27, "", "num"), ("A beta of 1.250 and cover of 1.31x", 1.25, "", "num"), ("The lorry drove 45 miles", 45, "", "num"), ("Umsatz 48.200 Tsd. \u20ac, 3,5 % mehr", 48.2e6, "\u20ac", "money")])
def test_a_figure_in_a_sentence_has_its_size(text, value, cur, kind):
    m = S.mentions(text)[0]
    assert (round(m.value, 4), m.cur, m.kind) == (value, cur, kind) and text[m.start:m.end] == m.text


def test_the_other_figure_of_the_sentence_is_not_lost():
    assert [round(m.value, 4) for m in S.mentions("Umsatz 48.200 Tsd. \u20ac, 3,5 % mehr als 2025.")] == [48.2e6, .035]


@pytest.mark.parametrize("title,rows,units", [
    ("Ageing (USD)", [["Customer", "Current", "30 days"], ["Harlow", 1200, 300], ["Penn", 900, 50]], {"B2": "$", "C3": "$"}),
    ("Data", [["Item", "Value USD"], ["Loan", 1200], ["Margin on sales", .08], ["Number of staff", 12]], {"B2": "$", "B3": "$", "B4": "$"}),
    ("Daten", [["Region", "Umsatz in Mio. EUR"], ["Nord", 12.5], ["S\u00fcd", 13.5]], {"B2": "\u20acm", "B3": "\u20acm"}),
    ("Daten", [["Jahr", "Umsatz in Mio. EUR"], ["Nord", 12.5]], {"B2": "\u20acm"}),
    ("Cash", [["\u00a3m"], ["Bank", "Balance", "Cash in USD"], ["Harlow", 12.5, 3.4], ["Penn", 1.5, 8.1]], {"B3": "\u00a3m", "C3": ""}),       # dollars, or pounds held as dollars: nobody knows
    ("Cash", [["$m"], ["Bank", "Cash USD"], ["Harlow", 12.5]], {"B3": "$m"}),
    ("Rates", [["Currency", "Rate USD"], ["Pound", 1.27], ["Euro", 1.08]], {"B2": "$", "B3": "$"}),
    ("Desk", [["Pair", "Buy USD", "Go to the TOP"], ["Harlow", 5, 3]], {"C2": ""})])
def test_a_currency_at_the_end_of_a_heading_or_in_the_name_of_the_sheet(tmp_path, title, rows, units):
    got = figs(tmp_path, rows, title)
    assert {c: got[c]["unit"] for c in units} == units
    assert all(got[c].get("loose") and not set("$\u00a3\u20ac%x") & set(B.show(got[c])) for c in units if units[c])          # what the heading says may not mean this line, so it is not written
