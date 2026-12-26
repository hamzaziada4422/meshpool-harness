"""How a figure is written: its unit in words before it, a comma or a point, a percent sign outside the brackets. Where a form can be two numbers and the
file does not say which, both are kept and none is made up. Invented companies; no network."""
import json
import sys
from pathlib import Path

import pytest
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import book as B  # noqa: E402
from engines.sheets import said as S  # noqa: E402

N = "\u00a0"


@pytest.mark.parametrize("text, cur, worth", [
    ("Umsatz in Tausend Euro 8.110", "\u20ac", 8.11e6), ("Umsatz in Mio. Euro: 8,1", "\u20ac", 8.1e6), ("Umsatz (in Mrd. Euro) 1,2", "\u20ac", 1.2e9),
    ("Chiffre d'affaires en milliers d'euros 8 110", "\u20ac", 8.11e6), ("Chiffre d'affaires (en milliers d'euros) : 8 110", "\u20ac", 8.11e6), ("Dette en millions d'euros 41,5", "\u20ac", 41.5e6),
    ("Revenue in thousands of dollars 8,110", "$", 8.11e6), ("Revenue (in $ thousands) 8,110", "$", 8.11e6), ("Revenue in EUR k 8,110", "\u20ac", 8.11e6), ("Revenue in millions 8.1", "", 8.1e6),
    ("Ventas en miles de euros 8.110", "\u20ac", 8.11e6), ("Fatturato in migliaia di euro 8.110", "\u20ac", 8.11e6), ("Receita em milhares de euros 8.110", "\u20ac", 8.11e6),
    ("\u0627\u0644\u0625\u064a\u0631\u0627\u062f\u0627\u062a \u0628\u0622\u0644\u0627\u0641 \u0627\u0644\u062f\u0648\u0644\u0627\u0631\u0627\u062a 8,110", "$", 8.11e6),
    ("\u0627\u0644\u0625\u064a\u0631\u0627\u062f\u0627\u062a \u0628\u0627\u0644\u0623\u0644\u0641 \u062c\u0646\u064a\u0647 8,110", "EGP", 8.11e6)])
def test_a_unit_told_in_words_before_a_figure_is_its_unit(text, cur, worth):
    got = S.mentions(text)
    assert len(got) == 1 and got[0].kind == "money" and got[0].cur == cur and abs(got[0].value - worth) < 1, got


@pytest.mark.parametrize("text", ["We insure thousands of homes. 8,110 are new", "Revenue in thousands of euros by year. 2026", "The bank lent millions; 12 people signed", "A thousand cases left in 40 lorries"])
def test_a_scale_in_another_thought_is_no_unit(text):
    assert not [s for s in S.mentions(text) if s.scale > 1], S.mentions(text)


@pytest.mark.parametrize("text, n, kind, neg", [
    ("0,125", .125, "num", False), ("Taux 0,125 %", .125, "%", False), ("1.240,5 \u20ac", 1240.5, "money", False), ("62.0 \u0645\u0644\u064a\u0648\u0646 \u0631\u064a\u0627\u0644", 62.0, "money", False),
    ("(4.2)%", 4.2, "%", True), ("(4,2) %", 4.2, "%", True), ("Margin (4.2)% and falling", 4.2, "%", True), ("(1.3)x", 1.3, "x", True), ("(see note 4) million", None, "", False)])
def test_a_figure_is_read_as_it_is_written(text, n, kind, neg):
    got = S.mentions(text)
    if n is None:
        assert not [s for s in got if s.scale > 1], got
        return
    assert [(s.n, s.kind, s.neg) for s in got] == [(n, kind, neg)], got


def test_the_file_decides_what_a_comma_is(tmp_path):
    for words, want in (("Die Marge liegt bei 8,5 %.", (1.24, 1240.0)), ("The margin of the group is 8.5%.", (1240.0, 0.0)), ("Umsatz", (1240.0, 1.24))):
        d = Document()
        d.add_paragraph(words)
        d.add_paragraph("Wert 1,240")
        d.save(tmp_path / "a.docx")
        s = next(s for p in S.places(tmp_path / "a.docx") for s in S.said_in(p) if "1,240" in s.text)
        assert (s.n, s.other) == want, (words, s)


def fig(cell, name, value, unit, fmt):
    return {"id": f"P!{cell}", "file": "B.xlsx", "name": name, "case": "", "date": "", "value": value, "unit": unit, "format": fmt, "from": "reported", "source": "", "sheet": "P", "cell": cell}


@pytest.mark.parametrize("tag", ["chart", "exhibits", "exhibit", "json"])
def test_a_block_of_json_stays_json(tag):
    figs = [fig("B1", "Revenue", 19920.0, "\u20ack", "#,##0"), fig("B2", "Marge", .405, "%", "0.0")]
    md = "L'ann\u00e9e a \u00e9t\u00e9 bonne \u00e0 8,5 %.\n\n```" + tag + '\n[{"kind": "cases", "head": "Marge {{P!B2}}",\n  "rows": [{"value": {{P!B1}}}, {"value": "{{P!B2}}"}], "values": [{{P!B2}},\n{{P!B1}}]}]\n```\n\nLe chiffre d\'affaires est de {{P!B1}}.'
    out, used, unknown = B.fill(md, figs)
    got = json.loads(out.split("```")[1].partition("\n")[2])
    assert got[0]["rows"] == [{"value": 19920}, {"value": f"40,5{N}%"}] and got[0]["values"] == [40.5, 19920] and got[0]["head"] == f"Marge 40,5{N}%" and out.endswith(f"19{N}920{N}k\u20ac.") and len(used) == 6 and not unknown


def test_a_block_of_code_is_no_json():
    assert "a = $5.0m" in B.fill("```\na = {{P!B1}}\n```", [fig("B1", "Debt", 5.0, "$m", "0.0")])[0]
