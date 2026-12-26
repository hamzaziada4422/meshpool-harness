"""The words and figures of a deck, page by page, for a reviewer (engines/forge/consistency.py). What a title says against its own figures or
another title is the joint reader's: tests/test_chart_part.py."""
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


def test_negatives_in_parentheses_and_units_read_right():
    assert K.num("(18.3%)") == (-18.3, "%", 1) and K.num("22.0x") == (22.0, "x", 1)
    assert K.num("$1,578m")[:2] == (1578.0, "$m") and K.num("−4") == (-4.0, "", 0) and K.num("n/a") is None


def test_the_fact_sheet_carries_every_page():
    sheet = K.fact_sheet(deck())
    assert sheet.splitlines()[2].startswith("3. [table_focus] Acme trades at 22.3x") and "Beta EV / EBITDA 22x" in sheet

def test_reviewers_see_the_fact_sheet(tmp_path):
    from engines.forge import critics as C
    d = deck()
    d[3]["title"] = "On EV / EBITDA Acme trades above its peers"
    png = tmp_path / "p.png"
    from PIL import Image
    Image.new("RGB", (8, 8)).save(png)
    mats = C.deck_material([(1, png)], d, 6)
    text = mats[0][0]["text"]
    assert "DECK FACT SHEET" in text and "4. [bar_takeaway] On EV / EBITDA Acme trades above its peers" in text
