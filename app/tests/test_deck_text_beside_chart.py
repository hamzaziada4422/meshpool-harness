"""The amount to approve beside a chart of the yearly gain, and measures nobody listed (P14: writer_rules.unplotted and validate_pptx.validate).

An invented company. An amount the board has to approve may stand beside bars of the yearly gain; a bar misread, a bar named
with another figure and the title of an older chart are still caught. What a chart measures is read from its own labels, so a
royalty, a loyer or a word in Arabic is as good as revenue."""
import pytest

from engines.forge.common import load_rules
from engines.forge.validate_pptx import know


def rules(*facts):
    """The rules of a run that has read these facts: which figures its files hold."""
    return know(load_rules(), [{"id": f"F{i}", "text": t} for i, t in enumerate(facts, 1)])


FILES = ("Gain from buying £412 thousand on the plan and £161 thousand with orders a fifth lower", "Kiln price £5.38 million, paid at the end of 2026",
         "Break even at a rent of £2.53 a piece or a kiln that costs £655,000 more", "Tarnow bills 700,000 pieces a year in any case")

KILN = {"node": "1.1", "archetype": "exhibit_argument", "title": "Buying the kiln beats renting by £412,000 on the plan",
        "title_right": "The answer holds with fewer orders",
        "exhibit": {"title": "Gain from buying instead of renting", "unit": "£ thousand, 2027 to 2031"},
        "chart": {"kind": "bar", "categories": ["Plan", "Orders a fifth lower", "Orders a fifth lower, no minimum", "Plan, no resale"],
                  "series": [{"name": "Gain from buying, £ thousand", "values": [412, 161, -1874, -234]}], "unit": "£ thousand", "decimals": 0},
        "blocks": [{"label": "With fewer orders", "text": "Buying still wins by **£161,000**: Tarnow bills 700,000 pieces a year in any case."},
                   {"label": "What changes the answer", "text": "A rent of **£2.53** a piece or less, or a kiln that costs **£655,000** more."},
                   {"label": "Asked of the board", "text": "Approve **£5.38 million**, paid at the end of 2026."}],
        "source": {"text": "Kiln.xlsx, sheet Answer"}}


def _with(slide, block, text, **kw):
    import copy
    s = dict(copy.deepcopy(slide), **kw)
    s["blocks"][block]["text"] = text
    return s


def test_the_amount_to_approve_stays_beside_a_chart_of_the_gain(tmp_path):
    from engines.forge import writer_rules as WR
    from engines.forge.render import render
    from engines.forge.validate_pptx import validate
    assert WR.unplotted(KILN) == [] and WR.unplotted(KILN, rules(*FILES)) == [] and not [m for m in WR.precheck(KILN, "read") if m.startswith("[P14]")]
    out = tmp_path / "s.pptx"
    render([KILN], str(out), fix_labels=False)
    p14 = lambda p: [f["message"] for f in validate(str(p), rules(*FILES), render=False)["failures"] if f["rule"] == "P14"]
    assert p14(out) == []
    wrong = _with(KILN, 0, "Buying still wins by **£175,000**.")                      # the bar says 161
    render([wrong], str(out), fix_labels=False)
    assert len(p14(out)) == 1 and "175,000 (nearest chart value 161)" in p14(out)[0]


@pytest.mark.parametrize("slide,where,figure", [
    (_with(KILN, 0, "Buying still wins by £175,000."), ("blocks", 0, "text"), "175,000"),                       # a bar misread
    (_with(KILN, 0, "Orders a fifth lower: buying wins by £290,000."), ("blocks", 0, "text"), "290,000"),      # a bar named, another figure
    (dict(KILN, title="Buying the kiln beats renting by £612,000 on the plan"), ("title",), "612,000")])       # the title of an older chart
def test_a_figure_that_reads_as_the_charts_and_is_not_is_still_caught(slide, where, figure):
    from engines.forge import writer_rules as WR
    from engines.forge.chart_text import tables
    assert WR.unplotted(slide, rules(*FILES)) == [(where, ["£" + figure])]
    said = slide["title"] if where == ("title",) else slide["blocks"][0]["text"]
    assert any(r[0] == "look at" and figure in r[1] for r in tables([slide["chart"]], [said])[0])         # no facts at hand: the reader is told


def test_a_title_may_ask_for_the_amount_and_give_the_charts_figure():
    from engines.forge import writer_rules as WR
    assert WR.unplotted(dict(KILN, title="Approve £5.38 million for the kiln: it leaves us £412,000 better off"), rules(*FILES)) == []


def _page(measure, unit, bars, said):
    return {"archetype": "bar_takeaway", "title": "The order has held for years", "subtitle": f"{measure}, {unit}",
            "chart": {"kind": "bar", "categories": list(bars), "series": [{"name": measure, "values": list(bars.values())}], "unit": unit},
            "bullets": [{"text": said, "prov": ["F1"]}], "source": {"text": "Own records", "prov": ["F1"]}}


MINES = {"Salar": 42, "Punta": 31, "Loma": 18}
VILLES = {"Lyon": 42, "Lille": 31, "Nantes": 18}
MUDUN = {"الرياض": 42, "جدة": 31, "الدمام": 18}


@pytest.mark.parametrize("measure,unit,bars,right,other,wrong", [
    ("Royalty", "$m", MINES, "Salar royalty is $42m", "Salar capex is $97m", "Salar royalty is $55m"),
    ("Tonnage", "kt", MINES, "Salar tonnage is 42", "Salar strip ratio is 3.1x", "Salar tonnage is 55"),
    ("Loyer", "€m", VILLES, "Loyer Lyon : 42 M€", "Travaux Lyon : 97 M€", "Loyer Lyon : 55 M€"),
    ("الإيجار", "$m", MUDUN, "إيجار الرياض 42 مليون دولار", "استثمار جدة 97 مليون دولار", "الإيجار في الرياض 55 مليون دولار"),
])
def test_what_a_chart_measures_is_read_from_its_own_labels(measure, unit, bars, right, other, wrong):
    from engines.forge import writer_rules as WR
    files = [f"{measure} {name} {v}" for name, v in bars.items()]
    assert WR.unplotted(_page(measure, unit, bars, right), rules(*files)) == []
    assert WR.unplotted(_page(measure, unit, bars, other), rules(*files, other)) == []
    if measure == "Tonnage":                               # two bare digits may be anything: the reader sees 42 beside the name
        from engines.forge.chart_text import tables
        assert tables([_page(measure, unit, bars, wrong)["chart"]], [wrong])[0][:2] == [["in kt", "Salar", "Punta", "Loma"], ["Tonnage", "42", "31", "18"]]
    else:
        assert WR.unplotted(_page(measure, unit, bars, wrong), rules(*files)) != []


@pytest.mark.parametrize("title", [
    "Buying costs £1.9m and renting £430,000 a year", "Renting costs £430,000 a year; buying ends that", "The rent is £380,000 a year",
    "Buying instead of renting needs a £2.1m loan", "Buying instead of renting frees £240,000 of working capital",
    "The gain from buying falls to £161,000 with a fifth fewer orders"])
def test_what_the_gain_is_from_may_have_a_figure_of_its_own(title):
    """The chart measures a gain; buying and renting only say which one, so a rent or a loan is not a bar misread."""
    from engines.forge import writer_rules as WR
    assert WR.unplotted(dict(KILN, title=title), rules(*FILES, title)) == []
