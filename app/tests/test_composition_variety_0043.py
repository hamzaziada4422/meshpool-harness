"""0.0.43 owner review of the example deck: "too much overfit, the slides look the same". Every page of charts with
insights was one template (charts left, a tinted panel of figures and icon insights right), and a process after a page
of icon cards repeated those cards. Now the deck rotates the insight pages through the panel, the band (figure strip,
charts across the page, takeaways in columns under them) and the notes (an open commentary column, the charts beside
it), never one composition twice in a row; a second panel swaps sides; and a process after icon cards is phases
(an arrow per step with its date and figure, over its name and points)."""
import json
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore")

from engines.forge import parts as P  # noqa: E402
from engines.forge import render as R  # noqa: E402
from engines.forge import validate_pptx as V  # noqa: E402
from test_insight_panel_0041 import COVER, FOUR, INSIGHTS, SRC, TWO  # noqa: E402

pytestmark = pytest.mark.fast
EMU = 914400
ONE = dict(TWO, parts=TWO["parts"][:1], title="Revenue grew 12% to $48m, the fastest quarter this year")
THREE = dict(FOUR, parts=FOUR["parts"][:3], title="Three measures moved the right way in Q3, led by churn")


def _render(tmp_path, slides, name="d.pptx"):
    out = tmp_path / name
    r = R.render(json.loads(json.dumps(slides)), str(out))
    assert not r["errors"], r["errors"]
    return out, Presentation(str(out))


def _form(sl) -> str:
    names = [sh.name or "" for sh in sl.shapes]
    if "InsightPanel" in names:
        return "panel"
    if "ov_InsightBandRule" in names:
        return "band"
    if "ov_InsightNotesDivider" in names:
        return "notes"
    return ""


def _named(sl, part):
    return [sh for sh in sl.shapes if part in (sh.name or "")]


def test_the_order_rotates_and_never_repeats_the_last():
    assert P.insight_forms({}, [])[0] == "panel"
    assert P.insight_forms({}, ["panel"])[0] == "band"
    assert P.insight_forms({}, ["panel", "band"])[0] == "notes"
    assert P.insight_forms({}, ["panel", "band", "notes"])[0] == "panel"
    for used in (["panel"], ["band"], ["panel", "notes"], ["notes", "panel", "band"]):
        assert P.insight_forms({}, used)[0] != used[-1]
        assert sorted(P.insight_forms({}, used)) == sorted(P.INSIGHT_FORMS)   # every form stays a fallback


def test_the_writer_can_pick_and_the_switch_keeps_the_panel(monkeypatch):
    assert P.insight_forms({"insight_layout": "notes"}, [])[0] == "notes"
    monkeypatch.setenv("MH_INSIGHT_VARY", "0")
    assert P.insight_forms({}, ["panel"]) == ["panel"]


def test_a_run_of_insight_pages_never_shares_a_composition_with_its_neighbour(tmp_path):
    slides = [COVER, TWO, FOUR, ONE, THREE, TWO, FOUR]
    _out, prs = _render(tmp_path, slides)
    forms = [_form(sl) for sl in list(prs.slides)[1:]]
    assert all(forms), forms
    assert all(a != b for a, b in zip(forms, forms[1:])), forms
    assert set(forms) == {"panel", "band", "notes"}
    assert max(forms.count(f) for f in set(forms)) <= 3


def test_the_band_puts_the_figures_on_top_and_the_takeaways_under_the_charts(tmp_path):
    _out, prs = _render(tmp_path, [COVER, dict(TWO, insight_layout="band")])
    sl = prs.slides[1]
    assert _form(sl) == "band"
    charts = [sh for sh in sl.shapes if sh.has_chart]
    figs = _named(sl, "StripFigure")
    items = sorted(_named(sl, "InsightBandItem"), key=lambda t: t.left)
    assert [f.text_frame.text for f in sorted(figs, key=lambda f: f.left)] == ["+12%", "+3.0 pts", "$5.0m"]
    assert max(f.top for f in figs) < min(c.top for c in charts)                       # figures over the charts
    assert len({round(c.top / EMU, 2) for c in charts}) == 1                           # charts side by side
    assert len(items) == 3 and min(t.top for t in items) > max(c.top + c.height for c in charts)
    assert "01" in items[0].text_frame.text and "Growth sped up" in items[0].text_frame.text
    assert "Scale and margin improved together" in _named(sl, "InsightBandHead")[0].text_frame.text
    assert not _named(sl, "InsightPanel") and not _named(sl, "ov_Icon_")               # no panel, no icons


def test_the_notes_column_sits_left_of_the_charts_without_a_panel(tmp_path):
    _out, prs = _render(tmp_path, [COVER, dict(FOUR, metrics=TWO["metrics"], insight_layout="notes")])
    sl = prs.slides[1]
    assert _form(sl) == "notes"
    charts = [sh for sh in sl.shapes if sh.has_chart]
    items = _named(sl, "InsightNotesItem")
    assert len(charts) == 4 and len(items) == 3
    assert max(t.left + t.width for t in items) < min(c.left for c in charts)
    assert len({round(c.left / EMU, 2) for c in charts}) == 2                          # four charts as a 2x2
    assert [f.text_frame.text for f in _named(sl, "NotesFigure")] == ["+12%", "+3.0 pts", "$5.0m"]
    assert not _named(sl, "InsightPanel")


def test_a_second_panel_swaps_sides(tmp_path):
    slides = [COVER, TWO, dict(FOUR, insight_layout="band"),
              dict(TWO, title="Margin held as revenue grew", insight_layout="panel")]
    _out, prs = _render(tmp_path, slides)
    first, second = prs.slides[1], prs.slides[3]
    assert _form(first) == _form(second) == "panel"
    c1 = min(sh.left for sh in first.shapes if sh.has_chart)
    c2 = min(sh.left for sh in second.shapes if sh.has_chart)
    assert _named(first, "InsightPanel")[0].left > c1                                  # charts left, panel right
    assert _named(second, "InsightPanel")[0].left < c2                                 # panel left, charts right


def test_a_panel_whose_insights_would_shrink_gives_the_page_to_another_composition(tmp_path):
    four = INSIGHTS + [{"lead": "Pricing is still open",
                        "text": "List prices did not change in Q3; the enterprise rise is the decision needed now"}]
    _out, prs = _render(tmp_path, [COVER, dict(TWO, insight_layout="band"), dict(TWO, insights=four)])
    sl = prs.slides[2]
    assert _form(sl) in ("notes", "panel")
    sizes = [r.font.size.pt for sh in sl.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs
             for r in p.runs if r.font.size and ("Item" in (sh.name or "") or sh.name == "InsightPanel")]
    assert sizes and min(sizes) >= 11


def test_the_new_compositions_keep_to_the_grid_and_the_type_floor(tmp_path):
    slides = [COVER, TWO, FOUR, ONE, THREE]
    out, _prs = _render(tmp_path, slides)
    res = V.validate(str(out), render=False)
    bad = [f for f in res["failures"] if f.get("status", "fail") == "fail" and f.get("rule") in ("P5", "P7", "P8")
           and any(k in f.get("message", "") for k in ("Strip", "Band", "Notes", "Insight", "Chart"))]
    assert not bad, bad


PILLARS = {"archetype": "grid", "layout": "thirds", "source": SRC,
           "title": "Three moves would lock in the Q3 gains before the 2027 plan is set",
           "parts": [{"type": "text", "heading": h, "icon": i, "bullets": ["First action", "Second action"]}
                     for h, i in (("Price the tier", "tag"), ("Prove the gain", "search"), ("Keep hiring", "users"))]}
STEPS = [{"title": t, "when": w, "figure": {"value": v, "label": lab}, "bullets": ["First action", "Second"]}
         for t, w, v, lab in (("Qualify", "Q1 2027", "40", "accounts scored"), ("Pilot", "Q2 2027", "6", "pilots"),
                              ("Convert", "Q3 2027", "4", "signed"), ("Scale", "Q4 2027", "3", "hires"))]
PROCESS = {"archetype": "grid", "layout": "full", "source": SRC,
           "title": "A four-step plan takes the enterprise motion from two signings to a channel by Q4 2027",
           "parts": [{"type": "process", "steps": STEPS}],
           "takeaway": {"text": "**Gate before scaling**: hire only once four pilots have converted"}}


def test_a_process_after_icon_cards_is_phases(tmp_path):
    _out, prs = _render(tmp_path, [COVER, PILLARS, PROCESS])
    sl = prs.slides[2]
    heads = sorted((sh for sh in _named(sl, "Figure") if sh.name.startswith("ov_role_numeral_")), key=lambda f: f.left)
    names = sorted((sh for sh in _named(sl, "Band") if sh.name[-1].isdigit()), key=lambda f: f.left)
    assert len(heads) == len(names) == 4
    assert len({round(c.top / EMU, 2) for c in heads}) == 1 and len({round(c.top / EMU, 2) for c in names}) == 1
    for j, (st, head, name) in enumerate(zip(STEPS, heads, names)):     # an arrow with the date and the figure, the name
        assert head.text_frame.text.split("\n") == [f"{j + 1:02d}  |  {st['when']}", st["figure"]["value"], st["figure"]["label"]]
        assert name.text_frame.text.split("\n") == [st["title"], *st["bullets"]]              # and the points under it
        assert head.left == name.left and abs(name.top - head.top - head.height) < 0.02 * EMU
        assert "prst=\"homePlate\"" in head._element.xml                                      # each points to the next
    assert not _named(sl, "ov_Icon_") and not _named(sl, "Card")                      # no icon cards again
    text = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
    assert "Second" in text and "Gate before scaling" in text


def test_a_process_alone_keeps_its_step_cards(tmp_path, monkeypatch):
    _out, prs = _render(tmp_path, [COVER, PROCESS])
    assert not _named(prs.slides[1], "ov_Phase")
    monkeypatch.setenv("MH_STEP_PHASES", "0")
    _out, prs = _render(tmp_path, [COVER, PILLARS, PROCESS], "e.pptx")
    assert not _named(prs.slides[2], "ov_Phase")


def test_grid_split_keeps_every_edge_on_the_grid():
    xs = {round(R.colx24(k), 4) for k in range(24)}
    for a, b, k in ((0, 23, 3), (0, 23, 4), (11, 23, 2), (11, 23, 3), (0, 23, 5)):
        spans = P.grid_split(a, b, k)
        assert len(spans) == k and all(round(x, 4) in xs for x, _w in spans)
        assert spans[-1][0] + spans[-1][1] == pytest.approx(R.span24(b, b)[0] + R.span24(b, b)[1])


def test_a_zoomed_bridge_beside_its_notes_has_no_label_on_a_bar(tmp_path):
    """The P23 check measured a total bar under a zoomed axis down to the page foot, so the source line and the page
    number read as labels on it; the bar now ends at the plot's floor."""
    from engines.forge import visual_check as VC
    from test_insight_panel_0041 import BRIDGE
    out, _prs = _render(tmp_path, [COVER, dict(BRIDGE, insights=INSIGHTS, metrics=TWO["metrics"],
                                               insight_layout="notes")])
    hits = [f for f in VC.check(str(out)) if f.get("rule") == "P23" and f.get("status", "fail") == "fail"]
    assert not hits, hits
