"""Phase 3, items 2 to 4, from a real run (DeepSeek V4.1 Flash, Nov 2026; phase2-e2e/render2/slide_01.png):

2. The TAM, SAM and SOM slide came out as plain bars nobody asked for, the SAM bar in the rule gray, under a chat
   that had just said "I don't want any gray text ever, and make the funnel look better". Now: nested circles unless
   the request asks for bars, a follow-up on the look ("make the funnel look better", "like think-cell") turns bars
   into circles, the tiers are the accent and its tints, and under the "no gray" rule a gray box behind text fails
   the check and is recoloured.
3. The footnote said "TAM is a stock of credit plus the measured gap; SAM is annual market size": the tiers mixed a
   stock with a yearly flow. The spec check flags it before anything is drawn, with the fix.
4. The look reviewer's own line ended "want me to fix it?". It now states the finding.

Each test fails on the code before the change. No network and no paid model."""
import copy
import json
import shutil
import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_phase2_routes import ASK, FACTS, FOLLOW, SLIDE, Writer, offline  # noqa: E402,F401
from tests.test_slide_sizing_reconciles import LIVE, fixed_slide  # noqa: E402

E2E = Path("/tmp/claude-0/-home-user-meshpool-harness/9468bdd7-c135-5ae0-9151-c764856b22b1/scratchpad/phase2-e2e")

# the live run's sizing part (office job 20261130-113130, slides.json)
REAL = {"type": "market_sizing", "heading": "Egypt MSME credit demand, 2026", "unit": "US$bn", "form": "bars",
        "highlight": 2,
        "tiers": [{"label": "TAM", "name": "Total addressable market", "value": 56.8, "prov": ["F2"],
                   "basis": "MSME credit demand: US$13.4bn credit outstanding plus the US$43.4bn IFC-measured gap"},
                  {"label": "SAM", "name": "Serviceable addressable market", "value": 13.7, "prov": ["F3"],
                   "basis": "Egypt's MSME lending and financing market in 2026, growing 13.8% a year"},
                  {"label": "SOM", "name": "Serviceable obtainable market", "value": 1.1, "prov": ["F4"],
                   "basis": "An 8% share of the SAM over 3 years, built on digital lending"}]}
REAL_SLIDE = {"id": "s1", "node": "1.1", "archetype": "grid", "layout": "main_side",
              "title": "Egypt's SME lending prize is US$1.1bn, inside a US$13.7bn reachable market",
              "parts": [REAL, {"type": "text", "heading": "What this means", "bullets": [{"text": "x"}]}],
              "footnotes": ["TAM is MSME credit demand, a stock of outstanding credit plus the measured gap; SAM is "
                            "annual lending and financing market size."]}


# ---------- 2. circles by default, bars only when asked, circles for a better look -------------------------------------
@pytest.mark.parametrize("text,want", [
    (ASK, "circles"),
    ("Show the TAM, SAM and SOM as nested bars", "bars"),
    (FOLLOW, "circles"),
    ("Make it look like think-cell", "circles"),
    ("make it look like a McKinsey slide", "circles"),
    ("Use circles instead of the bars", "circles"),
    ("no bars please, keep the numbers", "circles"),
])
def test_the_form_follows_the_request(text, want):
    from engines.forge.diagrams.sizing import set_form
    s = copy.deepcopy(REAL_SLIDE)
    set_form(s, text)
    assert s["parts"][0]["form"] == want


def test_a_revision_keeps_the_form_unless_the_follow_up_names_one():
    from engines.forge.diagrams.sizing import set_form
    s = copy.deepcopy(REAL_SLIDE)
    assert set_form(s, "Shorten the title", keep=True) == 0 and s["parts"][0]["form"] == "bars"
    assert set_form(s, FOLLOW, keep=True) == 1 and s["parts"][0]["form"] == "circles"


def test_a_fresh_build_draws_circles_and_a_look_follow_up_turns_bars_into_circles(tmp_path, offline, monkeypatch):
    from engines.forge.engine import solve
    import tests.test_phase2_routes as RT
    monkeypatch.setattr(RT, "SLIDE", dict(SLIDE, form="bars"))     # the writer picks bars on its own, as live
    jobs = tmp_path / "chat" / "office-jobs"
    first = jobs / "20261130-100000-slides-aaaa1111"
    first.mkdir(parents=True)
    w = Writer()
    res = solve(ASK + FACTS, workdir=str(first), task_id="t1", client=w, files=[])
    built = Path(res["artifacts"][0])
    names = [sh.name for sh in Presentation(str(built)).slides[0].shapes]
    assert any(n.startswith("ov_SizingCircle") for n in names) and not any(n.startswith("ov_SizingBar") for n in names)
    # a deck that has bars (asked for then), and the follow-up on its look
    plan = json.loads((first / "slides.json").read_text())
    for s in plan.get("slides", plan) if isinstance(plan, dict) else plan:
        s["form"] = "bars"
    (first / "slides.json").write_text(json.dumps(plan))
    proj = tmp_path / "proj"
    proj.mkdir()
    deck = proj / "egypt.pptx"
    shutil.copy2(built, deck)
    (first / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    second = jobs / "20261130-100500-slides-bbbb2222"
    second.mkdir()
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(proj))
    got = solve(f"[revise deck: {deck}] [slides: ] make the funnel look better", workdir=str(second), task_id="t2",
                client=w, files=[str(deck)])
    assert got["ok"], got
    names = [sh.name for sh in Presentation(str(deck)).slides[0].shapes]
    assert any(n.startswith("ov_SizingCircle") for n in names), names


def test_no_tier_is_gray(tmp_path):
    from engines.forge import render as R
    from engines.forge import requested as RQ
    for form in ("circles", "bars"):
        s = {"archetype": "market_sizing", "id": "s", "node": "1", "title": "A US$1.1bn prize in a US$56.8bn market",
             "unit": "US$bn", "form": form, "tiers": copy.deepcopy(REAL["tiers"]), "source": "Source: CBE"}
        out = tmp_path / f"{form}.pptx"
        R.render([s], str(out))
        assert RQ.gray_fills(str(out)) == [], form
        shapes = [sh for sh in Presentation(str(out)).slides[0].shapes
                  if sh.name.startswith(("ov_SizingCircle", "ov_SizingBar"))]
        from pptx.enum.dml import MSO_THEME_COLOR as TC
        assert len(shapes) == 3 and all(sh.fill.fore_color.theme_color == TC.ACCENT_1 for sh in shapes), form


def _gray_bar_deck(tmp_path):
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(1), Inches(3), Inches(0.5))
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor.from_string("BFBFBF")                  # the live SAM bar's rule gray
    bar.text_frame.text = "US$13.7bn  SAM"
    bar.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string("111111")
    under = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(2), Inches(3), Inches(0.5))
    under.fill.solid()
    under.fill.fore_color.rgb = RGBColor.from_string("595959")                # a dark gray box, a label over it
    lab = sl.shapes.add_textbox(Inches(1.2), Inches(2.05), Inches(2), Inches(0.4))
    lab.text_frame.text = "US$1.1bn  SOM"
    lab.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string("FFFFFF")
    plain = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(5), Inches(1), Inches(1), Inches(0.5))
    plain.fill.solid()
    plain.fill.fore_color.rgb = RGBColor.from_string("BFBFBF")                # a gray rule box with no text: fine
    p = tmp_path / "gray.pptx"
    prs.save(p)
    return str(p)


def test_no_gray_rule_fails_and_recolours_gray_fills_behind_text(tmp_path):
    from engines.forge import requested as RQ
    from engines.forge import visual_check as VC
    p = _gray_bar_deck(tmp_path)
    assert [g["text"] for g in RQ.gray_fills(p)] == ["US$13.7bn  SAM", "US$1.1bn  SOM"]
    fails = [f for f in RQ.check(p, {"no_gray_text": True}) if f["check"] == "gray_fill"]
    assert len(fails) == 1 and "filled gray" in fails[0]["message"] and "—" not in fails[0]["message"]
    assert RQ.check(p, {}) == []                                              # no rule, no check
    done = RQ.enforce(p, {"no_gray_text": True})
    assert any("2 gray shapes behind text" in d for d in done), done
    assert RQ.gray_fills(p) == [] and RQ.check(p, {"no_gray_text": True}) == []
    assert not [f for f in VC.check(p) if f.get("check") == "low_contrast"], "the text still reads on its new fill"


def test_the_look_check_flags_a_gray_box_under_the_chat_rule(tmp_path):
    from meshpool_harness.agent import look as L
    p = _gray_bar_deck(tmp_path)

    class A:
        chat_rules = ["no_gray_text"]
        messages = []
        root = str(tmp_path)
    res = {"findings": []}
    L._measured_extra(A(), {}, {"files": [p]}, res)
    assert any("filled gray" in f["msg"] for f in res["findings"]), res["findings"]


# ---------- 3. one basis for every tier ---------------------------------------------------------------------------------
def test_the_real_slide_mixes_a_stock_and_a_flow():
    from engines.forge import sizing as SZ
    msgs = SZ.slide_checks([REAL_SLIDE], sizing_asked=True)[1]
    text = " ".join(msgs)
    assert "TAM is a stock" in text and "SAM is a flow" in text
    assert "Use the same basis for all three tiers" in text and "—" not in text
    no_foot = dict(REAL_SLIDE, footnotes=[])                       # the basis lines alone say it
    assert "Use the same basis" in " ".join(SZ.slide_checks([no_foot], sizing_asked=True)[1])


def test_the_live_job_specs_are_flagged_before_drawing():
    from engines.forge import sizing as SZ
    jobs = sorted((E2E / "home/runs/sessions").glob("*/office-jobs/*/slides.json")) if E2E.is_dir() else []
    if not jobs:
        pytest.skip("the live run's files are not on this machine")
    for j in jobs:
        sl = json.loads(j.read_text())
        sl = sl.get("slides", sl) if isinstance(sl, dict) else sl
        assert "Use the same basis" in " ".join(sum(SZ.slide_checks(sl, sizing_asked=True).values(), [])), j


@pytest.mark.parametrize("basis", [
    ["All SME credit demand in Egypt, 2025", "Formal SMEs with a payments history", "What a lender can win by 2028"],
    ["SME loans outstanding at Dec 2025", "Bank SME loan book at Dec 2025", "Our portfolio share at Dec 2025"],
    ["SME lending per year, 2025", "Annual lending to formal SMEs", "8% of annual SAM by 2028, growing 10% a year"],
    ["Credit outstanding, growing 13.8% a year", "Bank SME book, up 12% a year", "Microfinance portfolio at Dec 2025"],
    ["Total SME revenue pool, 2025", "Digital-ready SMEs' revenue pool", "5% of SAM by 2028"],
])
def test_one_basis_is_not_flagged(basis):
    from engines.forge import sizing as SZ
    tiers = [{"label": n, "value": v, "basis": b} for n, v, b in zip(("TAM", "SAM", "SOM"), (100, 40, 4), basis)]
    s = {"archetype": "market_sizing", "unit": "US$bn", "title": "x", "tiers": tiers}
    assert SZ.basis_issues(SZ.tiers_from_slide(s), SZ._texts(s)) == []


def test_the_existing_examples_stay_clean():
    from engines.forge import sizing as SZ
    assert SZ.slide_checks([fixed_slide()], sizing_asked=True) == {}
    assert len(SZ.slide_checks([LIVE], sizing_asked=True)[1]) == 2          # its two old findings, nothing new
    assert SZ.slide_checks([SLIDE], sizing_asked=True) == {}


def test_p34_flags_a_built_deck_that_mixes_them(tmp_path):
    from engines.forge import render as R
    from engines.forge import sizing as SZ
    s = {"archetype": "market_sizing", "id": "s", "node": "1", "title": "A US$1.1bn prize in a US$56.8bn market",
         "unit": "US$bn", "tiers": copy.deepcopy(REAL["tiers"]), "source": "Source: CBE"}
    out = tmp_path / "d.pptx"
    R.render([s], str(out))
    got = SZ.deck_failures(str(out))
    assert got and "Use the same basis" in got[0]["message"], got


# ---------- 4. the look's own line states, never offers ----------------------------------------------------------------
def test_the_look_line_states_the_finding_and_is_no_offer():
    from meshpool_harness.agent import core
    from meshpool_harness.agent import lookreview as LR
    st = {"persona": "a lender's strategy head", "evals": [
        {"persona": "x", "problems": [], "pass": True, "also": "the footer repeats on seven slides"}]}
    line = LR.summary_line("deck", st)
    assert "I also noticed the footer repeats on seven slides." in line
    assert "?" not in line and "want me" not in line.lower()
    assert core.offers_instead(line) == ""


@pytest.mark.parametrize("text,want", [
    ("No gray.", True), ("no gray please", True), ("I don't want any grey anywhere", True),
    ("No gray boxes behind the numbers", True), (FOLLOW, True),
    ("There is no gray area here", False), ("Make the bars gray", False), ("avoid gray market imports", False),
])
def test_a_plain_no_gray_is_the_same_chat_rule(text, want):
    from meshpool_harness import chat_rules as CR
    from engines.forge import requested as RQ
    assert (CR.detect(text) == ["no_gray_text"]) is want
    assert RQ.no_gray_asked(text) is want
    assert "fill behind text" in CR.RULE_TEXT["no_gray_text"]
