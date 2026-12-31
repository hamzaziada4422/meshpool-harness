"""Options scored by weight: other inputs that would break the same way, and right ones that must raise nothing."""
import pytest
from pptx.oxml.ns import qn

from deck_look import Colours, cells, contrast, off_the_page, opened, save, tables
from test_deck_look_exhibits_scatter import _broken, _prs, _scores
from test_deck_look_exhibits_scatter_more import LOOK_IDS, LOOKS, _hard_to_read
from deck import Deck


@pytest.mark.parametrize("look", LOOKS, ids=LOOK_IDS)
def test_eight_options_and_six_criteria_can_be_read_in_every_look(tmp_path, look):
    names = [f"Site {x}" for x in "ABCDEFGH"]
    rows = [(n, *[1 + (i * k + 3 * k) % 10 for i in range(8)]) for k, n in enumerate(("Saving", "Ease", "Risk", "Regulatory effort", "People", "Time to open"), 1)]
    slide, faults, _ = _scores(tmp_path, names, rows, weights=(30, 20, 20, 10, 10, 10), look=look)
    prs, table = _prs(slide), tables(slide)[0]
    assert faults == [] and _hard_to_read(prs, look) == [] and off_the_page(prs) == [] and _broken(table) == []
    colours = Colours(prs)
    for row in list(table.rows)[2:]:
        for c in list(row.cells)[1:-1]:
            run = c.text_frame.paragraphs[0].runs[0]
            assert contrast(colours.hex(run._r.find(qn("a:rPr"))), colours.hex(c._tc.tcPr.find(qn("a:solidFill")))) >= 4.5
    said = [float(r[-1]) for r in cells(table)[2:]]
    assert said == sorted(said, reverse=True)


@pytest.mark.parametrize("weights,shown", [((0.5, 0.3, 0.2), "50% 30% 20%"), (("50%", "30%", "20%"), "50% 30% 20%"), ((5, 3, 2), "50% 30% 20%"), ((1, 1, 1), "33.3% 33.3% 33.3%"), ((60, 40, 0), "60% 40% 0%")])
def test_weights_can_be_written_in_any_right_way(tmp_path, weights, shown):
    slide, faults, remarks = _scores(tmp_path, weights=weights)
    assert (faults, remarks) == ([], []) and " ".join(cells(tables(slide)[0])[1][1:-1]) == shown


@pytest.mark.parametrize("weights", [(45, 27, 18), (50, 40, 20)])
def test_weights_that_miss_a_hundred_are_told(tmp_path, weights):
    _, faults, remarks = _scores(tmp_path, weights=weights)
    assert faults == [] and len([r for r in remarks if f"add up to {sum(weights)}" in r]) == 1


@pytest.mark.parametrize("rows,more", [([("Saving", 9, 6, 3), ("Ease", 5, None, 9)], {"weights": (60, 40)}), ([("Saving", 9, 6, 3), ("Ease", 5, True, 9)], {"weights": (60, 40)}),
                                       ([("Saving", 9, 6, 3), ("Ease", 5, 8, 9)], {"weights": (60, -40)}), ([("Saving", 9, 6, 3), ("Ease", 5, 8, 9)], {"weights": (60, float("nan"))}),
                                       ([("Saving", 9, 6, 3), ("Ease", 5, 8, 9)], {"weights": {"Saving": 60, "Ease": 40}}), ([("Saving", 9, 6, 3), ("Ease", 5, 8, 9)], {"weights": 60})],
                         ids=["a gap", "a yes", "below zero", "nan", "by name", "one figure"])
def test_what_cannot_be_scored_is_one_error(tmp_path, rows, more):
    with pytest.raises(ValueError) as said:
        _scores(tmp_path, rows=rows, **more)
    assert "weight" in str(said.value) and "\n" not in str(said.value)


@pytest.mark.parametrize("rows,told", [([("Cost, EUR m", 42, 61, 38), ("Risk", 5, 8, 9)], True), ([("Change", -3, 2, 1), ("Risk", 5, 8, 9)], True), ([("Cost", 80, 60, 30), ("Risk", 50, 80, 90)], False), ([("Cost", 0, 10, 5), ("Risk", 5, 5, 5)], False)])
def test_marks_on_two_scales_are_remarked_on(tmp_path, rows, told):
    _, faults, remarks = _scores(tmp_path, rows=rows, weights=(60, 40))
    assert faults == [] and any("one scale" in r for r in remarks) == told


def test_a_pick_that_shares_the_first_place_is_right(tmp_path):
    slide, faults, remarks = _scores(tmp_path, rows=[("Saving", 6, 6, 3), ("Ease", 5, 5, 9)], weights=(80, 20), pick="Hull")
    assert (faults, remarks) == ([], []) and [r[0] for r in cells(tables(slide)[0])[2:]] == ["Hull", "Leeds", "York"]


@pytest.mark.parametrize("title,words", [("Leeds hat die beste Note der drei Standorte und ist frei", ("Gewicht", "Punkte")), ("Leeds est le meilleur des trois sites pour la vente", ("Poids", "Note")), ("Leeds scores highest of the three sites", ("Weight", "Score"))])
def test_the_words_of_the_kit_are_in_the_language_of_the_page(tmp_path, title, words):
    d = Deck()
    p = d.page(title, source="2026")
    p.compare(p.body, ["Leeds", "Hull"], [("A", "7,5", 4), ("B", 6, 5)], weights=[60, 40])
    save(d, tmp_path / "l.pptx")
    got = cells(tables(opened(tmp_path / "l.pptx").slides[0])[0])
    assert (got[1][0], got[0][-1]) == words and got[2][-1] == "6,9"
