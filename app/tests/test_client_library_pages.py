"""The pages of the client's own slide library come first: re-counted to the slide, in the client's colours, with their cards kept
(client_pages.py). Before, a deck made with a client's library held none of its pages."""
import sys
from pathlib import Path

import pytest
from pptx import Presentation

KIT = Path(__file__).resolve().parents[2] / "testkit"
sys.path[:0] = [str(KIT), str(KIT / "masters")]
import make_client_templates as MT  # noqa: E402
import template_audit as TA  # noqa: E402

STEPS = [("Fill the posts", "All 22 driver posts filled by 20 September"), ("Reset the routes", "New route plan live since 1 October"),
         ("Win back service", "On-time delivery back to 96% by February"), ("Restore margin", "South region at 13% by June 2027")]
T = [{"title": a, "text": b} for a, b in STEPS]


def slides():
    return [
        {"archetype": "cover", "title": "Lyon recovery"},
        {"archetype": "grid", "layout": "full", "title": "Lyon recovers in four steps", "parts": [{"type": "process", "steps": T}]},
        {"archetype": "grid", "layout": "thirds", "title": "Three pillars carry the plan", "parts": [{"type": "text", "title": x["title"], "bullets": [x["text"]]} for x in T[:3]]},
        {"archetype": "funnel", "title": "The funnel narrows at the offer", "stages": [{"label": a, "text": b} for a, b in (
            ("Leads", "1,200 firms asked"), ("Offers", "640 firms got an offer"), ("Customers", "210 firms signed"))]},
        {"archetype": "grid", "layout": "full", "title": "Key figures of the quarter", "parts": [{"type": "stats", "items": [
            {"value": "$214M", "label": "Revenue"}, {"value": "14.7%", "label": "EBITDA margin"}, {"value": "96.1%", "label": "On-time delivery"}]}]}]


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    d = tmp_path_factory.mktemp("lib")
    mp = pytest.MonkeyPatch()
    mp.setenv("HOME", str(d))
    mp.setenv("MESHPOOL_HOME", str(d / "mh"))
    mp.delenv("MH_LIBRARY", raising=False)
    from engines.forge import brand as B
    from engines.forge import render as R
    from meshpool_harness import slide_library as SL
    lib, tpl = MT.make("northwind_library", d), MT.make("northwind", d)
    SL.start(str(lib))
    SL.wait()
    out = d / "deck.pptx"
    res = R.render(slides(), str(out), fix_labels=False, **B.render_kwargs(B.learn([str(tpl)], folder=str(d / "look"))))
    yield out, lib, tpl, res
    mp.undo()


def _shapes(deck, n):
    return [sh for sh in Presentation(str(deck)).slides[n - 1].shapes if sh.name.startswith("ov_Lib")]


def test_every_slide_with_a_page_of_its_kind_is_drawn_from_the_clients_page(deck):
    used, faults = TA.library_pages(deck[0], deck[1])
    assert not faults and all(page in used.get(n, []) for n, page in {2: 1, 3: 7, 4: 9, 5: 8}.items())   # their process, pillars, funnel, figures


def test_a_page_with_five_steps_serves_four_and_keeps_its_cards(deck):
    sh = _shapes(deck[0], 2)
    heads = [s for s in sh if s.auto_shape_type is not None and "PENTAGON" in str(s.auto_shape_type) or "CHEVRON" in str(s.auto_shape_type)]
    cards = [s for s in sh if s not in heads]
    assert [s.text_frame.text for s in sorted(heads, key=lambda s: s.left)] == [a for a, _ in STEPS]
    assert len(cards) == 4 and all(s.fill.type == 1 for s in cards)          # the pale cards stay filled
    assert max(s.left + s.width for s in sh) / 914400 == pytest.approx(12.73, abs=0.06)   # and the row fills the page


def test_the_clients_colours_and_figures_keep_their_size(deck):
    colours = {s.fill.fore_color.theme_color for s in _shapes(deck[0], 4) if s.fill.type == 1}
    assert len(colours) >= 2                                                 # the funnel's bands keep two colours
    assert max(r.font.size.pt for s in _shapes(deck[0], 5) for p in s.text_frame.paragraphs for r in p.runs) == 36


def test_library_pages_stay_inside_the_template(deck):
    assert [x for x in TA.audit(deck[0], deck[2]) if x["rule"] != "ends"] == []


def test_white_space_on_the_clients_page_does_not_drop_it(monkeypatch):
    """The first check of a finished deck redrew the client's page natively for its empty space (P20)."""
    from engines.forge import library_pick as LP
    res = {"failures": [{"slide": n, "rule": r, "message": "Slide: 37% of the body is one empty block"} for n, r in ((2, "P20"), (3, "P20"), (4, "P20"), (4, "P9"))]}
    monkeypatch.setattr(LP, "CHOSEN", {2: "ing_a_s001", 3: "th_b_s001", 4: "ing_a_s002"})
    monkeypatch.setattr(LP, "OWN", {2, 4}, raising=False)
    assert LP.regressed(res) == [3, 4]                                      # a built-in page, and an overlap on theirs


def test_the_names_in_a_recounted_row_are_one_size(deck):
    """Two of the four chevrons shrank to 12 pt beside two of 14 pt."""
    by = {}
    for s in _shapes(deck[0], 2):
        by.setdefault((round(s.width / 914400, 1), round(s.height / 914400, 1)), set()).update(
            r.font.size.pt for p in s.text_frame.paragraphs for r in p.runs if r.font.size)
    assert by and all(len(sizes) <= 1 for sizes in by.values()), by


def test_a_milestone_keeps_its_words_on_a_library_page():
    """A milestone with a name and a sentence lost the sentence on a library page."""
    from engines.forge import library_pick as LP
    kind, units, _ = LP.units_of({"archetype": "grid", "layout": "full", "title": "Three dated steps", "parts": [{"type": "timeline", "milestones": [
        {"date": "Jan 2027", "label": "Halden offer", "text": "The three-year offer goes out"}, {"date": "Feb 2027", "label": "Fuel hedge"},
        {"date": "Mar 2027", "text": "Halden signs"}]}]})
    assert kind == "timeline" and [u["body"] for u in units] == ["Halden offer: The three-year offer goes out", "Fuel hedge", "Halden signs"]


def test_a_name_that_may_take_two_lines_is_not_set_small(deck):
    """On a narrower template "Reset the routes" was set at 10 pt in a chevron with room for two lines, beside 14 pt."""
    from pptx.util import Inches, Pt

    from engines.forge import component as C

    class Ctx:
        def miss(self, *a):
            raise AssertionError(a)
    for own in (True, None):                                   # another layout keeps its one-line names
        prs = Presentation()
        sh = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_shape(52, 0, 0, Inches(2.68), Inches(0.9))
        r = sh.text_frame.paragraphs[0].add_run()
        r.text, r.font.size, r.font.bold = "Reset the routes", Pt(14), True
        C._fit_shape(sh._element, 5, {"own": own}, Ctx(), 7)
        assert (sh.text_frame.paragraphs[0].runs[0].font.size.pt >= 14) == bool(own), own
