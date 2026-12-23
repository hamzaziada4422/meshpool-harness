"""A library layout is used where it is the better page, and is finished like the deck's own pages (swarm item LIBRARY).

What the pictures showed: a template's sample mark on one of five equals, a wheel with one of its six segments, a second
circle too many in a Venn diagram, a summary drawn without its decision, and a seven-step slide with six steps."""
import json
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import libcheck  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from engines.forge.render import render  # noqa: E402

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
SRC = "Source: company records, 2026"


@pytest.fixture(autouse=True)
def _default_library(monkeypatch):
    for k in ("MESHPOOL_KB", "MESHPOOL_BUILTIN_KB", "MH_LIBRARY_PICK", "MH_LIBRARY_CHECK"):
        monkeypatch.delenv(k, raising=False)


def _grid(title, parts, layout="full"):
    return {"archetype": "grid", "layout": layout, "title": title, "parts": parts, "source": SRC}


def _text(head, *points):
    return {"type": "text", "heading": head, "bullets": list(points)}


SWOT = _grid("SWOT of a regional airline", [
    _text("Strengths", "Owns slots at two busy airports", "Costs per seat are 12% below rivals"),
    _text("Weaknesses", "Old fleet burns more fuel", "One route earns 40% of revenue"),
    _text("Opportunities", "A rival leaves three routes in May", "Freight demand is up 8%"),
    _text("Threats", "Fuel may rise by a quarter", "New rail line opens in 2028")], "quarters")
STEPS = ["Cut off", "Bank", "Stock", "Accruals", "Payroll", "Review", "Sign off", "Report"]


def _drawn(tmp_path, slide, **kw):
    out = tmp_path / "t.pptx"
    render([json.loads(json.dumps(slide))], str(out), carry=False, density=kw.get("density", "balanced"))
    return Presentation(str(out)).slides[0]


def _words(sl):
    return [sh for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()]


def test_a_swot_is_drawn_in_quadrants_from_a_layout(tmp_path):
    """Four columns do not say which cell is which: the layout's 2x2 does, so it is used."""
    sl = _drawn(tmp_path, SWOT)
    assert LP.CHOSEN, LP.LAST
    at = {p["heading"]: next(sh for sh in _words(sl) if sh.text_frame.text.startswith(p["heading"])) for p in SWOT["parts"]}
    assert not [sh.name for sh in sl.shapes if sh.name.startswith("ov_Icon")], "a guessed icon says nothing about Weaknesses"
    s, w, o, t = (at[k] for k in ("Strengths", "Weaknesses", "Opportunities", "Threats"))
    assert s.top == w.top and o.top == t.top and s.left == o.left and w.left == t.left and s.top < o.top and s.left < w.left


def test_a_swot_is_known_by_its_parts_when_the_title_states_the_finding(tmp_path):
    s = {**SWOT, "title": "The airline is strong on slots and weak on fuel"}
    assert LP.units_of(s)[0] == "matrix"
    assert LP.units_of({**s, "parts": [{**p, "heading": h} for p, h in zip(SWOT["parts"], ("Fleet", "Fuel", "People", "Slots"))]})[0] == "text"


def test_an_arabic_swot_is_mirrored_in_quadrants(tmp_path):
    """The first quadrant stands at the right, as the page reads; it was four columns on the lower half of the page."""
    names = ["نقاط القوة", "نقاط الضعف", "الفرص", "المخاطر"]
    points = ["تملك مواقع في مطارين", "أسطول قديم", "منافس يغادر", "قد يرتفع سعر الوقود"]
    sl = _drawn(tmp_path, _grid("شركة الطيران قوية في المواقع", [_text(n, p) for n, p in zip(names, points)], "quarters"))
    assert LP.CHOSEN, LP.LAST
    s, w, o, t = (next(sh for sh in _words(sl) if n in sh.text_frame.text) for n in names)
    assert s.top == w.top < o.top == t.top and s.left == o.left > w.left == t.left


def test_two_swots_in_a_deck_are_drawn_alike(tmp_path):
    """A layout is used once per deck, so the second SWOT fell back to four columns: ours and theirs could not be compared."""
    theirs = json.loads(json.dumps({**SWOT, "title": "SWOT of the low-cost rival"}))
    render([json.loads(json.dumps(SWOT)), theirs], str(tmp_path / "t.pptx"), carry=False)
    assert len(LP.CHOSEN) == 2 and len(set(LP.CHOSEN.values())) == 1, LP.CHOSEN


def test_the_parts_of_a_layout_look_alike(tmp_path):
    """One size, colour and weight for the names, one for the points, a bullet at each point: the template marks one part."""
    sl = _drawn(tmp_path, SWOT)
    look = {"head": set(), "body": set()}
    heads = {p["heading"] for p in SWOT["parts"]}
    for sh in _words(sl):
        ps = [p for p in sh.text_frame.paragraphs if p.text.strip()]
        if ps[0].text not in heads:
            continue
        for p in ps:
            r = p.runs[0]
            fill = r._r.find(f"{A}rPr/{A}solidFill")[0]
            role = "head" if p.text in heads else "body"
            look[role].add((r.font.size.pt, bool(r.font.bold), fill.get("val"), p._p.find(f"{A}pPr/{A}buChar") is not None))
    assert len(look["head"]) == 1 and len(look["body"]) == 1, look
    (hs, hb, _c, hbu), (bs, bb, _c2, bbu) = *look["head"], *look["body"]
    assert hb and not hbu and not bb and bbu and hs >= bs >= 14, look


def test_a_quadrants_claim_is_not_one_of_its_points(tmp_path):
    """"High fit, full price" over the companies it holds became a bullet in the same list as the companies."""
    s = _grid("The fit and value matrix puts two targets in the priority quadrant", [
        {"type": "text", "heading": h, "lead": ld, "bullets": bl} for h, ld, bl in (
            ("Priority", "High fit, fair value", ["Halcyon Labs", "Oakmere Data"]), ("Wait", "High fit, full price", ["Pinecrest at 12.3x"]),
            ("Opportunistic", "Low fit, fair value", ["Rowan Metrics at 10.0x"]), ("Pass", "Low fit, full price", ["Verdin", "Sable IoT"]))], "quarters")
    sl = _drawn(tmp_path, s)
    assert LP.CHOSEN, LP.LAST
    ps = {p.text: p for sh in _words(sl) for p in sh.text_frame.paragraphs}
    for text, bullet in (("High fit, fair value", False), ("Halcyon Labs", True)):
        assert (ps[text]._p.find(f"{A}pPr/{A}buChar") is not None) is bullet and bool(ps[text].runs[0].font.bold) is not bullet, text
    assert "**" not in "".join(ps)


def test_a_built_in_layout_is_used_only_for_what_it_draws_better():
    """Three texts in rows of small type passed every check and were the plainer page of the two; so was every other list,
    process and timeline looked at. A client's own page is their house style: that one is measured."""
    for form in ("text", "summary", "process", "timeline", "agenda", "cycle", "funnel"):
        assert libcheck.settled({"form": form}, own=False), form
        assert not libcheck.settled({"form": form}, own=True), form
    assert not libcheck.settled({"form": "matrix"}, own=False)
    assert not libcheck.settled({"form": "figures", "shares": [0.4]}, own=False)


def test_a_built_in_layout_is_not_used_for_a_part_the_engine_draws_better(tmp_path):
    """Six steps under a heading went through the part route: a slanted list in small type for six full rows."""
    part = {"type": "process", "heading": "Patient journey", "steps": [{"title": t, "text": "Done in a week"} for t in STEPS[:6]]}
    assert LP.pick_part(part, (0.6, 2.0, 12.1, 4.6), {}) is None
    sl = _drawn(tmp_path, {**_grid("A six-step journey", [part]), "look": "minimal"})
    assert not LP.CHOSEN and not [sh.name for sh in sl.shapes if sh.name.startswith("ov_Lib")]


def test_no_layout_is_drawn_for_a_page_the_engine_draws_better(monkeypatch):
    """Twelve layouts were drawn and measured per slide, for pages none of them could beat: decks took five times as long."""
    seen = []
    monkeypatch.setattr(libcheck, "trial", lambda s, *a: seen.append(s.get("archetype")))
    libcheck._JUDGED.clear()
    LP.prefer([_grid("A bean takes five steps to the cup", [{"type": "process", "steps": [
        {"title": t, "text": "Done by hand in a day"} for t in STEPS[:5]]}])])
    assert LP.LAST and seen == [], (LP.LAST, seen)


def test_a_chosen_layout_is_not_swapped_back_for_the_native_page(tmp_path):
    """Sparse quadrants broke a spacing rule, so the second look at the page drew the four columns it was chosen over."""
    few = _grid("A 2x2 of effort and value picks the first projects", [
        _text("Quick wins", "Online booking", "Card payment at the desk"), _text("Big bets", "New patient record system"),
        _text("Fill-ins", "New signs in the hall"), _text("Leave it", "Own laboratory")], "quarters")
    sl = _drawn(tmp_path, few)
    assert LP.CHOSEN, LP.LAST
    tops = [next(sh.top for sh in _words(sl) if sh.text_frame.text.startswith(p["heading"])) for p in few["parts"]]
    assert tops[0] == tops[1] < tops[2] == tops[3]


def test_what_two_sets_share_is_not_a_third_circle():
    v = {"archetype": "venn", "title": "Sales and service share the customer", "source": SRC,
         "sets": [{"title": "Sales", "text": "Finds new customers"}, {"title": "Service", "text": "Keeps them"}],
         "overlap": {"title": "One record", "text": "Both see every call"}}
    kind, units, side = LP.units_of(v)
    assert kind == "venn" and [u["head"] for u in units] == ["Sales", "Service"]
    assert side["takeaway"]["text"] == "One record: Both see every call"


def test_words_a_layout_carries_but_does_not_draw_count_as_lost():
    whole = {"title": "Invest $64M", "points": [{"lead": "The platform comes first"}], "decision": "Approve the $21M portfolio"}
    lib = {"archetype": "library", "item": "x", "title": "Invest $64M", "slots": {"1": {"text": "The platform comes first"}},
           "decision": "Approve the $21M portfolio"}
    assert LP.drops(whole, lib) == ["Approve the $21M portfolio"]


@pytest.mark.parametrize("density", ["balanced", "present"])
@pytest.mark.parametrize("n", [7, 8])
def test_a_deck_shows_every_step_its_title_counts(tmp_path, monkeypatch, n, density):
    """The seventh step went to the notes while the title said seven (density.condense, before the page was drawn)."""
    monkeypatch.setenv("MH_LIBRARY_PICK", "0")
    sl = _drawn(tmp_path, _grid(f"{n} steps close the books", [{"type": "process", "steps": [
        {"title": t, "text": "Done by noon"} for t in STEPS[:n]]}]), density=density)
    shown = " ".join(sh.text_frame.text for sh in _words(sl))
    assert [t for t in STEPS[:n] if t not in shown] == []
