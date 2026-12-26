"""A figure put in for a {{reference}} is written as the text writes its figures: 19 920 k\u20ac and 40,0 % in French, 19.920 Tsd. \u20ac in German, Arabic with the
name of the currency. It is followed when the workbook changes. Invented companies; no model; no network."""
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_figure_book_wired_0055 import desk, text  # noqa: E402,F401

from engines.sheets import book as B  # noqa: E402
from engines.sheets import said as S  # noqa: E402


def fig(cell, name, value, unit, fmt="0"):
    return {"id": f"P!{cell}", "file": "B.xlsx", "name": name, "case": "", "date": "", "value": value, "unit": unit, "format": fmt, "from": "reported", "source": "", "sheet": "P", "cell": cell}


FIGS = [fig("B1", "Revenue", 19920.0, "\u20ack"), fig("B2", "Margin", .4, "%", "0.0"), fig("B3", "Cover", 1.5, "x", "0.00"), fig("B4", "Debt", 12.4, "$m", "0.0"), fig("B5", "Loan", 320.0, "EGP m"),
        fig("B6", "Staff", 1210.0, ""), fig("B7", "Loss", -1250.5, "\u20acm", "0.0"), fig("B8", "Reserves", 3.2, "CHF bn", "0.0")]
N = "\u00a0"


@pytest.mark.parametrize("text_, says", [
    ("Le chiffre d'affaires atteint {{Revenue}} et la marge {{Margin}} avec {{Staff}} salari\u00e9s.", f"Le chiffre d'affaires atteint 19{N}920{N}k\u20ac et la marge 40,0{N}% avec 1{N}210 salari\u00e9s."),
    ("La dette s'\u00e9l\u00e8ve \u00e0 {{Debt}}, la couverture \u00e0 {{Cover}}, la perte \u00e0 {{Loss}}.", f"La dette s'\u00e9l\u00e8ve \u00e0 12,4{N}M$, la couverture \u00e0 1,50x, la perte \u00e0 -1{N}250,5{N}M\u20ac."),
    ("Der Umsatz betr\u00e4gt {{Revenue}}, die Marge {{Margin}}, der Verlust {{Loss}} f\u00fcr das Jahr.", f"Der Umsatz betr\u00e4gt 19.920{N}Tsd. \u20ac, die Marge 40,0{N}%, der Verlust -1.250,5{N}Mio. \u20ac f\u00fcr das Jahr."),
    ("Sales were 3,5 % higher at {{Revenue}}.", f"Sales were 3,5 % higher at 19{N}920{N}k\u20ac."),
    ("La marge \u00e9tait de 12.5% et la dette {{Debt}} \u00e0 l'\u00e9t\u00e9.", "La marge \u00e9tait de 12.5% et la dette $12.4m \u00e0 l'\u00e9t\u00e9."),
    ("Nestl\u00e9 owes {{Debt}} to the banks that lend to it and to nobody else.", "Nestl\u00e9 owes $12.4m to the banks that lend to it and to nobody else."),
    ("\u0642\u064a\u0645\u0629 \u0627\u0644\u0642\u0631\u0636 {{Loan}} \u0648\u0627\u0644\u0647\u0627\u0645\u0634 {{Margin}}.", "\u0642\u064a\u0645\u0629 \u0627\u0644\u0642\u0631\u0636 320 \u0645\u0644\u064a\u0648\u0646 \u062c\u0646\u064a\u0647 \u0648\u0627\u0644\u0647\u0627\u0645\u0634 40.0%."),
    ("\u0641\u064a \u0635\u0641\u062d\u0629 \u0663 \u0642\u064a\u0645\u0629 \u0627\u0644\u0642\u0631\u0636 {{Loan}} \u0648\u0627\u0644\u0639\u062f\u062f {{Staff}}.", "\u0641\u064a \u0635\u0641\u062d\u0629 \u0663 \u0642\u064a\u0645\u0629 \u0627\u0644\u0642\u0631\u0636 \u0663\u0662\u0660 \u0645\u0644\u064a\u0648\u0646 \u062c\u0646\u064a\u0647 \u0648\u0627\u0644\u0639\u062f\u062f \u0661\u066c\u0662\u0661\u0660."),
    ("Le chiffre d'affaires est de {{Revenue}} k\u20ac et la r\u00e9serve de {{Reserves}} \u00e0 l'\u00e9t\u00e9.", f"Le chiffre d'affaires est de 19{N}920 k\u20ac et la r\u00e9serve de 3,2{N}Md{N}CHF \u00e0 l'\u00e9t\u00e9."),
    ("Le chiffre d'affaires est de \u20ac{{Revenue}} \u00e0 l'\u00e9t\u00e9.", f"Le chiffre d'affaires est de 19{N}920{N}k\u20ac \u00e0 l'\u00e9t\u00e9.")])
def test_a_figure_is_written_as_the_text_writes_its_figures(text_, says):
    assert B.fill(text_, FIGS)[0] == says


@pytest.mark.parametrize("style", ["en", "fr", "de", "ar", "ar\u0661"])
def test_every_way_of_writing_is_read_again_as_the_same_figure(style):
    for f in FIGS:
        got = S.mentions(B.show(f, None, style))
        kind, worth, cur = S.base(f)
        assert len(got) == 1 and any(abs(v - abs(worth)) < 1e-6 * abs(worth) for v in (got[0].value, got[0].other)) and (got[0].cur, got[0].kind) == (cur, kind), (style, B.show(f, None, style), got)


def test_a_table_in_french_has_bare_numbers_with_a_comma():
    md = "| k\u20ac | 2025 |\n|---|---|\n| Chiffre d'affaires r\u00e9alis\u00e9 | {{Revenue}} |\n| Marge | {{Margin}} |\n\nL'ann\u00e9e a \u00e9t\u00e9 bonne."
    out = B.fill(md, FIGS)[0]
    assert f"| 19{N}920 |" in out and f"| 40,0{N}% |" in out


def test_a_french_memo_follows_the_workbook_in_french(desk):  # noqa: F811
    wb = Workbook()
    wb.active.title = "R"
    for r in (["En milliers d'euros", 2025], ["Chiffre d'affaires", 19920], ["Achats", 11952], ["Marge", "=B2-B3"]):
        wb.active.append(r)
    wb.save(desk.proj / "Compta.xlsx")
    desk("make_document", markdown="# Note\n\nLe chiffre d'affaires r\u00e9alis\u00e9 atteint {{R!B2}} k\u20ac et la marge {{R!B4}} k\u20ac.", filename="Note.docx")
    assert f"atteint 19{N}920 k\u20ac et la marge 7{N}968 k\u20ac" in text(desk.proj / "Note.docx")
    out = desk("edit_office_file", path="Compta.xlsx", operations=[{"op": "set_cell", "sheet": "R", "cell": "B2", "value": 21000}])
    assert f"atteint 21{N}000 k\u20ac et la marge 9{N}048 k\u20ac" in text(desk.proj / "Note.docx") and "Updated to match: Note.docx" in out
