"""What a unit is and when a written figure is the one of the sheet. A plan in thousands of pounds had its right figures called wrong in the
memo: "pounds", "per case" and "thousand cases" were no units to the app, and £350,000 was not the 350.077 a sheet in £k shows as 350."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import said as S  # noqa: E402
from engines.sheets import units as U  # noqa: E402

MONEY = {
    # by name, plural, code and sign, in any order
    "thousand pounds": "£k", "Thousands of pounds": "£k", "pounds, thousands": "£k", "£ thousand": "£k", "£'000": "£k", "GBP 000": "£k", "pounds sterling": "£", "£m": "£m",
    "millions of Egyptian pounds": "EGP m", "Canadian dollars": "CAD", "millions of riyals": "SAR m", "Qatari riyals, millions": "QAR m", "Swiss francs": "CHF", "million yen": "JPY m",
    "₹ million": "INR m", "THB m": "THB m", "KRW bn": "KRW bn", "XOF millions": "XOF m", "R$m": "BRL m", "trillion won": "KRW tn", "₦bn": "NGN bn", "Kenyan shillings": "KES",
    # French
    "en milliers de livres sterling": "£k", "millions de dollars canadiens": "CAD m", "milliers de francs suisses": "CHF k", "en millions d'euros": "€m", "millions de dirhams marocains": "MAD m",
    # Arabic
    "ألف جنيه": "EGP k", "بآلاف الجنيهات المصرية": "EGP k", "مليون ريال قطري": "QAR m", "ملايين الدولارات": "$m", "مليار درهم مغربي": "MAD bn", "مليون جنيه إسترليني": "£m", "بالمليون ريال": "SAR m",
}
COUNTED = {"thousand cases": 1e3, "'000 tonnes": 1e3, "million litres": 1e6, "thousands of cases": 1e3, "m shares": 1e6, "thousand cases a year": 1e3, "bn passenger km": 1e9,
           "milliers de caisses": 1e3, "millions de litres": 1e6, "ألف طن": 1e3, "آلاف الصناديق": 1e3, "مليون برميل": 1e6}
RATES = {"pounds per case": "£", "£ per case": "£", "£/case": "£", "$ per MWh": "$", "USD per barrel": "$", "£k per site": "£k", "EUR/tonne": "€", "€ par tonne": "€", "dollars a barrel": "$",
         "ريال لكل متر": "SAR", "جنيه للطن": "EGP", "EGP per share": "EGP", "£ thousand per shop a year": "£k"}


@pytest.mark.parametrize("text,unit", [*MONEY.items(), *RATES.items()])
def test_a_currency_with_or_without_a_scale(text, unit):
    assert U.parse_unit(text) == unit
    assert U.parse_unit(f"({text})") == unit


@pytest.mark.parametrize("text,scale", COUNTED.items())
def test_a_counted_thing_has_a_scale_and_no_currency(text, scale):
    u = U.parse_unit(text)
    assert u and not U.money(u) and U.size(u) == scale, u
    assert S.base({"value": 320.0, "unit": u}) == ("num", 320.0 * scale, "")


@pytest.mark.parametrize("text", ["Revenue", "Cost per case", "Cases", "Thousand Oaks", "Won", "Real terms", "All", "TOP", "Try again", "Cr", "Dr", "B shares", "m/m", "EUR/USD", "n/a", "Dollar General",
                                  "Livres", "Price per share", "Billion dollar companies", "Rand Capital", "Million Dollar Baby", "Kroger", "Management fee", "IRR", "SCR", "COP"])
def test_a_name_is_no_unit(text):
    assert U.parse_unit(text) == ""


@pytest.mark.parametrize("label,name,unit", [("Ingredients (pounds per case)", "Ingredients", "£"), ("Volumes, thousand cases", "Volumes", "thousand cases"), ("Yield (tonnes per hectare)", "Yield", "tonnes per hectare"),
                                             ("Running cost (thousands of pounds sterling)", "Running cost", "£k"), ("Price, $ per MWh", "Price", "$"), ("Output ('000 tonnes)", "Output", "thousand tonnes")])
def test_a_label_gives_its_unit(label, name, unit):
    assert U.label_unit(label) == (name, unit)


@pytest.mark.parametrize("title,unit", [("Thousands of pounds unless stated. Orchard Lane plan", "£k"), ("Plan 2026 to 2030, millions of riyals", "SAR m"), ("Prévisions en milliers de livres sterling", "£k"),
                                        ("الأرقام بآلاف الجنيهات", "EGP k"), ("Price per case, and costs in £k", "£k"), ("Pounds per case", "£"), ("Notes on the plan", "")])
def test_a_title_gives_its_unit(title, unit):
    assert U.parse_unit(title, loose=True) == unit


@pytest.mark.parametrize("name,yes", [("Price per case", True), ("Cost per MWh", True), ("Coût par tonne", True), ("Rent/sq ft", True), ("التكلفة لكل طن", True), ("Revenue", False), ("Personnel", False), ("Profit and loss", False)])
def test_a_rate_for_anything(name, yes):
    assert U.rate(name) is yes


# ---- a written figure and the one of the sheet -------------------------------------------------------------------------------
def fig(value, unit="£k", fmt="0", name="Cost of the line"):
    return {"id": "Plan!B2", "name": name, "value": value, "unit": unit, "format": fmt, "case": "", "date": "", "sheet": "Plan", "file": "Plan.xlsx", "from": "worked out"}


def fits(text, f):
    s = S.mentions(text)
    assert len(s) == 1, (text, s)
    return bool(S.Index([f]).fits(s[0]))


@pytest.mark.parametrize("text,yes", [
    ("£350,000", True), ("£350,077", True), ("£350k", True), ("£0.35 million", True), ("350,000 pounds", True), ("GBP 350,000", True), ("£350 thousand", True), ("350", True),
    ("£349,000", False), ("£351,000", False),                              # one unit of what the sheet shows, either way
    ("£400,000", False), ("£300,000", False), ("£360,000", False), ("£350,500", False), ("£35,000", False), ("$350,000", False)])
def test_zeros_at_the_end_are_rounding_as_far_as_the_sheet_shows(text, yes):
    assert fits(f"It costs {text} in all", fig(350.077)) is yes


@pytest.mark.parametrize("text,f,yes", [
    ("£350,100", fig(350.077, fmt="0.0"), True), ("£350,000", fig(350.077, fmt="0.0"), False), ("£350,000", fig(350.02, fmt="0.0"), True), ("£350,200", fig(350.077, fmt="0.0"), False),
    ("$413m", fig(412.6, "$m", "0.0"), True), ("$412,600,000", fig(412.6, "$m", "0.0"), True), ("$412,700,000", fig(412.6, "$m", "0.0"), False), ("$400m", fig(412.6, "$m", "0.0"), False),
    ("$4,600", fig(4587.3, "$"), False), ("$4,587", fig(4587.3, "$"), True), ("£2.65", fig(2.65, "£", "0.00"), True), ("£2.75", fig(2.65, "£", "0.00"), False),
    ("320,000 cases", fig(320.0, "thousand cases"), True), ("320 thousand cases", fig(320.0, "thousand cases"), True), ("321,000 cases", fig(320.0, "thousand cases"), False),
    ("1,234,000 tonnes", fig(1.2341, "million tonnes", "0.000"), True), ("1,235,000 tonnes", fig(1.2341, "million tonnes", "0.000"), False)])
def test_the_line_between_rounding_and_a_wrong_figure(text, f, yes):
    assert fits(f"It comes to {text} in all", f) is yes


@pytest.mark.parametrize("text,cur,value", [("It cost 1.2 million riyals.", "SAR", 1.2e6), ("It cost 350,000 pounds.", "£", 350000), ("Il a coûté 3 millions de dollars canadiens.", "CAD", 3e6),
                                            ("التكلفة 3.5 مليون ريال قطري.", "QAR", 3.5e6), ("It cost ₹250 million.", "INR", 2.5e8), ("It cost 40 million Swiss francs.", "CHF", 4e7), ("It cost KRW 5 trillion.", "KRW", 5e12)])
def test_a_figure_in_a_sentence_has_the_same_currencies(text, cur, value):
    s, = S.mentions(text)
    assert (s.kind, s.cur, s.value) == ("money", cur, pytest.approx(value))


def test_a_name_that_several_countries_share_fits_each_of_them():
    egp = fig(350.0, "EGP k")
    assert fits("It costs 350,000 pounds", egp) and fits("It costs 350,000 Egyptian pounds", egp)
    assert not fits("It costs £350,000", egp) and not fits("It costs 350,000 pounds sterling", egp) and not fits("It costs 350,000 dollars", egp)


@pytest.mark.parametrize("text", ["Of 7 bids we won 3 won easily", "The IRR 21 percent case", "It was agreed at COP 28", "It meets SDG 8", "The rise was 1,200 Cr in the ledger", "A sack is 200 pounds of flour"])
def test_a_word_beside_a_number_is_no_currency(text):
    assert not [s for s in S.mentions(text) if s.cur], S.mentions(text)


@pytest.mark.parametrize("text,cur,value", [("It cost COP 350 million", "COP", 3.5e8), ("It cost IRR 2,500,000", "IRR", 2.5e6), ("It cost 3,500 won", "KRW", 3500), ("It cost \u20b9250 cr", "INR", 2.5e9)])
def test_it_is_one_beside_a_scale_or_a_large_number(text, cur, value):
    s, = S.mentions(text)
    assert (s.cur, s.value) == (cur, pytest.approx(value))


def test_a_book_reads_its_figures_with_these_units(tmp_path):
    from openpyxl import Workbook

    from engines.sheets import book as B
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in [["Orchard Lane. Thousands of pounds unless stated."], ["Item", "Unit", "2026"], ["Running cost", "\u00a3 thousand", 350.077], ["Fee", "pounds per case", 2.65], ["Volume", "thousand cases", 320], ["IRR", "", 0.21]]:
        ws.append(r)
    for c, f in (("C3", "#,##0"), ("C4", "0.00"), ("C5", "#,##0"), ("C6", "0.0%")):
        ws[c].number_format = f
    wb.save(tmp_path / "Plan.xlsx")
    figs = B.build(tmp_path / "Plan.xlsx")
    assert {f["cell"]: f["unit"] for f in figs} == {"C3": "\u00a3k", "C4": "\u00a3", "C5": "thousand cases", "C6": "%"}
    idx = S.Index(figs)
    ok = lambda text: [idx.figs[i]["cell"] for i in idx.fits(S.mentions(text)[0])]  # noqa: E731
    assert ok("\u00a3350,000") == ["C3"] and ok("\u00a32.65") == ["C4"] and ok("320,000 cases") == ["C5"] and ok("21%") == ["C6"]
    assert not ok("\u00a3351,000") and not ok("\u00a32.75") and not ok("330,000 cases") and not ok("22%")


@pytest.mark.parametrize("text", ["\u00a3 per \u20ac", "pounds per euro", "EGP per USD"])
def test_an_exchange_rate_is_a_unit_without_a_scale(text):
    u = U.parse_unit(text)
    assert u and not U.money(u) and U.size(u) == 1 and S.base({"value": .86, "unit": u}) == ("num", .86, "")


@pytest.mark.parametrize("cell, want", [
    ("EGP 1,250.50", 1250.5), ("(300)", -300.0), ("1,250 USD", 1250.0), ("\u20b91,20,000", 120000.0), ("-$5.00", -5.0), (".5", .5), ("+3", 3.0), ("2026", 2026.0), ("1 250,5", 1250.5),
    ("12%", None), ("n/a", None), ("INV-1001", None), ("40 pounds a month, with no joining fee", None), ("", None),
])
def test_a_cell_of_text_that_is_one_number(cell, want):
    from engines.sheets import said
    assert said.value(cell) == want
