"""Icons that carry meaning: the business-concept lexicon, the writer's concept per point, and no UI glyphs for ideas."""
import json
from pathlib import Path

from engines.forge import compose as C
from engines.forge import render as R

LEX = Path(R.__file__).resolve().parent / "data" / "icon_concepts.json"


def test_every_concept_points_at_a_bundled_icon():
    names = set(R._icon_names())
    lex = json.loads(LEX.read_text("utf-8"))
    assert len(lex) >= 300
    assert not {k: v for k, v in lex.items() if v not in names}


def test_concepts_resolve_to_their_picture_and_never_to_a_ui_glyph():
    want = {"stethoscope": "stethoscope", "doctors": "stethoscope", "notes": "notebook-pen", "board": "presentation",
            "training": "graduation-cap", "churn": "user-minus", "hiring": "user-plus", "supply chain": "package",
            "warehouse": "warehouse", "compliance": "shield-check"}
    for k, v in want.items():
        assert R.icon_concept(k) == v, k
    for k in ("heading", "terminal", "log in", "zoom in"):
        got = R.icon_concept(k)
        assert got is None or not R._UI_ICON.match(got), (k, got)
    assert R.icon_concept("") is None and R.icon_concept("qwxz") is None


def test_a_point_gets_its_icon_from_its_first_words_or_none():
    assert C.meaning_icon("Doctors spend two hours a day on notes") == "stethoscope"
    assert C.meaning_icon("Hire a head of sales") == "user-plus"
    assert C.meaning_icon("Churn rose in mid-market") == "user-minus"
    assert R.text_icon("It is what it is") is None


def test_the_writers_concept_wins_and_each_point_keeps_its_own_icon():
    items = [{"lead": "Revenue missed plan", "icon": "board"}, {"lead": "Cash lasts 18 months", "icon": "coins"},
             {"lead": "Doctors want speed", "icon": "stethoscope"}]
    assert C.item_icons(items) == ["presentation", "coins", "stethoscope"]
    dup = C.item_icons([{"lead": "Cash is tight", "icon": "coins"}, {"lead": "Margin holds", "icon": "coins"}])
    assert dup[0] == "coins" and dup[1] != "coins"


def test_closing_steps_carry_an_icon_under_each_bar(tmp_path):
    s = {"archetype": "closing", "title": "Launch the pilot in two cities and hire a head of sales",
         "_form": "columns",
         "steps": [{"action": "Hire a head of sales", "detail": "Owns the pilot", "icon": "hiring", "timing": "Jan 2027"},
                   {"action": "Launch in two cities", "detail": "Berlin and Munich", "icon": "city", "timing": "Mar 2027"},
                   {"action": "Review the numbers", "detail": "Go or stop", "icon": "decision", "timing": "Jun 2027"}]}
    out = tmp_path / "c.pptx"
    R.render([s], str(out), fix_labels=False)
    from pptx import Presentation
    names = [sh.name for sh in Presentation(str(out)).slides[0].shapes]
    assert sum(1 for n in names if n.startswith("ov_Icon")) == 3, names


def test_second_set_fills_what_lucide_lacks(tmp_path):
    from pptx import Presentation

    from engines.forge import render as R
    assert R.icon_concept("vaccine") == "tabler:vaccine"           # not in Lucide, drawn like it
    assert R.icon_concept("stethoscope") == "stethoscope"          # Lucide first when it has one
    assert R.text_icon("Drones cut delivery time to remote clinics") == "tabler:drone"
    assert R.text_icon("Doctors spend two hours a day on notes") == "stethoscope"   # the lexicon still leads
    assert R.icon_ref("tabler:vaccine") == ("tabler", "vaccine")
    assert R._extra_icon("point") is None and R._extra_icon("list") is None    # names that picture nothing
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    R.draw_icon(sl, "tabler:vaccine", 1, 1, 0.5, R.TC.ACCENT_1, "vaccine uptake")
    descr = [sh._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr").get("descr")
             for sh in sl.shapes]
    assert descr == ["icon:tabler:vaccine:vaccine uptake"], descr
