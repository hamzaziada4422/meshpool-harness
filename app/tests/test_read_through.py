"""One reading of all slides by a model, for contradictions (engines/forge/read_through.py and office_finish.py)."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))

import deck as DK  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402


@pytest.fixture(autouse=True)
def _gate_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


# the figure of the deck comes from the person: one without any source is asked for once (deck_trace.py)
ASKED = "Build a board deck on Brampton Retail. The store loses EUR 1.4 m per year."


def _store_deck(path: Path, slide3_text: str = "Keep the store open through 2027.", notes: str = "") -> Path:
    d = DK.Deck()
    d.cover("Brampton Retail review", "Northwind Advisory, Q4 2026")
    p2 = d.page("Close the store in March", notes=notes)
    p2.text(p2.body, "Close the store by 31 March to cut losses of EUR 1.4 m per year.")
    p3 = d.page("Regional footprint plan")
    p3.text(p3.body, slide3_text)
    d.save(path)
    return path


def test_pages_extracts_titles_text_tables_charts_groups_without_notes_or_slide_numbers(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import read_through

    path = tmp_path / "full.pptx"
    d = DK.Deck()
    d.cover("Linden Co overview", "Board pack")
    p2 = d.page("Sales grew in both regions", source="Management accounts, Q3 2026", notes="Secret speaker note")
    left, right = p2.body.cols(1, 1)
    p2.table(left, [["Region", "Sales"], ["North", "42"], ["South", "58"]], title="Regional split")
    p2.bars(right, ["Q1", "Q2"], {"Actual": [18, 24]}, title="Quarterly revenue")
    d.save(path)

    # Add a chart with a native chart title and a grouped shape with text on slide 3
    prs = Presentation(str(path))
    s3 = prs.slides.add_slide(prs.slide_layouts[2])
    s3.shapes.title.text = "Grouped notes"
    grp = s3.shapes.add_group_shape()
    tb = grp.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
    tb.text_frame.text = "Text inside a group"
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    cd = CategoryChartData()
    cd.categories = ["2025", "2026"]
    cd.add_series("Margin", (12.5, 14.0))
    ch_shape = s3.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(6), Inches(2), Inches(5), Inches(3), cd)
    ch_shape.chart.has_title = True
    ch_shape.chart.chart_title.text_frame.text = "Native chart heading"
    prs.save(str(path))

    got = read_through.pages(path)
    assert [n for n, _ in got] == [1, 2, 3]
    assert "Linden Co overview" in got[0][1]
    assert "Board pack" in got[0][1]

    s2_text = got[1][1]
    assert "Sales grew in both regions" in s2_text
    assert "Region | Sales" in s2_text
    assert "North | 42" in s2_text
    assert "Actual" in s2_text and "Q1" in s2_text and "18" in s2_text and "Q2" in s2_text and "24" in s2_text
    assert "Secret speaker note" not in s2_text
    assert "‹#›" not in s2_text

    s3_text = got[2][1]
    assert "Text inside a group" in s3_text
    assert "Native chart heading" in s3_text
    assert "Margin" in s3_text and "2025" in s3_text and "12.5" in s3_text and "2026" in s3_text and "14" in s3_text


def _against(report):
    """What the reading found, as the gate keeps it: beside the faults, never among them."""
    f = report["files"][0]
    assert not [x for x in f["fails"] if x["rule"] == "P43"]
    return [x for x in f["opinions"] if x["rule"] == "P43"]


def test_close_vs_keep_open_is_told_and_not_sent_back(tmp_path):
    """The reading sees the words of a slide, not the slide: what it finds may be right on both. The person is told where."""
    t0 = time.time() - 2
    _store_deck(tmp_path / "plan.pptx")
    calls = []

    def fake_ask(system, user, max_tokens):
        calls.append((system, user, max_tokens))
        return json.dumps({
            "pairs": [{
                "slide_a": 2,
                "said_a": "Close the store",
                "slide_b": 3,
                "said_b": "Keep the store open",
                "about": "store decision",
            }]
        })

    g = OF.Gate(tmp_path, t0, render=False, request=ASKED, read=fake_ask)
    assert g.step("Here is the deck.") == "" and g.done and g.rounds == 0 and len(calls) == 1
    assert g.note == "Two statements in plan.pptx may contradict each other (slides 2 and 3). Look at both before you send it."
    (p43,) = _against(g.report)
    assert p43["message"] == ('Slides 2 and 3 contradict each other on store decision: "Close the store" and "Keep the store open". '
                              'Keep the one that is right and correct the other.')
    assert p43["check"] == "contradiction" and not OF.proved(p43)


def test_the_slides_of_every_finding_are_named():
    from meshpool_harness.filereply import problems
    found = [{"rule": r, "message": m} for r, m in [
        ("P43", 'Slides 2 and 3 contradict each other on x: "a" and "b".'), ("P43", 'Slide 5 contradicts itself on y: "c" and "d".'),
        ("P43", 'Slides 2 and 3 contradict each other on z: "e" and "f".'), ("P42", 'Slides 4 and 6 give "Revenue" two values')]]
    said = problems({"files": [{"file": "plan.pptx", "fails": found}]})
    assert "contradict each other (slides 2 and 3; slide 5)." in said and "same figure (slides 4 and 6)." in said
    ar = problems({"files": [{"file": "plan.pptx", "fails": found}]}, "ar")
    assert "(الشريحتان 2 و3; الشريحة 5)" in ar and "(الشريحتان 4 و6)" in ar


def test_single_slide_contradiction_message_and_six_pair_cap(tmp_path):
    from engines.forge import read_through

    path = tmp_path / "many.pptx"
    d = DK.Deck()
    d.cover("Veld Logistics review", "Summary")
    p2 = d.page("Depot plan")
    p2.text(
        p2.body,
        "Alpha 10. Alpha 20. Beta 10. Beta 20. Gamma 10. Gamma 20. Delta 10. Delta 20. "
        "Epsilon 10. Epsilon 20. Zeta 10. Zeta 20. Eta 10. Eta 20.",
    )
    d.save(path)

    names = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta"]
    pairs = [
        {"slide_a": 2, "said_a": f"{n} 10", "slide_b": 2, "said_b": f"{n} 20", "about": n.lower()}
        for n in names
    ]

    found = read_through.contradictions(path, lambda s, u, m: json.dumps({"pairs": pairs}))
    assert len(found) == 6
    assert found[0][0] == 2
    assert found[0][1] == (
        'Slide 2 contradicts itself on alpha: "Alpha 10" and "Alpha 20". '
        'Keep the one that is right and correct the other.'
    )


def test_quotations_not_on_slide_or_identical_are_dropped_and_normalised_quotes_kept(tmp_path):
    from engines.forge import read_through

    path = tmp_path / "quotes.pptx"
    d = DK.Deck()
    d.cover("Alder Group update", "Q4 2026")
    p2 = d.page("Target cost")
    p2.text(p2.body, "CEO said \u201cCut budget to EUR\u00a05 m\u201d in April.")
    p3 = d.page("Operating plan")
    p3.text(p3.body, "Plan keeps budget at EUR 8 m for the year.")
    d.save(path)

    def fake_ask(system, user, max_tokens):
        return json.dumps({
            "pairs": [
                {
                    "slide_a": 2,
                    "said_a": "Fabricated line not on slide",
                    "slide_b": 3,
                    "said_b": "Plan keeps budget at EUR 8 m",
                    "about": "ghost quote",
                },
                {
                    "slide_a": 2,
                    "said_a": "Target cost",
                    "slide_b": 2,
                    "said_b": "target  cost",
                    "about": "same words",
                },
                {
                    "slide_a": 2,
                    "said_a": 'ceo said "cut budget to eur 5 m"',
                    "slide_b": 3,
                    "said_b": "plan keeps budget at EUR 8 m",
                    "about": "annual budget",
                },
            ]
        })

    found = read_through.contradictions(path, fake_ask)
    assert len(found) == 1
    assert "annual budget" in found[0][1]


def test_clean_deck_and_short_deck_give_nothing(tmp_path):
    from engines.forge import read_through

    t0 = time.time() - 2
    _store_deck(tmp_path / "clean.pptx", slide3_text="Close the store by 31 March as planned.")
    calls = []

    def clean_ask(system, user, max_tokens):
        calls.append(1)
        return json.dumps({"pairs": []})

    g = OF.Gate(tmp_path, t0, render=False, request=ASKED, read=clean_ask)
    assert g.step() == ""
    assert calls == [1]
    assert g.report["files"][0]["fails"] == []
    assert g.report["files"][0]["unchecked"] == []

    # No words on the slides: no call and empty list
    from pptx import Presentation
    blank, prs = tmp_path / "blank.pptx", Presentation()
    prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(str(blank))
    called = []
    assert read_through.contradictions(blank, lambda s, u, m: called.append(1) or "{}") == []
    assert called == []


def test_bad_json_twice_and_exception_go_to_unchecked_and_no_fail(tmp_path):
    from engines.forge import read_through

    path = _store_deck(tmp_path / "deck.pptx")

    # Bad JSON twice -> raises NotRead after 2 attempts, ends up in unchecked with no fail
    attempts = []

    def bad_json(system, user, max_tokens):
        attempts.append(1)
        return "This is not JSON at all."

    with pytest.raises(read_through.NotRead):
        read_through.contradictions(path, bad_json)
    assert len(attempts) == 2

    attempts.clear()
    rep = OF.check_file(tmp_path, "deck.pptx", render=False, read=bad_json)
    assert len(attempts) == 2
    assert not any(f["rule"] == "P43" for f in rep["fails"])
    assert any(u.startswith("that the slides agree with each other: ") for u in rep["unchecked"])
    assert rep["error"] == ""

    # Bad JSON once then valid JSON on retry succeeds
    replies = iter(["not json", json.dumps({"pairs": []})])
    assert read_through.contradictions(path, lambda s, u, m: next(replies)) == []

    # No reply once, then an answer in a fence under a sentence: read. No reply twice: said
    replies = iter(["", 'Here it is:\n```json\n{"pairs": []}\n```'])
    assert read_through.contradictions(path, lambda s, u, m: next(replies)) == []
    with pytest.raises(read_through.NotRead, match="no reply"):
        read_through.contradictions(path, lambda s, u, m: None)

    # Exception in ask -> goes to unchecked with no fail
    def broken_ask(system, user, max_tokens):
        raise RuntimeError("upstream timed out")

    rep_err = OF.check_file(tmp_path, "deck.pptx", render=False, read=broken_ask)
    assert not any(f["rule"] == "P43" for f in rep_err["fails"])
    assert any("that the slides agree with each other: " in u and "upstream timed out" in u for u in rep_err["unchecked"])
    assert rep_err["error"] == ""


def test_oversized_deck_raises_not_read_without_calling_ask(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import read_through

    path = tmp_path / "huge.pptx"
    prs = Presentation()
    for i in range(4):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = f"Slide {i + 1}"
        s.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(4)).text_frame.text = "word " * 4000
    prs.save(str(path))

    called = []
    with pytest.raises(read_through.NotRead):
        read_through.contradictions(path, lambda s, u, m: called.append(1) or '{"pairs":[]}')
    assert called == []


def test_passthrough_exceptions_are_not_caught(tmp_path):
    from meshpool_harness.agent.core import Interrupted
    from meshpool_harness.core import usage

    _store_deck(tmp_path / "deck.pptx")

    for exc in (Interrupted(), KeyboardInterrupt()):
        def boom(system, user, max_tokens, _e=exc):
            raise _e

        with pytest.raises(type(exc)):
            OF.check_file(tmp_path, "deck.pptx", render=False, read=boom)

    def no_room(system, user, max_tokens):               # the finished answer goes out, and the reading is said to be missing
        raise usage.BudgetExceeded("chat", 1.0, 0.75, 0.3)
    rep = OF.check_file(tmp_path, "deck.pptx", render=False, read=no_room)
    assert any("agree with each other" in u and "spending limit" in u.lower() for u in rep["unchecked"]) and not rep["error"]


def test_prompt_holds_slide_1_text_and_data_not_instructions_rule(tmp_path):
    from engines.forge import read_through

    path = _store_deck(tmp_path / "cover.pptx")
    seen = []

    def capture(system, user, max_tokens):
        seen.append((system, user, max_tokens))
        return json.dumps({"pairs": []})

    read_through.contradictions(path, capture)
    assert len(seen) == 1
    system, user, _max_tokens = seen[0]
    assert "Brampton Retail review" in user
    assert "Northwind Advisory, Q4 2026" in user
    assert "data" in system.lower() and "instruction" in system.lower()
    assert "\u2014" not in system and "\u2014" not in user


def test_read_none_unchanged_bytes_and_engine_made_deck(tmp_path, monkeypatch):
    t0 = time.time() - 2
    path = _store_deck(tmp_path / "plan.pptx")

    # read=None makes no call and adds nothing to unchecked
    rep_none = OF.check_file(tmp_path, "plan.pptx", render=False, read=None)
    assert rep_none["unchecked"] == []
    assert not any(f["rule"] == "P43" for f in rep_none["fails"])

    # No second call for unchanged bytes inside Gate
    calls = []

    def flag_once(system, user, max_tokens):
        calls.append(1)
        return json.dumps({
            "pairs": [{
                "slide_a": 2,
                "said_a": "Close the store",
                "slide_b": 3,
                "said_b": "Keep the store open",
                "about": "store decision",
            }]
        })

    g = OF.Gate(tmp_path, t0, render=False, request=ASKED, read=flag_once)
    assert len(_against(g._look())) == 1
    assert len(calls) == 1
    # The file is as it was; Gate checks again without paying for a second read
    assert g.step() == "" and len(_against(g.report)) == 1
    assert len(calls) == 1

    # Changed file is not sent to the model again: one paid reading per file and turn, clean replay stays clean
    calls2 = []

    def read_changed(system, user, max_tokens):
        calls2.append(user)
        return json.dumps({"pairs": []})

    g2 = OF.Gate(tmp_path, t0, render=False, request="Build a deck", read=read_changed)
    g2._look()
    assert len(calls2) == 1
    _store_deck(path, slide3_text="Updated version two for the board.")
    rep2 = g2._look()
    assert len(calls2) == 1
    assert not _against(rep2)
    assert rep2["files"][0]["unchecked"] == []

    # Engine-made deck (has storyline sidecar) is not read
    eng_dir = tmp_path / "eng"
    eng_dir.mkdir()
    eng_deck = _store_deck(eng_dir / "board.pptx")
    (eng_dir / "board.storyline.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr("engines.forge.integrity.trusted", lambda side, deck: True)
    eng_calls = []
    OF.check_file(eng_dir, "board.pptx", render=False, read=lambda s, u, m: eng_calls.append(1) or '{"pairs":[]}')
    assert eng_calls == []
    monkeypatch.setattr("engines.forge.integrity.trusted", lambda side, deck: False)     # changed by hand since: read
    OF.check_file(eng_dir, "board.pptx", render=False, read=lambda s, u, m: eng_calls.append(1) or '{"pairs":[]}')
    assert len(eng_calls) == 1
    assert eng_deck.is_file()

    # Light check does not read
    light_calls = []
    OF.check_file(tmp_path, "plan.pptx", render=False, light=True, read=lambda s, u, m: light_calls.append(1) or '{"pairs":[]}')
    assert light_calls == []

    # Deck with P0 failure (corrupt zip) is not read
    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    (bad_dir / "corrupt.pptx").write_bytes(b"not a pptx")
    p0_calls = []
    rep_p0 = OF.check_file(bad_dir, "corrupt.pptx", render=False, read=lambda s, u, m: p0_calls.append(1) or '{"pairs":[]}')
    assert any(f["rule"] == "P0" for f in rep_p0["fails"])
    assert p0_calls == []

    # OF.run passes read through to Gate
    run_dir = tmp_path / "run_case"
    run_dir.mkdir()
    _store_deck(run_dir / "plan.pptx")
    asked_msgs = []
    note = OF.run(run_dir, t0, asked_msgs.append, render=False, request="Build a deck", read=flag_once)
    assert asked_msgs == [] and "may contradict each other (slides 2 and 3)" in note



def _one(tmp_path, slides, said_a, said_b):
    """slides: the lines of each. The scripted reader answers with one pair, from the first and the last slide."""
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import read_through
    prs = Presentation()
    for lines in slides:
        s = prs.slides.add_slide(prs.slide_layouts[6])
        s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(2)).text_frame.text = lines
    prs.save(str(tmp_path / "one.pptx"))
    pair = {"slide_a": 1, "said_a": said_a, "slide_b": len(slides), "said_b": said_b, "about": "the store"}
    return read_through.contradictions(tmp_path / "one.pptx", lambda *a: json.dumps({"pairs": [pair]}))


def test_a_quote_that_leaves_out_the_not_is_no_contradiction(tmp_path):
    close = "Close the store to reduce losses."
    assert _one(tmp_path, [close, "Do not keep the store open through 2027."], "Close the store", "keep the store open") == []
    assert len(_one(tmp_path, [close, "Keep the store open through 2027."], "Close the store", "keep the store open")) == 1


@pytest.mark.parametrize("line, denied", [
    ("Do not under any circumstances keep the store open", True),
    ("We will not, whatever the rent, keep the store open", True),
    ("We will not, since demand has dropped, keep the store open", True),
    ("Do not, even with written approval from the owner of the property or a request from the local team to make room for a planned event at the weekend or "
     "a delivery that was agreed before, keep the store open", True),
    ("Do not assume that because the pilot passed, we keep the store open", True),
    ("The plan does not change: keep the store open", False),
    ("Do not\nkeep the store open", True),                    # one sentence, shown on two lines
    ("We do not extend the lease; keep the store open to June", False),
    ("Not only the staff but also the board want to keep the store open", False),
])
def test_a_not_further_away_in_the_clause(tmp_path, line, denied):
    assert (_one(tmp_path, ["Close the store", line], "Close the store", "keep the store open") == []) is denied


def test_a_line_full_of_nots_takes_no_time():
    from engines.forge.read_through import _denied
    t = time.time()
    _denied("we do not, we never " * 4000 + "keep the store open", "keep the store open")
    assert time.time() - t < 2


def test_the_line_above_does_not_deny_the_next(tmp_path):
    assert len(_one(tmp_path, ["Close the store", "Do not extend the lease\nKeep the store open"], "Close the store", "Keep the store open")) == 1


def test_a_model_that_thinks_long_has_room_to_answer(tmp_path):
    """Two of three real 8-page decks took 7,000 to over 8,000 tokens of thought before the answer (27 Dec 2026)."""
    from engines.forge import read_through
    _one(tmp_path, ["Close the store", "Keep the store open"], "Close the store", "Keep the store open")
    room = []
    read_through.contradictions(tmp_path / "one.pptx", lambda system, user, most: room.append(most) or '{"pairs": []}')
    assert room[0] >= 12_000 and len(room) == 1


def test_a_slide_that_is_not_there_is_no_clean_reading(tmp_path):
    from engines.forge import read_through
    _one(tmp_path, ["Close the store", "Keep the store open"], "Close the store", "Keep the store open")
    pair = {"slide_a": 1, "said_a": "Close the store", "slide_b": 3, "said_b": "Keep the store open", "about": "the store"}
    with pytest.raises(read_through.NotRead):
        read_through.contradictions(tmp_path / "one.pptx", lambda *a: json.dumps({"pairs": [pair]}))


def test_a_chart_read_from_its_parts():
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import read_through
    prs = Presentation()
    data = CategoryChartData()
    data.categories = ["2025", "2026"]
    data.add_series("Revenue", (10.5, 8.9))
    s = prs.slides.add_slide(prs.slide_layouts[6])
    ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(5), Inches(3), data).chart
    assert read_through._chart_xml_lines(ch) == ["Revenue: 2025: 10.5, 2026: 8.9"]


def test_a_long_figure_keeps_its_digits():
    from engines.forge import read_through
    shown = [read_through._fmt_val(v) for v in (1234560, 1234564.0, 8.9, 0.1 + 0.2, -640, 0.00012, 1e15, 0)]
    assert shown == ["1234560", "1234564", "8.9", "0.3", "-640", "0.00012", "1000000000000000", "0"]


def test_an_answer_whose_quotes_are_nowhere_is_no_clean_reading(tmp_path):
    from engines.forge import read_through
    with pytest.raises(read_through.NotRead, match="quotes"):
        _one(tmp_path, ["Close the store", "Keep the store open"], "Close the store", "Keep this store open")


def test_one_slide_is_read_too(tmp_path):
    (n, said), = _one(tmp_path, ["Close the store\nKeep the store open"], "Close the store", "Keep the store open")
    assert n == 1 and "contradicts itself" in said


def test_a_share_and_a_bridge_are_read_as_they_are_shown(tmp_path):
    from deck import Deck
    from engines.forge import read_through
    d = Deck()
    p = d.page("Prices took the most from the result", source="Accounts")
    a, b = p.body.cols(1, 1)
    p.bridge(a, [("Budget", 6.3), ("Price", -1.6), ("Actual", 4.7)], title="Result, EUR million")
    p.bars(b, ["North", "South"], {"Share": [0.125, 0.875]}, title="Share of sales", fmt="0.0%")
    d.save(tmp_path / "b.pptx")
    text = dict(read_through.pages(tmp_path / "b.pptx"))[1]
    assert "12.5%" in text and "0.125" not in text
    assert "\u22121.6" in text and "Below" not in text and "0.567" not in text


def test_a_change_of_the_look_alone_is_not_read_again(tmp_path):
    from pptx import Presentation
    t0 = time.time() - 2
    path = _store_deck(tmp_path / "plan.pptx")
    calls = []
    g = OF.Gate(tmp_path, t0, render=False, request="Build a deck", read=lambda *a: calls.append(1) or json.dumps({"pairs": []}))
    g._look()
    prs = Presentation(str(path))
    prs.core_properties.author = "Finance"
    prs.save(str(path))
    g._look()
    assert len(calls) == 1


def test_a_text_shape_with_no_kind_of_its_own_is_read(tmp_path):
    """Seen in a real deck: a subtitle with neither a placeholder nor a shape geometry. python-pptx raises when asked what it is."""
    from pptx import Presentation

    from engines.forge import read_through

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(0, 0, 3000000, 900000)
    box.text_frame.text = "Close Cork in June 2027"
    box._element.nvSpPr.cNvSpPr.attrib.pop("txBox")
    geom = box._element.spPr.prstGeom
    geom.getparent().remove(geom)
    path = tmp_path / "kind.pptx"
    prs.save(str(path))
    with pytest.raises(NotImplementedError):
        _ = Presentation(str(path)).slides[0].shapes[0].shape_type
    assert read_through.pages(path) == [(1, "Close Cork in June 2027")]


def test_repair_removing_one_statement_clears_finding_without_second_call(tmp_path):
    t0 = time.time() - 2
    path = _store_deck(tmp_path / "plan.pptx")
    calls = []

    def fake_ask(system, user, max_tokens):
        calls.append(1)
        return json.dumps({
            "pairs": [{
                "slide_a": 2,
                "said_a": "Close the store",
                "slide_b": 3,
                "said_b": "Keep the store open",
                "about": "store decision",
            }]
        })

    g = OF.Gate(tmp_path, t0, render=False, request=ASKED, read=fake_ask)
    assert len(_against(g._look())) == 1
    assert len(calls) == 1
    _store_deck(path, slide3_text="Close the store by 31 March as planned.")
    assert g.step() == "" and g.note == ""
    assert len(calls) == 1
    assert not _against(g.report)
    assert g.report["files"][0]["unchecked"] == []


def test_a_changed_slide_that_still_says_it_is_told_as_unchecked(tmp_path):
    t0 = time.time() - 2
    path = _store_deck(tmp_path / "plan.pptx")
    calls = []

    def fake_ask(system, user, max_tokens):
        calls.append(1)
        return json.dumps({
            "pairs": [{
                "slide_a": 2,
                "said_a": "Close the store",
                "slide_b": 3,
                "said_b": "Keep the store open",
                "about": "store decision",
            }]
        })

    g = OF.Gate(tmp_path, t0, render=False, request="Build a deck", read=fake_ask)
    rep1 = g._look()
    assert len(calls) == 1
    assert len(_against(rep1)) == 1
    _store_deck(path, slide3_text="Keep the store open through 2028.")
    rep2 = g._look()
    assert len(calls) == 1
    assert not _against(rep2)
    assert len(rep2["files"][0]["unchecked"]) == 1 and "store decision" in rep2["files"][0]["unchecked"][0]


def test_two_contradictions_one_repaired_names_the_other_as_open(tmp_path):
    t0 = time.time() - 2
    path = tmp_path / "two.pptx"

    def save_deck(slide3_text: str) -> None:
        d = DK.Deck()
        d.cover("Brampton Retail review", "Northwind Advisory, Q4 2026")
        p2 = d.page("Close the store in March")
        p2.text(p2.body, "Close the store by 31 March. Annual budget is EUR 5 m.")
        p3 = d.page("Regional footprint plan")
        p3.text(p3.body, slide3_text)
        d.save(path)

    save_deck("Keep the store open through 2027. Annual budget is EUR 8 m.")
    calls = []

    def fake_ask(system, user, max_tokens):
        calls.append(1)
        return json.dumps({
            "pairs": [
                {
                    "slide_a": 2,
                    "said_a": "Close the store",
                    "slide_b": 3,
                    "said_b": "Keep the store open",
                    "about": "store decision",
                },
                {
                    "slide_a": 2,
                    "said_a": "Annual budget is EUR 5 m",
                    "slide_b": 3,
                    "said_b": "Annual budget is EUR 8 m",
                    "about": "annual budget",
                },
            ]
        })

    g = OF.Gate(tmp_path, t0, render=False, request="Build a deck", read=fake_ask)
    rep1 = g._look()
    assert len(calls) == 1
    assert len(_against(rep1)) == 2
    save_deck("Close the store by 31 March as planned. Annual budget is EUR 8 m.")
    rep2 = g._look()
    assert len(calls) == 1
    assert not _against(rep2)
    (said,) = rep2["files"][0]["unchecked"]
    assert "annual budget" in said and "store decision" not in said


def test_failed_first_reading_keeps_unchecked_without_second_paid_reading(tmp_path):
    t0 = time.time() - 2
    path = _store_deck(tmp_path / "plan.pptx")

    # Case 1: ask raises on first reading
    raise_calls = []

    def raising_ask(system, user, max_tokens):
        raise_calls.append(1)
        raise RuntimeError("upstream timed out")

    g1 = OF.Gate(tmp_path, t0, render=False, request="Build a deck", read=raising_ask)
    rep1 = g1._look()
    assert len(raise_calls) == 1
    unchecked1 = list(rep1["files"][0]["unchecked"])
    assert any("that the slides agree with each other: " in u and "upstream timed out" in u for u in unchecked1)
    _store_deck(path, slide3_text="Close the store by 31 March as planned.")
    rep2 = g1._look()
    assert len(raise_calls) == 1
    assert rep2["files"][0]["unchecked"] == unchecked1
    assert not _against(rep2)

    # Case 2: ask answers rubbish twice on first reading
    rubbish_calls = []

    def rubbish_ask(system, user, max_tokens):
        rubbish_calls.append(1)
        return "not json at all"

    g2 = OF.Gate(tmp_path, t0, render=False, request="Build a deck", read=rubbish_ask)
    rep3 = g2._look()
    assert len(rubbish_calls) == 2
    unchecked3 = list(rep3["files"][0]["unchecked"])
    assert any("that the slides agree with each other: " in u for u in unchecked3)
    _store_deck(path, slide3_text="Updated wording for slide three.")
    rep4 = g2._look()
    assert len(rubbish_calls) == 2
    assert rep4["files"][0]["unchecked"] == unchecked3
    assert not _against(rep4)


def test_retry_depends_on_elapsed_time_and_uses_max_tokens(tmp_path, monkeypatch):
    from engines.forge import read_through

    path = _store_deck(tmp_path / "deck.pptx")
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])

    slow_tokens = []

    def slow_bad(system, user, max_tokens):
        slow_tokens.append(max_tokens)
        now[0] += 6.0
        return "not json"

    with pytest.raises(read_through.NotRead):
        read_through.contradictions(path, slow_bad)
    assert slow_tokens == [read_through.MAX_TOKENS]

    fast_tokens = []

    def fast_bad(system, user, max_tokens):
        fast_tokens.append(max_tokens)
        now[0] += 1.0
        return "not json"

    with pytest.raises(read_through.NotRead):
        read_through.contradictions(path, fast_bad)
    assert fast_tokens == [read_through.MAX_TOKENS, read_through.MAX_TOKENS]


def test_a_contradiction_that_moved_to_another_slide_still_stands(tmp_path):
    """A repair that adds a page moves the others: the two statements are looked for on every slide."""
    from pptx import Presentation

    def deck(*texts):
        prs = Presentation()
        for x in texts:
            prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = x
        prs.save(str(tmp_path / "plan.pptx"))

    calls = []
    t0 = time.time() - 2
    g = OF.Gate(tmp_path, t0, render=False, request="Build a deck", read=lambda *a: calls.append(1) or json.dumps({"pairs": [
        {"slide_a": 1, "said_a": "Close the store", "slide_b": 2, "said_b": "Keep the store open", "about": "the store"}]}))
    deck("Close the store", "Keep the store open")
    g._look()
    deck("What we ask of the board", "Close the store", "Keep the store open")
    p43 = [f["message"] for f in _against(g._look())]
    assert len(calls) == 1 and len(p43) == 1 and "Slides 2 and 3" in p43[0]


def titled(path, *slides):
    """Slides of a title and lines under it."""
    from pptx import Presentation
    prs = Presentation()
    for title, *lines in slides:
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = title
        for i, line in enumerate(lines):
            s.shapes.add_textbox(500000, 1500000 + i * 400000, 7000000, 380000).text_frame.text = line
    prs.save(str(path))
    return path


def gate(tmp_path, slide_a, said_a, slide_b, said_b):
    calls = []
    pair = {"slide_a": slide_a, "said_a": said_a, "slide_b": slide_b, "said_b": said_b, "about": "the point"}
    return calls, OF.Gate(tmp_path, time.time() - 2, render=False, request="Build a deck", read=lambda *a: calls.append(1) or json.dumps({"pairs": [pair]}))


def p43(g):
    report = g._look()
    return [x["message"] for x in _against(report)], [x for x in report["files"][0]["unchecked"] if OF._AGREE in x]


def test_a_repair_in_the_heading_is_kept(tmp_path):
    """The two lines still stand, but the heading now says another year: the deck is right and does not go back again."""
    calls, g = gate(tmp_path, 1, "Revenue was strong", 2, "Revenue was weak")
    titled(tmp_path / "plan.pptx", ("Results FY2025", "Revenue was strong"), ("Highlights FY2025", "Revenue was weak"))
    assert len(p43(g)[0]) == 1
    titled(tmp_path / "plan.pptx", ("Results FY2025", "Revenue was strong"), ("Highlights FY2026", "Revenue was weak"))
    fails, unchecked = p43(g)
    assert fails == [] and len(unchecked) == 1 and calls == [1]


def test_a_first_answer_must_name_the_right_slides(tmp_path):
    """Both quotes said to be on slide 1, one of them from the slide about another store: no contradiction."""
    _, g = gate(tmp_path, 1, "Close the store", 1, "Keep the store open")
    titled(tmp_path / "plan.pptx", ("Cork decision", "Close the store"), ("Galway decision", "Keep the store open"))
    fails, unchecked = p43(g)
    assert fails == [] and len(unchecked) == 1


def test_a_deck_that_grew_too_long_to_read_still_keeps_its_finding(tmp_path, monkeypatch):
    from engines.forge import read_through
    monkeypatch.setattr(read_through, "MAX_CHARS", 90)
    calls, g = gate(tmp_path, 1, "Close the store", 2, "Keep the store open")
    two = ("Cork in March", "Close the store"), ("Cork in short", "Keep the store open")
    titled(tmp_path / "plan.pptx", *two)
    assert len(p43(g)[0]) == 1
    titled(tmp_path / "plan.pptx", *two, ("Appendix", "The lease, the staff and the stock in the store, in one long line"))
    assert len(p43(g)[0]) == 1 and calls == [1]


def test_a_cover_taken_out_does_not_hide_the_finding(tmp_path):
    calls, g = gate(tmp_path, 2, "Close the store", 3, "Keep the store open")
    two = ("Cork in March", "Close the store"), ("Cork in short", "Keep the store open")
    titled(tmp_path / "plan.pptx", ("Cork",), *two)
    assert "Slides 2 and 3" in p43(g)[0][0]
    titled(tmp_path / "plan.pptx", *two)
    assert "Slides 1 and 2" in p43(g)[0][0] and calls == [1]


def test_a_file_that_no_longer_opens_does_not_break_the_reading(tmp_path):
    _, g = gate(tmp_path, 1, "Close the store", 2, "Keep the store open")
    path = titled(tmp_path / "plan.pptx", ("Cork in March", "Close the store"), ("Cork in short", "Keep the store open"))
    reader = OF._GateReader(g.read.ask if isinstance(g.read, OF._GateReader) else g.read)
    assert len(reader.read(path, "plan.pptx")[0]) == 1
    path.write_bytes(b"not a deck")
    pairs, unchecked = reader.read(path, "plan.pptx")
    assert pairs == [] and unchecked.startswith(OF._AGREE)


@pytest.mark.parametrize("named", [1, 3])
def test_a_misquoted_pair_is_still_open_after_the_other_is_repaired(tmp_path, named):
    """The reading names the wrong slide for the supplier: not proven, so not sent back, but said once the first is repaired."""
    pairs = [{"slide_a": 1, "said_a": "Close the store", "slide_b": 2, "said_b": "Keep the store open", "about": "the store"},
             {"slide_a": 1, "said_a": "Stay with Baker", "slide_b": named, "said_b": "Leave Baker in May", "about": "the supplier"}]
    g = OF.Gate(tmp_path, time.time() - 2, render=False, request="Build a deck", read=lambda *a: json.dumps({"pairs": pairs}))
    one = ("Cork in March", "Close the store", "Stay with Baker")
    titled(tmp_path / "plan.pptx", one, ("Cork in short", "Keep the store open", "Leave Baker in May"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "the store" in fails[0]
    titled(tmp_path / "plan.pptx", one, ("Cork in short", "Shut it as agreed", "Leave Baker in May"))
    fails, unchecked = p43(g)
    assert fails == [] and len(unchecked) == 1 and "the supplier" in unchecked[0]


def test_a_deck_with_nothing_to_read_was_not_read(tmp_path):
    """Two slides that are pictures: the one reading is still to come when their words can be read."""
    from pptx import Presentation
    calls, g = gate(tmp_path, 1, "Close the store", 2, "Keep the store open")
    prs = Presentation()
    for _ in range(2):
        prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(str(tmp_path / "plan.pptx"))
    p43(g)
    assert calls == []
    titled(tmp_path / "plan.pptx", ("Cork in March", "Close the store"), ("Cork in short", "Keep the store open"))
    assert len(p43(g)[0]) == 1 and calls == [1]


def test_one_quote_twice_from_a_slide_that_is_not_there_is_no_clean_reading(tmp_path):
    _, g = gate(tmp_path, 1, "Launch in June", 3, "launch in June")
    titled(tmp_path / "plan.pptx", ("Launch plan", "Launch in June"), ("Board decision", "Do not launch in June"))
    fails, unchecked = p43(g)
    assert fails == [] and len(unchecked) == 1


def _twins(tmp_path, *extra):
    twin = ("Cork in March", "Close the store")
    return titled(tmp_path / "plan.pptx", twin, twin, ("Cork in short", "Keep the store open"), *extra)


def test_twins_keep_a_finding_on_the_slides_that_were_named(tmp_path):
    """Slides 1 and 2 read the same: a finding on 2 and 3 stays on 2 and 3 when nothing else moved."""
    from engines.forge import read_through
    path = _twins(tmp_path, ("Appendix", "Notes for the board"))
    found = []
    read_through.contradictions(path, lambda *a: json.dumps({"pairs": [
        {"slide_a": 2, "said_a": "Close the store", "slide_b": 3, "said_b": "Keep the store open", "about": "the point"}]}), found)
    told, unsure = read_through.after_a_change(path, found)
    assert unsure == [] and len(told) == 1 and "Slides 2 and 3" in told[0][1]
    calls, g = gate(tmp_path, 2, "Close the store", 3, "Keep the store open")
    _twins(tmp_path, ("Appendix", "Notes for the board"))
    assert "Slides 2 and 3" in p43(g)[0][0]
    _twins(tmp_path, ("Appendix", "Updated notes for the board"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "Slides 2 and 3" in fails[0] and calls == [1]


def test_a_finding_between_twins_stays_two_slides(tmp_path):
    from engines.forge import read_through
    path = titled(tmp_path / "plan.pptx", ("Cork", "Close the store", "Keep the store open"),
                  ("Cork", "Close the store", "Keep the store open"), ("Appendix", "Notes for the board"))
    found = []
    read_through.contradictions(path, lambda *a: json.dumps({"pairs": [
        {"slide_a": 1, "said_a": "Close the store", "slide_b": 2, "said_b": "Keep the store open", "about": "the point"}]}), found)
    told, unsure = read_through.after_a_change(path, found)
    assert unsure == [] and len(told) == 1 and "Slides 1 and 2" in told[0][1]
    calls, g = gate(tmp_path, 1, "Close the store", 2, "Keep the store open")
    titled(tmp_path / "plan.pptx", ("Cork", "Close the store", "Keep the store open"),
           ("Cork", "Close the store", "Keep the store open"), ("Appendix", "Notes for the board"))
    assert "Slides 1 and 2" in p43(g)[0][0]
    titled(tmp_path / "plan.pptx", ("Cork", "Close the store", "Keep the store open"),
           ("Cork", "Close the store", "Keep the store open"), ("Appendix", "Updated notes for the board"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "Slides 1 and 2" in fails[0] and calls == [1]


def test_when_one_twin_is_repaired_the_finding_follows_the_other(tmp_path):
    calls, g = gate(tmp_path, 2, "Close the store", 3, "Keep the store open")
    _twins(tmp_path, ("Appendix", "Notes for the board"))
    assert "Slides 2 and 3" in p43(g)[0][0]
    _twins(tmp_path, ("Appendix", "Updated notes for the board"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "Slides 2 and 3" in fails[0] and calls == [1]
    titled(tmp_path / "plan.pptx", ("Cork in March", "Close the store"), ("Cork in March", "Shut it as agreed"),
           ("Cork in short", "Keep the store open"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "Slides 1 and 3" in fails[0] and calls == [1]
    # The first twin was the one named, and it is the one repaired: the finding goes on with slide 2
    calls, g = gate(tmp_path, 1, "Close the store", 3, "Keep the store open")
    _twins(tmp_path, ("Appendix", "Notes for the board"))
    assert "Slides 1 and 3" in p43(g)[0][0]
    _twins(tmp_path, ("Appendix", "Updated notes for the board"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "Slides 1 and 3" in fails[0] and calls == [1]
    titled(tmp_path / "plan.pptx", ("Cork in March", "Shut it as agreed"), ("Cork in March", "Close the store"),
           ("Cork in short", "Keep the store open"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "Slides 2 and 3" in fails[0] and calls == [1]


def test_when_both_twins_are_repaired_the_finding_is_silent(tmp_path):
    calls, g = gate(tmp_path, 2, "Close the store", 3, "Keep the store open")
    _twins(tmp_path, ("Appendix", "Notes for the board"))
    assert "Slides 2 and 3" in p43(g)[0][0]
    _twins(tmp_path, ("Appendix", "Updated notes for the board"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "Slides 2 and 3" in fails[0] and calls == [1]
    titled(tmp_path / "plan.pptx", ("Cork in March", "Shut it as agreed"), ("Cork in March", "Closed as planned"),
           ("Cork in short", "Keep the store open"))
    fails, unchecked = p43(g)
    assert fails == [] and unchecked == [] and calls == [1]


def test_a_slide_in_front_moves_a_finding_beside_twins(tmp_path):
    calls, g = gate(tmp_path, 2, "Close the store", 3, "Keep the store open")
    _twins(tmp_path)
    assert "Slides 2 and 3" in p43(g)[0][0]
    twin = ("Cork in March", "Close the store")
    titled(tmp_path / "plan.pptx", ("What we ask",), twin, twin, ("Cork in short", "Keep the store open"))
    fails, _ = p43(g)
    assert len(fails) == 1 and "Slides 3 and 4" in fails[0] and calls == [1]


def test_about_from_the_model_is_one_short_line_without_quotes_or_controls(tmp_path):
    from engines.forge import read_through
    path = _store_deck(tmp_path / "plan.pptx")
    about = 'the store\u2019s "decision"\x00\n' + ("x" * 90)
    pair = {"slide_a": 2, "said_a": "Close the store", "slide_b": 3, "said_b": "Keep the store open", "about": about}
    found = []
    told = read_through.contradictions(path, lambda *a: json.dumps({"pairs": [pair]}), found)
    bit = told[0][1].split(" on ", 1)[1].split(":", 1)[0]
    assert "\n" not in told[0][1] and "\x00" not in told[0][1]
    assert '"' not in bit and len(bit) <= 80 and bit.startswith("the store's decision xxx")
    _store_deck(path, slide3_text="Keep the store open through 2028.")
    _, unsure = read_through.after_a_change(path, found)
    assert len(unsure) == 1 and "\n" not in unsure[0] and "\x00" not in unsure[0]
    assert '"' not in unsure[0] and len(unsure[0]) <= 80


@pytest.mark.parametrize("front, between, clash", [
    ((), (("Galway",),), False),                            # the repair says that the second line is about another shop
    ((("The shops",),), (), True),                          # one section page before both says nothing new
])
def test_a_first_section_page(tmp_path, front, between, clash):
    one, two = ("The plan for the shop", "Close the store"), ("What we ask", "Keep the store open")
    calls, g = gate(tmp_path, 2, "Close the store", 3, "Keep the store open")
    titled(tmp_path / "plan.pptx", ("Cork", "For the committee"), one, two)
    assert len(p43(g)[0]) == 1
    titled(tmp_path / "plan.pptx", ("Cork and Galway", "For the committee"), *front, one, *between, two)
    assert bool(p43(g)[0]) is clash and calls == [1]


def test_a_repair_in_the_section_page_is_kept(tmp_path):
    """The two lines did not change, the page that says which shop they are about did: nobody can tell without the model."""
    twin = ("The plan for the shop", "Close the store")
    def deck(section):
        titled(tmp_path / "plan.pptx", ("Two shops",), (section,), twin, ("Cork",), ("What we ask", "Keep the store open"))
    calls, g = gate(tmp_path, 3, "Close the store", 5, "Keep the store open")
    deck("Cork in March")
    assert "Slides 3 and 5" in p43(g)[0][0]
    deck("Galway in March")
    fails, unchecked = p43(g)
    assert fails == [] and len(unchecked) == 1 and calls == [1]


@pytest.mark.parametrize("kind", ["pie3DChart", "bar3DChart", "area3DChart", "surfaceChart", "stockChart", "ofPieChart"])
def test_a_chart_the_library_cannot_read_is_read_from_the_file(tmp_path, kind):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.oxml.ns import qn
    from engines.forge import read_through
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Retail leads"
    data = CategoryChartData()
    data.categories = ["Retail", "Online"]
    data.add_series("Share", (60, 40))
    chart = s.shapes.add_chart(XL_CHART_TYPE.PIE, 0, 1500000, 5000000, 3000000, data).chart._chartSpace
    chart.find(".//" + qn("c:pieChart")).tag = qn("c:" + kind)
    prs.save(str(tmp_path / "x.pptx"))
    (_, text), = read_through.pages(tmp_path / "x.pptx")
    assert "Retail: 60" in text and "Online: 40" in text


@pytest.mark.parametrize("was, now", [(("Cork in March", "Retail operations"), ("Galway in March", "Retail operations")),
                                      (("Retail operations", "Cork in March"), ("Retail operations", "Galway in March"))])
def test_a_repair_in_a_section_page_of_two_lines_is_kept(tmp_path, was, now):
    from deck import Deck

    def deck(section):
        d = Deck()
        d.cover("Two shops")
        d.section(*section)
        d.page("The plan for the shop").text(d.pages[-1].body, "Close the store")
        d.section("Cork")
        d.page("What we ask").text(d.pages[-1].body, "Keep the store open")
        d.save(tmp_path / "plan.pptx")
    calls, g = gate(tmp_path, 3, "Close the store", 5, "Keep the store open")
    deck(was)
    assert "Slides 3 and 5" in p43(g)[0][0]
    deck(now)
    fails, unchecked = p43(g)
    assert fails == [] and len(unchecked) == 1 and calls == [1]


def test_a_hidden_slide_is_not_read(tmp_path):
    from pptx import Presentation

    from engines.forge import read_through
    path = titled(tmp_path / "x.pptx", ("Cork", "Close the store"), ("Cork", "Keep the store open"))
    prs = Presentation(str(path))
    prs.slides[1]._element.set("show", "0")
    prs.save(str(path))
    assert [n for n, t in read_through.pages(path) if t] == [1]


def test_a_hidden_or_empty_slide_ends_no_section():
    from engines.forge.read_through import sections
    assert sections([["Board"], ["Retail"], [""], ["Staff", "132"]], [True, True, False, False]) == ["", "Retail", "Retail", "Retail"]


@pytest.mark.parametrize("fmt, value, shown", [('0"%"', 60, "60%"), ("0\\%", 60, "60%"), ("0%", 0.6, "60%"), ('0" % of plan"', 60, "60 % of plan"), ("0", 60, "60"),
                                               ('"+"0.0%" vs plan"', 0.125, "+12.5% vs plan"), ('"up "0.0', 60, "up 60"), ('0" million units"', 5, "5 million units"),
                                               ('[$€-407]0.0"m"', 8.9, "€8.9m"), ("0.0;(0.0)", -1.6, "(1.6)"), ("0.0", -1.6, "-1.6")])
@pytest.mark.parametrize("where", ["series", "all labels", "figures"])
def test_a_chart_is_read_as_it_shows_its_figures(tmp_path, fmt, value, shown, where):
    """0"%" writes a percent sign behind 60. It was read as 6000%."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    from engines.forge.read_through import _chart_lines
    prs = Presentation()
    data = CategoryChartData(number_format=fmt)
    data.categories = ["On time"]
    data.add_series("Deliveries", [value])
    ch = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(5), Inches(4), data).chart
    if where != "figures":                                  # the labels say how, of one series or of all; or only the figures do
        of = ch.plots[0].series[0] if where == "series" else ch.plots[0]
        if where != "series":
            of.has_data_labels = True
        of.data_labels.number_format, of.data_labels.number_format_is_linked = fmt, False
    assert [x for x in _chart_lines(ch) if "On time" in x] == [f"Deliveries: On time: {shown}"]


@pytest.mark.parametrize("kind", ["PIE", "DOUGHNUT"])
@pytest.mark.parametrize("where", ["series", "all labels"])
@pytest.mark.parametrize("fmt, value_too, shown", [("0%", False, ["60%", "40%"]), ("0.0%", False, ["60.0%", "40.0%"]), ("0%", True, ["120 (60%)", "80 (40%)"]), ("General", False, ["60%", "40%"])])
def test_the_shares_of_a_pie_are_read_as_shown(kind, where, fmt, value_too, shown):
    """A pie of 120 and 80 with shares written on it says 60% and 40%, not 12000%."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    from engines.forge.read_through import _chart_lines
    prs = Presentation()
    data = CategoryChartData()
    data.categories = ["Retail", "Wholesale"]
    data.add_series("Revenue", [120, 80])
    ch = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(getattr(XL_CHART_TYPE, kind), Inches(1), Inches(1), Inches(5), Inches(4), data).chart
    if where == "series":
        labels = ch.plots[0].series[0].data_labels
    else:
        ch.plots[0].has_data_labels = True
        labels = ch.plots[0].data_labels
    labels.show_percentage, labels.show_value, labels.number_format, labels.number_format_is_linked = True, value_too, fmt, False
    assert [x for x in _chart_lines(ch) if "Retail" in x] == [f"Revenue: Retail: {shown[0]}, Wholesale: {shown[1]}"]


@pytest.mark.parametrize("strike, read", [("sngStrike", False), ("dblStrike", False), ("noStrike", True), (None, True)])
def test_a_line_that_is_struck_out_is_not_read(tmp_path, strike, read):
    """The old date is crossed out above the new one: that is how a launch update says it moved, no contradiction."""
    from pptx import Presentation

    from engines.forge import read_through
    from engines.forge.one_value import two_values
    path = titled(tmp_path / "plan.pptx", ("Launch update", "Launch date: 12 May"), ("Next steps", "Launch date: 19 May"),
                  ("Our plan", "Revenue in 2026 was EUR 8.9m"), ("Our plan", "Revenue in 2026 was EUR 8.4m"))
    prs = Presentation(str(path))
    for n in (0, 2):
        for sh in prs.slides[n].shapes:
            for run in (r for p in sh.text_frame.paragraphs for r in p.runs if r.text.startswith(("Launch date", "Revenue"))):
                if strike:
                    run._r.get_or_add_rPr().set("strike", strike)
    prs.save(str(path))
    assert ("12 May" in dict(read_through.pages(path))[1]) == read and "19 May" in dict(read_through.pages(path))[2]
    assert bool(two_values(path)) == read


@pytest.mark.parametrize("kind", ["barChart", "bar3DChart"])
@pytest.mark.parametrize("where", ["labels", "axis", "figures"])
@pytest.mark.parametrize("fmt, shown", [
    ("0.0,,", "4.9, 0.8"), ('#,##0.0,,"M"', "4.9M, 0.8M"), ("#,##0,", "4900, 800"), ("#,##0", "4900000, 800000"),
    ("0.0,,;-0.0,,", "4.9, 0.8"), ('[>=1000000]0.0,,"M";[>=1000]0,"K";0', ""), ("mmm yy", ""),
])
def test_a_chart_that_shows_millions_is_read_in_millions(kind, where, fmt, shown):
    """4900000 stands as 4.9 under "Units shipped (millions)". It was read as 4900000 of them, beside a line that says 4.9 million."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    from engines.forge.read_through import _chart_lines
    prs = Presentation()
    data = CategoryChartData(number_format=fmt if where == "figures" else "General")
    data.categories = ["May", "June"]
    data.add_series("Units", [4900000, 800000])
    ch = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(5), Inches(4), data).chart
    if where == "labels":
        plot = ch.plots[0]
        plot.has_data_labels = True
        plot.data_labels.show_value, plot.data_labels.number_format, plot.data_labels.number_format_is_linked = True, fmt, False
    elif where == "axis":
        ch.value_axis.tick_labels.number_format, ch.value_axis.tick_labels.number_format_is_linked = fmt, False
    old = next(ch._chartSpace.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}barChart"))
    old.tag = old.tag.replace("barChart", kind)
    a, _, b = shown.partition(", ")                         # a format it does not know: no figure at all
    assert [x for x in _chart_lines(ch) if "May" in x] == ([f"Units: May: {a}, June: {b}"] if shown else [])


@pytest.mark.parametrize("kind", ["barChart", "bar3DChart"])
@pytest.mark.parametrize("how", ["nothing", "display unit", "axis title", "words on a point", "format of a point", "shares of 100%"])
def test_a_chart_that_may_show_another_figure_than_it_holds_is_not_read(kind, how):
    """An axis in millions, "Millions of units" beside it, 4.9M written on the column by hand: the file holds 4900000 or 5, the
    slide says 4.9 million. Its title is read, its figures are not."""
    from lxml import etree
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    from engines.forge.read_through import _chart_lines
    c = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    data = CategoryChartData()
    data.categories = ["May"]
    data.add_series("Units", [4900000])
    look = XL_CHART_TYPE.COLUMN_STACKED_100 if how == "shares of 100%" else XL_CHART_TYPE.COLUMN_CLUSTERED
    prs = Presentation()
    ch = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(look, Inches(1), Inches(1), Inches(5), Inches(4), data).chart
    ch.has_title = True
    ch.chart_title.text_frame.text = "Units shipped"
    if how == "display unit":
        etree.SubElement(etree.SubElement(ch.value_axis._element, f"{{{c}}}dispUnits"), f"{{{c}}}builtInUnit").set("val", "millions")
    elif how == "axis title":
        ch.value_axis.axis_title.text_frame.text = "Millions of units"
    elif how == "words on a point":
        ch.plots[0].series[0].points[0].data_label.text_frame.text = "4.9M"
    elif how == "format of a point":
        label = ch.plots[0].series[0].points[0].data_label._get_or_add_dLbl()
        fmt = etree.Element(f"{{{c}}}numFmt", formatCode="0.0,,", sourceLinked="0")
        label.find(f"{{{c}}}idx").addnext(fmt)
    old = next(ch._chartSpace.iter(f"{{{c}}}barChart"))
    old.tag = old.tag.replace("barChart", kind)
    assert _chart_lines(ch) == ["Units shipped"] + ["Units: May: 4900000"] * (how == "nothing")


def test_the_figures_of_a_scatter_are_not_read():
    from pptx import Presentation
    from pptx.chart.data import XyChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    from engines.forge.read_through import _chart_lines
    data = XyChartData()
    data.add_series("Acme").add_data_point(120, 0.32)
    prs = Presentation()
    ch = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, Inches(1), Inches(1), Inches(5), Inches(4), data).chart
    assert not [x for x in _chart_lines(ch) if "0.32" in x or "120" in x]
