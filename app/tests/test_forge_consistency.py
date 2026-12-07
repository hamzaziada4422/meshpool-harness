"""Deterministic contradiction checks (engines/forge/consistency.py): a title against the slide's own figures, a
figure in words against the deck's tables and charts, and one headline against another."""
import copy

from engines.forge import consistency as K

COMPS = {"archetype": "table_focus",
         "title": "Acme trades at 22.3x EBITDA, in line with Beta and below the peer median of 32.8x",
         "table": {"columns": ["Company", "EV / EBITDA", "EBITDA margin"],
                   "rows": [["Acme", "22.3x", "29.4%"], ["Beta", "22.0x", "38.2%"], ["Gamma", "28.9x", "30.2%"],
                            ["Delta", "36.7x", "36.2%"], ["Epsilon", "41.0x", "22.0%"], ["Peer median", "32.8x", "33.2%"]],
                   "highlight_rows": [0]},
         "takeaway": {"text": "Acme's 29.4% EBITDA margin sits below the 33.2% peer median"}}
BAR = {"archetype": "bar_takeaway", "title": "On EV / EBITDA Acme sits with Beta at the bottom of the range",
       "chart": {"kind": "bar", "categories": ["Epsilon", "Delta", "Gamma", "Acme", "Beta"],
                 "series": [{"name": "EV / EBITDA", "values": [41.0, 36.7, 28.9, 22.3, 22.0]}], "unit": "x",
                 "highlight_categories": ["Acme"]}}
SUMMARY = {"archetype": "executive_summary", "title": "Acme grows fast yet trades at the low end of its peers",
           "points": [{"lead": "Low end of the range",
                       "bullets": ["22.3x EBITDA, level with Beta (22.0x) and below Gamma (28.9x)"]}]}


def deck():
    return [{"archetype": "cover", "title": "Acme profile"}, copy.deepcopy(SUMMARY), copy.deepcopy(COMPS),
            copy.deepcopy(BAR)]


def test_a_consistent_deck_raises_nothing():
    assert K.check(deck()) == {}


def test_a_title_its_own_table_contradicts_is_caught():
    d = deck()
    d[2]["title"] = "Acme trades at 22.3x EBITDA, below Beta and above the peer median of 32.8x"
    found = K.check(d)[3]
    assert any('"below Beta"' in m and "22.3 against 22 for Beta" in m for m in found)
    assert any("peer median of 32.8x" in m and "against 32.8 for the median" in m for m in found)
    assert all(m.startswith("[consistency]") for m in found)


def test_a_title_its_own_chart_contradicts_is_caught_and_a_group_means_the_median():
    d = deck()
    d[3]["title"] = "On EV / EBITDA Acme trades above its peers"
    assert any("the others' median" in m for m in K.check(d)[4])
    d[3]["title"] = "On EV / EBITDA Acme trades below its peers"
    assert 4 not in K.check(d)


def test_a_figure_given_two_values_across_pages_is_caught():
    d = deck()
    d[1]["points"][0]["bullets"] = ["22.3x EBITDA, level with Beta (24.0x) and below Gamma (28.9x)"]
    found = K.check(d)[2]
    assert len(found) == 1 and "Beta 24.0x" in found[0] and "slide 3 shows Beta EV / EBITDA at 22x" in found[0]


def test_a_figure_that_belongs_to_the_comparison_is_not_misread():
    d = deck()   # "Acme's 29.4% margin sits below the 33.2% peer median": 33.2% is the median's, not Acme's
    assert 3 not in K.check(d)


def test_two_headlines_that_disagree_are_caught():
    d = deck()
    d[2]["title"] = "Acme trades below Beta on EBITDA"
    d[3]["title"] = "On EV / EBITDA Acme sits ahead of Beta"
    found = K.check(d)
    assert any('slide 3 says "below Beta on EBITDA"' in m and '"ahead of Beta"' in m for m in found[4])


def test_negatives_in_parentheses_and_units_read_right():
    assert K.num("(18.3%)") == (-18.3, "%", 1) and K.num("22.0x") == (22.0, "x", 1)
    assert K.num("$1,578m")[:2] == (1578.0, "$m") and K.num("−4") == (-4.0, "", 0) and K.num("n/a") is None


def test_the_fact_sheet_carries_every_page_and_the_switch_turns_checks_off(monkeypatch):
    sheet = K.fact_sheet(deck())
    assert sheet.splitlines()[2].startswith("3. [table_focus] Acme trades at 22.3x") and "Beta EV / EBITDA 22x" in sheet
    d = deck()
    d[3]["title"] = "On EV / EBITDA Acme trades above its peers"
    monkeypatch.setenv("MH_CONSISTENCY", "0")
    assert K.check(d) == {}


def test_reviewers_see_the_fact_sheet_and_the_machine_findings(tmp_path):
    from engines.forge import critics as C
    d = deck()
    d[3]["title"] = "On EV / EBITDA Acme trades above its peers"
    png = tmp_path / "p.png"
    from PIL import Image
    Image.new("RGB", (8, 8)).save(png)
    mats = C.deck_material([(1, png)], d, 6)
    text = mats[0][0]["text"]
    assert "DECK FACT SHEET" in text and "4. [bar_takeaway] On EV / EBITDA Acme trades above its peers" in text
    assert "MACHINE CHECKS" in text and "slide 4: [consistency]" in text


def test_a_guided_or_forward_figure_is_not_read_as_the_trailing_one():
    """"19.4x on FY27 FCF guidance" is a different basis from the table's LTM multiple: no contradiction."""
    d = deck()
    d[1]["points"][0]["bullets"] = ["Acme 25.1x EBITDA on FY27 guidance, level with Beta (22.0x)"]
    assert 2 not in K.check(d)
    d[1]["points"][0]["bullets"] = ["Acme 25.1x EBITDA, level with Beta (22.0x)"]
    assert any("Acme" in m for m in K.check(d).get(2, []))
