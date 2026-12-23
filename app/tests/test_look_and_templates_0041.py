"""0.0.41 look and templates: headed blocks of words drawn as pillars (full-height cards with an icon badge), a short
process in a tall region drawn as numbered step cards, and the template matrix (testkit/template_matrix.py): company
masters with a corner word mark, a title band or footer text are kept, a hairline rule across the body is not, and
a designed master's content slides never land on its disclaimer layout."""
import json
import re
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "testkit"))
sys.path.insert(0, str(ROOT.parent / "testkit" / "masters"))
warnings.filterwarnings("ignore")

from engines.forge import brand as B  # noqa: E402
from engines.forge import parts as P  # noqa: E402
from engines.forge import render as R  # noqa: E402

EMU = 914400
SRC = {"text": "Team analysis", "prov": ["F1"]}
THREE = {"archetype": "grid", "layout": "thirds", "title": "Three moves would lock in the Q3 gains before the plan is set",
         "source": SRC, "parts": [
             {"type": "text", "heading": "Price the enterprise tier", "icon": "tag",
              "bullets": ["Set list price for the two new enterprise accounts", "Hold discount under 15%"]},
             {"type": "text", "heading": "Fund the cohort study", "icon": "search",
              "bullets": ["Show churn by cohort", "Value the lifetime effect"]},
             {"type": "text", "heading": "Keep hiring at 9%", "icon": "users",
              "bullets": ["Tie each hire to pipeline", "Review in Q1"]}]}
PROCESS = {"archetype": "grid", "layout": "full", "title": "A four-step plan takes the enterprise motion to a channel",
           "source": SRC, "parts": [{"type": "process", "steps": [
               {"title": "Qualify", "text": "Score the top 40 accounts"}, {"title": "Pilot", "text": "Run 6 paid pilots"},
               {"title": "Convert", "text": "Close 4 at list price"}, {"title": "Scale", "text": "Hire 3 account leads"}]}]}
COVER = {"archetype": "cover", "title": "Q3 results", "subtitle": "Board update"}


def _deck(tmp_path, slides, **kw):
    out = tmp_path / "d.pptx"
    r = R.render(json.loads(json.dumps(slides)), str(out), **kw)
    assert not r["errors"], r["errors"]
    return Presentation(str(out))


def _named(sl, part):
    return [sh for sh in sl.shapes if part in (sh.name or "")]


def _on_grid(v):
    return any(abs(v - R.colx24(i)) < 0.01 or abs(v - (R.colx24(i) + R.CW)) < 0.01 for i in range(R.COLS))


def test_headed_blocks_of_words_are_drawn_as_pillars(tmp_path):
    sl = _deck(tmp_path, [COVER, THREE]).slides[1]
    heads = sorted(_named(sl, "PillarHead"), key=lambda s: s.left)          # few words: a head with the icon, a field with
    cards = sorted(_named(sl, "PillarBand"), key=lambda s: s.left)          # the words, joined
    assert len(heads) == len(cards) == 3
    assert len({(c.top, c.height) for c in cards}) == len({(c.top, c.height) for c in heads}) == 1     # one row, one height
    assert all(abs(h.top + h.height - c.top) < 0.01 * EMU and h.left == c.left for h, c in zip(heads, cards))
    assert (cards[0].top + cards[0].height) / EMU > R.BODY_B - 0.05         # the cards take the body to its foot
    for c in heads + cards:                                                          # every edge on the 24-column grid
        assert _on_grid(c.left / EMU) and _on_grid((c.left + c.width) / EMU)
    assert "Price the enterprise tier" in cards[0].text_frame.text          # the words are in the card itself
    assert len([sh for sh in sl.shapes if "icon:" in (sh._element.xpath(".//p:cNvPr/@descr") or [""])[0]]) == 3


def test_pillars_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_PILLARS", "0")
    sl = _deck(tmp_path, [COVER, THREE]).slides[1]
    assert not _named(sl, "PillarCard")


def test_pillar_units_need_headed_blocks_of_words():
    assert P.pillar_units(THREE["parts"])
    assert P.pillar_units(THREE["parts"][:1]) is None                       # one block is not pillars
    assert P.pillar_units([{"type": "text", "bullets": ["a"]}] * 2) is None  # no heading
    assert P.pillar_units(THREE["parts"] + [{"type": "chart"}]) is None     # a visual: the usual grid


def test_a_short_process_fills_the_page_as_numbered_step_cards(tmp_path):
    sl = _deck(tmp_path, [COVER, PROCESS]).slides[1]
    cards = [sh for sh in sl.shapes if re.fullmatch(r"ov_(?:Step|Phase)1_\d", sh.name)]
    assert len(cards) == len(_named(sl, "1_Band")) == 4
    order = [c.text_frame.text[:2] for c in sorted(cards, key=lambda s: (s.top, s.left))]
    assert order == ["01", "02", "03", "04"]                                # the numbers say the order, down the page
    assert max((c.top + c.height) / EMU for c in cards) > R.BODY_B - 0.05


def test_the_library_does_not_replace_a_pillars_page():
    """(It was a gate of its own; every kind the engine draws better is held back by the same rule now, 0.0.53.)"""
    from engines.forge import library_pick as LP
    assert LP.native_best(THREE)
    assert LP.prefer([THREE])[0] is THREE


# ------------------------------------------------------------------ templates
@pytest.fixture(scope="module")
def masters(tmp_path_factory):
    import make_matrix_masters as MM
    d = tmp_path_factory.mktemp("masters")
    return {p.stem: p for p in MM.build_all(str(d))}


def test_masters_with_a_corner_mark_a_band_or_footer_text_are_kept(masters, tmp_path):
    from engines.forge.common import open_pptx
    for name in ("aurora", "basalt", "ember", "cobalt_small"):
        ok, why, _ = B.make_master(str(masters[name]), str(tmp_path / f"{name}.pptx"))
        assert ok, (name, why)
    assert B.master_band(open_pptx(str(masters["basalt"]))) == pytest.approx(1.15, abs=0.01)
    assert B.master_band(open_pptx(str(masters["aurora"]))) is None


def test_a_hairline_rule_across_the_body_is_refused(masters, tmp_path):
    ok, why, _ = B.make_master(str(masters["fjord"]), str(tmp_path / "f.pptx"))
    assert not ok and "body area" in why


def test_a_band_master_sets_white_titles_in_its_band(masters, tmp_path):
    prof = B.learn([str(masters["basalt"])], name="basalt", folder=str(tmp_path / "p"))
    kw = B.render_kwargs(prof)
    assert prof["master_band"] and kw["theme"].get("frame") == "band"
    prs = _deck(tmp_path, [COVER, THREE], **kw)
    t = prs.slides[1].shapes.title
    assert (t.top + t.height) / EMU <= prof["master_band"] + 0.05


def test_footer_text_moves_the_source_line_onto_the_next_column(masters, tmp_path):
    prof = B.learn([str(masters["ember"])], name="ember", folder=str(tmp_path / "p"))
    prs = _deck(tmp_path, [COVER, THREE], **B.render_kwargs(prof))
    src = next(sh for sh in prs.slides[1].shapes if sh.name == "Source")
    assert src.left / EMU > 2.0 and _on_grid(src.left / EMU)


def test_content_slides_never_use_a_disclaimer_layout():
    from engines.forge.common import open_pptx
    prs = open_pptx(str(ROOT.parent / "testkit" / "masters" / "hrc_master.pptx"))
    assert B.find_layout(prs, "Title Only").name == "HRC_Title_Text"
    assert B._special_layout("HRC_Disclaimer", {"title", "body"}) == 2
    assert B._special_layout("Title and Content", {"title", "body"}) == 0


def test_the_template_matrix_passes(tmp_path):
    import template_matrix as TM
    rep = TM.run(tmp_path / "tm")
    assert set(rep) >= {"aurora", "basalt", "cobalt_small", "dune_43", "ember", "fjord", "graphite_1610", "hrc_master"}
    assert TM.failed(rep) == []


def test_steps_become_cards_only_when_short_and_wide():
    part = PROCESS["parts"][0]
    assert P.steps_as_cards(part, R.RIGHT - R.LEFT, 4.5)
    assert not P.steps_as_cards(part, 5.0, 4.5)                             # a half-width column keeps its rows
    long = {"steps": [{"title": "Step", "text": " ".join(["word"] * 60)}] * 4}
    assert not P.steps_as_cards(long, R.RIGHT - R.LEFT, 4.5)                # full steps keep the usual drawing


def test_step_arrows_are_not_chevrons(tmp_path):
    sl = _deck(tmp_path, [COVER, PROCESS]).slides[1]
    assert 'prst="chevron"' not in sl._element.xml
    assert all(any(p.text == f"0{k}" for sh in sl.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs) for k in range(1, 5))


def test_team_blocks_keep_the_team_layout():
    team = [{"type": "text", "heading": r, "lead": f"**{nm}**", "bullets": ["Owns it"]}
            for r, nm in (("CEO", "Sara"), ("CTO", "Omar"), ("CFO", "Lina"))]
    assert P.pillar_units(team) is None


# ---- review of the 0.0.41 example deck: titles, dashboards, card space, line-end labels

def test_a_title_that_fits_keeps_its_implication_and_its_figure():
    w = R.RIGHT - R.LEFT
    assert R._short_title("Revenue grew 12% while gross margin rose 3 percentage points, so growth did not come at "
                          "the cost of margin", w) == ""
    assert R._short_title("Churn fell to 2.4%, the lowest in six quarters, but the lifetime effect is not yet "
                          "proven", w) == ""
    assert R._short_title("All four operating measures moved the right way in Q3, led by a 0.7-point fall in "
                          "churn", w) == ""                       # "Q3" is not a figure: the cut would drop 0.7


def test_a_two_line_title_breaks_at_its_clause():
    t = "All four operating measures moved the right way in Q3, led by a 0.7-point fall in churn"
    w = R.RIGHT - R.LEFT
    assert R._balanced(t, w - 0.2, R._title_size(t, w)) == ("All four operating measures moved the right way in Q3,",
                                                            "led by a 0.7-point fall in churn")


def test_a_dashboard_gives_its_two_rows_one_height(tmp_path):
    ch = lambda h, v: {"type": "chart", "heading": h, "chart": {"kind": "column", "categories": ["Q1", "Q2", "Q3"],  # noqa: E731
                                                                "series": [{"name": h, "values": v}], "unit": "%"}}
    s = {"archetype": "grid", "layout": "quarters", "title": "All four measures moved the right way in Q3",
         "parts": [ch("Revenue", [41, 43, 48]), ch("Margin", [57, 58, 61]), ch("Churn", [3.3, 3.1, 2.4]),
                   ch("NRR", [104, 106, 109])],
         "takeaway": {"text": "**Every measure improved**; churn moved most"}}
    sl = _deck(tmp_path, [COVER, s]).slides[1]
    charts = [sh for sh in sl.shapes if sh.has_chart]
    assert len(charts) == 4 and max(c.height for c in charts) - min(c.height for c in charts) < 0.02 * EMU


def test_short_points_sit_in_the_middle_of_their_cards(tmp_path):
    sl = _deck(tmp_path, [COVER, THREE]).slides[1]
    head = min(_named(sl, "PillarHead"), key=lambda s: s.left)
    card = min(_named(sl, "PillarBand"), key=lambda s: s.left)
    icon = min(_named(sl, "ov_Icon_"), key=lambda s: s.left)
    assert abs((icon.top + icon.height / 2) - (head.top + head.height / 2)) < 0.02 * EMU      # in the middle of its head
    assert (card.top + card.height) / EMU > R.BODY_B - 0.05        # the card still reaches the foot (spacing S1)


def test_a_falling_line_labels_its_last_point_under_it(tmp_path):
    s = {"archetype": "grid", "layout": "full", "title": "Churn fell to 2.4%, the lowest in six quarters",
         "parts": [{"type": "chart", "heading": "Monthly churn, %", "chart": {
             "kind": "line", "categories": ["Q1", "Q2", "Q3", "Q4", "Q5"],
             "series": [{"name": "Churn", "values": [3.6, 3.4, 3.3, 3.1, 2.4]}], "unit": "%"}}]}
    sl = _deck(tmp_path, [COVER, s]).slides[1]
    xml = next(sh for sh in sl.shapes if sh.has_chart).chart._chartSpace.xml
    import re
    last = re.search(r'<c:dLbl>\s*<c:idx val="4"/>.*?</c:dLbl>', xml, re.S)
    assert last and '<c:dLblPos val="b"/>' in last.group(0)
