"""facts(): where each figure of a text stands and what it can be worked out from. It states, it does not judge. Invented companies; no model; no network."""
import sys
import time
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import book as B  # noqa: E402

KEYS = {"text", "start", "end", "value", "kind", "unit", "scale", "places", "neg", "at", "more", "digits", "worked"}
PLACE = {"file", "sheet", "cell", "row", "period", "case", "shown", "line"}


@pytest.fixture(scope="module")
def figs(tmp_path_factory):
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in (["\u20ac thousand", 2025, 2026, 2027, 2028], ["Revenue", 6000, 6880, 7400, 8126], ["Cost of sales", 3600, 4060, 4292, 4632], ["Gross profit", "=B2-B3", "=C2-C3", "=D2-D3", "=E2-E3"],
              ["Gross margin", "=B4/B2", "=C4/C2", "=D4/D2", "=E4/E2"], ["Net result", 310, -187, 205, 260], ["Staff", 640, 731, 702, 690]):
        ws.append(r)
    for c in "BCDE":
        ws[f"{c}5"].number_format = "0.0%"
    reg = wb.create_sheet("Regions")
    for r in (["\u20ac thousand", 2026], ["North", 2100], ["East", 1700], ["South", 1300], ["West", 1000]):
        reg.append(r)
    p = tmp_path_factory.mktemp("facts") / "Plan.xlsx"
    wb.save(p)
    return B.build(p)


def one(text, figs, texts=()):
    got = B.facts(text, figs, texts)
    assert len(got) == 1, got
    return got[0]


def cells(rows):
    return [r["cell"] for r in rows]


@pytest.mark.parametrize("text, cell, shown", [
    ("Revenue is \u20ac6,880k in 2026.", "C2", "\u20ac6,880k"), ("Revenue is \u20ac6.88 million in 2026.", "C2", "\u20ac6,880k"), ("Der Umsatz liegt bei 6,88 Mio. \u20ac.", "C2", "\u20ac6,880k"),
    ("Le chiffre d'affaires est de 6 880 k\u20ac.", "C2", "\u20ac6,880k"), ("Revenue is \u20ac6.9m in 2026.", "C2", "\u20ac6,880k"), ("The gross margin is 41.0% in 2026.", "C5", "41.0%"),
    ("There are 731 staff.", "C7", "731"), ("The company gained \u20ac187k.", "C6", "-\u20ac187k"), ("6,880", "C2", "\u20ac6,880k")])
def test_a_figure_stands_where_it_is_worth_the_same(figs, text, cell, shown):
    f = one(text, figs)
    assert KEYS <= set(f) and all(set(p) == PLACE for p in f["at"])
    assert (f["at"][0]["cell"], f["at"][0]["shown"]) == (cell, shown), f["at"]
    assert text[f["start"]:f["end"]] == f["text"]


@pytest.mark.parametrize("text, cell", [
    ("Revenue is \u20ac6.88 billion in 2026.", "C2"), ("Revenue is $6.88 million.", "C2"), ("Das Unternehmen hat 640.000 Mitarbeiter.", "B7"), ("The company owes \u20ac731 million.", "C7"),
    ("Revenue is \u20ac6,880.", "C2"), ("The gross margin is 41.0x.", "C5")])
def test_the_same_digits_in_another_unit_are_told_apart(figs, text, cell):
    f = one(text, figs)
    assert not f["at"] and cell in cells(f["digits"]), f


@pytest.mark.parametrize("text, how, shown", [
    ("Revenue grew 14.7% in 2026.", "(C2 - B2) / B2", "14.7%"), ("Revenue rises by \u20ac880k in 2026.", "C2 - B2", "\u20ac880k"), ("Revenue in 2028 is 1.4x revenue in 2025.", "E2 / B2", "1.35x"),
    ("The four regions sold \u20ac6.1 million between them: north, east, south and west.", "SUM(B2:B5)", "\u20ac6,100k"), ("The north makes 34% of what the regions sell, 6,100.", "", ""),
    ("The gross margin fell by 2.0 points from 43.0%.", "", ""), ("Revenue grew 10.6% a year from 2025 to 2028.", "(E2 / B2)^(1/3) - 1", "10.6%"),
    ("Revenue and cost of sales together are \u20ac10.94m.", "C2 + C3", "\u20ac10,940k")])
def test_what_it_is_worked_out_from(figs, text, how, shown):
    f = B.facts(text, figs)[0]
    if how:
        assert (how, shown) in [(w["how"], w["shown"]) for w in f["worked"]], f["worked"]
        w = next(w for w in f["worked"] if w["how"] == how)
        assert len(f["worked"]) <= 4 and w["of"] and all(set(p) == PLACE for p in w["of"])


def test_a_figure_from_nowhere_stands_nowhere(figs):
    f = one("The company saved its clients \u20ac93.17m.", figs)
    assert not f["at"] and not f["worked"] and f["more"] == 0


def test_the_places_named_in_the_sentence_come_first_and_the_rest_is_counted(tmp_path):
    figs = [{"id": f"S!B{i}", "file": "A.xlsx", "sheet": "S", "cell": f"B{i}", "name": f"Line {i} cost", "case": "", "date": "", "value": 5.0, "unit": "$m", "format": "0"} for i in range(1, 31)]
    figs.append({**figs[0], "id": "S!C40", "cell": "C40", "name": "Dredging", "date": "2027"})
    f = one("Dredging costs $5m.", figs)
    assert f["at"][0]["cell"] == "C40" and len(f["at"]) == 12 and f["more"] == 19


def test_a_row_without_a_name_and_the_other_texts_count_too(figs):
    bare = {"id": "S!Z9", "file": "A.xlsx", "sheet": "S", "cell": "Z9", "name": "", "case": "", "date": "", "value": 77.25, "unit": "", "format": "0.00"}
    texts = [("Letter.docx", "Dear all.\nThe bank lends us $4.5 million. It asks for cover of 1.35x."), ("Sales.csv", "Shop,2025 (\u00a3k),2026 (\u00a3k)\nLeeds,410,455\nYork,212,198\n")]
    assert one("It is 77.25.", [*figs, bare], texts)["at"][0] == {"file": "A.xlsx", "sheet": "S", "cell": "Z9", "row": "", "period": "", "case": "", "shown": "77.25", "line": ""}
    at = one("Cover has to be 1.35x.", [bare], texts)["at"]
    assert [(p["file"], p["sheet"], p["cell"], p["shown"], p["line"]) for p in at] == [("Letter.docx", "", "", "1.35x", "It asks for cover of 1.35x.")]
    p = one("Leeds sold \u00a3455,000.", [], texts)["at"][0]
    assert (p["file"], p["cell"], p["row"], p["period"], p["shown"]) == ("Sales.csv", "C2", "Leeds", "2026", "\u00a3455k")
    assert one("York lost \u00a314k of sales.", [], texts)["worked"][0]["how"] == "B3 - C3"


def test_a_cell_of_a_csv_with_its_own_unit_is_a_figure():
    texts = [("Terms.csv", "Term,Value\nInterest rate,8%\nFee,\"$1,250\"\nCover,1.25x\nLoan,€3.2m\nLoss,(300)\nSigned,12 May 2026\nYears,5\n")]
    f = [B.facts(t, [], texts)[0]["at"][0] for t in ("The rate is 8%.", "The fee is $1,250.", "Cover is 1.25x.", "We borrow €3.2 million.", "It lost 300.")]
    assert [(p["cell"], p["row"], p["case"], p["shown"]) for p in f] == [
        ("B2", "Interest rate", "Value", "8%"), ("B3", "Fee", "Value", "$1,250"), ("B4", "Cover", "Value", "1.25x"), ("B5", "Loan", "Value", "€3.2m"), ("B6", "Loss", "Value", "-300")]
    assert not B.facts("There are 12 of them.", [], texts)[0]["at"]


def test_two_readings_of_one_number(figs):
    f = one("Es gibt 6.880 Bestellungen.", figs)
    assert f["value"] == 6.88 and f["other"] == 6880 and "C2" in cells(f["at"])


def test_ten_figures_over_two_thousand_cells_take_no_time(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["$m", *range(2020, 2030)])
    for r in range(200):
        ws.append([f"Site {r} sales", *[round(100 + r * 7.31 + c * 3.17, 1) for c in range(10)]])
    wb.save(tmp_path / "Big.xlsx")
    figs = B.build(tmp_path / "Big.xlsx")
    text = " ".join(f"Site {r} sales are ${100 + r * 7.31 + 3.17:,.1f}m in 2021, up {3.17 / (100 + r * 7.31):.1%}." for r in (3, 40, 77, 120, 180))
    B.facts(text, figs)
    t = time.process_time()
    got = [f for f in B.facts(text, figs) if f["kind"] != "num"]
    assert len(got) == 10 and all(f["at"] for f in got[::2]) and got[1]["worked"][0]["how"] == "(C5 - B5) / B5"
    assert time.process_time() - t < 1.0                                                     # 0.3 s on an idle core
