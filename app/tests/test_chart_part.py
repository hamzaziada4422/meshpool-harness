"""The words beside the charts in the one reading of the finished files (chart_text.for_reader, engines/review/together.py)."""
import json

import pytest

from engines.forge import chart_text as CT
from engines.forge import integrity
from engines.forge.render import render
from engines.review import together as T


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    p = tmp_path_factory.mktemp("d") / "deck.pptx"
    said = ["Spending has risen every year", "The new line alone took $42m of the 2025 spend"]
    r = render([{"archetype": "column_trend", "title": "Capital expenditure", "subtitle": "Capital expenditure, $m", "bullets": [{"text": t}], "source": {"text": "Own records"},
                 "chart": {"kind": "column", "unit": "$m", "categories": ["2022", "2023", "2024", "2025"], "series": [{"name": "Capex", "values": [30, 42, 55, 48]}]}} for t in said], str(p))
    assert not r.get("errors")
    return p


def found(deck, **problem):
    p = dict({"kind": "chart", "file": "deck.pptx", "quote": "Spending has risen every year", "against": "", "values": ["2024", "55", "2025", "48"], "fix": "Spending fell in 2025."}, **problem)
    return [f for fs in T.read(lambda _s, _u: json.dumps({"problems": [p]}), [deck]).values() for f in fs]


def test_the_part_is_read_with_the_others_and_owns_its_question(deck):
    asked = []
    T.read(lambda s, u: asked.append((s, u)) or '{"problems": []}', [deck])
    (system, user), = asked
    part = CT.for_reader(T.Job([T.load(deck)]))
    assert system == T.system(T.parts_of(T.Job([T.load(deck)]))) and system.count("- chart: ") == 1 and part.asks["chart"] in system
    assert "Capex | 30 | 42 | 55 | 48" in user


def test_an_objection_stands_with_what_the_chart_shows(deck):
    f, = found(deck)
    assert f["where"] == "slide 1" and "slide 1 shows 2022: $30m, 2023: $42m, 2024: $55m, 2025: $48m" in f["why"]


@pytest.mark.parametrize("form", [{"values": 48}, {"values": None, "fix": "It fell to $48m in 2025"}, {"values": {"2025": "48"}}, {"values": [], "fix": ""}, {"against": "2025 | 48"}])
def test_however_the_form_is_filled_in(deck, form):
    assert len(found(deck, **form)) == 1


@pytest.mark.parametrize("form", [{"values": ["61", "77"], "fix": "Spending was $61m, then $77m"}, {"quote": ""}])
def test_an_objection_with_figures_nobody_shows_falls(deck, form):
    assert found(deck, **form) == []


def test_files_without_a_chart_or_a_table_have_no_such_question(tmp_path):
    from docx import Document
    d = Document()
    d.add_paragraph("We recommend to lend")
    d.save(tmp_path / "m.docx")
    assert CT.for_reader(T.Job([T.load(tmp_path / "m.docx")])) is None


@pytest.mark.parametrize("kind", ["cut", "making", "alone", "chart", "figure", "assumed"])
def test_a_row_written_for_the_reader_is_no_text_of_the_file(tmp_path, kind):
    """The rows "look at" and "the files say" stand under a chart for the reader alone: nobody can be asked to mend them."""
    p = tmp_path / "deck.pptx"
    r = render([{"archetype": "column_trend", "title": "Capital expenditure", "subtitle": "Capital expenditure, $m", "bullets": [{"text": "The new line alone took $42m of the 2025 spend"}],
                 "source": {"text": "Own records"}, "chart": {"kind": "column", "unit": "$m", "categories": ["2022", "2023", "2024", "2025"], "series": [{"name": "Capex", "values": [30, 42, 55, 48]}]}}], str(p))
    assert not r.get("errors")
    line = "Line 4 project: approved $45m, paid in 2025 $42m, " + "with the second instalment due once the plant has passed its acceptance test " * 4
    (tmp_path / "deck.facts.json").write_text(json.dumps([{"id": "F9", "text": line}]))
    integrity.seal(p)
    shown = []
    T.read(lambda _s, u: shown.append(u) or '{"problems": []}', [p])
    notes = [f"{n} | {x.split(n + '> ', 1)[1]}" for x in shown[0].splitlines() for n in CT.NOTES if f"] {n}> " in x]
    assert len(notes) == 2
    for quote in [x for n in notes for x in (n, n.split(" | ")[1])]:
        assert found(p, kind=kind, quote=quote, against="Capex | 30 | 42 | 55 | 48", values=["48"], fix="") == [], quote
    assert len(found(p, kind=kind, quote="The new line alone took $42m of the 2025 spend", against="Capex | 30 | 42 | 55 | 48", values=["48"], fix="")) == 1


# ---- what an objection is held against, and what the person is told (an independent reviewer's cases, 26 December 2026)
YEARS = ["2022", "2023", "2024", "2025"]


def plain(path, *slides):
    """A deck of the person's own kind: [(title, other lines, [(labels, {series: values}, number format)])]."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    d = Presentation()
    for title, more, charts in slides:
        s = d.slides.add_slide(d.slide_layouts[5])
        s.shapes.title.text = title
        for i, b in enumerate(more):
            s.shapes.add_textbox(Inches(.5), Inches(5.5 + .4 * i), Inches(9), Inches(.4)).text_frame.text = b
        for i, (labels, series, fmt) in enumerate(charts):
            c = CategoryChartData(number_format=fmt)
            c.categories = labels
            for n, v in series.items():
                c.add_series(n, v)
            s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(.5 + 4.5 * i), Inches(1.5), Inches(4.3), Inches(3.8), c)
    d.save(path)
    return path


def held(path, quote, values, places=None, against="", fix=""):
    job = T.Job([T.load(path)])
    return CT.for_reader(job).holds({"kind": "chart", "file": path.name, "quote": quote, "values": values, "against": against, "fix": fix, **({"places": places} if places else {})}, job)


def test_the_same_words_on_two_slides_are_held_against_each_ones_own_chart(tmp_path):
    say = "Net sales rose every year"
    p = plain(tmp_path / "d.pptx", (say, [], [(YEARS, {"Net sales": (10, 12, 14, 16)}, "0")]), (say, [], [(YEARS, {"Net sales, Spain": (10, 12, 14, 11)}, "0")]),
              (say, [], [(YEARS, {"Net sales, Peru": (7, 9, 5, 8)}, "0")]))
    every = ["slide 1", "slide 2", "slide 3"]
    got = held(p, say, ["2024 14", "2025 11"], every)
    assert got["where"] == "slide 2" and "slide 2" in got["why"] and "2025: 11" in got["why"] and got["shown"] == "2024: 14, 2025: 11"
    assert held(p, say, ["2023: 9", "2024: 5"], every)["where"] == "slide 3"
    assert held(p, say, ["2024 14", "2025 11"], ["slide 3"])["where"] == "slide 3"           # the reader named the slide
    got = held(p, say, [], every)                                                             # nobody can tell: every place, and no value
    assert got == {"where": "slide 1, slide 2, slide 3", "why": "", "shown": ""}


def test_two_charts_on_a_page_the_reason_comes_from_the_one_it_is_about(tmp_path):
    two = [(YEARS, {"Sales": (10, 12, 14, 16)}, "0"), (YEARS, {"Margin": (8, 7, 6, 9)}, '0"%"')]
    p = plain(tmp_path / "d.pptx", ("Margin fell every year", ["It was a poor year", "Sales have doubled"], two))
    got = held(p, "Margin fell every year", ["2024 6%", "2025 9%"])
    assert "2022: 8%, 2023: 7%, 2024: 6%, 2025: 9%" in got["why"] and got["shown"] == "2024: 6%, 2025: 9%"
    assert "2025: 9%" in held(p, "Margin fell every year", [])["why"]                           # the line names its series
    assert "2025: 16" in held(p, "Sales have doubled", [])["why"]
    assert held(p, "It was a poor year", []) == {"where": "slide 1", "why": "", "shown": ""}  # nobody can tell: no value, no wrong one


@pytest.mark.parametrize("values, shown", [
    (["2023: 88", "2024: 14", "2025: 3"], "2022: 10, 2023: 12, 2024: 14, 2025: 11"),              # one real figure does not vouch for the others
    (["2024: 14", "2025: 11"], "2024: 14, 2025: 11"), (["14", "11"], "2024: 14, 2025: 11"), (["2025", "11"], "2025: 11"),
    (["2023 | 14"], "2022: 10, 2023: 12, 2024: 14, 2025: 11"),                                    # 14 is there, but not in 2023
    ({"2024": 14, "2025": {"y": 11}}, "2024: 14, 2025: 11"), ("2024 14; 2025 11", "2024: 14, 2025: 11"), (["2025 $11m", "forecast"], "2025: 11"),
])
def test_every_value_the_person_reads_is_proved_by_itself(tmp_path, values, shown):
    p = plain(tmp_path / "d.pptx", ("Net sales rose every year", [], [(YEARS, {"Net sales": (10, 12, 14, 11)}, "0")]))
    assert held(p, "Net sales rose every year", values, fix="They fell to 11 in 2025.")["shown"] == shown


def test_a_large_chart_is_told_by_the_values_it_is_about(tmp_path):
    months = [f"M{i}" for i in range(1, 41)]
    p = plain(tmp_path / "d.pptx", ("Net sales rose every month", [], [(months, {"Net sales": [*range(10, 49), 5]}, "0")]))
    got = held(p, "Net sales rose every month", ["M39 48", "M40 5"])
    assert got["shown"] == "M39: 48, M40: 5" and got["why"] == "The chart on slide 1 shows M39: 48, M40: 5."


@pytest.mark.parametrize("fmt, axis, label, want", [("0%", None, None, "%"), ("General", "0%", None, "%"), ("General", None, "0.0%", ".0%")])
def test_a_percentage_kept_as_a_fraction_reads_as_it_is_drawn(tmp_path, fmt, axis, label, want):
    from pptx import Presentation
    p = plain(tmp_path / "d.pptx", ("The margin rose every year", [], [(YEARS, {"Margin": (.10, .12, .14, .11)}, fmt)]))
    d = Presentation(p)
    chart = next(s.chart for s in d.slides[0].shapes if s.has_chart)
    if axis:
        chart.value_axis.tick_labels.number_format, chart.value_axis.tick_labels.number_format_is_linked = axis, False
    if label:
        chart.plots[0].has_data_labels = True
        chart.plots[0].data_labels.number_format, chart.plots[0].data_labels.number_format_is_linked = label, False
    d.save(p)
    assert "Margin | 10 | 12 | 14 | 11" in T.lines(p)
    assert held(p, "The margin rose every year", ["2024 14%", "2025 11%"])["shown"] == f"2024: 14{want}, 2025: 11{want}"


def test_a_raw_row_is_told_in_words():
    rows = [["in $m", *YEARS], ["", "actual", "actual", "actual", "forecast"], ["Net sales", "10", "12", "14", "11"], ["Costs", "8", "9", "9", "9"]]
    assert CT.in_words(rows, "Net sales | 10 | 12 | 14 | 11") == "Net sales 2022: 10, 2023: 12, 2024: 14, 2025: 11"
    assert CT.in_words(rows, "[slide 1] CHART (Net sales): Costs | 8 | 9 | 9 | 9") == "Costs 2022: 8, 2023: 9, 2024: 9, 2025: 9"
    assert CT.in_words(rows, "Net sales rose every year") == "" and "|" not in CT.in_words(rows)
    assert CT.proved(rows, ["2024 14", "2025 99", "Costs 2022 8"]) == "Net sales 2024: 14; Costs 2022: 8"


def test_a_memo_is_held_against_its_own_table_and_the_model(tmp_path):
    import openpyxl
    from docx import Document
    d = Document()
    d.add_paragraph("Rent fell in every building.")
    d.add_paragraph("Half of the rent comes from the tower.")
    t = d.add_table(3, 3)
    for r, row in enumerate([["$m", "2024", "2025"], ["Tower", "20.1", "24.3"], ["Yard", "9.9", "8.7"]]):
        for c, x in enumerate(row):
            t.cell(r, c).text = x
    d.save(tmp_path / "m.docx")
    wb = openpyxl.Workbook()
    for row in [["$m", "2024", "2025"], ["Rent, tower", 20.1, 24.3], ["Rent, all buildings", 66, 63]]:
        wb.active.append(row)
    wb.save(tmp_path / "Rents.xlsx")
    job = T.Job([T.load(tmp_path / "m.docx"), T.load(tmp_path / "Rents.xlsx")])
    holds = lambda **k: CT.for_reader(job).holds({"kind": "chart", "file": "m.docx", "against": "", "fix": "", **k}, job)  # noqa: E731
    assert holds(quote="Rent fell in every building.", values=["Tower 2024 20.1", "Tower 2025 24.3"])["shown"] == "Tower 2024: 20.1, 2025: 24.3"
    got = holds(quote="Half of the rent comes from the tower.", values=["Rent, all buildings 2025 63"])
    assert got["shown"] == "2025: 63" and got["why"] == "Rents.xlsx has Rent, all buildings 2024: 66, 2025: 63."


def test_a_value_that_stands_twice_is_told_with_both_its_labels(tmp_path):
    p = plain(tmp_path / "d.pptx", ("Sales have risen every year", [], [(["2021", *YEARS], {"Sales": (500, 540, 610, 640, 610)}, "0")]))
    assert held(p, "Sales have risen every year", ["640", "610"])["shown"] == "2023: 610, 2024: 640, 2025: 610"
    assert held(p, "Sales have risen every year", ["500", "610 in 2025"])["shown"] == "2021: 500, 2025: 610"       # 540 is not 500 rounded


def test_a_sentence_is_held_against_a_chart_on_another_page_or_in_another_file(tmp_path):
    from docx import Document
    lev = (YEARS, {"Leverage": (4.2, 3.8, 3.1, 2.6)}, "0.0")
    deck = plain(tmp_path / "Slides.pptx", ("Leverage", [], [lev]), ("Margin", [], [(YEARS, {"Margin": (8, 7, 6, 9)}, "0")]), ("Leverage rose every year", [], []))
    d = Document()
    d.add_paragraph("Leverage rose every year.")
    d.save(tmp_path / "Memo.docx")
    job = T.Job([T.load(tmp_path / "Memo.docx"), T.load(deck)])
    holds = lambda **k: CT.for_reader(job).holds({"kind": "chart", "quote": "Leverage rose every year", "against": "", "fix": "", **k}, job)  # noqa: E731
    got = holds(file="Memo.docx", values="Leverage | 4.2 | 3.8 | 3.1 | 2.6")
    assert got == {"where": "", "why": "The chart on slide 1 of Slides.pptx shows 2022: 4.2, 2023: 3.8, 2024: 3.1, 2025: 2.6.", "shown": "2022: 4.2, 2023: 3.8, 2024: 3.1, 2025: 2.6"}
    got = holds(file="Slides.pptx", values=["2022 4.2", "2025 2.6"], places=["slide 3"])
    assert got["where"] == "slide 3" and got["why"].startswith("The chart on slide 1 of Slides.pptx shows 2022: 4.2") and got["shown"] == "2022: 4.2, 2025: 2.6"
    assert holds(file="Memo.docx", values=[]) == {"where": "", "why": "", "shown": ""}         # nothing quoted: nobody can tell which chart it is


# ---- a value is told as the slide shows it, with its unit
@pytest.mark.parametrize("fmt, values, want", [
    ('"$"0"m"', (10, 12, 14, 11), "2024: $14m, 2025: $11m"), ("0%", (.10, .12, .14, .11), "2024: 14%, 2025: 11%"), ('0"%"', (10, 12, 14, 11), "2024: 14%, 2025: 11%"),
    ('0.0"x"', (4, 4.2, 4.5, 3.8), "2024: 4.5x, 2025: 3.8x"), ('#,##0.0" Mio. \u20ac"', (10, 12, 14, 11.5), "2024: 14.0 Mio. \u20ac, 2025: 11.5 Mio. \u20ac"),
    ('#,##0" t"', (1000, 1200, 1400, 1100), "2024: 1,400 t, 2025: 1,100 t"), ('"$"0"m";("$"0"m")', (3, 2, 1, -4), "2024: $1m, 2025: ($4m)"),
    ('#,##0,,"m"', (10e6, 12e6, 14e6, 11e6), "2024: 14m, 2025: 11m"), ("0", (10, 12, 14, 11), "2024: 14, 2025: 11"), ("General", (10, 12, 14, 11.25), "2024: 14, 2025: 11.25"),
    ('"$"0"m"', (10, 12, 14.4, 13.6), "2024: $14.4m, 2025: $13.6m"),            # both are drawn as $14m: told apart
])
def test_a_value_is_told_as_the_slide_draws_it(tmp_path, fmt, values, want):
    p = plain(tmp_path / "d.pptx", ("Net sales rose every year", [], [(YEARS, {"Net sales": values}, fmt)]))
    v = [f"{x * (100 if fmt == '0%' else 1e-6 if ',,' in fmt else 1):.6g}" for x in values[2:]]
    got = held(p, "Net sales rose every year", [f"2024 {v[0]}", f"2025 {v[1]}"])
    assert got["shown"] == want and want in got["why"]


@pytest.mark.parametrize("where, words, want", [
    ("axis", "$m", "2024: $14m, 2025: $11m"), ("axis", "\u20ac million", "2024: \u20ac14m, 2025: \u20ac11m"), ("axis", "Mio. \u20ac", "2024: 14 Mio. \u20ac, 2025: 11 Mio. \u20ac"),
    ("axis", "\u0645\u0644\u064a\u0648\u0646 \u0631\u064a\u0627\u0644", "2024: 14 \u0645\u0644\u064a\u0648\u0646 \u0631\u064a\u0627\u0644, 2025: 11 \u0645\u0644\u064a\u0648\u0646 \u0631\u064a\u0627\u0644"),
    ("title", "Net sales, \u00a3m", "2024: \u00a314m, 2025: \u00a311m"), ("title", "Umsatz in Mio. \u20ac", "2024: 14 Mio. \u20ac, 2025: 11 Mio. \u20ac"), ("series", "Net sales ($m)", "2024: $14m, 2025: $11m"),
    ("title", "Net sales rose to a record $16m", "2024: 14, 2025: 11"), ("axis", "Net sales", "2024: 14, 2025: 11"),             # a sentence is no unit
])
def test_the_unit_may_stand_at_the_axis_or_in_the_heading_of_the_chart(tmp_path, where, words, want):
    from pptx import Presentation
    p = plain(tmp_path / "d.pptx", ("Net sales rose every year", [], [(YEARS, {words if where == "series" else "S": (10, 12, 14, 11)}, "0")]))
    d = Presentation(p)
    chart = next(s.chart for s in d.slides[0].shapes if s.has_chart)
    if where == "axis":
        chart.value_axis.axis_title.text_frame.text = words
    chart.has_title = where == "title"
    if where == "title":
        chart.chart_title.text_frame.text = words
    d.save(p)
    assert held(p, "Net sales rose every year", ["2024 14", "2025 11"])["shown"] == want


def test_two_series_keep_each_its_own_unit(tmp_path):
    from pptx import Presentation
    p = plain(tmp_path / "d.pptx", ("Sales and margin rose every year", [], [(YEARS, {"Sales": (10, 12, 14, 11), "Margin": (8, 7, 6, 9)}, "0")]))
    d = Presentation(p)
    chart = next(s.chart for s in d.slides[0].shapes if s.has_chart)
    for s, f in zip(chart.plots[0].series, ('"$"0"m"', '0"%"')):
        s.data_labels.show_value, s.data_labels.number_format, s.data_labels.number_format_is_linked = True, f, False
    d.save(p)
    assert held(p, "Sales and margin rose every year", ["Sales 2025 11", "Margin 2024 6"])["shown"] == "Sales 2025: $11m; Margin 2024: 6%"


@pytest.mark.parametrize("unit, wrong, right", [("\u00a3m", "$48m", "\u00a348m"), ("\u20acm", "48 thousand euros", "\u20ac48m"), ("%", "$48", "48%")])
def test_a_wrong_unit_is_told_with_both_units(tmp_path, unit, wrong, right):
    """"It says '$48m', but the figures are 2025 48" left the person to guess what is wrong."""
    from meshpool_harness.filereply import _point
    p, say = tmp_path / "deck.pptx", f"Spending came to {wrong} in 2025"
    render([{"archetype": "column_trend", "title": "Capital expenditure", "subtitle": f"Capital expenditure, {unit}", "bullets": [{"text": say}], "source": {"text": "Own records"},
             "chart": {"kind": "column", "unit": unit, "categories": ["2022", "2023", "2024", "2025"], "series": [{"name": "Capex", "values": [30, 42, 55, 48]}]}}], str(p))
    f, = found(p, quote=say, values=["2025", "48"], fix="")
    for arabic in (False, True):
        told = _point("deck.pptx", f, arabic)
        assert wrong in told and f"2025: {right}" in told, told


@pytest.mark.parametrize("line, values, fix, shown", [
    ("Retail drove most of the growth to 110 in 2025", ["Retail 2021 40", "Retail 2025 70", "SME 2021 10", "SME 2025 40"], "Retail drove half of the growth, $30m of $60m", "Retail 2025: $70m"),
    ("SME delivered a third of the growth", ["Retail 2021 40", "Retail 2025 70", "SME 2021 10", "SME 2025 40"], "SME delivered half of the growth", "SME 2025: $40m"),
    ("SME added $20m of the $30m rise since 2023", ["Retail 2023 52", "Retail 2025 70", "SME 2023 20", "SME 2025 40"], "SME added $20m of the $38m rise since 2023", "Retail 2023: $52m"),
    ("SME added $25m of the $38m rise since 2023", ["SME 2023 20", "SME 2025 40"], "SME added $20m of the $38m rise since 2023", "SME 2023: $20m"),
    ("Retail sits below SME in every year", ["Retail 2021 40", "SME 2021 10"], "Retail sits above SME in every year", "Retail 2021: $40m"),
])
def test_a_share_a_part_of_a_rise_and_a_comparison_are_the_readers_to_judge(tmp_path, line, values, fix, shown):
    """Two lists of words (P35, P36) and a third one for "below", "ahead of" (consistency.py) read these sentences in code. On 39 wrong lines of 60 new
    decks they caught none, and the one reading told 36 of 40. So they are gone; what the reader objects to stands, with the values of the chart."""
    p = tmp_path / "deck.pptx"
    r = render([{"archetype": "column_trend", "title": "Revenue by segment", "subtitle": "Revenue, $m", "bullets": [{"text": line}], "source": {"text": "Own records"},
                 "chart": {"kind": "stacked_column", "unit": "$m", "categories": ["2021", "2022", "2023", "2024", "2025"],
                           "series": [{"name": "Retail", "values": [40, 46, 52, 60, 70]}, {"name": "SME", "values": [10, 14, 20, 28, 40]}]}}], str(p))
    assert not r.get("errors")
    f, = found(p, quote=line, values=values, fix=fix)
    assert shown.split(" ", 1)[1] in f["shown"] and all(v.split()[-1] in f["shown"] for v in values), f["shown"]
    assert "work it out" not in f["message"], f["message"]
