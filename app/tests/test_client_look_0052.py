"""0.0.52: a deck on the client's own template. A real deck on a dark template came back in navy, a colour nobody had asked
for, and marked as a draft with 43 failed checks. Most were false: the checks read a dark template's colours the wrong way
round, did not know its cover for a cover, and lost the sources of figures in tables."""
import json
import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.util import Inches, Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.forge.common import load_rules  # noqa: E402


# ---------------------------------------------------------------- the client's colours
@pytest.fixture()
def company(tmp_path, monkeypatch):
    from test_brand import make_deck, make_logo
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from engines.forge import brand as B
    B.save(B.learn([make_deck(tmp_path / "wide.pptx", make_logo(tmp_path / "logo.png"))]), activate=True)


def test_a_colour_only_the_agent_wrote_does_not_repaint_the_company_template(company):
    from test_brand import GREEN
    from engines.forge import engine as E, units as UN
    from engines.forge.template import PALETTES
    asked = "A committee deck on the clinics, navy theme"
    try:
        UN.set_user_words("Make a 7-slide committee deck from my notes, in our template")
        look, _ = E.brand_from(asked)
        assert look["theme"]["accent1"] == GREEN, "the agent's own colour replaced the company's"
        UN.set_user_words("Make a 7-slide committee deck from my notes, in navy please")
        look, _ = E.brand_from(asked)
        assert look["theme"]["accent1"] == PALETTES["navy"]["accent1"], "the user asked for navy"
        UN.set_user_words("")                                # a request without the user's words is all there is to go by
        look, _ = E.brand_from(asked)
        assert look["theme"]["accent1"] == PALETTES["navy"]["accent1"]
    finally:
        UN.set_user_words("")


# ---------------------------------------------------------------- the checks on a dark template
def _dark(tmp_path):
    prs = Presentation()
    cm = prs.slide_masters[0]._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}clrMap")
    for k, v in {"bg1": "dk1", "tx1": "lt1", "bg2": "dk2", "tx2": "lt2"}.items():
        cm.set(k, v)
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Revenue rose 19.6% to EUR 21.4M"
    return prs, s


def _panel(s, y, ink):
    b = s.shapes.add_shape(1, Inches(1), Inches(y), Inches(5), Inches(1))
    b.fill.solid()
    b.fill.fore_color.theme_color = TC.BACKGROUND_1
    b.text_frame.text = "Longer hours first"
    r = b.text_frame.paragraphs[0].runs[0]
    r.font.size = Pt(16)
    r.font.color.rgb = RGBColor.from_string(ink)


def _faint(path):
    from engines.forge import visual_check as VC
    return [f for f in VC.check(str(path), None) if f["check"] == "low_contrast"]


def test_contrast_on_a_dark_template_is_read_with_its_own_colours(tmp_path):
    prs, s = _dark(tmp_path)
    _panel(s, 2, "FFFFFF")                                   # white on the template's black background
    prs.save(tmp_path / "ok.pptx")
    assert not _faint(tmp_path / "ok.pptx")
    prs, s = _dark(tmp_path)
    _panel(s, 2, "111111")                                   # near black on it: this one nobody can read
    prs.save(tmp_path / "bad.pptx")
    assert _faint(tmp_path / "bad.pptx"), "a real fault is no longer found"


def test_the_templates_own_cover_and_closing_are_known(tmp_path):
    from engines.forge.measure_pptx import measure
    prs = Presentation()
    for name in ("ov_cover", "arch:grid node:1.1 density:balanced", "ov_closing", "anything"):
        prs.slides.add_slide(prs.slide_layouts[5])._element.cSld.set("name", name)
    prs.save(tmp_path / "d.pptx")
    assert [s["archetype"] for s in measure(str(tmp_path / "d.pptx"), load_rules())["slides"]] == ["cover", "grid", "end", None]


# ---------------------------------------------------------------- sources
TABLE = {"id": "1.1", "node": "1.1", "archetype": "grid", "layout": "main_side", "title": "New clinics pay back in 4.2 years",
         "title_prov": ["F5"], "source": {"text": "notes_b.md", "prov": ["F5"]},
         "parts": [{"type": "table", "heading": "Options", "prov": ["F5"], "table": {
             "columns": ["Option", "Cash out", "Profit a year"],
             "rows": [[{"lead": "New clinics", "prov": ["F5"]}, {"lead": "EUR 2.7M", "prov": ["F5"]}, {"lead": "EUR 0.65M", "prov": ["S1C1"]}],
                      [{"lead": "Mareno", "prov": ["F5"]}, {"lead": "EUR 7.2M", "prov": ["F5"]}, {"lead": "EUR 0.57M", "prov": ["F6"]}]]}},
                   {"type": "callout", "bullets": [{"text": "Buy three clinics first", "prov": ["F5"]}]}]}


def test_a_cited_figure_in_a_table_is_on_record_and_the_source_line_says_source(tmp_path):
    from engines.forge.render import render
    out = tmp_path / "d.pptx"
    render([TABLE], str(out), carry=False)
    prov = json.loads((tmp_path / "d.provenance.json").read_text())["slides"]["1"]
    got = {(e["text"], e["prov"]) for e in prov}
    assert {("0.65M", "S1C1"), ("0.57M", "F6")} <= got, sorted(got)
    assert not any(t == "9.9M" for t, _ in got)
    texts = [sh.text_frame.text for sh in Presentation(str(out)).slides[0].shapes if sh.has_text_frame]
    assert "Source: notes_b.md" in texts, "a file called notes was taken for a line that already says where it is from"


def test_the_same_fact_twice_is_one_source():
    from engines.forge import build as B
    fact = "Performance: rooms are occupied 78%, against a target of 85% for the group."
    s = {"title": "Rooms stand below target", "takeaway": {"text": "Rooms miss the 85% target"}}
    B.auto_prov([s], [{"id": "F4", "text": fact}, {"id": "F12", "text": fact}], load_rules())
    assert s["takeaway"].get("prov") == ["F4"]
    s = {"title": "Rooms stand below target", "takeaway": {"text": "Rooms miss the 85% target"}}
    B.auto_prov([s], [{"id": "F4", "text": fact}, {"id": "F9", "text": "The group target for margin is 85% of rooms."}], load_rules())
    assert not s["takeaway"].get("prov"), "two different facts hold it: which one is for the writer to say"


# ---------------------------------------------------------------- the summary page
def test_the_summary_page_stands_on_the_grid(tmp_path):
    from engines.forge.render import render
    from engines.forge.validate_pptx import validate
    pts = [{"lead": f"Point {w} holds the plan", "bullets": [{"text": f"The {w} wave opens after hiring is done and the rates are known"}],
            "prov": ["F1"]} for w in ("first", "second", "third", "fourth")]
    slides = [{"id": "0", "archetype": "executive_summary", "title": "The committee approves the plan in January", "points": pts}]
    slides += [{"id": str(i), "node": f"{i}.1", "archetype": "argument_only", "section": f"{i:02d} | Part {i}", "title": f"Part {i} shows the plan holds",
                "blocks": [{"text": "The plan holds", "bullets": [{"text": "Hiring is done before the clinics open"}]}]} for i in range(1, 5)]
    out = tmp_path / "d.pptx"
    render(slides, str(out), carry=False)
    res = validate(str(out), load_rules(), render=False)
    off = [f for f in res["failures"] if f["rule"] == "P7" and f.get("slide") == 1]
    assert not off, off


# ---------------------------------------------------------------- the file the reply names
def test_as_is_no_part_of_a_file_name(tmp_path):
    from meshpool_harness.core import deliver as D
    said = ("NOT READY TO SEND: this deck failed checks that must pass. It is saved as clinic_plan.pptx for you to look at, "
            "not as the finished deck.")
    evs = [{"type": "tool_end", "ok": True, "output": said}]
    assert D.paths_in_events(evs, tmp_path) == ["clinic_plan.pptx"], "in another folder, or not there yet: still its own name"
    (tmp_path / "clinic_plan.pptx").write_bytes(b"x")
    assert D.paths_in_events(evs, tmp_path) == ["clinic_plan.pptx"]
