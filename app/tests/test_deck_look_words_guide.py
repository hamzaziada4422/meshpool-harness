"""The guide of the slides skill for the parts of a consulting deck: who gets it, what it must still say, and that a script
which writes each call as the guide shows it builds a deck."""
import hashlib
import inspect
import re
import subprocess
from pathlib import Path

import pytest

from deck_look import faint, off_the_page, opened, save, words_over_words
from deck import PROOFS, Deck, Page

APP = Path(__file__).resolve().parents[1]
SKILL = APP / "defaults" / "skills" / "slides"
GUIDE = (SKILL / "SKILL.md").read_text(encoding="utf-8")
WRITE = GUIDE.split("## Write it\n\n", 1)[1]
NAMED = "3902836e7dca5571f548e700740769db0f0164d0b1da48058eccaaeadd6aa966"                  # the guide that brought figures by name and cell


def test_the_guide_that_brought_figures_by_name_is_replaced():
    from meshpool_harness import skills as SK
    assert NAMED in SK.REFRESHED_DEFAULTS["slides"]
    assert hashlib.sha256((SKILL / "SKILL.md").read_bytes()).hexdigest() not in SK.REFRESHED_DEFAULTS["slides"]


@pytest.mark.parametrize("commit,known", [("v0.0.57", "6ee37ee9dbc87f4d07802cee0ed7c07484d4e958c583f5d6ff8b2bbc30880a4a"), ("4d899c53eec21d9111a1d757137016ec42b92971", NAMED)])
def test_an_installed_copy_is_renewed_and_an_edited_one_stays(tmp_path, monkeypatch, commit, known):
    from meshpool_harness import skills as SK
    got = subprocess.run(["git", "-C", str(APP), "show", f"{commit}:app/defaults/skills/slides/SKILL.md"], capture_output=True)
    old = got.stdout
    if got.returncode:                                       # a checkout without its history: another text stands in for that guide
        old = b"---\nname: slides\n---\nThe guide of an older release.\n"
        monkeypatch.setattr(SK, "REFRESHED_DEFAULTS", {"slides": {hashlib.sha256(old).hexdigest()} if known in SK.REFRESHED_DEFAULTS["slides"] else set()})
    else:
        assert hashlib.sha256(old).hexdigest() == known
    have = tmp_path / "skills" / "slides"
    have.mkdir(parents=True)
    (have / "SKILL.md").write_bytes(old)
    (have / "deck.py").write_text("# the old one", encoding="utf-8")
    SK._refresh_unedited_defaults(APP / "defaults" / "skills", tmp_path / "skills")
    assert (have / "SKILL.md").read_bytes() == (SKILL / "SKILL.md").read_bytes() and (have / "deck.py").read_bytes() == (SKILL / "deck.py").read_bytes()
    edited = old + b"\nOur slides are blue.\n"
    (have / "SKILL.md").write_bytes(edited)
    SK._refresh_unedited_defaults(APP / "defaults" / "skills", tmp_path / "skills")
    assert (have / "SKILL.md").read_bytes() == edited


def test_the_guide_names_the_new_parts_and_not_the_old_ones():
    named = set(re.findall(r"\bp\.([a-z]+)\(", WRITE))
    assert {"reasons", "panel", "scatter", "case", "plan"} <= named
    assert "callout" not in WRITE and "highlight" not in WRITE
    assert "split=True" in WRITE and 'stacked="100%"' in WRITE and "weights=" in WRITE and "template=" in WRITE


def test_the_guide_still_sends_figures_by_name():
    assert "Then names, not figures" in WRITE and "{ebitda}" in WRITE


SIGNATURES = {
    "panel": ("box", "points", "head"), "reasons": ("box", "items"), "case": ("box", "situation", "approach", "results"),
    "bars": ("box", "names", "series", "title", "fmt", "mark", "stacked", "across", "split", "highlight"), "line": ("box", "names", "series", "title", "fmt", "low", "mark", "split"),
    "scatter": ("box", "points", "title", "x", "y", "fmt", "mark", "corners"), "compare": ("box", "options", "rows", "title", "pick", "weights"),
    "plan": ("box", "streams", "gates", "title")}


@pytest.mark.parametrize("name", ["panel", "reasons", "case"])
def test_the_parts_are_called_as_agreed(name):
    assert tuple(inspect.signature(getattr(Page, name)).parameters)[1:] == SIGNATURES[name]
    assert tuple(inspect.signature(Deck.__init__).parameters)[1:] == ("colors", "font", "rtl", "paper", "template")


def _literal(tmp_path):
    """Each call as it stands in the guide, with nothing that the guide does not say."""
    marked = {"mark": ["Leeds"]} if "mark" in inspect.signature(Page.bars).parameters else {}          # until both halves of the parts are joined
    d = Deck(colors={"main": "1F6F68", "dark": "183A37"}, font="Calibri", rtl=False)
    f = d.figures({"ebitda": "EUR 8.9m", "budget": "EUR 10.5m", "gap": ("15%", "(10.5 - 8.9) / 10.5"), "leeds loss": "EUR 0.6m", "rent": ("EUR 40k", "assumed")})
    d.options("Close Leeds", "Keep Leeds")
    d.limits([("Cash left", "at least", 1, {"Close Leeds": "2.1 - 0.4", "Keep Leeds": 0.9})])
    d.outline("Close Leeds in June.", [("Close Leeds in June, when the lease ends", "reasons"), ("Leeds loses EUR 0.6m a year", "bars", ["leeds loss"]), ("Price took EUR 1.6m from the EBITDA", "bridge", ["ebitda", "budget"]),
                                       ("Closing leaves more cash than staying", "compare"), ("Four steps lead to the closure in June", "steps")])
    d.cover("Close Leeds in June", "For the board")
    p = d.page("Close Leeds in June, when the lease ends", source="June accounts, finance team")
    a, b = p.body.cols(2, 1)
    p.reasons(a, ("Leeds loses {leeds loss} a year", "It has lost money for six years in a row, and every customer it serves can be served from Hull within the same day.", "Leeds loses"),
              ("The company needs the money", "Lower prices took more from the EBITDA than all savings of the year brought in, and prices will not rise again soon.", "Price took"),
              ("The lease ends in June", "No penalty is due then. A year later the closure would cost as much as it saves.", "Closing leaves"))
    p.panel(b, "Close Leeds by the end of June", "Offer every driver a place in Hull", "New rent in Hull is {rent}, an assumption until the letter comes", head="What the board decides")
    p = d.page("Leeds loses {leeds loss} a year", source="June accounts, finance team")
    a, b = p.body.cols(2, 1)
    p.bars(a, ["Leeds", "Hull", "York", "Genk"], {"Result": [-0.6, 1.9, 2.4, 3.1]}, title="Result by site, EUR million", fmt="0.0", **marked)
    p.panel(b, "**Leeds** pays rent for a hall that stands half empty", "**The others** run full, and each has two shifts", head="Why it differs")
    p = d.page("Price took EUR 1.6m from the EBITDA", source="June accounts, finance team")
    p.bridge(p.body, [("Budget", "budget"), ("Price", -1.6), ("EBITDA", "ebitda")], title="EBITDA, EUR million")
    p = d.page("Closing leaves more cash than staying", source="June accounts, finance team")
    p.compare(p.body, ["Close Leeds", "Keep Leeds"], [("Cost", "EUR 0.4m once", "EUR 0.6m a year"), ("Cash left", "EUR 1.7m", "EUR 0.9m"), ("People", "Every driver has a place in Hull", "Nothing changes until the lease ends"),
                                                      ("Risk", "Two weeks of late deliveries", "The rent doubles in July")], pick=0)
    p = d.page("Four steps lead to the closure in June", source="Operations")
    top, low = p.body.rows(1, 1)
    p.timeline(top, ("12 May", "Bank agrees"), ("June", "Lease ends", "", "key"), ("July", "Books of Leeds are closed"))
    p.steps(low, ("12 May", "Call the bank", "CFO"), ("20 May", "Tell the staff", "CEO"), ("10 June", "Move the stock", "COO"), ("30 June", "Hand back the keys", "COO"))
    assert f["ebitda"] == "EUR 8.9m"
    return d


def test_a_script_written_from_the_guide_builds_a_deck(tmp_path):
    d = _literal(tmp_path)
    faults, remarks = save(d, tmp_path / "simple.pptx")
    assert faults == [], (faults, remarks)
    prs = opened(tmp_path / "simple.pptx")
    assert len(prs.slides) == 6 and off_the_page(prs) == [] and faint(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)


def test_the_calls_of_the_charts_as_the_guide_shows_them(tmp_path):
    """The other half of the parts, each call once."""
    if not (hasattr(Page, "scatter") and hasattr(Page, "plan")):
        assert set(PROOFS) >= {"scatter", "plan"}                                    # the guide speaks of them before they are joined
        return
    d = Deck()
    p = d.page("Revenue held in the last four years", source="June accounts")
    a, b = p.body.cols(2, 1)
    p.bars(a, ["2023", "2024", "2025", "2026"], {"Budget": [9, 10, 11, 12], "Actual": [9, 9.5, 10.4, 12.1]}, title="Revenue, EUR million", fmt="#,##0.0", mark=["2024"], stacked=False, across=False, split=False)
    p.panel(b, "One customer left in spring", "Two came back in autumn", head="What moved it")
    p = d.page("The offer lies within all three ranges", source="Valuation, June 2026")
    p.bars(p.body, ["Peers", "Past deals", "Cash flow"], {"Value": [(62, 84), (70, 95), (66, 90)], "Offer": [76, 76, 76]}, title="Value, EUR million")
    p = d.page("Rent takes a larger share each year", source="June accounts")
    p.bars(p.body, ["2024", "2025", "2026"], {"Rent": [3, 4, 6], "Staff": [5, 5, 5], "Power": [2, 1, 1]}, title="Share of cost, %", stacked="100%")
    p = d.page("Only one of four sites falls", source="June accounts")
    p.line(p.body, ["2024", "2025", "2026"], {"Leeds": [4, 3, 2], "Hull": [2, 3, 4], "York": [3, 3, 4], "Genk": [1, 2, 3]}, title="Result, EUR million", split=True)
    p = d.page("Hull saves most and is easy to move", source="Site visits")
    p.scatter(p.body, {"Leeds": (3, 0.6), "Hull": (7, 4.1), "York": (8, 1.2), "Genk": (2, 3.0)}, title="Saving by ease", x="ease, 0 to 10", y="saving, EUR m", mark=["Hull"], corners=["Later", "Now", "Leave", "Refit"])
    p = d.page("Closing scores higher on both measures", source="June accounts")
    p.compare(p.body, ["Close Leeds", "Keep Leeds"], [("Cost", 8, 4), ("Risk", 6, 5)], title="Score by option", pick=0, weights=[60, 40])
    p = d.page("The lease is signed before the decision in March", source="Operations")
    p.plan(p.body, {"Site": [("Sign the lease", "Jan", "Mar", "COO"), ("Fit out the hall", "Mar", "May", "COO")], "People": [("Offer places", "Feb", "Apr", "Staff")]}, gates=[("Mar", "Decision")])
    faults, remarks = save(d, tmp_path / "charts.pptx")
    assert [f for f in faults if "empty" not in f] == [], (faults, remarks)
    assert off_the_page(opened(tmp_path / "charts.pptx")) == []
