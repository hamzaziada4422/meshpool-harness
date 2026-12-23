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


# ---------------------------------------------------------------- titles and cover on four made-up client templates
LONG = "Revenue rose 19.6% to EUR 21.4M, but 9-day waits and 18% late cancellations show scheduling, not demand, is the constraint"


@pytest.fixture(scope="module")
def looks(tmp_path_factory):
    import test_client_templates as T                        # it puts the kit that makes the templates on the path
    from engines.forge import brand as B
    from engines.forge.render import render
    from engines.forge.validate_pptx import validate
    d, out = tmp_path_factory.mktemp("looks"), {}
    slides = [{"id": "0", "archetype": "cover", "title": "Decision | Approve EUR 3.4M on 22 January for three clinics", "date": "22 January 2026",
               "topic": "Decision", "subtitle": "EUR 2.7M for three clinics now; EUR 0.7M for longer hours only once finance verifies the margin; reject Mareno"},
              {"id": "1", "node": "1.1", "archetype": "challenge_matrix", "topic": "Base", "title": f"Base | {LONG}", "columns": ["Risk", "Exposure", "Gate"],
               "rows": [{"label": f"**{w}** in the first wave", "icon": "clock", "cells": [{"lead": f"{w} is late", "bullets": [{"text": "It delays the opening of the first wave"}]},
                         {"lead": "The wave waits", "bullets": [{"text": "No clinic opens before it is done"}]}]} for w in ("Hiring", "Rent", "Rates")],
               "source": {"text": "Clinic data, 2025"}}]

    def get(name):
        if name not in out:
            prof = B.learn([str(T.MT.make(name, d))], folder=str(d / f"{name}-look"))
            kw = B.render_kwargs(prof)
            deck = d / f"{name}.pptx"
            render([dict(s) for s in slides], str(deck), fix_labels=False, **kw)
            out[name] = (prof, kw, deck, validate(str(deck), load_rules(), brief={"corpus": LONG, "request": ""}, render=False)["failures"])
        return out[name]
    return get


@pytest.mark.parametrize("name", ["northwind", "corvo", "halden", "bergmann"])
def test_a_long_title_and_a_cover_with_a_date_fit_the_clients_page(looks, name):
    _, _, deck, fails = looks(name)
    prs = Presentation(str(deck))
    assert prs.slides[0].shapes.title.text_frame.text.startswith("Approve"), "our own label stands on the client's cover"
    bad = [f["message"] for f in fails if f["check"] in ("text_overflow", "title_lines", "orphan_word", "off_grid")
           or f["check"] == "invented" and ("AG" in f["message"] or "LLP" in f["message"])]
    assert not bad, bad


def test_a_clients_title_is_checked_at_the_size_it_is_shown_at(looks, monkeypatch):
    """A title in the template's own size was measured at 25 pt, whatever it was: a good cover was told that a word stands
    alone on its last line, and the deck went back for repair."""
    from engines.forge import visual_check as V
    from engines.forge.client_frame import title_type
    sl = Presentation(str(looks("bergmann")[2])).slides[0]
    assert all(r.font.size is None for p in sl.shapes.title.text_frame.paragraphs for r in p.runs), "the cover keeps the template's size"
    seen, real = [], V._lines
    monkeypatch.setattr(V, "_lines", lambda text, w, size, path: seen.append(size) or real(text, w, size, path))
    V._p26(1, sl, [], "Verdana")
    assert seen == [title_type(sl.slide_layout)[0]] and seen[0] > 25


@pytest.mark.parametrize("arch", ["cover", "section_divider"])
@pytest.mark.parametrize("lines", [2, 3])
def test_no_word_stands_alone_under_a_clients_cover_or_section_title(tmp_path, monkeypatch, arch, lines):
    """A page's title was broken evenly and a cover's was not: in a wide face such as Verdana its last word stood alone
    on a line of its own (seen on GitHub's computers, which have other fonts). The title is made to wrap that way here,
    whatever fonts this computer has."""
    import test_client_templates as T
    from engines.forge import brand as B
    from engines.forge import client_frame as CF
    from engines.forge.render import render
    prof = B.learn([str(T.MT.make("bergmann", tmp_path))], folder=str(tmp_path / "look"))
    got, real = {}, CF._fit_size

    def fit(text, box, size, bold, **k):
        got.update(box=box, size=size, bold=bold, frame=CF.NOW["frame"])
        return size if "made" in got else real(text, box, size, bold, **k)
    monkeypatch.setattr(CF, "_fit_size", fit)

    def draw(title):
        sl = {"id": "0", "archetype": arch, "title": title, "date": "22 January 2026", "subtitle": "The board decides"}
        render([sl], str(tmp_path / "a.pptx"), fix_labels=False, **B.render_kwargs(prof))
        return Presentation(str(tmp_path / "a.pptx")).slides[0].shapes.title.text_frame.text.replace("\x0b", "\v")
    draw("Approve three clinics in January now")
    if lines == 3 and got["box"][3] - got["box"][1] <= 1.2:
        pytest.skip("this page's title takes two lines at most")
    words, more = "Approve three clinics".split(), ("on 22 January for the north and the west before the rent rises so that hiring is done by June and "
                                                     "every patient is seen within nine days of asking for a visit at any clinic").split()
    was, CF.NOW["frame"] = CF.NOW["frame"], got["frame"]              # measured in the template's own face
    try:
        while CF._wraps(" ".join(words), got["box"][2] - got["box"][0] - 0.2, got["size"], got["bold"]) < lines:
            words.append(more.pop(0))
    finally:
        CF.NOW["frame"] = was
    title, got["made"] = " ".join(words), True
    said = draw(title)
    assert " ".join(said.split()) == title
    assert "\v" in said and len(said.split("\v")[-1].split()) >= 2, said


def test_the_writer_is_told_how_long_a_title_may_be_on_a_narrow_title_box(looks):
    from engines.forge import build as FB, writer_rules as WR
    base = load_rules()
    _, kw, _, _ = looks("halden")
    rules = FB._title_room(base, kw["template"], kw["brand"], kw.get("theme"))
    n = rules["pptx"]["titles"]["max_words"]
    assert 12 <= n < base["pptx"]["titles"]["max_words"] == 24
    assert f"at most {n} words" in WR.block("balanced", deck=True, rules=rules)
    assert FB._title_room(base, None, None, None) is base, "our own page keeps its limit"


def test_a_name_the_writer_made_up_is_still_found_beside_the_clients_footer(tmp_path):
    from engines.forge import grounded as G
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "The board of ZQX approves the plan"
    prs.save(tmp_path / "d.pptx")
    assert any("ZQX" in f["message"] for f in G.check(str(tmp_path / "d.pptx"), "The board approves the plan"))


# ---------------------------------------------------------------- a short table with its takeaway
def test_a_short_table_with_its_takeaway_fills_the_page_from_the_top(tmp_path):
    """The pair stood at the foot of the page with an empty band of more than an inch under the title."""
    from engines.forge.render import render
    s = {"archetype": "grid", "layout": "main_side", "title": "First three clinics pay back in 4.2 years at our 16% margin",
         "source": {"text": "Clinic data, 2025"}, "parts": [
             {"type": "table", "heading": "Economics of the three options", "columns": ["Option", "Cash out", "Revenue added", "Margin", "Payback"],
              "rows": [["First three clinics", "EUR 2.7M", "EUR 4.1M", "16%, group proxy", "4.2 years"], ["Longer hours", "EUR 0.7M", "EUR 2.2M", "31.8% needed", "No payback"],
                       ["Mareno", "EUR 7.2M", "EUR 6.3M", "9%", "12.7 years"]]},
             {"type": "callout", "variant": "conclusion", "bullets": [{"text": "**Buy three clinics, not six**: EUR 2.7M now at our group rate"},
              {"text": "**Gate the hours**: EUR 0.7M of staff loses money at our margin"}, {"text": "**Reject Mareno**: its margin is 7 points below ours"}]}]}
    render([{"archetype": "cover", "title": "Plan"}, s], str(tmp_path / "d.pptx"), fix_labels=False)
    shapes = list(Presentation(str(tmp_path / "d.pptx")).slides[1].shapes)
    table = next(sh for sh in shapes if getattr(sh, "has_table", False) and sh.has_table)
    words = next(sh for sh in shapes if sh.has_text_frame and "Buy three clinics" in sh.text_frame.text)
    head = next(sh for sh in shapes if sh.has_text_frame and sh.text_frame.text.startswith("Economics"))
    assert head.top / 914400 < 2.1, "an empty band stands under the title"
    assert words.top >= table.top + sum(r.height for r in table.table.rows), "the takeaway stands beside a table too short for it"
    assert table.width / 914400 > 11, "the table takes the width of the page"
    xml = words._element.xml                                 # light words on the dark field: their dots are light too
    assert xml.count('<a:buClr>') == 3 and 'schemeClr val="accent1"' not in xml, "the dots do not show on the dark field"
