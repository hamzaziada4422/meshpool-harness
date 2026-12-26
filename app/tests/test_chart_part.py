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
    assert f["where"] == "slide 1" and "slide 1 shows 2022 30, 2023 42, 2024 55, 2025 48" in f["why"]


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
    notes = [x.split("): ", 1)[1] for x in shown[0].splitlines() if "): look at | " in x or "): the files say | " in x]
    assert len(notes) == 2
    for quote in [x for n in notes for x in (n, n.split(" | ")[1])]:
        assert found(p, kind=kind, quote=quote, against="Capex | 30 | 42 | 55 | 48", values=["48"], fix="") == [], quote
    assert len(found(p, kind=kind, quote="The new line alone took $42m of the 2025 spend", against="Capex | 30 | 42 | 55 | 48", values=["48"], fix="")) == 1
